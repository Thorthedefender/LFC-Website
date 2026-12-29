"""Actual approved Staff public program/vendor projections, no invented applicants."""
from html import escape
from .pages import layout


def vendor_page(view):
    groups={"dealer":[],"artist":[]}
    for row in view["vendors"]:
        groups[row["kind"]].append('<li data-vendor-entry>'+escape(row["name"])+'</li>')
    body='<section aria-label="Published vendor directory" data-vendor-directory>'
    body+='<div data-vendor-filter hidden><label for="vendor-search">Find a vendor</label> <input type="search" id="vendor-search" data-vendor-search maxlength="100" autocomplete="off">'
    body+='<label for="vendor-kind">Listing type</label> <select id="vendor-kind" data-vendor-kind-filter><option value="">All vendors</option><option value="dealer">Dealers</option><option value="artist">Artists</option></select>'
    body+='<button type="button" data-vendor-reset>Clear filters</button></div>'
    body+='<p data-vendor-status role="status">'+str(len(view["vendors"]))+' published listings</p>'
    for kind,label in (("dealer","Dealers"),("artist","Artists")):
        entries=groups[kind]
        body+='<section data-vendor-group="'+kind+'"><h2>'+label+'</h2>'+('<ul>'+''.join(entries)+'</ul>' if entries else '<p>No approved published listings.</p>')+'</section>'
    body+='</section><p>Only approved Staff-System listings are shown. Public vendor intake and fee policy are not enabled in this test preview.</p>'
    return layout("/vendors","Dealers and artists",body,status="Current Staff-System publication")


def panel_page(view):
    entries=[]
    for row in view["items"]:
        entries.append('<article><h2>'+escape(row["title"])+'</h2><p>'+escape(row["summary"])+'</p><p>'+escape(row["room"])+'</p></article>')
    body='<section aria-label="Approved panels" class="cards">'+(''.join(entries) if entries else '<p>No approved published panels.</p>')+'</section>'
    body+='<p><a href="/schedule">View official scheduled times</a></p><p>Public panel application eligibility is pending. Authorized scoped staff may use the protected application console.</p>'
    return layout("/panels","Panels and events",body,status="Current Staff-System publication")
