"""Private composition for the existing formal R01 boundary; default remains off.

The host must separately provide a trusted proof resolver, operator authorizer and
owner allowlist. These are process-side capabilities, never request data. This
module does not provision a role, run DDL, authenticate a provider, or establish
that a proof is trusted. The existing writer/registry perform those checks.
"""
from pathlib import Path

from pvpoke_battle_video_formal_store import PrivateFormalWriter
from pvpoke_tournament_ai import _owner
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry


class FormalReviewRuntime:
    """Explicit internal composition for one existing storage and allowed owners."""

    def __init__(self, storage, catalog, *, verified_resolver, operator_authorizer,
                 allowed_owners):
        if (type(allowed_owners) is not frozenset or not allowed_owners
                or not all(isinstance(x, str) and len(x) == 64
                           and all(c in "0123456789abcdef" for c in x) for x in allowed_owners)
                or not callable(getattr(verified_resolver, "resolve_verified_issue", None))
                or not callable(operator_authorizer)):
            raise ValueError("trusted formal runtime dependencies required")
        self._storage = Path(storage).resolve(strict=True)
        self._catalog = catalog
        self._resolver = verified_resolver
        self._operator_authorizer = operator_authorizer
        self._allowed = allowed_owners

    def registry_for_request(self, storage, catalog, actor):
        # This does not resolve proofs or issue, refresh or revoke anything.
        # The formal save still requires a fresh durable receipt in its own DB
        # transaction. Raw/legacy routes never call this composition.
        try:
            enabled = (_owner(actor) in self._allowed
                       and Path(storage).resolve(strict=True) == self._storage)
        except (Denied, OSError, RuntimeError, ValueError):
            enabled = False
        return TournamentRegistry(storage, catalog, formal_review_enabled=enabled)

    def _private_writer(self, operator, actor, action, ref):
        owner = _owner(actor)
        if (owner not in self._allowed or operator is None or not isinstance(ref, str)
                or not 0 < len(ref) <= 512):
            raise Denied("formal_operator_denied", 403)
        try:
            permitted = self._operator_authorizer(operator, owner, action, ref) is True
        except Exception:
            raise Denied("formal_operator_unavailable", 503) from None
        if not permitted:
            raise Denied("formal_operator_denied", 403)
        return PrivateFormalWriter(TournamentRegistry(self._storage, self._catalog), self._resolver)

    def issue(self, operator, actor, proof_ref):
        """Private process operation; no HTTP/MCP route; proof reference only."""
        return self._private_writer(operator, actor, "issue", proof_ref).issue(actor, proof_ref)

    def revoke(self, operator, actor, binding_ref, reason):
        """Private process operation; existing writer records durable revocation."""
        return self._private_writer(operator, actor, "revoke", binding_ref).revoke(actor, binding_ref, reason)
