"""Typed read-only personnel directory; no authority or mutation changes."""
import unittest
from types import SimpleNamespace
from website.presentation.console import console_page

def ident(n):return f"00000000-0000-4000-8000-{n:012x}"
def row(n,state,role="volunteer"):
    return {"membership_id":ident(n),"actor_id":ident(10000+n),"role":role,"state":state}

class PersonnelDirectory(unittest.TestCase):
    def render(self,raw,*,read=True):
        return console_page(SimpleNamespace(csrf="fixture"),{"scope_hints":["staff.membership.read"],
            "event_label":"Synthetic event","role":"staff"},"personnel",result=raw,directory_read=read).decode()
    def test_groups_and_exact_references(self):
        value={"items":[row(1,"offboarded"),row(2,"pending"),row(4,"active"),row(3,"active","<desk>")]}
        html=self.render(value)
        self.assertIn("Memberships shown: 4",html)
        self.assertIn("Active (2 shown)",html)
        self.assertIn("Pending (1 shown)",html);self.assertIn("Offboarded (1 shown)",html)
        self.assertLess(html.index(ident(3)),html.index(ident(4)))
        self.assertLess(html.index(ident(4)),html.index(ident(2)))
        self.assertLess(html.index(ident(2)),html.index(ident(1)))
        self.assertIn("&lt;desk&gt;",html);self.assertNotIn("<desk>",html)
        self.assertIn(ident(10003),html)
    def test_active_not_hidden_by_history_before_limit(self):
        html=self.render({"items":[row(i,"offboarded") for i in range(1,102)]+[row(200,"active")]})
        self.assertIn("Memberships shown: 100",html)
        self.assertIn("Limited directory",html);self.assertIn("not event totals",html)
        self.assertIn(ident(200),html);self.assertNotIn(ident(101),html)
        self.assertIn("Active (1 shown)",html)
    def test_full_bound_empty_and_unavailable_are_distinct(self):
        html=self.render({"items":[row(i,"active") for i in range(1,101)]})
        self.assertIn("Memberships shown: 100",html);self.assertNotIn("Limited directory",html)
        self.assertIn("No accessible membership records.",self.render({"items":[]}))
        self.assertNotIn("Memberships shown: 0",self.render(None))
    def test_invalid_projection_does_not_display_untrusted_text(self):
        for raw in ({"items":[row(1,"active"),row(1,"active")]},
                    {"items":[row(1,"unrecognized")]},
                    {"items":[dict(row(1,"active"),unexpected="hidden fixture")]},
                    {"items":[row(i,"active") for i in range(1,101)]+[row(1,"active")]}):
            with self.assertRaises(ValueError):self.render(raw)
    def test_mutation_result_is_not_a_roster(self):
        html=self.render({"state":"offboarded"},read=False)
        self.assertIn("offboarded",html);self.assertNotIn("Memberships shown",html)

if __name__=="__main__":unittest.main()
