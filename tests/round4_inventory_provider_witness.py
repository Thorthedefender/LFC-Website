"""Exact owning Staff TEST inventory -> HTTPS Website adapter and renderer."""
from pathlib import Path
from threading import Thread
import subprocess,sys,tempfile
from round4_workboard_provider_witness import verify_source

ROOT=Path(__file__).resolve().parents[1]
STAFF_TREE="86c4c715882428aaa7367772307e357f8dd802a6"

def main(staff,foundation):
    blobs=verify_source(staff,STAFF_TREE)
    sys.path[:0]=[str(staff/"src"),str(ROOT/"src")]
    from staff_system.bootstrap import verified_foundation
    with verified_foundation(foundation),tempfile.TemporaryDirectory() as tmp:
        from lfc_foundation.config import Config
        from lfc_foundation.data import LocalStore,StoreConfig
        from lfc_foundation.identity import TrustPolicy,SyntheticAuthority
        from lfc_foundation.security import SecretValue,TlsServerPolicy,TlsClientPolicy
        from lfc_foundation.values import new_id
        from staff_system.domain import EventScope,StaffRepository,migrate
        from staff_system.identity import StaffAuthority,Invitations,seed_test_operator
        from staff_system.identity.directory import ADMIN_ACTIONS
        from staff_system.logistics import Inventory
        from staff_system.logistics.provider import LogisticsProvider
        from staff_system.logistics.server import LogisticsServer
        from website.editorial.authority import Scope
        from website.integration.staff import StaffOperationsClient
        from round4_inventory_view import section,ident
        root=Path(tmp);cert=root/"cert.pem";key=root/"key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes",
            "-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=synthetic-inventory",
            "-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],
            check=True,capture_output=True,timeout=20)
        trust=TrustPolicy("https://staff.synthetic.invalid","lfc-staff-api","staff",staff_acr="urn:lfc:test:mfa")
        issuer=SyntheticAuthority(Config(profile="test"),trust,clock=lambda:1000)
        store_root=root/"staff"
        with LocalStore(StoreConfig(store_root,"LFC-Staff-System","test")) as store:
            migrate(store);repo=StaffRepository(store);org,con,venue,event,dept=[new_id() for _ in range(5)]
            scope=EventScope(org,event);webscope=Scope(org,event)
            repo.create_organization(org,"Synthetic org");repo.create_convention(org,con,"Synthetic con")
            repo.create_venue(org,venue,"Synthetic venue")
            repo.create_edition(scope,con,venue,"Synthetic event","2027-01-01T00:00:00.000Z","2027-01-02T00:00:00.000Z")
            repo.create_department(scope,dept,"Synthetic department")
            admins=[]
            for _ in range(2):
                subject=new_id();seed_test_operator(store,trust,scope,subject,new_id(),2000)
                admins.append(issuer.issue(subject," ".join(ADMIN_ACTIONS)).access)
            auth=StaffAuthority(store,trust,issuer,clock=lambda:1000)
            inv=Invitations(auth);subject=new_id()
            req=inv.request(admins[0],scope,subject,"volunteer",1800)
            assert inv.approve(admins[1],scope,req)=="approved"
            invite=inv.issue(admins[0],scope,req)
            ordinary=issuer.issue(subject,"staff.shift.read staff.inventory.manage staff.shift.manage").access
            assert inv.accept(invite.secret,ordinary)=="accepted"
            inventory=Inventory(auth);admin=admins[0]
            for n in (*range(1,98),200,201,202):
                assert inventory.create(admin,scope,ident(n),dept,"Fixture radios",2)=="created"
            loans={n:new_id() for n in (200,201,202)}
            for n,quantity in ((200,1),(201,2),(202,2)):
                assert inventory.checkout(admin,scope,loans[n],ident(n),invite.membership_id,quantity)=="checked-out"
            provider=LogisticsProvider(store_root,trust,issuer,profile="test",clock=lambda:1000)
            with LogisticsServer(provider,TlsServerPolicy(cert,key),profile="test") as server:
                thread=Thread(target=server.serve_forever,daemon=True);thread.start()
                try:
                    client=StaffOperationsClient(f"https://127.0.0.1:{server.server_port}",TlsClientPolicy(ca_file=cert),profile="test")
                    def read(token=admin):return client.dashboard(SecretValue(token.encode()),webscope)
                    view=read();html=section(view)
                    assert not view["truncated"] and "Inventory records shown: 100" in html
                    assert all(x in html for x in ("Exhausted (2 shown)","Partially checked out (1 shown)","Fully available (97 shown)"))
                    assert html.index(ident(201))<html.index(ident(202))<html.index(ident(200))<html.index(ident(1))
                    print("PASS exact 100-record provider response; identical names, exact grouped references")
                    for n in (98,99,100):
                        assert inventory.create(admin,scope,ident(n),dept,"Fixture radios",2)=="created"
                    view=read();html=section(view,"Previous result recorded")
                    assert view["truncated"] and "Inventory records shown: 100" in html
                    assert "Overall response limited; inventory completeness is not established." in html
                    assert all(ident(n) in html for n in (201,202,200)) and ident(98) not in html
                    print("PASS 103-record owning inventory; limited response still shows critical stock")
                    assert inventory.return_loan(admin,scope,loans[201])=="returned"
                    html=section(read())
                    assert "Exhausted (1 shown)" in html and ident(201) not in html and ident(98) in html
                    html=section(read(ordinary))
                    assert "Inventory records shown: 0" in html and "No inventory records returned for this role." in html
                    assert "Fixture radios" not in html and ident(202) not in html
                    print("PASS return refresh and ordinary role projection; no inventory disclosure")
                finally:
                    server.shutdown();thread.join(5)
    print("Verified exact Staff source blobs:",blobs)

if __name__=="__main__":
    main(*(Path(x).resolve(strict=True) for x in sys.argv[1:]))
