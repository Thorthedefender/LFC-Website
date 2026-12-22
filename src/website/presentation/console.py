"""Staff-only semantic console controls; no client-side authority."""
from html import escape
from .pages import layout
from .registration import hidden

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
           ("shift-assign","staff.shift.manage",("shift","member"),"Assign shift"),
           ("shift-apply","staff.shift.read",("shift",),"Apply for shift"),
           ("shift-review","staff.shift.manage",("request_id","approve"),"Review shift request")],
 "program":[("room-create","staff.program.manage",("room_id","name","capacity"),"Create room"),
            ("panel-review","staff.program.manage",("application","approve"),"Review panel"),
            ("panel-schedule","staff.program.manage",("item_id","application","room","starts","ends"),"Schedule approved panel"),
            ("panel-publish","staff.program.manage",("item_id","revision"),"Publish panel"),
            ("panel-cancel","staff.program.manage",("item_id","revision"),"Cancel panel")],
 "vendors":[("vendor-pool","staff.vendor.manage",("pool","name","capacity","fee"),"Create booth pool"),
            ("vendor-review","staff.vendor.manage",("application","approve"),"Review vendor"),
            ("vendor-publish","staff.vendor.manage",("application",),"Publish approved free vendor"),
            ("vendor-cancel","staff.vendor.manage",("application",),"Cancel allocation"),
            ("vendor-verify","staff.vendor.manage",("application",),"Verify test fee settlement")],
 "safety":[("incident-report","",("incident","severity","summary","detail"),"Submit restricted synthetic report"),
           ("incident-read","staff.incident.read",("incident",),"Read restricted report"),
           ("incident-transition","staff.incident.manage",("incident","revision","target"),"Change incident state")],
 "finance":[],
 "privacy":[("desk-privacy-review","reg.registration.manage",("request_id","decision"),"Record non-destructive privacy review")],
 "desk":[("desk-lookup","reg.attendee.lookup",("attendee_id",),"Lookup attendee"),
         ("desk-adjust","reg.registration.manage",("attendee_id","display_name","expected_revision"),"Adjust registration display name"),
         ("desk-checkin","reg.badge.checkin",("scan_id","credential"),"Check in signed test badge"),
         ("desk-reissue","reg.badge.reprint",("badge_id","request_id"),"Reissue test badge"),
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


def console_page(session,context,section=None,result=None):
    hints=set(context["scope_hints"])
    nav="<nav aria-label=\"Staff console\"><ul>"+''.join('<li><a href="/staff/console/'+s+'">'+escape(s.title())+"</a></li>" for s in SECTIONS if _allowed(s,hints))+"</ul></nav>"
    content='<p>Event: '+escape(context["event_label"])+' · Role: '+escape(context["role"])+'</p>'+nav
    if section is not None:
        if section not in SECTIONS or not _allowed(section,hints):raise ValueError("SECTION_DENIED")
        if result is not None:content+='<section aria-label="Authoritative result">'+safe_value(result)+'</section>'
        for command,permission,fields,label in FORMS[section]:
            if permission and permission not in hints:continue
            content+='<form method="post" action="/staff/console/'+section+'">'+hidden("csrf",session.csrf)+hidden("command",command)
            for name in fields:
                ident=command+"-"+name
                content+='<label for="'+ident+'">'+escape(name.replace("_"," ").title())+'</label>'
                if name in BOOL:content+='<select id="'+ident+'" name="'+name+'"><option value="true">Approve</option><option value="false">Reject</option></select>'
                else:content+='<input required id="'+ident+'" name="'+name+'" maxlength="4096"'+(' type="number" min="0"' if name in NUMERIC else '')+'>'
            content+='<button type="submit" class="button">'+escape(label)+'</button></form>'
    if hints & {"website.content.edit","website.content.publish"}:content+='<p><a href="/staff/editorial">Editorial and media</a></p>'
    content+='<p><a href="/staff/operations">Operational dashboard</a></p><form method="post" action="/staff/logout">'+hidden("csrf",session.csrf)+'<button class="button" type="submit">Sign out</button></form>'
    return layout("/staff","Staff console" if section is None else section.title(),content,realm="staff",status="Test-only scoped backend controls")
