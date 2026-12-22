"""Website-owned revision workflow against the separately pinned Staff grant provider."""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import os,subprocess,tempfile,sys,json,ssl,urllib.request,urllib.error,unittest
from threading import Thread

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from website.bootstrap import verified_foundation


def run(candidate,staff_package):
    pin=json.loads((ROOT/"src/website/editorial/staff-provider-pin.json").read_text())
    assert sha256(staff_package.read_bytes()).hexdigest()==pin["artifact_sha256"]
    with ZipFile(staff_package) as archive:
        contract=archive.read("staff_system/integration/website-grants-v1.json")
        assert sha256(contract).hexdigest()==pin["contract_sha256"]
        assert contract==(ROOT/"src/website/editorial/staff-website-grants-v1.json").read_bytes()
    with verified_foundation(candidate) as (_,assets):
        sys.path.insert(0,str(staff_package))
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.security import TlsServerPolicy,TlsClientPolicy
        from lfc_foundation.values import new_id,encode_canonical
        from staff_system.domain import StaffRepository,EventScope,migrate as staff_migrate
        from staff_system.identity import StaffAuthority,Invitations,seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.integration.website_grants import WebsiteGrantProvider
        from staff_system.integration.website_grants_server import WebsiteGrantServer
        from website.editorial import migrate,verify_schema
        from website.editorial.authority import EditorialAuthority,StaffGrantClient,Scope
        from website.integration.staff import PublicStaffClient
        from staff_system.program import PublicProgramProvider,PublicProgramServer
        from website.editorial.provider import EditorialProvider
        from website.editorial.server import EditorialServer
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer

        class EditorialTests(unittest.TestCase):
            def test_real_staff_grants_dual_proof_and_safe_publication(self):
                with tempfile.TemporaryDirectory() as temp:
                    root=Path(temp);staff_root=root/"staff";web_root=root/"web"
                    with LocalStore(StoreConfig(staff_root,"LFC-Staff-System","test")) as staff_store, LocalStore(StoreConfig(web_root,"LFC-Website","test")) as web_store:
                        staff_migrate(staff_store);repo=StaffRepository(staff_store)
                        self.assertEqual(migrate(web_store)["applied"],[1,2])
                        self.assertEqual(migrate(web_store)["applied"],[])
                        self.assertTrue(verify_schema(web_store))
                        org,con,venue,e1,e2=[new_id() for _ in range(5)]
                        scope=EventScope(org,e1);other=EventScope(org,e2)
                        repo.create_organization(org,"Synthetic org");repo.create_convention(org,con,"Synthetic con");repo.create_venue(org,venue,"Synthetic venue")
                        for s in (scope,other):repo.create_edition(s,con,venue,"Synthetic event","2027-01-01T00:00:00.000Z","2027-01-02T00:00:00.000Z")
                        repo.transition(scope,0,"published")
                        issuer="https://staff.synthetic.invalid";clock=lambda:1000
                        staff_trust=TrustPolicy(issuer,"lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
                        web_trust=TrustPolicy(issuer,"lfc-website-api","staff",staff_acr="urn:lfc:test:mfa")
                        staff_issuer=SyntheticAuthority(Config(profile="test"),staff_trust,clock=clock)
                        web_issuer=SyntheticAuthority(Config(profile="test"),web_trust,clock=clock)
                        staff_auth=StaffAuthority(staff_store,staff_trust,staff_issuer,clock=clock);inv=Invitations(staff_auth)
                        admins=[]
                        for _ in range(2):
                            subject=new_id();seed_test_operator(staff_store,staff_trust,scope,subject,new_id(),2000)
                            admins.append(staff_issuer.issue(subject," ".join(ADMIN_ACTIONS)).access)
                        def invite(role):
                            subject=new_id();request=inv.request(admins[0],scope,subject,role,1800)
                            self.assertEqual(inv.approve(admins[1],scope,request),"approved")
                            invitation=inv.issue(admins[0],scope,request)
                            actions="website.content.edit website.content.publish"
                            st=staff_issuer.issue(subject,actions).access
                            wt=web_issuer.issue(subject,actions).access
                            self.assertEqual(inv.accept(invitation.secret,st),"accepted")
                            return st,wt,invitation.membership_id
                        editor=invite("editor");publisher=invite("publisher");ordinary=invite("volunteer")
                        cert,key=root/"cert.pem",root/"key.pem"
                        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-editorial","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
                        tls=TlsServerPolicy(cert,key);ctx=ssl.create_default_context(cafile=str(cert))
                        staff_provider=WebsiteGrantProvider(staff_root,staff_trust,staff_issuer,profile="test",clock=clock)
                        with WebsiteGrantServer(staff_provider,tls,profile="test") as staff_server, PublicProgramServer(PublicProgramProvider(staff_root,profile="test"),tls,profile="test") as pub_server:
                            staff_thread=Thread(target=staff_server.serve_forever,daemon=True);staff_thread.start()
                            public_thread=Thread(target=pub_server.serve_forever,daemon=True);public_thread.start()
                            try:
                                client=StaffGrantClient(f"https://127.0.0.1:{staff_server.server_port}",TlsClientPolicy(ca_file=cert),profile="test")
                                auth=EditorialAuthority(web_trust,web_issuer,client,clock=clock)
                                provider=EditorialProvider(web_root,auth,profile="test")
                                staff_public=PublicStaffClient(f"https://127.0.0.1:{pub_server.server_port}",TlsClientPolicy(ca_file=cert),profile="test",scopes=(Scope(org,e1),))
                                runtime=WebsiteRuntime(Config(profile="test"));runtime.start()
                                try:
                                    with EditorialServer(provider,tls,profile="test") as editor_server,LocalServer(0,runtime,tls,assets,web_root,staff_public=staff_public) as web_server:
                                        t1=Thread(target=editor_server.serve_forever,daemon=True);t2=Thread(target=web_server.serve_forever,daemon=True)
                                        t1.start();t2.start()
                                        page=new_id()
                                        def call(command,actor,body,sc=scope):
                                            req=urllib.request.Request(f"https://127.0.0.1:{editor_server.server_port}/staff/v1/orgs/{sc.org_id}/events/{sc.edition_id}/editorial/{page}/{command}",
                                                data=encode_canonical(body),headers={"Authorization":"Bearer "+actor[1],"X-LFC-Staff-Proof":actor[0],"Content-Type":"application/json"})
                                            try:
                                                with urllib.request.urlopen(req,context=ctx,timeout=3) as response:return response.status,json.load(response)
                                            except urllib.error.HTTPError as exc:return exc.code,json.load(exc)
                                        def public(sc=scope):
                                            try:
                                                with urllib.request.urlopen(f"https://127.0.0.1:{web_server.server_port}/events/{sc.org_id}/{sc.edition_id}/pages/synthetic-info",context=ctx,timeout=3) as r:return r.status,r.read()
                                            except urllib.error.HTTPError as exc:return exc.code,exc.read()
                                        try:
                                            content={"slug":"synthetic-info","expected":0,"title":"Synthetic info","body":"<script>not executable</script>\nFixture text"}
                                            self.assertEqual(call("draft",ordinary,content)[0],403)
                                            self.assertEqual(call("draft",publisher,content)[0],403)
                                            self.assertEqual(call("draft",(editor[0],publisher[1]),content)[0],403)
                                            self.assertEqual(call("draft",editor,content,other)[0],403)
                                            self.assertEqual(call("draft",editor,content),(200,{"state":"drafted"}))
                                            self.assertEqual(call("draft",editor,content)[0],409)
                                            self.assertEqual(public()[0],404)
                                            self.assertEqual(call("preview",publisher,{})[1]["body"],content["body"])
                                            self.assertEqual(call("publish",editor,{"expected":1})[0],403)
                                            self.assertEqual(call("publish",publisher,{"expected":1}),(200,{"state":"published"}))
                                            status,html=public();self.assertEqual(status,200)
                                            self.assertIn(b"&lt;script&gt;not executable&lt;/script&gt;",html);self.assertNotIn(b"<script>not executable",html)
                                            self.assertEqual(public(other)[0],404)
                                            self.assertEqual(call("draft",editor,{**content,"expected":1,"body":"UNPUBLISHED REVISION"})[0],200)
                                            self.assertNotIn(b"UNPUBLISHED REVISION",public()[1])
                                            self.assertEqual(call("publish",publisher,{"expected":1})[0],409)
                                            self.assertEqual(call("publish",publisher,{"expected":2})[0],200)
                                            self.assertIn(b"UNPUBLISHED REVISION",public()[1])
                                            self.assertEqual(call("unpublish",publisher,{"expected":2})[0],200)
                                            self.assertEqual(public()[0],404)
                                            # Event information pages require published overview and only link published sections.
                                            old_page=page;page=new_id()
                                            overview={"slug":"event-home","expected":0,"title":"Synthetic convention overview","body":"Synthetic approved overview"}
                                            self.assertEqual(call("draft",editor,overview)[0],200)
                                            def event_info(suffix=""):
                                                try:
                                                    with urllib.request.urlopen(f"https://127.0.0.1:{web_server.server_port}/events/{scope.org_id}/{scope.edition_id}"+suffix,context=ctx,timeout=3) as response:
                                                        return response.status,response.read()
                                                except urllib.error.HTTPError as exc:return exc.code,exc.read()
                                            self.assertEqual(event_info()[0],404)
                                            self.assertEqual(call("publish",publisher,{"expected":1})[0],200)
                                            self.assertEqual(event_info()[0],200)
                                            self.assertNotIn(b"/info/venue-travel",event_info()[1])
                                            page=new_id()
                                            travel={"slug":"venue-travel","expected":0,"title":"Synthetic travel","body":"Fixture-only venue guidance <script>not executable</script>"}
                                            self.assertEqual(call("draft",editor,travel)[0],200)
                                            self.assertEqual(event_info("/info/venue-travel")[0],404)
                                            self.assertEqual(call("publish",publisher,{"expected":1})[0],200)
                                            self.assertIn(b"/info/venue-travel",event_info()[1])
                                            self.assertIn(b"&lt;script&gt;not executable&lt;/script&gt;",event_info("/info/venue-travel")[1])
                                            self.assertEqual(call("unpublish",publisher,{"expected":1})[0],200)
                                            self.assertEqual(event_info("/info/venue-travel")[0],404)
                                            def news():
                                                with urllib.request.urlopen(f"https://127.0.0.1:{web_server.server_port}/news",context=ctx,timeout=3) as r:return r.read()
                                            self.assertIn(b"No approved published",news())
                                            for prefix in ("news","notice","emergency"):
                                                page=new_id()
                                                notice={"slug":prefix+"-fixture","expected":0,"title":"Synthetic "+prefix+" fixture","body":"Approved test content only"}
                                                self.assertEqual(call("draft",editor,notice)[0],200)
                                                self.assertNotIn(notice["title"].encode(),news())
                                                self.assertEqual(call("publish",publisher,{"expected":1})[0],200)
                                                self.assertIn(notice["title"].encode(),news())
                                            self.assertIn(b"Approved emergency notices",news())
                                            self.assertIn(b"optional updates preferences",news())
                                            self.assertEqual(call("unpublish",publisher,{"expected":1})[0],200)
                                            self.assertNotIn(b"Synthetic emergency fixture",news())
                                            def discovery(path):
                                                with urllib.request.urlopen(f"https://127.0.0.1:{web_server.server_port}"+path,context=ctx,timeout=3) as r:return r.headers,r.read()
                                            headers,search=discovery("/search?q=Synthetic+news")
                                            self.assertIn(b"Synthetic news fixture",search)
                                            self.assertNotIn(b"UNPUBLISHED REVISION",search)
                                            self.assertIn(b'rel="canonical"',search)
                                            self.assertEqual(headers["X-Robots-Tag"],"noindex, nofollow")
                                            _,xml=discovery("/sitemap.xml")
                                            self.assertIn(b"news-fixture",xml)
                                            self.assertNotIn(b"emergency-fixture",xml)
                                            self.assertNotIn(b"/staff/",xml);self.assertNotIn(b"/attendee/",xml)
                                            _,robots=discovery("/robots.txt");self.assertIn(b"Disallow: /",robots)

                                            page=old_page
                                            self.assertEqual(staff_auth.offboard(admins[0],scope,editor[2]),"offboarded")
                                            self.assertEqual(call("draft",editor,{**content,"expected":2})[0],403)
                                            self.assertEqual(web_store.connection.execute("SELECT count(*) FROM editorial_revisions").fetchone()[0],7)
                                            self.assertEqual(web_store.connection.execute("SELECT count(*) FROM editorial_publication_history").fetchone()[0],10)
                                            self.assertEqual(web_store.connection.execute("SELECT count(*) FROM lfc_audit_v1").fetchone()[0],18)
                                        finally:
                                            editor_server.shutdown();web_server.shutdown();t1.join(3);t2.join(3)
                                finally:runtime.stop()
                            finally:staff_server.shutdown();staff_thread.join(3);pub_server.shutdown();public_thread.join(3)

        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(EditorialTests))
        return 0 if result.wasSuccessful() else 1


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute(),Path(sys.argv[2]).absolute()))
