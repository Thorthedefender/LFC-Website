"""Exact current Staff fixture workboard -> real Website action view.
Disposable migrated Staff database; authorization interface is a fixture.
No actual browser, remote server, mutation through the Website or deployment.
"""
from hashlib import sha1
from pathlib import Path
import subprocess,sys
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
STAFF_TREE="3f43b0f596f1996c3c9ffdda65af2e8740761d19"

def verify_source(root,tree):
    if subprocess.check_output(["git","-C",str(root),"rev-parse","HEAD^{tree}"],text=True).strip()!=tree:
        raise ValueError("Exact reviewed source tree required")
    if subprocess.check_output(["git","-C",str(root),"status","--porcelain"],text=True):
        raise ValueError("Clean reviewed source required")
    raw=subprocess.check_output(["git","-C",str(root),"ls-tree","-rz","HEAD","src"])
    expected=set()
    for entry in filter(None,raw.split(b"\0")):
        meta,name=entry.split(b"\t",1);mode,kind,digest=meta.decode().split()
        name=name.decode();path=root/name
        if mode!="100644" or kind!="blob" or path.is_symlink() or not path.is_file():
            raise ValueError("Unexpected source entry")
        data=path.read_bytes()
        if sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest()!=digest:
            raise ValueError("Source blob differs")
        expected.add(name)
    actual={str(p.relative_to(root)) for p in (root/"src").rglob("*") if not p.is_dir() or p.is_symlink()}
    if not expected or expected!=actual:raise ValueError("Source inventory differs")
    return len(expected)

def main(staff,foundation):
    count=verify_source(staff,STAFF_TREE)
    sys.path[:0]=[str(staff/"src"),str(staff/"tests"),str(ROOT/"src")]
    from staff_system.bootstrap import verified_foundation
    with verified_foundation(foundation):
        from round4_workboard_priority import WorkboardPriority
        from website.presentation.operations import staff_dashboard
        from website.presentation.workboard import panel
        from website.integration.workboard import Workboard,Review,READ,MANAGE
        from lfc_foundation.values import new_id
        f=WorkboardPriority()
        try:
            f.setUp();f.manager=True
            original=f.dashboard.authority.decision
            f.dashboard.authority.decision=lambda p,s,action,*args: SimpleNamespace(allowed=True) if action=="staff.inventory.manage" else original(p,s,action,*args)
            assigned=f.task(1,"assigned");running=f.task(2,"in-progress");history=f.task(4,"completed")
            other=f.task(3,"assigned",scope=f.other)
            notice_ids=[new_id(),new_id()];stock_ids=[new_id(),new_id()]
            with f.store.transaction() as db:
                db.execute("UPDATE logistics_tasks SET title='Radio duty' WHERE id IN (?,?)",(assigned,running))
                for n in notice_ids:
                    db.execute("INSERT INTO logistics_announcements VALUES(?,?,?,?,?,?,?,?)",(n,f.scope.org_id,f.scope.edition_id,"Radio notice","Internal fixture",f.actor,"published",1000))
                for n in stock_ids:
                    db.execute("INSERT INTO logistics_items VALUES(?,?,?,?,?,?)",(n,f.scope.org_id,f.scope.edition_id,f.depts[f.scope.edition_id],"Radio",2))
            state=Workboard(f.actor)
            scope=SimpleNamespace(org_id=f.scope.org_id,event_id=f.scope.edition_id)
            session=SimpleNamespace(scope=scope,csrf="fixture",expires=1000,workboard=state,notice=None)
            context={"actor_id":f.actor,"org_id":scope.org_id,"event_id":scope.event_id,
                     "staff_mfa":True,"scope_hints":[READ,MANAGE],"expires_at_epoch":1000}
            view=f.view()
            html=panel(view,session,context,100)
            assert html.index("Radio duty ["+running)<html.index("Radio duty ["+assigned)
            assert history not in html and other not in html
            whole=staff_dashboard(view,session,context,100).decode()
            assert all(n in whole for n in notice_ids+stock_ids) and other not in whole
            print("PASS actual Staff workboard selects exact active records")
            state.review=Review(new_id(),assigned,"Radio duty","assigned",0,"in-progress",120)
            assert 'value="task-confirm"' in panel(view,session,context,100)
            with f.store.transaction() as db:
                db.execute("UPDATE logistics_tasks SET revision=1,title='Updated duty' WHERE id=?",(assigned,))
            changed=panel(f.view(),session,context,100)
            assert 'value="task-confirm"' not in changed and 'value="task-cancel-review"' in changed
            print("PASS actual changed Staff task withholds stale confirmation")
            state.review=Review(new_id(),assigned,"Updated duty","assigned",1,"in-progress",120)
            for i in range(100,201):f.task(i,"completed")
            limited=f.view();assert limited["truncated"]
            html=panel(limited,session,context,100)
            assert 'value="task-confirm"' not in html and 'value="task-cancel-review"' in html
            state.review=None
            assert 'value="task-review"' not in panel(limited,session,context,100)
            print("PASS actual limited Staff workboard withholds all task actions except cancelling unsent review")
        finally:f.doCleanups()
    print("Verified exact Staff source blobs:",count)

if __name__=="__main__":
    main(*(Path(x).resolve(strict=True) for x in sys.argv[1:]))
