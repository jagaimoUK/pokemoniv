"""Internal-only, in-memory capture proof for an active pinned practice battle.

No route, persistence, user-facing serialization, auth logic, or logging.
The scope argument may only come from already-authenticated server context.
"""
from hashlib import sha256
import hmac
import json
from time import monotonic

from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_generated_shield import GeneratedShieldReplay
from pvpoke_tactical_replay_eligibility import (
    CHECKPOINT_SCHEMA, ENGINE_REVISION, MAX_ACTIONS,
    ReplayEligibility, assess_past_replay, inspect_past_replay,
)
from pvpoke_team_battle import BattleRequestError, MAX_QUICK_GAMEMASTER_BYTES, SCOPE, SESSION_ID, stage_fixed_gamemaster

MAX_CHECKPOINT_BYTES = 256 * 1024


def _has_scope(expected, authenticated_scope):
    return (type(authenticated_scope) is str and SCOPE.fullmatch(authenticated_scope) is not None and
            hmac.compare_digest(expected, authenticated_scope))


class ServerCheckpoint:
    """Opaque proof; standard repr/JSON/dataclasses cannot serialise replay details."""

    __slots__ = ("_scope", "_archive", "_master")

    def __init__(self, scope, archive, master):
        self._scope = scope
        self._archive = archive
        self._master = master

    def __repr__(self):
        return "<ServerCheckpoint internal only>"

    def __reduce_ex__(self, _protocol):
        raise TypeError("Internal checkpoint cannot be serialized")

    def save_to(self, store, owner, authenticated_scope):
        if not _has_scope(self._scope, authenticated_scope):
            raise BattleRequestError(404, "Battle session not found")
        return store.save_native(owner, self._archive)

    def verify(self, authenticated_scope, *, engine_revision):
        """Return only the eligibility; never return the checkpoint to a client."""
        if not _has_scope(self._scope, authenticated_scope):
            raise BattleRequestError(404, "Battle session not found")
        checkpoint = json.loads(self._archive)
        if type(engine_revision) is not str or engine_revision != checkpoint["engine_revision"]:
            return ReplayEligibility("version_mismatch")
        record = {"battle_id": checkpoint["battle_id"], "source": "simulation"}
        try:
            # Stage GameMaster bytes only. The checkpoint itself stays in memory.
            with stage_fixed_gamemaster(self._master) as game_data:
                return assess_past_replay(record, trusted_checkpoint=checkpoint,
                                          gamemaster=game_data, engine_revision=engine_revision)
        except OSError:
            return ReplayEligibility("verification_unavailable")


def capture_checkpoint(sessions, authenticated_scope, battle_id, *, engine_revision, expected_revision=None, allow_quick=False, allow_generated=True):
    """Capture a candidate decision without modifying the battle or its expiry."""
    if (type(authenticated_scope) is not str or SCOPE.fullmatch(authenticated_scope) is None or
            type(battle_id) is not str or SESSION_ID.fullmatch(battle_id) is None):
        raise BattleRequestError(404, "Battle session not found")
    with sessions._lock:
        session = sessions._sessions.get(battle_id)
        if session is None or not _has_scope(session.scope, authenticated_scope):
            raise BattleRequestError(404, "Battle session not found")
    if not session.lock.acquire(blocking=False):
        raise BattleRequestError(409, "Battle action is in progress")
    try:
        if session.closed or session.expires_at <= monotonic():
            raise BattleRequestError(404, "Battle session not found")
        if type(engine_revision) is not str or ENGINE_REVISION.fullmatch(engine_revision) is None:
            raise BattleRequestError(422, "Verified engine revision required")
        if expected_revision is not None and expected_revision != session.revision:
            raise BattleRequestError(409, "Battle revision changed")
        frontier = session.fixed_replay
        if not session.quick or session.status != "battle" or session.observation is None:
            raise BattleRequestError(422, "Active pinned tactical practice required")
        try:
            if allow_generated and isinstance(frontier, GeneratedShieldReplay) and frontier.prefix is not None:
                prefix, seed, master = frontier.prefix, frontier.seed, frontier.gamemaster
            elif allow_quick and frontier is None and session.master_files is not None:
                # Internal path pinned by BattleSessions.start for the worker.
                with session.environment._gamemaster.open("rb") as source:
                    master = source.read(MAX_QUICK_GAMEMASTER_BYTES + 1)
                prefix, seed = (), session.seed
            else:
                raise BattleRequestError(422, "Active pinned tactical practice required")
            if len(master) > MAX_QUICK_GAMEMASTER_BYTES or len(prefix) + len(session.review_actions) > MAX_ACTIONS:
                raise BattleRequestError(422, "Checkpoint exceeds replay limits")
            observation = session.environment.observe()
            history = session.environment.private_replay()
            if (history["game_data_sha256"] != sha256(master).hexdigest() or history["result"] is not None or
                    history["seed"] != seed or len(history["decisions"]) > MAX_ACTIONS or
                    history["state"]["turn"] != observation["turn"] or
                    any(observation[key] != session.observation[key] for key in ("turn", "elapsed_ms", "phase"))):
                raise ValueError("Inconsistent native capture")
            # Session IDs are URL-safe and may start with "-" or "_". The
            # archive contract needs an alphanumeric first character.
            record_id = "sim:" + battle_id
            if expected_revision is not None:
                record_id += f":{expected_revision}"
            checkpoint = {"schema": CHECKPOINT_SCHEMA, "battle_id": record_id, "engine_revision": engine_revision,
                          "elapsed_ms": observation["elapsed_ms"],
                          "player_actions": [*prefix, *session.review_actions], "history": history}
            if inspect_past_replay({"battle_id":record_id,"source":"simulation"}, trusted_checkpoint=checkpoint,
                                   engine_revision=engine_revision).status != "ready":
                raise ValueError("Unsupported native capture")
            archive = json.dumps(checkpoint, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        except (OSError, NativeStepError, ValueError, KeyError, TypeError, RecursionError):
            # Suppress details and stack context from the native/JSON exception.
            raise BattleRequestError(422, "Checkpoint could not be verified") from None
        if len(archive) > MAX_CHECKPOINT_BYTES:
            raise BattleRequestError(422, "Checkpoint exceeds replay limits")
        return ServerCheckpoint(authenticated_scope, archive, master)
    finally:
        session.lock.release()
