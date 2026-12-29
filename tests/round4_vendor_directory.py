"""Vendor directory progressive enhancement markup from actual public renderer."""
import unittest
from website.presentation.applications import vendor_page

def fixture():
    return {"event_id":"fixture","vendors":[{"name":"Alpha & Art","kind":"artist"},{"name":"Bravo Dealer","kind":"dealer"}]}

class DirectoryMarkup(unittest.TestCase):
    def test_filter_controls_and_fallback(self):
        page=vendor_page(fixture()).decode()
        for marker in ('data-vendor-directory','data-vendor-filter hidden','data-vendor-search','data-vendor-kind-filter',
                       'data-vendor-reset','data-vendor-status role="status"','<label for="vendor-search">'):
            self.assertIn(marker,page)
        self.assertIn("Alpha &amp; Art",page);self.assertIn("Bravo Dealer",page)
        self.assertIn("2 published listings",page)
    def test_fixed_group_markers(self):
        page=vendor_page(fixture()).decode()
        self.assertIn('data-vendor-group="dealer"',page);self.assertIn('data-vendor-group="artist"',page)
        self.assertEqual(page.count('data-vendor-entry'),2)
    def test_empty_group_distinct(self):
        page=vendor_page({"vendors":[]}).decode()
        self.assertIn("0 published listings",page);self.assertEqual(page.count("No approved published listings."),2)

if __name__=="__main__":unittest.main()
