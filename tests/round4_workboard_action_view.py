"""Exact action labels and bounded current selection on the real Staff renderer."""
import unittest
from types import SimpleNamespace
from website.presentation.operations import staff_dashboard
from website.integration.workboard import Workboard,Review,READ,MANAGE
from round4_staff_workboard_view import sample,ident

def fixture(view):
    scope=SimpleNamespace(org_id=ident(1000),event_id=view["event_id"])
    state=Workboard(ident(1001))
    session=SimpleNamespace(scope=scope,csrf="fixture",expires=1000,workboard=state,notice=None)
    context={"actor_id":state.actor,"org_id":scope.org_id,"event_id":scope.event_id,
             "staff_mfa":True,"scope_hints":[READ,MANAGE],"expires_at_epoch":1000}
    # Direct task panel; notice panel has a separate authorization state.
    return session,context,state

class WorkboardActionView(unittest.TestCase):
    def render(self,view,review=None):
        from website.presentation.workboard import panel
        session,context,state=fixture(view);state.review=review
        return panel(view,session,context,100)
    def test_active_order_and_exact_identity(self):
        value=sample()
        text=self.render(value)
        self.assertIn("Fixture task ["+ident(12)+"]",text)
        self.assertIn("Fixture task ["+ident(11)+"]",text)
        self.assertLess(text.index(ident(12)),text.index(ident(11)))
        self.assertNotIn(ident(10),text);self.assertNotIn(ident(13),text)
    def test_notice_stock_references(self):
        text=staff_dashboard(sample()).decode()
        self.assertIn(ident(20),text);self.assertIn(ident(30),text)
    def review(self):
        return Review(ident(99),ident(11),"Fixture task","assigned",0,"in-progress",120)
    def test_limited_review_can_cancel_not_confirm(self):
        text=self.render(sample(True),self.review())
        self.assertNotIn('value="task-confirm"',text)
        self.assertIn('value="task-cancel-review"',text)
        self.assertIn("Limited owning projection",text)
    def test_changed_review_can_cancel_not_confirm(self):
        for change in ("title","revision","state","missing"):
            with self.subTest(change=change):
                v=sample();row=v["tasks"][1]
                if change=="missing":v["tasks"].remove(row)
                else:row[change]={"title":"Changed","revision":1,"state":"completed"}[change]
                text=self.render(v,self.review())
                self.assertNotIn('value="task-confirm"',text)
                self.assertIn('value="task-cancel-review"',text)
    def test_exact_review_remains_available(self):
        text=self.render(sample(),self.review())
        self.assertIn('value="task-confirm"',text)
        self.assertIn('value="task-cancel-review"',text)
    def test_limited_has_no_new_action(self):
        self.assertNotIn('value="task-review"',self.render(sample(True)))

if __name__=="__main__":unittest.main()
