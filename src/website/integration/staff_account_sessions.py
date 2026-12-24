"""Peer-bound short-lived browser self-account sessions, not Staff operations."""
from dataclasses import dataclass,field
from hashlib import sha256
from ipaddress import IPv4Address
from threading import RLock
from time import time
import re,secrets
from lfc_foundation.security import SecretValue
from .staff_account_client import StaffAccountClient,TOKEN

COOKIE="lfc_staff_account_session"


@dataclass(frozen=True)
class StaffAccountSession:
    token:SecretValue=field(repr=False)
    csrf:str=field(repr=False)
    peer:str=field(repr=False)
    actor:str
    expires:int


class StaffAccountSessions:
    def __init__(self,client,*,profile,clock=time):
        if profile!="test" or type(client) is not StaffAccountClient:raise ValueError("TEST_STAFF_ACCOUNT_SESSION_REQUIRED")
        self.client,self.clock=client,clock
        self._entries={};self._lock=RLock()

    @staticmethod
    def peer_key(peer):
        if type(peer) is not str or str(IPv4Address(peer))!=peer:raise ValueError("EXACT_PEER_REQUIRED")
        return peer

    @staticmethod
    def _key(cookie):
        if type(cookie) is not str or not re.fullmatch(COOKIE+r"=[A-Za-z0-9_-]{43}",cookie):return None
        return sha256(cookie.split("=",1)[1].encode("ascii")).hexdigest()

    @staticmethod
    def cookie(secret):
        if type(secret) is not str or not TOKEN.fullmatch(secret):raise ValueError("STAFF_ACCOUNT_COOKIE_DENIED")
        return f"{COOKIE}={secret}; Secure; HttpOnly; SameSite=Strict; Path=/staff; Max-Age=300"

    def open(self,token,*,peer):
        peer=self.peer_key(peer)
        context=self.client.account(token);now=int(self.clock());expires=min(now+300,context["expires_at"])
        if expires<=now:raise ValueError("STAFF_ACCOUNT_SESSION_DENIED")
        secret=secrets.token_urlsafe(32);entry=StaffAccountSession(token,secrets.token_urlsafe(32),peer,context["actor_id"],expires)
        with self._lock:
            self._entries={k:v for k,v in self._entries.items() if v.expires>now}
            if len(self._entries)>=100:raise ValueError("STAFF_ACCOUNT_SESSION_LIMIT")
            self._entries[self._key(COOKIE+"="+secret)]=entry
        return secret

    def get(self,cookie,*,peer):
        try:peer=self.peer_key(peer)
        except ValueError:return None
        key=self._key(cookie)
        if key is None:return None
        with self._lock:
            entry=self._entries.get(key)
            if entry is None or entry.peer!=peer:return None
            if entry.expires<=int(self.clock()):
                self._entries.pop(key,None);return None
        try:
            context=self.client.account(entry.token)
            if context["actor_id"]!=entry.actor:raise ValueError("STAFF_ACCOUNT_ACTOR_DENIED")
        except Exception:
            self.drop(cookie,entry,peer=peer)
            return None
        with self._lock:
            if self._entries.get(key) is not entry or entry.expires<=int(self.clock()):return None
            return entry,context

    def drop(self,cookie,entry,*,peer):
        try:peer=self.peer_key(peer)
        except ValueError:return False
        key=self._key(cookie)
        with self._lock:
            if key is None or self._entries.get(key) is not entry or entry.peer!=peer:return False
            self._entries.pop(key)
            return True

    def close(self,cookie,entry,*,peer):
        if not self.drop(cookie,entry,peer=peer):return
        try:self.client.logout(entry.token)
        except Exception:pass
