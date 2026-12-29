"""Published public notice selection from a disposable Website schema2 fixture."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from uuid import UUID
import unittest

from lfc_foundation.data import LocalStore, StoreConfig
from website.editorial.store import migrate
from website.presentation.notices import notices, news_page

def uid(n):
    return str(UUID(int=n))

class PublicNoticePriority(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = LocalStore(StoreConfig(Path(self.temp.name) / "website", "LFC-Website", "test"))
        self.store.__enter__()
        self.addCleanup(self.store.__exit__, None, None, None)
        migrate(self.store)
        self.scope = SimpleNamespace(org_id=uid(1), event_id=uid(2))

    def seed(self, number, slug, title, timestamp, *, published=True, scope=None, draft_title=None):
        scope = scope or self.scope
        page = uid(1000 + number)
        with self.store.transaction() as db:
            db.execute("INSERT INTO editorial_pages VALUES(?,?,?,?,?,?)", (
                page, scope.org_id, scope.event_id, slug, 2 if draft_title else 1, 1 if published else None))
            db.execute("INSERT INTO editorial_revisions VALUES(?,?,?,?,?,?,?,?)", (
                page, 1, scope.org_id, scope.event_id, title, "Synthetic published copy", uid(10), timestamp))
            if draft_title:
                db.execute("INSERT INTO editorial_revisions VALUES(?,?,?,?,?,?,?,?)", (
                    page, 2, scope.org_id, scope.event_id, draft_title, "Synthetic draft", uid(10), timestamp + 10000))

    def test_active_public_notice_retained_before_news_limit(self):
        for i in range(101):
            self.seed(i, f"news-{i}", f"News {i}", 1000 + i)
        self.seed(200, "notice-old", "Venue update", 20)
        self.seed(201, "emergency-old", "Approved urgent announcement", 10)
        groups, limited = notices(self.store, self.scope)
        self.assertTrue(limited)
        self.assertEqual(groups["emergency"], [("emergency-old", "Approved urgent announcement")])
        self.assertEqual(groups["notice"], [("notice-old", "Venue update")])
        self.assertEqual(len(groups["news"]), 98)
        self.assertEqual(groups["news"][0], ("news-100", "News 100"))
        page = news_page(self.store, self.scope).decode("utf-8")
        self.assertLess(page.index("Approved urgent announcement"), page.index("Venue update"))
        self.assertLess(page.index("Venue update"), page.index("News 100"))
        self.assertIn("Some results omitted.", page)

    def test_exact_bound_and_stable_order_within_kind(self):
        for i in reversed(range(99)):
            self.seed(i, f"emergency-{i}", f"Urgent {i}", 100)
        self.seed(200, "notice-one", "Notice", 999)
        groups, limited = notices(self.store, self.scope)
        self.assertFalse(limited)
        self.assertEqual([slug for slug, _ in groups["emergency"]], [f"emergency-{i}" for i in range(99)])
        self.assertEqual(groups["notice"], [("notice-one", "Notice")])
        self.seed(201, "news-extra", "Newest news", 2000)
        groups, limited = notices(self.store, self.scope)
        self.assertTrue(limited)
        self.assertEqual(len(groups["emergency"]), 99)
        self.assertEqual(groups["notice"], [("notice-one", "Notice")])
        self.assertEqual(groups["news"], [])

    def test_only_public_selected_event_and_published_revision(self):
        self.seed(1, "emergency-current", "Approved text", 50, draft_title="Unpublished draft text")
        self.seed(2, "emergency-draft", "Unpublished notice", 999, published=False)
        self.seed(3, "emergency-other", "Other event", 999, scope=SimpleNamespace(org_id=uid(1), event_id=uid(3)))
        self.seed(4, "emergency-other-org", "Other organization", 999, scope=SimpleNamespace(org_id=uid(4), event_id=uid(2)))
        self.seed(5, "about-event", "Not a notice", 999)
        self.assertEqual(notices(self.store, self.scope), ({"news": [], "notice": [], "emergency": [("emergency-current", "Approved text")]}, False))
        page = news_page(self.store, self.scope).decode("utf-8")
        self.assertIn("Approved text", page)
        for text in ("Unpublished draft text", "Unpublished notice", "Other event", "Other organization", "Not a notice"):
            self.assertNotIn(text, page)

    def test_no_published_notices(self):
        groups, limited = notices(self.store, self.scope)
        self.assertEqual(groups, {"news": [], "notice": [], "emergency": []})
        self.assertFalse(limited)
        self.assertIn("No approved published announcements currently available.", news_page(self.store, self.scope).decode("utf-8"))

if __name__ == "__main__":
    unittest.main()
