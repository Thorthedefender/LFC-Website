"""Usable exact submission forms, receipt identities, and no inferred success."""
import unittest
from html.parser import HTMLParser
from types import SimpleNamespace
from lfc_foundation.values import parse_id,new_id
from website.presentation.console import console_page
from website.integration.console_workflow import invoke_form

class Forms(HTMLParser):
    def __init__(self,html):
        super().__init__();self.forms={};self.current=None;self.feed(html.decode())
    def handle_starttag(self,tag,attrs):
        v=dict(attrs)
        if tag=="form":self.current={}
        elif tag in ("input","select","textarea") and self.current is not None and "name" in v:self.current[v["name"]]=v
    def handle_endtag(self,tag):
        if tag=="form" and self.current is not None:
            if "command" in self.current:self.forms[self.current["command"]["value"]]=self.current
            self.current=None

class ApplicationReceipts(unittest.TestCase):
    def setUp(self):
        self.session=SimpleNamespace(csrf="fixture",token=object(),scope=object(),reg_token=None)
        self.context={"scope_hints":["staff.shift.read"],"event_label":"Synthetic event","role":"volunteer"}
        self.submitted=[];self.result={"state":"pending"}
        self.client=SimpleNamespace(call=self.call)
    def call(self,*args):
        self.submitted.append(args);return self.result
    def render(self,result=None):return console_page(self.session,self.context,"applications",result)
    def test_form_reference_and_limits(self):
        page=self.render()
        forms=Forms(page).forms
        panel=forms["panel-apply"];vendor=forms["vendor-apply"]
        for form in (panel,vendor):
            self.assertEqual(str(parse_id(form["application"]["value"])),form["application"]["value"])
            self.assertNotIn("readonly",form["application"])
        self.assertNotEqual(panel["application"]["value"],vendor["application"]["value"])
        self.assertEqual(panel["minutes"]["min"],"15");self.assertEqual(panel["minutes"]["max"],"180")
        self.assertEqual(vendor["booths"]["min"],"1");self.assertEqual(vendor["booths"]["max"],"10")
        self.assertIn(b"Reuse the same reference",page)
        self.assertIn(b"not a payment or booth confirmation",page)
    def test_exact_application_receipt(self):
        ref=new_id()
        fields={"csrf":"fixture","command":"panel-apply","application":ref,"title":"Synthetic panel","description":"Fixture only","minutes":"60"}
        reply=invoke_form(self.client,self.session,"applications",fields)
        self.assertEqual(self.submitted[0][3],{"application":ref,"title":"Synthetic panel","description":"Fixture only","minutes":60})
        html=self.render(reply)
        self.assertIn(b'aria-label="Application receipt"',html)
        self.assertIn(ref.encode(),html)
        self.assertIn(b"pending",html)
        self.assertIn(b"not a scheduled panel",html)
    def test_changed_submission_reports_conflict(self):
        ref=new_id();self.result={"state":"conflict"}
        fields={"csrf":"fixture","command":"vendor-apply","application":ref,"pool":new_id(),"name":"Synthetic booth","kind":"artist","booths":"2"}
        html=self.render(invoke_form(self.client,self.session,"applications",fields))
        self.assertIn(ref.encode(),html);self.assertIn(b"conflict",html);self.assertIn(b"No new submission confirmed",html)
    def test_invalid_reference_not_sent(self):
        fields={"csrf":"fixture","command":"panel-apply","application":"not-a-reference","title":"Synthetic","description":"Fixture","minutes":"60"}
        with self.assertRaises(ValueError):invoke_form(self.client,self.session,"applications",fields)
        self.assertEqual(self.submitted,[])
    def test_invalid_response_not_success(self):
        fields={"csrf":"fixture","command":"panel-apply","application":new_id(),"title":"Synthetic","description":"Fixture","minutes":"60"}
        self.result={"state":"paid"}
        with self.assertRaises(RuntimeError):invoke_form(self.client,self.session,"applications",fields)
if __name__=="__main__":unittest.main()
