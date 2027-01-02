"""Scoped typed synthetic program/vendor views and exact review/confirm.

Provider always owns state and permission. Reviews live only in the current
browser session and expire thirty seconds after creation; no local authority.
"""
from dataclasses import dataclass
from typing import NamedTuple
from threading import RLock
from hmac import compare_digest
from lfc_foundation.values import parse_id,parse_timestamp,new_id
from .console import ConsoleDenied

PERMISSION={"program":"staff.program.manage","vendors":"staff.vendor.manage"}
READ={"program":"program-admin","vendors":"vendor-admin"}
ACTIONS={
    "panel-review":("program",("application","approve"),"Panel decision"),
    "panel-schedule":("program",("application","room","starts","ends"),"Panel scheduling"),
    "panel-publish":("program",("item_id",),"Panel publication"),
    "panel-cancel":("program",("item_id",),"Panel cancellation"),
    "vendor-review":("vendors",("application","approve"),"Vendor decision"),
    "vendor-publish":("vendors",("application",),"Free vendor publication"),
    "vendor-cancel":("vendors",("application",),"Vendor cancellation"),
    "vendor-verify":("vendors",("application",),"Test fee eligibility check"),
}
COMMANDS={"program-review","program-confirm","program-cancel-review"}

def _id(value):
    if type(value) is not str or len(value)!=36:raise ValueError("INVALID_PROGRAM_ID")
    parsed=parse_id(value)
    if str(parsed)!=value:raise ValueError("INVALID_PROGRAM_ID")
    return value

def _obj(raw,keys):
    if type(raw) is not dict or set(raw)!=set(keys):raise ValueError("INVALID_PROGRAM_ROW")
    return raw

def _txt(x):
    if type(x) is not str or not 1<=len(x)<=100 or any(ord(c)<32 or 127<=ord(c)<=159 for c in x):
        raise ValueError("INVALID_PROGRAM_LABEL")
    return x

def _num(x,low=0,high=9007199254740991):
    if type(x) is not int or not low<=x<=high:raise ValueError("INVALID_PROGRAM_NUMBER")
    return x

def _enum(x,*values):
    if type(x) is not str or x not in values:raise ValueError("INVALID_PROGRAM_STATE")
    return x

def _rows(raw):
    if type(raw) is not list or len(raw)>100:raise ValueError("INVALID_PROGRAM_ROWS")
    return raw

def _unique(rows):
    if len({r.id for r in rows})!=len(rows):raise ValueError("DUPLICATE_PROGRAM_ID")
    return tuple(rows)

class Room(NamedTuple):
    id:str;name:str;capacity:int
class Panel(NamedTuple):
    id:str;title:str;state:str;minutes:int
class Item(NamedTuple):
    id:str;application:str;room:str;starts:str;ends:str;state:str;revision:int
class Vendor(NamedTuple):
    id:str;name:str;kind:str;review:str;allocation:str|None;fee:int|None
class Program(NamedTuple):
    rooms:tuple;panels:tuple;items:tuple;truncated:bool
class Vendors(NamedTuple):
    applications:tuple;truncated:bool

def program(raw):
    raw=_obj(raw,("rooms","applications","items","truncated"))
    if type(raw["truncated"]) is not bool:raise ValueError("INVALID_LIMIT")
    rooms=[]
    for r in _rows(raw["rooms"]):
        _obj(r,("id","name","capacity"));rooms.append(Room(_id(r["id"]),_txt(r["name"]),_num(r["capacity"],1,10000)))
    panels=[]
    for r in _rows(raw["applications"]):
        _obj(r,("id","title","state","minutes"));panels.append(Panel(_id(r["id"]),_txt(r["title"]),_enum(r["state"],"approved","pending","rejected"),_num(r["minutes"],15,180)))
    items=[]
    for r in _rows(raw["items"]):
        _obj(r,("id","application_id","room_id","starts_at","ends_at","state","revision"))
        if parse_timestamp(r["starts_at"])>=parse_timestamp(r["ends_at"]):raise ValueError("INVALID_PROGRAM_WINDOW")
        items.append(Item(_id(r["id"]),_id(r["application_id"]),_id(r["room_id"]),r["starts_at"],r["ends_at"],_enum(r["state"],"scheduled","published","cancelled"),_num(r["revision"])))
    rooms,panels,items=map(_unique,(rooms,panels,items));room_ids={r.id for r in rooms};panel_ids={p.id for p in panels}
    if len({i.application for i in items})!=len(items) or (not raw["truncated"] and any(i.room not in room_ids or i.application not in panel_ids for i in items)):raise ValueError("INVALID_PROGRAM_REFERENCE")
    return Program(rooms,panels,items,raw["truncated"])

def vendors(raw):
    raw=_obj(raw,("applications","truncated"))
    if type(raw["truncated"]) is not bool:raise ValueError("INVALID_LIMIT")
    rows=[]
    for r in _rows(raw["applications"]):
        _obj(r,("id","name","kind","review_state","allocation_state","fee_minor"))
        allocation=None if r["allocation_state"] is None else _enum(r["allocation_state"],"allocated","published","cancelled")
        fee=None if r["fee_minor"] is None else _num(r["fee_minor"],0,100000000)
        if (allocation is None)!=(fee is None):raise ValueError("INVALID_VENDOR_FEE")
        rows.append(Vendor(_id(r["id"]),_txt(r["name"]),_enum(r["kind"],"artist","dealer"),_enum(r["review_state"],"pending","approved","rejected"),allocation,fee))
    return Vendors(_unique(rows),raw["truncated"])

def names(view,item):
    return next((r.title for r in view.panels if r.id==item.application),"Application "+item.application),next((r.name for r in view.rooms if r.id==item.room),"Room "+item.room)

def _panel_label(row):
    return row.title+" · "+row.state+" · "+str(row.minutes)+" minutes"

def _item_label(view,item):
    title,room=names(view,item)
    return (title+" ["+item.application+"] · "+room+" ["+item.room+"] · "+item.starts+" to "+item.ends+" UTC · "+item.state+" · revision "+str(item.revision))

def choices(view,action,field):
    if view.truncated:return ()
    if type(view) is Program:
        if action=="panel-review":return tuple((r.id,_panel_label(r)) for r in view.panels if r.state=="pending")
        if action=="panel-schedule":
            if field=="room":return tuple((r.id,r.name+" · capacity "+str(r.capacity)) for r in view.rooms)
            booked={r.application for r in view.items}
            return tuple((r.id,_panel_label(r)) for r in view.panels if r.state=="approved" and r.id not in booked)
        return tuple((r.id,_item_label(view,r)) for r in view.items
                     if (r.state=="scheduled" if action=="panel-publish" else r.state in ("scheduled","published")))
    rows=[]
    for r in view.applications:
        good=(r.review=="pending" if action=="vendor-review" else r.review=="approved" and r.allocation=="allocated" and r.fee==0 if action=="vendor-publish" else r.allocation in ("allocated","published") if action=="vendor-cancel" else r.allocation in ("allocated","published") and r.fee is not None and r.fee>0)
        if good:
            fee=" · allocation fee "+str(r.fee)+" minor units (not payment settlement)" if r.fee is not None else ""
            rows.append((r.id,r.name+" · "+r.kind+" · "+r.review+" · "+str(r.allocation or "not allocated")+fee))
    return tuple(rows)

def _selected(view,action,field,value):
    value=_id(value)
    labels={x:y for x,y in choices(view,action,field)}
    if value not in labels:raise ValueError("CURRENT_REGISTERED_SELECTION_REQUIRED")
    return labels[value]

def prepare(view,action,fields,*,item_id=None):
    expected=ACTIONS[action][1]
    if set(fields)!=set(expected):raise ValueError("INVALID_PROGRAM_FORM")
    payload={};labels=[]
    for key in expected:
        value=fields[key]
        if key=="approve":
            value=_enum(value,"true","false");payload[key]=value=="true";labels.append(("Decision","Approve" if payload[key] else "Reject"))
        elif key in ("starts","ends"):
            parse_timestamp(value);payload[key]=value;labels.append((key+" UTC",value))
        else:
            label=_selected(view,action,key,value);payload[key]=value;labels.append((key,label+" ["+value+"]"))
    if action=="panel-schedule":
        if parse_timestamp(payload["starts"])>=parse_timestamp(payload["ends"]):raise ValueError("INVALID_PROGRAM_WINDOW")
        payload["item_id"]=_id(item_id or new_id());labels.append(("New schedule item",payload["item_id"]))
    if action in ("panel-publish","panel-cancel"):
        payload["revision"]=next(i.revision for i in view.items if i.id==payload["item_id"]);labels.append(("Observed revision",str(payload["revision"])))
    return payload,tuple(labels)

def _target_snapshot(view,action,payload):
    """Bind reviewed facts without depending on display-string separators."""
    if type(view) is Program:
        if action in ("panel-review","panel-schedule"):
            application=next(p for p in view.panels if p.id==payload["application"])
            if action=="panel-review":return (application,)
            return (application,next(r for r in view.rooms if r.id==payload["room"]))
        item=next(i for i in view.items if i.id==payload["item_id"])
        return (item,next(p for p in view.panels if p.id==item.application),next(r for r in view.rooms if r.id==item.room))
    return (next(r for r in view.applications if r.id==payload["application"]),)

@dataclass(frozen=True)
class Review:
    section:str;action:str;reference:str;fields:tuple;payload:tuple;labels:tuple;observed:tuple;expires:int

def matches_review(current,review):
    """Use the same exact target comparison for rendering and submission."""
    if current is None or current.truncated:return False
    expected=dict(review.payload)
    try:
        actual,labels=prepare(current,review.action,dict(review.fields),item_id=expected.get("item_id") if review.action=="panel-schedule" else None)
        return actual==expected and labels==review.labels and _target_snapshot(current,review.action,actual)==review.observed
    except (ValueError,StopIteration):
        return False

class ProgramReview:
    def __init__(self,actor):
        self.actor=_id(actor);self.lock=RLock();self.review=None;self.sent=False

    def active(self,now):
        return self.review if self.review is not None and not self.sent and now<self.review.expires else None

def view(client,session,section):
    raw=client.call(session.token,session.scope,READ[section],{})
    return program(raw) if section=="program" else vendors(raw)

def _authority(session,context,section,clock):
    state=session.program
    if state is None or section not in PERMISSION or state.actor!=context["actor_id"] or context["staff_mfa"] is not True or (context["org_id"],context["event_id"])!=(session.scope.org_id,session.scope.event_id) or PERMISSION[section] not in context["scope_hints"] or int(clock())>=session.expires:
        raise ConsoleDenied("PROGRAM_SCOPE_DENIED")
    return state

def invoke(client,session,context,section,fields,clock):
    state=_authority(session,context,section,clock)
    if type(fields.get("csrf")) is not str or not compare_digest(fields["csrf"],session.csrf):raise ValueError("INVALID_PROGRAM_CSRF")
    cmd=fields.get("command")
    with state.lock:
        if cmd=="program-review":
            action=fields.get("action")
            if action not in ACTIONS or ACTIONS[action][0]!=section or set(fields)!={"csrf","command","action",*ACTIONS[action][1]}:raise ValueError("INVALID_PROGRAM_FORM")
            if action=="vendor-verify" and session.reg_token is None:raise ConsoleDenied("REG_PROOF_REQUIRED")
            if state.active(int(clock())) is not None:raise ValueError("REVIEW_ALREADY_OPEN")
            record={key:fields[key] for key in ACTIONS[action][1]}
            current=view(client,session,section)
            payload,labels=prepare(current,action,record)
            now=int(clock())
            if now>=session.expires:raise ConsoleDenied("PROGRAM_EXPIRED")
            state.review=Review(section,action,new_id(),tuple(record.items()),tuple(payload.items()),labels,_target_snapshot(current,action,payload),min(session.expires,now+30));state.sent=False
            return current,None
        if cmd not in ("program-confirm","program-cancel-review") or set(fields)!={"csrf","command","reference"}:raise ValueError("INVALID_PROGRAM_FORM")
        review=state.active(int(clock()))
        if review is None or review.section!=section or _id(fields["reference"])!=review.reference:raise ValueError("EXACT_PROGRAM_REVIEW_REQUIRED")
        if cmd=="program-cancel-review":
            state.review=None;return view(client,session,section),{"state":"review-cancelled"}
        current=view(client,session,section)
        expected=dict(review.payload)
        if not matches_review(current,review) or int(clock())>=review.expires:
            state.review=None
            raise ValueError("CURRENT_SELECTION_CHANGED")
        state.sent=True # single submit for exact reviewed action; unknown response must not be blindly replayed
        result=client.call(session.token,session.scope,review.action,expected,session.reg_token if review.action=="vendor-verify" else None)
        if int(clock())>=session.expires:raise ConsoleDenied("PROGRAM_EXPIRED")
        state.review=None
        try:current=view(client,session,section)
        except (RuntimeError,ValueError,OSError):current=None
        return current,result
