"""Join independent trusted issuer, source and adoption ports for the private writer.

These ports are host-provided authenticated read interfaces, not caller JSON.
This module does not implement their authentication/identity, provider access,
producer/issuer validation, DDL, revocation delivery, or product activation.
A known absent/revoked record returns None; an unavailable port raises. The
existing writer maps absent/invalid to 403 and operational failure to 503.
"""
from copy import deepcopy
from dataclasses import dataclass, replace
import time

from pvpoke_battle_video_formal_receipt import require_wrapper
from pvpoke_battle_video_formal_store import MAX_PROVIDER_LEASE, VerifiedBinding, VerifiedIssue, _atom, _fresh_binding, _hex
from pvpoke_tournament_budget import Denied


@dataclass(frozen=True)
class CurrentIssued:
    """Live authoritative issuer lookup; contains the existing immutable issue."""
    issue: VerifiedIssue
    active: bool
    checked_at: int
    valid_until: int


@dataclass(frozen=True)
class CurrentAdoption:
    """Current authoritative adoption lookup, bound to prior observed evidence."""
    owner: str
    adoption_ref: str
    observation_ref: str
    execution: str
    record_ref: str
    match_id: str
    source_id: str
    revision: str
    source_bytes: int
    source_sha256: str
    asset: str
    ledger_sha256: str
    manifest_sha256: str
    decision: str
    authority: str
    review_scope: str
    active: bool
    expires_at: int
    checked_at: int
    valid_until: int


def _fresh_window(checked, until, expiry, now):
    return (all(type(v) is int for v in (checked,until,expiry))
            and checked<=now<until<=min(checked+MAX_PROVIDER_LEASE,expiry))


def _original_key(b):
    return (b.owner,b.binding_ref,b.source_id,b.revision,b.source_bytes,b.source_sha256,
            b.asset,b.asset_algorithm,b.grant_ref,b.grant_expires_at,b.source_proof_stage)


class VerifiedIssueResolver:
    """Existing `resolve_verified_issue(owner, proof_ref)` trusted-port adapter.

    Each lookup is scoped by owner and exact private reference. The issued
    record must already have been verified by the independent producer/issuer
    authority. Source lookup must establish current ACL, immutable revision,
    complete original hash and asset independently. Adoption lookup must be
    current and independently authenticate the authoritative adoption registry.
    Never derive these capabilities from a user wrapper or storage metadata.
    """
    def __init__(self, *, read_issued, read_source, read_adoption, wall=time.time):
        if not all(callable(v) for v in (read_issued,read_source,read_adoption,wall)):
            raise ValueError("trusted evidence ports required")
        self._read_issued=read_issued
        self._read_source=read_source
        self._read_adoption=read_adoption
        self._wall=wall

    def resolve_verified_issue(self, owner, proof_ref):
        if not (_hex(owner) and _atom(proof_ref)):
            return None
        observation=self._read_issued(owner,proof_ref)
        if type(observation) is not CurrentIssued or observation.active is not True:
            return None
        issued=observation.issue
        if not (type(issued) is VerifiedIssue and type(issued.binding) is VerifiedBinding
                and issued.binding.owner==owner and issued.proof_ref==proof_ref
                and issued.adopted is True and issued.native_pts_verified is True
                and all(_atom(v) for v in (issued.issuer_ref,issued.execution,issued.record_ref,issued.match_id,
                    issued.acquisition_ref,issued.observation_ref,issued.adoption_ref,issued.binding.binding_ref))
                and _hex(issued.ledger_sha256) and _hex(issued.manifest_sha256)
                and type(issued.expires_at) is int):
            return None
        # Validate the historical binding at its own snapshot time. Current
        # freshness is checked independently; a verified old snapshot may be
        # renewed only by a newer independently authenticated source observation.
        original=issued.binding
        if type(original.checked_at) is not int:
            return None
        try:
            _fresh_binding(original,owner,original.checked_at)
        except Denied:
            return None
        source=self._read_source(owner,original.binding_ref)
        if type(source) is not VerifiedBinding or _original_key(source)!=_original_key(original):
            return None
        adoption=self._read_adoption(owner,issued.adoption_ref)
        now=int(self._wall())  # measure after lookups, not before a slow authority call
        if type(adoption) is not CurrentAdoption:
            return None
        if (type(source.grant_expires_at) is not int or type(adoption.source_bytes) is not int
                or not _fresh_window(observation.checked_at,observation.valid_until,issued.expires_at,now)
                or not _fresh_window(adoption.checked_at,adoption.valid_until,adoption.expires_at,now)
                or not (issued.expires_at>now and type(adoption.expires_at) is int
                        and now<issued.expires_at<=min(source.grant_expires_at,adoption.expires_at))
                or type(source.checked_at) is not int or type(source.valid_until) is not int
                or source.checked_at<original.checked_at
                or (source.checked_at==original.checked_at and source.valid_until!=original.valid_until)
                or adoption.active is not True or adoption.decision!="accepted_formal_observations"
                or adoption.authority!="authorized_adoption_registry" or adoption.review_scope!="observations_only"):
            return None
        if (adoption.owner,adoption.adoption_ref,adoption.observation_ref,adoption.execution,
            adoption.record_ref,adoption.match_id,adoption.source_id,adoption.revision,adoption.source_bytes,
            adoption.source_sha256,adoption.asset,adoption.ledger_sha256,adoption.manifest_sha256)!=(
            owner,issued.adoption_ref,issued.observation_ref,issued.execution,issued.record_ref,issued.match_id,
            source.source_id,source.revision,source.source_bytes,source.source_sha256,source.asset,
            issued.ledger_sha256,issued.manifest_sha256):
            return None
        try:
            _fresh_binding(source,owner,now)
            wrapper=require_wrapper(deepcopy(issued.wrapper),issued.record_ref)
        except Denied:
            return None
        if wrapper["source_sha256"]!=source.source_sha256 or wrapper["review"].get("asset")!=source.asset:
            return None
        # The stored lease must never outlive any of the three independently
        # current snapshots. Retain the actual source checked_at: the existing
        # writer refuses an extension obtained by merely replaying that snapshot.
        binding=replace(source,valid_until=min(source.valid_until,observation.valid_until,adoption.valid_until))
        # The writer still verifies actual record scope, durable epoch, review
        # digest and immutable execution before DB writes. Receipt expiry unchanged.
        return replace(issued,binding=binding,wrapper=wrapper)
