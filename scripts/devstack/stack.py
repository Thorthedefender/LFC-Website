"""Wire actual independently pinned dev providers on TLS loopback and clean up."""
from contextlib import ExitStack,contextmanager
from pathlib import Path
from threading import Thread
import os,subprocess,tempfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from lfc_foundation.config import Config
from lfc_foundation.data import LocalStore,StoreConfig
from lfc_foundation.permissions import Grant
from lfc_foundation.security import SecretValue,TlsClientPolicy,TlsServerPolicy
from lfc_foundation.values import new_id
from staff_system.integration import EventReferenceProvider,ServiceDirectory,ReferenceServer
from staff_system.integration.desk_client import RegDeskClient
from staff_system.integration.website_grants import WebsiteGrantProvider
from staff_system.integration.website_grants_server import WebsiteGrantServer
from staff_system.program import PublicProgramProvider,PublicProgramServer
from staff_system.console import ConsoleProvider,ConsoleServer
from staff_system.logistics.provider import LogisticsProvider
from staff_system.logistics.server import LogisticsServer
from staff_system.offline import RegOfflineClient
from staff_system.offline.gateway import OfflineGateway
from staff_system.offline.gateway_server import OfflineGatewayServer
from reg_system.integration import StaffEventClient
from reg_system.payments import SyntheticRail
from reg_system.badges.credential import BadgeCredential
from reg_system.desk import DeskProvider,DeskServer
from reg_system.offline.transport import OfflineProvider,OfflineServer
from reg_system.webapi import RegistrationProvider,RegistrationServer
from reg_system.portal import PortalProvider,PortalServer
from website.editorial import migrate
from website.editorial.authority import EditorialAuthority,StaffGrantClient
from website.editorial.service import Editorial
from website.integration.console import ConsoleClient
from website.integration.staff import StaffOperationsClient,PublicStaffClient
from website.integration.staff_sessions import StaffSessions
from website.integration.registration import RegistrationClient
from website.integration.attendee_sessions import AttendeeSessions
from website.integration.editorial_browser import EditorialBrowser
from website.runtime import WebsiteRuntime
from website.http_server import LocalServer
from .seeds import Fixture
from .http import FixtureHandler,FixtureLogin

def url(s):return f"https://127.0.0.1:{s.server_port}"
@contextmanager
def stack(assets, *, public_bench=False, local_accounts=False, private_bench=False, staff_browser=False,fixture=None,recovery=False,staff_recovery=False):
    if (recovery or staff_recovery) and not staff_browser:raise ValueError("EXPLICIT_COMBINED_RECOVERY_SITE_REQUIRED")
    if staff_browser and not (private_bench and local_accounts):raise ValueError("PRIVATE_ACCOUNT_SITE_REQUIRED")
    if private_bench and not local_accounts:raise ValueError("LOCAL_ACCOUNTS_REQUIRED")
    with tempfile.TemporaryDirectory(prefix="lfc-demo-") as directory, ExitStack() as cleanup:
        root=Path(directory);f=Fixture(root) if fixture is None else fixture
        if type(f) is not Fixture:raise ValueError("EXPLICIT_SYNTHETIC_FIXTURE_REQUIRED")
        cert,key=root/"cert.pem",root/"key.pem"
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-sha256","-nodes","-keyout",str(key),"-out",str(cert),"-days","1","-subj","/CN=lfc-synthetic-demo","-addext","subjectAltName=IP:127.0.0.1","-addext","basicConstraints=critical,CA:TRUE"],check=True,capture_output=True,timeout=20)
        key.chmod(0o600);tls=TlsServerPolicy(cert,key);client_tls=TlsClientPolicy(ca_file=cert)
        def serve(server):
            cleanup.enter_context(server);thread=Thread(target=server.serve_forever,daemon=True);thread.start()
            def stop():server.shutdown();thread.join(3)
            cleanup.callback(stop);return server
        reference=serve(ReferenceServer(EventReferenceProvider(f.staff_root,f.service_trust,f.service_issuer,ServiceDirectory(f.service_trust.issuer,f.service_subject,f.service_actor),
            (Grant(f.service_actor,"service",f.org,f.event,"staff.event.reference","allow",f.now+500),),profile="test",clock=f.clock),tls,profile="test"))
        staff_client=StaffEventClient(url(reference),lambda:f.service_token,client_tls,profile="test")
        f.seed_reg(staff_client,free_training=private_bench)
        signing=Ed25519PrivateKey.generate();rail=SyntheticRail(root/"rail",SecretValue(signing.private_bytes_raw()),profile="test")
        badge=Ed25519PrivateKey.generate();credential=BadgeCredential(SecretValue(badge.private_bytes_raw()),badge.public_key().public_bytes_raw(),profile="test")
        desk=serve(DeskServer(DeskProvider(f.reg_root,f.rt,f.ri,f,f.grants,staff_client,credential,rail,signing.public_key().public_bytes_raw(),profile="test",clock=f.clock),tls,profile="test"))
        offline_key=Ed25519PrivateKey.generate()
        reg_offline=serve(OfflineServer(OfflineProvider(f.reg_root,f.rt,f.ri,f,f.grants,staff_client,credential,SecretValue(offline_key.private_bytes_raw()),profile="test",clock=f.clock),tls,profile="test"))
        staff_offline=serve(OfflineGatewayServer(OfflineGateway(f.staff_root,f.st,f.si,f.rt,f.ri,RegOfflineClient(url(reg_offline),client_tls,profile="test"),offline_key.public_key().public_bytes_raw(),profile="test",clock=f.clock),tls,profile="test"))
        gateway=serve(ConsoleServer(ConsoleProvider(f.staff_root,f.st,f.si,profile="test",clock=f.clock,reg_trust=f.rt,reg_introspector=f.ri,
            reg_client=RegDeskClient(url(desk),client_tls,profile="test",api_version="1.2.0"),incident_keys={(f.org,f.event):SecretValue(os.urandom(32))}),tls,profile="test"))
        operations=serve(LogisticsServer(LogisticsProvider(f.staff_root,f.st,f.si,profile="test",clock=f.clock),tls,profile="test"))
        public=serve(PublicProgramServer(PublicProgramProvider(f.staff_root,profile="test"),tls,profile="test"))
        grants=serve(WebsiteGrantServer(WebsiteGrantProvider(f.staff_root,f.st,f.si,profile="test",clock=f.clock),tls,profile="test"))
        credential_client=None
        attendee_trust,attendee_introspector=f.attendee_trust,f
        if local_accounts:
            from reg_system.identity.local_credentials import LocalAttendeeCredentials,OwningStoreIntrospector
            from reg_system.identity.local_server import LocalCredentialProvider,LocalCredentialServer
            from website.integration.local_credentials import LocalCredentialClient
            from website.integration.local_login import LocalAttendeeLogin
            with LocalStore(StoreConfig(f.reg_root,"LFC-Reg-System","test")) as store:
                attendee_trust=LocalAttendeeCredentials(store,clock=f.clock).trust("website-attendee")
            attendee_introspector=OwningStoreIntrospector(f.reg_root,"website-attendee",clock=f.clock)
            recovery_provider=None
            if recovery:
                from reg_system.identity.local_recovery_server import LocalRecoveryProvider
                recovery_provider=LocalRecoveryProvider(f.reg_root,profile="test",clock=f.clock)
            credential_server=serve(LocalCredentialServer(LocalCredentialProvider(f.reg_root,profile="test",clock=f.clock),tls,profile="test",recovery=recovery_provider))
            credential_client=LocalCredentialClient(url(credential_server),client_tls,profile="test")
        registration=serve(RegistrationServer(RegistrationProvider(f.reg_root,attendee_trust,attendee_introspector,staff_client,profile="test",clock=f.clock,rail=rail,settlement_key=signing.public_key().public_bytes_raw(),badge_credential=credential),tls,profile="test"))
        portal=serve(PortalServer(PortalProvider(f.reg_root,attendee_trust,attendee_introspector,profile="test",clock=f.clock),tls,profile="test"))
        reg=RegistrationClient(url(registration),url(portal),client_tls,profile="test",scope=f.web_scope)
        attendees=AttendeeSessions(reg,profile="test",clock=f.clock,credentials=credential_client)
        local_login=LocalAttendeeLogin(attendees,credential_client,profile="test") if local_accounts else None
        staff=StaffSessions(StaffOperationsClient(url(operations),client_tls,profile="test"),profile="test",clock=f.clock,console=ConsoleClient(url(gateway),client_tls,profile="test"))
        auth=EditorialAuthority(f.wt,f.wi,StaffGrantClient(url(grants),client_tls,profile="test"),clock=f.clock)
        with LocalStore(StoreConfig(f.web_root,"LFC-Website","test")) as store:
            migrate(store);ed=Editorial(store,auth);page=new_id()
            assert ed.draft(*f.roles["editor"],f.web_scope,page,"venue-travel",0,f.named("Synthetic venue travel"),"Demo only. No venue booking.")=="drafted"
            assert ed.publish(*f.roles["publisher"],f.web_scope,page,1,published=True)=="published"
        runtime=WebsiteRuntime(Config(profile="test"));runtime.start();cleanup.callback(runtime.stop)
        web=LocalServer(0,runtime,tls,assets,f.web_root,staff_public=PublicStaffClient(url(public),client_tls,profile="test",scopes=(f.web_scope,)),
            staff_sessions=staff,registration=reg,attendee_sessions=attendees,editorial_browser=EditorialBrowser(f.web_root,auth,profile="test"),attendee_login=local_login)
        web.RequestHandlerClass=FixtureHandler
        web.fixture_login=FixtureLogin({**({} if local_accounts else {"attendee":lambda:("/attendee",attendees.cookie(attendees.open(f.attendee_token())))}),
            "staff":lambda:("/staff",staff.cookie(staff.open(f.staff_tokens[0],f.web_scope,f.reg_tokens[0]))),
            **{role:(lambda r=role:("/staff/editorial",staff.cookie(staff.open(f.roles[r][0],f.web_scope,website_token=f.roles[r][1])))) for role in f.roles}})
        serve(web)
        published=None
        if public_bench:
            from website.public_bench import PublicBenchBinding, PublicBenchServer
            published=serve(PublicBenchServer(PublicBenchBinding("127.0.0.1", ("127.0.0.1",), loopback_probe=True),
                0,runtime,tls,assets,f.web_root,staff_public=web.staff_public,registration=reg))
        private=None;browser_fixture=None
        if private_bench:
            from website.private_attendee_bench import PrivateAttendeeBinding, PrivateAttendeeServer
            private_sessions=AttendeeSessions(reg,profile="test",clock=f.clock,credentials=credential_client,require_peer=True)
            private_login=LocalAttendeeLogin(private_sessions,credential_client,profile="test")
            if staff_browser:
                from .staff_browser import fixture as staff_account_fixture
                from website.private_training_site import PrivateTrainingBinding,PrivateTrainingServer
                staff_login,browser_fixture,staff_recovery_login=staff_account_fixture(f,tls,client_tls,serve,recovery=staff_recovery)
                recovery_login=None
                if recovery:
                    from website.integration.local_recovery_client import LocalRecoveryClient
                    from website.integration.local_recovery_login import LocalRecoveryLogin
                    recovery_login=LocalRecoveryLogin(private_login,LocalRecoveryClient(url(credential_server),client_tls,
                        profile="test",clock=f.clock),profile="test")
                private=serve(PrivateTrainingServer(PrivateTrainingBinding("127.0.0.1",("127.0.0.1",),loopback_probe=True),
                    0,runtime,tls,assets,f.web_root,registration=reg,attendee_sessions=private_sessions,attendee_login=private_login,
                    staff_account_login=staff_login,attendee_recovery=recovery_login,staff_recovery=staff_recovery_login))
            else:
                private=serve(PrivateAttendeeServer(PrivateAttendeeBinding("127.0.0.1",("127.0.0.1",),loopback_probe=True),
                    0,runtime,tls,assets,f.web_root,registration=reg,attendee_sessions=private_sessions,attendee_login=private_login))
        # Developer-only handoff files, confined to the private disposable fixture root.
        from json import dumps
        win_cfg=root/"windows-fixture.json"
        win_cfg.write_text(dumps({"profile":"synthetic-test","console_origin":url(gateway),"logistics_origin":url(operations),"offline_origin":url(staff_offline),"org_id":f.org,"event_id":f.event,"fixture_epoch":f.now,"fixture_created_epoch_ms":f.wall_epoch_ms},indent=2))
        proofs={}
        for role,secret in (("staff",f.staff_tokens[0]),("reg",f.reg_tokens[0])):
            path=root/(role+"-synthetic-proof.txt")
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"wb") as file:file.write(secret.reveal_bytes())
            proofs[role]=path
        yield {"staff_browser_fixture":browser_fixture,"private_bench_url":url(private) if private else None,"private_bench":private,"public_bench_url":url(published) if published else None,"public_bench":published,"windows_config":win_cfg,"windows_proofs":proofs,"url":url(web),"ca":cert,"codes":web.fixture_login.codes,"org":f.org,"event":f.event,"staff_public":url(public),"staff_console":url(gateway),"staff_logistics":url(operations)}
