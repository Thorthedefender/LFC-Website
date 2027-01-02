"""Actual approved Staff public program/vendor projections, no invented applicants."""
from html import escape
from urllib.parse import parse_qs
from unicodedata import normalize,category
import re
from .pages import layout


def _filters(keyword,kind):
    if type(keyword) is not str or len(keyword)>100 or any(category(ch)=="Cc" for ch in keyword) or kind not in ("","dealer","artist"):
        raise ValueError("INVALID_FILTER")
    return keyword.strip(),kind


def parse_vendor_query(raw):
    if type(raw) is not str or len(raw)>500 or re.search(r"%(?![0-9A-Fa-f]{2})",raw):
        raise ValueError("INVALID_FILTER")
    query=parse_qs(raw,keep_blank_values=True,strict_parsing=True,max_num_fields=2,errors="strict")
    if set(query)-{"q","kind"} or any(len(v)!=1 for v in query.values()):
        raise ValueError("INVALID_FILTER")
    return _filters(query.get("q",[""])[0],query.get("kind",[""])[0])


def _server_filter_form(keyword,kind,route):
    path=escape(route,quote=True)
    options="".join('<option value="'+value+'"'+(' selected' if kind==value else '')+'>'+label+'</option>'
                    for value,label in (("","All vendors"),("dealer","Dealers"),("artist","Artists")))
    return ('<form method="get" action="'+path+'" data-vendor-server-filter><label for="vendor-query">Find a vendor</label> '
            '<input type="search" id="vendor-query" name="q" maxlength="100" value="'+escape(keyword,quote=True)+'">'
            '<label for="vendor-type">Listing type</label> <select id="vendor-type" name="kind">'+options+'</select>'
            '<button type="submit">Find vendors</button> <a href="'+path+'">Clear filters</a></form>')


def vendor_page(view,keyword="",kind="",*,event_root=None,event_label=None):
    route=(event_root or "")+"/vendors"
    keyword,kind=_filters(keyword,kind)
    active=bool(keyword or kind)
    key=normalize("NFC",keyword).lower()
    groups={"dealer":[],"artist":[]}
    for row in view["vendors"]:
        if (kind and row["kind"]!=kind) or key not in normalize("NFC",row["name"]).lower():continue
        groups[row["kind"]].append('<li data-vendor-entry>'+escape(row["name"])+'</li>')
    body=('<p>'+escape(event_label)+'</p>' if event_label is not None else "")+'<section aria-label="Published vendor directory" data-vendor-directory>'
    if active:
        # This result contains only matched rows, so do not attach an in-page
        # filter that would incorrectly treat this subset as the full list.
        body+=_server_filter_form(keyword,kind,route)
    else:
        body+='<div data-vendor-filter hidden><label for="vendor-search">Find a vendor</label> <input type="search" id="vendor-search" data-vendor-search maxlength="100" autocomplete="off">'
        body+='<label for="vendor-kind">Listing type</label> <select id="vendor-kind" data-vendor-kind-filter><option value="">All vendors</option><option value="dealer">Dealers</option><option value="artist">Artists</option></select>'
        body+='<button type="button" data-vendor-reset>Clear filters</button></div>'
        body+=_server_filter_form("","",route)
    total=len(view["vendors"]);shown=sum(len(rows) for rows in groups.values())
    status=(f"{shown} of {total} published listings" if shown else f"No matching vendors ({total} published listings)") if active and total else f"{total} published listings"
    body+='<p data-vendor-status role="status">'+status+'</p>'
    for group,label in (("dealer","Dealers"),("artist","Artists")):
        entries=groups[group]
        if active and not entries:continue
        body+='<section data-vendor-group="'+group+'"><h2>'+label+'</h2>'+('<ul>'+''.join(entries)+'</ul>' if entries else '<p>No approved published listings.</p>')+'</section>'
    if active and not total:body+='<p>No approved published listings.</p>'
    body+='</section><p>Only approved Staff-System listings are shown. Public vendor intake and fee policy are not enabled in this test preview.</p>'
    return layout(route,"Dealers and artists",body,status="Current Staff-System publication",event_root=event_root)


def panel_page(view,*,event_root=None):
    route=(event_root or "")+"/panels"
    schedule=escape((event_root or "")+"/schedule",quote=True)
    entries=[]
    for row in view["items"]:
        entries.append('<article><h2>'+escape(row["title"])+'</h2><p>'+escape(row["summary"])+'</p><p>'+escape(row["room"])+'</p></article>')
    body=('<p>'+escape(view["event_label"])+'</p>' if event_root is not None else '')+'<section aria-label="Approved panels" class="cards">'+(''.join(entries) if entries else '<p>No approved published panels.</p>')+'</section>'
    body+='<p><a href="'+schedule+'">View official scheduled times</a></p><p>Public panel application eligibility is pending. Authorized scoped staff may use the protected application console.</p>'
    return layout(route,"Panels and events",body,status="Current Staff-System publication",event_root=event_root)
