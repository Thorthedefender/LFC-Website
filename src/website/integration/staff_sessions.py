"""Test-only memory sessions, never issue from unverified browser input."""
from dataclasses import dataclass,field
from hashlib import sha256
import secrets,re
from threading import RLock
from time import time
from lfc_foundation.security import SecretValue
from .staff import StaffOperationsClient
from .console import ConsoleClient
from ..editorial.authority import Scope

COOKIE="lfc_staff_session"


@dataclass(frozen=True)
class StaffSession:
    scope:Scope
    token:SecretValue=field(repr=False)
    expires:int
    csrf:str=field(repr=False)
    reg_token:SecretValue|None=field(default=None,repr=False)
    website_token:SecretValue|None=field(default=None,repr=False)


class StaffSessions:
    def __init__(self,client:StaffOperationsClient,*,profile,clock=time,console=None):
        if profile!="test" or type(client) is not StaffOperationsClient:raise ValueError("TEST_STAFF_SESSION_REQUIRED")
        if console is not None and type(console) is not ConsoleClient:raise ValueError("INVALID_CONSOLE")
        self.client,self.clock,self.console=client,clock,console
        self._entries={};self._lock=RLock()

    def open(self,token,scope,reg_token=None,website_token=None):
        """Trusted fixture bootstrap only; owning Staff must first authorize dashboard."""
        now=int(self.clock())
        if self.console is None:
            self.client.dashboard(token,scope);expires=now+300
        else:
            context=self.console.session(token,scope);expires=min(now+300,context["expires_at_epoch"])
        if expires<=now or (reg_token is not None and type(reg_token) is not SecretValue) or (website_token is not None and type(website_token) is not SecretValue):raise ValueError("INVALID_SESSION")
        secret=secrets.token_urlsafe(32)
        with self._lock:
            self._entries={k:v for k,v in self._entries.items() if v.expires>now}
            if len(self._entries)>=100:raise ValueError("SESSION_LIMIT")
            self._entries[sha256(secret.encode()).hexdigest()]=StaffSession(scope,token,expires,secrets.token_urlsafe(32),reg_token,website_token)
        return secret

    @staticmethod
    def cookie(secret):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}",secret):raise ValueError("INVALID_SESSION")
        return f"{COOKIE}={secret}; Secure; HttpOnly; SameSite=Strict; Path=/staff; Max-Age=300"

    def get(self,cookie):
        if type(cookie) is not str or not re.fullmatch(COOKIE+r"=[A-Za-z0-9_-]{43}",cookie):return None
        key=sha256(cookie.split("=",1)[1].encode()).hexdigest()
        with self._lock:
            session=self._entries.get(key)
            if not session or session.expires<=int(self.clock()):
                self._entries.pop(key,None);return None
            return session

    def revoke(self,secret):
        with self._lock:self._entries.pop(sha256(secret.encode()).hexdigest(),None)
