"""Dev-only invited synthetic Staff account fixture, no LAN enrollment route."""
from lfc_foundation.config import Config
from lfc_foundation.data import LocalStore,StoreConfig
from lfc_foundation.identity import SyntheticAuthority
from lfc_foundation.security import SecretValue
from lfc_foundation.values import new_id
from staff_system.identity import StaffAuthority,Invitations,seed_test_operator
from staff_system.identity.directory import ADMIN_ACTIONS
from staff_system.identity.local_credentials import LocalStaffCredentials
from staff_system.identity.local_mfa import otp
from staff_system.identity.local_server import LocalCredentialProvider,LocalCredentialServer
from staff_system.identity.browser_local_server import BrowserCredentialProvider,BrowserCredentialServer
from website.integration.staff_account_client import StaffAccountClient
from website.integration.staff_account_sessions import StaffAccountSessions
from website.integration.staff_account_login import StaffAccountLogin

HANDLE="test-browser-staff"
PASSWORD="Synthetic invited Staff browser passphrase"


def fixture(f,tls,client_tls,serve,*,recovery=False):
    # Only synthetic fixture secrets, never exposed by the fixture HTTP routes.
    seed=SecretValue(b"S"*32);wrap=SecretValue(b"W"*32)
    offset=[0]
    def clock():return f.clock()+offset[0]
    def advance():offset[0]+=30
    def current_otp():return otp(seed.reveal_bytes(),clock()//30)
    with LocalStore(StoreConfig(f.staff_root,"LFC-Staff-System","test")) as store:
        enrollment_clock=lambda:clock()-31
        local=LocalStaffCredentials(store,wrap,clock=enrollment_clock)
        trust=local.trust("windows-staff")
        issuer=SyntheticAuthority(Config(profile="test"),trust,clock=enrollment_clock)
        authority=StaffAuthority(store,trust,issuer,clock=enrollment_clock)
        admins=[]
        for _ in range(2):
            subject=new_id();seed_test_operator(store,trust,f.staff_scope,subject,new_id(),clock()+1000)
            admins.append(issuer.issue(subject," ".join(ADMIN_ACTIONS)).access)
        inv=Invitations(authority);req=inv.request(admins[0],f.staff_scope,new_id(),"volunteer",clock()+120)
        assert inv.approve(admins[1],f.staff_scope,req)=="approved"
        gift=inv.issue(admins[0],f.staff_scope,req)
        actor=local.enroll(gift.secret,HANDLE,SecretValue(PASSWORD.encode()),seed,
                           SecretValue(otp(seed.reveal_bytes(),enrollment_clock()//30).encode()))
    native=serve(LocalCredentialServer(LocalCredentialProvider(f.staff_root,wrap,profile="test",clock=clock),tls,profile="test"))
    upstream=serve(BrowserCredentialServer(BrowserCredentialProvider(f.staff_root,wrap,profile="test",clock=clock),tls,profile="test"))
    client=StaffAccountClient(f"https://127.0.0.1:{upstream.server_port}",client_tls,profile="test",scope=f.web_scope,clock=clock)
    sessions=StaffAccountSessions(client,profile="test",clock=clock)
    login=StaffAccountLogin(sessions,profile="test")
    recovery_login=None
    if recovery:
        from staff_system.identity.local_recovery_server import BrowserRecoveryProvider,BrowserRecoveryServer
        from website.integration.staff_recovery_client import StaffRecoveryClient
        from website.integration.staff_recovery_login import StaffRecoveryLogin
        upstream_recovery=serve(BrowserRecoveryServer(BrowserRecoveryProvider(f.staff_root,wrap,profile="test",clock=clock),tls,profile="test"))
        recovery_login=StaffRecoveryLogin(login,StaffRecoveryClient(f"https://127.0.0.1:{upstream_recovery.server_port}",client_tls,
            profile="test",clock=clock),profile="test")
    return login,{"handle":HANDLE,"password":PASSWORD,"actor":actor,"otp":current_otp,"advance":advance,
                  "native_origin":f"https://127.0.0.1:{native.server_port}"},recovery_login
