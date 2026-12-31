"""Actual Staff014.24 read projections through browser review controller.

Disposable Staff stores, fixture boundary for authority and mutation transport.
No actual mutation command or network request is made by the browser.
"""
from pathlib import Path
import subprocess
import sys

STAFF_TREE='10d198f0f175a1ee17524de11f745d9742daa649'
ROOT=Path(__file__).resolve().parents[1]

def main(staff,foundation):
    assert subprocess.check_output(['git','-C',str(staff),'rev-parse','HEAD^{tree}'],text=True).strip()==STAFF_TREE
    assert not subprocess.check_output(['git','-C',str(staff),'status','--porcelain'],text=True)
    sys.path[:0]=[str(staff/'src'),str(staff/'tests'),str(ROOT/'src')]
    from staff_system.bootstrap import verified_foundation
    with verified_foundation(foundation):
        from round4_program_queue_order import ProgramQueueOrder
        from round4_vendor_queue_order import VendorQueueOrder
        from round4_program_review_consistency import ExactReview
        p=ProgramQueueOrder();v=VendorQueueOrder()
        try:
            p.setUp();v.setUp()
            app=p.app(1,'pending');p.app(2,'pending',p.other)
            checks=ExactReview()
            labels=checks.review('program',p.view(),'panel-review',{'application':app,'approve':'true'})
            assert '60 minutes' in labels['application']
            with p.store.transaction() as db:db.execute('UPDATE panel_applications SET minutes=? WHERE id=?',(90,app))
            checks.provider.raw=p.view();checks.denied()
            assert p.view()['applications'][0]['state']=='pending'
            print('PASS actual scoped Staff panel-duration drift denies stale review')
            app=v.application(1,'approved','allocated');v.application(2,'pending',scope=v.other)
            with v.store.transaction() as db:db.execute('UPDATE vendor_allocations SET fee_minor=? WHERE application_id=?',(2500,app))
            checks=ExactReview()
            labels=checks.review('vendors',v.view(),'vendor-verify',{'application':app})
            assert '2500 minor units' in labels['application']
            with v.store.transaction() as db:db.execute('UPDATE vendor_allocations SET fee_minor=? WHERE application_id=?',(5000,app))
            checks.provider.raw=v.view();checks.denied()
            assert v.view()['applications'][0]['allocation_state']=='allocated'
            print('PASS actual scoped Staff allocation-fee drift denies stale review')
        finally:v.doCleanups();p.doCleanups()

if __name__=='__main__':main(*(Path(p).resolve(strict=True) for p in sys.argv[1:]))
