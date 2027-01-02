"""Server-rendered public navigation and denied account shells."""
from html import escape

PUBLIC_ROUTES = {"/": "Home", "/schedule": "Schedule", "/about": "About LFC", "/registration": "Tickets", "/news": "News", "/vendors": "Vendors", "/panels": "Panels", "/search": "Search"}


def layout(path, title, content, *, realm="public", status=None, training_only=False, training_staff=False, event_root=None):
    if realm not in ("public","staff","attendee"):
        raise ValueError("Invalid realm")
    routes=PUBLIC_ROUTES
    if event_root is not None:
        # Scope the public listings, but do not imply that the existing
        # primary registration/news routes follow a secondary convention.
        routes={(event_root+route if route in ("/schedule","/vendors","/panels") else route):
                ("Primary convention "+label.lower() if route in ("/registration","/news") else label)
                for route,label in PUBLIC_ROUTES.items()}
    links="".join('<li><a href="'+escape(route,quote=True)+'"'+(' aria-current="page"' if path==route else '')+'>'+escape(label)+'</a></li>'
                  for route,label in routes.items()) if realm=="public" else '<li><a href="/">Public home</a></li>'
    if training_only:
        links="".join('<li><a href="'+route+'"'+(' aria-current="page"' if path==route else '')+'>'+label+'</a></li>'
                      for route,label in (("/", "Training home"),("/registration","Free tickets"),("/attendee","Attendee account" if training_staff else "My account"))+((("/staff","Staff account"),) if training_staff else ()))
    account_nav="" if training_only else '<nav class="account-links" aria-label="Account access"><a href="/attendee">Attendee access</a><a href="/staff">Staff access</a></nav>'
    mode="training" if training_only else "standard"
    nav=f'<nav aria-label="Primary" id="primary-navigation"><ul>{links}</ul></nav>'
    alert="" if status is None else '<p class="notice" role="status">'+escape(status)+'</p>'
    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)} | Louisiana Furry Convention</title>
<meta name="description" content="{escape(title,quote=True)} — Louisiana Furry Convention development preview">
<link rel="stylesheet" href="/assets/theme.css"><script type="module" src="/assets/navigation.mjs"></script></head>
<body data-realm="{realm}" data-mode="{mode}">
<a class="skip" href="#main">Skip to content</a>
<header class="site-header"><div class="brand"><a href="/">LFC</a><span>Louisiana Furry Convention</span></div>{nav}
{account_nav}</header>
<main id="main" tabindex="-1"><div class="page"><p class="eyebrow">Development preview</p>
<h1>{escape(title)}</h1>{alert}{content}</div></main>
<footer><p>Louisiana Furry Convention, LLC · Development preview. Event details and branding pending owner acceptance.</p></footer>
</body></html>""".encode()


def public_page(path):
    if path=="/":
        return layout(path,"Louisiana Furry Convention",'''
<section class="hero"><p class="lead">A single home for convention information, attendee registration and staff operations.</p>
<p>This is a development preview. Event dates, venue details and ticket sales will appear after authorized publication.</p>
<a class="button" href="/schedule">View the schedule</a> <a href="/about">About LFC</a></section>
<section aria-labelledby="explore"><h2 id="explore">Explore LFC</h2>
<div class="cards"><article><h3>Attendees</h3><p>Registration and account services will be connected to the Registration system.</p><a href="/attendee">Attendee access</a></article>
<article><h3>Staff</h3><p>Authorized operations use the same website, with separate protected staff access.</p><a href="/staff">Staff access</a></article></div></section>''')
    if path=="/schedule":
        return layout(path,"Event schedule",'<p>No approved public schedule is connected yet. Published rooms and times will come from Staff-System.</p>',
                      status="Schedule unavailable")
    return None


def restricted_page(path):
    realm="staff" if path=="/staff" or path.startswith("/staff/") else "attendee"
    title="Staff workspace" if realm=="staff" else "Attendee account"
    return layout(path,title,'<p>Sign-in has not been enabled for this development preview. No private records or operations are available.</p><p><a href="/">Return to the public home</a></p>',
                  realm=realm,status="Authentication unavailable")


def editorial_page(path,value):
    # Treat all editorial text as text, never enable arbitrary markup.
    paragraphs="".join("<p>"+escape(line)+"</p>" for line in value["body"].splitlines() if line.strip())
    return layout(path,value["title"],"<article>"+paragraphs+"</article>")
