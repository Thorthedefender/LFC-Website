"""Public schedule query and presentation; synthetic rows, no network."""
import unittest
from urllib.parse import parse_qs,urlsplit
from website.presentation.operations import schedule_page,parse_schedule_query
from round4_public_schedule_days import data,Page

class ScheduleSearch(unittest.TestCase):
    def fixture(self):
        view=data()
        view["items"][0].update(title="Café artist panel",summary="Drawing and color")
        view["items"][1].update(title="Fursuit workshop",summary="Art and fabric")
        return view

    def test_case_unicode_and_multiword_matching(self):
        out=schedule_page(self.fixture(),zone="UTC",keyword="CAFE\u0301 color")
        self.assertIn("Café artist panel".encode(),out)
        self.assertNotIn(b"Fursuit workshop",out)
        self.assertIn(b"Sessions shown: 1",out)

    def test_query_combines_with_room_filter_and_day_links(self):
        out=schedule_page(self.fixture(),room="Room A",zone="UTC",keyword="art")
        self.assertIn(b"Fursuit workshop",out)
        self.assertNotIn("Café artist panel".encode(),out)
        self.assertNotIn("#day-2027-01-02",Page(out).values("a","href"))
        self.assertIn(b"Sessions shown: 1",out)

    def test_room_and_zone_links_preserve_keyword_and_clear(self):
        out=schedule_page(self.fixture(),room="Room A",zone="UTC",keyword="art")
        queries=[parse_qs(urlsplit(h).query) for h in Page(out).values("a","href") if h.startswith("/schedule?")]
        self.assertTrue(any(q.get("room")==["Room B"] and q.get("q")==["art"] for q in queries))
        self.assertTrue(any(q.get("zone")==["America/Chicago"] and q.get("q")==["art"] for q in queries))
        self.assertTrue(any(q.get("room")==["Room A"] and q.get("zone")==["UTC"] and "q" not in q for q in queries))
        self.assertIn(b"Clear search",out)

    def test_no_matches_distinct_from_empty_publication(self):
        out=schedule_page(self.fixture(),keyword="nothing matches")
        self.assertIn(b"No published sessions match your search.",out)
        self.assertNotIn(b"No published sessions currently available.",out)
        view=self.fixture();view["items"]=[]
        self.assertIn(b"No published sessions currently available.",schedule_page(view,keyword="anything"))

    def test_whitespace_search_and_accessible_form(self):
        out=schedule_page(self.fixture(),keyword="   ")
        self.assertIn(b"Sessions shown: 3",out)
        nodes=Page(out).nodes
        self.assertTrue(any(t=="label" and a.get("for")=="schedule-keyword" for t,a in nodes))
        self.assertTrue(any(t=="input" and a.get("name")=="q" and a.get("maxlength")=="100" for t,a in nodes))

    def test_search_value_rendered_as_text(self):
        q='"><panel>'
        out=schedule_page(self.fixture(),keyword=q)
        self.assertIn(b'value="&quot;&gt;&lt;panel&gt;"',out)
        self.assertNotIn(b"<panel>",out)

    def test_public_handler_routes_search_without_network(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from website.http_server import Handler
        primary=object()
        provider=SimpleNamespace(scopes=[primary],projection=Mock(return_value=self.fixture()))
        handler=SimpleNamespace(path="/schedule?room=Room+A&zone=UTC&q=art",headers={},
                                server=SimpleNamespace(attendee_login=None,assets={},staff_public=provider),
                                respond=Mock(),_json=Mock())
        Handler.do_GET(handler)
        provider.projection.assert_called_once_with(primary)
        status,raw,_=handler.respond.call_args.args
        self.assertEqual(status,200);self.assertIn(b"Fursuit workshop",raw)
        self.assertNotIn("Café artist panel".encode(),raw)
        provider.projection.reset_mock();handler.path="/schedule?q=a&q=b"
        Handler.do_GET(handler)
        handler._json.assert_called_once_with(400,{"code":"INVALID_FILTER"})
        provider.projection.assert_not_called()

    def test_query_contract(self):
        self.assertEqual(parse_schedule_query("room=Room+A&zone=UTC&q=art"),("Room A","UTC","art"))
        self.assertEqual(parse_schedule_query(""),("","America/Chicago",""))
        for raw in ("q=a&q=b","q=a&unexpected=x","room=a&zone=b&q=c&extra=d","q="+("x"*101),"q=%00","q=%FF","q=%","q="+("x"*501)):
            with self.subTest(raw=raw[:30]),self.assertRaises(ValueError):parse_schedule_query(raw)

if __name__=="__main__":unittest.main()
