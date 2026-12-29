"""Public approved editorial notices; private Staff announcements remain separate."""
from html import escape
from .pages import layout
from ..editorial.store import verify_schema

KINDS={"news":"News","notice":"Announcements","emergency":"Emergency notices"}


def notices(store,scope):
    if not verify_schema(store):raise ValueError("EDITORIAL_UNAVAILABLE")
    rows=store.connection.execute(
        "SELECT p.slug,r.title FROM editorial_pages p JOIN editorial_revisions r ON r.page_id=p.id AND r.revision=p.published_revision "
        "AND r.org_id=p.org_id AND r.event_id=p.event_id WHERE p.org_id=? AND p.event_id=? "
        "AND (p.slug LIKE 'news-%' OR p.slug LIKE 'notice-%' OR p.slug LIKE 'emergency-%') "
        "ORDER BY CASE WHEN p.slug LIKE 'emergency-%' THEN 0 WHEN p.slug LIKE 'notice-%' THEN 1 ELSE 2 END,r.created_at DESC,p.id LIMIT 101",
        (scope.org_id,scope.event_id)).fetchall()
    groups={kind:[] for kind in KINDS}
    for slug,title in rows[:100]:
        kind=slug.partition("-")[0]
        if kind in groups:groups[kind].append((slug,title))
    return groups,len(rows)>100


def news_page(store,scope):
    groups,truncated=notices(store,scope)
    contents=""
    for kind in ("emergency","notice","news"):
        label=KINDS[kind]
        items=groups[kind]
        if not items:continue
        links="".join('<li><a href="/events/'+scope.org_id+'/'+scope.event_id+'/pages/'+escape(slug,quote=True)+'">'+escape(title)+'</a></li>' for slug,title in items)
        contents+='<section'+(' class="notice" aria-label="Approved emergency notices"' if kind=="emergency" else '')+'><h2>'+label+'</h2><ul>'+links+'</ul></section>'
    if not contents:contents="<p>No approved published announcements currently available.</p>"
    contents+='<p>These are Website-published notices for the configured event; internal staff and safety reports are not public.</p>'
    contents+='<p><a href="/attendee">Manage optional updates preferences in your attendee account</a>. This test site sends no notifications.</p>'
    return layout("/news","News and announcements",contents,status="Some results omitted." if truncated else "Current editorial publication")
