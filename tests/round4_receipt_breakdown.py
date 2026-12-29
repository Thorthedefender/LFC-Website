"""Actual browser receipt renderer with synthetic owning contract payloads."""
import json
from importlib.resources import files
from types import SimpleNamespace
import unittest
from lfc_foundation.contracts import compile_contract,validate_payload
from website.presentation.registration import receipt_page

ORDER="11111111-1111-4111-8111-111111111111"
TIER="22222222-2222-4222-8222-222222222222"
HOLD="33333333-3333-4333-8333-333333333333"
CONTRACT=compile_contract(json.loads(files("website.integration").joinpath("reg-portal-v1.json").read_text()))


def payload(*,training=False,pending=False):
    amounts={"subtotal_minor":2400,"discount_minor":400,"tax_minor":200,"fee_minor":50,"total_minor":2250}
    if training:amounts={k:0 for k in amounts}
    line={"tier_id":TIER,"label":"Fixture <Weekend>","quantity":2,
          "subtotal_minor":amounts["subtotal_minor"],"discount_minor":amounts["discount_minor"],
          "total_minor":amounts["subtotal_minor"]-amounts["discount_minor"]}
    result={"order_id":ORDER,"status":"pending" if pending else "confirmed",
            "status_label":"Awaiting payment confirmation" if pending else "Registration confirmed",
            "payment_status":"pending" if pending else "not-required" if training else "captured",
            "receipt_available":not pending,"currency":"USD","items":[line],**amounts,
            "captured_minor":0 if pending else amounts["total_minor"],"refunded_minor":0,
            "net_paid_minor":0 if pending else amounts["total_minor"]}
    return result


def render(value,**kwargs):
    validate_payload(CONTRACT.operation("orderView").responses["200"],value)
    return receipt_page(value,**kwargs).decode()


class ReceiptBreakdown(unittest.TestCase):
    def test_received_line_quantity_and_money(self):
        result=render(payload())
        self.assertIn("Fixture &lt;Weekend&gt;",result)
        self.assertIn('<th scope="col">Quantity</th>',result)
        self.assertIn("<td>2</td>",result)
        self.assertIn("$20.00 USD",result)
        self.assertIn("Receipt line items",result)

    def test_exact_recorded_totals(self):
        result=render(payload())
        for label,amount in [("Subtotal","$24.00 USD"),("Discount","$4.00 USD"),
                             ("Tax","$2.00 USD"),("Fees","$0.50 USD"),("Total","$22.50 USD"),
                             ("Captured","$22.50 USD"),("Refunded","$0.00 USD"),("Net paid","$22.50 USD")]:
            self.assertIn(f"<dt>{label}</dt><dd>{amount}</dd>",result)

    def test_recorded_partial_refund_not_recomputed(self):
        value=payload()
        value.update(payment_status="refunded",refunded_minor=500,net_paid_minor=1750)
        result=render(value)
        self.assertIn("<dt>Refunded</dt><dd>$5.00 USD</dd>",result)
        self.assertIn("<dt>Net paid</dt><dd>$17.50 USD</dd>",result)

    def test_pending_not_presented_as_receipt(self):
        result=render(payload(pending=True))
        self.assertIn("Receipt not yet available.",result)
        self.assertNotIn("Receipt line items",result)
        self.assertNotIn("<dt>Captured</dt>",result)

    def test_training_zero_and_unchanged_badge_forms(self):
        result=render(payload(training=True),training_only=True,
                      lines={"order_id":ORDER,"state":"confirmed","lines":[{"hold_id":HOLD,"quantity":2}]},
                      session=SimpleNamespace(csrf="fixture"))
        self.assertIn("<dt>Net paid</dt><dd>$0.00 USD</dd>",result)
        self.assertEqual(result.count('action="/attendee/order-badge"'),2)
        self.assertIn('name="slot" value="2"',result)

    def test_no_line_items_explicit(self):
        value=payload(training=True);value["items"]=[]
        self.assertIn("No recorded receipt line items.",render(value))


if __name__=="__main__":unittest.main()
