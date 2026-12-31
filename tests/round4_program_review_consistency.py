"""Exercise exact browser reviews using synthetic owning projections."""
import copy
import unittest
from types import SimpleNamespace
from website.integration.program_workspace import ProgramReview, invoke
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
    def test_expiry_still_prevents_send(self):
        self.review('program',self.pending(),'panel-review',{'application':ident(11),'approve':'true'})
        self.clock=130
        with self.assertRaises(ValueError):self.confirm()
        self.assertEqual(self.provider.writes,[])

if __name__=='__main__':unittest.main()
