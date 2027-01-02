"""Actual Website browser-style registration workflow across independently pinned Staff and Reg TLS."""
from pathlib import Path
import json,os,subprocess,sys,tempfile,ssl,urllib.request,urllib.error
from urllib.parse import urlencode
from html.parser import HTMLParser
from hashlib import sha256
from zipfile import ZipFile
from threading import Thread
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from website.bootstrap import verified_foundation


class Inputs(HTMLParser):
    def __init__(self,body):
        super().__init__()
        self.fields={}
        self.feed(body.decode())
    def handle_starttag(self,tag,attrs):
        d=dict(attrs)
        if tag=="input" and d.get("type")=="hidden":self.fields.setdefault(d["name"],d.get("value",""))


def run(candidate,staff_package,reg_package):
    pin=json.loads((ROOT/"src/website/integration/reg-registration-pin.json").read_text())
    assert sha256(reg_package.read_bytes()).hexdigest()==pin["artifact_sha256"]
    with ZipFile(reg_package) as archive:
        for target,member in (("reg-registration-v1.json","reg_system/webapi/registration-v1.json"),("reg-portal-v1.json","reg_system/portal/portal-v1.json")):
            raw=archive.read(member)
            assert sha256(raw).hexdigest()==pin["contracts"][target] and raw==(ROOT/"src/website/integration"/target).read_bytes()
        staff_pin=json.loads(archive.read("reg_system/integration/staff-provider-pin.json"))
        assert sha256(staff_package.read_bytes()).hexdigest()==staff_pin["artifact_sha256"]
    return run_suite(candidate,staff_package,reg_package,expected_migrations=list(range(1,11)))


def run_suite(candidate,staff_package,reg_package,*,expected_migrations,removal_retry=False,closed_cart_guard=False,delayed_removal=False,lost_add=False):
    """Local fixture only; caller verifies exact package or source inputs."""
    with verified_foundation(candidate) as (_,assets):
        sys.path.insert(0,str(staff_package));sys.path.insert(0,str(reg_package))
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import SyntheticAuthority,TrustPolicy
        from lfc_foundation.permissions import Grant
        from lfc_foundation.values import new_id
        from lfc_foundation.security import TlsClientPolicy,TlsServerPolicy,SecretValue
        from reg_system.catalog import CatalogAdmin,CatalogStaffDirectory,CatalogSales
        from reg_system.orders import Orders
        from reg_system.webapi import RegistrationProvider,RegistrationServer
        from reg_system.portal import PortalProvider,PortalServer
        from reg_system.badges.credential import BadgeCredential
        from reg_system.payments import SyntheticRail
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from reg_system.identity import AttendeeAuthority
        from staff_system.domain import StaffRepository,EventScope as StaffScope,migrate as staff_migrate
        from staff_system.integration import EventReferenceProvider,ServiceDirectory,ReferenceServer
        from reg_system.domain import RegRepository,EventScope,migrate
        from reg_system.integration import StaffEventClient
        from website.integration.registration import RegistrationClient
        from website.integration.attendee_sessions import AttendeeSessions
        from website.editorial.authority import Scope
        from website.runtime import WebsiteRuntime
        from website.http_server import LocalServer

        class BrowserRegistrationTests(unittest.TestCase):
            def setUp(self):
                self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
                self.root=Path(self.temp.name)
                self.staff_root=self.root/"staff";self.reg_root=self.root/"reg"
                self.org,con,venue,e1,e2,subject,actor=(new_id() for _ in range(7))
                self.scope,self.other=EventScope(self.org,e1),EventScope(self.org,e2)
                with LocalStore(StoreConfig(self.staff_root,"LFC-Staff-System","test")) as store:
                    staff_migrate(store);repo=StaffRepository(store)
                    repo.create_organization(self.org,"Synthetic Org");repo.create_convention(self.org,con,"Synthetic convention")
                    repo.create_venue(self.org,venue,"Synthetic venue")
                    for event in (e1,e2):
                        repo.create_edition(StaffScope(self.org,event),con,venue,"Synthetic event",
                            "2027-01-01T00:00:00.000Z","2027-12-01T00:00:00.000Z")
                        repo.transition(StaffScope(self.org,event),0,"published")
                now=1000
                trust=TrustPolicy("https://service.synthetic.invalid","lfc-staff-api","service")
                issuer=SyntheticAuthority(Config(profile="test"),trust,clock=lambda:now)
                token=issuer.issue(subject,"staff.event.reference").access
                provider=EventReferenceProvider(self.staff_root,trust,issuer,ServiceDirectory(trust.issuer,subject,actor),
                    (Grant(actor,"service",self.org,e1,"staff.event.reference","allow",now+300),),profile="test",clock=lambda:now)
                cert,key=self.root/"cert.pem",self.root/"key.pem"
                subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1",
                    "-subj","/CN=synthetic-reg-reference","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],
                    check=True,capture_output=True,timeout=20)
                self.cert,self.key=cert,key
                server=ReferenceServer(provider,TlsServerPolicy(cert,key),profile="test")
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                def close():
                    server.shutdown();thread.join(3);server.server_close()
                self.addCleanup(close)
                self.client=StaffEventClient(f"https://127.0.0.1:{server.server_port}",lambda:SecretValue(token.encode()),TlsClientPolicy(ca_file=cert),profile="test")
                self.reg=LocalStore(StoreConfig(self.reg_root,"LFC-Reg-System","test"));self.addCleanup(self.reg.close)
                self.assertEqual(migrate(self.reg)["applied"],expected_migrations);self.repo=RegRepository(self.reg)
                self.repo.refresh_event(self.scope,self.client,"2027-01-01T00:00:00.000Z")
                self.epoch=1800000000
                self.clock=lambda:self.epoch
                self.staff_trust=TrustPolicy("https://staff.synthetic.invalid","lfc-reg-api","staff",staff_acr="urn:lfc:test:mfa")
                self.staff_issuer=SyntheticAuthority(Config(profile="test"),self.staff_trust,clock=self.clock)
                admin_subject,admin_actor=new_id(),new_id()
                self.admin_token=self.staff_issuer.issue(admin_subject,"reg.catalog.manage").access
                grant=Grant(admin_actor,"staff",self.org,self.scope.event_id,"reg.catalog.manage","allow",1800001000)
                self.admin=CatalogAdmin(self.reg,self.staff_trust,self.staff_issuer,CatalogStaffDirectory(self.staff_trust.issuer,admin_subject,admin_actor),(grant,),clock=self.clock)
                self.attendee_trust=TrustPolicy("https://attendee.synthetic.invalid","lfc-reg-api","attendee")
                self.attendee_issuer=SyntheticAuthority(Config(profile="test"),self.attendee_trust,clock=self.clock)
                parent=self
                class Introspector:
                    def inspect(self,token):
                        claims=parent.attendee_issuer.inspect(token);claims["lfc_account_verified"]=True;return claims
                self.introspector=Introspector()
                self.auth=AttendeeAuthority(self.reg,self.attendee_trust,self.introspector,clock=self.clock)
                self.sales=CatalogSales(self.reg,self.auth,self.client,clock=self.clock)
                self.sessions=[];self.subjects=[]
                for _ in range(2):
                    subject=new_id(); self.subjects.append(subject)
                    access=self.attendee_issuer.issue(subject,"reg.attendee.read-self reg.order.read-self").access
                    actor=self.auth.onboard(access)
                    session=self.auth.open_session(access,"website-attendee")
                    self.repo.create_profile(self.scope,new_id(),actor,"Synthetic attendee","2027-12-01T00:00:00.000Z","2027-01-01T00:00:00.000Z")
                    self.sessions.append((session,access))
                self.pool,self.tier=new_id(),new_id()
                self.assertEqual(self.admin.pool(self.admin_token,self.scope,self.pool,"Synthetic pool",3),"created")
                self.assertEqual(self.admin.tier(self.admin_token,self.scope,self.tier,self.pool,"Synthetic tier",1001,
                    "2027-01-01T00:00:00.000Z","2027-12-01T00:00:00.000Z","verified-attendee"),"created")

                self.orders=Orders(self.reg,self.auth,self.client,clock=self.clock)



            def test_browser_forms_actual_owning_services(self):
                self.admin.fee_policy(self.admin_token,self.scope,1,0,0)
                signing=Ed25519PrivateKey.generate()
                rail=SyntheticRail(self.root/"rail",SecretValue(signing.private_bytes_raw()),profile="test")
                badge_key=Ed25519PrivateKey.generate()
                credential=BadgeCredential(SecretValue(badge_key.private_bytes_raw()),badge_key.public_key().public_bytes_raw(),profile="test")
                provider=RegistrationProvider(self.reg_root,self.attendee_trust,self.introspector,self.client,profile="test",
                    clock=self.clock,rail=rail,settlement_key=signing.public_key().public_bytes_raw(),badge_credential=credential)
                portal=PortalProvider(self.reg_root,self.attendee_trust,self.introspector,profile="test",clock=self.clock)
                tls=TlsServerPolicy(self.cert,self.key);ctx=ssl.create_default_context(cafile=str(self.cert))
                with RegistrationServer(provider,tls,profile="test") as reg_server,PortalServer(portal,tls,profile="test") as portal_server:
                    rt=Thread(target=reg_server.serve_forever,daemon=True);pt=Thread(target=portal_server.serve_forever,daemon=True);rt.start();pt.start()
                    try:
                        client=RegistrationClient(f"https://127.0.0.1:{reg_server.server_port}",f"https://127.0.0.1:{portal_server.server_port}",
                            TlsClientPolicy(ca_file=self.cert),profile="test",scope=Scope(self.org,self.scope.event_id))
                        sessions=AttendeeSessions(client,profile="test",clock=self.clock)
                        one=SecretValue(self.attendee_issuer.issue(new_id(),"reg.attendee.read-self reg.order.read-self").access.encode())
                        two=SecretValue(self.attendee_issuer.issue(new_id(),"reg.attendee.read-self reg.order.read-self").access.encode())
                        secret=sessions.open(one);other_secret=sessions.open(two)
                        cookie=sessions.cookie(secret).split(";",1)[0];other_cookie=sessions.cookie(other_secret).split(";",1)[0]
                        runtime=WebsiteRuntime(Config(profile="test"));runtime.start()
                        try:
                            with LocalServer(0,runtime,tls,assets,registration=client,attendee_sessions=sessions) as site:
                                thread=Thread(target=site.serve_forever,daemon=True);thread.start()
                                origin=f"https://127.0.0.1:{site.server_port}"
                                def request(path,jar=None,fields=None,origin_header=origin):
                                    headers={} if jar is None else {"Cookie":jar}
                                    data=None
                                    if fields is not None:
                                        data=urlencode(fields).encode()
                                        headers.update({"Content-Type":"application/x-www-form-urlencoded","Origin":origin_header})
                                    req=urllib.request.Request(origin+path,headers=headers,data=data)
                                    try:
                                        with urllib.request.urlopen(req,context=ctx,timeout=5) as r:return r.status,r.read()
                                    except urllib.error.HTTPError as exc:return exc.code,exc.read()
                                try:
                                    self.assertEqual(request("/registration")[0],200)
                                    self.assertIn(b"$10.01 USD",request("/registration")[1])
                                    self.assertEqual(request("/attendee")[0],403)
                                    status,html=request("/attendee",cookie);self.assertEqual(status,200)
                                    session=sessions.get(cookie)
                                    self.assertNotIn(secret.encode(),html);self.assertNotIn(one.reveal_bytes(),html)
                                    self.assertNotIn(session.reg_session.reveal_bytes(),html)
                                    fields=Inputs(html).fields;csrf=fields["csrf"]
                                    self.assertEqual(request("/attendee/profile",other_cookie,{"csrf":csrf,"display_name":"Wrong"} )[0],400)
                                    self.assertEqual(request("/attendee/profile",cookie,{"csrf":csrf,"display_name":"Synthetic browser fixture"},origin_header="https://outside.invalid")[0],403)
                                    status,html=request("/attendee/profile",cookie,{"csrf":csrf,"display_name":"Synthetic browser fixture"})
                                    self.assertEqual(status,200);self.assertIn(b"Profile: created",html)
                                    req=Inputs(html).fields
                                    reserve={"csrf":csrf,"cart_id":req["cart_id"],"tier_id":req["tier_id"],"request_id":req["request_id"],"quantity":"1"}
                                    if lost_add:
                                        from unittest.mock import patch
                                        from round4_cart_form_binding import Forms
                                        original=client.command
                                        def lose_add(proof,action,body):
                                            result=original(proof,action,body)
                                            if action=="cart-add":
                                                self.assertEqual(result,{"state":"added"})
                                                raise RuntimeError("Synthetic lost cart-add response")
                                            return result
                                        with patch.object(client,"command",side_effect=lose_add):
                                            self.assertEqual(request("/attendee/reserve",cookie,reserve)[0],503)
                                        self.assertEqual(self.reg.connection.execute(
                                            "SELECT active FROM cart_items WHERE hold_id=?",(reserve["request_id"],)).fetchone(),(1,))
                                        self.assertNotIn(reserve["request_id"],session.hold_ids)
                                        status,html=request("/attendee",cookie);self.assertEqual(status,200)
                                        forms=Forms(html).forms
                                        self.assertIn("cart-recover",forms)
                                        self.assertNotIn("checkout",forms);self.assertNotIn("reserve",forms);self.assertNotIn("new-cart",forms)
                                        retry=forms["cart-recover"]
                                        self.assertEqual(retry["hold_id"],reserve["request_id"])
                                        stale={"csrf":csrf,"cart_id":session.cart_id}
                                        for action,fields in (("checkout",stale),("new-cart",stale),
                                                              ("reserve",{**reserve,"request_id":new_id()})):
                                            status,held=request("/attendee/"+action,cookie,fields)
                                            self.assertEqual(status,200);self.assertIn(b"Resolve the pending reservation",held)
                                        self.assertEqual(self.reg.connection.execute("SELECT count(*) FROM reg_orders").fetchone()[0],0)
                                        self.assertEqual(self.reg.connection.execute("SELECT count(*) FROM ticket_holds").fetchone()[0],1)
                                        self.assertEqual(request("/attendee/cart-recover",cookie,{**retry,"hold_id":new_id()})[0],400)
                                        status,html=request("/attendee/cart-recover",cookie,retry)
                                        self.assertEqual(status,200);self.assertIn(b"Cart: added",html)
                                        self.assertEqual(session.hold_ids,[reserve["request_id"]])
                                    else:
                                        status,html=request("/attendee/reserve",cookie,reserve);self.assertEqual(status,200);self.assertIn(b"Cart: added",html)
                                    self.assertEqual(request("/attendee/reserve",cookie,reserve)[0],200)
                                    self.assertIn(b"Remaining: 2",request("/registration")[1])
                                    # Render a second distinct ticket and use the actual
                                    # browser's exact removal form (not an inferred ID).
                                    from round4_cart_form_binding import Forms
                                    second=Forms(request("/attendee",cookie)[1]).forms["reserve"]
                                    second["quantity"]="1"
                                    if lost_add:
                                        with patch.object(client,"command",side_effect=lose_add):
                                            self.assertEqual(request("/attendee/reserve",cookie,second)[0],503)
                                        status,html=request("/attendee",cookie);self.assertEqual(status,200)
                                        self.assertEqual(Forms(html).forms["cart-recover"]["hold_id"],second["request_id"])
                                    else:
                                        status,html=request("/attendee/reserve",cookie,second)
                                        self.assertEqual(status,200)
                                    removal=Forms(html).forms["cart-remove"]
                                    self.assertEqual(removal["hold_id"],second["request_id"])
                                    self.assertIn(b"Remaining: 1",request("/registration")[1])
                                    if removal_retry:
                                        original=client.command
                                        def lost(proof,action,body):
                                            result=original(proof,action,body)
                                            if action=="cart-remove":
                                                self.assertEqual(result,{"state":"removed"})
                                                raise RuntimeError("Synthetic lost acknowledgement")
                                            return result
                                        from unittest.mock import patch
                                        with patch.object(client,"command",side_effect=lost):
                                            self.assertEqual(request("/attendee/cart-remove",cookie,removal)[0],503)
                                        self.assertIn(second["request_id"],session.hold_ids)
                                        self.assertIn(b"Remaining: 2",request("/registration")[1])
                                    if not delayed_removal:
                                        status,html=request("/attendee/cart-remove",cookie,removal)
                                        self.assertEqual(status,200);self.assertIn(b"Cart item removed.",html)
                                        self.assertNotIn(second["request_id"],session.hold_ids)
                                        self.assertIn(b"Remaining: 2",request("/registration")[1])
                                        status,html=request("/attendee/cart-remove",cookie,removal)
                                        self.assertEqual(status,200);self.assertIn(b"Cart item no longer listed.",html)
                                        self.assertEqual(len(session.hold_ids),1)
                                    if closed_cart_guard:
                                        stale_reserve=Forms(request("/attendee",cookie)[1]).forms["reserve"]
                                        stale_reserve["quantity"]="1"
                                        before_holds=self.reg.connection.execute("SELECT count(*) FROM ticket_holds").fetchone()[0]
                                    status,html=request("/attendee/checkout",cookie,{"csrf":csrf,"cart_id":session.cart_id})
                                    self.assertEqual(status,200);self.assertIn(b"Order: pending",html)
                                    if closed_cart_guard:
                                        status,stale_html=request("/attendee/reserve",cookie,stale_reserve)
                                        self.assertEqual(self.reg.connection.execute("SELECT count(*) FROM ticket_holds").fetchone()[0],before_holds)
                                        self.assertEqual(status,200)
                                        self.assertIn(b"Remaining: 2",request("/registration")[1])
                                        self.assertIn(b"Current cart already has an order",stale_html)
                                        self.assertNotIn("reserve",Forms(html).forms)
                                    self.assertIn(b"Simulate test payment",html)
                                    self.assertEqual(request("/attendee/test-payment",cookie,{"csrf":csrf,"cart_id":session.cart_id,"card":"synthetic forbidden"})[0],400)
                                    # A pending order cannot be discarded by a concurrent tab.
                                    old_cart=session.cart_id
                                    status,html=request("/attendee/new-cart",cookie,{"csrf":csrf,"cart_id":old_cart})
                                    self.assertEqual(status,200);self.assertIn(b"unresolved holds or payment",html)
                                    self.assertEqual(session.cart_id,old_cart)
                                    status,html=request("/attendee/test-payment",cookie,{"csrf":csrf,"cart_id":session.cart_id})
                                    self.assertEqual(status,200);self.assertIn(b"Synthetic payment: captured",html)
                                    if delayed_removal:
                                        self.assertIn(second["request_id"],session.hold_ids)
                                        # Current badge form must come from the actual owning order,
                                        # not a stale local cart list after a lost removal reply.
                                        form=Forms(html).forms["badge"]
                                        self.assertEqual(form["hold_id"],reserve["request_id"])
                                        self.assertNotIn(second["request_id"].encode(),html)
                                        before_badges=self.reg.connection.execute("SELECT count(*) FROM badges").fetchone()[0]
                                        self.assertEqual(request("/attendee/badge",cookie,{**form,"hold_id":second["request_id"]})[0],400)
                                        self.assertEqual(self.reg.connection.execute("SELECT count(*) FROM badges").fetchone()[0],before_badges)
                                        original=client.command
                                        def malformed(proof,action,body):
                                            result=original(proof,action,body)
                                            if action=="order-lines":return dict(result,order_id=new_id())
                                            return result
                                        from unittest.mock import patch
                                        with patch.object(client,"command",side_effect=malformed):
                                            code,held=request("/attendee",cookie)
                                            self.assertEqual(code,200)
                                            self.assertNotIn("badge",Forms(held).forms)
                                            self.assertIn(b"Badge choices unavailable",held)
                                            self.assertEqual(request("/attendee/badge",cookie,form)[0],400)
                                        self.assertEqual(self.reg.connection.execute("SELECT count(*) FROM badges").fetchone()[0],before_badges)
                                        status,html=request("/attendee/cart-remove",cookie,removal)
                                        self.assertEqual(status,200);self.assertIn(b"Cart item removed.",html)
                                        self.assertNotIn(second["request_id"],session.hold_ids)
                                        self.assertEqual(Forms(html).forms["badge"]["hold_id"],reserve["request_id"])
                                    if closed_cart_guard:
                                        status,stale_html=request("/attendee/reserve",cookie,stale_reserve)
                                        self.assertEqual(status,200)
                                        self.assertIn(b"Current cart already has an order",stale_html)
                                        self.assertEqual(self.reg.connection.execute("SELECT count(*) FROM ticket_holds").fetchone()[0],before_holds)
                                        self.assertIn(b"Remaining: 2",request("/registration")[1])
                                        self.assertNotIn("reserve",Forms(html).forms)
                                    receipt=f"/attendee/orders/{session.order_id}"
                                    status,html=request(receipt,cookie);self.assertEqual(status,200);self.assertIn(b"Receipt available",html)
                                    status,html=request(receipt,other_cookie);self.assertNotEqual(status,200);self.assertNotIn(b"Receipt available",html)
                                    hs=session.hold_ids[0]
                                    status,html=request("/attendee/badge",cookie,{"csrf":csrf,"cart_id":session.cart_id,"hold_id":hs})
                                    self.assertEqual(status,200);self.assertIn(b"Signed test badge",html)
                                    # Returning account receives own profile and existing order line without retaining local data.
                                    self.assertEqual(request("/attendee/profile-change",cookie,{"csrf":csrf,"attendee_id":session.profile_id,"display_name":"Fixture updated","expected_revision":"0"})[0],200)
                                    self.assertIn(b"Fixture updated",request("/attendee",cookie)[1])
                                    self.assertEqual(request("/attendee/consent",cookie,{"csrf":csrf,"attendee_id":session.profile_id,"purpose":"optional-updates","state":"granted","policy_version":"fixture-v1","expected_revision":"0"})[0],200)
                                    self.assertIn(b"Optional updates: granted",request("/attendee",cookie)[1])
                                    self.assertEqual(request("/attendee/privacy",cookie,{"csrf":csrf,"attendee_id":session.profile_id,"request_id":new_id(),"kind":"delete-review"})[0],200)
                                    self.assertIn(b"Request signed badge 1",request(receipt,cookie)[1])
                                    self.assertEqual(request("/attendee/order-badge",cookie,{"csrf":csrf,"order_id":session.order_id,"hold_id":hs,"slot":"1"})[0],200)
                                    counts=lambda:tuple(self.reg.connection.execute("SELECT count(*) FROM "+table).fetchone()[0]
                                                         for table in ("ticket_holds","carts","reg_orders","order_lines","payment_intents","badges"))
                                    before=counts()
                                    status,html=request("/attendee/new-cart",cookie,{"csrf":csrf,"cart_id":old_cart})
                                    self.assertEqual(status,200);self.assertIn(b"New cart ready",html)
                                    current_cart=session.cart_id
                                    self.assertNotEqual(current_cart,old_cart)
                                    if closed_cart_guard:self.assertIn("reserve",Forms(html).forms)
                                    # Six old forms, including badge response handling, exercise the
                                    # real Website HTTP route instead of only calling dispatch.
                                    old_fields={"csrf":csrf,"cart_id":old_cart}
                                    for action,fields in (("reserve",reserve),("checkout",old_fields),
                                                          ("new-cart",old_fields),("test-payment",old_fields),
                                                          ("badge",{**old_fields,"hold_id":hs}),("cart-remove",removal)):
                                        status,html=request("/attendee/"+action,cookie,fields)
                                        self.assertEqual(status,200);self.assertIn(b"Cart changed. Refresh your account before retrying.",html)
                                        self.assertEqual(session.cart_id,current_cart)
                                    self.assertEqual(counts(),before)
                                    self.assertIn(b"Receipt available",request(receipt,cookie)[1])
                                    self.assertEqual(request("/attendee/logout",cookie,{"csrf":csrf})[0],200)
                                    self.assertEqual(request("/attendee",cookie)[0],403)
                                    returning=sessions.open(one);return_cookie=sessions.cookie(returning).split(";",1)[0]
                                    status,html=request("/attendee",return_cookie);self.assertEqual(status,200)
                                    self.assertIn(b"Fixture updated",html);self.assertIn(b"Optional updates: granted",html)
                                    self.assertEqual(request(receipt,return_cookie)[0],200)

                                    self.assertEqual(self.reg.connection.execute("SELECT count(*) FROM payment_intents").fetchone()[0],1)
                                finally:site.shutdown();thread.join(3)
                        finally:runtime.stop()
                    finally:reg_server.shutdown();portal_server.shutdown();rt.join(3);pt.join(3)

        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(BrowserRegistrationTests))
        return 0 if result.wasSuccessful() else 1


if __name__=="__main__":raise SystemExit(run(Path(sys.argv[1]).absolute(),Path(sys.argv[2]).absolute(),Path(sys.argv[3]).absolute()))
