"""Vendor directory standard GET form: offline HTML and actual request dispatch."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock,call
from website.presentation.applications import vendor_page,parse_vendor_query
from website.http_server import Handler

def fixture():
    return {"event_id":"fixture","vendors":[{"name":"Élan Artist","kind":"artist"},
            {"name":"Alpha & Art","kind":"artist"},{"name":"Alpha Dealer","kind":"dealer"}]}

class VendorServerFilter(unittest.TestCase):
    def test_standard_form_available_without_script(self):
        page=vendor_page(fixture())
        self.assertIn(b'<form method="get" action="/vendors" data-vendor-server-filter>',page)
        self.assertIn(b'name="q" maxlength="100"',page)
        self.assertIn(b'name="kind"',page)
        self.assertIn(b'3 published listings',page)

    def test_kind_and_name_combine(self):
        page=vendor_page(fixture(),"alpha","dealer")
        self.assertIn(b"Alpha Dealer",page)
        self.assertNotIn(b"Alpha &amp; Art",page)
        self.assertIn(b"1 of 3 published listings",page)
        self.assertIn(b'value="dealer" selected',page)
        self.assertNotIn(b'data-vendor-filter hidden',page)

    def test_canonical_name_equivalence(self):
        page=vendor_page(fixture(),"E\u0301LAN")
        self.assertIn("Élan Artist".encode(),page)
        self.assertNotIn(b"Alpha Dealer",page)

    def test_empty_and_no_match_differ(self):
        self.assertIn(b"No matching vendors (3 published listings)",vendor_page(fixture(),"unmatched"))
        self.assertIn(b"0 published listings",vendor_page({"vendors":[]},"unmatched"))
        self.assertNotIn(b"No matching vendors",vendor_page({"vendors":[]},"unmatched"))

    def test_refinement_and_clear_use_full_source(self):
        page=vendor_page(fixture(),"alpha","artist")
        self.assertIn(b'form method="get" action="/vendors" data-vendor-server-filter',page)
        self.assertIn(b'href="/vendors">Clear filters',page)
        self.assertIn(b'value="alpha"',page)
        self.assertIn(b"1 of 3",page)
        self.assertIn(b"3 published listings",vendor_page(fixture()))

    def test_query_value_is_escaped(self):
        page=vendor_page(fixture(),'"><panel>')
        self.assertIn(b'value="&quot;&gt;&lt;panel&gt;"',page)
        self.assertNotIn(b"<panel>",page)

    def test_query_bounds(self):
        self.assertEqual(parse_vendor_query("q=Alpha+Art&kind=dealer"),("Alpha Art","dealer"))
        self.assertEqual(parse_vendor_query(""),("",""))
        for q in ("q=a&q=b","kind=staff","q=a&scope=other","q=%00","q=%FF","q=%","q="+"a"*101,"q="+"a"*501):
            with self.subTest(raw=q[:15]),self.assertRaises(ValueError):parse_vendor_query(q)

    def test_actual_handler_current_scope_and_invalid_before_read(self):
        scope=object()
        provider=SimpleNamespace(scopes=[scope],projection=Mock(side_effect=[{"items":[]},fixture()]))
        handler=SimpleNamespace(path="/vendors?q=alpha&kind=artist",headers={},
              server=SimpleNamespace(attendee_login=None,assets={},staff_public=provider),
              respond=Mock(),_json=Mock())
        Handler.do_GET(handler)
        self.assertEqual(provider.projection.call_args_list,[call(scope),call(scope,"vendors")])
        status,raw,_=handler.respond.call_args.args
        self.assertEqual(status,200);self.assertIn(b"Alpha &amp; Art",raw)
        self.assertNotIn(b"Alpha Dealer",raw)
        provider.projection.reset_mock();handler.path="/vendors?q=a&q=b"
        Handler.do_GET(handler)
        handler._json.assert_called_once_with(400,{"code":"INVALID_FILTER"})
        provider.projection.assert_not_called()

if __name__=="__main__":unittest.main()
