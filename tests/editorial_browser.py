"""Actual Staff-authorized editor/media browser forms on unified Website."""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import os,subprocess,tempfile,sys,json,ssl,urllib.request,urllib.error,unittest
from threading import Thread
from urllib.parse import urlencode
from html.parser import HTMLParser
from io import BytesIO
from PIL import Image
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from website.bootstrap import verified_foundation


class CSRF(HTMLParser):
    def __init__(self,raw):
        super().__init__();self.token=None;self.feed(raw.decode())
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if tag=="input" and d.get("name")=="csrf":self.token=d.get("value")


def run(candidate,staff_package):
    pin=json.loads((ROOT/"src/website/integration/staff-console-pin.json").read_text())
    assert sha256(staff_package.read_bytes()).hexdigest()==pin["artifact_sha256"]
    with ZipFile(staff_package) as archive:
        assert sha256(archive.read("staff_system/console/console-v1.json")).hexdigest()==pin["contract_sha256"]
        assert archive.read("staff_system/integration/website-grants-v1.json")== (ROOT/"src/website/editorial/staff-website-grants-v1.json").read_bytes()
    with verified_foundation(candidate) as (_,assets):
        sys.path.insert(0,str(staff_package))
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.security import TlsServerPolicy,TlsClientPolicy,SecretValue
        from lfc_foundation.values import new_id,encode_canonical
        from staff_system.domain import StaffRepository,EventScope,migrate as staff_migrate
        from staff_system.identity import StaffAuthority,Invitations,seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.integration.website_grants import WebsiteGrantProvider
        from staff_system.integration.website_grants_server import WebsiteGrantServer
        from staff_system.program import PublicProgramProvider,PublicProgramServer
        from staff_system.console import ConsoleProvider,ConsoleServer
        from staff_system.logistics.provider import LogisticsProvider
        from staff_system.logistics.server import LogisticsServer
        from website.editorial import migrate,verify_schema
        from website.editorial.authority import EditorialAuthority,StaffGrantClient,Scope
        from website.integration.staff import PublicStaffClient,StaffOperationsClient
        from website.integration.staff_sessions import StaffSessions
        from website.integration.console import ConsoleClient
        from website.integration.editorial_browser import EditorialBrowser
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer

        class BrowserEditorialTests(unittest.TestCase):
            def test_actual_staff_browser_editor_and_upload(self):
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
                            actions="website.content.edit website.content.publish staff.shift.read"
                            st=staff_issuer.issue(subject,actions).access
                            wt=web_issuer.issue(subject,actions).access
                            self.assertEqual(inv.accept(invitation.secret,st),"accepted")
                            return st,wt,invitation.membership_id
                        editor=invite("editor");publisher=invite("publisher");ordinary=invite("volunteer")
                        cert,key=root/"cert.pem",root/"key.pem"
                        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-editorial","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
                        tls=TlsServerPolicy(cert,key);ctx=ssl.create_default_context(cafile=str(cert))
                        staff_provider=WebsiteGrantProvider(staff_root,staff_trust,staff_issuer,profile="test",clock=clock)

                        with WebsiteGrantServer(staff_provider,tls,profile="test") as grant_server,PublicProgramServer(PublicProgramProvider(staff_root,profile="test"),tls,profile="test") as pub_server,ConsoleServer(ConsoleProvider(staff_root,staff_trust,staff_issuer,profile="test",clock=clock),tls,profile="test") as cs,LogisticsServer(LogisticsProvider(staff_root,staff_trust,staff_issuer,profile="test",clock=clock),tls,profile="test") as os:
                            servers=(grant_server,pub_server,cs,os)
                            threads=[Thread(target=s.serve_forever,daemon=True) for s in servers]
                            for t in threads:t.start()
                            try:
                                trust_tls=TlsClientPolicy(ca_file=cert)
                                def address(server):return f"https://127.0.0.1:{server.server_port}"
                                web_scope=Scope(org,e1)
                                staff_public=PublicStaffClient(address(pub_server),trust_tls,profile="test",scopes=(web_scope,))
                                console=ConsoleClient(address(cs),trust_tls,profile="test")
                                sessions=StaffSessions(StaffOperationsClient(address(os),trust_tls,profile="test"),profile="test",clock=clock,console=console)
                                def cookie(actor):return sessions.cookie(sessions.open(SecretValue(actor[0].encode()),web_scope,website_token=SecretValue(actor[1].encode()))).split(";",1)[0]
                                ed,pub=cookie(editor),cookie(publisher)
                                low=cookie(ordinary)
                                auth=EditorialAuthority(web_trust,web_issuer,StaffGrantClient(address(grant_server),trust_tls,profile="test"),clock=clock)
                                browser=EditorialBrowser(web_root,auth,profile="test")
                                runtime=WebsiteRuntime(Config(profile="test"));runtime.start()
                                try:
                                    with LocalServer(0,runtime,tls,assets,web_root,staff_public=staff_public,staff_sessions=sessions,editorial_browser=browser) as web:
                                        thread=Thread(target=web.serve_forever,daemon=True);thread.start()
                                        url=address(web)
                                        def request(path,cookie=None,data=None,ctype="application/x-www-form-urlencoded"):
                                            headers={} if cookie is None else {"Cookie":cookie}
                                            if data is not None:headers.update({"Content-Type":ctype,"Origin":url})
                                            req=urllib.request.Request(url+path,headers=headers,data=data)
                                            try:
                                                with urllib.request.urlopen(req,context=ctx,timeout=5) as response:return response.status,response.read()
                                            except urllib.error.HTTPError as exc:return exc.code,exc.read()
                                        def form(actor,csrf,command,fields):
                                            return request("/staff/editorial",actor,urlencode({"csrf":csrf,"command":command,**fields}).encode())
                                        try:
                                            self.assertEqual(request("/staff/editorial",low)[0],403)
                                            ec=CSRF(request("/staff/editorial",ed)[1]).token;pc=CSRF(request("/staff/editorial",pub)[1]).token
                                            page=new_id()
                                            draft={"page":page,"slug":"news-browser-fixture","expected":"0","title":"Synthetic browser editorial","body":"Approved fixture text"}
                                            self.assertEqual(form(ed,ec,"draft",draft)[0],200)
                                            self.assertEqual(form(ed,ec,"publish",{"page":page,"expected":"1"})[0],403)
                                            self.assertEqual(form(pub,pc,"publish",{"page":page,"expected":"1"})[0],200)
                                            public_path=f"/public/v1/orgs/{org}/events/{e1}/content"
                                            self.assertEqual(json.loads(request(public_path)[1])["pages"][0]["title"],draft["title"])
                                            asset=new_id()
                                            metadata={"asset":asset,"title":"Synthetic browser media","alt_text":"Fixture","rights_holder":"Fixture","rights_basis":"owned-by-lfc","attribution":"Fixture credit"}
                                            self.assertEqual(form(ed,ec,"media-metadata",metadata)[0],200)
                                            out=BytesIO();Image.new("RGB",(3,3),(10,20,30)).save(out,format="PNG")
                                            boundary="LFCSyntheticBoundary";binary=b""
                                            for name,value in (("csrf",ec),("asset",asset)):
                                                binary+=f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
                                            binary+=f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fixture.png"\r\nContent-Type: image/png\r\n\r\n'.encode()+out.getvalue()+f"\r\n--{boundary}--\r\n".encode()
                                            status,html=request("/staff/media-upload",ed,binary,"multipart/form-data; boundary="+boundary)
                                            self.assertEqual(status,200);self.assertIn(b"uploaded",html)
                                            self.assertEqual(form(pub,pc,"media-publish",{"asset":asset,"expected":"1"})[0],200)
                                            self.assertEqual(json.loads(request(public_path)[1])["media"][0]["asset_id"],asset)
                                            self.assertEqual(request(f"/events/{org}/{e1}/media/{asset}.png")[0],200)
                                        finally:web.shutdown();thread.join(3)
                                finally:runtime.stop()
                            finally:
                                for s in servers:s.shutdown()
                                for t in threads:t.join(3)

        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BrowserEditorialTests))
        return 0 if result.wasSuccessful() else 1


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute(),Path(sys.argv[2]).absolute()))
