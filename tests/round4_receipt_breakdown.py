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
        value.update(payment_status="captured",refunded_minor=500,net_paid_minor=1750)
        result=render(value)
        self.assertIn("<dt>Refunded</dt><dd>$5.00 USD</dd>",result)
        self.assertIn("<dt>Net paid</dt><dd>$17.50 USD</dd>",result)

    def test_full_refund(self):
        value=payload()
        value.update(payment_status="refunded",refunded_minor=2250,net_paid_minor=0)
        self.assertIn("<dt>Net paid</dt><dd>$0.00 USD</dd>",render(value))

    def test_receipt_claim_requires_confirmed_order(self):
        value=payload()
        value.update(status="pending",status_label="Awaiting payment confirmation")
        with self.assertRaisesRegex(ValueError,"INCONSISTENT_RECEIPT"):
            render(value)

    def test_payment_arithmetic_and_states(self):
        for changes in (
            {"payment_status":"refunded","refunded_minor":500,"net_paid_minor":1750},
            {"payment_status":"captured","refunded_minor":2250,"net_paid_minor":0},
            {"payment_status":"not-required"},
            {"payment_status":"pending"},
            {"captured_minor":2000,"net_paid_minor":2000},
            {"refunded_minor":2300,"net_paid_minor":0},
            {"net_paid_minor":2000},
            {"total_minor":2249},
            {"discount_minor":2500},
        ):
            with self.subTest(changes=changes),self.assertRaisesRegex(ValueError,"INCONSISTENT_RECEIPT"):
                render({**payload(),**changes})

    def test_line_arithmetic_and_totals(self):
        for changes in ({"total_minor":1999},{"discount_minor":2500},
                        {"subtotal_minor":2500,"total_minor":2100}):
            value=payload()
            value["items"][0].update(changes)
            with self.subTest(changes=changes),self.assertRaisesRegex(ValueError,"INCONSISTENT_RECEIPT"):
                render(value)

    def test_requested_order_bound_to_provider_response(self):
        from website.integration.registration import RegistrationClient
        client=object.__new__(RegistrationClient)
        client.portal_call=lambda *args:payload()
        self.assertEqual(client.receipt(None,None,ORDER)["order_id"],ORDER)
        with self.assertRaisesRegex(ValueError,"INVALID_RECEIPT_ORDER"):
            client.receipt(None,None,HOLD)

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

    def badge_result(self,value,lines):
        return render(value,lines=lines,session=SimpleNamespace(csrf="fixture"))

    def test_different_order_observation_cannot_show_badge_actions(self):
        result=self.badge_result(payload(),{"order_id":HOLD,"state":"confirmed","lines":[{"hold_id":TIER,"quantity":2}]})
        self.assertIn("Badge choices unavailable; refresh this order.",result)
        self.assertNotIn('action="/attendee/order-badge"',result)

    def test_changed_order_state_holds_badge_choices(self):
        for value,state in ((payload(pending=True),"confirmed"),(payload(),"pending")):
            with self.subTest(state=state):
                result=self.badge_result(value,{"order_id":ORDER,"state":state,"lines":[{"hold_id":HOLD,"quantity":2}]})
                self.assertIn("Badge choices unavailable; refresh this order.",result)
                self.assertNotIn('action="/attendee/order-badge"',result)

    def test_duplicate_hold_and_mismatched_quantities_hold_badges(self):
        cases=([{"hold_id":HOLD,"quantity":1}],
               [{"hold_id":HOLD,"quantity":1},{"hold_id":HOLD,"quantity":1}],
               [{"hold_id":HOLD,"quantity":True}],
               [])
        for lines in cases:
            with self.subTest(lines=lines):
                result=self.badge_result(payload(),{"order_id":ORDER,"state":"confirmed","lines":lines})
                self.assertIn("Badge choices unavailable; refresh this order.",result)
                self.assertNotIn('action="/attendee/order-badge"',result)

    def test_receipt_refund_cannot_present_badge_choices(self):
        for payment,amount in (("captured",500),("refunded",2250)):
            value=payload();value.update(payment_status=payment,refunded_minor=amount,net_paid_minor=2250-amount)
            result=self.badge_result(value,{"order_id":ORDER,"state":"confirmed","lines":[{"hold_id":HOLD,"quantity":2}]})
            self.assertIn("Registration-System must review admission after a refund.",result)
            self.assertNotIn('action="/attendee/order-badge"',result)

    def test_consistent_pending_order_never_offers_badges(self):
        result=self.badge_result(payload(pending=True),{"order_id":ORDER,"state":"pending","lines":[{"hold_id":HOLD,"quantity":2}]})
        self.assertNotIn('action="/attendee/order-badge"',result)
        self.assertNotIn("Badge choices unavailable; refresh this order.",result)

    def test_current_badge_shortcut_requires_two_coherent_owning_observations(self):
        from website.integration.receipt_review import confirmed_badge_rows
        from website.presentation.registration import account_page
        from website.integration.attendee_sessions import AttendeeSession
        session=AttendeeSession(None,None,"fixture",1800000300,order_id=ORDER,hold_ids=[TIER])
        session.reg_session=SimpleNamespace(reveal_text=lambda:"fixture")
        profile={"profile":{"attendee_id":session.profile_id,"display_name":"Fixture","revision":0}}
        history={"orders":[{"order_id":ORDER,"state":"confirmed","total_minor":2250}],"truncated":False}
        rows={"order_id":ORDER,"state":"confirmed","lines":[{"hold_id":HOLD,"quantity":2}]}
        provider=SimpleNamespace(receipt=lambda *args:payload(),command=lambda *args:rows)
        choices=confirmed_badge_rows(provider,session,ORDER)
        self.assertEqual(choices,rows["lines"])
        page=account_page(session,history,{"tiers":[]},profile,badge_rows=choices).decode()
        self.assertIn('name="hold_id" value="'+HOLD+'"',page)
        self.assertNotIn('name="hold_id" value="'+TIER+'"',page)
        self.assertEqual(session.hold_ids,[TIER])
        self.assertNotIn('action="/attendee/badge"',account_page(session,history,{"tiers":[]},profile).decode())
        for invalid in (dict(rows,order_id=TIER),dict(rows,state="pending"),
                        dict(rows,lines=[{"hold_id":HOLD,"quantity":1}])):
            provider.command=lambda *args:invalid
            self.assertIsNone(confirmed_badge_rows(provider,session,ORDER))
        provider.command=lambda *args:rows
        provider.receipt=lambda *args:dict(payload(),refunded_minor=500,net_paid_minor=1750)
        self.assertIsNone(confirmed_badge_rows(provider,session,ORDER))
        provider.receipt=lambda *args:payload(pending=True)
        self.assertIsNone(confirmed_badge_rows(provider,session,ORDER))

    def test_no_line_items_explicit(self):
        value=payload(training=True);value["items"]=[]
        self.assertIn("No recorded receipt line items.",render(value))


if __name__=="__main__":unittest.main()
