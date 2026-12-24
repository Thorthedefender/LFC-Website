"""Explicit combined private attendee + invited Staff self-account TEST Website.

Existing public and attendee-only listeners do not enable the Staff routes.
No Staff operations, privileged editor/HR, owner panel or real identities.
"""
from dataclasses import dataclass
import re
from .private_attendee_bench import PrivateAttendeeServer,PrivateAttendeeHandler,GETS,POSTS
from .public_bench import PublicBenchBinding
from .integration.registration import RegistrationClient
from .integration.staff_account_login import StaffAccountLogin,GETS as STAFF_GETS,POSTS as STAFF_POSTS
from .integration.staff_account_sessions import COOKIE as STAFF_COOKIE
from .integration.attendee_sessions import COOKIE as ATTENDEE_COOKIE
from .presentation.pages import layout


@dataclass(frozen=True)
class PrivateTrainingBinding:
    bind:str
    peers:tuple
    lifetime:int=900
    loopback_probe:bool=False

    def __post_init__(self):
        PublicBenchBinding(self.bind,self.peers,self.lifetime,self.loopback_probe)


class PrivateTrainingHandler(PrivateAttendeeHandler):
    server_version="LFC-Website-Private-Accounts"
    gets,posts=GETS|STAFF_GETS,POSTS|STAFF_POSTS

    def cookie_allowed(self,path):
        cookie=self.headers.get("Cookie")
        if cookie is None:return False
        if path=="/staff" or path.startswith("/staff/"):
            return re.fullmatch(STAFF_COOKIE+r"=[A-Za-z0-9_-]{43}",cookie) is not None
        return super().cookie_allowed(path) and re.fullmatch(ATTENDEE_COOKIE+r"=[A-Za-z0-9_-]{43}",cookie) is not None

    def do_GET(self):
        if self.path in STAFF_GETS:return self.server.staff_account_login.get(self)
        if self.path=="/":
            return self.respond(200,layout("/","LFC private training",
                '<p>One TEST website, two separate account realms. Use synthetic accounts only.</p>'
                '<div class="cards"><article><h2>Attendee</h2><p>Free training registration and your own receipt.</p><a class="button" href="/attendee">Attendee account</a></article>'
                '<article><h2>Invited Staff</h2><p>Sign in with your TEST passphrase and authenticator.</p><a class="button" href="/staff">Staff account</a></article></div>',
                training_only=True,training_staff=True,status="Private TEST bench only"),"text/html; charset=utf-8")
        return super().do_GET()

    def do_POST(self):
        if self.path in STAFF_POSTS:return self.server.staff_account_login.post(self)
        return super().do_POST()


class RecoveryTrainingHandler(PrivateTrainingHandler):
    from .integration.local_recovery_login import ROUTES
    gets,posts=PrivateTrainingHandler.gets|ROUTES,PrivateTrainingHandler.posts|ROUTES

    def do_GET(self):
        if self.path in self.ROUTES:return self.server.attendee_recovery.get(self)
        return super().do_GET()

    def do_POST(self):
        if self.path in self.ROUTES:return self.server.attendee_recovery.post(self)
        return super().do_POST()


class StaffRecoveryTrainingHandler(PrivateTrainingHandler):
    from .integration.staff_recovery_login import ROUTES as STAFF_RECOVERY_ROUTES
    gets,posts=PrivateTrainingHandler.gets|STAFF_RECOVERY_ROUTES,PrivateTrainingHandler.posts|STAFF_RECOVERY_ROUTES

    def do_GET(self):
        if self.path in self.STAFF_RECOVERY_ROUTES:return self.server.staff_recovery.get(self)
        return super().do_GET()

    def do_POST(self):
        if self.path in self.STAFF_RECOVERY_ROUTES:return self.server.staff_recovery.post(self)
        return super().do_POST()


class BothRecoveryTrainingHandler(StaffRecoveryTrainingHandler,RecoveryTrainingHandler):
    gets=StaffRecoveryTrainingHandler.gets|RecoveryTrainingHandler.gets
    posts=StaffRecoveryTrainingHandler.posts|RecoveryTrainingHandler.posts


class PrivateTrainingServer(PrivateAttendeeServer):
    binding_type=PrivateTrainingBinding

    def __init__(self,binding,port,runtime,tls,assets=None,store_root=None,*,registration,attendee_sessions,attendee_login,staff_account_login,attendee_recovery=None,staff_recovery=None):
        if (type(staff_account_login) is not StaffAccountLogin or type(registration) is not RegistrationClient
                or staff_account_login.sessions.client.scope!=registration.scope):
            raise ValueError("EXPLICIT_SAME_SCOPE_STAFF_ACCOUNT_REQUIRED")
        if attendee_recovery is not None:
            from .integration.local_recovery_login import LocalRecoveryLogin
            if type(attendee_recovery) is not LocalRecoveryLogin or attendee_recovery.login is not attendee_login:
                raise ValueError("EXPLICIT_SAME_SESSION_ATTENDEE_RECOVERY_REQUIRED")
        if staff_recovery is not None:
            from .integration.staff_recovery_login import StaffRecoveryLogin
            if type(staff_recovery) is not StaffRecoveryLogin or staff_recovery.login is not staff_account_login:
                raise ValueError("EXPLICIT_SAME_SESSION_STAFF_RECOVERY_REQUIRED")
        self.staff_recovery=staff_recovery
        self.attendee_recovery=attendee_recovery
        self.staff_account_login=staff_account_login
        super().__init__(binding,port,runtime,tls,assets,store_root,
            registration=registration,attendee_sessions=attendee_sessions,attendee_login=attendee_login)

    @property
    def handler_class(self):
        if self.staff_recovery is not None:
            return BothRecoveryTrainingHandler if self.attendee_recovery is not None else StaffRecoveryTrainingHandler
        return RecoveryTrainingHandler if self.attendee_recovery is not None else PrivateTrainingHandler
