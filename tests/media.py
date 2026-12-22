"""Actual media upload and sanitized publication against independently pinned Staff authority."""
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
        from website.media.provider import MediaProvider
        from website.media.server import MediaServer
        from PIL import Image,PngImagePlugin
        from io import BytesIO
        from lfc_foundation.recovery import BackupContext,encrypt_snapshot,restore_snapshot,schema_digest
        from lfc_foundation.security import SecretValue
        from website import VERSION
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer

        class MediaTests(unittest.TestCase):
            def test_media_upload_safe_normalization_rights_and_restore(self):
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
                                provider=MediaProvider(web_root,auth,profile="test")
                                staff_public=PublicStaffClient(f"https://127.0.0.1:{pub_server.server_port}",TlsClientPolicy(ca_file=cert),profile="test",scopes=(Scope(org,e1),))
                                runtime=WebsiteRuntime(Config(profile="test"));runtime.start()
                                try:
                                    with MediaServer(provider,tls,profile="test") as editor_server,LocalServer(0,runtime,tls,assets,web_root,staff_public=staff_public) as web_server:
                                        t1=Thread(target=editor_server.serve_forever,daemon=True);t2=Thread(target=web_server.serve_forever,daemon=True)
                                        t1.start();t2.start()

                                        asset=new_id()
                                        url=f"https://127.0.0.1:{editor_server.server_port}/staff/v1/orgs/{scope.org_id}/events/{scope.edition_id}/media/{asset}/"
                                        def call(command,actor,payload,content_type="application/json"):
                                            raw=encode_canonical(payload) if content_type=="application/json" else payload
                                            req=urllib.request.Request(url+command,data=raw,headers={"Authorization":"Bearer "+actor[1],"X-LFC-Staff-Proof":actor[0],"Content-Type":content_type})
                                            try:
                                                with urllib.request.urlopen(req,context=ctx,timeout=5) as response:return response.status,json.load(response)
                                            except urllib.error.HTTPError as exc:return exc.code,json.load(exc)
                                        def public(media=True):
                                            path=f"/events/{scope.org_id}/{scope.edition_id}/media"+("/"+asset+".png" if media else "")
                                            try:
                                                with urllib.request.urlopen(f"https://127.0.0.1:{web_server.server_port}"+path,context=ctx,timeout=5) as response:return response.status,response.headers,response.read()
                                            except urllib.error.HTTPError as exc:return exc.code,exc.headers,exc.read()
                                        try:
                                            metadata={"title":"Synthetic image","alt_text":"Synthetic pixel fixture","rights_holder":"Synthetic rights holder","rights_basis":"owned-by-lfc","attribution":"Synthetic credit"}
                                            self.assertEqual(call("metadata",ordinary,metadata)[0],403)
                                            self.assertEqual(call("metadata",editor,{**metadata,"rights_basis":"unknown"})[0],400)
                                            self.assertEqual(call("metadata",editor,metadata),(200,{"state":"created"}))
                                            self.assertEqual(public()[0],404)
                                            self.assertEqual(call("content",editor,b"<svg><script>test</script></svg>","image/png")[0],400)
                                            import http.client
                                            # Oversize framing is rejected before reading body; do not push megabytes into a closed TLS connection.
                                            conn=http.client.HTTPSConnection("127.0.0.1",editor_server.server_port,context=ctx,timeout=5)
                                            try:
                                                conn.putrequest("POST",f"/staff/v1/orgs/{scope.org_id}/events/{scope.edition_id}/media/{asset}/content")
                                                for k,v in {"Authorization":"Bearer "+editor[1],"X-LFC-Staff-Proof":editor[0],"Content-Type":"image/png","Content-Length":str(2*1024*1024+1)}.items():conn.putheader(k,v)
                                                conn.endheaders();self.assertEqual(conn.getresponse().status,400)
                                            finally:conn.close()
                                            img=Image.new("RGB",(12,8),(10,20,30));out=BytesIO()
                                            info=PngImagePlugin.PngInfo();info.add_text("description","SYNTHETIC PRIVATE METADATA")
                                            img.save(out,format="PNG",pnginfo=info)
                                            raw=out.getvalue()+b"<script>untrusted trailing source</script>"
                                            self.assertEqual(call("content",publisher,raw,"image/png")[0],403)
                                            self.assertEqual(call("content",editor,raw,"image/png"),(200,{"state":"uploaded"}))
                                            self.assertEqual(public()[0],404)
                                            self.assertEqual(call("publish",editor,{"expected":1})[0],403)
                                            self.assertEqual(call("publish",publisher,{"expected":1}),(200,{"state":"published"}))
                                            status,headers,data=public();self.assertEqual(status,200)
                                            self.assertEqual(headers["Content-Type"],"image/png");self.assertEqual(headers["X-Content-Type-Options"],"nosniff")
                                            self.assertNotIn(b"SYNTHETIC PRIVATE METADATA",data);self.assertNotIn(b"<script>",data)
                                            restored_image=Image.open(BytesIO(data));self.assertEqual(restored_image.size,(12,8));self.assertFalse(restored_image.info)
                                            self.assertIn(b'Synthetic pixel fixture',public(False)[2]);self.assertIn(b'Synthetic credit',public(False)[2])
                                            snapshot_key=SecretValue(os.urandom(32))
                                            context=BackupContext("LFC-Website",new_id(),"2027-01-01T00:00:00.000Z",VERSION,schema_digest(web_store.connection))
                                            snapshot=encrypt_snapshot(web_store,context,snapshot_key)
                                            target=root/"restored-media";self.assertTrue(restore_snapshot(snapshot,context,snapshot_key,target)["ready"])
                                            with LocalStore(StoreConfig(target,"LFC-Website","test")) as restored:
                                                self.assertTrue(verify_schema(restored))
                                                self.assertEqual(restored.connection.execute("SELECT pixels FROM media_assets WHERE id=?",(asset,)).fetchone()[0],data)
                                            content_url=f"https://127.0.0.1:{web_server.server_port}/public/v1/orgs/{scope.org_id}/events/{scope.edition_id}/content"
                                            with urllib.request.urlopen(content_url,context=ctx,timeout=3) as response:
                                                projection=json.load(response)
                                            self.assertEqual(projection["media"][0]["asset_id"],asset);self.assertNotIn("rights_holder",projection["media"][0])
                                            self.assertEqual(call("unpublish",publisher,{"expected":2}),(200,{"state":"unpublished"}))
                                            with urllib.request.urlopen(content_url,context=ctx,timeout=3) as response:self.assertEqual(json.load(response)["media"],[])
                                            self.assertEqual(public()[0],404)
                                        finally:
                                            editor_server.shutdown();web_server.shutdown();t1.join(3);t2.join(3)
                                finally:runtime.stop()
                            finally:staff_server.shutdown();staff_thread.join(3);pub_server.shutdown();public_thread.join(3)

        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(MediaTests))
        return 0 if result.wasSuccessful() else 1


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute(),Path(sys.argv[2]).absolute()))
