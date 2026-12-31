"""Exact current Staff provider directory projected by real Website console.

Disposable migrated Staff store and synthetic authority; no browser or live host.
"""
from pathlib import Path
import subprocess,sys
from types import SimpleNamespace
STAFF_TREE="d328342f458ed1b0da12a6b2d46b870f5479d257"
ROOT=Path(__file__).resolve().parents[1]

def main(staff,foundation):
    assert subprocess.check_output(["git","-C",str(staff),"rev-parse","HEAD^{tree}"],text=True).strip()==STAFF_TREE
    assert not subprocess.check_output(["git","-C",str(staff),"status","--porcelain"],text=True)
    sys.path[:0]=[str(staff/"src"),str(staff/"tests"),str(ROOT/"src")]
    from staff_system.bootstrap import verified_foundation
    with verified_foundation(foundation):
        from round4_volunteer_review_queue import VolunteerReviewQueue
        from staff_system.operations.directory import Directory
        from staff_system.domain import DomainError
        from website.presentation.console import console_page
        from website.integration.shift_workspace import members
        fixture=VolunteerReviewQueue()
        try:
            fixture.setUp()
            provider=Directory(fixture.personnel.authority)
            pending=fixture.add_personnel(1,"pending","Pending fixture")
            offboarded=fixture.add_personnel(2,"offboarded","History fixture")
            active=fixture.add_personnel(3,"active","Active fixture")
            excluded=fixture.add_personnel(4,"active","Other fixture",fixture.other)
            def raw():return {"items":provider.list_members(fixture.token,fixture.scope)}
            def render(value):
                return console_page(SimpleNamespace(csrf="fixture"),{"scope_hints":["staff.membership.read"],
                    "event_label":"Synthetic event","role":"staff"},"personnel",result=value,directory_read=True).decode()
            value=raw();html=render(value)
            assert html.index(active)<html.index(pending)<html.index(offboarded) and excluded not in html
            assert "Limited directory" not in html and "Memberships shown: 6" in html
            print("PASS actual scoped Staff directory grouped and other event omitted")
            for n in range(10,112):fixture.add_personnel(n,"offboarded",f"History {n:03}")
            value=raw();html=render(value)
            assert active in html and all(m in html for m in fixture.members[:3])
            assert "Memberships shown: 100" in html and "Limited directory" in html and "not event totals" in html
            original,limited=members(value)
            assert limited and len(original)==100 and tuple(r.id for r in original)==tuple(r["membership_id"] for r in value["items"][:100])
            print("PASS actual >100 response prioritizes active without altering shift-selection bound")
            try:provider.list_members(fixture.token,fixture.other)
            except DomainError:print("PASS existing other-event permission denial")
            else:raise AssertionError("unexpected other-event directory")
        finally:fixture.doCleanups()
if __name__=="__main__":main(*(Path(x).resolve(strict=True) for x in sys.argv[1:]))
