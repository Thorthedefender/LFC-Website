"""Exact synthetic refund request receipt at the existing browser form boundary."""
import unittest
from types import SimpleNamespace
from lfc_foundation.values import new_id,parse_id
from website.presentation.console import console_page
from website.integration.console_workflow import invoke_form
from round4_application_receipts import Forms


class RefundRequestView(unittest.TestCase):
    def setUp(self):
        self.session=SimpleNamespace(csrf="fixture",token=object(),scope=object(),reg_token=object(),desk=None)
        self.context={"scope_hints":["reg.refund.request"],"event_label":"Synthetic event","role":"fixture-admin"}
        self.calls=[];self.result={"delivery":"responded","result":{"status":"requested"}}
        self.client=SimpleNamespace(call=self.call)
        self.form={"csrf":"fixture","command":"desk-refund-request","request_id":new_id(),"payment_id":new_id(),"amount_minor":"400"}
    def call(self,*args):
        self.calls.append(args);return self.result
    def page(self,result=None):
        return console_page(self.session,self.context,"desk",result)
    def submit(self,form=None):
        return invoke_form(self.client,self.session,"desk",form or self.form)

    def test_form_generates_editable_reference_and_exact_bounds(self):
        forms=Forms(self.page()).forms
        refund=forms["desk-refund-request"]
        self.assertEqual(str(parse_id(refund["request_id"]["value"])),refund["request_id"]["value"])
        self.assertNotIn("readonly",refund["request_id"])
        self.assertEqual(refund["payment_id"]["maxlength"],"36")
        self.assertEqual(refund["amount_minor"]["min"],"1")
        self.assertEqual(refund["amount_minor"]["max"],"999999999999999")
        self.assertIn(b"Save the request reference",self.page())
        self.assertNotIn("desk-refund-approve",forms)
        self.assertNotIn("desk-refund-execute",forms)

    def test_actual_receipt_state_and_retained_input(self):
        for status in ("requested","approved","submitted","settled"):
            with self.subTest(status=status):
                self.result={"delivery":"responded","result":{"status":status}}
                html=self.page(self.submit())
                self.assertIn(b'aria-label="Synthetic refund request receipt"',html)
                self.assertIn(self.form["request_id"].encode(),html)
                self.assertIn(b"<strong>"+status.encode()+b"</strong>",html)
                self.assertIn(b"Recorded state, not authorization",html)
                self.assertIn(b"$4.00 USD",html)
                fields=Forms(html).forms["desk-refund-request"]
                for key in ("request_id","payment_id","amount_minor"):
                    self.assertEqual(fields[key]["value"],self.form[key])
                body=self.calls[-1][3]
                self.assertEqual(body["action"],"refund-request")
                self.assertEqual(body["resource"],self.form["request_id"])
                self.assertEqual(body["body"],{"payment_id":self.form["payment_id"],"amount_minor":400})

    def test_unconfirmed_delivery_never_claims_status(self):
        for delivery in ("pending","unknown","rejected","conflict"):
            with self.subTest(delivery=delivery):
                self.result={"delivery":delivery}
                html=self.page(self.submit())
                self.assertIn(b"No owning refund state confirmed",html)
                self.assertIn(self.form["request_id"].encode(),html)
                self.assertNotIn(b"<strong>settled</strong>",html)

    def test_owning_conflict_and_unavailable_explicit(self):
        for status in ("conflict","unavailable"):
            self.result={"delivery":"responded","result":{"status":status}}
            html=self.page(self.submit())
            self.assertIn(b"No new refund request confirmed",html)
            self.assertIn(self.form["request_id"].encode(),html)

    def test_invalid_reference_and_amount_not_sent(self):
        for key,value in (("request_id","not-an-id"),("payment_id","not-an-id"),("amount_minor","0"),("amount_minor","-1"),("amount_minor","1000000000000000")):
            with self.subTest(key=key,value=value):
                with self.assertRaises(ValueError):self.submit({**self.form,key:value})
        self.assertEqual(self.calls,[])

    def test_contradictory_envelopes_rejected(self):
        for envelope in ({"delivery":"unknown","result":{"status":"settled"}},{"delivery":"responded"},
                         {"delivery":"responded","result":{"status":"paid"}},
                         {"delivery":"responded","result":{"status":"settled","private":"unexpected"}},
                         {"delivery":"other"}):
            with self.subTest(envelope=envelope):
                self.result=envelope
                with self.assertRaises(RuntimeError):self.submit()

if __name__=="__main__":unittest.main()
