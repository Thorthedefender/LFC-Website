"""Actual public search projection with configured event and Website2 fixtures."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import UUID
import unittest

from lfc_foundation.data import LocalStore, StoreConfig
from website.editorial.store import migrate
from website.presentation.discovery import records, search_page, sitemap

def uid(n):
    return str(UUID(int=n))

class PublicStaffFixture:
    def __init__(self, scopes, unavailable=()):
        self.scopes = scopes
        self.unavailable = unavailable
        self.calls = []

    def projection(self, scope, kind="program"):
        self.calls.append((scope, kind))
        if scope in self.unavailable:
            raise RuntimeError("fixture unavailable")
        label = "First" if scope == self.scopes[0] else "Second"
        if kind == "program":
            return {"items": [{"title": label + " panel", "summary": "Public program"}]}
        return {"vendors": [{"name": label + " vendor", "kind": "dealer"}]}

class PublicDiscoveryScope(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = LocalStore(StoreConfig(Path(temp.name) / "website", "LFC-Website", "test"))
        self.store.__enter__()
        self.addCleanup(self.store.__exit__, None, None, None)
        migrate(self.store)
        self.first = SimpleNamespace(org_id=uid(1), event_id=uid(2))
        self.second = SimpleNamespace(org_id=uid(3), event_id=uid(4))

    def seed(self, scope, n, slug, title, *, published=True):
        page = uid(100+n)
        with self.store.transaction() as db:
            db.execute("INSERT INTO editorial_pages VALUES(?,?,?,?,?,?)", (
                page, scope.org_id, scope.event_id, slug, 1, 1 if published else None))
            db.execute("INSERT INTO editorial_revisions VALUES(?,?,?,?,?,?,?,?)", (
                page, 1, scope.org_id, scope.event_id, title, "Public fixture", uid(10), 1))

    def test_secondary_listings_have_exact_scoped_routes(self):
        self.seed(self.first, 1, "first-info", "First editorial")
        self.seed(self.second, 2, "second-info", "Second editorial")
        self.seed(self.second, 3, "second-draft", "Unpublished draft", published=False)
        provider = PublicStaffFixture((self.first, self.second))
        entries, partial = records(self.store, provider)
        self.assertIn(("/schedule", "First panel", "Public program"), entries)
        self.assertIn(("/vendors", "First vendor", "dealer"), entries)
        root=f"/events/{self.second.org_id}/{self.second.event_id}"
        self.assertIn((root+"/schedule","Second panel","Public program"),entries)
        self.assertIn((root+"/vendors","Second vendor","dealer"),entries)
        self.assertFalse(any(title=="Unpublished draft" or (path in ("/schedule","/vendors") and title.startswith("Second")) for path,title,_ in entries))
        self.assertIn((f"/events/{self.second.org_id}/{self.second.event_id}/pages/second-info",
                       "Second editorial", "Public fixture"), entries)
        self.assertFalse(partial)
        self.assertIn((self.second, "vendors"), provider.calls)
        page = search_page("Second", entries, partial).decode()
        self.assertIn("Second editorial", page)
        self.assertIn('href="'+root+'/schedule">Second panel',page)
        self.assertIn('href="'+root+'/vendors">Second vendor',page)
        self.assertNotIn("Some public content unavailable or omitted.",page)
        self.assertIn((root+"/schedule").encode(),sitemap("https://example.invalid",entries))

    def test_single_event_projection_complete_and_links_match(self):
        self.seed(self.first, 1, "first-info", "First editorial")
        provider = PublicStaffFixture((self.first,))
        entries, partial = records(self.store, provider)
        self.assertFalse(partial)
        page = search_page("First", entries, partial).decode()
        self.assertIn('href="/schedule">First panel', page)
        self.assertIn('href="/vendors">First vendor', page)
        self.assertIn("Showing all 3 matching indexed results.", page)
        self.assertIn(b"/pages/first-info", sitemap("https://example.invalid", entries))

    def test_unavailable_primary_does_not_promote_secondary(self):
        self.seed(self.first, 1, "first-info", "First editorial")
        self.seed(self.second, 2, "second-info", "Second editorial")
        provider = PublicStaffFixture((self.first, self.second), unavailable=(self.first,))
        entries, partial = records(self.store, provider)
        self.assertTrue(partial)
        self.assertFalse(any(title in ("First panel", "First vendor", "First editorial") for _,title,_ in entries))
        root=f"/events/{self.second.org_id}/{self.second.event_id}"
        self.assertIn((root+"/schedule","Second panel","Public program"),entries)
        self.assertIn((root+"/vendors","Second vendor","dealer"),entries)
        self.assertTrue(any(title == "Second editorial" for _,title,_ in entries))

    def test_search_result_bound_reported_without_false_full_coverage(self):
        rows = [("/schedule", f"Matching result {i}", "Fixture") for i in range(51)]
        exact = search_page("matching", rows[:50], False).decode()
        self.assertIn("Showing all 50 matching indexed results.", exact)
        limited = search_page("matching", rows, True).decode()
        self.assertIn("Showing 50 of 51 matching indexed results.", limited)
        self.assertIn("Some public content unavailable or omitted.", limited)
        self.assertNotIn("Matching result 50", limited)

    def test_empty_partial_search_status_distinct(self):
        page = search_page("none", [], True).decode()
        self.assertIn("No matching indexed published content.", page)
        self.assertIn("Some public content unavailable or omitted.", page)

class PublicDiscoveryKeyword(unittest.TestCase):
    rows = [
        ("/schedule", "Café artists", "Evening workshop in Hall A"),
        ("/schedule", "Morning workshop", "Hall B"),
        ("/vendors", "Café dealer", "Published vendor"),
    ]

    def test_terms_span_title_and_body_in_any_order(self):
        raw = search_page("workshop café", self.rows, False).decode()
        self.assertIn("Café artists", raw)
        self.assertNotIn("Morning workshop", raw)
        self.assertNotIn("Café dealer", raw)
        self.assertIn("Showing all 1 matching indexed result.", raw)

    def test_unicode_normalization_preserves_original_display(self):
        raw = search_page("CAFE\u0301", self.rows, False).decode()
        self.assertIn("Café artists", raw)
        self.assertIn("Café dealer", raw)
        self.assertIn("Showing all 2 matching indexed results.", raw)

    def test_multiple_whitespace_and_case(self):
        raw = search_page("  HALL   WORKSHOP  ", self.rows, False).decode()
        self.assertIn("Café artists", raw)
        self.assertIn("Morning workshop", raw)
        self.assertNotIn("Café dealer", raw)

    def test_clear_search_only_when_terms_entered(self):
        raw = search_page("café", self.rows, False).decode()
        self.assertIn('href="/search">Clear search', raw)
        blank = search_page("   ", self.rows, False).decode()
        self.assertNotIn("Clear search", blank)
        self.assertIn("Enter a public search term.", blank)

    def test_results_keep_index_order_and_partial_status(self):
        raw = search_page("café", self.rows, True).decode()
        self.assertLess(raw.index("Café artists"), raw.index("Café dealer"))
        self.assertIn("Some public content unavailable or omitted.", raw)

    def test_handler_public_search_matches_multiple_terms(self):
        from unittest.mock import Mock
        from website.http_server import Handler
        primary = SimpleNamespace(org_id=uid(1), event_id=uid(2))
        provider = PublicStaffFixture((primary,))
        handler = SimpleNamespace(
            path="/search?q=program+first", headers={},
            server=SimpleNamespace(attendee_login=None, assets={}, store_root=None, staff_public=provider),
            respond=Mock(), _json=Mock())
        Handler.do_GET(handler)
        status, raw, _ = handler.respond.call_args.args
        self.assertEqual(status, 200)
        self.assertIn(b"First panel", raw)
        self.assertNotIn(b"First vendor", raw)

if __name__ == "__main__":
    unittest.main()
