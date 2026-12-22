"""Actual independently pinned Staff providers, Website schedule and staff dashboard."""
from pathlib import Path
from zipfile import ZipFile
from hashlib import sha256
import json,ssl,subprocess,sys,tempfile,urllib.request,urllib.error,unittest
from threading import Thread
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from website.bootstrap import verified_foundation


def run(candidate,staff_package):
    pin=json.loads((ROOT/"src/website/integration/staff-operations-pin.json").read_text())
    assert sha256(staff_package.read_bytes()).hexdigest()==pin["artifact_sha256"]
    with ZipFile(staff_package) as archive:
        for consumer,provider in (("staff-public-program-v1.json","staff_system/program/public-program-v1.json"),
                                  ("staff-logistics-v1.json","staff_system/logistics/logistics-v1.json")):
            raw=archive.read(provider)
            assert sha256(raw).hexdigest()==pin["contracts"][consumer]
            assert raw==(ROOT/"src/website/integration"/consumer).read_bytes()
    with verified_foundation(candidate) as (_,assets):
        sys.path.insert(0,str(staff_package))
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.security import SecretValue,TlsServerPolicy,TlsClientPolicy
        from lfc_foundation.values import new_id
        from staff_system.domain import StaffRepository,EventScope,migrate
        from staff_system.identity import StaffAuthority,seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.program import Programs,PublicProgramProvider,PublicProgramServer
        from staff_system.vendors import Vendors
        from staff_system.logistics import Inventory,Workboard
        from staff_system.logistics.provider import LogisticsProvider
        from staff_system.logistics.server import LogisticsServer
        from website.editorial.authority import Scope
        from website.integration.staff import PublicStaffClient,StaffOperationsClient
        from website.integration.staff_sessions import StaffSessions
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer

        class StaffViews(unittest.TestCase):
            def test_actual_tls_schedule_and_server_side_scoped_staff_session(self):
                with tempfile.TemporaryDirectory() as temp:
                    root=Path(temp);staff_root=root/"staff"
                    with LocalStore(StoreConfig(staff_root,"LFC-Staff-System","test")) as store:
                        migrate(store);repo=StaffRepository(store)
                        org,con,venue,event,dept=[new_id() for _ in range(5)]
                        scope=EventScope(org,event);web_scope=Scope(org,event)
                        repo.create_organization(org,"Synthetic org");repo.create_convention(org,con,"Synthetic con");repo.create_venue(org,venue,"Synthetic venue")
                        repo.create_edition(scope,con,venue,"Synthetic event","2027-01-01T00:00:00.000Z","2027-01-03T00:00:00.000Z")
                        repo.create_department(scope,dept,"Synthetic ops");repo.transition(scope,0,"published")
                        trust=TrustPolicy("https://staff.synthetic.invalid","lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
                        now=[1000];clock=lambda:now[0]
                        issuer=SyntheticAuthority(Config(profile="test"),trust,clock=clock)
                        authority=StaffAuthority(store,trust,issuer,clock=clock)
                        tokens=[];members=[]
                        for _ in range(2):
                            subject=new_id();members.append(seed_test_operator(store,trust,scope,subject,new_id(),2000))
                            tokens.append(issuer.issue(subject," ".join(ADMIN_ACTIONS)).access)
                        program=Programs(authority);rooms=[new_id(),new_id()];items=[]
                        for i,room in enumerate(rooms):
                            self.assertEqual(program.room(tokens[0],scope,room,f"Synthetic room {i+1}",50),"created")
                            app,item=new_id(),new_id()
                            self.assertEqual(program.apply(tokens[1],scope,app,f"Synthetic panel {i+1}","Fixture description",60),"pending")
                            self.assertEqual(program.review(tokens[0],scope,app,True),"approved")
                            start,end=("09","10") if i==0 else ("10","11")
                            self.assertEqual(program.schedule(tokens[0],scope,item,app,room,f"2027-01-01T{start}:00:00.000Z",f"2027-01-01T{end}:00:00.000Z"),"scheduled")
                            items.append(item)
                        self.assertEqual(program.publish(tokens[0],scope,items[0],0),"published")
                        vendors=Vendors(authority);vp,v1,v2=new_id(),new_id(),new_id()
                        self.assertEqual(vendors.pool(tokens[0],scope,vp,"Synthetic free booths",2,0),"created")
                        self.assertEqual(vendors.apply(tokens[1],scope,v1,vp,"Synthetic approved artist","artist",1),"pending")
                        self.assertEqual(vendors.review(tokens[0],scope,v1,True),"approved")
                        self.assertEqual(vendors.publish(tokens[0],scope,v1),"published")
                        self.assertEqual(vendors.apply(tokens[1],scope,v2,vp,"Synthetic pending dealer","dealer",1),"pending")
                        stock=Inventory(authority);work=Workboard(authority)
                        self.assertEqual(stock.create(tokens[0],scope,new_id(),dept,"Synthetic radios",3),"created")
                        self.assertEqual(work.create_task(tokens[0],scope,new_id(),dept,members[1],"Synthetic restricted task"),"assigned")
                        self.assertEqual(work.announce(tokens[0],scope,new_id(),"Synthetic notice","Internal <script>fixture</script>"),"published")
                        cert,key=root/"cert.pem",root/"key.pem"
                        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-views","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
                        tls=TlsServerPolicy(cert,key);ctx=ssl.create_default_context(cafile=str(cert));client_tls=TlsClientPolicy(ca_file=cert)
                        with PublicProgramServer(PublicProgramProvider(staff_root,profile="test"),tls,profile="test") as pub_server,LogisticsServer(LogisticsProvider(staff_root,trust,issuer,profile="test",clock=clock),tls,profile="test") as ops_server:
                            pub_thread=Thread(target=pub_server.serve_forever,daemon=True);ops_thread=Thread(target=ops_server.serve_forever,daemon=True)
                            pub_thread.start();ops_thread.start()
                            try:
                                public=PublicStaffClient(f"https://127.0.0.1:{pub_server.server_port}",client_tls,profile="test",scopes=(web_scope,))
                                ops=StaffOperationsClient(f"https://127.0.0.1:{ops_server.server_port}",client_tls,profile="test")
                                sessions=StaffSessions(ops,profile="test",clock=clock)
                                secret=sessions.open(SecretValue(tokens[1].encode()),web_scope)
                                cookie=sessions.cookie(secret);self.assertIn("HttpOnly",cookie);self.assertIn("SameSite=Strict",cookie);self.assertIn("Secure",cookie)
                                runtime=WebsiteRuntime(Config(profile="test"));runtime.start()
                                try:
                                    with LocalServer(0,runtime,tls,assets,staff_public=public,staff_sessions=sessions) as web:
                                        thread=Thread(target=web.serve_forever,daemon=True);thread.start()
                                        def get(path,cookie=None):
                                            req=urllib.request.Request(f"https://127.0.0.1:{web.server_port}"+path,headers={} if cookie is None else {"Cookie":cookie})
                                            try:
                                                with urllib.request.urlopen(req,context=ctx,timeout=4) as r:return r.status,r.read()
                                            except urllib.error.HTTPError as exc:return exc.code,exc.read()
                                        try:
                                            status,page=get("/schedule");self.assertEqual(status,200)
                                            self.assertIn(b"Synthetic panel 1",page);self.assertNotIn(b"Synthetic panel 2",page)
                                            status,public_panels=get("/panels");self.assertEqual(status,200)
                                            self.assertIn(b"Synthetic panel 1",public_panels);self.assertNotIn(b"Synthetic panel 2",public_panels)
                                            status,public_vendors=get("/vendors");self.assertEqual(status,200)
                                            self.assertIn(b"Synthetic approved artist",public_vendors);self.assertNotIn(b"Synthetic pending dealer",public_vendors)

                                            self.assertIn(b"2027-01-01 03:00 CST",page)
                                            self.assertIn(b"2027-01-01 09:00 UTC",get("/schedule?zone=UTC")[1])
                                            self.assertEqual(get("/schedule?room=Synthetic+room+1")[0],200)
                                            self.assertEqual(get("/schedule?room=unknown")[0],400)
                                            self.assertEqual(get("/staff/operations")[0],403)
                                            self.assertEqual(get("/staff/operations","lfc_attendee_session=fixture")[0],403)
                                            status,page=get("/staff/operations",cookie.split(";",1)[0]);self.assertEqual(status,200)
                                            self.assertIn(b"Synthetic restricted task",page);self.assertIn(b"Synthetic radios",page)
                                            self.assertIn(b"&lt;script&gt;fixture&lt;/script&gt;",page)
                                            self.assertNotIn(secret.encode(),page);self.assertNotIn(tokens[1].encode(),page)
                                            self.assertEqual(authority.offboard(tokens[0],scope,members[1]),"offboarded")
                                            status,page=get("/staff/operations",cookie.split(";",1)[0]);self.assertEqual(status,503)
                                            self.assertNotIn(b"Synthetic restricted task",page)
                                            sessions.revoke(secret);self.assertEqual(get("/staff/operations",cookie.split(";",1)[0])[0],403)
                                            self.assertEqual(program.cancel(tokens[0],scope,items[0],1),"cancelled")
                                            self.assertNotIn(b"Synthetic panel 1",get("/schedule")[1])
                                            pub_server.shutdown();pub_thread.join(3);pub_server.server_close()
                                            status,page=get("/schedule");self.assertEqual(status,503)
                                            self.assertIn(b"Schedule unavailable",page)
                                        finally:web.shutdown();thread.join(3)
                                finally:runtime.stop()
                            finally:
                                if pub_thread.is_alive():pub_server.shutdown();pub_thread.join(3)
                                ops_server.shutdown();ops_thread.join(3)

        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(StaffViews))
        return 0 if result.wasSuccessful() else 1


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute(),Path(sys.argv[2]).absolute()))
