"""Exercise browser review rendering against exact current Staff projections.

Synthetic migrated databases, existing Staff owning read projections; mutation
transport and authority are fixture boundaries, not real browser/host approval.
"""
from pathlib import Path
import sys
from round4_current_browser_cohort_witness import verify_source,ROOT

STAFF_TREE="94bc320c3cbb893907f45599587f37de01c59d60"

def main(staff,foundation):
    print("Verified Staff source blobs:",verify_source(staff,STAFF_TREE))
    sys.path[:0]=[str(staff/"src"),str(staff/"tests"),str(ROOT/"src")]
    from staff_system.bootstrap import verified_foundation
    with verified_foundation(foundation):
        from round4_program_queue_order import ProgramQueueOrder
        from round4_vendor_queue_order import VendorQueueOrder
        from round4_program_review_consistency import ExactReview
        p,v=ProgramQueueOrder(),VendorQueueOrder()
        try:
            p.setUp();v.setUp()
            app=p.app(1,"pending");other=p.app(2,"pending",p.other)
            t=ExactReview()
            t.review("program",p.view(),"panel-review",{"application":app,"approve":"true"})
            assert 'value="program-confirm"' in t.rendered(p.view())
            assert other not in t.rendered(p.view())
            with p.store.transaction() as db:
                db.execute("UPDATE panel_applications SET minutes=90 WHERE id=?",(app,))
            t.assert_held(p.view())
            t.provider.raw=p.view();t.denied()
            assert p.view()["applications"][0]["state"]=="pending"
            print("PASS real Staff duration drift blocks stale browser confirmation")
            app=v.application(1,"pending");other=v.application(2,"pending",scope=v.other)
            t=ExactReview();t.review("vendors",v.view(),"vendor-review",{"application":app,"approve":"true"})
            assert 'value="program-confirm"' in t.rendered(v.view())
            assert other not in t.rendered(v.view())
            for i in range(3,105):v.application(i,"pending")
            assert v.view()["truncated"]
            t.assert_held(v.view());t.assert_held(None)
            t.provider.raw=v.view();t.invoke({"command":"program-cancel-review","reference":t.reference})
            assert t.session.program.review is None and t.provider.writes==[]
            print("PASS real bounded Staff vendor projection holds confirmation and retains cancel")
        finally:v.doCleanups();p.doCleanups()

if __name__=="__main__":
    main(*(Path(p).resolve(strict=True) for p in sys.argv[1:]))
