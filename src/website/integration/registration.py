"""Verified owning Reg TLS client; no local order or payment authority."""
import json,re
from importlib.resources import files
from lfc_foundation.communication import ApiClient,HttpTransport,RetryPolicy
from lfc_foundation.contracts import compile_contract,validate_payload
from lfc_foundation.security import SecretValue,TlsClientPolicy
from lfc_foundation.values import parse_id,parse_timestamp
from ..editorial.authority import Scope


def endpoint(origin,tls,profile):
    if profile!="test" or type(tls) is not TlsClientPolicy or not re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}",origin):
        raise ValueError("TEST_REG_API_REQUIRED")
    return ApiClient(HttpTransport(origin,tls_policy=tls),retry=RetryPolicy(attempts=1))


class RegistrationClient:
    def __init__(self,origin,portal_origin,tls,*,profile,scope):
        if type(scope) is not Scope:raise ValueError("EXPLICIT_SCOPE_REQUIRED")
        self.scope=scope;self.client=endpoint(origin,tls,profile);self.portal=endpoint(portal_origin,tls,profile)
        package=files("website.integration")
        self.manifest=json.loads(package.joinpath("reg-registration-v1.json").read_text())
        self.portal_contract=compile_contract(json.loads(package.joinpath("reg-portal-v1.json").read_text()))

    def catalog(self):
        scope=self.scope
        result=self.client.request("GET",f"/public/v1/orgs/{scope.org_id}/events/{scope.event_id}/catalog",timeout=3).value
        if type(result) is not dict or set(result)!=set(self.manifest["public_fields"]) or (result["org_id"],result["event_id"])!=(scope.org_id,scope.event_id):raise ValueError("INVALID_CATALOG")
        parse_timestamp(result["as_of"])
        tiers=result["tiers"]
        if type(tiers) is not list or len(tiers)>500:raise ValueError("INVALID_CATALOG")
        seen=set()
        for tier in tiers:
            if (type(tier) is not dict or set(tier)!=set(self.manifest["tier_fields"]) or type(tier["name"]) is not str or not 1<=len(tier["name"])<=100
                or tier["currency"]!="USD" or type(tier["price_minor"]) is not int or not 0<=tier["price_minor"]<=9007199254740991
                or type(tier["remaining"]) is not int or tier["remaining"]<0 or type(tier["eligibility"]) is not str
                or tier["eligibility"] not in ("verified-attendee","terms-v1")):
                raise ValueError("INVALID_CATALOG")
            tier_id=parse_id(tier["tier_id"])
            if tier_id in seen:raise ValueError("INVALID_CATALOG")
            seen.add(tier_id)
        return result

    def command(self,token,action,body):
        if (type(token) is not SecretValue or action not in self.manifest["post"] or type(body) is not dict or set(body)!=set(self.manifest["post"][action])):
            raise ValueError("INVALID_REG_REQUEST")
        scope=self.scope
        value=self.client.request("POST",f"/attendee/v1/orgs/{scope.org_id}/events/{scope.event_id}/registration/{action}",
            authorization="Bearer "+token.reveal_text(),payload=body,timeout=3).value
        if type(value) is not dict:raise ValueError("INVALID_REG_RESPONSE")
        return value

    def portal_call(self,token,session,category,resource,action,fields=None):
        parse_id(resource);scope=self.scope
        operations={("orders","view"):"orderView",("orders","cancel"):"cancelOrder",
                    ("profiles","view"):"profileView",("profiles","change"):"changeProfile",
                    ("profiles","consent"):"changeConsent",("profiles","privacy"):"privacyRequest"}
        if (category,action) not in operations:raise ValueError("INVALID_PORTAL_OPERATION")
        op=self.portal_contract.operation(operations[(category,action)])
        body={"session":session.reveal_text(),"client":"website-attendee",**(fields or {})}
        validate_payload(op.request[1],body)
        value=self.portal.request("POST",f"/attendee/v1/orgs/{scope.org_id}/events/{scope.event_id}/{category}/{resource}/{action}",
            authorization="Bearer "+token.reveal_text(),payload=body,timeout=3).value
        validate_payload(op.responses["200"],value)
        return value

    def receipt(self,token,session,order):
        value=self.portal_call(token,session,"orders",order,"view")
        if value["order_id"]!=order:raise ValueError("INVALID_RECEIPT_ORDER")
        return value
