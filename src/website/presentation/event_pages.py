"""Editorial event information, no independent Staff/Reg operational facts."""
from html import escape
from .pages import layout
from ..editorial.service import public_view

SECTIONS = {
    "event-home":"Event overview",
    "venue-travel":"Venue, hotels and travel",
    "faq":"Frequently asked questions",
    "policies":"Convention policies",
    "support":"Attendee support",
    "contact":"Contact information",
}


def event_path(scope,section=None):
    root=f"/events/{scope.org_id}/{scope.event_id}"
    return root if section is None else f"{root}/info/{section}"


def event_page(store,scope,section="event-home"):
    if section not in SECTIONS:return None
    landing=public_view(store,scope,"event-home")
    if landing is None:return None
    value=landing if section=="event-home" else public_view(store,scope,section)
    if value is None:return None
    available=[]
    for slug,label in SECTIONS.items():
        if slug=="event-home" or public_view(store,scope,slug) is not None:
            href=event_path(scope,None if slug=="event-home" else slug)
            available.append('<li><a href="'+escape(href,quote=True)+'"'+(' aria-current="page"' if slug==section else '')+'>'+escape(label)+'</a></li>')
    nav='<nav aria-label="Event information" class="event-nav"><ul>'+''.join(available)+'</ul></nav>'
    content='<article>'+''.join("<p>"+escape(line)+"</p>" for line in value["body"].splitlines() if line.strip())+'</article>'
    notices='<p class="notice">Event information is editorial. The official schedule and ticket availability are provided by the owning services when connected.</p>'
    return layout(event_path(scope),value["title"],nav+content+notices,event_root=event_path(scope))


def organization_page():
    return layout("/about","About Louisiana Furry Convention",
        '<section><h2>Our organization</h2><p>Louisiana Furry Convention, LLC operates this unified convention website.</p>'
        '<p>Approved event information, venue and travel guidance, frequently asked questions, policies, support and contact details will be published for individual conventions.</p>'
        '<p>Event-specific material is provided through reviewed editorial pages, not guessed dates, prices or venue information.</p>'
        '<p><a href="/schedule">Convention schedule</a></p></section>')
