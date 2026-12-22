"""Fixed-origin dual-proof Staff console transport, no browser credential forwarding."""
import http.client,json,re
from importlib.resources import files
from hashlib import sha256
from lfc_foundation.identity.claims import validate_token
from lfc_foundation.security import SecretValue,TlsClientPolicy
from lfc_foundation.values import encode_canonical
from lfc_foundation.communication.json_body import decode_body
from ..editorial.authority import Scope


class ConsoleDenied(ValueError):pass


class ConsoleClient:
    def __init__(self,origin,tls,*,profile):
        match=re.fullmatch(r"https://127\.0\.0\.1:([0-9]{1,5})",origin)
        if profile!="test" or type(tls) is not TlsClientPolicy or not match or not 1<=int(match[1])<=65535:
            raise ValueError("TEST_CONSOLE_REQUIRED")
        self.port,self.tls=int(match[1]),tls
        package=files("website.integration")
        raw=package.joinpath("staff-console-v1.json").read_bytes()
        pin=json.loads(package.joinpath("staff-console-pin.json").read_bytes())
        if sha256(raw).hexdigest()!=pin["contract_sha256"]:raise ValueError("CONSOLE_CONTRACT_MISMATCH")
        self.manifest=json.loads(raw)

    def call(self,staff,scope,command,body,reg=None):
        if type(staff) is not SecretValue or type(scope) is not Scope or type(body) is not dict or command not in self.manifest["commands"] or set(body)!=set(self.manifest["commands"][command]):
            raise ValueError("INVALID_CONSOLE_REQUEST")
        headers={"Authorization":"Bearer "+validate_token(staff.reveal_text()),"Content-Type":"application/json","Accept":"application/json"}
        # Standard Foundation HTTP adapter intentionally disallows arbitrary extra headers.
        # This fixed local TLS adapter adds only the exact, validated independent Reg proof.
        if reg is not None:
            if type(reg) is not SecretValue:raise ValueError("INVALID_REG_PROOF")
            headers["X-LFC-Reg-Proof"]=validate_token(reg.reveal_text())
        conn=http.client.HTTPSConnection("127.0.0.1",self.port,timeout=3,context=self.tls.context())
        try:
            path=f"/staff/v1/orgs/{scope.org_id}/events/{scope.event_id}/console/{command}"
            conn.request("POST",path,body=encode_canonical(body),headers=headers)
            response=conn.getresponse()
            if response.status in (400,403,404,409):raise ConsoleDenied("STAFF_ACTION_DENIED")
            if response.status!=200:raise RuntimeError("STAFF_CONSOLE_UNAVAILABLE")
            if response.headers.get_all("Content-Type")!=["application/json"]:raise RuntimeError("INVALID_CONSOLE_RESPONSE")
            raw=response.read(262145)
            if len(raw)>262144 or response.length not in (None,0):raise RuntimeError("INVALID_CONSOLE_RESPONSE")
            # Provider JSON is not canonical on the wire; decoder validates bounded value subset.
            result=decode_body(raw)
            if type(result) is not dict:raise RuntimeError("INVALID_CONSOLE_RESPONSE")
            return result
        finally:conn.close()

    def session(self,staff,scope):
        value=self.call(staff,scope,"session-info",{})
        if (set(value)!=set(self.manifest["session_context_fields"]) or (value["org_id"],value["event_id"])!=(scope.org_id,scope.event_id)
            or value["staff_mfa"] is not True or type(value["scope_hints"]) is not list or not 1<=len(value["scope_hints"])<=64
            or not all(type(item) is str for item in value["scope_hints"]) or type(value["expires_at_epoch"]) is not int):
            raise ConsoleDenied("STAFF_SESSION_DENIED")
        return value
