"""Owning media lifecycle uses current Website editorial permissions."""
from datetime import datetime,timezone
from hashlib import sha256
from lfc_foundation.values import parse_id,new_id,format_timestamp
from lfc_foundation.diagnostic import SqliteAudit,AuditRecord
from lfc_foundation.permissions import ProviderPolicy,RequestScope,Resource
from ..editorial.store import verify_schema,PROVIDER
from ..editorial.authority import EditorialAuthority
from .normalize import normalize

EDIT="website.content.edit";PUBLISH="website.content.publish"
RIGHTS={"owned-by-lfc","licensed-for-use","public-domain-test"}


def text(value,max_length):
    if type(value) is not str or not 1<=len(value)<=max_length or not value.strip() or any(ord(c)<32 for c in value):
        raise ValueError("MEDIA_METADATA_INVALID")
    return value


class Media:
    def __init__(self,store,authority):
        if not verify_schema(store) or type(authority) is not EditorialAuthority:raise ValueError("MEDIA_NOT_READY")
        self.store,self.authority=store,authority

    def audit(self,db,p,scope,asset,action):
        stamp=format_timestamp(datetime.fromtimestamp(int(self.authority.clock()),tz=timezone.utc))
        SqliteAudit(db,PROVIDER).append(AuditRecord(new_id(),PROVIDER,action,p.actor_id,scope.org_id,scope.event_id,asset,new_id(),stamp,"committed","DOMAIN_COMMITTED"))

    def create(self,staff,website,scope,asset,title,alt_text,rights_holder,rights_basis,attribution):
        parse_id(asset)
        for value,limit in ((title,100),(alt_text,200),(rights_holder,100),(attribution,200)):text(value,limit)
        if rights_basis not in RIGHTS:raise ValueError("MEDIA_RIGHTS_INVALID")
        p=self.authority.require(staff,website,scope,EDIT,asset)
        values=(scope.org_id,scope.event_id,title,alt_text,rights_holder,rights_basis,attribution)
        with self.store.transaction() as db:
            old=db.execute("SELECT org_id,event_id,title,alt_text,rights_holder,rights_basis,attribution FROM media_assets WHERE id=?",(asset,)).fetchone()
            if old:return "created" if tuple(old)==values else "conflict"
            db.execute("INSERT INTO media_assets VALUES(?,?,?,?,?,?,?,?, 'draft',0,NULL,NULL,NULL,NULL)",(asset,*values))
            self.audit(db,p,scope,asset,EDIT)
            return "created"

    def upload(self,staff,website,scope,asset,raw,declared):
        parse_id(asset);p=self.authority.require(staff,website,scope,EDIT,asset)
        data,width,height=normalize(raw,declared);digest=sha256(data).hexdigest()
        with self.store.transaction() as db:
            row=db.execute("SELECT state,revision,sha256 FROM media_assets WHERE id=? AND org_id=? AND event_id=?",(asset,scope.org_id,scope.event_id)).fetchone()
            if not row or row[0]!="draft":return "conflict"
            if row[1]!=0:return "uploaded" if row[1]==1 and row[2]==digest else "conflict"
            db.execute("UPDATE media_assets SET revision=1,pixels=?,width=?,height=?,sha256=? WHERE id=?",(data,width,height,digest,asset))
            self.audit(db,p,scope,asset,EDIT)
            return "uploaded"

    def publication(self,staff,website,scope,asset,expected,publish):
        parse_id(asset)
        if type(expected) is not int or expected<1 or type(publish) is not bool:raise ValueError("MEDIA_REVISION_INVALID")
        p=self.authority.require(staff,website,scope,PUBLISH,asset)
        with self.store.transaction() as db:
            row=db.execute("SELECT state,revision,pixels,sha256 FROM media_assets WHERE id=? AND org_id=? AND event_id=?",(asset,scope.org_id,scope.event_id)).fetchone()
            if not row or row[1]!=expected or row[2] is None or sha256(row[2]).hexdigest()!=row[3]:return "conflict"
            state="published" if publish else "unpublished"
            if row[0]==state:return state
            if not publish and row[0]!="published":return "conflict"
            db.execute("UPDATE media_assets SET state=?,revision=revision+1 WHERE id=?",(state,asset))
            self.audit(db,p,scope,asset,PUBLISH)
            return state


def public_media(store,scope,asset):
    parse_id(asset)
    if not verify_schema(store):return None
    row=store.connection.execute("SELECT pixels,sha256,title,alt_text FROM media_assets WHERE id=? AND org_id=? AND event_id=? AND state='published'",
                                 (asset,scope.org_id,scope.event_id)).fetchone()
    if not row or row[0] is None or sha256(row[0]).hexdigest()!=row[1]:return None
    policy=ProviderPolicy(PROVIDER,"lfc-website-api",{"staff":"https://staff.synthetic.invalid"})
    if not policy.evaluate("website.content.public",RequestScope(scope.org_id,scope.event_id),Resource(PROVIDER,"page",scope.org_id,scope.event_id,asset,published=True),now=0).allowed:return None
    return row[0],row[2],row[3]


def public_gallery(store,scope):
    if not verify_schema(store):return []
    return [dict(zip(("id","title","alt_text","attribution"),row,strict=True)) for row in store.connection.execute(
        "SELECT id,title,alt_text,attribution FROM media_assets WHERE org_id=? AND event_id=? AND state='published' AND pixels IS NOT NULL ORDER BY title,id LIMIT 100",
        (scope.org_id,scope.event_id))]
