"""Typed shift and current authorized membership selections."""
from html import escape
from itertools import groupby
from .registration import hidden
from ..integration.shift_workspace import authority,selected,READ,MANAGE,DIRECTORY
from ..integration.console import ConsoleDenied

def form(session,command,body,label):
    return '<form method="post" action="/staff/console/shifts">'+hidden("csrf",session.csrf)+hidden("command",command)+body+'<button class="button" type="submit">'+escape(label)+'</button></form>'

def shift_name(row):
    return row.name+" · "+row.starts+" to "+row.ends+" UTC · capacity "+str(row.capacity)+" · shift "+row.id+" · department "+row.department

def member_name(row):
    return row.role+" · membership "+row.id

def pick(action,key,choices):
    ident=action+"-"+key
    return '<label for="'+ident+'">'+("Staff membership" if key=="member" else "Shift")+'</label><select required id="'+ident+'" name="'+key+'">'+''.join('<option value="'+escape(value,quote=True)+'">'+escape(label)+'</option>' for value,label in choices)+'</select>'

def panel(session,context,current,now):
    body='<section aria-label="Owning shift projection"><h2>Current scoped shifts</h2>'
    if current is None:body+='<p>Refresh the shift workspace to load the current owning projection.</p></section>'
    else:
        if current.limited:body+='<p>Limited shift list. Target actions are disabled.</p>'
        # The typed provider projection has canonical UTC timestamps. Sort only
        # the retained rows for display; never imply the limited list is complete.
        ordered=sorted(current.shifts,key=lambda r:(r.starts,r.id))
        body+='<p>Shifts shown: '+str(len(ordered))+'</p>'
        if not ordered:body+='<p>No accessible shifts.</p>'
        for day,rows in groupby(ordered,key=lambda r:r.starts[:10]):
            items=tuple(rows)
            body+='<h3>'+escape(day)+' UTC ('+str(len(items))+' shown)</h3><ul>'+''.join('<li>'+escape(shift_name(r))+'</li>' for r in items)+'</ul>'
        body+='<p>Listed capacity is the shift maximum, not available places. The owning provider checks capacity and overlapping assignments.</p></section>'
    try:state=authority(session,context,now)
    except ConsoleDenied:return body
    with state.lock:review=state.active(now);attempted=state.sent and state.review is not None
    if review:
        label="Request selected shift" if review.action=="shift-apply" else "Assign selected member"
        exact=hidden("reference",review.reference)
        body+='<section aria-label="Exact shift review"><h2>Review exact '+escape(label.lower())+'</h2><p>'+escape(shift_name(review.shift))+'</p>'
        if review.member:body+='<p>'+escape(member_name(review.member))+'</p>'
        payload={"shift":review.shift.id}
        if review.member:payload["member"]=review.member.id
        matches=False
        if current is not None:
            try:matches=selected(current,review.action,payload,set(context["scope_hints"]))==(review.shift,review.member)
            except (ValueError,ConsoleDenied):pass
        if matches:
            body+='<p>Expires within 30 seconds; no mutation sent yet.</p>'+form(session,"shift-confirm-target",exact,"Confirm exact shift operation")
        else:
            body+='<p role="status">Review no longer matches a complete current owning selection. No mutation sent; cancel and review again.</p>'
        return body+form(session,"shift-cancel-target",exact,"Cancel unsent shift review")+'</section>'
    if attempted:body+='<p role="status">Previous shift operation attempted. Refresh current owning state; no automatic retry.</p>'
    if current is None or current.limited or not current.shifts:return body
    opts=tuple((r.id,shift_name(r)) for r in ordered)
    body+=form(session,"shift-review-target",hidden("action","shift-apply")+pick("shift-apply","shift",opts),"Review shift request")
    if MANAGE in context["scope_hints"]:
        active=tuple((r.id,member_name(r)) for r in current.members if r.state=="active")
        if current.assignment_available and active:
            body+=form(session,"shift-review-target",hidden("action","shift-assign")+pick("shift-assign","shift",opts)+pick("shift-assign","member",active),"Review member assignment")
        else:body+='<p>No complete authorized active membership selection. Assignment controls disabled.</p>'
    return body

def outcome(result):
    if type(result) is not dict:return None
    state=result.get("state")
    if set(result)=={"id","state"} and state in ("pending","approved","rejected"):
        message={"pending":"Request recorded for authorized manager review.","approved":"Your shift request is approved.","rejected":"Your shift request was rejected."}[state]
        return '<section aria-label="Owning shift request"><h2>Shift request</h2><p>Owning state: <strong>'+escape(state)+'</strong>. '+message+'</p><p>Request reference: <code>'+escape(result["id"])+'</code></p></section>'
    messages={"assigned":"The owning Staff-System assigned the selected active member.","already-assigned":"The member was already assigned; no duplicate assignment.","full":"The shift has reached its current capacity.","conflict":"The owning provider detected an overlapping assignment.","edition-closed":"The event no longer permits assignment.","not-found":"The selected shift or member is no longer available.","review-cancelled":"Unsent review cancelled."}
    if set(result)=={"state"} and state in messages:
        return '<section aria-label="Owning shift outcome"><h2>Shift operation</h2><p><strong>'+escape(state)+'</strong>. '+messages[state]+'</p></section>'
    return None
