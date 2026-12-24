"""Synthetic domain setup using actual migrations and owning operations."""
from time import monotonic,time_ns
from lfc_foundation.config import Config
from lfc_foundation.data import LocalStore,StoreConfig
from lfc_foundation.identity import TrustPolicy,SyntheticAuthority,SubjectBinding
from lfc_foundation.permissions import Grant
from lfc_foundation.security import SecretValue
from lfc_foundation.values import new_id
from staff_system.domain import StaffRepository,EventScope,migrate
from staff_system.identity import StaffAuthority,Invitations,seed_test_operator
from staff_system.identity.directory import ADMIN_ACTIONS
from staff_system.program import Programs
from staff_system.vendors import Vendors
from staff_system.logistics.workboard import Workboard
from staff_system.operations.shifts import Shifts
from reg_system.domain import RegRepository,EventScope as RegScope,migrate as reg_migrate
from reg_system.catalog import CatalogAdmin,CatalogStaffDirectory
from website.editorial.authority import Scope

REG_ACTIONS=("reg.catalog.manage","reg.attendee.lookup","reg.registration.manage","reg.badge.checkin","reg.badge.reprint","reg.finance.read","reg.refund.request","reg.refund.execute","reg.export.private")
def secret(token):return SecretValue(token.encode())
class Fixture:
    def __init__(self,root,*,org=None,label=None):
        self.staff_root=root/"staff";self.reg_root=root/"reg";self.web_root=root/"web"
        self.now=1800000000;self.wall_epoch_ms=time_ns()//1000000;self.started=monotonic();self.clock=lambda:self.now+int(monotonic()-self.started)
        self.org,con,venue,event,self.service_subject,self.service_actor=[new_id() for _ in range(6)]
        if org is not None:self.org=org
        self.label=label
        self.convention,self.venue=con,venue
        self.event=event;self.staff_scope=EventScope(self.org,event);self.reg_scope=RegScope(self.org,event);self.web_scope=Scope(self.org,event)
        staff_issuer="https://staff.synthetic.invalid";acr="urn:lfc:test:mfa"
        self.st=TrustPolicy(staff_issuer,"lfc-staff-api","staff",staff_acr=acr)
        self.rt=TrustPolicy(staff_issuer,"lfc-reg-api","staff",staff_acr=acr)
        self.wt=TrustPolicy(staff_issuer,"lfc-website-api","staff",staff_acr=acr)
        self.service_trust=TrustPolicy("https://service.synthetic.invalid","lfc-staff-api","service")
        self.attendee_trust=TrustPolicy("https://attendee.synthetic.invalid","lfc-reg-api","attendee")
        self.si,self.ri,self.wi,self.service_issuer,self.attendee_issuer=[SyntheticAuthority(Config(profile="test"),trust,clock=self.clock) for trust in (self.st,self.rt,self.wt,self.service_trust,self.attendee_trust)]
        self.subjects=[new_id(),new_id()];self.actors=[new_id(),new_id()]
        with LocalStore(StoreConfig(self.staff_root,"LFC-Staff-System","test")) as store:
            migrate(store);r=StaffRepository(store)
            if org is None:r.create_organization(self.org,"LFC Synthetic Demo")
            r.create_convention(self.org,con,self.named("LFC Preview"));r.create_venue(self.org,venue,self.named("Synthetic venue"))
            r.create_edition(self.staff_scope,con,venue,self.named("LFC Synthetic Event"),"2027-01-15T00:00:00.000Z","2027-01-16T00:00:00.000Z")
            r.transition(self.staff_scope,0,"published");self.department=new_id();r.create_department(self.staff_scope,self.department,"Synthetic Operations")
            self.members=[seed_test_operator(store,self.st,self.staff_scope,s,a,self.now+1000) for s,a in zip(self.subjects,self.actors,strict=True)]
            self.staff_tokens=[secret(self.si.issue(s," ".join(ADMIN_ACTIONS)).access) for s in self.subjects]
            self.reg_tokens=[secret(self.ri.issue(s," ".join(REG_ACTIONS)).access) for s in self.subjects]
            auth=StaffAuthority(store,self.st,self.si,clock=self.clock);inv=Invitations(auth)
            self.roles={}
            for role in ("editor","publisher"):
                subject=new_id();req=inv.request(self.staff_tokens[0].reveal_text(),self.staff_scope,subject,role,self.now+800)
                assert inv.approve(self.staff_tokens[1].reveal_text(),self.staff_scope,req)=="approved"
                invitation=inv.issue(self.staff_tokens[0].reveal_text(),self.staff_scope,req)
                actions="website.content.edit website.content.publish staff.shift.read"
                s=self.si.issue(subject,actions).access;w=self.wi.issue(subject,actions).access
                assert inv.accept(invitation.secret,s)=="accepted";self.roles[role]=(secret(s),secret(w))
            p=Programs(auth);room,app,item=new_id(),new_id(),new_id()
            a,b=(t.reveal_text() for t in self.staff_tokens)
            assert Shifts(auth).create(a,self.staff_scope,new_id(),self.department,"Test registration shift","2027-01-15T09:00:00.000Z","2027-01-15T11:00:00.000Z",4)=="created"
            assert Workboard(auth).create_task(a,self.staff_scope,new_id(),self.department,self.members[0],"Synthetic registration preparation")=="assigned"
            assert p.room(a,self.staff_scope,room,self.named("Main Hall"),100)=="created"
            assert p.apply(b,self.staff_scope,app,self.named("Welcome to LFC"),"Synthetic public session",60)=="pending"
            assert p.review(a,self.staff_scope,app,True)=="approved"
            assert p.schedule(a,self.staff_scope,item,app,room,"2027-01-15T09:00:00.000Z","2027-01-15T10:00:00.000Z")=="scheduled"
            assert p.publish(a,self.staff_scope,item,0)=="published"
            v=Vendors(auth);pool,app=new_id(),new_id()
            assert v.pool(a,self.staff_scope,pool,"Synthetic booths",3,0)=="created"
            assert v.apply(b,self.staff_scope,app,pool,self.named("Synthetic Artist"),"artist",1)=="pending"
            assert v.review(a,self.staff_scope,app,True)=="approved";assert v.publish(a,self.staff_scope,app)=="published"
        self.grants=tuple(Grant(a,"staff",self.org,event,action,"allow",self.now+1000) for a in self.actors for action in REG_ACTIONS)
        self.mapping=dict(zip(self.subjects,self.actors,strict=True))
        self.service_token=secret(self.service_issuer.issue(self.service_subject,"staff.event.reference").access)
    def named(self,text):return f"{self.label} {text}" if self.label is not None else text
    def resolve(self,issuer,subject):
        return SubjectBinding(self.mapping[subject],"staff",True) if issuer==self.rt.issuer and subject in self.mapping else None
    def inspect(self,token):
        claims=self.attendee_issuer.inspect(token);claims["lfc_account_verified"]=True;return claims
    def seed_reg(self,staff_client,*,free_training=False):
        with LocalStore(StoreConfig(self.reg_root,"LFC-Reg-System","test")) as store:
            reg_migrate(store);RegRepository(store).refresh_event(self.reg_scope,staff_client,"2027-01-15T00:00:00.000Z")
            admin=CatalogAdmin(store,self.rt,self.ri,CatalogStaffDirectory(self.rt.issuer,self.subjects[0],self.actors[0]),(Grant(self.actors[0],"staff",self.org,self.event,"reg.catalog.manage","allow",self.now+1000),),clock=self.clock)
            pool,tier=new_id(),new_id();self.tier=tier;token=self.reg_tokens[0].reveal_text()
            assert admin.pool(token,self.reg_scope,pool,"Synthetic admission",20)=="created"
            assert admin.tier(token,self.reg_scope,tier,pool,self.named("Demo weekend pass"),0 if free_training else 1000,"2027-01-01T00:00:00.000Z","2027-02-01T00:00:00.000Z","verified-attendee")=="created"
            admin.fee_policy(token,self.reg_scope,1,0,0)
    def attendee_token(self):return secret(self.attendee_issuer.issue(new_id(),"reg.attendee.read-self reg.order.read-self").access)
