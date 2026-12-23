"""Manager-only internal test notice forms; no external message delivery."""
from html import escape
from .registration import hidden
from ..integration.notice_workspace import authority
from ..integration.console import ConsoleDenied

def form(session,cmd,body,label):
    return '<form method="post" action="/staff/operations">'+hidden("csrf",session.csrf)+hidden("command",cmd)+body+'<button class="button" type="submit">'+escape(label)+'</button></form>'

def panel(view,session,context,now):
    if session is None or context is None:return ""
    try:state=authority(session,context,now)
    except ConsoleDenied:return ""
    body='<section aria-label="Internal notice management"><h2>Internal notice management</h2><p>Synthetic Staff workboard only. No external message delivery.</p>'
    with state.lock:review=state.active(now);pending=state.review if state.sent else None
    if pending:
        return body+'<h3>Unconfirmed exact notice operation</h3><p>'+escape(pending.title)+' ['+escape(pending.identifier)+']</p><p>No new notice operation while this attempt is unresolved. Refresh and reconcile the exact owning record.</p>'+form(session,"notice-reconcile",hidden("reference",pending.reference),"Reconcile exact notice operation")+'</section>'
    if review:
        exact=hidden("reference",review.reference)
        body+='<h3>Review exact internal notice '+("publication" if review.action=="publish" else "withdrawal")+'</h3><p><strong>'+escape(review.title)+'</strong></p><p>'+escape(review.body)+'</p><p>Notice reference: <code>'+escape(review.identifier)+'</code></p><p>Review expires within 30 seconds; no mutation sent yet.</p>'
        return body+form(session,"notice-confirm",exact,"Confirm exact notice operation")+form(session,"notice-cancel-review",exact,"Cancel unsent notice review")+'</section>'
    if view["truncated"]:return body+'<p>Limited owning projection: notice changes disabled.</p></section>'
    fields=hidden("action","publish")+'<label for="notice-title">Notice title</label><input required id="notice-title" name="title" maxlength="100"><label for="notice-body">Internal notice text</label><textarea id="notice-body" name="body" required maxlength="1000"></textarea>'
    body+=form(session,"notice-review",fields,"Review internal notice publication")
    if view["announcements"]:
        opts=''.join('<option value="'+escape(r["id"],quote=True)+'">'+escape(r["title"]+" ["+r["id"]+"]")+'</option>' for r in view["announcements"])
        body+=form(session,"notice-review",hidden("action","retract")+'<label for="notice-retract">Current published notice</label><select required id="notice-retract" name="notice">'+opts+'</select>',"Review internal notice withdrawal")
    return body+'</section>'
