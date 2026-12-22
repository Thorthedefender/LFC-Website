"""Semantic, escaped attendee forms and authoritative receipt views."""
from html import escape
from lfc_foundation.values import new_id
from .pages import layout


def money(minor):
    if type(minor) is not int or minor<0:raise ValueError("INVALID_MONEY")
    return f"${minor//100}.{minor%100:02d} USD"


def hidden(name,value):
    return '<input type="hidden" name="'+escape(name,quote=True)+'" value="'+escape(value,quote=True)+'">'


def form(action,csrf,body,button):
    return '<form method="post" action="/attendee/'+action+'">'+hidden("csrf",csrf)+body+'<button class="button" type="submit">'+escape(button)+'</button></form>'


def catalog_page(view):
    items=''.join('<article><h2>'+escape(t["name"])+'</h2><p>'+money(t["price_minor"])+'</p><p>Remaining: '+str(t["remaining"])+'</p></article>' for t in view["tiers"])
    return layout("/registration","Ticket availability",'<p>Current Registration-System catalog. Prices and quantities are authoritative at checkout.</p><section class="cards" aria-label="Tickets">'+
                  (items or '<p>No tickets currently listed.</p>')+'</section><p><a href="/attendee">Attendee access</a></p>',
                  status="Current provider availability")


def account_page(session,history,catalog,*,notice=None):
    csrf=session.csrf
    body=form("profile",csrf,'<label for="display-name">Display name</label><input id="display-name" required maxlength="100" name="display_name">',"Create event profile")
    body+='<section><h2>Reserve tickets</h2>'
    for t in catalog["tiers"]:
        body+='<article><h3>'+escape(t["name"])+'</h3><p>'+money(t["price_minor"])+' · '+str(t["remaining"])+' remaining</p>'
        if t["remaining"]>0:
            # Every rendered form owns a stable replay identifier; Reg validates scope and capacity.
            req=new_id();body+=form("reserve",csrf,hidden("tier_id",t["tier_id"])+hidden("request_id",req)+
                '<label for="q-'+req+'">Quantity</label><input id="q-'+req+'" type="number" name="quantity" min="1" max="10" value="1" required>',"Reserve and add to cart")
        body+='</article>'
    body+='</section><section><h2>Current cart</h2><p>Reservation and final amounts are verified by Registration-System.</p>'
    body+=form("checkout",csrf,"","Review and create order")+'</section><section><h2>Registration history</h2>'
    rows=history.get("orders",[])
    if type(rows) is not list or len(rows)>100:raise ValueError("INVALID_HISTORY")
    for row in rows:
        from lfc_foundation.values import parse_id
        parse_id(row["order_id"])
        body+='<article><h3>'+escape(row["state"])+'</h3><p>'+money(row["total_minor"])+'</p><a href="/attendee/orders/'+row["order_id"]+'">View order and receipt</a></article>'
        if row["order_id"]==session.order_id and row["state"]=="pending":
            body+=form("test-payment",csrf,"","Simulate test payment (no real charge)")
        if row["order_id"]==session.order_id and row["state"]=="confirmed":
            for hold in session.hold_ids:
                body+=form("badge",csrf,hidden("hold_id",hold),"Request test badge")
    body+='</section>'+form("logout",csrf,"","Sign out")
    return layout("/attendee","Attendee account",body,realm="attendee",status=notice or "Verified test session; no real payments")


def receipt_page(value):
    body='<p>'+escape(value["status_label"])+'</p><p>Order total: '+money(value["total_minor"])+'</p><p>Payment: '+escape(value["payment_status"])+'</p>'
    if value["receipt_available"]:body+='<p>Receipt available for this order.</p>'
    body+='<p><a href="/attendee">Return to account</a></p>'
    return layout("/attendee","Registration receipt",body,realm="attendee")


def badge_page(value):
    credential=value.get("credential")
    if type(credential) is not str or not 1<=len(credential)<=2048:raise ValueError("INVALID_BADGE")
    return layout("/attendee","Test badge credential",'<p>Signed test badge from Registration-System. QR artwork and scanner acceptance remain pending.</p><p><code>'+escape(credential)+'</code></p><p><a href="/attendee">Return to account</a></p>',realm="attendee")
