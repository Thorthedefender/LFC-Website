"""Test-only separate attendee session, server-held short-lived Reg proof."""
from dataclasses import dataclass,field
from hashlib import sha256
from threading import RLock
from time import time
import secrets,re
from ipaddress import IPv4Address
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
    peer:str|None=field(default=None,repr=False)
    # One exact acknowledged hold whose cart attachment is not yet confirmed.
    pending_hold_id:str|None=field(default=None,repr=False)

    def bind(self,fields=None):
        return {"session":self.reg_session.reveal_text(),**(fields or {})}


class AttendeeSessions:
    def __init__(self,client:RegistrationClient,*,profile,clock=time,credentials=None,require_peer=False):
        if profile!="test" or type(client) is not RegistrationClient:raise ValueError("TEST_ATTENDEE_SESSION_REQUIRED")
        if credentials is not None and type(credentials) is not LocalCredentialClient:raise ValueError("TEST_LOCAL_CREDENTIALS_REQUIRED")
        if type(require_peer) is not bool or (require_peer and credentials is None):raise ValueError("EXPLICIT_TEST_PEER_REQUIRED")
        self.credentials=credentials
        self.require_peer=require_peer
        self.client,self.clock=client,clock;self._entries={};self._lock=RLock()

    def peer_key(self,peer):
        if not self.require_peer:return None
        if type(peer) is not str or str(IPv4Address(peer))!=peer:raise ValueError("EXACT_PEER_REQUIRED")
        return peer

    def open(self,token,*,peer=None):
        """Trusted synthetic verified token bootstrap; not a public login endpoint."""
        peer=self.peer_key(peer)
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
            self._entries[sha256(secret.encode()).hexdigest()]=AttendeeSession(token,SecretValue(result["session"].encode()),secrets.token_urlsafe(32),expires,peer=peer)
        return secret

    @staticmethod
    def cookie(secret):
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}",secret):raise ValueError("INVALID_SESSION")
        return f"{COOKIE}={secret}; Secure; HttpOnly; SameSite=Strict; Path=/attendee; Max-Age=300"

    def get(self,cookie,*,peer=None):
        try:peer=self.peer_key(peer)
        except ValueError:return None
        if type(cookie) is not str or not re.fullmatch(COOKIE+r"=[A-Za-z0-9_-]{43}",cookie):return None
        key=sha256(cookie.split("=",1)[1].encode()).hexdigest()
        with self._lock:
            session=self._entries.get(key)
            if not session or session.expires<=int(self.clock()):
                self._entries.pop(key,None);return None
            return session if session.peer==peer else None

    def drop(self,cookie,*,peer=None):
        try:peer=self.peer_key(peer)
        except ValueError:return False
        if type(cookie) is not str or not re.fullmatch(COOKIE+r"=[A-Za-z0-9_-]{43}",cookie):return False
        key=sha256(cookie.split("=",1)[1].encode()).hexdigest()
        with self._lock:
            session=self._entries.get(key)
            if session is None or session.peer!=peer:return False
            self._entries.pop(key)
            return True

    def close(self,cookie,session,*,peer=None):
        # Local revocation remains effective even if upstream close is unavailable.
        if self.get(cookie,peer=peer) is not session or not self.drop(cookie,peer=peer):return
        try:self.client.command(session.token,"session-close",session.bind())
        except Exception:pass
        if self.credentials is not None:
            try:self.credentials.logout(session.token)
            except Exception:pass
