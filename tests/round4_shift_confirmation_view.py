"""Exact existing shift review must match the current owning selection."""
import unittest
from types import SimpleNamespace
from website.integration.shift_workspace import ShiftReview,Review,Projection,READ,MANAGE,DIRECTORY,shifts,Member
from website.presentation.shifts import panel
from round4_staff_shift_directory import sample,ident

class ShiftConfirmationView(unittest.TestCase):
    def setUp(self):
        self.state=ShiftReview(ident(1))
        self.scope=SimpleNamespace(org_id=ident(4),event_id=ident(5))
        self.session=SimpleNamespace(shift=self.state,scope=self.scope,csrf="fixture",expires=200)
        self.context={"actor_id":ident(1),"staff_mfa":True,"org_id":ident(4),"event_id":ident(5),
                      "scope_hints":[READ,MANAGE,DIRECTORY],"expires_at_epoch":200}
        self.rows=shifts(sample())[0]
        self.member=Member(ident(40),ident(41),"volunteer","active")
        self.current=Projection(self.rows,(self.member,),False,False,True)
        self.state.review=Review("shift-assign",ident(100),self.rows[0],self.member,120)
    def render(self,p):
        return panel(self.session,self.context,p,100)
    def held(self,p):
        html=self.render(p)
        self.assertNotIn('value="shift-confirm-target"',html)
        self.assertIn('value="shift-cancel-target"',html)
        self.assertIn("Review no longer matches",html)
    def test_exact(self):
        html=self.render(self.current)
        self.assertIn('value="shift-confirm-target"',html)
        self.assertIn('value="shift-cancel-target"',html)
    def test_changed_shift(self):
        for key,value in (("name","Changed"),("capacity",3),("starts","2027-01-16T08:15:00.000Z"),("department",ident(20))):
            with self.subTest(key=key):
                self.held(self.current._replace(shifts=(self.rows[0]._replace(**{key:value}),*self.rows[1:])))
    def test_missing_shift(self):
        self.held(self.current._replace(shifts=self.rows[1:]))
    def test_limited(self):
        self.held(self.current._replace(limited=True))
    def test_member_changed_or_missing(self):
        for rows in ((),(self.member._replace(state="offboarded"),),(self.member._replace(role="registration-desk"),)):
            self.held(self.current._replace(members=rows))
    def test_member_directory_unavailable(self):
        self.held(self.current._replace(member_limited=True,assignment_available=False))
    def test_missing_management_scope(self):
        self.context["scope_hints"]=[READ]
        self.held(self.current)
    def test_no_current_projection(self):
        self.held(None)
    def test_ordinary_request_does_not_require_membership_directory(self):
        self.state.review=Review("shift-apply",ident(100),self.rows[0],None,120)
        self.context["scope_hints"]=[READ]
        html=self.render(self.current._replace(members=(),member_limited=True,assignment_available=False))
        self.assertIn('value="shift-confirm-target"',html)
if __name__=="__main__":unittest.main()
