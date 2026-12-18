"""Isolated preflight and verification for a past native tactical decision.

This adapter does not open a record store or accept a browser request. The
caller must load both objects from the same authenticated owner's records.
CSV observations (including rows labelled simulation) are never evidence of
exact engine replay on their own.
"""
from dataclasses import dataclass
import json
import re
from time import monotonic

from pvpoke_rl_step_client import NativeStepError
from pvpoke_rl_team_env import SCHEMA as NATIVE_SCHEMA, ThreeVThreeEnvironment

CHECKPOINT_SCHEMA = "tactical-native-checkpoint-v1"
RESULT_SCHEMA = "tactical-replay-eligibility-v1"
RECORD_SOURCES = frozenset(("manual", "video", "public", "simulation"))
RECORD_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_:.-]{0,79}")
ENGINE_REVISION = re.compile(r"[a-f0-9]{40}")
DATA_SHA256 = re.compile(r"[a-f0-9]{64}")
ACTIONS = frozenset(("wait", "fast", "charge_0", "charge_1", "charge_2", "shield_yes", "shield_no",
                     "switch_0", "switch_1", "switch_2"))
SWIPE = re.compile(r"(charge_[0-2]):(0|[1-9]|1[0-9]|2[0-4])\Z")


def _action_base(action):
    if type(action) is not str:
        return None
    if action in ACTIONS:
        return action
    match = SWIPE.fullmatch(action)
    return match[1] if match else None


PHASES = frozenset(("turn", "shield", "replace"))
MISSING_FIELDS = ("turn", "actions", "hp", "energy", "clock", "engine_provenance", "events")
MAX_ACTIONS = 900
MAX_TIME = 10
WORKER_TIMEOUT_SECONDS = 3


@dataclass(frozen=True, slots=True)
class ReplayEligibility:
    status: str
    missing: tuple[str, ...] = ()

    def summary(self):
        """Return a safe result; no carried seed, roster, action, or trace details."""
        return {"schema": RESULT_SCHEMA, "status": self.status, "missing": list(self.missing)}


def _is_int(value, lo, hi):
    return type(value) is int and lo <= value <= hi


def _known_dict(value):
    return value if type(value) is dict else {}


def _canonical(value):
    """Distinguish JSON types such as false and numeric zero in comparisons."""
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _check_fields(checkpoint, history):
    missing = set()
    invalid = False

    def bounded(value, name, lo, hi):
        nonlocal invalid
        if value is None:
            missing.add(name)
        elif not _is_int(value, lo, hi):
            invalid = True

    state = _known_dict(history.get("state"))
    bounded(state.get("turn"), "turn", 1, 501)
    bounded(checkpoint.get("elapsed_ms"), "clock", 0, 240_000)
    ui_actions = checkpoint.get("player_actions")
    if ui_actions is None:
        missing.add("actions")
    elif (type(ui_actions) is not list or len(ui_actions) > MAX_ACTIONS or
          any(_action_base(action) is None for action in ui_actions)):
        invalid = True
    decisions = history.get("decisions")
    if decisions is None:
        missing.add("actions")
    elif type(decisions) is not list or len(decisions) > MAX_ACTIONS:
        invalid = True
    else:
        for decision in decisions:
            step = _known_dict(decision)
            bounded(step.get("turn"), "turn", 1, 501)
            phase, actions = step.get("phase"), step.get("actions")
            if phase is None or actions is None:
                missing.add("actions")
            elif (type(phase) is not str or phase not in PHASES or type(actions) is not list or
                  len(actions) != 2 or any(type(action) is not str or action not in ACTIONS for action in actions)):
                invalid = True
    events = history.get("events")
    if events is None:
        missing.add("events")
    elif type(events) is not list or len(events) > MAX_ACTIONS * 12:
        invalid = True
    else:
        for index, event in enumerate(events, start=1):
            if (type(event) is not dict or not _is_int(event.get("seq"), index, index)
                    or not _is_int(event.get("turn"), 1, 501)):
                invalid = True
                break
    sides = state.get("sides")
    if sides is None or (type(sides) is list and len(sides) < 2):
        missing.update(("hp", "energy", "clock"))
    elif type(sides) is not list or len(sides) != 2:
        invalid = True
    else:
        for side in sides:
            side = _known_dict(side)
            bounded(side.get("switch_timer_ms"), "clock", 0, 240_000)
            team = side.get("team")
            if team is None or (type(team) is list and len(team) < 3):
                missing.update(("hp", "energy", "clock"))
                continue
            if type(team) is not list or len(team) != 3:
                invalid = True
                continue
            for member in team:
                member = _known_dict(member)
                hp, limit = member.get("hp"), member.get("max_hp")
                bounded(hp, "hp", 0, 10_000)
                bounded(limit, "hp", 1, 10_000)
                if type(hp) is int and type(limit) is int and hp > limit:
                    invalid = True
                bounded(member.get("energy_points"), "energy", 0, 100)
                bounded(member.get("cooldown_ms"), "clock", 0, 240_000)
    engine = checkpoint.get("engine_revision")
    data = history.get("game_data_sha256")
    for value, pattern in ((engine, ENGINE_REVISION), (data, DATA_SHA256)):
        if value is None:
            missing.add("engine_provenance")
        elif type(value) is not str or not pattern.fullmatch(value):
            invalid = True
    return invalid, tuple(key for key in MISSING_FIELDS if key in missing)


def inspect_past_replay(record, *, trusted_checkpoint=None, engine_revision=None):
    """Check source, completeness and version before creating a worker."""
    if type(record) is not dict:
        return ReplayEligibility("invalid_record")
    battle_id, source = record.get("battle_id"), record.get("source")
    if (type(battle_id) is not str or not RECORD_ID.fullmatch(battle_id) or
            type(source) is not str or source not in RECORD_SOURCES):
        return ReplayEligibility("invalid_record")
    if trusted_checkpoint is None:
        return ReplayEligibility("missing_data", MISSING_FIELDS)
    if source != "simulation":
        return ReplayEligibility("not_native_source")
    if (type(trusted_checkpoint) is not dict or trusted_checkpoint.get("schema") != CHECKPOINT_SCHEMA or
            trusted_checkpoint.get("battle_id") != battle_id):
        return ReplayEligibility("invalid_checkpoint")
    history = _known_dict(trusted_checkpoint.get("history"))
    invalid, missing = _check_fields(trusted_checkpoint, history)
    if invalid:
        return ReplayEligibility("invalid_checkpoint", missing)
    if missing:
        return ReplayEligibility("missing_data", missing)
    if (history.get("schema") != NATIVE_SCHEMA or type(history.get("handoff")) is not dict or
            "result" not in history or not _is_int(history.get("seed"), 0, 0xFFFFFFFF) or
            not _is_int(history.get("horizon"), 1, 500)):
        return ReplayEligibility("invalid_checkpoint")
    if history["result"] is not None:
        return ReplayEligibility("terminal_checkpoint")
    # The app's worker supports a standard lead-first start here. No starting
    # resources, buffs, special intervention, or clock offsets are invented.
    shields = history.get("starting_shields")
    if (history.get("initial_conditions") != [[], []] or type(shields) is not list or
            len(shields) != 2 or any(not _is_int(value, 2, 2) for value in shields) or "studied_entry" in history):
        return ReplayEligibility("unsupported_checkpoint")
    if type(engine_revision) is not str:
        return ReplayEligibility("verification_unavailable")
    if engine_revision != trusted_checkpoint["engine_revision"]:
        return ReplayEligibility("version_mismatch")
    return ReplayEligibility("ready")


def restore_verified_checkpoint(environment, checkpoint, reset):
    """Compare inside the worker that will serve the confirmed playable position."""
    history = checkpoint["history"]
    try:
        expected = _canonical(history)
        deadline = monotonic() + MAX_TIME
        view, _ = reset()
        if view is None:
            return ReplayEligibility("replay_mismatch"), None
        if environment.private_replay()["game_data_sha256"] != history["game_data_sha256"]:
            return ReplayEligibility("version_mismatch"), None
        for action in checkpoint["player_actions"]:
            if monotonic() >= deadline:
                return ReplayEligibility("verification_unavailable"), None
            if _action_base(action) not in view["legal_actions"]:
                return ReplayEligibility("replay_mismatch"), None
            view, _, terminated, truncated, _ = environment.step(action)
            if terminated or truncated or view is None:
                return ReplayEligibility("replay_mismatch"), None
        if monotonic() >= deadline:
            return ReplayEligibility("verification_unavailable"), None
        if (view["elapsed_ms"] != checkpoint["elapsed_ms"] or
                _canonical(environment.private_replay()) != expected):
            return ReplayEligibility("replay_mismatch"), None
    except (OSError, NativeStepError, RuntimeError):
        return ReplayEligibility("verification_unavailable"), None
    except (ValueError, TypeError, KeyError, RecursionError):
        return ReplayEligibility("invalid_checkpoint"), None
    return ReplayEligibility("verified_native_exact"), view


def assess_past_replay(record, *, trusted_checkpoint=None, gamemaster=None, engine_revision=None):
    """Reproduce a trusted owner record in a separate internal worker."""
    status = inspect_past_replay(record, trusted_checkpoint=trusted_checkpoint, engine_revision=engine_revision)
    if status.status != "ready":
        return status
    if gamemaster is None:
        return ReplayEligibility("verification_unavailable")
    history = trusted_checkpoint["history"]
    try:
        with ThreeVThreeEnvironment(gamemaster, timeout=WORKER_TIMEOUT_SECONDS, web_ui=True) as env:
            status, _ = restore_verified_checkpoint(
                env, trusted_checkpoint, lambda: env.reset(
                    history["handoff"], seed=history["seed"], horizon=history["horizon"]))
            return status
    except (OSError, NativeStepError, RuntimeError):
        return ReplayEligibility("verification_unavailable")
