"""Typed staff-only program/vendor presentation, choices from owning view."""
from html import escape
from .registration import hidden,money
from ..integration.program_workspace import ACTIONS,Program,choices,names

def _form(session,section,command,body,label):
    return '<form method="post" action="/staff/console/'+section+'">'+hidden("csrf",session.csrf)+hidden("command",command)+body+'<button type="submit" class="button">'+escape(label)+'</button></form>'

def _choice(action,key,options):
    ident=action+"-"+key
    return '<label for="'+ident+'">'+escape(key.replace("_"," ").title())+'</label><select required id="'+ident+'" name="'+key+'">'+''.join('<option value="'+escape(value,quote=True)+'">'+escape(label+" ["+value+"]")+'</option>' for value,label in options)+'</select>'

def panel(session,section,view,now):
    state=session.program
    body='<section aria-label="Owning management projection"><h2>'+("Program and rooms" if section=="program" else "Vendor applications")+'</h2>'
    if view is None:return body+'<p>Refresh this workspace to load the current authorized owning projection.</p></section>'
    if view.truncated:body+='<p role="status">Limited provider projection; additional rows exist. Existing target mutations disabled until a complete projection is available.</p>'
    if type(view) is Program:
        body+='<h3>Rooms</h3><ul>'+''.join('<li>'+escape(r.name)+' · capacity '+str(r.capacity)+'</li>' for r in view.rooms)+'</ul>'
        body+='<h3>Panel applications</h3><ul>'+''.join('<li>'+escape(p.title)+' · '+escape(p.state)+' · '+str(p.minutes)+' minutes</li>' for p in view.panels)+'</ul>'
        body+='<h3>Schedule (UTC)</h3><ul>'+''.join('<li>'+escape(names(view,i)[0])+' · '+escape(names(view,i)[1])+' · '+escape(i.state)+' · revision '+str(i.revision)+'<br>'+escape(i.starts)+' to '+escape(i.ends)+'</li>' for i in view.items)+'</ul>'
    else:
        body+='<ul>'
        for r in view.applications:
            body+='<li>'+escape(r.name)+' · '+escape(r.kind)+'<br>Review: '+escape(r.review)+' · Allocation: '+escape(r.allocation or "not allocated")
            if r.fee is not None:body+='<br>Allocated fee: '+money(r.fee)+' (not payment settlement)'
            body+='</li>'
        body+='</ul>'
    body+='</section>'
    if state is None:return body
    with state.lock:
        review=state.active(now);previous=state.review if state.sent else None
    if review is not None:
        if review.section!=section:return body+'<p>An exact review is open in the '+escape(review.section)+' workspace. Cancel or confirm there before a different review.</p>'
        body+='<section aria-label="Exact management review"><h2>Review exact '+escape(ACTIONS[review.action][2].lower())+'</h2><p>Owning provider will recheck the selected targets, scope and state. This review expires after 30 seconds; no mutation sent yet.</p><dl>'+''.join('<dt>'+escape(k)+'</dt><dd>'+escape(v)+'</dd>' for k,v in review.labels)+'</dl><p>Review reference: <code>'+escape(review.reference)+'</code></p>'
        exact=hidden("reference",review.reference)
        return body+_form(session,section,"program-confirm",exact,"Confirm exact operation")+_form(session,section,"program-cancel-review",exact,"Cancel unsent review")+'</section>'
    if previous is not None and previous.section==section:
        body+='<p role="status">An exact operation was attempted. Check the current owning state before creating another. Review reference: <code>'+escape(previous.reference)+'</code>.</p>'
    if view.truncated:return body
    for action,(target,fields,label) in ACTIONS.items():
        if target!=section or action=="vendor-verify" and session.reg_token is None:continue
        form=hidden("action",action);usable=True
        for key in fields:
            ident=action+"-"+key
            if key=="approve":form+='<label for="'+ident+'">Decision</label><select id="'+ident+'" name="approve"><option value="true">Approve</option><option value="false">Reject</option></select>'
            elif key in ("starts","ends"):
                form+='<label for="'+ident+'">'+escape(key.title())+' UTC (YYYY-MM-DDTHH:MM:SS.mmmZ)</label><input required id="'+ident+'" name="'+key+'" maxlength="24">'
            else:
                options=choices(view,action,key)
                if not options:usable=False;break
                form+=_choice(action,key,options)
        if usable:body+=_form(session,section,"program-review",form,"Review "+label[0].lower()+label[1:])
    return body
