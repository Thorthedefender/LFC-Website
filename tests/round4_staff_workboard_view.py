"""Actual staff dashboard read renderer with selected synthetic observations."""
import copy
import unittest
from website.presentation.operations import staff_dashboard

def ident(n):return f"00000000-0000-4000-8000-{n:012x}"

def task(n,state,title="Fixture task"):
    return {"id":ident(n),"title":title,"state":state,"revision":0}

def sample(limited=False):
    return {"event_id":ident(1),"tasks":[task(10,"completed"),task(11,"assigned"),
            task(12,"in-progress"),task(13,"cancelled"),task(14,"in-progress")],
            "announcements":[{"id":ident(20),"title":"Fixture notice","body":"Read this notice"}],
            "inventory":[{"id":ident(30),"name":"Fixture stock","available":2,"total":3}],
            "truncated":limited}

class StaffDashboardView(unittest.TestCase):
    def render(self,value):return staff_dashboard(value).decode()
    def test_returned_counts(self):
        text=self.render(sample())
        for label in ("Tasks shown: 5","In progress (2 shown)","Assigned (1 shown)","History (2 shown)"):
            self.assertIn(label,text)
    def test_group_order_and_exact_references(self):
        text=self.render(sample())
        for n in (12,14,11,10,13):self.assertIn(ident(n),text)
        offsets=[text.index(ident(n)) for n in (12,14,11,10,13)]
        self.assertEqual(offsets,sorted(offsets))
    def test_limited_even_when_other_status_message(self):
        text=staff_dashboard(sample(True),notice="Previous result recorded").decode()
        self.assertIn("Previous result recorded",text)
        self.assertIn("Some results omitted by provider",text)
        self.assertIn("Tasks shown: 5",text)
    def test_empty_and_other_sections(self):
        value=sample();value["tasks"]=[]
        text=self.render(value)
        self.assertIn("No accessible tasks.",text);self.assertIn("Tasks shown: 0",text)
        self.assertIn("Fixture notice",text);self.assertIn("Read this notice",text)
        self.assertIn("Fixture stock (2 of 3 available)",text)
    def test_source_order_unchanged(self):
        value=sample();before=copy.deepcopy(value)
        self.render(value)
        self.assertEqual(value,before)

if __name__=="__main__":unittest.main()
