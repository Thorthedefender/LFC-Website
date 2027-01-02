"""Actual attendee catalog/account presentation using synthetic business data."""
from html.parser import HTMLParser
from types import SimpleNamespace
import unittest
from website.presentation.registration import account_page, catalog_page

class Page(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.tags=[]
        self.feed(raw.decode())
    def quantities(self):
        return [int(attrs["max"]) for tag,attrs in self.tags
                if tag=="input" and attrs.get("name")=="quantity"]
    def handle_starttag(self,tag,attrs):
        self.tags.append((tag,dict(attrs)))

def tier(name, remaining, price=0):
    return {"name":name,"remaining":remaining,"price_minor":price,
            "tier_id":"11111111-1111-4111-8111-111111111111","eligibility":"verified-attendee"}

def page(tiers, *, training=True, profile=True):
    session=SimpleNamespace(csrf="synthetic-form-value", order_id=None, cart_id="77777777-7777-4777-8777-777777777777", hold_ids=[],pending_hold_id=None)
    current={"attendee_id":"22222222-2222-4222-8222-222222222222","revision":1,"display_name":"Synthetic attendee"} if profile else None
    return account_page(session,{"orders":[]},{"tiers":tiers},{"profile":current},training_only=training)

class TicketQuantityViews(unittest.TestCase):
    def test_small_remaining_caps_quantity(self):
        result=page([tier("Training admission",2)])
        self.assertEqual(Page(result).quantities(),[2])
        self.assertIn(b"Up to 2 tickets per request",result)

    def test_single_remaining(self):
        result=page([tier("Last ticket",1)])
        self.assertEqual(Page(result).quantities(),[1])
        self.assertIn(b"Up to 1 ticket per request",result)

    def test_large_remaining_keeps_ten_limit(self):
        result=page([tier("Training admission",32)])
        self.assertEqual(Page(result).quantities(),[10])
        self.assertIn(b"Up to 10 tickets per request",result)

    def test_sold_out_has_no_reservation_form(self):
        result=page([tier("Training admission",0)])
        self.assertEqual(Page(result).quantities(),[])
        self.assertIn(b"Currently no tickets available",result)
        self.assertNotIn(b"Reserve and add to cart",result)

    def test_mixed_tiers_each_own_limit(self):
        result=page([tier("Sold out",0),tier("Few left",3),tier("Plenty",20)])
        self.assertEqual(Page(result).quantities(),[3,10])
        self.assertEqual(result.count(b"Currently no tickets available"),1)

    def test_empty_catalog_and_history(self):
        result=page([])
        self.assertIn(b"No tickets currently listed.",result)
        self.assertIn(b"No orders yet.",result)
        self.assertEqual(Page(result).quantities(),[])

    def test_public_catalog_sold_out(self):
        result=catalog_page({"tiers":[tier("Training admission",0)]},training_only=True)
        self.assertIn(b"Remaining: 0",result)
        self.assertIn(b"Currently no tickets available",result)

    def test_priced_fixture_quantity_same_bound(self):
        result=page([tier("Standard test ticket",4,1234)],training=False)
        self.assertEqual(Page(result).quantities(),[4])
        self.assertIn(b"$12.34 USD",result)

if __name__=="__main__":
    unittest.main()
