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
    local_zone=ZoneInfo(zone)
    def stamp(v):
        return parse_timestamp(v).astimezone(local_zone).strftime("%Y-%m-%d %H:%M %Z")
    def time_element(v):
        return '<time datetime="'+escape(v,quote=True)+'">'+escape(stamp(v))+'</time>'
    def current(selected):
        return ' aria-current="true"' if selected else ''
    filter_links=['<li><a href="/schedule?'+escape(urlencode({"zone":zone}),quote=True)+'"'+current(not room)+'>All rooms</a></li>']
    for r in rooms:
        filter_links.append('<li><a href="/schedule?'+escape(urlencode({"room":r,"zone":zone}),quote=True)+'"'+current(r==room)+'>'+escape(r)+'</a></li>')
    zone_links=" ".join('<a href="/schedule?'+escape(urlencode({"room":room,"zone":z}),quote=True)+'"'+current(z==zone)+'>'+escape(z)+'</a>' for z in sorted(ZONES))
    # Group using the chosen display zone; sort by absolute time so repeated
    # local clock hours and sessions crossing midnight are not misordered.
    visible=sorted((item for item in view["items"] if not room or item["room"]==room),
                   key=lambda item:(parse_timestamp(item["starts_at"]),item["room"],item["title"]))
    days={}
    for item in visible:
        day=parse_timestamp(item["starts_at"]).astimezone(local_zone).date().isoformat()
        days.setdefault(day,[]).append(item)
    contents='<p>'+escape(view["event_label"])+'</p><p>'+time_element(view["starts_at"])+' to '+time_element(view["ends_at"])+'</p><p>Times shown in '+escape(zone)+'. '+zone_links+'</p><nav aria-label="Filter by room"><ul>'+''.join(filter_links)+'</ul></nav>'
    contents+='<p>Sessions shown: '+str(len(visible))+'</p>'
    if days:
        contents+='<nav aria-label="Day navigation"><ul>'+''.join('<li><a href="#day-'+day+'">'+day+'</a></li>' for day in days)+'</ul></nav>'
    contents+='<section aria-label="Published schedule">'
    for day,items in days.items():
        contents+='<section aria-labelledby="day-'+day+'"><h2 id="day-'+day+'">'+day+'</h2><div class="cards">'
        for item in items:
            contents+='<article><h3>'+escape(item["title"])+'</h3><p>'+escape(item["summary"])+'</p><p><strong>Room:</strong> '+escape(item["room"])+'</p><p>'+time_element(item["starts_at"])+' to '+time_element(item["ends_at"])+'</p></article>'
        contents+='</div></section>'
    if not days:contents+='<p>No published sessions currently available.</p>'
    contents+='</section>'
    return layout("/schedule","Event schedule",contents,status="Current Staff-System publication")


def staff_dashboard(view,session=None,context=None,now=0,notice=None):
    def list_items(items,render,empty):
        return '<ul>'+''.join('<li>'+render(row)+'</li>' for row in items)+'</ul>' if items else '<p>'+empty+'</p>'
    # Display counts describe only the returned rows, not the full work queue.
    tasks='<p>Tasks shown: '+str(len(view["tasks"]))+'</p>'
    if view["truncated"]:
        tasks+="<p>Some results omitted by provider&#x27;s bounded response.</p>"
    if not view["tasks"]:
        tasks+='<p>No accessible tasks.</p>'
    else:
        for title,states in (("In progress",("in-progress",)),("Assigned",("assigned",)),("History",("completed","cancelled"))):
            rows=[r for r in view["tasks"] if r["state"] in states]
            tasks+='<h3>'+title+' ('+str(len(rows))+' shown)</h3>'
            tasks+=list_items(rows,lambda r:escape(r["title"])+" — "+escape(r["state"])+" · revision "+str(r["revision"])+" ["+escape(r["id"])+"]","No tasks in this group.")
    announcements=list_items(view["announcements"],lambda r:"<strong>"+escape(r["title"])+"</strong>: "+escape(r["body"]),"No current announcements.")
    inventory=list_items(view["inventory"],lambda r:escape(r["name"])+f' ({r["available"]} of {r["total"]} available)',"No inventory available to this role.")
    msg="Limited operational projection." if view["truncated"] else "Current authorized operational projection."
    return layout("/staff/operations","Staff operations",'<p><a href="/staff/operations">Refresh current operations</a> · <a href="/staff/console">Staff console</a></p><section><h2>Tasks</h2>'+tasks+
                  '</section>'+panel(view,session,context,now)+'<section><h2>Announcements</h2>'+announcements+'</section>'+notice_panel(view,session,context,now)+'<section><h2>Inventory</h2>'+inventory+'</section>',realm="staff",status=notice or msg)
