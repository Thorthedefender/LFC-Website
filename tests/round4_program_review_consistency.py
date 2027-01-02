"""Exercise exact browser reviews using synthetic owning projections."""
import copy
import unittest
from types import SimpleNamespace
from website.integration.program_workspace import ProgramReview, invoke, program, vendors
from website.presentation.program import panel
from round4_staff_program_directory import ident, sample

class Provider:
    def __init__(self, raw):
        self.raw=raw
        self.writes=[]
    def call(self, token, scope, operation, fields, reg=None):
        if operation.endswith('-admin'):return copy.deepcopy(self.raw)
        self.writes.append((operation, fields))
        return {'state':'fixture-accepted'}

class ExactReview(unittest.TestCase):
    def review(self, section, raw, action, fields):
        self.clock=100
        self.provider=Provider(raw)
        self.session=SimpleNamespace(program=ProgramReview(ident(99)), csrf='fixture-csrf', token='synthetic', reg_token='synthetic-reg', scope=SimpleNamespace(org_id=ident(97),event_id=ident(98)),expires=1000)
        self.context={'actor_id':ident(99),'org_id':ident(97),'event_id':ident(98),'staff_mfa':True,'scope_hints':['staff.program.manage','staff.vendor.manage']}
        self.section=section
        self.invoke({'command':'program-review','action':action,**fields})
        self.reference=self.session.program.review.reference
        return dict(self.session.program.review.labels)
    def invoke(self, body):
        return invoke(self.provider,self.session,self.context,self.section,{'csrf':self.session.csrf,**body},lambda:self.clock)
    def confirm(self):
        return self.invoke({'command':'program-confirm','reference':self.reference})
    def denied(self):
        with self.assertRaisesRegex(ValueError,'CURRENT_SELECTION_CHANGED'):self.confirm()
        self.assertEqual(self.provider.writes,[])
        self.assertIsNone(self.session.program.review)
        with self.assertRaises(ValueError):self.confirm()
    def pending(self):
        raw=sample();raw['applications'][0]['state']='pending';raw['items']=raw['items'][:2]
        return raw
    def test_title_changes_after_review(self):
        self.review('program',self.pending(),'panel-review',{'application':ident(11),'approve':'true'})
        self.provider.raw['applications'][0]['title']='Changed title'
        self.denied()
    def test_duration_changes_after_review(self):
        labels=self.review('program',self.pending(),'panel-review',{'application':ident(11),'approve':'true'})
        self.assertIn('60 minutes',labels['application'])
        self.provider.raw['applications'][0]['minutes']=90
        self.denied()
    def test_room_capacity_changes_after_review(self):
        raw=self.pending();raw['applications'][0]['state']='approved'
        self.review('program',raw,'panel-schedule',{'application':ident(11),'room':ident(1),'starts':'2027-01-16T12:00:00.000Z','ends':'2027-01-16T13:00:00.000Z'})
        self.provider.raw['rooms'][0]['capacity']=20
        self.denied()
    def test_existing_item_span_changes_after_review(self):
        labels=self.review('program',sample(),'panel-publish',{'item_id':ident(21)})
        self.assertIn('2027-01-16T00:30:00.000Z',labels['item_id'])
        self.provider.raw['items'][2]['ends_at']='2027-01-16T00:45:00.000Z'
        self.denied()
    def test_vendor_allocation_fee_changes_after_review(self):
        raw={'applications':[{'id':ident(1),'name':'Fixture vendor','kind':'dealer','review_state':'approved','allocation_state':'allocated','fee_minor':2500}],'truncated':False}
        labels=self.review('vendors',raw,'vendor-verify',{'application':ident(1)})
        self.assertIn('2500 minor units',labels['application'])
        self.provider.raw['applications'][0]['fee_minor']=5000
        self.denied()
    def test_unrelated_provider_row_drift_not_a_target_change(self):
        self.review('program',self.pending(),'panel-review',{'application':ident(11),'approve':'true'})
        self.provider.raw['rooms'][1]['name']='Different unrelated room'
        self.confirm()
        self.assertEqual(self.provider.writes,[('panel-review',{'application':ident(11),'approve':True})])
        with self.assertRaises(ValueError):self.confirm()
    def rendered(self, raw=None):
        view=None if raw is None else (program(raw) if self.section=="program" else vendors(raw))
        return panel(self.session,self.section,view,self.clock)
    def assert_held(self, raw):
        html=self.rendered(raw)
        self.assertNotIn('value="program-confirm"',html)
        self.assertIn('value="program-cancel-review"',html)
        self.assertEqual(self.provider.writes,[])
    def test_current_review_render_and_changed_or_limited_selection(self):
        self.review('program',self.pending(),'panel-review',{'application':ident(11),'approve':'true'})
        self.assertIn('value="program-confirm"',self.rendered(self.provider.raw))
        self.provider.raw['rooms'][1]['name']='Unrelated change'
        self.assertIn('value="program-confirm"',self.rendered(self.provider.raw))
        self.provider.raw['applications'][0]['minutes']=90
        self.assert_held(self.provider.raw)
        self.provider.raw['truncated']=True
        self.assert_held(self.provider.raw)
        self.assert_held(None)
        self.invoke({'command':'program-cancel-review','reference':self.reference})
        self.assertIsNone(self.session.program.review)
    def test_settled_or_missing_vendor_selection_is_not_confirmable(self):
        raw={'applications':[{'id':ident(1),'name':'Fixture vendor','kind':'dealer','review_state':'pending','allocation_state':None,'fee_minor':None}],'truncated':False}
        self.review('vendors',raw,'vendor-review',{'application':ident(1),'approve':'true'})
        self.assertIn('value="program-confirm"',self.rendered(raw))
        self.provider.raw['applications'][0]['review_state']='rejected'
        self.assert_held(self.provider.raw)
        self.provider.raw['applications']=[]
        self.assert_held(self.provider.raw)
        self.denied()
    def test_expiry_still_prevents_send(self):
        self.review('program',self.pending(),'panel-review',{'application':ident(11),'approve':'true'})
        self.clock=130
        with self.assertRaises(ValueError):self.confirm()
        self.assertEqual(self.provider.writes,[])

if __name__=='__main__':unittest.main()
