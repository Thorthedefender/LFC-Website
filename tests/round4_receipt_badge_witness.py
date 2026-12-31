"""Render exact successor Reg TEST receipt and order-lines through Website HTML.

Usage: python tests/round4_receipt_badge_witness.py EXACT_REG_CHECKOUT FOUNDATION_CANDIDATE
A disposable migrated database is populated with synthetic rows, not live payment calls.
"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

REG_TREE="27d293402248c74a45defec7afeb0491e99e792b"
START="2027-01-01T00:00:00.000Z"
END="2027-12-01T00:00:00.000Z"
NOW=1800000000

def main(reg,foundation):
    if subprocess.check_output(["git","-C",str(reg),"rev-parse","HEAD^{tree}"],text=True).strip()!=REG_TREE:
        raise ValueError("Exact reviewed Reg source tree required")
    if subprocess.check_output(["git","-C",str(reg),"status","--porcelain"],text=True):
        raise ValueError("Clean Reg source required")
    sys.path[:0]=[str(reg/"src"),str(Path(__file__).resolve().parents[1]/"src")]
    from reg_system.bootstrap import verified_foundation
    from types import SimpleNamespace
    with verified_foundation(foundation),TemporaryDirectory() as tmp:
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.values import new_id
        from reg_system.domain import migrate,EventScope
        from reg_system.identity import AttendeeAuthority
        from reg_system.portal.domain import Portal
        from reg_system.webapi.provider import RegistrationProvider
        from importlib.resources import files
        from lfc_foundation.contracts import compile_contract,validate_payload
        from website.presentation.registration import receipt_page
        from website.integration.registration import RegistrationClient
        raw=files("website.integration").joinpath("reg-portal-v1.json").read_bytes()
        assert raw==(reg/"src/reg_system/portal/portal-v1.json").read_bytes()
        assert files("website.integration").joinpath("reg-registration-v1.json").read_bytes()==(reg/"src/reg_system/webapi/registration-v1.json").read_bytes()
        contract=compile_contract(json.loads(raw))
        root=Path(tmp)
        with LocalStore(StoreConfig(root/"reg","LFC-Reg-System","test")) as store:
            migrate(store)
            trust=TrustPolicy("https://attendee.synthetic.invalid","lfc-reg-api","attendee")
            issuer=SyntheticAuthority(Config(profile="test"),trust,clock=lambda:NOW)
            class Introspector:
                def inspect(self,token):
                    claims=issuer.inspect(token)
                    claims["lfc_account_verified"]=True
                    return claims
            auth=AttendeeAuthority(store,trust,Introspector(),clock=lambda:NOW)
            token=issuer.issue(new_id(),"reg.attendee.read-self reg.order.read-self").access
            actor=auth.onboard(token);session=auth.open_session(token,"website-attendee")
            scope=EventScope(new_id(),new_id())
            pool,tier=new_id(),new_id()
            with store.transaction() as db:
                db.execute("INSERT INTO event_refs VALUES(?,?,?,?,?,?,?,?,?)",
                    (scope.event_id,scope.org_id,"Synthetic event",START,END,"published",1,"1.0.0",START))
                db.execute("INSERT INTO fee_policies VALUES(?,?,?,?,?)",(scope.org_id,scope.event_id,1,0,0))
                db.execute("INSERT INTO ticket_pools VALUES(?,?,?,?,?)",(pool,scope.org_id,scope.event_id,"Synthetic pool",20))
                db.execute("INSERT INTO ticket_tiers VALUES(?,?,?,?,?,?,?,?,?)",
                    (tier,scope.org_id,scope.event_id,pool,"Synthetic ticket",1000,START,END,"verified-attendee"))
            portal=Portal(auth,clock=lambda:NOW)
            for label,state,total,pay,captured,refunded in (
                ("pending","pending",1000,None,0,0),
                ("free","confirmed",0,None,0,0),
                ("paid","confirmed",1000,"captured",1000,0),
                ("partial-refund","confirmed",1000,"captured",1000,200),
                ("full-refund","confirmed",1000,"refunded",1000,1000)):
                order,cart,hold=new_id(),new_id(),new_id()
                with store.transaction() as db:
                    db.execute("INSERT INTO ticket_holds VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (hold,scope.org_id,scope.event_id,actor,tier,pool,1,None,None,total,0,total,END,"held"))
                    db.execute("INSERT INTO carts VALUES(?,?,?,?,?)",(cart,scope.org_id,scope.event_id,actor,"checked-out"))
                    db.execute("INSERT INTO reg_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (order,cart,scope.org_id,scope.event_id,actor,total,0,0,0,total,1,END,state,START))
                    db.execute("INSERT INTO order_lines VALUES(?,?,?,?,?,?,?,?,?)",(order,hold,tier,pool,1,None,total,0,total))
                    if pay:
                        db.execute("INSERT INTO payment_intents VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (new_id(),scope.org_id,scope.event_id,order,actor,total,captured,refunded,2 if refunded else 1,pay,new_id()))
                before=store.connection.total_changes
                receipt=portal.order_view(session.secret,token,session.client,scope,order)
                assert receipt["receipt_available"]==(state=="confirmed") and receipt["net_paid_minor"]==captured-refunded
                assert store.connection.total_changes==before
                validate_payload(contract.operation("orderView").responses["200"],receipt)
                # The adapter still binds the exact requested order. This direct
                # witness uses the real owning projection, not a transport claim.
                adapter=object.__new__(RegistrationClient)
                adapter.portal_call=lambda *args:receipt
                args=(session.secret,token,session.client,scope)
                principal=auth.session_principal(*args[:3])
                lines=RegistrationProvider.order_operation(
                    SimpleNamespace(staff=None,clock=lambda:NOW),store,auth,principal,scope,
                    "order-lines",{"order_id":order},args)
                html=receipt_page(adapter.receipt(None,None,order),lines,SimpleNamespace(csrf="fixture")).decode()
                offered=html.count('action="/attendee/order-badge"')
                assert offered==(1 if label in ("free","paid") else 0)
                assert ("Registration-System must review admission after a refund." in html)==(refunded>0)
                assert "Badge choices unavailable; refresh this order." not in html
                assert store.connection.total_changes==before
                if label=="pending":
                    # Two real provider responses from different committed
                    # observations: receipt precedes a new synthetic settlement.
                    with store.transaction() as db:
                        db.execute("UPDATE reg_orders SET state='confirmed' WHERE id=?",(order,))
                        db.execute("INSERT INTO payment_intents VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                            (new_id(),scope.org_id,scope.event_id,order,actor,total,total,0,1,"captured",new_id()))
                    after=RegistrationProvider.order_operation(
                        SimpleNamespace(staff=None,clock=lambda:NOW),store,auth,principal,scope,
                        "order-lines",{"order_id":order},args)
                    mixed=receipt_page(receipt,after,SimpleNamespace(csrf="fixture")).decode()
                    assert "Badge choices unavailable; refresh this order." in mixed
                    assert 'action="/attendee/order-badge"' not in mixed
                    print("PASS actual Reg mixed-state observation")
                if state=="confirmed":
                    assert "Receipt available for this order." in html
                    assert "<dt>Net paid</dt><dd>$"+f"{(captured-refunded)/100:.2f}"+" USD</dd>" in html
                else:
                    assert "Receipt not yet available." in html
                    assert "<dt>Captured</dt>" not in html
                print("PASS actual Reg projection:",label)
    return 0

if __name__=="__main__":
    raise SystemExit(main(*(Path(p).resolve(strict=True) for p in sys.argv[1:3])))
