"""Exact Staff014.36 with real local Website HTTPS form entry points."""
from pathlib import Path
from threading import Thread
import json,ssl,subprocess,sys,tempfile,urllib.request,urllib.error
from urllib.parse import urlencode
from round4_workboard_provider_witness import verify_source

ROOT=Path(__file__).resolve().parents[1]
STAFF_TREE="586e125a917ee71608a6352c425d30796b724893"

def main(staff,foundation):
    count=verify_source(staff,STAFF_TREE)
    sys.path[:0]=[str(staff/"src"),str(ROOT/"src")]
    from website.bootstrap import verified_foundation
    with verified_foundation(foundation) as (_,assets):
        from round4_application_receipts import Forms
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.security import SecretValue,TlsServerPolicy,TlsClientPolicy
        from lfc_foundation.values import new_id,parse_id
        from staff_system.domain import EventScope,StaffRepository,migrate
        from staff_system.identity import seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.console import ConsoleProvider,ConsoleServer
        from staff_system.logistics.provider import LogisticsProvider
        from staff_system.logistics.server import LogisticsServer
        from website.editorial.authority import Scope
        from website.integration.console import ConsoleClient
        from website.integration.staff import StaffOperationsClient
        from website.integration.staff_sessions import StaffSessions
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer
        owning=json.loads((staff/"src/staff_system/console/console-v1.json").read_text())
        consumer=json.loads((ROOT/"src/website/integration/staff-console-v1.json").read_text())
        for key in ("authentication","method","path","profile","provider","session_context_fields"):
            assert owning[key]==consumer[key]
        for cmd in ("session-info","panel-apply","panel-review","vendor-pool","vendor-apply","vendor-review"):
            assert owning["commands"][cmd]==consumer["commands"][cmd]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);sr=root/"staff";cert,key=root/"cert.pem",root/"key.pem"
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-application","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
            tls=TlsServerPolicy(cert,key);client_tls=TlsClientPolicy(ca_file=cert)
            clock=lambda:1000
            trust=TrustPolicy("https://staff.synthetic.invalid","lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
            issuer=SyntheticAuthority(Config(profile="test"),trust,clock=clock)
            with LocalStore(StoreConfig(sr,"LFC-Staff-System","test")) as store:
                migrate(store);repo=StaffRepository(store);org,con,venue,event=(new_id() for _ in range(4))
                scope=EventScope(org,event);web_scope=Scope(org,event)
                repo.create_organization(org,"Synthetic org");repo.create_convention(org,con,"Synthetic con");repo.create_venue(org,venue,"Synthetic venue")
                repo.create_edition(scope,con,venue,"Synthetic event","2027-01-01T00:00:00.000Z","2027-01-03T00:00:00.000Z");repo.transition(scope,0,"published")
                tokens=[]
                for _ in range(2):
                    subject=new_id();seed_test_operator(store,trust,scope,subject,new_id(),2000)
                    tokens.append(SecretValue(issuer.issue(subject," ".join(ADMIN_ACTIONS)).access.encode()))
                with ConsoleServer(ConsoleProvider(sr,trust,issuer,profile="test",clock=clock),tls,profile="test") as cs,LogisticsServer(LogisticsProvider(sr,trust,issuer,profile="test",clock=clock),tls,profile="test") as os:
                    threads=[Thread(target=s.serve_forever,daemon=True) for s in (cs,os)]
                    for t in threads:t.start()
                    try:
                        console=ConsoleClient(f"https://127.0.0.1:{cs.server_port}",client_tls,profile="test")
                        ops=StaffOperationsClient(f"https://127.0.0.1:{os.server_port}",client_tls,profile="test")
                        pool=new_id()
                        assert console.call(tokens[0],web_scope,"vendor-pool",{"pool":pool,"name":"Synthetic booths","capacity":2,"fee":1000})=={"state":"created"}
                        sessions=StaffSessions(ops,profile="test",clock=clock,console=console)
                        cookie=sessions.cookie(sessions.open(tokens[1],web_scope)).split(";",1)[0]
                        runtime=WebsiteRuntime(Config(profile="test"));runtime.start()
                        try:
                            with LocalServer(0,runtime,tls,assets,staff_sessions=sessions) as site:
                                thread=Thread(target=site.serve_forever,daemon=True);thread.start()
                                try:
                                    origin=f"https://127.0.0.1:{site.server_port}";url=origin+"/staff/console/applications"
                                    opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))))
                                    def request(form=None):
                                        headers={"Cookie":cookie}
                                        if form is not None:headers.update({"Origin":origin,"Content-Type":"application/x-www-form-urlencoded"})
                                        req=urllib.request.Request(url,data=urlencode(form).encode() if form is not None else None,headers=headers)
                                        try:
                                            with opener.open(req,timeout=5) as r:return r.status,r.read()
                                        except urllib.error.HTTPError as e:return e.code,e.read()
                                    status,html=request();assert status==200
                                    forms=Forms(html).forms
                                    panel=forms["panel-apply"];vendor=forms["vendor-apply"]
                                    p={"csrf":panel["csrf"]["value"],"command":"panel-apply","application":panel["application"]["value"],"title":"Synthetic panel","description":"Fixture only","minutes":"60"}
                                    v={"csrf":vendor["csrf"]["value"],"command":"vendor-apply","application":vendor["application"]["value"],"pool":pool,"name":"Synthetic artist","kind":"artist","booths":"1"}
                                    assert p["application"]!=v["application"]
                                    assert all(str(parse_id(f["application"]))==f["application"] for f in (p,v))
                                    for form in (p,v):
                                        status,html=request(form)
                                        assert status==200 and b'aria-label="Application receipt"' in html and form["application"].encode() in html and b"<strong>pending</strong>" in html
                                    print("PASS actual browser form references and owning pending receipts")
                                    for form,cmd in ((p,"panel-review"),(v,"vendor-review")):
                                        assert console.call(tokens[0],web_scope,cmd,{"application":form["application"],"approve":True})=={"state":"approved"}
                                    assert repo.transition(scope,1,"closed")=="updated"
                                    baseline=store.connection.execute("SELECT * FROM vendor_allocations").fetchall()
                                    for form in (p,v):
                                        status,html=request(form)
                                        assert status==200 and b"<strong>approved</strong>" in html and form["application"].encode() in html
                                    print("PASS exact browser retry after closure returns actual approved receipts")
                                    assert request(dict(p,application="invalid"))[0]==400
                                    assert request(dict(p,title="Changed"))[0]==403
                                    status,html=request(dict(v,booths="2"));assert status==200 and b"<strong>unavailable</strong>" in html and b"No new submission confirmed" in html
                                    assert store.connection.execute("SELECT count(*) FROM panel_applications").fetchone()[0]==1
                                    assert store.connection.execute("SELECT count(*) FROM vendor_applications").fetchone()[0]==1
                                    assert store.connection.execute("SELECT * FROM vendor_allocations").fetchall()==baseline
                                    print("PASS malformed and changed requests create no duplicate or changed allocation")
                                finally:site.shutdown();thread.join(5)
                        finally:runtime.stop()
                    finally:
                        for s in (cs,os):s.shutdown()
                        for t in threads:t.join(5)
    print("Verified exact Staff source blobs:",count)
if __name__=="__main__":main(*(Path(x).resolve(strict=True) for x in sys.argv[1:]))
