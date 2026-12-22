"""Synthetic staff desk state and exact owning-provider replacement retry.

A bounded in-process recovery pointer is not a second operational database.
No proofs, returned credential, or attendee details persist in that pointer.
A server restart loses the pointer; tell the operator to keep exact IDs.
"""
from dataclasses import dataclass
from typing import NamedTuple
from threading import RLock
from hmac import compare_digest
from base64 import urlsafe_b64decode,urlsafe_b64encode
from datetime import datetime,timezone,timedelta
import re
from lfc_foundation.values import new_id,parse_id,parse_timestamp,decode_canonical
from .console import ConsoleDenied


class DeskUnavailable(RuntimeError):pass


def _id(value):
    if type(value) is not str or not re.fullmatch(r"[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}",value):
        raise ValueError("BAD_DESK_ID")
    parse_id(value)
    return value


def _object(row,fields):
    if type(row) is not dict or set(row)!=set(fields):raise ValueError("BAD_DESK_RESPONSE")
    return row


def _text(value,limit):
    if type(value) is not str or not 1<=len(value)<=limit or any(ord(c)<32 or 127<=ord(c)<=159 for c in value):
        raise ValueError("BAD_DESK_TEXT")
    return value


def _number(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:raise ValueError("BAD_DESK_NUMBER")
    return value


def _responded(envelope):
    if type(envelope) is not dict or set(envelope)!={"delivery","result"} or envelope["delivery"]!="responded":
        raise DeskUnavailable("OWNING_RESULT_UNCONFIRMED")
    return envelope["result"]


class Badge(NamedTuple):
    id:str
    revision:int
    checked_in:bool


class Order(NamedTuple):
    id:str
    state:str
    amount:int


class Lookup(NamedTuple):
    attendee:str
    name:str
    orders:tuple
    badges:tuple


def parse_lookup(envelope,attendee):
    row=_object(_responded(envelope),("attendee_id","display_name","orders","badges"))
    if _id(row["attendee_id"])!=attendee:raise ValueError("WRONG_ATTENDEE")
    if any(type(row[name]) is not list or len(row[name])>100 for name in ("orders","badges")):raise ValueError("BAD_DESK_ROWS")
    orders=[]
    for v in row["orders"]:
        _object(v,("order_id","state","total_minor","currency"))
        if type(v["state"]) is not str or v["state"] not in ("pending","confirmed","expired","cancelled") or v["currency"]!="USD":raise ValueError("BAD_DESK_ORDER")
        orders.append(Order(_id(v["order_id"]),v["state"],_number(v["total_minor"],0,9007199254740991)))
    badges=[]
    for v in row["badges"]:
        _object(v,("badge_id","revision","checked_in"))
        if type(v["checked_in"]) is not bool:raise ValueError("BAD_DESK_BADGE")
        badges.append(Badge(_id(v["badge_id"]),_number(v["revision"],1,10000),v["checked_in"]))
    for rows in (orders,badges):
        if len({x.id for x in rows})!=len(rows):raise ValueError("DUPLICATE_DESK_ID")
    return Lookup(attendee,_text(row["display_name"],100),tuple(orders),tuple(badges))


@dataclass(frozen=True)
class Review:
    badge:str
    prior_revision:int
    request:str
    operation:str


class RecoverySlot:
    def __init__(self):
        self.lock=RLock()
        self.review=None
        self.sent=False
        self.completed_revision=None


class DeskView:
    def __init__(self,actor,slot):
        self.actor=_id(actor)
        self.slot=slot
        self.lookup=None


@dataclass(frozen=True)
class DeskOutcome:
    notice:str
    credential:str|None=None
    revision:int|None=None


def _b64(segment,maximum):
    if not re.fullmatch(r"[A-Za-z0-9_-]+",segment):raise ValueError("BAD_BADGE_BODY")
    try:raw=urlsafe_b64decode(segment+"="*((-len(segment))%4))
    except Exception as exc:raise ValueError("BAD_BADGE_BODY") from exc
    if len(raw)>maximum or urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")!=segment:raise ValueError("BAD_BADGE_BODY")
    return raw


def confirmed_credential(envelope,review,scope,now):
    row=_object(_responded(envelope),("badge_id","revision","credential"))
    revision=_number(row["revision"],review.prior_revision+1,10000)
    if _id(row["badge_id"])!=review.badge:raise DeskUnavailable("BADGE_ID_MISMATCH")
    token=_text(row["credential"],2048)
    try:
        prefix,body,sig=token.split(".")
        if prefix!="LFCB1" or len(_b64(sig,64))!=64:raise ValueError("BAD_BADGE_BODY")
        claims=_object(decode_canonical(_b64(body,1024)),("profile","version","badge_id","credential_id","org_id","event_id","revision","issued_at","expires_at","key_id"))
        _id(claims["credential_id"])
        if claims["profile"]!="test" or type(claims["version"]) is not int or claims["version"]!=1 or _id(claims["badge_id"])!=review.badge or _id(claims["org_id"])!=scope.org_id or _id(claims["event_id"])!=scope.event_id or type(claims["revision"]) is not int or claims["revision"]!=revision or not re.fullmatch(r"[a-f0-9]{64}",claims["key_id"]):raise ValueError("BAD_BADGE_SCOPE")
        instant=datetime.fromtimestamp(now,timezone.utc)
        issued,expires=parse_timestamp(claims["issued_at"]),parse_timestamp(claims["expires_at"])
        if issued>instant+timedelta(seconds=1) or expires<=instant or expires<=issued:raise ValueError("BAD_BADGE_EXPIRY")
    except (TypeError,ValueError,OverflowError) as exc:raise DeskUnavailable("BAD_PROVIDER_CREDENTIAL") from exc
    # The credential arrived from the owning Reg provider through the verified
    # paired desk transport. Structural scope/expiry validation is not a local
    # Ed25519 verifier and is never admission confirmation.
    return token,revision


COMMANDS={"desk-lookup","desk-reissue-review","desk-reissue-confirm","desk-reissue-cancel"}


def invoke(client,session,context,fields,clock):
    view=session.desk
    if view is None or context["actor_id"]!=view.actor or (context["org_id"],context["event_id"])!=(session.scope.org_id,session.scope.event_id) or context["staff_mfa"] is not True:raise ConsoleDenied("DESK_SCOPE_DENIED")
    hints=set(context["scope_hints"])
    if "reg.attendee.lookup" not in hints or session.reg_token is None:raise ConsoleDenied("DESK_LOOKUP_DENIED")
    if type(fields.get("csrf")) is not str or not compare_digest(fields["csrf"],session.csrf):raise ValueError("INVALID_FORM")
    command=fields.get("command");expected={"desk-lookup":{"attendee_id"},"desk-reissue-review":{"badge_id"},"desk-reissue-confirm":{"request_id","operation_id"},"desk-reissue-cancel":{"request_id","operation_id"}}.get(command)
    if expected is None or set(fields)!={"csrf","command",*expected}:raise ValueError("INVALID_FORM")
    def request(action,resource,body,operation):
        return client.call(session.token,session.scope,"desk",{"action":action,"resource":resource,"body":body,"operation_id":operation},session.reg_token)
    slot=view.slot
    if command=="desk-lookup":
        if slot is not None:
            with slot.lock:
                if slot.review and slot.sent and slot.completed_revision is None:raise ValueError("RETRY_EXACT_REPLACEMENT")
        view.lookup=None
        attendee=_id(fields["attendee_id"])
        # Respect the existing invalid paired-proof response shape.
        try:
            row=parse_lookup(request("lookup",attendee,{},new_id()),attendee)
            if int(clock())>=session.expires:raise DeskUnavailable("STAFF_SESSION_EXPIRED")
            view.lookup=row
        except DeskUnavailable as exc:raise ValueError("LOOKUP_UNCONFIRMED") from exc
        return DeskOutcome("Owning provider confirmed registration lookup.")
    if "reg.badge.reprint" not in hints or slot is None:raise ConsoleDenied("REPLACEMENT_DENIED")
    with slot.lock:
        if command=="desk-reissue-review":
            if slot.review and slot.completed_revision is None:raise ValueError("REVIEW_ALREADY_PENDING")
            badge=_id(fields["badge_id"])
            matches=[] if view.lookup is None else [b for b in view.lookup.badges if b.id==badge]
            if len(matches)!=1:raise ValueError("REGISTERED_BADGE_REQUIRED")
            slot.review=Review(badge,matches[0].revision,new_id(),new_id());slot.sent=False;slot.completed_revision=None
            return DeskOutcome("Review the exact selected badge. No provider mutation has been sent.")
        review=slot.review
        if review is None or (_id(fields["request_id"]),_id(fields["operation_id"]))!=(review.request,review.operation):raise ValueError("EXACT_REVIEW_REQUIRED")
        if command=="desk-reissue-cancel":
            if slot.sent or slot.completed_revision is not None:raise ValueError("CANNOT_CANCEL_SENT_REPLACEMENT")
            slot.review=None
            return DeskOutcome("Unsent replacement review cancelled.")
        if slot.completed_revision is not None:return DeskOutcome("This exact replacement is already confirmed. Look up the attendee again.")
        slot.sent=True
        result=request("reissue",review.badge,{"request_id":review.request},review.operation)
        token,revision=confirmed_credential(result,review,session.scope,int(clock()))
        if int(clock())>=session.expires:raise DeskUnavailable("STAFF_SESSION_EXPIRED")
        slot.completed_revision=revision
        view.lookup=None
        return DeskOutcome("Owning Registration-System confirmed replacement. Prior credential revoked; admission unchanged.",token,revision)
