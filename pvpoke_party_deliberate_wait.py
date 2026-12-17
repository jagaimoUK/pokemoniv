"""One explicit, ephemeral Native comparison, separate from saved history."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess

from pvpoke_child_env import child_environment
from pvpoke_data_snapshot import FILES
import pvpoke_tactical_history as history
import pvpoke_team_battle as battle

ROOT = Path(__file__).resolve().parent
WORKER = ROOT / "pvpoke_deliberate_wait_sample.cjs"
PRESET = "quagsire-hold-or-swap-fixed-gl-v1"
ENGINE = "232ec3678a7a56ef8115dfaf589b2caca4c98942"
INPUT = {"quick_three", "ruleset_id", "wait_comparison"}
BASE = {"sample_id": PRESET, "source": "fixed_synthetic_example"}
REASONS = frozenset(("native_timeout", "native_unavailable", "time_budget", "version_mismatch",
    "identity_mismatch", "illegal_action", "history_discontinuity", "paired_history_mismatch",
    "opening_not_verified", "target_mismatch", "no_confirmed_ko", "replacement_phase_mismatch",
    "replacement_target_mismatch", "control_mismatch"))

def matches(payload):
    return "wait_comparison" in payload

def validate(payload):
    if set(payload) != INPUT or payload["quick_three"] is not True or payload["wait_comparison"] != PRESET:
        raise battle.BattleRequestError(400, "Invalid fixed wait comparison")
    if payload["ruleset_id"] != battle.RULESET:
        raise battle.BattleRequestError(422, "Only standard Great League is supported")

def unavailable(reason):
    return {**BASE, "status": "uncomputed", "reason": reason}

def integer(value, lo, hi):
    return type(value) is int and lo <= value <= hi

def _point(value):
    if set(value) != {"turn", "elapsed_ms", "lead", "bench", "shields", "switch_clock_ms"}:
        raise ValueError("Unexpected comparison point")
    for field, upper in (("turn", 501), ("elapsed_ms", 240000), ("shields", 2), ("switch_clock_ms", 45000)):
        if not integer(value[field], 0, upper):
            raise ValueError("Invalid resources")
    for key, species in (("lead", "quagsire"), ("bench", "skarmory")):
        row = value[key]
        if (set(row) != {"species", "hp", "energy"} or row["species"] != species
                or not integer(row["hp"], 0, 2000) or not integer(row["energy"], 0, 100)):
            raise ValueError("Invalid combatant summary")
    return value

def _checked(value):
    if any(value[k] != v for k,v in BASE.items()):
        raise ValueError("Unexpected comparison identity")
    if value["status"] == "uncomputed" and value.get("reason") in REASONS:
        return unavailable(value["reason"])
    if value["status"] != "verified_comparison":
        raise ValueError("Unexpected comparison status")
    start = _point(value["opening"])
    wait, switch = value["wait"], value["switch"]
    a, b = _point(wait["at_comparison"]), _point(switch["at_comparison"])
    if (wait["confirmed_forced_replacement"] is not True or switch["confirmed_voluntary_switch"] is not True
            or not integer(wait["decisions"], 1, 8) or not integer(wait["ko_turn"], start["turn"]+1, start["turn"]+8)
            or not start["elapsed_ms"] < a["elapsed_ms"] <= start["elapsed_ms"] + 15000
            or (a["turn"], a["elapsed_ms"]) != (b["turn"], b["elapsed_ms"]) or a["turn"] != wait["ko_turn"]
            or start["lead"]["hp"] <= 0 or a["lead"]["hp"] != 0 or b["lead"]["hp"] <= 0):
        raise ValueError("Unmatched wait/switch result")
    return {**BASE, "status": "verified_comparison", "opening": start,
            "wait": {"decisions": wait["decisions"], "ko_turn": wait["ko_turn"],
                     "confirmed_forced_replacement": True, "at_comparison": a},
            "switch": {"confirmed_voluntary_switch": True, "at_comparison": b},
            "limits": "one_synthetic_position_no_result_or_advice"}

def request(payload, *, game_master, engine):
    validate(payload)
    try:
        with (engine.DATA / "gamemaster.json").open("rb") as src:
            raw = src.read(5 * 1024 * 1024 + 1)
        revision = history.engine_revision()
        if (len(raw) > 5 * 1024 * 1024 or revision != ENGINE
                or sha256(raw).hexdigest() != FILES["gamemaster.json"][1] or json.loads(raw) != game_master):
            return unavailable("version_mismatch")
    except (OSError, ValueError):
        return unavailable("version_mismatch")

    try:
        with battle.stage_fixed_gamemaster(raw, prefix="pokemoniv-fixed-wait-") as pin:
            message = json.dumps({"request": {"sample_id": PRESET, "compare": True},
                                  "master": str(pin), "revision": revision}).encode("ascii")
            run = subprocess.run(["node", str(WORKER)], input=message, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, env=child_environment(
                                    {"PVP_PVPOKE_SOURCE": str(ROOT / "vendor" / "pvpoke")}),
                                 cwd=ROOT, timeout=5, check=True)
        if len(run.stdout) > 4096:
            return unavailable("native_unavailable")
        return _checked(json.loads(run.stdout))
    except subprocess.TimeoutExpired:
        return unavailable("time_budget")
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.CalledProcessError):
        return unavailable("native_unavailable")
