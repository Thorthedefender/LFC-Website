"""Explicit synthetic-only attendee HTTPS listener, separate from public bench.

This module is a host-owned entry point, never a production/web CLI default.
The Reg-owned account and order providers remain on verified TLS loopback.
"""
from dataclasses import dataclass
from http.server import HTTPServer
from time import monotonic
from urllib.parse import urlsplit
import re

from lfc_foundation.security import TlsServerPolicy
from .http_server import Handler,LocalServer
from .integration.attendee_sessions import AttendeeSessions
from .integration.local_login import LocalAttendeeLogin
from .integration.registration import RegistrationClient
from .presentation.pages import layout
from .public_bench import PublicBenchBinding
from .runtime import WebsiteRuntime

GETS=frozenset(("/","/registration","/attendee","/attendee/signin","/attendee/create","/attendee/password"))
POSTS=frozenset(("/attendee/signin","/attendee/create","/attendee/password","/attendee/profile",
                 "/attendee/profile-change","/attendee/reserve","/attendee/cart-recover","/attendee/cart-remove","/attendee/checkout","/attendee/badge",
                 "/attendee/order-badge","/attendee/new-cart","/attendee/logout"))
ORDER=re.compile(r"/attendee/orders/[a-f0-9-]{36}")


@dataclass(frozen=True)
class PrivateAttendeeBinding:
    bind:str
    peers:tuple
    lifetime:int=900
    loopback_probe:bool=False

    def __post_init__(self):
        # Identical literal IPv4 and bounded membership validation; distinct
        # binding type prevents accidentally enabling accounts on public mode.
        PublicBenchBinding(self.bind,self.peers,self.lifetime,self.loopback_probe)


class PrivateAttendeeHandler(Handler):
    gets,posts=GETS,POSTS

    def cookie_allowed(self,path):
        return path=="/attendee" or path.startswith("/attendee/")

    server_version="LFC-Website-Private-Training"

    def handle_expect_100(self):
        self._json(403,{"code":"PRIVATE_TRAINING_DENIED"})
        return False

    def parse_request(self):
        if not super().parse_request():return False
        def deny(status=403):
            self._json(status,{"code":"PRIVATE_TRAINING_DENIED"})
            return False
        if (self.command not in ("GET","POST")
                or not self.server.attendee_request_allowed(self,post=self.command=="POST")):
            return deny()
        target=self.requestline.split()[1]
        if (not target.startswith("/") or target.startswith("//") or "\\" in target or "#" in target
                or len(target)>1024 or any(ord(c)<32 or ord(c)>=127 for c in target)):
            return deny()
        parts=urlsplit(target);path=parts.path
        if parts.query or parts.scheme or parts.netloc or parts.fragment:return deny()
        if self.command=="GET":
            if self.headers.get_all("Content-Length") is not None:return deny()
            if path not in self.gets and path not in self.server.assets and not ORDER.fullmatch(path):
                return deny(404)
        elif path not in self.posts:return deny(404)
        if self.headers.get_all("Cookie") is not None and not self.cookie_allowed(path):
            return deny()
        return True

    def do_GET(self):
        if self.path=="/":
            return self.respond(200,layout("/","Attendee training",
                '<p>Use only synthetic test information. Your training account and free registration stay in the selected TEST database.</p>'
                '<a class="button" href="/attendee">Open my account</a> <a href="/registration">Free training tickets</a>',
                realm="attendee",training_only=True,status="Private TEST bench only"),"text/html; charset=utf-8")
        return super().do_GET()


class PrivateAttendeeServer(LocalServer):
    """Bounded peer-allowlisted native Website account site, no Staff realm."""

    training_only=True
    binding_type=PrivateAttendeeBinding

    def __init__(self,binding,port,runtime,tls,assets=None,store_root=None,*,registration,attendee_sessions,attendee_login):
        if (type(binding) is not self.binding_type or type(runtime) is not WebsiteRuntime
                or runtime.profile!="test" or type(tls) is not TlsServerPolicy or tls.minimum_version!="1.3"
                or type(port) is not int or not (port==0 or 1024<=port<=65535)
                or type(registration) is not RegistrationClient or type(attendee_sessions) is not AttendeeSessions
                or type(attendee_login) is not LocalAttendeeLogin
                or attendee_sessions.credentials is None or not attendee_sessions.require_peer
                or attendee_sessions.client is not registration
                or attendee_login.sessions is not attendee_sessions):
            raise ValueError("EXPLICIT_PRIVATE_TEST_ACCOUNTS_REQUIRED")
        self.binding=binding
        self.deadline=monotonic()+binding.lifetime
        super().__init__(port,runtime,tls,assets,store_root,registration=registration,
            attendee_sessions=attendee_sessions,attendee_login=attendee_login)

    @property
    def listener_address(self):return self.binding.bind

    @property
    def handler_class(self):return PrivateAttendeeHandler

    def configure_tls(self,tls):
        self._tls_context=tls.context()

    def active(self):return monotonic()<self.deadline

    def attendee_peer_allowed(self,address):
        return self.active() and address in self.binding.peers

    def get_request(self):
        sock,peer=HTTPServer.get_request(self)
        try:
            if not self.attendee_peer_allowed(peer[0]):raise OSError("PRIVATE_TRAINING_PEER_DENIED")
            sock.settimeout(min(3,max(.001,self.deadline-monotonic())))
            wrapped=self._tls_context.wrap_socket(sock,server_side=True)
            if not self.active():
                wrapped.close();raise OSError("PRIVATE_TRAINING_EXPIRED")
            return wrapped,peer
        except BaseException:
            sock.close();raise
