"""Safe render of exact provider projections, not operational authority."""
from html import escape
from urllib.parse import urlencode
from zoneinfo import ZoneInfo
from lfc_foundation.values import parse_timestamp
from .pages import layout
from .workboard import panel
from .internal_notices import panel as notice_panel

ZONES={"UTC","America/Chicago"}


def schedule_page(view,room="",zone="America/Chicago"):
    if zone not in ZONES or type(room) is not str or len(room)>100:raise ValueError("INVALID_FILTER")
    rooms=sorted({item["room"] for item in view["items"]})
    if room and room not in rooms:raise ValueError("INVALID_ROOM")
    def stamp(v):return parse_timestamp(v).astimezone(ZoneInfo(zone)).strftime("%Y-%m-%d %H:%M %Z")
    filter_links=['<li><a href="/schedule?'+escape(urlencode({"zone":zone}),quote=True)+'">All rooms</a></li>']
    for r in rooms:filter_links.append('<li><a href="/schedule?'+escape(urlencode({"room":r,"zone":zone}),quote=True)+'">'+escape(r)+'</a></li>')
    zone_links=" ".join('<a href="/schedule?'+escape(urlencode({"room":room,"zone":z}),quote=True)+'">'+escape(z)+'</a>' for z in sorted(ZONES))
    rows=[]
    for item in view["items"]:
        if room and item["room"]!=room:continue
        rows.append('<article><h2>'+escape(item["title"])+'</h2><p>'+escape(item["summary"])+'</p><p><strong>Room:</strong> '+escape(item["room"])+'</p><p>'+escape(stamp(item["starts_at"]))+' to '+escape(stamp(item["ends_at"]))+'</p></article>')
    contents='<p>'+escape(view["event_label"])+'</p><p>'+escape(stamp(view["starts_at"]))+' to '+escape(stamp(view["ends_at"]))+'</p><p>Times shown in '+escape(zone)+'. '+zone_links+'</p><nav aria-label="Filter by room"><ul>'+''.join(filter_links)+'</ul></nav>'
    contents+='<section aria-label="Published schedule" class="cards">'+(''.join(rows) if rows else '<p>No published sessions currently available.</p>')+'</section>'
    return layout("/schedule","Event schedule",contents,status="Current Staff-System publication")


def staff_dashboard(view,session=None,context=None,now=0,notice=None):
    def list_items(items,render,empty):
        return '<ul>'+''.join('<li>'+render(row)+'</li>' for row in items)+'</ul>' if items else '<p>'+empty+'</p>'
    tasks=list_items(view["tasks"],lambda r:escape(r["title"])+" — "+escape(r["state"]),"No accessible tasks.")
    announcements=list_items(view["announcements"],lambda r:"<strong>"+escape(r["title"])+"</strong>: "+escape(r["body"]),"No current announcements.")
    inventory=list_items(view["inventory"],lambda r:escape(r["name"])+f' ({r["available"]} of {r["total"]} available)',"No inventory available to this role.")
    msg="Some results omitted by provider's bounded response." if view["truncated"] else "Current authorized operational projection."
    return layout("/staff/operations","Staff operations",'<p><a href="/staff/operations">Refresh current operations</a> · <a href="/staff/console">Staff console</a></p><section><h2>Tasks</h2>'+tasks+
                  '</section>'+panel(view,session,context,now)+'<section><h2>Announcements</h2>'+announcements+'</section>'+notice_panel(view,session,context,now)+'<section><h2>Inventory</h2>'+inventory+'</section>',realm="staff",status=notice or msg)
