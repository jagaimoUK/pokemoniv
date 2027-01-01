"""Private synthetic-test candidate for durable formal-video proof admission.
No automatic migration, public endpoint, credential, provider, or actual issuer wiring.
The injected trusted resolver is a deployment dependency, not a client payload.
A process with DB write access is trusted; deployment must enforce that boundary.
"""
import hashlib
import re
import sqlite3
import time
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import dataclass

from pvpoke_tournament_ai import _owner, digest
from pvpoke_tournament_budget import Denied

MAX_PROVIDER_LEASE = 300  # proposed initial ceiling; no product activation
SCHEMA = """CREATE TABLE tournament_video_formal_bindings_v1(
 owner TEXT NOT NULL,binding_ref TEXT NOT NULL,source_revision TEXT NOT NULL,current_revision TEXT NOT NULL,
 source_sha256 TEXT NOT NULL,asset TEXT NOT NULL,whole_hash_verified INTEGER NOT NULL,asset_verified INTEGER NOT NULL,
 grant_active INTEGER NOT NULL,grant_expires_at INTEGER NOT NULL,active INTEGER NOT NULL,asset_algorithm TEXT NOT NULL,
 source_id TEXT NOT NULL,source_bytes INTEGER NOT NULL,grant_ref TEXT NOT NULL,source_proof_stage TEXT NOT NULL,
 PRIMARY KEY(owner,binding_ref));
CREATE TABLE tournament_video_formal_receipts_v1(
 owner TEXT NOT NULL,receipt_sha256 TEXT NOT NULL,record_ref TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,
 binding_ref TEXT NOT NULL,source_revision TEXT NOT NULL,source_sha256 TEXT NOT NULL,asset TEXT NOT NULL,
 candidate_sha256 TEXT NOT NULL,review_sha256 TEXT NOT NULL,ledger_sha256 TEXT NOT NULL,manifest_sha256 TEXT NOT NULL,
 execution TEXT NOT NULL,adoption_ref TEXT NOT NULL,authority TEXT NOT NULL,stage TEXT NOT NULL,active INTEGER NOT NULL,
 expires_at INTEGER NOT NULL,native_pts_verified INTEGER NOT NULL,source_id TEXT NOT NULL,source_bytes INTEGER NOT NULL,
 grant_ref TEXT NOT NULL,acquisition_ref TEXT NOT NULL,observation_ref TEXT NOT NULL,PRIMARY KEY(owner,receipt_sha256), UNIQUE(owner,execution));
CREATE TABLE tournament_video_formal_review_links_v1(
 owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,version TEXT NOT NULL,
 receipt_sha256 TEXT NOT NULL,review_sha256 TEXT NOT NULL,PRIMARY KEY(owner,roster,source_key,version));
CREATE TABLE tournament_video_formal_leases_v1(
 owner TEXT NOT NULL,binding_ref TEXT NOT NULL,epoch INTEGER NOT NULL,checked_at INTEGER NOT NULL,
 valid_until INTEGER NOT NULL,active INTEGER NOT NULL,PRIMARY KEY(owner,binding_ref),
 FOREIGN KEY(owner,binding_ref) REFERENCES tournament_video_formal_bindings_v1(owner,binding_ref));
CREATE TABLE tournament_video_formal_registrations_v1(
 owner TEXT NOT NULL,execution TEXT NOT NULL,receipt_sha256 TEXT NOT NULL,binding_ref TEXT NOT NULL,
 epoch INTEGER NOT NULL,proof_ref TEXT NOT NULL,issuer_ref TEXT NOT NULL,match_id TEXT NOT NULL,registration_sha256 TEXT NOT NULL,
 PRIMARY KEY(owner,execution),UNIQUE(owner,receipt_sha256),
 FOREIGN KEY(owner,receipt_sha256) REFERENCES tournament_video_formal_receipts_v1(owner,receipt_sha256),
 FOREIGN KEY(owner,binding_ref) REFERENCES tournament_video_formal_bindings_v1(owner,binding_ref));
CREATE TABLE tournament_video_formal_revocations_v1(
 owner TEXT NOT NULL,binding_ref TEXT NOT NULL,epoch INTEGER NOT NULL,revoked_at INTEGER NOT NULL,reason TEXT NOT NULL,
 PRIMARY KEY(owner,binding_ref,epoch));
CREATE TABLE tournament_video_formal_schema_v1(version INTEGER PRIMARY KEY,schema_sha256 TEXT NOT NULL);
"""
_STMTS=tuple(x.strip() for x in SCHEMA.split(";") if x.strip())
_TABLES={re.search(r"CREATE TABLE (\w+)",x).group(1):" ".join(x.split()) for x in _STMTS}
_SCHEMA_SHA=hashlib.sha256(SCHEMA.encode()).hexdigest()
_MARKER="tournament_video_formal_schema_v1"
_HASH=re.compile(r"[a-f0-9]{64}")


def _error(reason="formal_receipt_invalid",status=403):
    raise Denied(reason,status)


def _hex(x):
    return isinstance(x,str) and _HASH.fullmatch(x) is not None


def _atom(x):
    return isinstance(x,str) and 0<len(x)<=512


def _check_schema(db):
    rows=dict(db.execute("SELECT name,sql FROM sqlite_master WHERE type='table'"))
    if any(" ".join((rows.get(n) or "").split())!=sql for n,sql in _TABLES.items()):
        _error("formal_receipt_unavailable",503)
    if db.execute("SELECT version,schema_sha256 FROM "+_MARKER).fetchall()!=[(1,_SCHEMA_SHA)]:
        _error("formal_receipt_unavailable",503)


def install_schema(db):
    """Explicit additive migration, never invoked by production registry or an import.
    Requires an idle isolated/approved DB connection and exclusive writer.
    Failure rolls back all newly added tables; never drops legacy or installed tables.
    """
    if db.in_transaction:
        _error("formal_receipt_unavailable",503)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            db.execute("BEGIN IMMEDIATE")
            names={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if _MARKER in names:
                _check_schema(db)
                return False
            if names.intersection(_TABLES):
                _error("formal_receipt_unavailable",503)
            for ddl in _STMTS:
                db.execute(ddl)
            db.execute("INSERT INTO "+_MARKER+" VALUES(?,?)",(1,_SCHEMA_SHA))
            _check_schema(db)
            return True
    except Denied:
        raise
    except sqlite3.Error:
        _error("formal_receipt_unavailable",503)


@dataclass(frozen=True)
class VerifiedBinding:
    owner: str
    binding_ref: str
    source_id: str
    revision: str
    source_bytes: int
    source_sha256: str
    asset: str
    asset_algorithm: str
    grant_ref: str
    grant_expires_at: int
    checked_at: int
    valid_until: int
    whole_hash_verified: bool
    asset_verified: bool
    grant_active: bool
    owner_acl_verified: bool
    source_proof_stage: str


@dataclass(frozen=True)
class VerifiedIssue:
    binding: VerifiedBinding
    proof_ref: str
    issuer_ref: str
    execution: str
    record_ref: str
    match_id: str
    acquisition_ref: str
    observation_ref: str
    adoption_ref: str
    ledger_sha256: str
    manifest_sha256: str
    expires_at: int
    native_pts_verified: bool
    adopted: bool
    wrapper: dict


def _fresh_binding(b,owner,now):
    if not (type(b) is VerifiedBinding and b.owner==owner and all(_atom(x) for x in
            (b.binding_ref,b.source_id,b.revision,b.grant_ref)) and type(b.source_bytes) is int and b.source_bytes>0
            and _hex(b.source_sha256) and _hex(b.asset)
            and b.asset_algorithm in ("whole_sha256","mp4_block_sha256_v1")
            and b.whole_hash_verified is True and b.asset_verified is True and b.grant_active is True
            and b.owner_acl_verified is True and b.source_proof_stage=="verified_original_complete"
            and all(type(x) is int for x in (b.checked_at,b.valid_until,b.grant_expires_at))
            and b.checked_at<=now<b.valid_until<=min(b.checked_at+MAX_PROVIDER_LEASE,b.grant_expires_at)):
        _error()


def _put_binding(db,b):
    immutable=(b.source_id,b.revision,b.source_bytes,b.source_sha256,b.asset,b.asset_algorithm,b.grant_ref,b.grant_expires_at)
    prior=db.execute("""SELECT source_id,source_revision,source_bytes,source_sha256,asset,asset_algorithm,
        grant_ref,grant_expires_at,current_revision,active,grant_active FROM tournament_video_formal_bindings_v1
        WHERE owner=? AND binding_ref=?""",(b.owner,b.binding_ref)).fetchone()
    lease=db.execute("SELECT epoch,checked_at,valid_until,active FROM tournament_video_formal_leases_v1 WHERE owner=? AND binding_ref=?",
                     (b.owner,b.binding_ref)).fetchone()
    if prior is None:
        if lease is not None:_error("formal_receipt_unavailable",503)
        db.execute("""INSERT INTO tournament_video_formal_bindings_v1 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (b.owner,b.binding_ref,b.revision,b.revision,b.source_sha256,b.asset,1,1,1,b.grant_expires_at,
             1,b.asset_algorithm,b.source_id,b.source_bytes,b.grant_ref,b.source_proof_stage))
        db.execute("INSERT INTO tournament_video_formal_leases_v1 VALUES(?,?,?,?,?,?)",
                   (b.owner,b.binding_ref,1,b.checked_at,b.valid_until,1))
        return 1
    if tuple(prior[:8])!=immutable or prior[8:]!=(b.revision,1,1) or not lease or lease[3]!=1:
        _error()
    epoch,checked,valid,_=lease
    if b.checked_at<checked or (b.checked_at==checked and b.valid_until!=valid):
        _error()  # stale snapshot cannot extend a lease
    db.execute("UPDATE tournament_video_formal_leases_v1 SET checked_at=?,valid_until=? WHERE owner=? AND binding_ref=? AND epoch=?",
               (b.checked_at,b.valid_until,b.owner,b.binding_ref,epoch))
    return epoch


@contextmanager
def _writer_transaction(registry):
    try:
        with closing(registry._db()) as db,db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            _check_schema(db)
            yield db
    except Denied:
        raise
    except sqlite3.Error:
        _error("formal_receipt_unavailable",503)


class PrivateFormalWriter:
    """Internal-only writer; caller supplies references, never proof or wrapper JSON.
    Resolver must independently authenticate producer/issuer/adopter and source snapshot.
    No HTTP route constructs this class; OS/DB isolation and actual resolver are pending.
    """
    def __init__(self,registry,resolver,*,wall=time.time):
        self.registry=registry
        self.resolver=resolver
        self.wall=wall

    def issue(self,actor,proof_ref):
        from pvpoke_battle_video_formal_receipt import require_wrapper
        from pvpoke_tournament_event_analysis import _selected
        owner=_owner(actor)
        if not _atom(proof_ref):_error()
        try:
            p=self.resolver.resolve_verified_issue(owner,proof_ref)
        except Exception:
            _error("formal_receipt_unavailable",503)
        if not (type(p) is VerifiedIssue and p.proof_ref==proof_ref and p.adopted is True
                and p.native_pts_verified is True and all(_atom(x) for x in
                (p.issuer_ref,p.execution,p.record_ref,p.match_id,p.acquisition_ref,p.observation_ref,p.adoption_ref))
                and all(_hex(x) for x in (p.ledger_sha256,p.manifest_sha256))
                and type(p.expires_at) is int):
            _error()
        b=p.binding
        with _writer_transaction(self.registry) as db:
            now=int(self.wall());_fresh_binding(b,owner,now)
            if not now<p.expires_at<=b.grant_expires_at:_error()
            if type(p.wrapper) is not dict:_error()
            # Never return the trusted resolver cached mutable document by reference.
            w=require_wrapper(deepcopy(p.wrapper),p.record_ref)
            if w["source_sha256"]!=b.source_sha256 or w["review"].get("asset")!=b.asset:_error()
            record,=_selected(db,owner,[w["record_ref"]])
            epoch=_put_binding(db,b)
            review_sha=digest(w["review"])
            registration_sha=digest([owner,p.proof_ref,p.issuer_ref,p.execution,b.binding_ref,p.match_id,b.revision,
                b.source_id,b.source_bytes,b.source_sha256,b.asset,b.asset_algorithm,b.grant_ref,record.roster,
                record.source,w["record_ref"],w["formal_receipt_sha256"],w["candidate_sha256"],review_sha,
                p.ledger_sha256,p.manifest_sha256,p.acquisition_ref,p.observation_ref,p.adoption_ref,p.expires_at])
            prior=db.execute("""SELECT receipt_sha256,binding_ref,epoch,proof_ref,issuer_ref,match_id,registration_sha256
                FROM tournament_video_formal_registrations_v1 WHERE owner=? AND execution=?""",(owner,p.execution)).fetchone()
            exact=(w["formal_receipt_sha256"],b.binding_ref,epoch,p.proof_ref,p.issuer_ref,p.match_id,registration_sha)
            if prior is not None:
                if tuple(prior)!=exact:_error("formal_receipt_conflict",409)
                old=db.execute("SELECT active,expires_at,review_sha256 FROM tournament_video_formal_receipts_v1 WHERE owner=? AND receipt_sha256=?",
                               (owner,exact[0])).fetchone()
                if old!=(1,p.expires_at,review_sha):_error()
                return w
            if db.execute("SELECT 1 FROM tournament_video_formal_receipts_v1 WHERE owner=? AND receipt_sha256=?",
                          (owner,w["formal_receipt_sha256"])).fetchone():
                _error("formal_receipt_conflict",409)
            db.execute("INSERT INTO tournament_video_formal_receipts_v1 VALUES("+",".join("?" for _ in range(25))+")",
                (owner,w["formal_receipt_sha256"],w["record_ref"],record.roster,record.source,b.binding_ref,b.revision,
                b.source_sha256,b.asset,w["candidate_sha256"],review_sha,p.ledger_sha256,p.manifest_sha256,
                p.execution,p.adoption_ref,"authorized_adoption_registry","approved_formal_observations",1,p.expires_at,
                1,b.source_id,b.source_bytes,b.grant_ref,p.acquisition_ref,p.observation_ref))
            db.execute("INSERT INTO tournament_video_formal_registrations_v1 VALUES(?,?,?,?,?,?,?,?,?)",
                       (owner,p.execution,*exact))
            return w

    def revoke(self,actor,binding_ref,reason):
        """Authorized internal operator revokes future formal use, never deletes raw notes."""
        owner=_owner(actor)
        if not _atom(binding_ref) or reason not in ("grant_revoked","source_changed","adoption_revoked","operator_stop"):
            _error()
        with _writer_transaction(self.registry) as db:
            row=db.execute("SELECT epoch,active FROM tournament_video_formal_leases_v1 WHERE owner=? AND binding_ref=?",
                           (owner,binding_ref)).fetchone()
            if row is None:_error()
            if row[1]==0:return row[0]
            epoch=row[0]+1
            db.execute("UPDATE tournament_video_formal_leases_v1 SET active=0,epoch=? WHERE owner=? AND binding_ref=?",(epoch,owner,binding_ref))
            db.execute("UPDATE tournament_video_formal_bindings_v1 SET active=0,grant_active=0 WHERE owner=? AND binding_ref=?",(owner,binding_ref))
            db.execute("INSERT INTO tournament_video_formal_revocations_v1 VALUES(?,?,?,?,?)",
                       (owner,binding_ref,epoch,int(self.wall()),reason))
            return epoch


def require_registered_fresh(db,owner,binding_ref,receipt_sha,execution,now):
    """Called only inside existing R01 save transaction; no provider I/O."""
    if not db.in_transaction:_error("formal_receipt_unavailable",503)
    try:
        _check_schema(db)
        row=db.execute("""SELECT l.epoch,l.checked_at,l.valid_until,l.active,r.epoch,
            r.proof_ref,r.issuer_ref,r.registration_sha256,r.match_id,b.source_revision,b.source_id,b.source_bytes,
            b.source_sha256,b.asset,b.asset_algorithm,b.grant_ref,f.roster,f.source_key,f.record_ref,
            f.receipt_sha256,f.candidate_sha256,f.review_sha256,f.ledger_sha256,f.manifest_sha256,
            f.acquisition_ref,f.observation_ref,f.adoption_ref,f.expires_at
            FROM tournament_video_formal_leases_v1 l
            JOIN tournament_video_formal_registrations_v1 r ON l.owner=r.owner AND l.binding_ref=r.binding_ref
            JOIN tournament_video_formal_bindings_v1 b ON b.owner=l.owner AND b.binding_ref=l.binding_ref
            JOIN tournament_video_formal_receipts_v1 f ON f.owner=r.owner AND f.receipt_sha256=r.receipt_sha256
              AND f.execution=r.execution AND f.binding_ref=r.binding_ref
            WHERE l.owner=? AND l.binding_ref=? AND r.receipt_sha256=? AND r.execution=?""",
            (owner,binding_ref,receipt_sha,execution)).fetchone()
    except sqlite3.Error:
        _error("formal_receipt_unavailable",503)
    if not (row and all(type(row[i]) is int for i in (0,1,2,3,4))
            and row[0]>0 and row[0]==row[4] and row[3]==1 and row[1]<=now<row[2]<=row[1]+MAX_PROVIDER_LEASE
            and _atom(row[5]) and _atom(row[6]) and _hex(row[7]) and _atom(row[8])
            and row[7]==digest([owner,row[5],row[6],execution,binding_ref,*row[8:]])):
        _error()
