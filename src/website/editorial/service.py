"""Owning, revisioned plain-text drafts and independently permitted publication."""
from datetime import datetime,timezone
import re
from lfc_foundation.values import parse_id,new_id,format_timestamp
from lfc_foundation.diagnostic import AuditRecord,SqliteAudit
from lfc_foundation.permissions import ProviderPolicy,RequestScope,Resource
from .store import PROVIDER,verify_schema
from .authority import EditorialAuthority,Scope,EditorialDenied

EDIT="website.content.edit";PUBLISH="website.content.publish"
SLUG=re.compile(r"[a-z0-9]+(?:-[a-z0-9]+){0,7}")


def validate_slug(slug):
    if type(slug) is not str or not 1<=len(slug)<=80 or not SLUG.fullmatch(slug):
        raise ValueError("INVALID_SLUG")


def validate_text(title,body):
    if (type(title) is not str or type(body) is not str or not 1<=len(title)<=150 or not 1<=len(body)<=12000
        or not title.strip() or not body.strip() or any(ord(c)<32 and c not in "\n\t" for c in title+body)):
        raise ValueError("INVALID_CONTENT")


class Editorial:
    def __init__(self,store,authority:EditorialAuthority):
        if not verify_schema(store) or type(authority) is not EditorialAuthority:
            raise ValueError("EDITORIAL_NOT_READY")
        self.store,self.authority=store,authority

    def _audit(self,db,p,scope,page,action):
        now=format_timestamp(datetime.fromtimestamp(int(self.authority.clock()),tz=timezone.utc))
        SqliteAudit(db,PROVIDER).append(AuditRecord(new_id(),PROVIDER,action,p.actor_id,scope.org_id,scope.event_id,page,
            new_id(),now,"committed","DOMAIN_COMMITTED"))

    @staticmethod
    def _page(db,scope,page):
        return db.execute("SELECT slug,draft_revision,published_revision FROM editorial_pages WHERE id=? AND org_id=? AND event_id=?",
            (page,scope.org_id,scope.event_id)).fetchone()

    @staticmethod
    def _view(db,scope,page,revision):
        row=db.execute("SELECT title,body FROM editorial_revisions WHERE page_id=? AND org_id=? AND event_id=? AND revision=?",
                       (page,scope.org_id,scope.event_id,revision)).fetchone()
        return None if not row else {"id":page,"revision":revision,"title":row[0],"body":row[1]}

    def draft(self,staff,website,scope,page,slug,expected,title,body):
        parse_id(page);validate_slug(slug);validate_text(title,body)
        if type(expected) is not int or expected<0:raise ValueError("INVALID_REVISION")
        p=self.authority.require(staff,website,scope,EDIT,page)
        with self.store.transaction() as db:
            row=self._page(db,scope,page)
            if row is None:
                if expected!=0 or db.execute("SELECT 1 FROM editorial_pages WHERE id=? OR (org_id=? AND event_id=? AND slug=?)",(page,scope.org_id,scope.event_id,slug)).fetchone():
                    return "conflict"
                db.execute("INSERT INTO editorial_pages VALUES(?,?,?,?,1,NULL)",(page,scope.org_id,scope.event_id,slug))
            else:
                if row[0]!=slug or row[1]!=expected:return "conflict"
                db.execute("UPDATE editorial_pages SET draft_revision=draft_revision+1 WHERE id=?",(page,))
            db.execute("INSERT INTO editorial_revisions VALUES(?,?,?,?,?,?,?,?)",
                       (page,expected+1,scope.org_id,scope.event_id,title,body,p.actor_id,int(self.authority.clock())))
            self._audit(db,p,scope,page,EDIT)
            return "drafted"

    def preview(self,staff,website,scope,page):
        parse_id(page)
        action=EDIT
        try:p=self.authority.require(staff,website,scope,EDIT,page)
        except EditorialDenied:
            action=PUBLISH
            p=self.authority.require(staff,website,scope,PUBLISH,page)
        with self.store.transaction() as db:
            row=self._page(db,scope,page)
            if not row:return None
            value=self._view(db,scope,page,row[1])
            now=format_timestamp(datetime.fromtimestamp(int(self.authority.clock()),tz=timezone.utc))
            SqliteAudit(db,PROVIDER).append(AuditRecord(new_id(),PROVIDER,action,p.actor_id,scope.org_id,scope.event_id,page,
                new_id(),now,"allowed","AUTHORIZED"))
            return value

    def publish(self,staff,website,scope,page,expected,*,published):
        parse_id(page)
        if type(expected) is not int or expected<1 or type(published) is not bool:raise ValueError("INVALID_REVISION")
        p=self.authority.require(staff,website,scope,PUBLISH,page)
        with self.store.transaction() as db:
            row=self._page(db,scope,page)
            if not row or row[1]!=expected:return "conflict"
            # Publishing selects exactly the expected immutable revision; unpublishing clears the current pointer.
            target=expected if published else None
            if row[2]==target:return "published" if published else "unpublished"
            historical=expected if published else row[2]
            db.execute("UPDATE editorial_pages SET published_revision=? WHERE id=?",(target,page))
            state="published" if published else "unpublished"
            db.execute("INSERT INTO editorial_publication_history VALUES(?,?,?,?,?,?,?,?)",
                       (new_id(),page,scope.org_id,scope.event_id,historical,p.actor_id,state,int(self.authority.clock())))
            self._audit(db,p,scope,page,PUBLISH)
            return state

    def public(self,scope,slug):
        return public_view(self.store,scope,slug)


def public_view(store,scope,slug):
    validate_slug(slug)
    if not verify_schema(store):return None
    row=store.connection.execute("SELECT p.id,r.revision,r.title,r.body FROM editorial_pages p JOIN editorial_revisions r "
                                 "ON r.page_id=p.id AND r.revision=p.published_revision AND r.org_id=p.org_id AND r.event_id=p.event_id "
                                 "WHERE p.org_id=? AND p.event_id=? AND p.slug=?",
                                 (scope.org_id,scope.event_id,slug)).fetchone()
    if not row:return None
    policy=ProviderPolicy(PROVIDER,"lfc-website-api",{"staff":"https://staff.synthetic.invalid"})
    if not policy.evaluate("website.content.public",RequestScope(scope.org_id,scope.event_id),
        Resource(PROVIDER,"page",scope.org_id,scope.event_id,row[0],published=True),now=0).allowed:return None
    return dict(zip(("id","revision","title","body"),row,strict=True))
