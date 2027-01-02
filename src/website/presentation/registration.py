"""Semantic, escaped attendee forms and authoritative receipt views."""
from html import escape
from lfc_foundation.values import new_id,parse_id
from .pages import layout
from .badge_qr import badge_qr
from ..integration.attendee_workflow import cart_history,CART_ORDERED,CART_UNKNOWN


def money(minor):
    if type(minor) is not int or minor<0:raise ValueError("INVALID_MONEY")
    return f"${minor//100}.{minor%100:02d} USD"


def hidden(name,value):
    return '<input type="hidden" name="'+escape(name,quote=True)+'" value="'+escape(value,quote=True)+'">'


def form(action,csrf,body,button):
    return '<form method="post" action="/attendee/'+action+'">'+hidden("csrf",csrf)+body+'<button class="button" type="submit">'+escape(button)+'</button></form>'


def ticket_identity(tier):
    # These are owning catalog requirements, not an eligibility decision.
    requirements={"verified-attendee":"Verified attendee required",
                  "terms-v1":"Registration terms required"}
    requirement=requirements.get(tier["eligibility"])
    if requirement is None:raise ValueError("INVALID_CATALOG")
    return ('<p>Ticket reference: <code>'+escape(parse_id(tier["tier_id"]))+
            '</code></p><p>'+requirement+'. Registration-System checks eligibility.</p>')


def catalog_page(view,*,training_only=False):
    if training_only and any(t["price_minor"]!=0 for t in view["tiers"]):raise ValueError("FREE_TRAINING_CATALOG_REQUIRED")
    items=''.join('<article><h2>'+escape(t["name"])+'</h2><p>'+('Free training admission' if training_only else money(t["price_minor"]))+'</p><p>Remaining: '+str(t["remaining"])+'</p>'+ticket_identity(t)+('<p>Currently no tickets available.</p>' if t["remaining"]==0 else '')+'</article>' for t in view["tiers"])
    return layout("/registration","Ticket availability",'<p>Current Registration-System catalog. Prices and quantities are authoritative at checkout.</p><section class="cards" aria-label="Tickets">'+
                  (items or '<p>No tickets currently listed.</p>')+'</section><p><a href="/attendee">Attendee access</a></p>',
                  status="Current provider availability",training_only=training_only)


def account_page(session,history,catalog,profile_view,*,notice=None,local_credentials=False,training_only=False,recovery_enabled=False):
    if training_only and any(t["price_minor"]!=0 for t in catalog["tiers"]):raise ValueError("FREE_TRAINING_CATALOG_REQUIRED")
    csrf=session.csrf
    cart_fields=hidden("cart_id",parse_id(session.cart_id)) if profile_view.get("profile") is not None else ""
    profile=profile_view.get("profile");consents=profile_view.get("consents",[])
    rows,current,limited=cart_history(history,session.order_id)
    cart_open=current is None and not limited
    if profile is None:
        body=form("profile",csrf,'<label for="display-name">Display name</label><input id="display-name" required maxlength="100" name="display_name">',"Create event profile")
    else:
        rid=profile["attendee_id"]
        body='<section><h2>Current event profile</h2><p>Registration reference: <code>'+escape(rid)+'</code></p><p>Provide this exact reference to authorized staff for registration assistance.</p>'+form("profile-change",csrf,hidden("attendee_id",rid)+hidden("expected_revision",str(profile["revision"]))+
            '<label for="display-name">Display name</label><input id="display-name" required maxlength="100" name="display_name" value="'+escape(profile["display_name"],quote=True)+'">',"Update profile")
        if not training_only:
            body+='<h3>Test consent preferences</h3><p>These fixture policies are not approved production terms.</p>'
            for purpose,label in (("registration-terms","Registration terms"),("optional-updates","Optional updates")):
                existing=next((item for item in consents if item["purpose"]==purpose),None)
                revision=existing["revision"] if existing else 0
                state="withdrawn" if existing and existing["state"]=="granted" else "granted"
                body+='<p>'+label+': '+escape(existing["state"] if existing else "Not recorded")+'</p>'
                body+=form("consent",csrf,hidden("attendee_id",rid)+hidden("purpose",purpose)+hidden("state",state)+hidden("policy_version","fixture-v1")+hidden("expected_revision",str(revision)),
                           ("Withdraw " if state=="withdrawn" else "Grant ")+label.lower()+" (test)")
            body+='<h3>Privacy review</h3><p>Requests are reviewed; this does not delete or export records.</p>'
            for kind in ("export-review","delete-review"):
                body+=form("privacy",csrf,hidden("attendee_id",rid)+hidden("request_id",new_id())+hidden("kind",kind),"Request "+kind.replace("-"," "))
        body+='</section>'
    body+='<section><h2>Reserve free training tickets</h2>' if training_only else '<section><h2>Reserve tickets</h2>'
    if profile is None:
        body+='<p role="status">Create your event profile before reserving tickets. <a href="#display-name">Go to event profile</a>.</p>'
    if profile is not None and not cart_open:
        body+='<p role="status">'+escape(CART_ORDERED if current is not None else CART_UNKNOWN)+'</p>'
    if not catalog["tiers"]:body+='<p>No tickets currently listed.</p>'
    for t in catalog["tiers"]:
        body+='<article><h3>'+escape(t["name"])+'</h3><p>'+('Free' if training_only else money(t["price_minor"]))+' · '+str(t["remaining"])+' remaining</p>'+ticket_identity(t)
        if t["remaining"]>0 and profile is not None and cart_open:
            # Every rendered form owns a stable replay identifier; Reg validates scope and capacity.
            req=new_id();limit=min(10,t["remaining"])
            body+=form("reserve",csrf,cart_fields+hidden("tier_id",t["tier_id"])+hidden("request_id",req)+
                '<label for="q-'+req+'">Quantity</label><input id="q-'+req+'" type="number" name="quantity" min="1" max="'+str(limit)+'" value="1" aria-describedby="help-'+req+'" required>'+
                '<p id="help-'+req+'">Up to '+str(limit)+(' ticket' if limit==1 else ' tickets')+' per request. Current availability is rechecked by Registration-System.</p>',"Reserve and add to cart")
        elif t["remaining"]==0:body+='<p>Currently no tickets available.</p>'
        body+='</article>'
    body+='</section><section><h2>Current cart</h2><p>Reservation and final amounts are verified by Registration-System.</p>'
    if profile is not None:
        # These references are transient browser-session acknowledgements,
        # not a live quantity/price projection. Reg owns removal and release.
        if cart_open:
            for hold in session.hold_ids:
                ref=parse_id(hold)
                body+='<article><p>Reserved item reference: <code>'+escape(ref)+'</code></p>'+form("cart-remove",csrf,cart_fields+hidden("hold_id",ref),"Remove reserved item")+'</article>'
        body+=form("checkout",csrf,cart_fields,"Review and create order")+form("new-cart",csrf,cart_fields,"Start another cart")
    else:body+='<p>Cart actions will be available after the event profile is created.</p>'
    body+='</section><section><h2>Registration history</h2>'
    body+='<p>Orders shown: '+str(len(rows))+'</p>'
    if limited:body+='<p role="status">Additional orders are omitted from this provider response.</p>'
    if not rows:body+='<p>No orders in this returned view.</p>' if limited else '<p>No orders yet.</p>'
    for row in rows:
        parse_id(row["order_id"])
        body+='<article><h3>'+escape(row["state"])+'</h3><p>'+money(row["total_minor"])+'</p><p>Order reference: <code>'+escape(row["order_id"])+'</code></p><a href="/attendee/orders/'+row["order_id"]+'">View order and receipt</a></article>'
        if not training_only and row["state"]=="pending":
            body+=form("order-cancel",csrf,hidden("order_id",row["order_id"]),"Cancel pending order")
        if not training_only and row["order_id"]==session.order_id and row["state"]=="pending":
            body+=form("test-payment",csrf,hidden("cart_id",parse_id(session.cart_id)),"Simulate test payment (no real charge)")
        if row["order_id"]==session.order_id and row["state"]=="confirmed":
            for hold in session.hold_ids:
                body+=form("badge",csrf,hidden("cart_id",parse_id(session.cart_id))+hidden("hold_id",hold),"Request test badge")
    body+='</section>'
    if local_credentials:body+='<section><h2>Account security</h2><p><a href="/attendee/password">Change test passphrase</a></p></section>'
    if recovery_enabled:body+='<p><a href="/attendee/recovery-code">Prepare a recovery code</a></p>'
    body+=form("logout",csrf,"","Sign out")
    return layout("/attendee","Attendee account",body,realm="attendee",status=notice or "Verified test session; no real payments",training_only=training_only)


def _validate_recorded_receipt(value):
    """A structurally valid provider payload need not describe a coherent receipt."""
    def amount(row,key):
        number=row[key]
        if type(number) is not int or not 0<=number<=9007199254740991:
            raise ValueError("INCONSISTENT_RECEIPT")
        return number

    subtotal,discount,tax,fee,total,captured,refunded,net=(
        amount(value,key) for key in ("subtotal_minor","discount_minor","tax_minor","fee_minor",
                                     "total_minor","captured_minor","refunded_minor","net_paid_minor"))
    payment=value["payment_status"]
    coherent_payment=(payment=="not-required" and total==captured==refunded==0
        or payment=="captured" and total>0 and captured==total and refunded<captured
        or payment=="refunded" and total>0 and captured==total and refunded==captured)
    if (value["status"]!="confirmed" or value["currency"]!="USD" or discount>subtotal
        or subtotal-discount+tax+fee!=total or captured-refunded!=net or not coherent_payment):
        raise ValueError("INCONSISTENT_RECEIPT")
    items=value["items"]
    if type(items) is not list or len(items)>20:raise ValueError("INCONSISTENT_RECEIPT")
    line_subtotals=line_discounts=0
    for item in items:
        if type(item) is not dict or not 1<=amount(item,"quantity")<=10:
            raise ValueError("INCONSISTENT_RECEIPT")
        sub,disc,line_total=(amount(item,key) for key in ("subtotal_minor","discount_minor","total_minor"))
        if disc>sub or sub-disc!=line_total:raise ValueError("INCONSISTENT_RECEIPT")
        line_subtotals+=sub;line_discounts+=disc
    if items and (line_subtotals!=subtotal or line_discounts!=discount):
        raise ValueError("INCONSISTENT_RECEIPT")


def _reviewed_badge_lines(value,lines):
    """Hold actions when two owning observations cannot be compared safely.

    Both owning responses order lines by hold ID, but receipt line items
    deliberately do not expose hold IDs. Compare their quantity sequence,
    the order reference and state; final eligibility remains with Reg.
    """
    if (type(lines) is not dict or set(lines)!={"order_id","state","lines"}
            or lines["order_id"]!=value["order_id"] or lines["state"]!=value["status"]):
        return None
    rows=lines["lines"]
    if type(rows) is not list or len(rows)>20:return None
    refs=[]
    for line in rows:
        if (type(line) is not dict or set(line)!={"hold_id","quantity"}
                or type(line["quantity"]) is not int or not 1<=line["quantity"]<=10):
            return None
        try:refs.append(parse_id(line["hold_id"]))
        except ValueError:return None
    if refs!=sorted(set(refs)):return None
    items=value["items"]
    if (type(items) is not list or len(items)>20 or
            any(type(item) is not dict or type(item.get("quantity")) is not int for item in items)
            or [row["quantity"] for row in rows]!=[item["quantity"] for item in items]):
        return None
    return rows


def receipt_page(value,lines=None,session=None,*,training_only=False):
    if value["receipt_available"]:_validate_recorded_receipt(value)
    body='<p>'+escape(value["status_label"])+'</p><p>Order total: '+money(value["total_minor"])+'</p><p>Payment: '+escape(value["payment_status"])+'</p>'
    if value["receipt_available"]:
        body+='<p>Receipt available for this order.</p><section aria-label="Recorded receipt"><h2>Receipt line items</h2>'
        items=value["items"]
        if items:
            body+='<table><caption>Recorded order lines</caption><thead><tr><th scope="col">Ticket</th><th scope="col">Quantity</th><th scope="col">Subtotal</th><th scope="col">Discount</th><th scope="col">Line total</th></tr></thead><tbody>'
            for item in items:
                body+='<tr><th scope="row">'+escape(item["label"])+'</th><td>'+str(item["quantity"])+'</td><td>'+money(item["subtotal_minor"])+'</td><td>'+money(item["discount_minor"])+'</td><td>'+money(item["total_minor"])+'</td></tr>'
            body+='</tbody></table>'
        else:
            body+='<p>No recorded receipt line items.</p>'
        body+='<h2>Recorded totals</h2><dl>'
        for field,label in (("subtotal_minor","Subtotal"),("discount_minor","Discount"),("tax_minor","Tax"),("fee_minor","Fees"),("total_minor","Total"),("captured_minor","Captured"),("refunded_minor","Refunded"),("net_paid_minor","Net paid")):
            body+='<dt>'+label+'</dt><dd>'+money(value[field])+'</dd>'
        body+='</dl><p>Amounts are returned by Registration-System for this test order.</p></section>'
    else:
        body+='<p>Receipt not yet available.</p>'
    if lines is not None and session is not None:
        rows=_reviewed_badge_lines(value,lines)
        if rows is None:
            body+='<p role="status">Badge choices unavailable; refresh this order.</p>'
        elif value["status"]=="confirmed" and value["receipt_available"]:
            if value["refunded_minor"]>0:
                body+='<p role="status">Registration-System must review admission after a refund.</p>'
            else:
                for line in rows:
                    for slot in range(1,line["quantity"]+1):
                        body+=form("order-badge",session.csrf,hidden("order_id",value["order_id"])+hidden("hold_id",line["hold_id"])+hidden("slot",str(slot)),"Request signed badge "+str(slot))
    body+='<p><a href="/attendee">Return to account</a></p>'
    return layout("/attendee","Registration receipt",body,realm="attendee",training_only=training_only)


def badge_page(value,*,training_only=False):
    credential=value.get("credential")
    if type(credential) is not str or not 1<=len(credential)<=2048:raise ValueError("INVALID_BADGE")
    return layout("/attendee","Test badge credential",'<p>Signed test badge from Registration-System. Physical scanner acceptance remains pending.</p>'+badge_qr(credential)+'<p><code>'+escape(credential)+'</code></p><p><a href="/attendee">Return to account</a></p>',realm="attendee",training_only=training_only)
