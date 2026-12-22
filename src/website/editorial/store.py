"""Additive checksummed Website-owned page/revision store."""
import re
from lfc_foundation.data import LocalStore,Migration,MigrationRunner
from lfc_foundation.diagnostic import SqliteAudit

PROVIDER="LFC-Website"
MIGRATIONS=(Migration(1,"Website content scopes and immutable revisions",(
    "CREATE TABLE editorial_pages(id TEXT PRIMARY KEY,org_id TEXT NOT NULL,event_id TEXT NOT NULL,slug TEXT NOT NULL,draft_revision INTEGER NOT NULL CHECK(draft_revision>0),published_revision INTEGER,UNIQUE(org_id,event_id,id),UNIQUE(org_id,event_id,slug))",
    "CREATE TABLE editorial_revisions(page_id TEXT NOT NULL,revision INTEGER NOT NULL CHECK(revision>0),org_id TEXT NOT NULL,event_id TEXT NOT NULL,title TEXT NOT NULL,body TEXT NOT NULL,editor TEXT NOT NULL,created_at INTEGER NOT NULL,PRIMARY KEY(page_id,revision),FOREIGN KEY(org_id,event_id,page_id) REFERENCES editorial_pages(org_id,event_id,id))",
    "CREATE TABLE editorial_publication_history(id TEXT PRIMARY KEY,page_id TEXT NOT NULL,org_id TEXT NOT NULL,event_id TEXT NOT NULL,revision INTEGER NOT NULL,actor TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN ('published','unpublished')),occurred_at INTEGER NOT NULL,FOREIGN KEY(org_id,event_id,page_id) REFERENCES editorial_pages(org_id,event_id,id),FOREIGN KEY(page_id,revision) REFERENCES editorial_revisions(page_id,revision))",
    "CREATE INDEX editorial_scope ON editorial_pages(org_id,event_id,slug)",
)),Migration(2,"Normalized media assets and rights metadata",(
    "CREATE TABLE media_assets(id TEXT PRIMARY KEY,org_id TEXT NOT NULL,event_id TEXT NOT NULL,title TEXT NOT NULL,alt_text TEXT NOT NULL,rights_holder TEXT NOT NULL,rights_basis TEXT NOT NULL,attribution TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN ('draft','published','unpublished')),revision INTEGER NOT NULL CHECK(revision>=0),width INTEGER,height INTEGER,sha256 TEXT,pixels BLOB,UNIQUE(org_id,event_id,id))",
    "CREATE INDEX media_scope ON media_assets(org_id,event_id,state)",
)),)


def require(store):
    if type(store) is not LocalStore or store.config.owner!=PROVIDER or store.config.profile!="test":
        raise ValueError("TEST_EDITORIAL_STORE_REQUIRED")


def migrate(store):
    require(store)
    result=MigrationRunner(store).apply(MIGRATIONS)
    SqliteAudit(store.connection,PROVIDER).create_schema()
    return result


def verify_schema(store):
    require(store)
    try:
        rows=store.connection.execute("SELECT number,checksum FROM lfc_schema_migrations ORDER BY number").fetchall()
        expected=[(m.number,m.checksum()) for m in MIGRATIONS]
        required={re.match(r"CREATE (?:TABLE|INDEX) ([A-Za-z0-9_]+)",ddl).group(1):ddl for m in MIGRATIONS for ddl in m.statements}
        actual=dict(store.connection.execute("SELECT name,sql FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%' AND name NOT LIKE 'lfc_%'").fetchall())
        audit=store.connection.execute("SELECT sql FROM sqlite_schema WHERE name='lfc_audit_v1'").fetchone()
        return (rows==expected and actual==required and
                audit==('CREATE TABLE lfc_audit_v1(id TEXT PRIMARY KEY, provider TEXT NOT NULL, payload BLOB NOT NULL)',) and
                store.connection.execute("PRAGMA foreign_key_check").fetchone() is None and
                store.connection.execute("PRAGMA integrity_check").fetchall()==[("ok",)])
    except Exception:return False
