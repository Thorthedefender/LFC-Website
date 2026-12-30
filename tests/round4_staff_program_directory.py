"""Synthetic, display-only checks for the existing Staff program panel."""
import unittest
from types import SimpleNamespace
from website.integration.program_workspace import program, ProgramReview
from website.presentation.program import panel


def ident(n):
    return f"00000000-0000-4000-8000-{n:012x}"


def sample():
    def item(n, app, room, start, end, state, revision):
        return {"id": ident(n), "application_id": ident(app), "room_id": ident(room),
                "starts_at": start, "ends_at": end, "state": state, "revision": revision}
    return {
        "rooms": [{"id": ident(n), "name": "Fixture <room>", "capacity": 45} for n in (1, 2)],
        "applications": [{"id": ident(n), "title": "Fixture <panel>", "state": "approved", "minutes": 60} for n in (11, 12, 13)],
        "items": [
            item(23, 13, 2, "2027-01-16T09:00:00.000Z", "2027-01-16T10:00:00.000Z", "cancelled", 4),
            item(22, 12, 2, "2027-01-15T23:30:00.000Z", "2027-01-16T00:30:00.000Z", "published", 2),
            item(21, 11, 1, "2027-01-15T23:30:00.000Z", "2027-01-16T00:30:00.000Z", "scheduled", 0)
        ],
        "truncated": False,
    }


class ProgramDirectory(unittest.TestCase):
    def render(self, raw=None, *, state=None):
        return panel(SimpleNamespace(program=state, csrf="test-csrf", reg_token=None),
                     "program", program(sample() if raw is None else raw), 100)

    def test_exact_distinct_room_and_application_references(self):
        html = self.render()
        for n in (1, 2):
            self.assertIn("room reference: " + ident(n), html)
        for n in (11, 12, 13):
            self.assertIn("application reference: " + ident(n), html)
        self.assertIn("Rooms shown: 2", html)
        self.assertIn("Applications shown: 3", html)

    def test_chronological_day_groups_and_tie_break(self):
        html = self.render()
        self.assertIn("Schedule items shown: 3", html)
        self.assertIn("2027-01-15 UTC (2 shown)", html)
        self.assertIn("2027-01-16 UTC (1 shown)", html)
        indices = [html.index("item reference: " + ident(n)) for n in (21, 22, 23)]
        self.assertEqual(indices, sorted(indices))

    def test_exact_span_state_revision_and_escaping(self):
        html = self.render()
        self.assertIn("2027-01-15T23:30:00.000Z to 2027-01-16T00:30:00.000Z", html)
        self.assertIn("published · revision 2", html)
        self.assertIn("cancelled · revision 4", html)
        self.assertIn("Fixture &lt;panel&gt;", html)
        self.assertNotIn("Fixture <room>", html)

    def test_limited_missing_reference_is_explicit_and_no_target_forms(self):
        raw = sample()
        raw["truncated"] = True
        raw["rooms"] = []
        raw["applications"] = []
        html = self.render(raw, state=ProgramReview(ident(99)))
        self.assertIn("Limited provider projection", html)
        self.assertIn("Application label unavailable", html)
        self.assertIn("Room label unavailable", html)
        self.assertIn("item reference: " + ident(21), html)
        self.assertNotIn("<form", html)

    def test_empty_not_unavailable(self):
        html = self.render({"rooms": [], "applications": [], "items": [], "truncated": False})
        for phrase in ("Rooms shown: 0", "Applications shown: 0", "Schedule items shown: 0",
                       "No rooms in this projection.", "No panel applications in this projection.",
                       "No schedule items in this projection."):
            self.assertIn(phrase, html)
        missing = panel(SimpleNamespace(program=None), "program", None, 100)
        self.assertIn("Refresh this workspace", missing)
        self.assertNotIn("Rooms shown: 0", missing)

    def test_projection_and_review_choices_unchanged(self):
        from website.integration.program_workspace import choices
        p = program(sample())
        before = p.items, choices(p, "panel-publish", "item_id"), choices(p, "panel-cancel", "item_id")
        panel(SimpleNamespace(program=None), "program", p, 100)
        self.assertEqual(before, (p.items, choices(p, "panel-publish", "item_id"), choices(p, "panel-cancel", "item_id")))
        self.assertEqual([r.id for r in p.items], [ident(n) for n in (23, 22, 21)])


if __name__ == "__main__":
    unittest.main()
