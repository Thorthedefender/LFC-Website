"""Actual approved Staff public program/vendor projections, no invented applicants."""
from html import escape
from .pages import layout


def vendor_page(view):
    groups={"dealer":[],"artist":[]}
    for row in view["vendors"]:
        groups[row["kind"]].append('<li>'+escape(row["name"])+'</li>')
    body=""
    for kind,label in (("dealer","Dealers"),("artist","Artists")):
        entries=groups[kind]
        body+='<section><h2>'+label+'</h2>'+('<ul>'+''.join(entries)+'</ul>' if entries else '<p>No approved published listings.</p>')+'</section>'
    body+='<p>Only approved Staff-System listings are shown. Public vendor intake and fee policy are not enabled in this test preview.</p>'
    return layout("/vendors","Dealers and artists",body,status="Current Staff-System publication")


def panel_page(view):
    entries=[]
    for row in view["items"]:
        entries.append('<article><h2>'+escape(row["title"])+'</h2><p>'+escape(row["summary"])+'</p><p>'+escape(row["room"])+'</p></article>')
    body='<section aria-label="Approved panels" class="cards">'+(''.join(entries) if entries else '<p>No approved published panels.</p>')+'</section>'
    body+='<p><a href="/schedule">View official scheduled times</a></p><p>Public panel application eligibility is pending. Authorized scoped staff may use the protected application console.</p>'
    return layout("/panels","Panels and events",body,status="Current Staff-System publication")
