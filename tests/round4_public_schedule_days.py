"""Offline tests of the actual public program schedule renderer."""
import unittest
from html.parser import HTMLParser
from website.presentation.operations import schedule_page


class Page(HTMLParser):
    def __init__(self, raw):
        super().__init__(convert_charrefs=True)
        self.nodes=[]
        self.feed(raw.decode())
    def handle_starttag(self,tag,attrs):
        self.nodes.append((tag,dict(attrs)))
    def values(self,tag,key):
        return [a[key] for t,a in self.nodes if t==tag and key in a]


def item(title, room, start, end):
    return dict(title=title, room=room, summary="Public panel",
                starts_at=start, ends_at=end)


def data():
    return dict(event_label="Synthetic convention", starts_at="2027-01-01T00:00:00.000Z",
                ends_at="2027-01-03T00:00:00.000Z", items=[
                    item("Third panel","Room B","2027-01-02T09:00:00.000Z","2027-01-02T10:00:00.000Z"),
                    item("First panel","Room A","2027-01-01T01:00:00.000Z","2027-01-01T02:00:00.000Z"),
                    item("Second panel","Room A","2027-01-01T23:30:00.000Z","2027-01-02T00:30:00.000Z"),
                ])


class ScheduleDays(unittest.TestCase):
    def test_chronological_order_from_unsorted_provider(self):
        result=schedule_page(data(),zone="UTC")
        self.assertLess(result.index(b"First panel"),result.index(b"Second panel"))
        self.assertLess(result.index(b"Second panel"),result.index(b"Third panel"))

    def test_day_navigation_and_heading_ids(self):
        p=Page(schedule_page(data(),zone="UTC"))
        self.assertIn("#day-2027-01-01",p.values("a","href"))
        self.assertIn("#day-2027-01-02",p.values("a","href"))
        self.assertIn("day-2027-01-01",p.values("h2","id"))

    def test_local_day_not_utc_day(self):
        p=Page(schedule_page(data(),zone="America/Chicago"))
        self.assertIn("#day-2026-12-31",p.values("a","href"))
        self.assertIn("#day-2027-01-01",p.values("a","href"))

    def test_room_filter_retains_only_its_days(self):
        result=schedule_page(data(),room="Room B",zone="UTC")
        p=Page(result)
        self.assertIn(b"Sessions shown: 1",result)
        self.assertIn(b"Third panel",result)
        self.assertNotIn(b"First panel",result)
        self.assertNotIn("#day-2027-01-01",p.values("a","href"))
        self.assertIn("#day-2027-01-02",p.values("a","href"))

    def test_exact_machine_readable_times_and_cross_midnight(self):
        result=schedule_page(data(),zone="UTC")
        p=Page(result)
        self.assertIn("2027-01-01T23:30:00.000Z",p.values("time","datetime"))
        self.assertIn("2027-01-02T00:30:00.000Z",p.values("time","datetime"))
        self.assertIn(b"2027-01-02 00:30 UTC",result)

    def test_empty_schedule(self):
        d=data();d["items"]=[]
        result=schedule_page(d,zone="UTC")
        self.assertIn(b"Sessions shown: 0",result)
        self.assertIn(b"No published sessions currently available.",result)
        self.assertNotIn("Day navigation",Page(result).values("nav","aria-label"))

    def test_dst_repeated_hour_sort_and_zone(self):
        d=data()
        d["items"]=[item("Later repeat","Room A","2027-11-07T07:15:00.000Z","2027-11-07T07:30:00.000Z"),
                    item("Earlier repeat","Room A","2027-11-07T06:15:00.000Z","2027-11-07T06:30:00.000Z")]
        result=schedule_page(d)
        self.assertLess(result.index(b"Earlier repeat"),result.index(b"Later repeat"))
        self.assertIn(b"2027-11-07 01:15 CDT",result)
        self.assertIn(b"2027-11-07 01:15 CST",result)

    def test_selected_room_and_zone_marked(self):
        p=Page(schedule_page(data(),room="Room A",zone="UTC"))
        current=[a["href"] for t,a in p.nodes if t=="a" and a.get("aria-current")=="true"]
        self.assertTrue(any("room=Room+A" in href and "zone=UTC" in href for href in current))
        self.assertEqual(len(current),2)

if __name__=="__main__":
    unittest.main()
