"""Typed staff registration desk presentation, no authorization of its own."""
from html import escape
from .registration import hidden,money
from .badge_qr import badge_qr

def _form(session,command,body,label):
    return '<form method="post" action="/staff/console/desk">'+hidden("csrf",session.csrf)+hidden("command",command)+body+'<button class="button" type="submit">'+escape(label)+'</button></form>'

def desk_panel(session,context,outcome=None):
    view=session.desk
    hints=set(context["scope_hints"])
    if view is None or context["actor_id"]!=view.actor or (context["org_id"],context["event_id"])!=(session.scope.org_id,session.scope.event_id) or context["staff_mfa"] is not True or "reg.attendee.lookup" not in hints:return ""
    slot=view.slot
    content='<section aria-label="Registration desk"><h2>Registration desk</h2><p>Use the exact attendee registration reference. Only owning-provider authorized test records are shown.</p>'
    if outcome is not None:
        content+='<p role="status">'+escape(outcome.notice)+'</p>'
        if outcome.credential:
            content+='<section aria-label="Provider-confirmed replacement"><h3>Replacement revision '+str(outcome.revision)+'</h3>'+badge_qr(outcome.credential)+'<p>Owning provider confirmed this replacement. Admission is always checked by Reg. The attendee can also refresh their own badge.</p></section>'
    review=None;sent=False;completed=None
    if slot is not None:
        with slot.lock:review,sent,completed=slot.review,slot.sent,slot.completed_revision
    if review is not None and completed is None:
        content+='<section aria-label="Exact replacement review"><h3>'+('Pending owning-provider result' if sent else 'Review test badge replacement')+'</h3><p>Badge '+escape(review.badge)+' · prior revision '+str(review.prior_revision)+'</p>'
        content+='<p>Request reference: <code>'+escape(review.request)+'</code><br>Operation reference: <code>'+escape(review.operation)+'</code></p>'
        content+='<p>Save these exact operation IDs before confirming. This in-process recovery pointer survives a fresh session using the same paired fixture proofs in this running test site, not a server restart or changed proofs. A confirmed replacement revokes the prior credential without changing admission. Never create a new replacement to resolve an uncertain response.</p>'
        if "reg.badge.reprint" in hints:
            exact=hidden("request_id",review.request)+hidden("operation_id",review.operation)
            content+=_form(session,"desk-reissue-confirm",exact,"Retry exact replacement" if sent else "Confirm exact badge replacement")
            if not sent:content+=_form(session,"desk-reissue-cancel",exact,"Cancel unsent review")
        content+='</section>'
    if review is None or completed is not None or not sent:
        content+=_form(session,"desk-lookup",'<label for="desk-lookup-attendee_id">Attendee registration reference (UUID)</label><input required id="desk-lookup-attendee_id" name="attendee_id" maxlength="36">',"Lookup attendee")
    if view.lookup is not None:
        row=view.lookup;content+='<section aria-label="Authorized registration"><h3>'+escape(row.name)+'</h3><p>Registration reference: <code>'+escape(row.attendee)+'</code></p>'
        content+='<h4>Orders</h4><ul>'+''.join('<li>'+escape(o.state)+' · '+money(o.amount)+' · '+escape(o.id)+'</li>' for o in row.orders)+'</ul>'
        content+='<h4>Badges</h4><ul>'+''.join('<li>'+escape(b.id)+' · revision '+str(b.revision)+(' · admitted' if b.checked_in else ' · not admitted')+'</li>' for b in row.badges)+'</ul>'
        if row.badges and "reg.badge.reprint" in hints and slot is not None and (review is None or completed is not None):
            choices=''.join('<option value="'+escape(b.id,quote=True)+'">'+escape(b.id)+' · revision '+str(b.revision)+'</option>' for b in row.badges)
            content+=_form(session,"desk-reissue-review",'<label for="desk-reissue-badge_id">Select authorized badge</label><select id="desk-reissue-badge_id" name="badge_id">'+choices+'</select>',"Review badge replacement")
        content+='</section>'
    if slot is None and "reg.badge.reprint" in hints:content+='<p>Replacement unavailable: recovery pointer capacity reached. Read-only lookup remains available.</p>'
    return content+'</section>'
