"""Server-side attendee action adapter with exact form fields and CSRF."""
from hmac import compare_digest
from lfc_foundation.values import parse_id,new_id
from .receipt_review import confirmed_badge_rows

CART_ACTIONS=frozenset(("reserve","cart-remove","checkout","new-cart","test-payment","badge"))
CART_CHANGED="Cart changed. Refresh your account before retrying."
CART_ORDERED="Current cart already has an order. Review the order before reserving more tickets."
CART_UNKNOWN="Current cart status is incomplete. Refresh Registration history before retrying."

def cart_history(history,order_id):
    """Recognize only an explicit owning current order or a complete absence."""
    if type(history) is not dict or type(history.get("orders")) is not list or len(history["orders"])>100:
        raise ValueError("INVALID_HISTORY")
    limited=history.get("truncated",False)
    if type(limited) is not bool:raise ValueError("INVALID_HISTORY")
    rows=history["orders"]
    seen=set();current=None
    for row in rows:
        if type(row) is not dict or row.get("state") not in ("pending","confirmed","expired","cancelled"):
            raise ValueError("INVALID_HISTORY")
        ref=parse_id(row.get("order_id"))
        if ref in seen:raise ValueError("INVALID_HISTORY")
        seen.add(ref)
        if ref==order_id:current=row
    return rows,current,limited


FIELDS={"profile":{"display_name"},"profile-change":{"attendee_id","display_name","expected_revision"},
        "consent":{"attendee_id","purpose","state","policy_version","expected_revision"},
        "privacy":{"attendee_id","request_id","kind"},"order-cancel":{"order_id"},
        "order-badge":{"order_id","hold_id","slot"},"new-cart":set(),"reserve":{"tier_id","request_id","quantity"},"cart-remove":{"hold_id"},"checkout":set(),"test-payment":set(),"badge":{"hold_id"},"logout":set()}


def dispatch(client,session,action,fields):
    expected=FIELDS.get(action)
    if action in CART_ACTIONS:expected=expected|{"cart_id"}
    if expected is None or set(fields)!=expected|{"csrf"} or not compare_digest(fields["csrf"],session.csrf):
        raise ValueError("INVALID_FORM")
    body={k:fields[k] for k in expected}
    def call(name,values=None):return client.command(session.token,name,session.bind(values))
    with session.lock:
        # Browser history and another tab may still refer to a previous cart.
        # Compare before any owning command, while rotation is excluded.
        if action in CART_ACTIONS and parse_id(body.pop("cart_id"))!=session.cart_id:
            return CART_CHANGED
        if action=="profile":
            result=call("profile-create",{"attendee_id":session.profile_id,"display_name":body["display_name"]})
            return "Profile: "+str(result.get("state","unavailable"))
        if action in ("profile-change","consent","privacy"):
            resource=body.pop("attendee_id");parse_id(resource)
            profile=call("profile-current").get("profile")
            if not profile or profile["attendee_id"]!=resource:raise ValueError("PROFILE_MISMATCH")
            if action in ("profile-change","consent"):
                revision=body["expected_revision"]
                if not revision.isascii() or not revision.isdigit() or len(revision)>9:raise ValueError("INVALID_REVISION")
                body["expected_revision"]=int(revision)
            if action=="consent" and (body["purpose"] not in ("registration-terms","optional-updates")
                or body["state"] not in ("granted","withdrawn") or body["policy_version"]!="fixture-v1"):
                raise ValueError("INVALID_CONSENT")
            if action=="privacy" and body["kind"] not in ("export-review","delete-review"):raise ValueError("INVALID_PRIVACY")
            op={"profile-change":"change","consent":"consent","privacy":"privacy"}[action]
            result=client.portal_call(session.token,session.reg_session,"profiles",resource,op,body)
            return str(result["status_label"])
        if action=="order-cancel":
            result=client.portal_call(session.token,session.reg_session,"orders",body["order_id"],"cancel")
            return str(result["status_label"])
        if action=="new-cart":
            _,current,limited=cart_history(call("history"),session.order_id)
            if current is None and limited:return CART_UNKNOWN
            if (current and current["state"]=="pending") or (current is None and session.hold_ids):
                return "Current cart/order has unresolved holds or payment."
            session.cart_id,session.order_id,session.payment_id=new_id(),new_id(),new_id()
            session.hold_ids=[]
            return "New cart ready."
        if action=="order-badge":
            parse_id(body["order_id"]);parse_id(body["hold_id"])
            if not body["slot"].isascii() or not body["slot"].isdigit() or len(body["slot"])>2:raise ValueError("INVALID_SLOT")
            slot=int(body["slot"])
            lines=call("order-lines",{"order_id":body["order_id"]})
            if lines.get("order_id")!=body["order_id"] or lines.get("state")!="confirmed" or not any(r["hold_id"]==body["hold_id"] and 1<=slot<=r["quantity"] for r in lines["lines"]):
                raise ValueError("ORDER_LINE_DENIED")
            return call("badge-issue",{"order_id":body["order_id"],"hold_id":body["hold_id"],"slot":slot})
        if action=="reserve":
            parse_id(body["tier_id"]);parse_id(body["request_id"])
            if not body["quantity"].isascii() or not body["quantity"].isdigit() or len(body["quantity"])>2:
                raise ValueError("INVALID_QUANTITY")
            quantity=int(body["quantity"])
            if not 1<=quantity<=10:raise ValueError("INVALID_QUANTITY")
            # A stale tab can still carry the same cart ID after checkout.
            # Read the owning order before creating a hold that cannot be
            # attached to the checked-out cart. The session lock excludes
            # concurrent checkout/rotation from this Website session.
            _,current,limited=cart_history(call("history"),session.order_id)
            if current is not None:return CART_ORDERED
            if limited:return CART_UNKNOWN
            result=call("reserve",{"tier_id":body["tier_id"],"request_id":body["request_id"],"quantity":quantity,"discount_code":None})
            if result.get("status")!="held":return "Reservation: "+str(result.get("status","unavailable"))
            hold=result.get("reservation_id")
            if hold!=body["request_id"]:raise ValueError("RESERVATION_MISMATCH")
            if call("cart-create",{"cart_id":session.cart_id}).get("state")!="created":return "Cart unavailable; reservation may remain held until expiry."
            added=call("cart-add",{"cart_id":session.cart_id,"hold_id":hold})
            if added.get("state")=="added" and hold not in session.hold_ids:session.hold_ids.append(hold)
            return "Cart: "+str(added.get("state","unavailable"))
        if action=="cart-remove":
            hold=parse_id(body["hold_id"])
            if hold not in session.hold_ids:
                return "Cart item no longer listed. Refresh your account."
            result=call("cart-remove",{"cart_id":session.cart_id,"hold_id":hold})
            if result=={"state":"removed"}:
                session.hold_ids.remove(hold)
                return "Cart item removed."
            # A provider failure or ambiguous response is not proof of removal.
            return "Cart removal not confirmed. Refresh or retry the same item."
        if action=="checkout":
            result=call("checkout",{"cart_id":session.cart_id,"order_id":session.order_id})
            if result.get("state") in ("pending","confirmed","expired","cancelled") and (
                    result.get("cart_id"),result.get("order_id"))!=(session.cart_id,session.order_id):
                raise ValueError("CHECKOUT_MISMATCH")
            return "Order: "+str(result.get("state","unavailable"))
        if action=="test-payment":
            result=call("test-payment",{"order_id":session.order_id,"payment_id":session.payment_id})
            return "Synthetic payment: "+str(result.get("state","unavailable"))
        if action=="badge":
            parse_id(body["hold_id"])
            rows=confirmed_badge_rows(client,session,session.order_id)
            if not rows or not any(row["hold_id"]==body["hold_id"] for row in rows):
                raise ValueError("HOLD_MISMATCH")
            return call("badge-issue",{"order_id":session.order_id,"hold_id":body["hold_id"],"slot":1})
        if action=="logout":return "signed-out"
        raise ValueError("INVALID_FORM")
