"""Native public editorial content projection, current published event only."""
from datetime import datetime,timezone
from lfc_foundation.values import format_timestamp,encode_canonical
from ..editorial.store import verify_schema
from ..media.service import public_gallery

SECTIONS={"event-home","venue-travel","faq","policies","support","contact"}


def content(store,scope):
    if not verify_schema(store):raise ValueError("CONTENT_NOT_READY")
    rows=store.connection.execute(
        "SELECT p.slug,r.title,r.body FROM editorial_pages p JOIN editorial_revisions r ON p.id=r.page_id AND p.published_revision=r.revision "
        "AND p.org_id=r.org_id AND p.event_id=r.event_id WHERE p.org_id=? AND p.event_id=? ORDER BY p.slug LIMIT 101",
        (scope.org_id,scope.event_id)).fetchall()
    pages=[];truncated=len(rows)>100
    # Leave room for bounded per-page text, media metadata and framing in mobile clients.
    budget=150000;used=0
    for slug,title,body in rows[:100]:
        if slug in SECTIONS or slug.startswith(("news-","notice-","emergency-")):
            page={"slug":slug,"title":title,"body":body}
            n=len(encode_canonical(page))
            if used+n>budget:
                truncated=True;continue
            pages.append(page);used+=n
    media=[{"asset_id":r["id"],"title":r["title"],"alt_text":r["alt_text"],"attribution":r["attribution"],
            "path":f"/events/{scope.org_id}/{scope.event_id}/media/{r['id']}.png"} for r in public_gallery(store,scope)]
    return {"org_id":scope.org_id,"event_id":scope.event_id,"as_of":format_timestamp(datetime.now(timezone.utc).replace(microsecond=0)),
            "pages":pages,"media":media,"truncated":truncated}
