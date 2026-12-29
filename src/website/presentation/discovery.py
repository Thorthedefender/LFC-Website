"""Bounded public-only discovery index, no private data or persistent search log."""
from html import escape
from unicodedata import normalize
from xml.sax.saxutils import escape as xml_escape
from .pages import layout
from ..editorial.store import verify_schema

STATIC=[
    ("/","Louisiana Furry Convention","Unified convention website."),
    ("/about","About LFC","Organization information, event guidance."),
    ("/schedule","Event schedule","Approved event program."),
    ("/registration","Tickets","Current registration availability."),
    ("/news","News and announcements","Published editorial notices."),
    ("/vendors","Dealers and artists","Approved public vendor listings."),
    ("/panels","Panels and events","Approved public program."),
]


def records(store,staff_public):
    """Fetch authoritative published event before indexing event content."""
    result=list(STATIC)
    unavailable=False
    if staff_public is not None:
        for index,scope in enumerate(staff_public.scopes):
            try:program=staff_public.projection(scope)
            except Exception:unavailable=True;continue
            # Existing generic schedule/vendor routes resolve only the first
            # configured event. Secondary editorial pages have scoped routes,
            # but do not advertise secondary listings under the wrong event.
            if index == 0:
                for row in program["items"]:
                    result.append(("/schedule",row["title"],row["summary"]))
                try:
                    vendors=staff_public.projection(scope,"vendors")
                    for row in vendors["vendors"]:result.append(("/vendors",row["name"],row["kind"]))
                except Exception:unavailable=True
            else:
                unavailable=True
            if store is not None and verify_schema(store):
                rows=store.connection.execute("SELECT p.slug,r.title,r.body FROM editorial_pages p JOIN editorial_revisions r "
                    "ON p.id=r.page_id AND p.published_revision=r.revision AND p.org_id=r.org_id AND p.event_id=r.event_id "
                    "WHERE p.org_id=? AND p.event_id=? ORDER BY p.slug LIMIT 501",(scope.org_id,scope.event_id)).fetchall()
                if len(rows)>500:unavailable=True
                for slug,title,body in rows[:500]:
                    result.append((f"/events/{scope.org_id}/{scope.event_id}/pages/{slug}",title,body))
    return result[:2000],unavailable or len(result)>2000


def search_page(query,entries,partial):
    if type(query) is not str or len(query)>100 or any(ord(c)<32 for c in query):raise ValueError("INVALID_SEARCH")
    q=normalize("NFC",query).casefold().split()
    form='<form method="get" action="/search"><label for="query">Search public content</label><input id="query" name="q" maxlength="100" value="'+escape(query,quote=True)+'"><button class="button" type="submit">Search</button></form>'
    if q:form+='<p><a href="/search">Clear search</a></p>'
    items=[]
    matches=0
    if q:
        for path,title,body in entries:
            text=normalize("NFC",title+" "+body).casefold()
            if all(term in text for term in q):
                matches+=1
                if len(items)>=50:continue
                snippet=body[:180]
                items.append('<article><h2><a href="'+escape(path,quote=True)+'">'+escape(title)+'</a></h2><p>'+escape(snippet)+('</p>' if len(body)<=180 else '…</p>')+'</article>')
    count=""
    if matches:
        noun="result" if matches==1 else "results"
        message=(f"Showing all {matches} matching indexed {noun}." if len(items)==matches
                 else f"Showing {len(items)} of {matches} matching indexed results.")
        count='<p role="status">'+message+'</p>'
    contents=form+count+'<section aria-label="Public search results">'+(''.join(items) if items else '<p>'+("No matching indexed published content." if q else "Enter a public search term.")+'</p>')+'</section>'
    return layout("/search","Public search",contents,status="Some public content unavailable or omitted." if partial else "Public content only")



def sitemap(origin,entries):
    paths=sorted({row[0] for row in entries if row[0].startswith("/") and not row[0].startswith(("/staff","/attendee")) and "?" not in row[0]})
    return ('<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+
            ''.join("<url><loc>"+xml_escape(origin+path)+"</loc></url>" for path in paths)+"</urlset>").encode()
