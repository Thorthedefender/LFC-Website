"""Exact current Staff/Reg source and actual local HTTPS browser refund receipt.

Only synthetic fixture stores/identities; no real financial rails, native
installation, external access, or change to historical package admission.
"""
from contextlib import ExitStack
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode
import json,ssl,subprocess,sys,tempfile,urllib.request,urllib.error

from round4_workboard_provider_witness import verify_source

ROOT=Path(__file__).resolve().parents[1]
STAFF_TREE="586e125a917ee71608a6352c425d30796b724893"
REG_TREE="e13cfda3201fb169ce496f080582af7abed1572d"


def main(staff,reg,foundation):
    counts=(verify_source(staff,STAFF_TREE),verify_source(reg,REG_TREE))
    def read(path):return json.loads(path.read_bytes())
    own=read(staff/"src/staff_system/console/console-v1.json")
    web=read(ROOT/"src/website/integration/staff-console-v1.json")
    for key in ("authentication","method","path","profile","provider","session_context_fields"):
        assert own[key]==web[key]
    for cmd in ("desk","session-info"):assert own["commands"][cmd]==web["commands"][cmd]
    own=read(reg/"src/reg_system/desk/desk-v1.json")
    relay=read(staff/"src/staff_system/integration/reg-desk-v1.2.json")
    for action in ("refund-request","refund-approve","refund-execute"):
        route="/staff/v1/orgs/{org_id}/events/{event_id}/"+action+"/{resource_id}"
        assert own["paths"][route]==relay["paths"][route]
    for schema in ("Refund","Status","Empty"):assert own["components"]["schemas"][schema]==relay["components"]["schemas"][schema]
    assert (staff/"src/staff_system/integration/event-reference-v1.json").read_bytes()==(reg/"src/reg_system/integration/event-reference-v1.json").read_bytes()
    sys.path[:0]=[str(staff/"src"),str(reg/"src"),str(ROOT/"src")]
    from website.bootstrap import verified_foundation
    with verified_foundation(foundation) as (_,assets),tempfile.TemporaryDirectory() as tmp,ExitStack() as stack:
        from round4_application_receipts import Forms
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority,SubjectBinding
        from lfc_foundation.permissions import Grant
        from lfc_foundation.security import SecretValue,TlsServerPolicy,TlsClientPolicy
        from lfc_foundation.values import new_id,parse_id
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from staff_system.domain import EventScope,StaffRepository,migrate
        from staff_system.identity import seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.integration import EventReferenceProvider,ServiceDirectory,ReferenceServer
        from staff_system.integration.desk_client import RegDeskClient
        from staff_system.console import ConsoleProvider,ConsoleServer
        from staff_system.logistics.provider import LogisticsProvider
        from staff_system.logistics.server import LogisticsServer
        from reg_system.domain import EventScope as RegScope,RegRepository,migrate as reg_migrate
        from reg_system.integration import StaffEventClient
        from reg_system.catalog import CatalogAdmin,CatalogStaffDirectory,CatalogSales
        from reg_system.identity import AttendeeAuthority
        from reg_system.orders import Orders
        from reg_system.payments import SyntheticRail,Settlement,Checkout
        from reg_system.desk import DeskProvider,DeskServer
        from website.editorial.authority import Scope
        from website.integration.console import ConsoleClient
        from website.integration.staff import StaffOperationsClient
        from website.integration.staff_sessions import StaffSessions
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer

        root=Path(tmp);sr=root/"staff";rr=root/"reg";now=1800000000;clock=lambda:now
        cert,key=root/"cert.pem",root/"key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-refund","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
        tls=TlsServerPolicy(cert,key);client_tls=TlsClientPolicy(ca_file=cert)
        org,con,venue,event,service_subject,service_actor=(new_id() for _ in range(6))
        scope=EventScope(org,event);regscope=RegScope(org,event);webscope=Scope(org,event)
        st=TrustPolicy("https://staff.synthetic.invalid","lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
        rt=TrustPolicy(st.issuer,"lfc-reg-api","staff",staff_acr=st.staff_acr)
        si=SyntheticAuthority(Config(profile="test"),st,clock=clock);ri=SyntheticAuthority(Config(profile="test"),rt,clock=clock)
        subjects=[new_id(),new_id()];actors=[new_id(),new_id()]
        with LocalStore(StoreConfig(sr,"LFC-Staff-System","test")) as store:
            migrate(store);repo=StaffRepository(store);repo.create_organization(org,"Synthetic org");repo.create_convention(org,con,"Synthetic con");repo.create_venue(org,venue,"Synthetic venue")
            repo.create_edition(scope,con,venue,"Synthetic event","2027-01-15T00:00:00.000Z","2027-01-16T00:00:00.000Z");repo.transition(scope,0,"published")
            for subject,actor in zip(subjects,actors,strict=True):seed_test_operator(store,st,scope,subject,actor,now+1000)
        actions=("reg.catalog.manage","reg.refund.request","reg.refund.execute")
        stokens=[SecretValue(si.issue(s," ".join(ADMIN_ACTIONS)).access.encode()) for s in subjects]
        rtokens=[SecretValue(ri.issue(s," ".join(actions)).access.encode()) for s in subjects]
        mapping=dict(zip(subjects,actors,strict=True))
        class Directory:
            def resolve(self,issuer,subject):return SubjectBinding(mapping[subject],"staff",True) if issuer==rt.issuer and subject in mapping else None
        grants=tuple(Grant(a,"staff",org,event,action,"allow",now+1000) for a in actors for action in actions)
        def server(value):
            stack.enter_context(value);thread=Thread(target=value.serve_forever,daemon=True);thread.start()
            def stop():value.shutdown();thread.join(5)
            stack.callback(stop)
            return f"https://127.0.0.1:{value.server_port}"
        service_trust=TrustPolicy("https://service.synthetic.invalid","lfc-staff-api","service")
        service_issuer=SyntheticAuthority(Config(profile="test"),service_trust,clock=clock)
        reference=EventReferenceProvider(sr,service_trust,service_issuer,ServiceDirectory(service_trust.issuer,service_subject,service_actor),(Grant(service_actor,"service",org,event,"staff.event.reference","allow",now+500),),profile="test",clock=clock)
        service_token=SecretValue(service_issuer.issue(service_subject,"staff.event.reference").access.encode())
        staff_client=StaffEventClient(server(ReferenceServer(reference,tls,profile="test")),lambda:service_token,client_tls,profile="test")
        at=TrustPolicy("https://attendee.synthetic.invalid","lfc-reg-api","attendee")
        ai=SyntheticAuthority(Config(profile="test"),at,clock=clock)
        class AttendeeProof:
            def inspect(self,token):
                claims=ai.inspect(token);claims["lfc_account_verified"]=True;return claims
        signing=Ed25519PrivateKey.generate();public=signing.public_key().public_bytes_raw()
        rail=SyntheticRail(root/"rail",SecretValue(signing.private_bytes_raw()),profile="test")
        with LocalStore(StoreConfig(rr,"LFC-Reg-System","test")) as rs:
            reg_migrate(rs);repo=RegRepository(rs);repo.refresh_event(regscope,staff_client,"2027-01-15T00:00:00.000Z")
            catalog=CatalogAdmin(rs,rt,ri,CatalogStaffDirectory(rt.issuer,subjects[0],actors[0]),(Grant(actors[0],"staff",org,event,"reg.catalog.manage","allow",now+1000),),clock=clock)
            pool,tier,hold,cart,order,payment=(new_id() for _ in range(6));catalog.pool(rtokens[0].reveal_text(),regscope,pool,"Synthetic pool",2)
            catalog.tier(rtokens[0].reveal_text(),regscope,tier,pool,"Synthetic tier",1000,"2027-01-01T00:00:00.000Z","2027-04-01T00:00:00.000Z","verified-attendee")
            catalog.fee_policy(rtokens[0].reveal_text(),regscope,1,0,0)
            buyer=AttendeeAuthority(rs,at,AttendeeProof(),clock=clock);token=ai.issue(new_id(),"reg.attendee.read-self reg.order.read-self").access
            actor=buyer.onboard(token);session=buyer.open_session(token,"website-attendee")
            repo.create_profile(regscope,new_id(),actor,"Synthetic attendee","2027-12-01T00:00:00.000Z","2027-01-01T00:00:00.000Z")
            sales=CatalogSales(rs,buyer,staff_client,clock=clock);orders=Orders(rs,buyer,staff_client,clock=clock)
            assert sales.reserve(session.secret,token,session.client,regscope,hold,tier,1)["status"]=="held"
            assert orders.create_cart(session.secret,token,session.client,regscope,cart)=="created"
            assert orders.add(session.secret,token,session.client,regscope,cart,hold)=="added"
            assert orders.checkout(session.secret,token,session.client,regscope,cart,order)["state"]=="pending"
            pay=Checkout(rs,buyer,Settlement(rs,public,profile="test"),rail,staff_client,clock=clock)
            assert pay.pay(session.secret,token,session.client,regscope,order,payment)["state"]=="captured"
        dp=DeskProvider(rr,rt,ri,Directory(),grants,staff_client,None,rail,public,profile="test",clock=clock)
        relay_client=RegDeskClient(server(DeskServer(dp,tls,profile="test")),client_tls,profile="test",api_version="1.2.0")
        gateway=ConsoleProvider(sr,st,si,profile="test",clock=clock,reg_trust=rt,reg_introspector=ri,reg_client=relay_client)
        console=ConsoleClient(server(ConsoleServer(gateway,tls,profile="test")),client_tls,profile="test")
        ops=StaffOperationsClient(server(LogisticsServer(LogisticsProvider(sr,st,si,profile="test",clock=clock),tls,profile="test")),client_tls,profile="test")
        sessions=StaffSessions(ops,profile="test",clock=clock,console=console)
        cookies=[sessions.cookie(sessions.open(a,webscope,b)).split(";",1)[0] for a,b in zip(stokens,rtokens,strict=True)]
        runtime=WebsiteRuntime(Config(profile="test"));runtime.start();stack.callback(runtime.stop)
        origin=server(LocalServer(0,runtime,tls,assets,staff_sessions=sessions));url=origin+"/staff/console/desk"
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=str(cert))))
        def request(form=None,index=0):
            headers={"Cookie":cookies[index]}
            if form is not None:headers.update({"Origin":origin,"Content-Type":"application/x-www-form-urlencoded"})
            r=urllib.request.Request(url,data=urlencode(form).encode() if form is not None else None,headers=headers)
            try:
                with opener.open(r,timeout=6) as response:return response.status,response.read()
            except urllib.error.HTTPError as exc:return exc.code,exc.read()
        code,html=request();assert code==200
        fields=Forms(html).forms["desk-refund-request"]
        ref=fields["request_id"]["value"];assert str(parse_id(ref))==ref
        form={"csrf":fields["csrf"]["value"],"command":"desk-refund-request","request_id":ref,"payment_id":payment,"amount_minor":"1000"}
        # Commit through the real relay, then lose exactly one response
        # between the Staff HTTP client and the Website page.
        original=console.call;lost=[False]
        def lose(staff,scope,command,body,reg=None):
            result=original(staff,scope,command,body,reg)
            if command=="desk" and body["action"]=="refund-request" and not lost[0]:
                lost[0]=True;raise RuntimeError("fixture lost response")
            return result
        console.call=lose
        try:
            code,html=request(form);assert code==503 and b"reuse the same saved request reference" in html
        finally:console.call=original
        assert lost[0]
        def receipt(expected):
            code,html=request(form);assert code==200
            assert b'aria-label="Synthetic refund request receipt"' in html and ref.encode() in html and b"<strong>"+expected.encode()+b"</strong>" in html
            fields=Forms(html).forms["desk-refund-request"]
            for k in ("request_id","payment_id","amount_minor"):assert fields[k]["value"]==form[k]
            assert all(t.reveal_bytes() not in html for t in stokens+rtokens)
        receipt("requested")
        print("PASS lost HTTPS request response recovers exact requested record and form references")
        def desk(index,action):
            return console.call(stokens[index],webscope,"desk",{"action":action,"resource":ref,"body":{},"operation_id":new_id()},rtokens[index])
        assert desk(0,"refund-approve")=={"delivery":"responded","result":{"status":"denied"}}
        assert desk(1,"refund-approve")=={"delivery":"responded","result":{"status":"approved"}}
        receipt("approved")
        assert desk(0,"refund-execute")=={"delivery":"responded","result":{"status":"settled"}}
        receipt("settled")
        print("PASS independent two-party TEST approval and full settlement are reflected in exact browser receipt")
        status,other=request(index=1);assert status==200
        csrf=Forms(other).forms["desk-refund-request"]["csrf"]["value"]
        status,other=request({**form,"csrf":csrf},index=1);assert status==200 and b"<strong>unavailable</strong>" in other
        status,changed=request({**form,"amount_minor":"999"});assert status==200 and b"<strong>conflict</strong>" in changed
        assert request({**form,"request_id":"invalid"})[0]==400
        with LocalStore(StoreConfig(rr,"LFC-Reg-System","test")) as rs:
            assert rs.connection.execute("SELECT count(*) FROM refund_requests").fetchone()[0]==1
            assert rs.connection.execute("SELECT count(*) FROM ledger_postings").fetchone()[0]==4
            assert rs.connection.execute("SELECT captured_minor,refunded_minor,state FROM payment_intents WHERE id=?",(payment,)).fetchone()==(1000,1000,"refunded")
            assert Settlement(rs,public,profile="test").reconcile(rail.events())["reconciled"]
        print("PASS changed reference facts or other requester never duplicate synthetic refund or postings")
    print("Verified exact Staff/Reg source blobs:",*counts)


if __name__=="__main__":main(*(Path(x).resolve(strict=True) for x in sys.argv[1:]))
