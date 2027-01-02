"""Typed staff-only program/vendor presentation, choices from owning view."""
from html import escape
from itertools import groupby
from .registration import hidden,money
from ..integration.program_workspace import ACTIONS,Program,choices,matches_review

def _form(session,section,command,body,label):
    return '<form method="post" action="/staff/console/'+section+'">'+hidden("csrf",session.csrf)+hidden("command",command)+body+'<button type="submit" class="button">'+escape(label)+'</button></form>'

def _choice(action,key,options):
    ident=action+"-"+key
    return '<label for="'+ident+'">'+escape(key.replace("_"," ").title())+'</label><select required id="'+ident+'" name="'+key+'">'+''.join('<option value="'+escape(value,quote=True)+'">'+escape(label+" ["+value+"]")+'</option>' for value,label in options)+'</select>'

def panel(session,section,view,now):
    state=session.program
    body='<section aria-label="Owning management projection"><h2>'+("Program and rooms" if section=="program" else "Vendor applications")+'</h2>'
    if view is None:body+='<p>Refresh this workspace to load the current authorized owning projection.</p>'
    if view is not None and view.truncated:body+='<p role="status">Limited provider projection; additional rows exist. Existing target mutations disabled until a complete projection is available.</p>'
    if type(view) is Program:
        # Display only: preserve the owning view and all existing action choices.
        room_names={r.id:r.name for r in view.rooms}
        application_names={p.id:p.title for p in view.panels}
        body+='<h3>Rooms</h3><p>Rooms shown: '+str(len(view.rooms))+'</p>'
        if view.rooms:
            body+='<ul>'+''.join('<li>'+escape(r.name)+' · capacity '+str(r.capacity)+'<br>room reference: '+escape(r.id)+'</li>' for r in view.rooms)+'</ul>'
        else:body+='<p>No rooms in this projection.</p>'
        body+='<h3>Panel applications</h3><p>Applications shown: '+str(len(view.panels))+'</p>'
        if view.panels:
            body+='<ul>'+''.join('<li>'+escape(p.title)+' · '+escape(p.state)+' · '+str(p.minutes)+' minutes<br>application reference: '+escape(p.id)+'</li>' for p in view.panels)+'</ul>'
        else:body+='<p>No panel applications in this projection.</p>'
        # Canonical UTC timestamps have fixed precision; the identity breaks ties.
        ordered=sorted(view.items,key=lambda i:(i.starts,i.id))
        body+='<h3>Schedule (UTC)</h3><p>Schedule items shown: '+str(len(ordered))+'</p>'
        if not ordered:body+='<p>No schedule items in this projection.</p>'
        for day,rows in groupby(ordered,key=lambda i:i.starts[:10]):
            items=tuple(rows)
            body+='<h4>'+escape(day)+' UTC ('+str(len(items))+' shown)</h4><ul>'
            for item in items:
                body+='<li>'+escape(application_names.get(item.application,"Application label unavailable"))+' · '+escape(room_names.get(item.room,"Room label unavailable"))+' · '+escape(item.state)+' · revision '+str(item.revision)+'<br>'+escape(item.starts)+' to '+escape(item.ends)+'<br>item reference: '+escape(item.id)+' · application reference: '+escape(item.application)+' · room reference: '+escape(item.room)+'</li>'
            body+='</ul>'
    elif view is not None:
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
        if matches_review(view,review):body+=_form(session,section,"program-confirm",exact,"Confirm exact operation")
        else:body+='<p>Current reviewed targets changed or are unavailable. Confirmation disabled; cancel this unsent review and refresh.</p>'
        return body+_form(session,section,"program-cancel-review",exact,"Cancel unsent review")+'</section>'
    if previous is not None and previous.section==section:
        body+='<p role="status">An exact operation was attempted. Check the current owning state before creating another. Review reference: <code>'+escape(previous.reference)+'</code>.</p>'
    if view is None or view.truncated:return body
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
