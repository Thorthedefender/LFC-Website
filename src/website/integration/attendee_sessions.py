"""Test-only separate attendee session, server-held short-lived Reg proof."""
from dataclasses import dataclass,field
from hashlib import sha256
from threading import RLock
from time import time
import secrets,re
from lfc_foundation.security import SecretValue
from lfc_foundation.values import new_id
from .registration import RegistrationClient
from .local_credentials import LocalCredentialClient

COOKIE="lfc_attendee_session"


@dataclass
class AttendeeSession:
    token:SecretValue=field(repr=False)
    reg_session:SecretValue=field(repr=False)
    csrf:str=field(repr=False)
    expires:int
    profile_id:str=field(default_factory=new_id)
    cart_id:str=field(default_factory=new_id)
    order_id:str=field(default_factory=new_id)
    payment_id:str=field(default_factory=new_id)
    lock:RLock=field(default_factory=RLock,repr=False)
    # Only transient form references, no owning profile/payment/badge record.
    hold_ids:list=field(default_factory=list)

    def bind(self,fields=None):
        return {"session":self.reg_session.reveal_text(),**(fields or {})}


class AttendeeSessions:
    def __init__(self,client:RegistrationClient,*,profile,clock=time,credentials=None):
        if profile!="test" or type(client) is not RegistrationClient:raise ValueError("TEST_ATTENDEE_SESSION_REQUIRED")
        if credentials is not None and type(credentials) is not LocalCredentialClient:raise ValueError("TEST_LOCAL_CREDENTIALS_REQUIRED")
        self.credentials=credentials
        self.client,self.clock=client,clock;self._entries={};self._lock=RLock()

    def open(self,token):
        """Trusted synthetic verified token bootstrap; not a public login endpoint."""
        if self.client.command(token,"onboard",{}).get("state")!="verified":raise ValueError("ACCOUNT_DENIED")
        result=self.client.command(token,"session-open",{})
        if (set(result)!={"session","expires_at_epoch"} or type(result["session"]) is not str
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}",result["session"]) or type(result["expires_at_epoch"]) is not int):
            raise ValueError("SESSION_DENIED")
        now=int(self.clock());expires=min(result["expires_at_epoch"],now+300)
        if expires<=now:raise ValueError("SESSION_DENIED")
        secret=secrets.token_urlsafe(32)
        with self._lock:
            self._entries={k:v for k,v in self._entries.items() if v.expires>now}
            if len(self._entries)>=100:raise ValueError("SESSION_LIMIT")
            self._entries[sha256(secret.encode()).hexdigest()]=AttendeeSession(token,SecretValue(result["session"].encode()),secrets.token_urlsafe(32),expires)
        return secret

    @staticmethod
    def cookie(secret):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}",secret):raise ValueError("INVALID_SESSION")
        return f"{COOKIE}={secret}; Secure; HttpOnly; SameSite=Strict; Path=/attendee; Max-Age=300"

    def get(self,cookie):
        if type(cookie) is not str or not re.fullmatch(COOKIE+r"=[A-Za-z0-9_-]{43}",cookie):return None
        key=sha256(cookie.split("=",1)[1].encode()).hexdigest()
        with self._lock:
            session=self._entries.get(key)
            if not session or session.expires<=int(self.clock()):
                self._entries.pop(key,None);return None
            return session

    def drop(self,cookie):
        if type(cookie) is not str or not re.fullmatch(COOKIE+r"=[A-Za-z0-9_-]{43}",cookie):return
        key=sha256(cookie.split("=",1)[1].encode()).hexdigest()
        with self._lock:self._entries.pop(key,None)

    def close(self,cookie,session):
        # Local revocation remains effective even if upstream close is unavailable.
        self.drop(cookie)
        try:self.client.command(session.token,"session-close",session.bind())
        except Exception:pass
        if self.credentials is not None:
            try:self.credentials.logout(session.token)
            except Exception:pass
