"""Replay a fixed decision to bank a charged move before switching."""
from dataclasses import dataclass, field
import os

import pvpoke_team_battle as battle
from pvpoke_rl_step_client import NativeStepError

SELECTOR = "tactical_problem"
PROBLEM_ID = "banked-charge-v1"
ENABLE = "PVP_TACTICAL_BANKED_CHARGE_ENABLED"
MODE = "fixed_banked_charge"
_SEED = 31
_PREFIX = ("fast", "wait") * 4
_ROSTER = (
    ("quagsire", "MUD_SHOT", "AQUA_TAIL", "STONE_EDGE", 28.5),
    ("clodsire", "POISON_STING", "STONE_EDGE", "EARTHQUAKE", 30),
    ("azumarill", "BUBBLE", "ICE_BEAM", "PLAY_ROUGH", 45.5),
    ("fearow", "PECK", "DRILL_PECK", "DRILL_RUN", 28),
    ("skarmory", "STEEL_WING", "SKY_ATTACK", "BRAVE_BIRD", 27),
    ("wigglytuff", "CHARM", "ICY_WIND", "SWIFT", 29.5),
)


def enabled():
    return os.environ.get("PVP_TACTICAL_TRIAL_ENABLED") == "1" and os.environ.get(ENABLE) == "1"


def start(sessions, scope, payload, gamemaster, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Banked charge exercise is unavailable")
    if payload != {SELECTOR: PROBLEM_ID}:
        raise battle.BattleRequestError(400, "Invalid fixed exercise selector")
    rows = [{"species": species, "fast": fast, "charged1": first, "charged2": second,
             "atk": 0, "def": 15, "hp": 15, "level_override": level}
            for species, fast, first, second, level in _ROSTER]
    try:
        own = battle.prepare_free_roster(rows[:3], size=3, label="固定局面", **game_data)
        cpu = battle.prepare_free_roster(rows[3:], size=3, label="固定局面CPU", **game_data)
        replay = BankedChargeReplay(gamemaster.read_bytes())
    except (OSError, battle.BattleRequestError) as error:
        raise battle.BattleRequestError(422, "ゲージを残す固定局面を確認できません") from error
    return sessions.start(scope, None, own, cpu, None, quick=True, fixed_replay=replay)


@dataclass(frozen=True, slots=True)
class BankedChargeReplay:
    gamemaster: bytes = field(repr=False)
    mode = MODE
    source = "synthetic_fixed"

    def restore(self, environment):
        try:
            initial = _open(environment)
            _cast(environment, initial)
            if _open(environment) != initial:
                raise ValueError("The two choices did not start from the same position")
            _bank_and_cast(environment, initial)
            restored = _open(environment)
            if restored != initial:
                raise ValueError("The verified position could not be restored")
            return restored
        except (ValueError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "ゲージを残す固定局面を確認できません") from error


def _advance(environment, view, action):
    if action not in view["legal_actions"]:
        raise ValueError("The fixed exercise requires a legal action")
    result, _, ended, stopped, _ = environment.step(action)
    if not result or ended or stopped or result["phase"] == "replace":
        raise ValueError("The fixed exercise requires voluntary switching and a live lead")
    return result


def _open(environment):
    view, _ = environment.reset(seed=_SEED)
    if not view:
        raise ValueError("The fixed roster is unavailable")
    for action in _PREFIX:
        view = _advance(environment, view, action)

    own = view["own"]
    if (view["turn"] != 9 or view["phase"] != "turn" or own["active_slot"] != 0
            or own["switch_timer_ms"] != 0 or not {"charge_0", "switch_1"} <= set(view["legal_actions"])):
        raise ValueError("The bank-or-spend decision no longer occurs")
    return view


def _cast(environment, view):
    lead = view["own"]["team"][0]
    move = lead["charged_moves"][0]
    last_seq = max((event["seq"] for event in view["recent_events"]), default=-1)
    result = _advance(environment, view, "charge_0")
    if (result["own"]["team"][0]["energy_points"] != lead["energy_points"] - move["energy_cost"]
            or not any(event["seq"] > last_seq and event["kind"] == "charged"
                       and event["actor"] == "self" and event["move_id"] == move["move_id"]
                       for event in result["recent_events"])):
        raise ValueError("The charged move did not execute")


def _bank_and_cast(environment, initial):
    energy = initial["own"]["team"][0]["energy_points"]
    view = _advance(environment, initial, "switch_1")
    if view["own"]["switch_timer_ms"] <= 0:
        raise ValueError("The switch did not start the cooldown")
    # Replay the old Draft's bounded legal witness. A faint cannot bypass the clock.
    for _ in range(100):
        own = view["own"]
        if own["active_slot"] != 1 or own["team"][0]["energy_points"] != energy:
            raise ValueError("The lead did not retain energy on the bench")
        legal = view["legal_actions"]
        if (view["phase"] == "turn" and own["switch_timer_ms"] == 0 and "switch_0" in legal
                and view["elapsed_ms"] > initial["elapsed_ms"]):
            break
        action = next((choice for choice in ("shield_yes", "shield_no", "fast", "wait") if choice in legal), "")
        view = _advance(environment, view, action)
    else:
        raise ValueError("The lead could not return voluntarily within the replay limit")

    view = _advance(environment, view, "switch_0")
    if view["phase"] == "shield":
        view = _advance(environment, view, "shield_yes")
    own = view["own"]
    if own["active_slot"] != 0 or own["team"][0]["energy_points"] != energy:
        raise ValueError("The lead returned without its original energy")
    _cast(environment, view)
