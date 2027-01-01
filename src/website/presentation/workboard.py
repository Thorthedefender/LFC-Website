"""Semantic exact task review forms. No arbitrary owning command is exposed."""
from html import escape
from .registration import hidden
from ..integration.workboard import permitted,authority,selected
from ..integration.console import ConsoleDenied

LABELS={"in-progress":"Start task","completed":"Complete task","cancelled":"Cancel task"}

def form(session,command,fields,label):
    return '<form method="post" action="/staff/operations">'+hidden("csrf",session.csrf)+hidden("command",command)+''.join(hidden(k,str(v)) for k,v in fields.items())+'<button class="button" type="submit">'+escape(label)+'</button></form>'

def panel(view,session,context,now):
    if session is None or context is None:return ""
    try:state=authority(session,context,now)
    except ConsoleDenied:return ""
    with state.lock:
        review=state.active(now);attempted=state.sent and state.review is not None
    body='<section aria-label="Task workboard"><h2>Task workboard</h2>'
    if review:
        exact={"reference":review.reference}
        body+='<h3>Review exact task transition</h3><p>'+escape(review.title)+' ['+escape(review.task)+']</p><p>'+escape(review.state)+' → '+escape(review.target)+' · revision '+str(review.revision)+'</p><p>Expires within 30 seconds. No mutation sent yet.</p>'
        # A currently incomplete or changed owning view is not evidence for confirmation.
        # The unsent local review can still be cancelled; server-side checks remain authoritative.
        if view["truncated"]:
            body+='<p>Limited owning projection: task confirmation disabled.</p>'
        else:
            try:
                row=selected(view,review.task,review.revision,review.target,context["scope_hints"])
                current=row["title"]==review.title and row["state"]==review.state
            except ValueError:
                current=False
            if current:body+=form(session,"task-confirm",exact,"Confirm exact task transition")
            else:body+='<p>Current task changed or is unavailable. Cancel this unsent review and refresh.</p>'
        return body+form(session,"task-cancel-review",exact,"Cancel unsent task review")+'</section>'
    if attempted:body+='<p role="status">Previous task attempt may have succeeded. Check the current owning state before any new review.</p>'
    if view["truncated"]:return body+'<p>Limited owning projection: task actions disabled.</p></section>'
    for row in sorted(view["tasks"],key=lambda r:({"in-progress":0,"assigned":1}.get(r["state"],2),r["id"])):
        targets=permitted(row,context["scope_hints"])
        if not targets:continue
        body+='<article><h3>'+escape(row["title"])+' ['+escape(row["id"])+']</h3><p>'+escape(row["state"])+' · revision '+str(row["revision"])+'</p>'
        for target in targets:
            body+=form(session,"task-review",{"task":row["id"],"revision":row["revision"],"target":target},"Review "+LABELS[target].lower())
        body+='</article>'
    return body+'</section>'
