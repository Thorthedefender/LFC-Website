"""Exact Staff-owned account-only browser upstream; never native or HR proof."""
from hashlib import sha256
from importlib.resources import files
from time import time
import json,re
from lfc_foundation.security import SecretValue,TlsClientPolicy
from lfc_foundation.values import parse_id
from ..editorial.authority import Scope
from .registration import endpoint

CLIENT="website-staff"
AUDIENCE="lfc-staff-website-local-api"
ROLES=("volunteer","registration-desk","badge-operator")
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
HANDLE=re.compile(r"test-[a-z0-9][a-z0-9._-]{2,31}")
CONTRACT_SHA="08f0829605ec26a9a2133b91083a602bc4946dd883c10e9c9d9f175bf7bb3c3a"


class StaffAccountClient:
    def __init__(self,origin,tls,*,profile,scope,clock=time):
        if (profile!="test" or type(scope) is not Scope or type(tls) is not TlsClientPolicy
                or tls.ca_file is None or tls.minimum_version!="1.3"):
            raise ValueError("TEST_STAFF_BROWSER_UPSTREAM_REQUIRED")
        self.transport,self.scope,self.clock=endpoint(origin,tls,profile),scope,clock
        raw=files("website.integration").joinpath("staff-browser-local-credentials-v1.json").read_bytes()
        if sha256(raw).hexdigest()!=CONTRACT_SHA:raise ValueError("STAFF_BROWSER_CONTRACT_DENIED")
        self.contract=json.loads(raw)

    def _call(self,command,fields,token=None):
        if (command not in self.contract["commands"] or type(fields) is not dict
                or set(fields)!=set(self.contract["commands"][command]) or (command=="login")!=(token is None)):
            raise ValueError("STAFF_ACCOUNT_REQUEST_DENIED")
        if token is not None and (type(token) is not SecretValue or not TOKEN.fullmatch(token.reveal_text())):
            raise ValueError("STAFF_ACCOUNT_REQUEST_DENIED")
        result=self.transport.request("POST","/local-staff-browser/v1/"+command,payload=fields,
            authorization=None if token is None else "Bearer "+token.reveal_text(),timeout=8).value
        if type(result) is not dict:raise ValueError("STAFF_ACCOUNT_RESPONSE_DENIED")
        return result

    def _expiry(self,value):
        now=int(self.clock())
        if type(value) is not int or not now<value<=now+1600:raise ValueError("STAFF_ACCOUNT_EXPIRY_DENIED")
        return value

    @staticmethod
    def _secret(value):
        if type(value) is not SecretValue:raise ValueError("STAFF_ACCOUNT_REQUEST_DENIED")
        return value.reveal_text()

    def login(self,handle,password,otp):
        if type(handle) is not str or not HANDLE.fullmatch(handle.lower()) or not handle.isascii():raise ValueError("STAFF_ACCOUNT_REQUEST_DENIED")
        result=self._call("login",{"handle":handle,"password":self._secret(password),"otp":self._secret(otp)})
        if (set(result)!={"access_token","client","expires_at_epoch"} or result["client"]!=CLIENT
                or type(result["access_token"]) is not str or not TOKEN.fullmatch(result["access_token"])):
            raise ValueError("STAFF_ACCOUNT_RESPONSE_DENIED")
        token=SecretValue(result["access_token"].encode("ascii"))
        try:self._expiry(result["expires_at_epoch"])
        except ValueError:
            try:self.logout(token)
            except Exception:pass
            raise
        return token

    def account(self,token):
        row=self._call("account",{},token)
        if (set(row)!=set(self.contract["account_fields"]) or row["client"]!=CLIENT or row["audience"]!=AUDIENCE
                or (row["org_id"],row["event_id"])!=(self.scope.org_id,self.scope.event_id)
                or type(row["handle"]) is not str or not HANDLE.fullmatch(row["handle"]) or row["role"] not in ROLES):
            raise ValueError("STAFF_ACCOUNT_RESPONSE_DENIED")
        parse_id(row["actor_id"]);self._expiry(row["expires_at"])
        return row

    def logout(self,token):
        if self._call("logout",{},token)!={"state":"closed"}:raise ValueError("STAFF_ACCOUNT_RESPONSE_DENIED")

    def change_password(self,token,current,new,otp):
        result=self._call("change-password",{"current_password":self._secret(current),"new_password":self._secret(new),
                                              "otp":self._secret(otp)},token)
        if result!={"state":"password-changed","login_required":True}:raise ValueError("STAFF_ACCOUNT_RESPONSE_DENIED")
