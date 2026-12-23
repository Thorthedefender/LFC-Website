"""Website's exact private HTTPS Reg-owned synthetic credentials client."""
from importlib.resources import files
import json,re
from lfc_foundation.security import SecretValue
from .registration import endpoint

CLIENT="website-attendee"
_TOKEN=re.compile(r"[A-Za-z0-9_-]{43}")


class LocalCredentialClient:
    def __init__(self,origin,tls,*,profile):
        if profile!="test":raise ValueError("TEST_LOCAL_ACCOUNTS_REQUIRED")
        self.transport=endpoint(origin,tls,profile)
        self.contract=json.loads(files("website.integration").joinpath("reg-local-credentials-v1.json").read_text())
        if self.contract["version"]!="1.0.0" or self.contract["profile"]!="test":
            raise ValueError("LOCAL_ACCOUNT_CONTRACT_REQUIRED")

    def _call(self,command,body,token=None):
        spec=self.contract["commands"][command]
        if set(body)!=set(spec["fields"]) or (spec["authentication"]=="none")!=(token is None):
            raise ValueError("LOCAL_ACCOUNT_REQUEST_DENIED")
        if token is not None and (type(token) is not SecretValue or not _TOKEN.fullmatch(token.reveal_text())):
            raise ValueError("LOCAL_ACCOUNT_REQUEST_DENIED")
        response=self.transport.request("POST","/local-attendee/v1/"+command,payload=body,
            authorization=None if token is None else "Bearer "+token.reveal_text(),timeout=8)
        result=response.value
        if type(result) is not dict:raise ValueError("LOCAL_ACCOUNT_RESPONSE_DENIED")
        return result

    def create(self,handle,password):
        if type(password) is not SecretValue:raise ValueError("LOCAL_ACCOUNT_REQUEST_DENIED")
        result=self._call("create",{"handle":handle,"password":password.reveal_text()})
        if result!={"state":"created"}:raise ValueError("LOCAL_ACCOUNT_RESPONSE_DENIED")

    def login(self,handle,password):
        if type(password) is not SecretValue:raise ValueError("LOCAL_ACCOUNT_REQUEST_DENIED")
        result=self._call("login",{"handle":handle,"password":password.reveal_text(),"client":CLIENT})
        if (set(result)!={"access_token","client","expires_at_epoch"} or result["client"]!=CLIENT
                or type(result["expires_at_epoch"]) is not int or type(result["access_token"]) is not str
                or not _TOKEN.fullmatch(result["access_token"])):
            raise ValueError("LOCAL_ACCOUNT_RESPONSE_DENIED")
        return SecretValue(result["access_token"].encode("ascii"))

    def logout(self,token):
        if self._call("logout",{"client":CLIENT},token)!={"state":"closed"}:
            raise ValueError("LOCAL_ACCOUNT_RESPONSE_DENIED")

    def change_password(self,token,current,new):
        if type(current) is not SecretValue or type(new) is not SecretValue:raise ValueError("LOCAL_ACCOUNT_REQUEST_DENIED")
        result=self._call("change-password",{"client":CLIENT,"current_password":current.reveal_text(),"new_password":new.reveal_text()},token)
        if result!={"state":"password-changed","login_required":True}:raise ValueError("LOCAL_ACCOUNT_RESPONSE_DENIED")
