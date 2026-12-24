"""Exact optional Reg-owned TEST attendee recovery transport."""
from hashlib import sha256
from importlib.resources import files
from time import time
import json,re
from lfc_foundation.security import SecretValue,TlsClientPolicy
from .registration import endpoint

CONTRACT_SHA="b0c8e2685ca7263fb6ead6425b63d7decb73bf3c179ea60d0fb9754f1e0d9dbb"
CLIENT="website-attendee"
TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")
HANDLE=re.compile(r"test-[a-z0-9][a-z0-9._-]{2,31}")


class LocalRecoveryClient:
    def __init__(self,origin,tls,*,profile,clock=time):
        if profile!="test" or type(tls) is not TlsClientPolicy or tls.ca_file is None or tls.minimum_version!="1.3":
            raise ValueError("TEST_RECOVERY_REQUIRED")
        raw=files("website.integration").joinpath("reg-local-recovery-v1.json").read_bytes()
        if sha256(raw).hexdigest()!=CONTRACT_SHA:raise ValueError("RECOVERY_CONTRACT_DENIED")
        self.contract=json.loads(raw)
        self.transport=endpoint(origin,tls,profile);self.clock=clock

    @staticmethod
    def _secret(value):
        if type(value) is not SecretValue:raise ValueError("RECOVERY_REQUEST_DENIED")
        return value.reveal_text()

    def _call(self,command,body,token=None):
        spec=self.contract["commands"][command]
        if type(body) is not dict or set(body)!=set(spec["fields"]) or (command=="recover")!=(token is None):
            raise ValueError("RECOVERY_REQUEST_DENIED")
        if token is not None and not TOKEN.fullmatch(self._secret(token)):raise ValueError("RECOVERY_REQUEST_DENIED")
        response=self.transport.request("POST","/local-attendee-recovery/v1/"+command,payload=body,
            authorization=None if token is None else "Bearer "+token.reveal_text(),timeout=8).value
        if type(response) is not dict:raise ValueError("RECOVERY_RESPONSE_DENIED")
        return response

    def issue(self,token,current):
        result=self._call("issue",{"client":CLIENT,"current_password":self._secret(current)},token)
        now=int(self.clock())
        if (set(result)!={"client","recovery_code","expires_at_epoch"} or result["client"]!=CLIENT
                or type(result["recovery_code"]) is not str or not TOKEN.fullmatch(result["recovery_code"])
                or type(result["expires_at_epoch"]) is not int or not now<result["expires_at_epoch"]<=now+604800):
            raise ValueError("RECOVERY_RESPONSE_DENIED")
        return SecretValue(result["recovery_code"].encode("ascii"))

    def recover(self,handle,code,new):
        if type(handle) is not str or not HANDLE.fullmatch(handle.lower()) or not handle.isascii() or not TOKEN.fullmatch(self._secret(code)):
            raise ValueError("RECOVERY_REQUEST_DENIED")
        result=self._call("recover",{"client":CLIENT,"handle":handle,"recovery_code":code.reveal_text(),"new_password":self._secret(new)})
        if result!={"state":"password-recovered","login_required":True}:raise ValueError("RECOVERY_RESPONSE_DENIED")
