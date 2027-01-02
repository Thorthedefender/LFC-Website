"""Exact public catalog identity and attendee eligibility presentation."""
from importlib.resources import files
import json
from types import SimpleNamespace
import unittest
from website.editorial.authority import Scope
from website.integration.registration import RegistrationClient
from website.presentation.registration import catalog_page, account_page

ORG="11111111-1111-4111-8111-111111111111"
EVENT="22222222-2222-4222-8222-222222222222"
A="33333333-3333-4333-8333-333333333333"
B="44444444-4444-4444-8444-444444444444"

def tier(ref=A, *, price=0, eligibility="verified-attendee"):
    return {"tier_id":ref,"name":"Weekend <TEST>","price_minor":price,
            "currency":"USD","remaining":2,"eligibility":eligibility}

def read(*tiers):
    client=object.__new__(RegistrationClient)
    client.scope=Scope(ORG,EVENT)
    client.manifest=json.loads(files("website.integration").joinpath("reg-registration-v1.json").read_text())
    body={"org_id":ORG,"event_id":EVENT,"as_of":"2027-01-15T00:00:00.000Z","tiers":list(tiers)}
    client.client=SimpleNamespace(request=lambda *args,**kwargs:SimpleNamespace(value=body))
    return client.catalog()

class CatalogIdentity(unittest.TestCase):
    def test_duplicate_exact_tier_denied(self):
        with self.assertRaises(ValueError):read(tier(),tier())

    def test_conflicting_duplicate_free_and_paid_denied(self):
        with self.assertRaises(ValueError):read(tier(),tier(price=1250))

    def test_unknown_eligibility_denied(self):
        with self.assertRaises(ValueError):read(tier(eligibility="unknown"))

    def test_valid_same_name_exact_refs_and_requirements(self):
        view=read(tier(),tier(B,eligibility="terms-v1"))
        session=SimpleNamespace(csrf="synthetic",order_id=None,cart_id="77777777-7777-4777-8777-777777777777",hold_ids=[],pending_hold_id=None)
        profile={"profile":{"attendee_id":EVENT,"revision":1,"display_name":"Synthetic"}}
        for body in (catalog_page(view),account_page(session,{"orders":[]},view,profile)):
            self.assertIn(A.encode(),body)
            self.assertIn(B.encode(),body)
            self.assertIn(b"Verified attendee required",body)
            self.assertIn(b"Registration terms required",body)
            self.assertIn(b"Weekend &lt;TEST&gt;",body)
        self.assertEqual(view["tiers"],[tier(),tier(B,eligibility="terms-v1")])

    def test_empty_catalog_accepted(self):
        self.assertEqual(read()["tiers"],[])

if __name__=="__main__":unittest.main()
