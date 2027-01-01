"""Staff-only semantic console controls; no client-side authority."""
from html import escape
from lfc_foundation.values import new_id
from .pages import layout
from .registration import hidden,money
from .desk import desk_panel
from .program import panel as program_panel
from .shifts import panel as shift_panel,outcome as shift_outcome
from ..integration.shift_workspace import members

# Commands are selected by vetted UI definitions; owning provider independently authorizes each.
SECTIONS={
    "applications":("",()),
    "personnel":("staff.membership.read",("directory",)),
    "shifts":("staff.shift.read",("shifts",)),
    "program":("staff.program.manage",("program-admin",)),
    "vendors":("staff.vendor.manage",("vendor-admin",)),
    "safety":("staff.incident.read",("incident-queue",)),
    "finance":("reg.finance.read",("finance",)),
    "desk":("reg.attendee.lookup",()),
    "privacy":("reg.registration.manage",("privacy-queue",)),
}
# Form specifications: owning console operation, then fields and explicit textual purpose.
FORMS={
 "applications":[("panel-apply","",("application","title","description","minutes"),"Submit scoped staff panel application"),
                 ("vendor-apply","",("application","pool","name","kind","booths"),"Submit scoped staff vendor application")],
 "personnel":[("invite-request","staff.membership.grant",("subject","role","expires"),"Request staff invitation"),
              ("invite-approve","staff.membership.grant",("request_id",),"Approve invitation"),
              ("invite-issue","staff.membership.grant",("request_id",),"Issue test invitation"),
              ("offboard","staff.membership.revoke",("membership_id",),"Offboard scoped member")],
 "shifts":[("shift-create","staff.shift.manage",("shift_id","department","name","starts","ends","capacity"),"Create shift"),
           ("shift-review","staff.shift.manage",("request_id","approve"),"Review known shift request by reference")],
 "program":[("room-create","staff.program.manage",("room_id","name","capacity"),"Create room")],
 "vendors":[("vendor-pool","staff.vendor.manage",("pool","name","capacity","fee"),"Create booth pool")],
 "safety":[("incident-report","",("incident","severity","summary","detail"),"Submit restricted synthetic report"),
           ("incident-read","staff.incident.read",("incident",),"Read restricted report"),
           ("incident-transition","staff.incident.manage",("incident","revision","target"),"Change incident state")],
 "finance":[],
 "privacy":[("desk-privacy-review","reg.registration.manage",("request_id","decision"),"Record non-destructive privacy review")],
 "desk":[("desk-adjust","reg.registration.manage",("attendee_id","display_name","expected_revision"),"Adjust registration display name"),
         ("desk-checkin","reg.badge.checkin",("scan_id","credential"),"Check in signed test badge"),
         ("desk-refund-request","reg.refund.request",("request_id","payment_id","amount_minor"),"Request synthetic refund"),
         ("desk-refund-approve","reg.refund.execute",("request_id",),"Approve synthetic refund"),
         ("desk-refund-execute","reg.refund.execute",("request_id",),"Execute approved synthetic refund"),
         ("desk-export-request","reg.export.private",("request_id",),"Request test roster export"),
         ("desk-export-approve","reg.export.private",("request_id",),"Approve test roster export"),
         ("desk-export","reg.export.private",("request_id",),"Read approved one-time test export")],
}
NUMERIC={"expires","capacity","revision","fee","expected_revision","amount_minor","minutes","booths"}
BOOL={"approve"}


def _allowed(section,hints):
    return SECTIONS[section][0] in hints or any(not required or required in hints for _,required,_,_ in FORMS[section])


def safe_value(value,depth=0):
    if depth>6:return "<p>Additional nested information omitted.</p>"
    if type(value) is dict:
        return "<dl>"+''.join("<dt>"+escape(key.replace("_"," ").title())+"</dt><dd>"+safe_value(item,depth+1)+"</dd>" for key,item in value.items())+"</dl>"
    if type(value) is list:
        return "<ul>"+''.join("<li>"+safe_value(v,depth+1)+"</li>" for v in value[:100])+"</ul>" if value else "<p>No records.</p>"
    if value is None:return "<span>Unavailable</span>"
    return "<span>"+escape(str(value))+"</span>"


def personnel_directory(raw):
    if raw is None:return '<section aria-label="Personnel directory"><p>Current directory unavailable.</p></section>'
    rows,limited=members(raw,directory_display=True)
    body='<section aria-label="Personnel directory"><p>Memberships shown: '+str(len(rows))+'</p>'
    if limited:body+='<p class="notice">Limited directory. Counts are shown records, not event totals.</p>'
    if not rows:body+='<p>No accessible membership records.</p>'
    for state in ("active","pending","offboarded"):
        group=[row for row in rows if row.state==state]
        body+='<h2>'+state.title()+' ('+str(len(group))+' shown)</h2>'
        if group:
            body+='<ul>'+''.join('<li><strong>'+escape(row.role)+'</strong><br>Membership reference: '+escape(row.id)+
                '<br>Actor reference: '+escape(row.actor)+'</li>' for row in group)+'</ul>'
        else:body+='<p>No '+state+' memberships shown.</p>'
    return body+'</section>'


def application_outcome(result):
    if type(result) is not dict or set(result)!={"application","submission","state"} or result["submission"] not in ("panel-apply","vendor-apply"):return None
    state=result["state"]
    messages={"pending":"Recorded for review.","approved":"Approved by Staff.","rejected":"Rejected by Staff.",
              "conflict":"No new submission confirmed. The reference does not match the original application.",
              "unavailable":"No new submission confirmed. The Staff provider reports the request unavailable."}
    if state not in messages:return None
    panel=result["submission"]=="panel-apply"
    limit="Approval is not a scheduled panel." if panel else "Approval is not a payment or booth confirmation."
    return ('<section aria-label="Application receipt"><h2>'+("Panel" if panel else "Vendor")+' application receipt</h2>'
            '<p>Application reference: <code>'+escape(result["application"])+'</code></p><p>Owning state: <strong>'+escape(state)+'</strong>. '+messages[state]+'</p><p>'+limit+'</p></section>')


def application_field(command,name):
    ident=command+"-"+name
    label={"application":"Application reference (save for retry)","pool":"Known booth pool reference","minutes":"Duration (minutes)","booths":"Booths requested"}.get(name,name.title())
    head='<label for="'+ident+'">'+escape(label)+'</label>'
    attrs=' required id="'+ident+'" name="'+name+'"'
    if name=="application":return head+'<input'+attrs+' value="'+new_id()+'" maxlength="36" autocomplete="off" spellcheck="false">'
    if name=="pool":return head+'<input'+attrs+' maxlength="36" autocomplete="off" spellcheck="false">'
    if name=="kind":return head+'<select'+attrs+'><option value="artist">Artist</option><option value="dealer">Dealer</option></select>'
    if name in ("minutes","booths"):
        lo,hi=(15,180) if name=="minutes" else (1,10)
        return head+'<input'+attrs+' type="number" min="'+str(lo)+'" max="'+str(hi)+'" step="1">'
    if name=="description":return head+'<textarea'+attrs+' maxlength="500"></textarea>'
    return head+'<input'+attrs+' maxlength="100">'


def refund_receipt(result):
    if type(result) is not dict or set(result)!={"refund_request","payment","amount_minor","delivery","state"}:return None
    # The integration adapter supplies exact validated reference and typed
    # owning envelope. The displayed amount is submitted, not paid/refunded.
    state=result["state"];delivery=result["delivery"]
    if delivery=="responded":
        if state in ("conflict","unavailable"):
            message="No new refund request confirmed. Check the exact retained reference."
        elif state=="requested":message="Recorded for separate two-party review."
        elif state=="approved":message="Recorded state, not authorization to execute; the owning provider rechecks approval."
        elif state=="submitted":message="Settlement is not yet confirmed."
        elif state=="settled":message="Owning synthetic refund request is recorded as settled."
        else:return None
        status='Owning state: <strong>'+escape(state)+'</strong>. '+message
    elif delivery in ("pending","unknown","rejected","conflict") and state is None:
        status="No owning refund state confirmed. Transport delivery: "+escape(delivery)+"."
    else:return None
    return ('<section aria-label="Synthetic refund request receipt"><h2>Synthetic refund request receipt</h2>'
            '<p>Request reference: <code>'+escape(result["refund_request"])+'</code></p>'
            '<p>Payment reference: <code>'+escape(result["payment"])+'</code></p>'
            '<p>Submitted amount: '+money(result["amount_minor"])+'</p><p>'+status+'</p>'
            '<p>Recorded state, not authorization for a new refund or approval. Retain the exact details for recovery.</p></section>')


def refund_field(name,result):
    ident="desk-refund-request-"+name
    label={"request_id":"Request reference (save for retry)","payment_id":"Exact payment reference","amount_minor":"Requested amount (USD cents)"}[name]
    head='<label for="'+ident+'">'+label+'</label>'
    attrs=' required id="'+ident+'" name="'+name+'"'
    if name=="amount_minor":
        value=str(result["amount_minor"]) if result is not None else ""
        return head+'<input'+attrs+' type="number" min="1" max="999999999999999" step="1" value="'+escape(value,quote=True)+'">'
    value=(result["refund_request" if name=="request_id" else "payment"] if result is not None else new_id() if name=="request_id" else "")
    return head+'<input'+attrs+' maxlength="36" autocomplete="off" spellcheck="false" value="'+escape(value,quote=True)+'">'


def console_page(session,context,section=None,result=None,desk_result=None,program_view=None,program_now=0,shift_view=None,directory_read=False):
    hints=set(context["scope_hints"])
    nav="<nav aria-label=\"Staff console\"><ul>"+''.join('<li><a href="/staff/console/'+s+'">'+escape(s.title())+"</a></li>" for s in SECTIONS if _allowed(s,hints))+"</ul></nav>"
    content='<p>Event: '+escape(context["event_label"])+' · Role: '+escape(context["role"])+'</p>'+nav
    if section is not None:
        if section not in SECTIONS or not _allowed(section,hints):raise ValueError("SECTION_DENIED")
        refund_view=refund_receipt(result) if section=="desk" else None
        if section=="desk":content+=desk_panel(session,context,desk_result)
        if section=="shifts":content+=shift_panel(session,context,shift_view,program_now)
        if section in ("program","vendors") and session.program is not None and session.program.actor==context["actor_id"] and context["staff_mfa"] is True:content+=program_panel(session,section,program_view,program_now)
        if section=="personnel" and directory_read:
            if "staff.membership.read" not in hints:raise ValueError("SECTION_DENIED")
            content+=personnel_directory(result)
        elif result is not None:
            typed=shift_outcome(result) if section=="shifts" else application_outcome(result) if section=="applications" else refund_view
            content+=typed if typed is not None else '<section aria-label="Authoritative result">'+safe_value(result)+'</section>'
        if section=="applications":
            content+='<p>Save the application reference and exact details before submitting. Reuse the same reference and unchanged details to reconcile a lost response; do not submit again with a new reference. This is scoped Staff test intake only. Vendor application approval is not a payment or booth confirmation.</p>'
        if section=="desk" and "reg.refund.request" in hints:
            content+='<p>Save the request reference, exact payment reference and amount before submitting. If a response is lost, reuse those same details; do not create a replacement refund request blindly. All refunds are synthetic TEST only and require owning-provider approval.</p>'
        for command,permission,fields,label in FORMS[section]:
            if permission and permission not in hints:continue
            content+='<form method="post" action="/staff/console/'+section+'">'+hidden("csrf",session.csrf)+hidden("command",command)
            for name in fields:
                if command=="desk-refund-request":
                    content+=refund_field(name,result if refund_view is not None else None)
                    continue
                if section=="applications":
                    content+=application_field(command,name)
                    continue
                ident=command+"-"+name
                content+='<label for="'+ident+'">'+escape(name.replace("_"," ").title())+'</label>'
                if name in BOOL:content+='<select id="'+ident+'" name="'+name+'"><option value="true">Approve</option><option value="false">Reject</option></select>'
                else:content+='<input required id="'+ident+'" name="'+name+'" maxlength="4096"'+(' type="number" min="0"' if name in NUMERIC else '')+'>'
            content+='<button type="submit" class="button">'+escape(label)+'</button></form>'
    if hints & {"website.content.edit","website.content.publish"}:content+='<p><a href="/staff/editorial">Editorial and media</a></p>'
    content+='<p><a href="/staff/operations">Operational dashboard</a></p><form method="post" action="/staff/logout">'+hidden("csrf",session.csrf)+'<button class="button" type="submit">Sign out</button></form>'
    return layout("/staff","Staff console" if section is None else section.title(),content,realm="staff",status="Test-only scoped backend controls")
