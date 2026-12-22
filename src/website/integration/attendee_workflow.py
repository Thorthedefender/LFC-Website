"""Server-side attendee action adapter with exact form fields and CSRF."""
from hmac import compare_digest
from lfc_foundation.values import parse_id

FIELDS={"profile":{"display_name"},"reserve":{"tier_id","request_id","quantity"},"checkout":set(),"test-payment":set(),"badge":{"hold_id"},"logout":set()}


def dispatch(client,session,action,fields):
    expected=FIELDS.get(action)
    if expected is None or set(fields)!=expected|{"csrf"} or not compare_digest(fields["csrf"],session.csrf):
        raise ValueError("INVALID_FORM")
    body={k:fields[k] for k in expected}
    def call(name,values=None):return client.command(session.token,name,session.bind(values))
    with session.lock:
        if action=="profile":
            result=call("profile-create",{"attendee_id":session.profile_id,"display_name":body["display_name"]})
            return "Profile: "+str(result.get("state","unavailable"))
        if action=="reserve":
            parse_id(body["tier_id"]);parse_id(body["request_id"])
            if not body["quantity"].isascii() or not body["quantity"].isdigit() or len(body["quantity"])>2:
                raise ValueError("INVALID_QUANTITY")
            quantity=int(body["quantity"])
            if not 1<=quantity<=10:raise ValueError("INVALID_QUANTITY")
            result=call("reserve",{"tier_id":body["tier_id"],"request_id":body["request_id"],"quantity":quantity,"discount_code":None})
            if result.get("status")!="held":return "Reservation: "+str(result.get("status","unavailable"))
            hold=result.get("reservation_id")
            if hold!=body["request_id"]:raise ValueError("RESERVATION_MISMATCH")
            if call("cart-create",{"cart_id":session.cart_id}).get("state")!="created":return "Cart unavailable; reservation may remain held until expiry."
            added=call("cart-add",{"cart_id":session.cart_id,"hold_id":hold})
            if added.get("state")=="added" and hold not in session.hold_ids:session.hold_ids.append(hold)
            return "Cart: "+str(added.get("state","unavailable"))
        if action=="checkout":
            result=call("checkout",{"cart_id":session.cart_id,"order_id":session.order_id})
            return "Order: "+str(result.get("state","unavailable"))
        if action=="test-payment":
            result=call("test-payment",{"order_id":session.order_id,"payment_id":session.payment_id})
            return "Synthetic payment: "+str(result.get("state","unavailable"))
        if action=="badge":
            parse_id(body["hold_id"])
            if body["hold_id"] not in session.hold_ids:raise ValueError("HOLD_MISMATCH")
            return call("badge-issue",{"order_id":session.order_id,"hold_id":body["hold_id"],"slot":1})
        if action=="logout":return "signed-out"
        raise ValueError("INVALID_FORM")
