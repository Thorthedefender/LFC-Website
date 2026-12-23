"""Reviewed internal test notice publication/withdrawal with exact unknown reconciliation."""
from dataclasses import dataclass,replace
from hmac import compare_digest
from threading import RLock
from lfc_foundation.values import new_id,parse_id
from .console import ConsoleDenied
from .workboard import READ,MANAGE

COMMANDS={"notice-review","notice-confirm","notice-cancel-review","notice-reconcile"}

def safe(value,limit,*,multiline=False):
    if type(value) is not str or not 1<=len(value)<=limit or not value.strip() or any((ord(c)<32 and not(multiline and c in "\n\r\t")) or 127<=ord(c)<=159 for c in value):raise ValueError("INVALID_NOTICE_TEXT")
    return value

class NoticeConflict(RuntimeError):pass

@dataclass(frozen=True)
class Review:
    reference:str;action:str;identifier:str;title:str;body:str;expires:int

class NoticeReview:
    def __init__(self,actor):
        parse_id(actor);self.actor=actor;self.lock=RLock();self.review=None;self.sent=False
    def active(self,now):
        return self.review if self.review and not self.sent and now<self.review.expires else None

def authority(session,context,now):
    state=session.notice
    if (state is None or state.actor!=context["actor_id"] or context["staff_mfa"] is not True
        or (context["org_id"],context["event_id"])!=(session.scope.org_id,session.scope.event_id)
        or not {READ,MANAGE}<=set(context["scope_hints"]) or now>=min(session.expires,context["expires_at_epoch"])):
        raise ConsoleDenied("NOTICE_SCOPE_DENIED")
    return state

def current_row(view,identifier):
    parse_id(identifier)
    if view["truncated"]:raise NoticeConflict("LIMITED_NOTICE_PROJECTION")
    return next((row for row in view["announcements"] if row["id"]==identifier),None)

def same(row,review):
    return row is not None and (row["id"],row["title"],row["body"])==(review.identifier,review.title,review.body)

def observed(view,review):
    row=current_row(view,review.identifier)
    if review.action=="publish":
        if row is None:return False
        if not same(row,review):raise NoticeConflict("CURRENT_NOTICE_MISMATCH")
        return True
    if row is None:return True
    if not same(row,review):raise NoticeConflict("CURRENT_NOTICE_MISMATCH")
    return False

def reconcile_message(review):
    return ("Owning current view contains the exact published internal notice." if review.action=="publish"
            else "Owning current view no longer contains the selected published notice.")

def invoke(client,session,context,fields,clock):
    now=int(clock());state=authority(session,context,now)
    if type(fields.get("csrf")) is not str or not compare_digest(fields["csrf"],session.csrf):raise ValueError("INVALID_NOTICE_CSRF")
    with state.lock:
        cmd=fields.get("command")
        if cmd=="notice-review":
            action=fields.get("action")
            if action not in ("publish","retract") or state.active(now) or state.sent:
                raise ValueError("NOTICE_REVIEW_UNAVAILABLE")
            view=client.dashboard(session.token,session.scope)
            if view["truncated"]:raise NoticeConflict("LIMITED_NOTICE_PROJECTION")
            if action=="publish":
                if set(fields)!={"csrf","command","action","title","body"}:raise ValueError("INVALID_NOTICE_FORM")
                identifier=new_id();title=safe(fields["title"],100);body=safe(fields["body"],1000,multiline=True)
            else:
                if set(fields)!={"csrf","command","action","notice"}:raise ValueError("INVALID_NOTICE_FORM")
                row=current_row(view,fields["notice"])
                if row is None:raise NoticeConflict("CURRENT_NOTICE_REQUIRED")
                identifier,title,body=row["id"],row["title"],row["body"]
            now=int(clock());authority(session,context,now)
            state.review=Review(new_id(),action,identifier,title,body,min(now+30,session.expires,context["expires_at_epoch"]));state.sent=False
            return view,None
        if cmd not in ("notice-confirm","notice-cancel-review","notice-reconcile") or set(fields)!={"csrf","command","reference"}:raise ValueError("INVALID_NOTICE_FORM")
        review=state.review
        if review is None or fields["reference"]!=review.reference:raise ValueError("EXACT_NOTICE_REFERENCE_REQUIRED")
        if cmd=="notice-reconcile":
            if not state.sent:raise ValueError("NO_SENT_NOTICE_REVIEW")
            view=client.dashboard(session.token,session.scope)
            if observed(view,review):
                state.review=None;state.sent=False
                return view,reconcile_message(review)
            # Retain the exact originally reviewed ID/content. A newly reviewed
            # reference has a fresh deadline, but no new notice ID is generated.
            now=int(clock());authority(session,context,now)
            state.review=replace(review,reference=new_id(),expires=min(now+30,session.expires,context["expires_at_epoch"]))
            state.sent=False
            return view,"No matching final owning state. Review the same exact notice operation before any retry."
        if state.active(now) is None:raise ValueError("EXACT_NOTICE_REVIEW_EXPIRED")
        if cmd=="notice-cancel-review":
            state.review=None;state.sent=False
            return client.dashboard(session.token,session.scope),"Unsent notice review cancelled."
        view=client.dashboard(session.token,session.scope)
        row=current_row(view,review.identifier)
        if review.action=="publish" and row is not None:
            if same(row,review):
                state.review=None
                return view,reconcile_message(review)
            raise NoticeConflict("NOTICE_ID_CONFLICT")
        if review.action=="retract" and not same(row,review):
            state.review=None;raise NoticeConflict("CURRENT_NOTICE_CHANGED")
        now=int(clock());authority(session,context,now)
        if now>=review.expires:raise ValueError("NOTICE_REVIEW_EXPIRED")
        state.sent=True
        if review.action=="publish":client.publish_notice(session.token,session.scope,review.identifier,review.title,review.body)
        else:client.retract_notice(session.token,session.scope,review.identifier)
        view=client.dashboard(session.token,session.scope)
        if not observed(view,review):raise NoticeConflict("OWNING_NOTICE_RESULT_NOT_VISIBLE")
        state.review=None;state.sent=False
        return view,"Owning Staff confirmed internal notice "+("publication." if review.action=="publish" else "withdrawal.")
