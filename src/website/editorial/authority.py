"""Consume current Staff grant projection; independently verify Website audience."""
from dataclasses import dataclass
from math import isfinite
from time import time
from lfc_foundation.communication import ApiClient,HttpTransport,RetryPolicy,CommunicationError
from lfc_foundation.identity import TrustPolicy,SubjectBinding,IdentityValidator,IdentityError
from lfc_foundation.permissions import ProviderPolicy,RequestScope,Resource,Grant
from lfc_foundation.security import SecretValue,TlsClientPolicy
from lfc_foundation.values import parse_id
import re

PROVIDER="LFC-Website"
ACTIONS={"website.content.edit","website.content.publish"}
FIELDS={"org_id","event_id","actor_id","issuer","subject","as_of_epoch","expires_at_epoch","grants"}


class EditorialDenied(ValueError):pass


@dataclass(frozen=True)
class Scope:
    org_id:str
    event_id:str

    def __post_init__(self):
        parse_id(self.org_id);parse_id(self.event_id)


@dataclass(frozen=True)
class Binding:
    issuer:str
    subject:str
    actor_id:str

    def resolve(self,issuer,subject):
        if (issuer,subject)==(self.issuer,self.subject):return SubjectBinding(self.actor_id,"staff",True)
        return None


class StaffGrantClient:
    def __init__(self,origin,tls,*,profile):
        if profile!="test" or type(tls) is not TlsClientPolicy or not re.fullmatch(r"https://127\.0\.0\.1:[0-9]{1,5}",origin):
            raise EditorialDenied("TEST_STAFF_GRANTS_REQUIRED")
        self.client=ApiClient(HttpTransport(origin,tls_policy=tls),retry=RetryPolicy(attempts=1))

    def fetch(self,staff_token,scope):
        if type(staff_token) is not SecretValue:raise EditorialDenied("STAFF_PROOF_REQUIRED")
        try:
            value=self.client.request("GET",f"/internal/v1/orgs/{scope.org_id}/events/{scope.event_id}/website-grants",
                authorization="Bearer "+staff_token.reveal_text(),timeout=3).value
        except CommunicationError as exc:raise EditorialDenied("STAFF_GRANTS_UNAVAILABLE") from exc
        return value


class EditorialAuthority:
    def __init__(self,trust:TrustPolicy,introspector,staff:StaffGrantClient,*,clock=time):
        if trust.realm!="staff" or type(staff) is not StaffGrantClient or trust.audience=="lfc-staff-api":
            raise EditorialDenied("SEPARATE_WEBSITE_PROOF_REQUIRED")
        self.trust,self.introspector,self.staff,self.clock=trust,introspector,staff,clock
        self.policy=ProviderPolicy(PROVIDER,trust.audience,{"staff":trust.issuer})

    def require(self,staff_token,website_token,scope,action,page):
        if type(website_token) is not SecretValue or action not in ACTIONS:
            raise EditorialDenied("WEBSITE_PROOF_REQUIRED")
        parse_id(page)
        # Track the trusted clock across the entire authorization attempt.
        # A TLS response can legitimately cross a second boundary; freshness
        # must be evaluated at receipt, not against a pre-request timestamp.
        previous=None
        def checked_clock():
            nonlocal previous
            value=self.clock()
            if (type(value) not in (int,float) or not isfinite(value) or value<0
                    or (previous is not None and value<previous)):
                raise EditorialDenied("WEBSITE_PERMISSION_DENIED")
            previous=value
            return int(value)

        checked_clock()
        view=self.staff.fetch(staff_token,scope)
        try:
            now=checked_clock()
            if (type(view) is not dict or set(view)!=FIELDS or (view["org_id"],view["event_id"])!=(scope.org_id,scope.event_id)
                or view["issuer"]!=self.trust.issuer or type(view["as_of_epoch"]) is not int or type(view["expires_at_epoch"]) is not int
                or not now-5<=view["as_of_epoch"]<=now or view["expires_at_epoch"]<=now
                or type(view["grants"]) is not list or not 1<=len(view["grants"])<=4):
                raise ValueError("Invalid projection")
            parse_id(view["actor_id"]);parse_id(view["subject"])
            binding=Binding(view["issuer"],view["subject"],view["actor_id"])
            principal=IdentityValidator(self.trust,self.introspector,binding,clock=checked_clock).authenticate(website_token.reveal_text())
            grants=[]
            for g in view["grants"]:
                if (type(g) is not dict or set(g)!={"action","effect","expires_at"} or g["action"] not in ACTIONS
                    or type(g["expires_at"]) is not int or g["expires_at"]>view["expires_at_epoch"]):
                    raise ValueError("Invalid grant")
                grants.append(Grant(principal.actor_id,"staff",scope.org_id,scope.event_id,g["action"],g["effect"],g["expires_at"]))
            # Introspection itself may take time: independently check freshness
            # and expiry again immediately before using the grants and principal.
            now=checked_clock()
            if not now-5<=view["as_of_epoch"]<=now or view["expires_at_epoch"]<=now:
                raise ValueError("Expired projection")
            decision=self.policy.evaluate(action,RequestScope(scope.org_id,scope.event_id),
                Resource(PROVIDER,"page",scope.org_id,scope.event_id,page),principal,tuple(grants),now=now)
            if not decision.allowed:raise ValueError("Permission denied")
            return principal
        except (IdentityError,ValueError,KeyError,TypeError) as exc:raise EditorialDenied("WEBSITE_PERMISSION_DENIED") from exc
