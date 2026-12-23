"""Actual unified staff browser-style console/API against independent Staff and Reg artifacts."""
from pathlib import Path
from hashlib import sha256
from zipfile import ZipFile
from html.parser import HTMLParser
from urllib.parse import urlencode
import json,sys,tempfile,subprocess,ssl,urllib.request,urllib.error,unittest,os,re
from threading import Thread
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from website.bootstrap import verified_foundation


class CSRF(HTMLParser):
    def __init__(self,raw):
        super().__init__();self.token=None;self.feed(raw.decode())
    def handle_starttag(self,tag,attrs):
        fields=dict(attrs)
        if tag=="input" and fields.get("name")=="csrf":self.token=fields.get("value")


def run(candidate,staff_package,reg_package):
    pin=json.loads((ROOT/"src/website/integration/staff-console-pin.json").read_text())
    assert sha256(staff_package.read_bytes()).hexdigest()==pin["artifact_sha256"]
    with ZipFile(staff_package) as archive:
        raw=archive.read("staff_system/console/console-v1.json")
        assert sha256(raw).hexdigest()==pin["contract_sha256"] and raw==(ROOT/"src/website/integration/staff-console-v1.json").read_bytes()
        reg_pin=json.loads(archive.read("staff_system/integration/reg-privacy-pin.json"))
        assert sha256(reg_package.read_bytes()).hexdigest()==reg_pin["artifact_sha256"]
    with verified_foundation(candidate) as (_,assets):
        sys.path.insert(0,str(staff_package));sys.path.insert(0,str(reg_package))
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority,SubjectBinding
        from lfc_foundation.permissions import Grant
        from lfc_foundation.security import SecretValue,TlsClientPolicy,TlsServerPolicy
        from lfc_foundation.values import new_id
        from staff_system.domain import EventScope,StaffRepository,DomainError,migrate
        from staff_system.identity import StaffAuthority,seed_test_operator,Invitations
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.integration import EventReferenceProvider,ServiceDirectory,ReferenceServer
        from staff_system.integration.desk_client import RegDeskClient
        from staff_system.logistics.provider import LogisticsProvider
        from staff_system.logistics.workboard import Workboard
        from staff_system.operations.shifts import Shifts
        from staff_system.program import Programs
        from staff_system.vendors import Vendors
        from staff_system.logistics.server import LogisticsServer
        from staff_system.console import ConsoleProvider,ConsoleServer
        from reg_system.domain import EventScope as RegScope,RegRepository,migrate as reg_migrate
        from reg_system.integration import StaffEventClient
        from reg_system.catalog import CatalogAdmin,CatalogStaffDirectory,CatalogSales
        from reg_system.identity import AttendeeAuthority
        from reg_system.orders import Orders
        from reg_system.payments import SyntheticRail,Settlement,Checkout
        from reg_system.badges import Badges
        from reg_system.badges.credential import BadgeCredential
        from reg_system.desk import DeskProvider,DeskServer
        from reg_system.portal.domain import Portal
        from website.integration.console import ConsoleClient
        from website.integration.staff import StaffOperationsClient
        from website.integration.staff_sessions import StaffSessions
        from website.editorial.authority import Scope
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer

        class ConsoleIntegration(unittest.TestCase):
            def test_staff_console_browser_forms(self):
                with tempfile.TemporaryDirectory() as d:
                    root=Path(d);staff_root=root/"staff";reg_root=root/"reg";now=1800000000
                    org,con,venue,e1,e2,service_subject,service_actor=[new_id() for _ in range(7)]
                    scope=EventScope(org,e1);regscope=RegScope(org,e1)
                    staff_trust=TrustPolicy("https://staff.synthetic.invalid","lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
                    reg_trust=TrustPolicy(staff_trust.issuer,"lfc-reg-api","staff",staff_acr=staff_trust.staff_acr)
                    staff_issuer=SyntheticAuthority(Config(profile="test"),staff_trust,clock=lambda:now)
                    reg_issuer=SyntheticAuthority(Config(profile="test"),reg_trust,clock=lambda:now)
                    service_trust=TrustPolicy("https://service.synthetic.invalid","lfc-staff-api","service")
                    service_issuer=SyntheticAuthority(Config(profile="test"),service_trust,clock=lambda:now)
                    cert,key=root/"ca.pem",root/"key.pem"
                    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-desk","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
                    tls=TlsClientPolicy(ca_file=cert)
                    with LocalStore(StoreConfig(staff_root,"LFC-Staff-System","test")) as staff:
                        migrate(staff);r=StaffRepository(staff);r.create_organization(org,"Synthetic org")
                        r.create_convention(org,con,"Synthetic convention");r.create_venue(org,venue,"Synthetic venue")
                        for event in (e1,e2):
                            r.create_edition(EventScope(org,event),con,venue,"Synthetic event","2027-01-15T00:00:00.000Z","2027-01-16T00:00:00.000Z")
                            r.transition(EventScope(org,event),0,"published")
                        subjects=[new_id(),new_id()];actors=[new_id(),new_id()]
                        members=[seed_test_operator(staff,staff_trust,scope,subject,actor,now+1000) for subject,actor in zip(subjects,actors,strict=True)]
                        dept=new_id();r.create_department(scope,dept,"Synthetic Operations")
                        authority=StaffAuthority(staff,staff_trust,staff_issuer,clock=lambda:now)
                        reg_actions=("reg.catalog.manage","reg.attendee.lookup","reg.registration.manage","reg.badge.checkin","reg.badge.reprint","reg.finance.read","reg.refund.request","reg.refund.execute","reg.export.private")
                        staff_tokens=[SecretValue(staff_issuer.issue(s," ".join(ADMIN_ACTIONS)).access.encode()) for s in subjects]
                        reg_tokens=[SecretValue(reg_issuer.issue(s," ".join(reg_actions)).access.encode()) for s in subjects]
                        room,panel,vendor_pool,vendor_app=(new_id() for _ in range(4))
                        admin,applicant=(t.reveal_text() for t in staff_tokens)
                        shift=new_id();assert Shifts(authority).create(admin,scope,shift,dept,"Synthetic reviewed shift","2027-01-15T09:00:00.000Z","2027-01-15T11:00:00.000Z",4)=="created"
                        task=new_id();assert Workboard(authority).create_task(admin,scope,task,dept,members[0],"Synthetic browser task")=="assigned"
                        pg=Programs(authority);vd=Vendors(authority)
                        assert pg.room(admin,scope,room,"Synthetic browser room",30)=="created"
                        assert pg.apply(applicant,scope,panel,"Synthetic browser panel","Test only",60)=="pending"
                        assert vd.pool(admin,scope,vendor_pool,"Synthetic booth",2,0)=="created"
                        assert vd.apply(applicant,scope,vendor_app,vendor_pool,"Synthetic browser vendor","artist",1)=="pending"

                        mapping=dict(zip(subjects,actors,strict=True))
                        class Directory:
                            def resolve(self,issuer,subject):return SubjectBinding(mapping[subject],"staff",True) if issuer==reg_trust.issuer and subject in mapping else None
                        grants=tuple(Grant(a,"staff",org,e1,action,"allow",now+1000) for a in actors for action in reg_actions)
                        reference=EventReferenceProvider(staff_root,service_trust,service_issuer,ServiceDirectory(service_trust.issuer,service_subject,service_actor),(Grant(service_actor,"service",org,e1,"staff.event.reference","allow",now+500),),profile="test",clock=lambda:now)
                        service_token=SecretValue(service_issuer.issue(service_subject,"staff.event.reference").access.encode())
                        with ReferenceServer(reference,TlsServerPolicy(cert,key),profile="test") as ref:
                            ref_thread=Thread(target=ref.serve_forever,daemon=True);ref_thread.start()
                            try:
                                staff_client=StaffEventClient(f"https://127.0.0.1:{ref.server_port}",lambda:service_token,tls,profile="test")
                                buyer_trust=TrustPolicy("https://attendee.synthetic.invalid","lfc-reg-api","attendee")
                                buyer_issuer=SyntheticAuthority(Config(profile="test"),buyer_trust,clock=lambda:now)
                                class BuyerProof:
                                    def inspect(self,token):
                                        claims=buyer_issuer.inspect(token);claims["lfc_account_verified"]=True;return claims
                                sign=Ed25519PrivateKey.generate()
                                rail=SyntheticRail(root/"rail",SecretValue(sign.private_bytes_raw()),profile="test")
                                badge_key=Ed25519PrivateKey.generate()
                                credential=BadgeCredential(SecretValue(badge_key.private_bytes_raw()),badge_key.public_key().public_bytes_raw(),profile="test")
                                with LocalStore(StoreConfig(reg_root,"LFC-Reg-System","test")) as rs:
                                    reg_migrate(rs);reg_repo=RegRepository(rs)
                                    reg_repo.refresh_event(regscope,staff_client,"2027-01-15T00:00:00.000Z")
                                    catalog=CatalogAdmin(rs,reg_trust,reg_issuer,CatalogStaffDirectory(reg_trust.issuer,subjects[0],actors[0]),(Grant(actors[0],"staff",org,e1,"reg.catalog.manage","allow",now+1000),),clock=lambda:now)
                                    pool,tier=new_id(),new_id()
                                    catalog.pool(reg_tokens[0].reveal_text(),regscope,pool,"Synthetic pool",2)
                                    catalog.tier(reg_tokens[0].reveal_text(),regscope,tier,pool,"Synthetic tier",1000,"2027-01-01T00:00:00.000Z","2027-02-01T00:00:00.000Z","verified-attendee")
                                    catalog.fee_policy(reg_tokens[0].reveal_text(),regscope,1,0,0)
                                    buyer=AttendeeAuthority(rs,buyer_trust,BuyerProof(),clock=lambda:now)
                                    token=buyer_issuer.issue(new_id(),"reg.attendee.read-self reg.order.read-self").access
                                    buyer_actor=buyer.onboard(token);session=buyer.open_session(token,"website-attendee")
                                    attendee=new_id();reg_repo.create_profile(regscope,attendee,buyer_actor,"Synthetic attendee","2027-12-01T00:00:00.000Z","2027-01-01T00:00:00.000Z")
                                    sales=CatalogSales(rs,buyer,staff_client,clock=lambda:now)
                                    hold,cart,order,payment=[new_id() for _ in range(4)]
                                    self.assertEqual(sales.reserve(session.secret,token,session.client,regscope,hold,tier,1)["status"],"held")
                                    orders=Orders(rs,buyer,staff_client,clock=lambda:now)
                                    orders.create_cart(session.secret,token,session.client,regscope,cart);orders.add(session.secret,token,session.client,regscope,cart,hold)
                                    self.assertEqual(orders.checkout(session.secret,token,session.client,regscope,cart,order)["state"],"pending")
                                    checkout=Checkout(rs,buyer,Settlement(rs,sign.public_key().public_bytes_raw(),profile="test"),rail,staff_client,clock=lambda:now)
                                    self.assertEqual(checkout.pay(session.secret,token,session.client,regscope,order,payment)["state"],"captured")
                                    badge=Badges(rs,buyer,None,staff_client,credential,clock=lambda:now).issue(session.secret,token,session.client,regscope,order,hold,1)
                                    privacy_request=new_id()
                                    self.assertEqual(Portal(buyer,clock=lambda:now).privacy(session.secret,token,session.client,regscope,attendee,privacy_request,"delete-review")["status"],"pending")


                                provider=DeskProvider(reg_root,reg_trust,reg_issuer,Directory(),grants,staff_client,credential,rail,sign.public_key().public_bytes_raw(),profile="test",clock=lambda:now)
                                with DeskServer(provider,TlsServerPolicy(cert,key),profile="test") as desk_server:
                                    thread=Thread(target=desk_server.serve_forever,daemon=True);thread.start()
                                    try:
                                        rd=RegDeskClient(f"https://127.0.0.1:{desk_server.server_port}",tls,profile="test",api_version="1.2.0")
                                        gateway=ConsoleProvider(staff_root,staff_trust,staff_issuer,profile="test",clock=lambda:now,reg_trust=reg_trust,reg_introspector=reg_issuer,reg_client=rd,
                                            incident_keys={(org,e1):SecretValue(os.urandom(32))})
                                        ops=LogisticsProvider(staff_root,staff_trust,staff_issuer,profile="test",clock=lambda:now)
                                        with ConsoleServer(gateway,TlsServerPolicy(cert,key),profile="test") as console_server,LogisticsServer(ops,TlsServerPolicy(cert,key),profile="test") as ops_server:
                                            gt=Thread(target=console_server.serve_forever,daemon=True);ot=Thread(target=ops_server.serve_forever,daemon=True);gt.start();ot.start()
                                            try:
                                                console=ConsoleClient(f"https://127.0.0.1:{console_server.server_port}",tls,profile="test")
                                                opclient=StaffOperationsClient(f"https://127.0.0.1:{ops_server.server_port}",tls,profile="test")
                                                sessions=StaffSessions(opclient,profile="test",clock=lambda:now,console=console)
                                                webscope=Scope(org,e1)
                                                cookie=sessions.cookie(sessions.open(staff_tokens[0],webscope,reg_tokens[0])).split(";",1)[0]
                                                bad_cookie=sessions.cookie(sessions.open(staff_tokens[0],webscope,reg_tokens[1])).split(";",1)[0]
                                                # Real invited staff restricted to shift-read, no desk or safety read.
                                                inv=Invitations(authority);subject=new_id();request=inv.request(staff_tokens[0].reveal_text(),scope,subject,"volunteer",now+400)
                                                self.assertEqual(inv.approve(staff_tokens[1].reveal_text(),scope,request),"approved")
                                                request_id_vol=request
                                                invite=inv.issue(staff_tokens[0].reveal_text(),scope,request)
                                                vol=staff_issuer.issue(subject,"staff.shift.read reg.attendee.lookup").access
                                                self.assertEqual(inv.accept(invite.secret,vol),"accepted")
                                                low_cookie=sessions.cookie(sessions.open(SecretValue(vol.encode()),webscope)).split(";",1)[0]
                                                runtime=WebsiteRuntime(Config(profile="test"));runtime.start()
                                                try:
                                                    with LocalServer(0,runtime,TlsServerPolicy(cert,key),assets,staff_sessions=sessions) as site:
                                                        wt=Thread(target=site.serve_forever,daemon=True);wt.start()
                                                        origin=f"https://127.0.0.1:{site.server_port}";ctx=ssl.create_default_context(cafile=str(cert))
                                                        def request(path,jar=cookie,form=None,src=origin):
                                                            headers={} if jar is None else {"Cookie":jar}
                                                            data=None
                                                            if form is not None:
                                                                headers.update({"Content-Type":"application/x-www-form-urlencoded","Origin":src});data=urlencode(form).encode()
                                                            req=urllib.request.Request(origin+path,headers=headers,data=data)
                                                            try:
                                                                with urllib.request.urlopen(req,context=ctx,timeout=4) as response:return response.status,response.read()
                                                            except urllib.error.HTTPError as exc:return exc.code,exc.read()
                                                        try:
                                                            self.assertEqual(request("/staff/console",None)[0],403)
                                                            self.assertEqual(request("/staff/console/desk",low_cookie)[0],403)
                                                            status,html=request("/staff/console/desk");self.assertEqual(status,200)
                                                            self.assertIn(b"Lookup attendee",html)
                                                            csrf=CSRF(html).token;self.assertIsNotNone(csrf)
                                                            form={"csrf":csrf,"command":"desk-lookup","attendee_id":attendee}
                                                            self.assertEqual(request("/staff/console/desk",cookie,form,src="https://outside.invalid")[0],403)
                                                            self.assertEqual(request("/staff/console/desk",bad_cookie,form)[0],400)
                                                            status,html=request("/staff/console/desk",cookie,form);self.assertEqual(status,200)
                                                            self.assertIn(b"Synthetic attendee",html)
                                                            self.assertNotIn(reg_tokens[0].reveal_bytes(),html)
                                                            form={"csrf":csrf,"command":"desk-adjust","attendee_id":attendee,"display_name":"Synthetic browser correction","expected_revision":"0"}
                                                            self.assertEqual(request("/staff/console/desk",cookie,form)[0],200)
                                                            status,html=request("/staff/console/desk",cookie,{"csrf":csrf,"command":"desk-lookup","attendee_id":attendee})
                                                            self.assertIn(b"Synthetic browser correction",html)
                                                            # Typed desk: owner-confirmed original badge admission, one reviewed replacement.
                                                            admit={"csrf":csrf,"command":"desk-checkin","scan_id":new_id(),"credential":badge["credential"]}
                                                            status,html=request("/staff/console/desk",cookie,admit);self.assertEqual(status,200);self.assertIn(b"confirmed",html)
                                                            lookup={"csrf":csrf,"command":"desk-lookup","attendee_id":attendee}
                                                            self.assertEqual(request("/staff/console/desk",cookie,lookup)[0],200)
                                                            self.assertEqual(request("/staff/console/desk",cookie,{"csrf":csrf,"command":"desk-reissue","badge_id":badge["badge_id"],"request_id":new_id()})[0],400)
                                                            bad_review={"csrf":csrf,"command":"desk-reissue-review","badge_id":new_id()}
                                                            self.assertEqual(request("/staff/console/desk",cookie,bad_review)[0],400)
                                                            review={"csrf":csrf,"command":"desk-reissue-review","badge_id":badge["badge_id"]}
                                                            status,html=request("/staff/console/desk",cookie,review);self.assertEqual(status,200)
                                                            self.assertIn(b"Review the exact selected badge",html)
                                                            request_id=re.search(rb'name="request_id" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            operation_id=re.search(rb'name="operation_id" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            self.assertNotIn(operation_id.encode(),request("/staff/console/desk",bad_cookie)[1])
                                                            original=console.call;lost=[False]
                                                            def lose_once(staff,scope,command,body,reg=None):
                                                                result=original(staff,scope,command,body,reg)
                                                                if command=="desk" and body["action"]=="reissue" and not lost[0]:
                                                                    lost[0]=True;raise RuntimeError("test lost acknowledgement")
                                                                return result
                                                            console.call=lose_once
                                                            confirm={"csrf":csrf,"command":"desk-reissue-confirm","request_id":request_id,"operation_id":operation_id}
                                                            try:self.assertEqual(request("/staff/console/desk",cookie,confirm)[0],503)
                                                            finally:console.call=original
                                                            self.assertTrue(lost[0])
                                                            fresh_cookie=sessions.cookie(sessions.open(staff_tokens[0],webscope,reg_tokens[0])).split(";",1)[0]
                                                            status,html=request("/staff/console/desk",fresh_cookie);self.assertEqual(status,200);self.assertIn(operation_id.encode(),html);self.assertIn(b"Retry exact replacement",html)
                                                            confirm["csrf"]=CSRF(html).token
                                                            self.assertEqual(request("/staff/console/desk",fresh_cookie,{**confirm,"operation_id":new_id()})[0],400)
                                                            status,html=request("/staff/console/desk",fresh_cookie,confirm);self.assertEqual(status,200)
                                                            self.assertIn(b"Replacement revision 2",html);self.assertIn(b"Signed test admission QR",html);self.assertNotIn(b"LFCB1.",html)
                                                            status,html=request("/staff/console/desk",fresh_cookie,confirm);self.assertEqual(status,200);self.assertIn(b"already confirmed",html)
                                                            status,html=request("/staff/console/desk",cookie,lookup);self.assertEqual(status,200);self.assertIn(b"revision 2",html);self.assertIn(b"admitted",html)
                                                            admit["scan_id"]=new_id();status,html=request("/staff/console/desk",cookie,admit);self.assertEqual(status,200);self.assertIn(b"revoked-or-unknown",html)
                                                            status,html=request("/staff/console/finance");self.assertEqual(status,200);self.assertIn(b"Net Minor",html)
                                                            self.assertEqual(request("/staff/console/finance",bad_cookie)[0],403)
                                                            # Exact task review with competing independent provider sessions.
                                                            op="/staff/operations";status,html=request(op,cookie);self.assertEqual(status,200);self.assertIn(b"Synthetic browser task",html)
                                                            tc=CSRF(html).token
                                                            form={"csrf":tc,"command":"task-review","task":task,"revision":"0","target":"in-progress"}
                                                            self.assertEqual(request(op,cookie,form,src="https://outside.invalid")[0],403)
                                                            self.assertEqual(request(op,cookie,{**form,"task":new_id()})[0],400)
                                                            self.assertEqual(request(op,cookie,{**form,"revision":"1"})[0],400)
                                                            self.assertEqual(request(op,cookie,{**form,"target":"completed"})[0],400)
                                                            low_html=request(op,low_cookie)[1]
                                                            self.assertNotIn(b"Synthetic browser task",low_html)
                                                            self.assertEqual(request(op,low_cookie,{**form,"csrf":CSRF(request("/staff/console",low_cookie)[1]).token})[0],400)
                                                            # Volunteer can see and progress only the assigned task, never manager-cancel.
                                                            volunteer_task=new_id()
                                                            self.assertEqual(Workboard(authority).create_task(admin,scope,volunteer_task,dept,request_id_vol,"Synthetic volunteer task"),"assigned")
                                                            status,low_html=request(op,low_cookie);self.assertEqual(status,200);self.assertIn(b"Synthetic volunteer task",low_html);self.assertNotIn(b"Review cancel task",low_html)
                                                            low_form={"csrf":CSRF(low_html).token,"command":"task-review","task":volunteer_task,"revision":"0","target":"cancelled"}
                                                            self.assertEqual(request(op,low_cookie,low_form)[0],400)
                                                            status,low_html=request(op,low_cookie,{**low_form,"target":"in-progress"});self.assertEqual(status,200)
                                                            low_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',low_html).group(1).decode()
                                                            self.assertEqual(request(op,low_cookie,{"csrf":low_form["csrf"],"command":"task-confirm","reference":low_ref})[0],200)
                                                            status,html=request(op,cookie,form);self.assertEqual(status,200)
                                                            task_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            confirm={"csrf":tc,"command":"task-confirm","reference":task_ref}
                                                            other_html=request(op,fresh_cookie)[1];other_csrf=CSRF(other_html).token
                                                            self.assertNotIn(task_ref.encode(),other_html)
                                                            self.assertEqual(request(op,fresh_cookie,{**confirm,"csrf":other_csrf})[0],400)
                                                            self.assertEqual(request(op,cookie,{**confirm,"command":"task-cancel-review"})[0],200)
                                                            status,html=request(op,cookie,form);self.assertEqual(status,200)
                                                            task_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            now+=31;self.assertEqual(request(op,cookie,{**confirm,"reference":task_ref})[0],400)
                                                            status,html=request(op,cookie,form);self.assertEqual(status,200)
                                                            task_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            # A competing owning operation changes revision after review.
                                                            self.assertEqual(opclient.advance(staff_tokens[0],webscope,task,0,"in-progress"),{"state":"in-progress"})
                                                            self.assertEqual(request(op,cookie,{**confirm,"reference":task_ref})[0],409)
                                                            self.assertEqual(request(op,cookie,{**confirm,"command":"task-cancel-review","reference":task_ref})[0],400)
                                                            status,html=request(op,cookie,{**form,"revision":"1","target":"completed"});self.assertEqual(status,200)
                                                            task_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            # Drop the response after actual provider commit; reference is consumed.
                                                            original_advance=opclient.advance
                                                            def lost_task(*args):
                                                                original_advance(*args);raise RuntimeError("test owning response lost")
                                                            opclient.advance=lost_task
                                                            try:self.assertEqual(request(op,cookie,{**confirm,"reference":task_ref})[0],503)
                                                            finally:opclient.advance=original_advance
                                                            self.assertEqual(request(op,cookie,{**confirm,"reference":task_ref})[0],400)
                                                            self.assertIn(b"completed",request(op,cookie)[1])
                                                            # Manager-only internal synthetic notices: explicit exact review and stable-ID reconciliation.
                                                            status,html=request(op,cookie);self.assertEqual(status,200)
                                                            nc=CSRF(html).token
                                                            notice_form={"csrf":nc,"command":"notice-review","action":"publish","title":"Synthetic lost notice","body":"No external delivery. Test only."}
                                                            self.assertEqual(request(op,cookie,notice_form,src="https://outside.invalid")[0],403)
                                                            low_html=request(op,low_cookie)[1]
                                                            self.assertNotIn(b"Review internal notice publication",low_html)
                                                            self.assertEqual(request(op,low_cookie,{**notice_form,"csrf":CSRF(request("/staff/console",low_cookie)[1]).token})[0],403)
                                                            self.assertEqual(request(op,cookie,{"csrf":nc,"command":"notice-review","action":"retract","notice":new_id()})[0],409)
                                                            status,html=request(op,cookie,notice_form);self.assertEqual(status,200)
                                                            notice_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            notice_id=re.search(rb"Notice reference: <code>([a-f0-9-]{36})</code>",html).group(1).decode()
                                                            exact={"csrf":nc,"command":"notice-confirm","reference":notice_ref}
                                                            self.assertEqual(request(op,fresh_cookie,{**exact,"csrf":CSRF(request(op,fresh_cookie)[1]).token})[0],400)
                                                            # Actual provider commit followed by lost response; never generate another notice.
                                                            original_notice=opclient.publish_notice
                                                            def lose_notice(*args):
                                                                original_notice(*args);raise RuntimeError("test notice response lost")
                                                            opclient.publish_notice=lose_notice
                                                            try:self.assertEqual(request(op,cookie,exact)[0],503)
                                                            finally:opclient.publish_notice=original_notice
                                                            self.assertEqual(request(op,cookie,exact)[0],400)
                                                            self.assertEqual(request(op,cookie,notice_form)[0],400)
                                                            status,html=request(op,cookie,{**exact,"command":"notice-reconcile"});self.assertEqual(status,200)
                                                            self.assertIn(b"exact published internal notice",html)
                                                            actual=[x for x in opclient.dashboard(staff_tokens[0],webscope)["announcements"] if x["title"]=="Synthetic lost notice"]
                                                            self.assertEqual([x["id"] for x in actual],[notice_id])
                                                            # A lost-before-dispatch operation reopens only the original ID for review.
                                                            next_form={**notice_form,"title":"Synthetic absent notice"}
                                                            status,html=request(op,cookie,next_form);self.assertEqual(status,200)
                                                            absent_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            absent_id=re.search(rb"Notice reference: <code>([a-f0-9-]{36})</code>",html).group(1).decode()
                                                            def unavailable_notice(*args):raise RuntimeError("test predispatch unavailable")
                                                            opclient.publish_notice=unavailable_notice
                                                            try:self.assertEqual(request(op,cookie,{"csrf":nc,"command":"notice-confirm","reference":absent_ref})[0],503)
                                                            finally:opclient.publish_notice=original_notice
                                                            status,html=request(op,cookie,{"csrf":nc,"command":"notice-reconcile","reference":absent_ref});self.assertEqual(status,200)
                                                            self.assertIn(absent_id.encode(),html)
                                                            new_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            self.assertNotEqual(new_ref,absent_ref)
                                                            self.assertEqual(request(op,cookie,{"csrf":nc,"command":"notice-confirm","reference":new_ref})[0],200)
                                                            actual=[x for x in opclient.dashboard(staff_tokens[0],webscope)["announcements"] if x["title"]=="Synthetic absent notice"]
                                                            self.assertEqual([x["id"] for x in actual],[absent_id])
                                                            status,html=request(op,cookie,{"csrf":nc,"command":"notice-review","action":"retract","notice":notice_id});self.assertEqual(status,200)
                                                            notice_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            self.assertEqual(request(op,cookie,{"csrf":nc,"command":"notice-confirm","reference":notice_ref})[0],200)
                                                            self.assertNotIn(notice_id,[x["id"] for x in opclient.dashboard(staff_tokens[0],webscope)["announcements"]])
                                                            # Current typed shift selection: invited volunteer owns request; manager exact member assignment.
                                                            shift_path="/staff/console/shifts"
                                                            code,html=request(shift_path,low_cookie);self.assertEqual(code,200);self.assertIn(b"Synthetic reviewed shift",html)
                                                            self.assertNotIn(b"Review member assignment",html)
                                                            sc=CSRF(html).token
                                                            request_form={"csrf":sc,"command":"shift-review-target","action":"shift-apply","shift":shift}
                                                            self.assertEqual(request(shift_path,low_cookie,{"csrf":sc,"command":"shift-apply","shift":shift})[0],400)
                                                            self.assertEqual(request(shift_path,low_cookie,{**request_form,"shift":new_id()})[0],400)
                                                            status,html=request(shift_path,low_cookie,request_form);self.assertEqual(status,200)
                                                            shift_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            exact={"csrf":sc,"command":"shift-confirm-target","reference":shift_ref}
                                                            other=request(shift_path,cookie)[1]
                                                            self.assertEqual(request(shift_path,cookie,{**exact,"csrf":CSRF(other).token})[0],400)
                                                            status,html=request(shift_path,low_cookie,exact);self.assertEqual(status,200);self.assertIn(b"pending",html)
                                                            self.assertEqual(request(shift_path,low_cookie,exact)[0],400)
                                                            status,html=request(shift_path,cookie);self.assertEqual(status,200)
                                                            mc=CSRF(html).token
                                                            assign_form={"csrf":mc,"command":"shift-review-target","action":"shift-assign","shift":shift,"member":members[1]}
                                                            self.assertEqual(request(shift_path,cookie,{**assign_form,"member":new_id()})[0],400)
                                                            status,html=request(shift_path,cookie,assign_form);self.assertEqual(status,200)
                                                            shift_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            exact={"csrf":mc,"command":"shift-confirm-target","reference":shift_ref}
                                                            now+=31;self.assertEqual(request(shift_path,cookie,exact)[0],400)
                                                            status,html=request(shift_path,cookie,assign_form);self.assertEqual(status,200)
                                                            shift_ref=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            status,html=request(shift_path,cookie,{**exact,"reference":shift_ref});self.assertEqual(status,200);self.assertIn(b"assigned",html)
                                                            # Program and vendor target choice, review, expiry and exact owning transitions.
                                                            pgpath="/staff/console/program";vpath="/staff/console/vendors"
                                                            self.assertEqual(request(pgpath,low_cookie)[0],403)
                                                            status,html=request(pgpath,cookie);self.assertEqual(status,200);self.assertIn(b"Synthetic browser panel",html)
                                                            pc=CSRF(html).token
                                                            self.assertEqual(request(pgpath,cookie,{"csrf":pc,"command":"panel-review","application":panel,"approve":"true"})[0],400)
                                                            review={"csrf":pc,"command":"program-review","action":"panel-review","application":panel,"approve":"true"}
                                                            self.assertEqual(request(pgpath,cookie,{**review,"application":new_id()})[0],400)
                                                            status,html=request(pgpath,cookie,review);self.assertEqual(status,200);self.assertIn(b"no mutation sent yet",html)
                                                            reference=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            other_html=request(pgpath,fresh_cookie)[1]
                                                            self.assertNotIn(reference.encode(),other_html)
                                                            self.assertEqual(request(pgpath,fresh_cookie,{"csrf":CSRF(other_html).token,"command":"program-confirm","reference":reference})[0],400)
                                                            self.assertEqual(request(pgpath,cookie,{"csrf":pc,"command":"program-confirm","reference":new_id()})[0],400)
                                                            self.assertEqual(request(pgpath,cookie,{"csrf":pc,"command":"program-cancel-review","reference":reference})[0],200)
                                                            status,html=request(pgpath,cookie,review);self.assertEqual(status,200)
                                                            reference=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            now+=31
                                                            self.assertEqual(request(pgpath,cookie,{"csrf":pc,"command":"program-confirm","reference":reference})[0],400)
                                                            status,html=request(pgpath,cookie,review);self.assertEqual(status,200)
                                                            reference=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            confirm={"csrf":pc,"command":"program-confirm","reference":reference}
                                                            status,html=request(pgpath,cookie,confirm);self.assertEqual(status,200);self.assertIn(b"approved",html)
                                                            self.assertEqual(request(pgpath,cookie,confirm)[0],400)
                                                            schedule={"csrf":pc,"command":"program-review","action":"panel-schedule","application":panel,"room":room,"starts":"2027-01-15T09:00:00.000Z","ends":"2027-01-15T10:00:00.000Z"}
                                                            self.assertEqual(request(pgpath,cookie,{**schedule,"room":new_id()})[0],400)
                                                            status,html=request(pgpath,cookie,schedule);self.assertEqual(status,200)
                                                            reference=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            status,html=request(pgpath,cookie,{"csrf":pc,"command":"program-confirm","reference":reference});self.assertEqual(status,200);self.assertIn(b"scheduled",html)
                                                            # Choose exact server-issued schedule ID from the returned select.
                                                            item=re.search(rb'id="panel-publish-item_id"[^>]*><option value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            status,html=request(pgpath,cookie,{"csrf":pc,"command":"program-review","action":"panel-publish","item_id":item});self.assertEqual(status,200)
                                                            reference=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            status,html=request(pgpath,cookie,{"csrf":pc,"command":"program-confirm","reference":reference});self.assertEqual(status,200);self.assertIn(b"published",html)
                                                            status,html=request(vpath,cookie);self.assertEqual(status,200);self.assertIn(b"Synthetic browser vendor",html)
                                                            status,html=request(vpath,cookie,{"csrf":pc,"command":"program-review","action":"vendor-review","application":vendor_app,"approve":"true"});self.assertEqual(status,200)
                                                            reference=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            status,html=request(vpath,cookie,{"csrf":pc,"command":"program-confirm","reference":reference});self.assertEqual(status,200);self.assertIn(b"approved",html)
                                                            status,html=request(vpath,cookie,{"csrf":pc,"command":"program-review","action":"vendor-publish","application":vendor_app});self.assertEqual(status,200)
                                                            reference=re.search(rb'name="reference" value="([a-f0-9-]{36})"',html).group(1).decode()
                                                            # Actual owning mutation succeeds but response is lost: do not replay.
                                                            original=console.call;lost=[False]
                                                            def lose_vendor(staff,scope,command,body,reg=None):
                                                                result=original(staff,scope,command,body,reg)
                                                                if command=="vendor-publish" and not lost[0]:lost[0]=True;raise RuntimeError("test owning response lost")
                                                                return result
                                                            console.call=lose_vendor
                                                            confirm={"csrf":pc,"command":"program-confirm","reference":reference}
                                                            try:self.assertEqual(request(vpath,cookie,confirm)[0],503)
                                                            finally:console.call=original
                                                            self.assertTrue(lost[0]);self.assertEqual(request(vpath,cookie,confirm)[0],400)
                                                            status,html=request(vpath,cookie);self.assertEqual(status,200);self.assertIn(b"published",html);self.assertIn(b"operation was attempted",html)
                                                            self.assertEqual(request("/staff/console/personnel")[0],200)
                                                            status,html=request("/staff/console/privacy");self.assertEqual(status,200);self.assertIn(b"delete-review",html)
                                                            review={"csrf":csrf,"command":"desk-privacy-review","request_id":privacy_request,"decision":"refer-to-owner"}
                                                            status,html=request("/staff/console/privacy",cookie,review);self.assertEqual(status,200);self.assertIn(b"reviewed",html)

                                                            self.assertEqual(request("/staff/console/safety",low_cookie)[0],200) # report-only control, no queue data
                                                            status,apply_page=request("/staff/console/applications",low_cookie);self.assertEqual(status,200)
                                                            vol_csrf=CSRF(apply_page).token
                                                            form={"csrf":vol_csrf,"command":"panel-apply","application":new_id(),"title":"Synthetic applicant panel","description":"Fixture only","minutes":"60"}
                                                            status,apply_result=request("/staff/console/applications",low_cookie,form= form);self.assertEqual(status,200)
                                                            self.assertIn(b"pending",apply_result)

                                                            self.assertEqual(request("/staff/logout",cookie,{"csrf":csrf})[0],200)
                                                            self.assertEqual(request("/staff/console",cookie)[0],403)
                                                        finally:site.shutdown();wt.join(3)
                                                finally:runtime.stop()
                                            finally:console_server.shutdown();ops_server.shutdown();gt.join(3);ot.join(3)
                                    finally:desk_server.shutdown();thread.join(3)
                            finally:ref.shutdown();ref_thread.join(3)
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ConsoleIntegration))
        return 0 if result.wasSuccessful() else 1


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute(),Path(sys.argv[2]).absolute(),Path(sys.argv[3]).absolute()))
