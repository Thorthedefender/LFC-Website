"""Test-only memory sessions, never issue from unverified browser input."""
from dataclasses import dataclass,field
from hashlib import sha256
import secrets,re
from threading import RLock
from time import time
from lfc_foundation.security import SecretValue
from .staff import StaffOperationsClient
from ..editorial.authority import Scope

COOKIE="lfc_staff_session"


@dataclass(frozen=True)
class StaffSession:
    scope:Scope
    token:SecretValue=field(repr=False)
    expires:int


class StaffSessions:
    def __init__(self,client:StaffOperationsClient,*,profile,clock=time):
        if profile!="test" or type(client) is not StaffOperationsClient:raise ValueError("TEST_STAFF_SESSION_REQUIRED")
        self.client,self.clock=client,clock
        self._entries={};self._lock=RLock()

    def open(self,token,scope):
        """Trusted fixture bootstrap only; owning Staff must first authorize dashboard."""
        self.client.dashboard(token,scope)
        secret=secrets.token_urlsafe(32);now=int(self.clock())
        with self._lock:
            self._entries={k:v for k,v in self._entries.items() if v.expires>now}
            if len(self._entries)>=100:raise ValueError("SESSION_LIMIT")
            self._entries[sha256(secret.encode()).hexdigest()]=StaffSession(scope,token,now+300)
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
