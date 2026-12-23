"""Bounded Staff workboard review; only the owning provider can mutate tasks."""
from dataclasses import dataclass
from hmac import compare_digest
from threading import RLock
from lfc_foundation.values import new_id,parse_id
from .console import ConsoleDenied
from .staff import TaskConflict

READ="staff.shift.read"
MANAGE="staff.shift.manage"

def permitted(row,hints):
    if READ not in hints:return ()
    transition={"assigned":("in-progress",),"in-progress":("completed",)}.get(row["state"],())
    return transition+("cancelled",) if transition and MANAGE in hints else transition

@dataclass(frozen=True)
class Review:
    reference:str
    task:str
    title:str
    state:str
    revision:int
    target:str
    expires:int

class Workboard:
    def __init__(self,actor):
        self.actor=actor;parse_id(actor)
        self.lock=RLock();self.review=None;self.sent=False

    def active(self,now):
        return self.review if self.review and not self.sent and now<self.review.expires else None

def authority(session,context,now):
    state=session.workboard
    if (state is None or state.actor!=context["actor_id"] or context["staff_mfa"] is not True
        or (context["org_id"],context["event_id"])!=(session.scope.org_id,session.scope.event_id)
        or READ not in context["scope_hints"] or now>=session.expires or now>=context["expires_at_epoch"]):
        raise ConsoleDenied("WORKBOARD_SCOPE_DENIED")
    return state

def selected(view,task,revision,target,hints):
    parse_id(task)
    if view["truncated"]:raise ValueError("LIMITED_WORKBOARD")
    row=next((r for r in view["tasks"] if r["id"]==task),None)
    if row is None or row["revision"]!=revision or target not in permitted(row,hints):
        raise ValueError("CURRENT_TASK_SELECTION_REQUIRED")
    return row

def invoke(client,session,context,fields,clock):
    state=authority(session,context,int(clock()))
    if type(fields.get("csrf")) is not str or not compare_digest(fields["csrf"],session.csrf):
        raise ValueError("INVALID_WORKBOARD_CSRF")
    with state.lock:
        cmd=fields.get("command")
        if cmd=="task-review":
            if set(fields)!={"csrf","command","task","revision","target"} or state.active(int(clock())):
                raise ValueError("INVALID_WORKBOARD_REVIEW")
            revision=fields["revision"]
            if not revision.isascii() or not revision.isdigit() or len(revision)>15:raise ValueError("INVALID_REVISION")
            view=client.dashboard(session.token,session.scope)
            row=selected(view,fields["task"],int(revision),fields["target"],context["scope_hints"])
            now=int(clock());authority(session,context,now)
            state.review=Review(new_id(),row["id"],row["title"],row["state"],row["revision"],fields["target"],min(now+30,session.expires,context["expires_at_epoch"]))
            state.sent=False
            return view,None
        if cmd not in ("task-confirm","task-cancel-review") or set(fields)!={"csrf","command","reference"}:
            raise ValueError("INVALID_WORKBOARD_FORM")
        review=state.active(int(clock()))
        if review is None or fields["reference"]!=review.reference:raise ValueError("EXACT_TASK_REVIEW_REQUIRED")
        if cmd=="task-cancel-review":
            state.review=None
            return client.dashboard(session.token,session.scope),"Unsent task review cancelled."
        view=client.dashboard(session.token,session.scope)
        try:row=selected(view,review.task,review.revision,review.target,context["scope_hints"])
        except ValueError as exc:
            state.review=None;raise TaskConflict("CURRENT_TASK_CHANGED") from exc
        now=int(clock());authority(session,context,now)
        if row["state"]!=review.state or row["title"]!=review.title or now>=review.expires:
            state.review=None;raise TaskConflict("CURRENT_TASK_CHANGED")
        state.sent=True
        client.advance(session.token,session.scope,review.task,review.revision,review.target)
        # A failed response leaves the exact reference consumed. Never replay it.
        state.review=None
        return client.dashboard(session.token,session.scope),"Owning Staff confirmed task "+review.target+"."
