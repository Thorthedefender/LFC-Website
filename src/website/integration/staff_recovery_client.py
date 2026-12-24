"""Exact Staff-owned account-only browser recovery; no native/HR authority."""
from hashlib import sha256
from importlib.resources import files
from time import time
import json,re
from lfc_foundation.security import SecretValue,TlsClientPolicy
from .registration import endpoint
from .staff_account_client import CLIENT,TOKEN,HANDLE

CONTRACT="973af2af24e53a80f518fb2d9186def4fde897fe1670a1acc8f2c9cd8bc472f0"


class StaffRecoveryClient:
    def __init__(self,origin,tls,*,profile,clock=time):
        if profile!="test" or type(tls) is not TlsClientPolicy or tls.ca_file is None or tls.minimum_version!="1.3":
            raise ValueError("TEST_STAFF_RECOVERY_REQUIRED")
        raw=files("website.integration").joinpath("staff-local-recovery-v1.json").read_bytes()
        if sha256(raw).hexdigest()!=CONTRACT:raise ValueError("STAFF_RECOVERY_CONTRACT_DENIED")
        self.contract=json.loads(raw);self.transport=endpoint(origin,tls,profile);self.clock=clock

    @staticmethod
    def _secret(value):
        if type(value) is not SecretValue:raise ValueError("STAFF_RECOVERY_REQUEST_DENIED")
        return value.reveal_text()

    def _call(self,command,fields,token=None):
        spec=self.contract["commands"][command]
        if type(fields) is not dict or set(fields)!=set(spec["fields"]) or (command=="recover")!=(token is None):
            raise ValueError("STAFF_RECOVERY_REQUEST_DENIED")
        if token is not None and not TOKEN.fullmatch(self._secret(token)):raise ValueError("STAFF_RECOVERY_REQUEST_DENIED")
        result=self.transport.request("POST","/local-staff-browser-recovery/v1/"+command,payload=fields,
            authorization=None if token is None else "Bearer "+token.reveal_text(),timeout=8).value
        if type(result) is not dict:raise ValueError("STAFF_RECOVERY_RESPONSE_DENIED")
        return result

    def issue(self,token,current,otp):
        result=self._call("issue",{"client":CLIENT,"current_password":self._secret(current),"otp":self._secret(otp)},token)
        now=int(self.clock())
        if (set(result)!={"client","recovery_code","expires_at_epoch"} or result["client"]!=CLIENT
                or type(result["recovery_code"]) is not str or not TOKEN.fullmatch(result["recovery_code"])
                or type(result["expires_at_epoch"]) is not int or not now<result["expires_at_epoch"]<=now+86400):
            raise ValueError("STAFF_RECOVERY_RESPONSE_DENIED")
        return SecretValue(result["recovery_code"].encode("ascii"))

    def recover(self,handle,code,password,otp):
        if (type(handle) is not str or not handle.isascii() or not HANDLE.fullmatch(handle.lower())
                or not TOKEN.fullmatch(self._secret(code)) or not re.fullmatch(r"[0-9]{6}",self._secret(otp))):
            raise ValueError("STAFF_RECOVERY_REQUEST_DENIED")
        result=self._call("recover",{"client":CLIENT,"handle":handle,"recovery_code":code.reveal_text(),
                          "new_password":self._secret(password),"otp":otp.reveal_text()})
        if result!={"state":"password-recovered","login_required":True}:raise ValueError("STAFF_RECOVERY_RESPONSE_DENIED")
