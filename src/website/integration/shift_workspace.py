"""Typed current owning shifts and membership choices for exact scoped review."""
from dataclasses import dataclass
from typing import NamedTuple
from hmac import compare_digest
from threading import RLock
from lfc_foundation.values import parse_id,parse_timestamp,new_id
from .console import ConsoleDenied

READ="staff.shift.read";MANAGE="staff.shift.manage";DIRECTORY="staff.membership.read"
COMMANDS={"shift-review-target","shift-confirm-target","shift-cancel-target"}
ACTIONS={"shift-apply":("shift",),"shift-assign":("shift","member")}

def _id(v):
    if type(v) is not str or str(parse_id(v))!=v:raise ValueError("INVALID_SHIFT_ID")
    return v

def _label(v):
    if type(v) is not str or not 1<=len(v)<=100 or any(ord(c)<32 or 127<=ord(c)<=159 for c in v):raise ValueError("INVALID_SHIFT_LABEL")
    return v

def _rows(raw):
    if type(raw) is not dict or set(raw)!={"items"} or type(raw["items"]) is not list:raise ValueError("INVALID_SHIFT_PROJECTION")
    return raw["items"][:100],len(raw["items"])>100

class Shift(NamedTuple):
    id:str;department:str;name:str;starts:str;ends:str;capacity:int
class Member(NamedTuple):
    id:str;actor:str;role:str;state:str
class Projection(NamedTuple):
    shifts:tuple;members:tuple;limited:bool;member_limited:bool;assignment_available:bool

def shifts(raw):
    rows,limited=_rows(raw);out=[]
    for r in rows:
        if type(r) is not dict or set(r)!={"id","department_id","name","starts_at","ends_at","capacity"} or type(r["capacity"]) is not int or not 1<=r["capacity"]<=100 or parse_timestamp(r["starts_at"])>=parse_timestamp(r["ends_at"]):raise ValueError("INVALID_SHIFT_ROW")
        out.append(Shift(_id(r["id"]),_id(r["department_id"]),_label(r["name"]),r["starts_at"],r["ends_at"],r["capacity"]))
    if len({r.id for r in out})!=len(out):raise ValueError("DUPLICATE_SHIFT")
    return tuple(out),limited

def members(raw,*,directory_display=False):
    rows,limited=_rows(raw);out=[]
    # The personnel page may prioritize active records across the full
    # bounded console response before displaying 100. Shift selection
    # still uses the original subset and holds assignment on overflow.
    if directory_display:rows=raw["items"]
    for r in rows:
        if type(r) is not dict or set(r)!={"membership_id","actor_id","role","state"} or r["state"] not in ("pending","active","offboarded"):raise ValueError("INVALID_MEMBER_ROW")
        out.append(Member(_id(r["membership_id"]),_id(r["actor_id"]),_label(r["role"]),r["state"]))
    if len({r.id for r in out})!=len(out) or len({r.actor for r in out})!=len(out):raise ValueError("DUPLICATE_MEMBER")
    if directory_display:
        priority={"active":0,"pending":1,"offboarded":2}
        out=sorted(out,key=lambda row:(priority[row.state],row.role.casefold(),row.id))[:100]
    return tuple(out),limited

def view(console,session,context):
    hints=set(context["scope_hints"])
    if READ not in hints:raise ConsoleDenied("SHIFT_READ_DENIED")
    rows,limited=shifts(console.call(session.token,session.scope,"shifts",{}))
    staff=();member_limited=False;available=False
    if {MANAGE,DIRECTORY}<=hints:
        try:
            staff,member_limited=members(console.call(session.token,session.scope,"directory",{}))
            available=not member_limited
        except ConsoleDenied:pass
    return Projection(rows,staff,limited,member_limited,available and not limited)

def selected(current,action,fields,hints):
    if action not in ACTIONS or set(fields)!=set(ACTIONS[action]) or current.limited or READ not in hints:raise ValueError("CURRENT_SHIFT_SELECTION_REQUIRED")
    shift=next((r for r in current.shifts if r.id==_id(fields["shift"])),None)
    if shift is None:raise ValueError("UNKNOWN_CURRENT_SHIFT")
    member=None
    if action=="shift-assign":
        if MANAGE not in hints or DIRECTORY not in hints or not current.assignment_available:raise ConsoleDenied("SHIFT_ASSIGNMENT_SELECTION_DENIED")
        member=next((r for r in current.members if r.id==_id(fields["member"]) and r.state=="active"),None)
        if member is None:raise ValueError("ACTIVE_MEMBER_SELECTION_REQUIRED")
    return shift,member

@dataclass(frozen=True)
class Review:
    action:str;reference:str;shift:Shift;member:Member|None;expires:int

class ShiftReview:
    def __init__(self,actor):
        self.actor=_id(actor);self.lock=RLock();self.review=None;self.sent=False
    def active(self,now):
        return self.review if self.review and not self.sent and now<self.review.expires else None

def authority(session,context,now):
    state=session.shift
    if (state is None or state.actor!=context["actor_id"] or context["staff_mfa"] is not True
        or (context["org_id"],context["event_id"])!=(session.scope.org_id,session.scope.event_id)
        or READ not in context["scope_hints"] or now>=min(session.expires,context["expires_at_epoch"])):
        raise ConsoleDenied("SHIFT_SCOPE_DENIED")
    return state

def invoke(console,session,context,fields,clock):
    now=int(clock());state=authority(session,context,now)
    if type(fields.get("csrf")) is not str or not compare_digest(fields["csrf"],session.csrf):raise ValueError("INVALID_SHIFT_CSRF")
    with state.lock:
        cmd=fields.get("command");hints=set(context["scope_hints"])
        if cmd=="shift-review-target":
            action=fields.get("action")
            if action not in ACTIONS or set(fields)!={"csrf","command","action",*ACTIONS[action]} or state.active(now):raise ValueError("INVALID_SHIFT_REVIEW")
            current=view(console,session,context);row,member=selected(current,action,{k:fields[k] for k in ACTIONS[action]},hints)
            now=int(clock());authority(session,context,now)
            state.review=Review(action,new_id(),row,member,min(now+30,session.expires,context["expires_at_epoch"]));state.sent=False
            return current,None
        if cmd not in ("shift-confirm-target","shift-cancel-target") or set(fields)!={"csrf","command","reference"}:raise ValueError("INVALID_SHIFT_FORM")
        review=state.active(now)
        if review is None or fields["reference"]!=review.reference:raise ValueError("EXACT_SHIFT_REVIEW_REQUIRED")
        if cmd=="shift-cancel-target":
            state.review=None
            return view(console,session,context),{"state":"review-cancelled"}
        current=view(console,session,context)
        payload={"shift":review.shift.id}
        if review.member:payload["member"]=review.member.id
        shift,member=selected(current,review.action,payload,hints)
        now=int(clock());authority(session,context,now)
        if (shift,member)!=(review.shift,review.member) or now>=review.expires:
            state.review=None;raise ValueError("CURRENT_SHIFT_CHANGED")
        state.sent=True
        result=console.call(session.token,session.scope,review.action,payload)
        if review.action=="shift-apply":
            if type(result) is not dict or set(result)!={"id","state"} or result["state"] not in ("pending","approved","rejected"):raise RuntimeError("INVALID_SHIFT_OUTCOME")
            _id(result["id"])
        elif type(result) is not dict or set(result)!={"state"} or result["state"] not in ("assigned","already-assigned","full","conflict","edition-closed","not-found"):
            raise RuntimeError("INVALID_SHIFT_OUTCOME")
        state.review=None;state.sent=False
        return view(console,session,context),result
