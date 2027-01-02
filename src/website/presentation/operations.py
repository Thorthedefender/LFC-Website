"""Safe render of exact provider projections, not operational authority."""
from html import escape
from urllib.parse import urlencode, parse_qs
import re
from unicodedata import normalize, category
from zoneinfo import ZoneInfo
from lfc_foundation.values import parse_timestamp
from .pages import layout
from .workboard import panel
from .internal_notices import panel as notice_panel
from .admissions import panel as admission_panel

ZONES={"UTC","America/Chicago"}


def _keyword(value):
    if type(value) is not str or len(value)>100 or any(category(ch)=="Cc" for ch in value):
        raise ValueError("INVALID_FILTER")
    return value.strip()


def parse_schedule_query(raw):
    if type(raw) is not str or len(raw)>500 or re.search(r"%(?![0-9A-Fa-f]{2})",raw):
        raise ValueError("INVALID_FILTER")
    query=parse_qs(raw,keep_blank_values=True,strict_parsing=True,max_num_fields=3,errors="strict")
    if set(query)-{"room","zone","q"} or any(len(v)!=1 for v in query.values()):
        raise ValueError("INVALID_FILTER")
    room=query.get("room",[""])[0];zone=query.get("zone",["America/Chicago"])[0]
    if zone not in ZONES or len(room)>100:raise ValueError("INVALID_FILTER")
    return room,zone,_keyword(query.get("q",[""])[0])


def schedule_page(view,room="",zone="America/Chicago",keyword="",*,event_root=None):
    route=(event_root or "")+"/schedule"
    if zone not in ZONES or type(room) is not str or len(room)>100:raise ValueError("INVALID_FILTER")
    keyword=_keyword(keyword)
    tokens=normalize("NFC",keyword).casefold().split()
    def matches(item):
        text=normalize("NFC"," ".join(item[k] for k in ("title","summary","room"))).casefold()
        return all(token in text for token in tokens)
    def link(selected_room,selected_zone,search=keyword):
        values={"zone":selected_zone}
        if selected_room:values["room"]=selected_room
        if search:values["q"]=search
        return escape(route,quote=True)+"?"+escape(urlencode(values),quote=True)
    rooms=sorted({item["room"] for item in view["items"]})
    if room and room not in rooms:raise ValueError("INVALID_ROOM")
    local_zone=ZoneInfo(zone)
    def stamp(v):
        return parse_timestamp(v).astimezone(local_zone).strftime("%Y-%m-%d %H:%M %Z")
    def time_element(v):
        return '<time datetime="'+escape(v,quote=True)+'">'+escape(stamp(v))+'</time>'
    def current(selected):
        return ' aria-current="true"' if selected else ''
    filter_links=['<li><a href="'+link("",zone)+'"'+current(not room)+'>All rooms</a></li>']
    for r in rooms:
        filter_links.append('<li><a href="'+link(r,zone)+'"'+current(r==room)+'>'+escape(r)+'</a></li>')
    zone_links=" ".join('<a href="'+link(room,z)+'"'+current(z==zone)+'>'+escape(z)+'</a>' for z in sorted(ZONES))
    # Group using the chosen display zone; sort by absolute time so repeated
    # local clock hours and sessions crossing midnight are not misordered.
    visible=sorted((item for item in view["items"] if (not room or item["room"]==room) and matches(item)),
                   key=lambda item:(parse_timestamp(item["starts_at"]),item["room"],item["title"]))
    days={}
    for item in visible:
        day=parse_timestamp(item["starts_at"]).astimezone(local_zone).date().isoformat()
        days.setdefault(day,[]).append(item)
    contents='<p>'+escape(view["event_label"])+'</p><p>'+time_element(view["starts_at"])+' to '+time_element(view["ends_at"])+'</p><p>Times shown in '+escape(zone)+'. '+zone_links+'</p><nav aria-label="Filter by room"><ul>'+''.join(filter_links)+'</ul></nav>'
    contents+='<form method="get" action="'+escape(route,quote=True)+'"><label for="schedule-keyword">Search published sessions</label><input type="search" id="schedule-keyword" name="q" maxlength="100" value="'+escape(keyword,quote=True)+'"><input type="hidden" name="room" value="'+escape(room,quote=True)+'"><input type="hidden" name="zone" value="'+escape(zone,quote=True)+'"><button type="submit">Search schedule</button></form>'
    if keyword:contents+='<p><a href="'+link(room,zone,"")+'">Clear search</a></p>'
    contents+='<p>Sessions shown: '+str(len(visible))+'</p>'
    if days:
        contents+='<nav aria-label="Day navigation"><ul>'+''.join('<li><a href="#day-'+day+'">'+day+'</a></li>' for day in days)+'</ul></nav>'
    contents+='<section aria-label="Published schedule">'
    for day,items in days.items():
        contents+='<section aria-labelledby="day-'+day+'"><h2 id="day-'+day+'">'+day+'</h2><div class="cards">'
        for item in items:
            contents+='<article><h3>'+escape(item["title"])+'</h3><p>'+escape(item["summary"])+'</p><p><strong>Room:</strong> '+escape(item["room"])+'</p><p>'+time_element(item["starts_at"])+' to '+time_element(item["ends_at"])+'</p></article>'
        contents+='</div></section>'
    if not days:
        contents+=('<p>No published sessions match your search.</p>' if keyword and view["items"] else '<p>No published sessions currently available.</p>')
    contents+='</section>'
    return layout(route,"Event schedule",contents,status="Current Staff-System publication",event_root=event_root)


def staff_dashboard(view,session=None,context=None,now=0,notice=None,*,admission_observation=None):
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
    announcements=list_items(view["announcements"],lambda r:"<strong>"+escape(r["title"])+"</strong>: "+escape(r["body"])+" ["+escape(r["id"])+"]","No current announcements.")
    # The provider's bound applies to the whole operational projection.
    # Returned counts and group headings must not imply complete stock.
    inventory='<p>Inventory records shown: '+str(len(view["inventory"]))+'</p>'
    if view["truncated"]:
        inventory+='<p>Overall response limited; inventory completeness is not established.</p>'
    if not view["inventory"]:
        inventory+='<p>No inventory records returned for this role.</p>'
    else:
        def stock_label(r):
            return escape(r["name"])+f' ({r["available"]} of {r["total"]} available)'+' ['+escape(r["id"])+']'
        for title,choose in (
                ("Exhausted",lambda r:r["available"]==0),
                ("Partially checked out",lambda r:0<r["available"]<r["total"]),
                ("Fully available",lambda r:r["available"]==r["total"] and r["available"]>0)):
            rows=sorted((r for r in view["inventory"] if choose(r)),key=lambda r:r["id"])
            inventory+='<h3>'+title+' ('+str(len(rows))+' shown)</h3>'
            inventory+=list_items(rows,stock_label,"No records in this group.")
    msg="Limited operational projection." if view["truncated"] else "Current authorized operational projection."
    return layout("/staff/operations","Staff operations",'<p><a href="/staff/operations">Refresh current operations</a> · <a href="/staff/console">Staff console</a></p><section><h2>Tasks</h2>'+tasks+
                  '</section>'+admission_panel(admission_observation,session,context,now,view.get("event_id"))+panel(view,session,context,now)+'<section><h2>Announcements</h2>'+announcements+'</section>'+notice_panel(view,session,context,now)+'<section><h2>Inventory</h2>'+inventory+'</section>',realm="staff",status=notice or msg)
