"""Actual scoped public listings through the bounded Website and Staff TLS servers."""
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import ExitStack
from http.client import HTTPSConnection
import ssl,subprocess,sys,unittest
from threading import Thread
from html.parser import HTMLParser

from round4_current_browser_cohort_witness import verify_source,ROOT
STAFF_TREE="d91e3b70f186f911009e51e4e953cf78f83a1afd"
sys.path.insert(0,str(ROOT/"src"))
from website.bootstrap import verified_foundation

class Links(HTMLParser):
    def __init__(self,raw):
        super().__init__();self.links=[];self.forms=[];self.feed(raw.decode())
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="a":self.links.append(a.get("href"))
        if tag=="form":self.forms.append(a.get("action"))

def run(staff,foundation):
    print("Exact Staff source blobs:",verify_source(staff,STAFF_TREE),flush=True)
    raw=(staff/"src/staff_system/program/public-program-v1.json").read_bytes()
    assert raw==(ROOT/"src/website/integration/staff-public-program-v1.json").read_bytes()
    with verified_foundation(foundation):
        sys.path.insert(0,str(staff/"src"))
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.values import new_id
        from lfc_foundation.security import TlsClientPolicy,TlsServerPolicy
        from staff_system.domain import StaffRepository,EventScope,migrate
        from staff_system.identity import StaffAuthority,seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.program import Programs,PublicProgramProvider,PublicProgramServer
        from staff_system.vendors import Vendors
        from website.editorial.authority import Scope
        from website.editorial.store import migrate as website_migrate
        from website.integration.staff import PublicStaffClient
        from website.public_bench import PublicBenchBinding,PublicBenchServer
        from website.runtime import WebsiteRuntime

        class ScopedPublic(unittest.TestCase):
            def test_two_configured_conventions_and_exact_public_navigation(self):
                with TemporaryDirectory(prefix="lfc-scoped-public-") as temp,ExitStack() as cleanup:
                    root=Path(temp);staff_root=root/"staff";web_root=root/"website"
                    store=cleanup.enter_context(LocalStore(StoreConfig(staff_root,"LFC-Staff-System","test")))
                    migrate(store);repo=StaffRepository(store)
                    trust=TrustPolicy("https://staff.synthetic.invalid","lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
                    issuer=SyntheticAuthority(Config(profile="test"),trust,clock=lambda:1000)
                    auth=StaffAuthority(store,trust,issuer,clock=lambda:1000)
                    program=Programs(auth);vendors=Vendors(auth);scopes=[]
                    shared_org=new_id();repo.create_organization(shared_org,"Synthetic shared org")
                    for label in ("Alpha","Beta","Unconfigured"):
                        con,venue,event=[new_id() for _ in range(3)]
                        org=shared_org if label!="Unconfigured" else new_id()
                        if label=="Unconfigured":repo.create_organization(org,"Unconfigured org")
                        scope=EventScope(org,event);scopes.append(Scope(org,event))
                        repo.create_convention(org,con,label+" convention")
                        repo.create_venue(org,venue,label+" venue")
                        repo.create_edition(scope,con,venue,label+" event","2027-01-01T00:00:00.000Z","2027-01-02T00:00:00.000Z")
                        repo.transition(scope,0,"published")
                        tokens=[]
                        for _ in range(2):
                            subject,actor=new_id(),new_id()
                            seed_test_operator(store,trust,scope,subject,actor,2000)
                            tokens.append(issuer.issue(subject," ".join(ADMIN_ACTIONS)).access)
                        room,app,item,pool,vendor=[new_id() for _ in range(5)]
                        self.assertEqual(program.room(tokens[0],scope,room,label+" Hall",50),"created")
                        self.assertEqual(program.apply(tokens[1],scope,app,label+" Panel","Synthetic session",60),"pending")
                        self.assertEqual(program.review(tokens[0],scope,app,True),"approved")
                        self.assertEqual(program.schedule(tokens[0],scope,item,app,room,"2027-01-01T09:00:00.000Z","2027-01-01T10:00:00.000Z"),"scheduled")
                        self.assertEqual(program.publish(tokens[0],scope,item,0),"published")
                        self.assertEqual(vendors.pool(tokens[0],scope,pool,label+" Pool",10,0),"created")
                        self.assertEqual(vendors.apply(tokens[1],scope,vendor,pool,label+" Vendor","artist",1),"pending")
                        self.assertEqual(vendors.review(tokens[0],scope,vendor,True),"approved")
                        self.assertEqual(vendors.publish(tokens[0],scope,vendor),"published")
                    web_store=cleanup.enter_context(LocalStore(StoreConfig(web_root,"LFC-Website","test")))
                    website_migrate(web_store)
                    for scope,label in zip(scopes,("Alpha","Beta","Unconfigured"),strict=True):
                        page=new_id()
                        with web_store.transaction() as db:
                            db.execute("INSERT INTO editorial_pages VALUES(?,?,?,?,?,?)",(page,scope.org_id,scope.event_id,"event-home",1,1))
                            db.execute("INSERT INTO editorial_revisions VALUES(?,?,?,?,?,?,?,?)",(page,1,scope.org_id,scope.event_id,label+" overview","Synthetic editorial",new_id(),1))
                    cert,key=root/"cert.pem",root/"key.pem"
                    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-public","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
                    tls=TlsServerPolicy(cert,key)
                    def start(server):
                        cleanup.callback(server.server_close)
                        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                        def stop():server.shutdown();thread.join(3)
                        cleanup.callback(stop)
                        return server
                    staff_server=start(PublicProgramServer(PublicProgramProvider(staff_root,profile="test"),tls,profile="test"))
                    p=PublicStaffClient(f"https://127.0.0.1:{staff_server.server_port}",TlsClientPolicy(ca_file=cert),profile="test",scopes=tuple(scopes[:2]))
                    runtime=WebsiteRuntime(Config(profile="test"))
                    web=start(PublicBenchServer(PublicBenchBinding("127.0.0.1",("127.0.0.1",),loopback_probe=True),0,runtime,tls,store_root=web_root,staff_public=p))
                    context=ssl.create_default_context(cafile=str(cert));context.minimum_version=ssl.TLSVersion.TLSv1_3
                    def get(path,method="GET",headers=None):
                        conn=HTTPSConnection("127.0.0.1",web.server_port,context=context,timeout=5)
                        try:
                            conn.request(method,path,headers=headers or {});res=conn.getresponse()
                            return res.status,res.read(),dict(res.getheaders())
                        finally:conn.close()
                    def path(scope):return f"/events/{scope.org_id}/{scope.event_id}"
                    a,b,c=map(path,scopes)
                    with self.subTest(case="secondary event landing links"):
                        status,body,_=get(b)
                        self.assertEqual(status,200);self.assertIn(b"Beta overview",body)
                        links=Links(body)
                        for route in ("/schedule","/vendors","/panels"):
                            self.assertIn(b+route,links.links)
                            self.assertNotIn(route,links.links)
                    with self.subTest(case="search links"):
                        status,body,_=get("/search?q=Beta")
                        self.assertEqual(status,200)
                        self.assertIn((b+'/schedule').encode(),body)
                        self.assertIn((b+'/vendors').encode(),body)
                        self.assertNotIn(b"Some public content unavailable or omitted",body)
                        self.assertNotIn(b"Alpha Panel",body)
                    for route,query,name,other in (("/schedule","?room=Beta+Hall&zone=UTC&q=Panel","Beta Panel","Alpha Panel"),("/vendors","?q=Beta&kind=artist","Beta Vendor","Alpha Vendor"),("/panels","","Beta Panel","Alpha Panel")):
                        with self.subTest(route=route):
                            status,body,headers=get(b+route+query)
                            self.assertEqual(status,200);self.assertIn(name.encode(),body);self.assertNotIn(other.encode(),body)
                            self.assertIn(b"Beta event",body)
                            self.assertIn("noindex",headers["X-Robots-Tag"])
                            self.assertIn(('rel="canonical" href="'+web.public_origin+b+route+'"').encode(),body)
                            links=Links(body)
                            for expected in ("/schedule","/vendors","/panels"):
                                self.assertTrue(any(h and h.startswith(b+expected) for h in links.links))
                                self.assertNotIn(expected,links.links)
                            if route!="/panels":self.assertIn(b+route,links.forms)
                    with self.subTest(case="unknown configured path"):
                        self.assertEqual(get(c+"/schedule")[0],404)
                        self.assertEqual(get(c.replace(scopes[2].event_id,scopes[1].event_id)+"/vendors")[0],404)
                    self.assertEqual(get("/schedule")[0],200)
                    self.assertIn(b"Alpha Panel",get("/schedule")[1]);self.assertNotIn(b"Beta Panel",get("/schedule")[1])
                    with self.subTest(case="read-only bench guards"):
                        self.assertEqual(get(b+"/vendors",method="POST")[0],403)
                        self.assertEqual(get(b+"/schedule",headers={"Cookie":"fixture=1"})[0],403)
                        self.assertEqual(get(b+"/schedule?room=Alpha+Hall")[0],400)
                        self.assertEqual(get(b+"/vendors?kind=bogus")[0],400)
                        self.assertEqual(get(b+"/panels?anything=1")[0],403)
                        self.assertEqual(get(b+"/schedule?zone=UTC&zone=America%2FChicago")[0],400)
                        self.assertEqual(get(b+"/schedule",method="HEAD")[1],b"")
                        self.assertEqual(get(b+"/private")[0],403)
                    repo.transition(EventScope(scopes[1].org_id,scopes[1].event_id),1,"closed")
                    for route in ("/schedule","/vendors","/panels"):
                        with self.subTest(closed=route):
                            code,data,_=get(b+route);self.assertEqual(code,404);self.assertNotIn(b"Beta Panel",data);self.assertNotIn(b"Beta Vendor",data)
                    self.assertEqual(get(a+"/schedule")[0],200)
                    self.assertNotIn(b"Beta Panel",get("/search?q=Beta")[1])
                    self.assertNotIn(b"Beta Vendor",get("/search?q=Beta")[1])

        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ScopedPublic))
        return 0 if result.wasSuccessful() else 1
if __name__=="__main__":raise SystemExit(run(*(Path(p).resolve(strict=True) for p in sys.argv[1:])))
