"""Exact Staff014.34 local HTTPS -> Website shift review; disposable TEST data."""
from pathlib import Path
from types import SimpleNamespace
from threading import Thread
import json,subprocess,sys,tempfile
from round4_workboard_provider_witness import verify_source

ROOT=Path(__file__).resolve().parents[1]
STAFF_TREE="8daa1e4eea8bafbddad181c6fb74e1ee102e9c21"

def main(staff,foundation):
    count=verify_source(staff,STAFF_TREE)
    sys.path[:0]=[str(staff/"src"),str(ROOT/"src")]
    from staff_system.bootstrap import verified_foundation
    with verified_foundation(foundation):
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.security import SecretValue,TlsServerPolicy,TlsClientPolicy
        from lfc_foundation.values import new_id
        from staff_system.domain import EventScope,StaffRepository,migrate
        from staff_system.identity import StaffAuthority,seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.console import ConsoleProvider,ConsoleServer
        from website.editorial.authority import Scope
        from website.integration.console import ConsoleClient
        from website.integration.shift_workspace import ShiftReview,view,invoke
        from website.presentation.shifts import panel,outcome
        owning=json.loads((staff/"src/staff_system/console/console-v1.json").read_text())
        consumer=json.loads((ROOT/"src/website/integration/staff-console-v1.json").read_text())
        # Provider 1.6 has extra commands; compare exact exercised subset.
        for field in ("authentication","method","path","profile","provider","session_context_fields"):
            assert owning[field]==consumer[field]
        for command in ("session-info","shift-create","shifts","directory","shift-assign","shift-apply"):
            assert owning["commands"][command]==consumer["commands"][command]
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);store_root=root/"staff"
            cert,key=root/"cert.pem",root/"key.pem"
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-shift","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
            with LocalStore(StoreConfig(store_root,"LFC-Staff-System","test")) as store:
                migrate(store);repo=StaffRepository(store)
                org,con,venue,event,dept=(new_id() for _ in range(5))
                scope=EventScope(org,event);web_scope=Scope(org,event)
                repo.create_organization(org,"Synthetic org");repo.create_convention(org,con,"Synthetic con");repo.create_venue(org,venue,"Synthetic venue")
                repo.create_edition(scope,con,venue,"Synthetic event","2027-01-01T00:00:00.000Z","2027-01-03T00:00:00.000Z")
                repo.create_department(scope,dept,"Synthetic ops");repo.transition(scope,0,"published")
                clock=lambda:1000
                trust=TrustPolicy("https://staff.synthetic.invalid","lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
                issuer=SyntheticAuthority(Config(profile="test"),trust,clock=clock)
                tokens=[];members=[]
                for _ in range(2):
                    subject=new_id();members.append(seed_test_operator(store,trust,scope,subject,new_id(),2000))
                    tokens.append(SecretValue(issuer.issue(subject," ".join(ADMIN_ACTIONS)).access.encode()))
                provider=ConsoleProvider(store_root,trust,issuer,profile="test",clock=clock)
                with ConsoleServer(provider,TlsServerPolicy(cert,key),profile="test") as server:
                    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                    try:
                        console=ConsoleClient(f"https://127.0.0.1:{server.server_port}",TlsClientPolicy(ca_file=cert),profile="test")
                        ctx=console.session(tokens[0],web_scope)
                        state=ShiftReview(ctx["actor_id"])
                        session=SimpleNamespace(token=tokens[0],scope=web_scope,csrf="fixture",expires=1500,shift=state)
                        shift=new_id()
                        assert console.call(tokens[0],web_scope,"shift-create",{"shift_id":shift,"department":dept,"name":"Synthetic desk","starts":"2027-01-01T08:00:00.000Z","ends":"2027-01-01T09:00:00.000Z","capacity":2})=={"state":"created"}
                        def review():
                            current,result=invoke(console,session,ctx,{"csrf":"fixture","command":"shift-review-target","action":"shift-assign","shift":shift,"member":members[1]},clock)
                            assert result is None
                            assert 'value="shift-confirm-target"' in panel(session,ctx,current,clock())
                            return {"csrf":"fixture","reference":state.review.reference}
                        fields=review()
                        with store.transaction() as db:
                            db.execute("UPDATE staff_shifts SET name='Changed desk' WHERE id=?",(shift,))
                        current=view(console,session,ctx);html=panel(session,ctx,current,clock())
                        assert 'value="shift-confirm-target"' not in html and 'value="shift-cancel-target"' in html
                        try:invoke(console,session,ctx,{**fields,"command":"shift-confirm-target"},clock)
                        except ValueError:pass
                        else:raise AssertionError("Changed shift was dispatched")
                        assert store.connection.execute("SELECT count(*) FROM staff_shift_assignments").fetchone()[0]==0
                        print("PASS actual renamed Staff shift withholds stale confirmation; no assignment")
                        fields=review()
                        current,result=invoke(console,session,ctx,{**fields,"command":"shift-cancel-target"},clock)
                        assert result=={"state":"review-cancelled"} and state.review is None
                        assert store.connection.execute("SELECT count(*) FROM staff_shift_assignments").fetchone()[0]==0
                        print("PASS exact unsent browser cancellation leaves owning assignments untouched")
                        fields=review()
                        current,result=invoke(console,session,ctx,{**fields,"command":"shift-confirm-target"},clock)
                        assert result=={"state":"assigned"} and "The owning Staff-System assigned" in outcome(result)
                        assert store.connection.execute("SELECT count(*) FROM staff_shift_assignments").fetchone()[0]==1
                        print("PASS refreshed exact browser assignment returns actual owning success")
                    finally:server.shutdown();thread.join(timeout=5)
    print("Verified exact Staff source blobs:",count)

if __name__=="__main__":
    main(*(Path(x).resolve(strict=True) for x in sys.argv[1:]))
