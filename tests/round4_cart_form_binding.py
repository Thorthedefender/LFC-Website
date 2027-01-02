"""Actual Website forms and dispatch keep an old page from acting on a new cart."""
from html.parser import HTMLParser
from types import SimpleNamespace
from unittest import TestCase, main
from website.integration.attendee_workflow import dispatch,CART_ORDERED,CART_UNKNOWN,CART_PENDING
from website.integration.attendee_sessions import AttendeeSession
from website.presentation.registration import account_page
from lfc_foundation.security import SecretValue
from lfc_foundation.values import new_id

class Forms(HTMLParser):
    def __init__(self,html):
        super().__init__();self.forms={};self.current=None;self.feed(html.decode())
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="form":
            self.current={};self.forms[attrs["action"].split("/")[-1]]=self.current
        elif tag=="input" and self.current is not None and "name" in attrs:
            self.current[attrs["name"]]=attrs.get("value","")
    def handle_endtag(self,tag):
        if tag=="form":self.current=None

class Provider:
    def __init__(self,session):
        self.session=session;self.calls=[];self.state="confirmed"
    def command(self,token,name,body):
        self.calls.append((name,body))
        s=self.session
        if name=="history":return {"orders":[{"order_id":s.order_id,"state":self.state,"total_minor":0}]}
        if name=="checkout":return {"cart_id":s.cart_id,"order_id":s.order_id,"state":self.state}
        if name=="reserve":return {"status":"held","reservation_id":body["request_id"]}
        if name=="cart-create":return {"state":"created"}
        if name=="cart-add":return {"state":"added"}
        if name=="cart-remove":return {"state":"removed"}
        if name=="test-payment":return {"state":"captured"}
        if name=="badge-issue":return {"credential":"fixture"}
        raise AssertionError(name)

class CartForms(TestCase):
    def setUp(self):
        self.s=AttendeeSession(SecretValue(b"synthetic"),SecretValue(b"synthetic"),"csrf",1800000300)
        self.s.hold_ids=[new_id()]
        self.p=Provider(self.s);self.tier=new_id()
    def forms(self,state="confirmed"):
        s=self.s
        return Forms(account_page(s,{"orders":[{"order_id":s.order_id,"state":state,"total_minor":0}] if state else []},
            {"tiers":[{"tier_id":self.tier,"name":"Fixture","price_minor":0,"remaining":3,"eligibility":"verified-attendee"}]},
            {"profile":{"attendee_id":s.profile_id,"revision":0,"display_name":"Fixture"}},training_only=False,
            badge_rows=[{"hold_id":h,"quantity":1} for h in s.hold_ids] if state=="confirmed" else None)).forms
    def act(self,action,fields):return dispatch(self.p,self.s,action,fields)
    def test_old_page_never_dispatches_to_new_cart(self):
        old=self.forms();old["reserve"]=self.forms(None)["reserve"];pay=self.forms("pending")["test-payment"]
        before=self.s.cart_id
        self.assertEqual(self.act("new-cart",old["new-cart"]),"New cart ready.")
        self.assertNotEqual(self.s.cart_id,before)
        after=self.s.cart_id
        for action,fields in ((a,old[a]) for a in ("checkout","new-cart","reserve","badge")):
            with self.subTest(action=action):
                self.p.calls.clear()
                self.assertEqual(self.act(action,fields),"Cart changed. Refresh your account before retrying.")
                self.assertEqual(self.p.calls,[])
                self.assertEqual(self.s.cart_id,after)
        self.p.calls.clear()
        self.assertEqual(self.act("test-payment",pay),"Cart changed. Refresh your account before retrying.")
        self.assertEqual(self.p.calls,[])
    def test_current_checkout_retries_same_refs(self):
        self.p.state="expired";fields=self.forms()["checkout"]
        self.assertEqual(self.act("checkout",fields),"Order: expired")
        self.assertEqual(self.act("checkout",fields),"Order: expired")
        self.assertEqual(self.p.calls[0],self.p.calls[1])
        self.assertEqual(self.p.calls[0][1]["cart_id"],self.s.cart_id)
        self.assertEqual(self.p.calls[0][1]["order_id"],self.s.order_id)
    def test_every_cart_form_carries_exact_cart_id(self):
        rows=self.forms();rows["reserve"]=self.forms(None)["reserve"];rows["test-payment"]=self.forms("pending")["test-payment"]
        for a in ("checkout","new-cart","reserve","test-payment","badge"):
            self.assertEqual(rows[a]["cart_id"],self.s.cart_id)
    def test_open_cart_removal_exact_form_and_retry(self):
        hold=self.s.hold_ids[0];fields=self.forms(None)["cart-remove"]
        self.assertEqual(fields["cart_id"],self.s.cart_id)
        self.assertEqual(fields["hold_id"],hold)
        self.assertNotIn("cart-remove",self.forms("pending"))
        self.assertNotIn("cart-remove",self.forms("confirmed"))
        self.p.command=lambda *args:{"state":"not-found"}
        self.assertEqual(self.act("cart-remove",fields),"Cart removal not confirmed. Refresh or retry the same item.")
        self.assertEqual(self.s.hold_ids,[hold])
        self.p.command=Provider(self.s).command
        self.assertEqual(self.act("cart-remove",fields),"Cart item removed.")
        self.assertEqual(self.s.hold_ids,[])
        self.assertNotIn("cart-remove",self.forms(None))
        self.assertEqual(self.act("cart-remove",fields),"Cart item no longer listed. Refresh your account.")
    def test_training_removal_route_and_incomplete_history(self):
        from website.private_attendee_bench import POSTS
        self.assertIn("/attendee/cart-remove",POSTS)
        profile={"profile":{"attendee_id":self.s.profile_id,"revision":0,"display_name":"Fixture"}}
        complete=Forms(account_page(self.s,{"orders":[]},{"tiers":[]},profile,training_only=True)).forms
        self.assertEqual(complete["cart-remove"]["hold_id"],self.s.hold_ids[0])
        limited=Forms(account_page(self.s,{"orders":[],"truncated":True},{"tiers":[]},profile,training_only=True)).forms
        self.assertNotIn("cart-remove",limited)
    def test_remove_old_cart_or_unknown_reference_not_dispatched(self):
        fields=self.forms(None)["cart-remove"]
        self.assertEqual(self.act("cart-remove",{**fields,"hold_id":new_id()}),"Cart item no longer listed. Refresh your account.")
        self.assertEqual(self.p.calls,[])
        self.s.cart_id=new_id()
        self.assertEqual(self.act("cart-remove",fields),"Cart changed. Refresh your account before retrying.")
        self.assertEqual(self.p.calls,[])
    def test_missing_or_malformed_reference_denied_before_provider(self):
        fields=self.forms()["checkout"];fields.pop("cart_id",None)
        with self.assertRaises(ValueError):self.act("checkout",fields)
        with self.assertRaises(ValueError):self.act("checkout",{**fields,"cart_id":"invalid"})
        self.assertEqual(self.p.calls,[])
    def test_pending_cart_cannot_rotate(self):
        self.p.state="pending";before=self.s.cart_id
        self.assertEqual(self.act("new-cart",self.forms("pending")["new-cart"]),"Current cart/order has unresolved holds or payment.")
        self.assertEqual(self.s.cart_id,before)
    def test_checked_out_cart_has_no_reservation_form_and_old_form_is_safe(self):
        stale=self.forms(None)["reserve"];stale["quantity"]="1"
        for state in ("pending","confirmed","cancelled","expired"):
            with self.subTest(state=state):
                self.p.state=state;self.p.calls.clear()
                self.assertNotIn("reserve",self.forms(state))
                self.assertEqual(self.act("reserve",stale),CART_ORDERED)
                self.assertEqual([name for name,_ in self.p.calls],["history"])
    def test_limited_history_with_no_current_order_holds_reservation_and_rotation(self):
        stale=self.forms(None)["reserve"];stale["quantity"]="1"
        form=self.forms(None)["new-cart"]
        before=self.s.cart_id;self.s.hold_ids=[]
        self.p.command=lambda *args:{"orders":[],"truncated":True}
        self.assertEqual(self.act("reserve",stale),CART_UNKNOWN)
        self.assertEqual(self.act("new-cart",form),CART_UNKNOWN)
        self.assertEqual(self.s.cart_id,before)
        profile={"profile":{"attendee_id":self.s.profile_id,"revision":0,"display_name":"Fixture"}}
        html=account_page(self.s,{"orders":[],"truncated":True},
            {"tiers":[{"tier_id":self.tier,"name":"Fixture","price_minor":0,"remaining":3,"eligibility":"verified-attendee"}]},profile)
        self.assertIn(CART_UNKNOWN.encode(),html)
        self.assertNotIn("reserve",Forms(html).forms)
    def test_duplicate_or_invalid_order_observation_denies_reserve(self):
        stale=self.forms(None)["reserve"];stale["quantity"]="1"
        row={"order_id":self.s.order_id,"state":"confirmed","total_minor":0}
        for history in ({"orders":[row,row]},{"orders":[dict(row,state="unknown")]},{"orders":[],"truncated":"false"}):
            with self.subTest(history=history):
                self.p.command=lambda *args:history
                with self.assertRaises(ValueError):self.act("reserve",stale)
    def test_mismatched_checkout_response_is_not_success(self):
        self.p.command=lambda *args:{"state":"confirmed","cart_id":new_id(),"order_id":self.s.order_id}
        with self.assertRaises(ValueError):self.act("checkout",self.forms()["checkout"])
    def test_unacknowledged_add_keeps_exact_pending_and_blocks_checkout(self):
        self.s.hold_ids=[]
        self.p.state=None
        base=self.p.command
        self.p.command=lambda token,name,body: ({"orders":[]} if name=="history" else
            {"state":"added","unexpected":True} if name=="cart-add" else base(token,name,body))
        fields=self.forms(None)["reserve"];fields["quantity"]="1"
        self.assertIn("attachment not confirmed",self.act("reserve",fields))
        self.assertEqual(self.s.pending_hold_id,fields["request_id"])
        pending=self.forms(None)
        self.assertNotIn("reserve",pending);self.assertNotIn("checkout",pending);self.assertNotIn("new-cart",pending)
        self.assertEqual(pending["cart-recover"]["hold_id"],fields["request_id"])
        before=len(self.p.calls)
        for action in ("checkout","new-cart"):
            self.assertEqual(self.act(action,{"csrf":self.s.csrf,"cart_id":self.s.cart_id}),CART_PENDING)
        self.assertEqual(self.act("reserve",fields),CART_PENDING)
        with self.assertRaises(ValueError):
            self.act("cart-recover",{**pending["cart-recover"],"hold_id":new_id()})
        self.assertEqual(len(self.p.calls),before)
        self.p.command=lambda token,name,body:{"orders":[]} if name=="history" else base(token,name,body)
        self.assertEqual(self.act("cart-recover",pending["cart-recover"]),"Cart: added")
        self.assertEqual([name for name,_ in self.p.calls[before:]],["cart-create","cart-add"])
        self.assertEqual(self.s.hold_ids,[fields["request_id"]]);self.assertIsNone(self.s.pending_hold_id)
        with self.assertRaises(ValueError):self.act("cart-recover",pending["cart-recover"])

    def test_lost_cart_create_retains_recovery_and_stale_cart_is_denied(self):
        self.s.hold_ids=[]
        fields=self.forms(None)["reserve"];fields["quantity"]="1"
        base=self.p.command
        def lost(token,name,body):
            if name=="history":return {"orders":[]}
            if name=="cart-create":raise RuntimeError("Synthetic response loss")
            return base(token,name,body)
        self.p.command=lost
        with self.assertRaises(RuntimeError):self.act("reserve",fields)
        retry=self.forms(None)["cart-recover"]
        self.assertEqual(retry["hold_id"],fields["request_id"])
        self.assertEqual(self.act("cart-recover",{**retry,"cart_id":new_id()}),"Cart changed. Refresh your account before retrying.")
        self.assertEqual(self.s.pending_hold_id,retry["hold_id"])
        self.p.command=lambda token,name,body:{"orders":[]} if name=="history" else base(token,name,body)
        self.assertEqual(self.act("cart-recover",retry),"Cart: added")
        self.assertIsNone(self.s.pending_hold_id)

    def test_pending_removal_unknown_and_unattached_outcomes(self):
        self.s.pending_hold_id=new_id()
        fields=self.forms(None)["cart-remove"]
        self.assertEqual(fields["hold_id"],self.s.pending_hold_id)
        old=self.s.pending_hold_id
        base=self.p.command
        self.p.command=lambda token,name,body:{"state":"unavailable"} if name=="cart-remove" else base(token,name,body)
        self.assertIn("not confirmed",self.act("cart-remove",fields))
        self.assertEqual(self.s.pending_hold_id,old)
        self.p.command=lambda token,name,body:{"state":"not-found"} if name=="cart-remove" else base(token,name,body)
        self.assertIn("may remain held until expiry",self.act("cart-remove",fields))
        self.assertIsNone(self.s.pending_hold_id)
        self.assertNotIn(old,self.s.hold_ids)
        self.assertIn("checkout",self.forms(None))

    def test_pending_recovery_requires_complete_open_history_and_training_route(self):
        from website.private_attendee_bench import POSTS
        self.assertIn("/attendee/cart-recover",POSTS)
        self.s.pending_hold_id=new_id()
        form=self.forms(None)["cart-recover"]
        self.p.command=lambda *args:{"orders":[],"truncated":True}
        self.assertEqual(self.act("cart-recover",form),CART_UNKNOWN)
        self.assertEqual(self.s.pending_hold_id,form["hold_id"])
        self.p.command=Provider(self.s).command
        self.assertEqual(self.act("cart-recover",form),CART_ORDERED)
        profile={"profile":{"attendee_id":self.s.profile_id,"revision":0,"display_name":"Fixture"}}
        training=Forms(account_page(self.s,{"orders":[]},{"tiers":[]},profile,training_only=True)).forms
        self.assertEqual(training["cart-recover"]["hold_id"],self.s.pending_hold_id)
        self.assertNotIn("reserve",training)
if __name__=="__main__":main()
