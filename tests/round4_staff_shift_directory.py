"""Renderer-only checks of the existing typed staff shift projection."""
import unittest
from html.parser import HTMLParser
from types import SimpleNamespace
from website.integration.shift_workspace import shifts, Projection, ShiftReview, READ
from website.presentation.shifts import panel

def ident(n):
    return f"00000000-0000-4000-8000-{n:012x}"

def row(n,department,start,end,name="Fixture shift"):
    return {"id":ident(n),"department_id":ident(department),"name":name,
            "starts_at":start,"ends_at":end,"capacity":4}

def sample():
    return {"items":[
        row(14,3,"2027-01-16T08:00:00.000Z","2027-01-16T09:00:00.000Z"),
        row(12,3,"2027-01-15T23:00:00.000Z","2027-01-16T01:00:00.000Z"),
        row(11,2,"2027-01-15T23:00:00.000Z","2027-01-16T01:00:00.000Z"),
        row(10,2,"2027-01-15T11:00:00.000Z","2027-01-15T12:00:00.000Z","Fixture <desk>"),
    ]}

class Options(HTMLParser):
    def __init__(self,html):
        super().__init__();self.rows=[];self.current=None;self.feed(html)
    def handle_starttag(self,t,attrs):
        if t=="option":self.current=[dict(attrs)["value"],""]
    def handle_data(self,data):
        if self.current is not None:self.current[1]+=data
    def handle_endtag(self,t):
        if t=="option" and self.current is not None:
            self.rows.append(tuple(self.current));self.current=None

class ShiftDirectory(unittest.TestCase):
    def setUp(self):
        self.session=SimpleNamespace(shift=ShiftReview(ident(1)),scope=SimpleNamespace(org_id=ident(4),event_id=ident(5)),csrf="synthetic-csrf",expires=200)
        self.context={"actor_id":ident(1),"staff_mfa":True,"org_id":ident(4),"event_id":ident(5),"scope_hints":[READ],"expires_at_epoch":200}
    def projection(self,raw=None,limited=False):
        rows,bound=shifts(sample() if raw is None else raw)
        return Projection(rows,(),limited or bound,False,False)
    def render(self,p):return panel(self.session,self.context,p,100)
    def test_sorted_day_groups_and_count(self):
        text=self.render(self.projection())
        self.assertIn("Shifts shown: 4",text)
        self.assertIn("2027-01-15 UTC (3 shown)",text)
        self.assertIn("2027-01-16 UTC (1 shown)",text)
        offsets=[text.index(ident(n)) for n in (10,11,12,14)]
        self.assertEqual(offsets,sorted(offsets))
    def test_exact_picker_references(self):
        rows=Options(self.render(self.projection())).rows
        self.assertEqual([x[0] for x in rows],[ident(n) for n in (10,11,12,14)])
        self.assertIn(ident(2),rows[1][1]);self.assertIn(ident(3),rows[2][1])
        self.assertIn(ident(11),rows[1][1]);self.assertIn(ident(12),rows[2][1])
        self.assertNotEqual(rows[1][1],rows[2][1])
    def test_exact_midnight_end_and_escaped_label(self):
        text=self.render(self.projection())
        self.assertIn("2027-01-16T01:00:00.000Z",text)
        self.assertIn("Fixture &lt;desk&gt;",text)
        self.assertNotIn("Fixture <desk>",text)
    def test_limited_does_not_render_target_picker(self):
        text=self.render(self.projection(limited=True))
        self.assertIn("Shifts shown: 4",text)
        self.assertIn("Limited shift list. Target actions are disabled.",text)
        self.assertNotIn("shift-review-target",text);self.assertEqual(Options(text).rows,[])
    def test_empty_distinct_from_unavailable(self):
        text=self.render(self.projection({"items":[]}))
        self.assertIn("Shifts shown: 0",text);self.assertIn("No accessible shifts.",text)
        missing=self.render(None)
        self.assertNotIn("Shifts shown: 0",missing)
        self.assertIn("Refresh the shift workspace",missing)
    def test_retained_projection_unchanged(self):
        p=self.projection();before=tuple(p.shifts)
        self.render(p);self.assertEqual(p.shifts,before)
        self.assertEqual([x.id for x in p.shifts],[ident(n) for n in (14,12,11,10)])

if __name__=="__main__":unittest.main()
