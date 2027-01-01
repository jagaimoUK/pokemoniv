"""Private server-side formal-review admission. No public issuance/write API or schema migration."""
import re
import sqlite3
import time

from pvpoke_tournament_ai import digest
from pvpoke_tournament_budget import Denied

FORMAL_SCHEMA = "battle_video_batch_import_v1"
FORMAL_CLASS = "approved_formal_observations"
_HASH = re.compile(r"[a-f0-9]{64}")
_KEYS = {"schema", "artifact_class", "formal_receipt_sha256", "record_ref",
         "source_sha256", "candidate_sha256", "review"}


def _hex(value):
    return isinstance(value, str) and _HASH.fullmatch(value) is not None


def _deny():
    raise Denied("formal_receipt_invalid", 403)


def require_wrapper(value, ref):
    if not (type(value) is dict and set(value) == _KEYS
            and value["schema"] == FORMAL_SCHEMA and value["artifact_class"] == FORMAL_CLASS
            and isinstance(ref, str) and 0 < len(ref) <= 512 and value["record_ref"] == ref
            and all(_hex(value[k]) for k in ("formal_receipt_sha256", "source_sha256", "candidate_sha256"))
            and type(value["review"]) is dict and value["review"].get("schema") == "battle_video_review_v2"):
        _deny()
    return value


def require_issued(db, owner, record, ref, review, wrapper):
    """Resolve independent, durable state in the same BEGIN IMMEDIATE as R01 save.
    A client wrapper is input, never evidence or authority. No source SHA is added to raw v2.
    Table creation, trusted producer/adopter registration/revocation are deliberately absent.
    """
    if not db.in_transaction:
        raise Denied("formal_receipt_unavailable", 503)
    require_wrapper(wrapper, ref)
    try:
        requested_digest = digest(review)
        if requested_digest != digest(wrapper["review"]):
            _deny()  # preserve_same_clip or other edits cannot silently change adopted evidence
        row = db.execute("""SELECT r.record_ref,r.roster,r.source_key,r.binding_ref,r.source_revision,
                   r.source_sha256,r.asset,r.candidate_sha256,r.review_sha256,r.ledger_sha256,
                   r.manifest_sha256,r.execution,r.adoption_ref,r.authority,r.stage,r.active,r.expires_at,
                   r.native_pts_verified,r.source_id,r.source_bytes,r.grant_ref,r.acquisition_ref,r.observation_ref,
                   b.source_revision,b.current_revision,b.source_sha256,b.asset,
                   b.whole_hash_verified,b.asset_verified,b.grant_active,b.grant_expires_at,b.active,
                   b.asset_algorithm,b.source_id,b.source_bytes,b.grant_ref,b.source_proof_stage
            FROM tournament_video_formal_receipts_v1 r
            JOIN tournament_video_formal_bindings_v1 b ON b.owner=r.owner AND b.binding_ref=r.binding_ref
            WHERE r.owner=? AND r.receipt_sha256=?""",
            (owner, wrapper["formal_receipt_sha256"])).fetchone()
    except Denied:
        raise
    except (sqlite3.Error, TypeError, ValueError, OverflowError):
        raise Denied("formal_receipt_unavailable", 503) from None
    if row is None:
        _deny()
    (record_ref, roster, source_key, binding_ref, revision, source_sha, asset,
     candidate_sha, review_sha, ledger_sha, manifest_sha, execution, adoption_ref, authority,
     stage, active, expiry, native_pts, source_id, source_bytes, grant_ref, acquisition_ref, observation_ref,
     binding_revision, current_revision, bound_sha,
     bound_asset, whole_verified, asset_verified, grant_active, grant_expiry, binding_active,
     algorithm, bound_source_id, bound_source_bytes, bound_grant, source_proof_stage) = row
    now = int(time.time())
    if not (record_ref == ref and roster == record.roster and source_key == record.source
            and isinstance(binding_ref, str) and binding_ref and isinstance(revision, str) and revision
            and revision == binding_revision == current_revision
            and isinstance(source_id, str) and source_id and source_id == bound_source_id
            and type(source_bytes) is int and source_bytes > 0 and source_bytes == bound_source_bytes
            and isinstance(grant_ref, str) and grant_ref and grant_ref == bound_grant
            and isinstance(acquisition_ref, str) and acquisition_ref and isinstance(observation_ref, str) and observation_ref
            and source_proof_stage == "verified_original_complete"
            and source_sha == bound_sha == wrapper["source_sha256"]
            and asset == bound_asset == review.get("asset")
            and candidate_sha == wrapper["candidate_sha256"] and review_sha == requested_digest
            and all(_hex(v) for v in (source_sha, asset, candidate_sha, review_sha, ledger_sha, manifest_sha))
            and isinstance(execution, str) and execution and isinstance(adoption_ref, str) and adoption_ref
            and authority == "authorized_adoption_registry" and stage == FORMAL_CLASS
            and active == binding_active == whole_verified == asset_verified == grant_active == native_pts == 1
            and type(expiry) is int and type(grant_expiry) is int and now < expiry and now < grant_expiry
            and algorithm in ("whole_sha256", "mp4_block_sha256_v1")):
        _deny()
    from pvpoke_battle_video_formal_store import require_registered_fresh
    require_registered_fresh(db,owner,binding_ref,wrapper["formal_receipt_sha256"],execution,now)
    return wrapper["formal_receipt_sha256"], requested_digest


def link_verified(db, identity, version, verified):
    """Record provenance only for the exact saved version; idempotent under same transaction.
    Keep legacy raw notes unchanged, no formal metadata in normal review or game rows.
    """
    if not db.in_transaction:
        raise Denied("formal_receipt_unavailable", 503)
    receipt_sha, review_sha = verified
    try:
        current = db.execute("""SELECT receipt_sha256,review_sha256
            FROM tournament_video_formal_review_links_v1
            WHERE owner=? AND roster=? AND source_key=? AND version=?""", (*identity, version)).fetchone()
        if current is not None:
            if tuple(current) != verified:
                raise Denied("formal_receipt_conflict", 409)
            return
        db.execute("""INSERT INTO tournament_video_formal_review_links_v1
            (owner,roster,source_key,version,receipt_sha256,review_sha256) VALUES(?,?,?,?,?,?)""",
            (*identity, version, receipt_sha, review_sha))
    except sqlite3.Error:
        raise Denied("formal_receipt_unavailable", 503) from None
