"""Fixed switch catch, verified from the public charge and HP observations."""
from dataclasses import dataclass, field
import os

import pvpoke_team_battle as battle
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_roster import SELECTOR, start as start_with_fixed_roster

PROBLEM_ID = "switch-catch-v1"
ENABLE = "PVP_TACTICAL_SWITCH_CATCH_ENABLED"
MODE = "fixed_switch_catch"
_SEED = 13
_PREFIX = ("fast", "wait") * 5
_UNKNOWN = {"status": "unverified"}


def enabled():
    return os.environ.get("PVP_TACTICAL_TRIAL_ENABLED") == "1" and os.environ.get(ENABLE) == "1"


def start(sessions, scope, payload, gamemaster, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Switch catch exercise is unavailable")
    if payload != {SELECTOR: PROBLEM_ID}:
        raise battle.BattleRequestError(400, "Invalid fixed exercise selector")
    return start_with_fixed_roster(sessions, scope, gamemaster, SwitchCatchReplay, game_data)


@dataclass(frozen=True, slots=True)
class SwitchCatchReplay:
    gamemaster: bytes = field(repr=False)
    mode = MODE
    source = "synthetic_fixed"

    def restore(self, environment):
        try:
            opening = _open(environment)
            lead = _branch(environment, opening, "wait", "lead_hit")
            if _open(environment) != opening:
                raise ValueError("The opening changed between branches")
            catch = _branch(environment, opening, "switch_2", "caught")
            if lead != catch:
                raise ValueError("The branches did not resolve the same opposing charge")
            restored = _open(environment)
            if restored != opening:
                raise ValueError("The original decision could not be restored")
            return restored
        except (ValueError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "交代受けの固定局面を確認できません") from error

    @staticmethod
    def observe(opening, previous, current):
        if not current:
            return dict(_UNKNOWN)
        if previous is opening:
            if current["phase"] == "shield" and current["turn"] == opening["turn"]:
                return None
            return dict(_UNKNOWN)
        try:
            return _verify_hit(opening, previous, current)
        except (ValueError, TypeError, KeyError, IndexError):
            return dict(_UNKNOWN)


def _new_events(before, after):
    last = max((event["seq"] for event in before["recent_events"]), default=0)
    fresh = [event for event in after["recent_events"] if event["seq"] > last]
    if not fresh or [event["seq"] for event in fresh] != list(range(last + 1, last + 1 + len(fresh))):
        raise ValueError("The public event sequence is incomplete")
    return fresh


def _verify_hit(opening, prompt, result):
    turn = opening["turn"]
    if (prompt["phase"] != "shield" or prompt["turn"] != turn
            or result["phase"] != "turn" or result["turn"] != turn + 1
            or result["elapsed_ms"] <= prompt["elapsed_ms"]):
        raise ValueError("The shield and hit must resolve the opening decision")
    initial, pending, final = (view["own"] for view in (opening, prompt, result))
    lead, target = initial["active_slot"], pending["active_slot"]
    switched = target != lead
    if initial["switch_timer_ms"] != 0 or final["active_slot"] != target:
        raise ValueError("The active Pokémon was not stable through resolution")
    if switched:
        if pending["switch_timer_ms"] <= final["switch_timer_ms"] or final["switch_timer_ms"] <= 0:
            raise ValueError("No running voluntary switch clock")
    elif pending["switch_timer_ms"] != 0 or final["switch_timer_ms"] != 0:
        raise ValueError("Unexpected switch clock")

    old_team, prompt_team, new_team = (own["team"] for own in (initial, pending, final))
    identities = [row["combatant_id"] for row in old_team]
    if any([row["combatant_id"] for row in team] != identities for team in (prompt_team, new_team)):
        raise ValueError("The public team slots changed")
    start_events = _new_events(opening, prompt)
    hit_events = _new_events(prompt, result)
    expected = ["switch", "charge_announced"] if switched else ["charge_announced"]
    if [event["kind"] for event in start_events] != expected or len(hit_events) != 1:
        raise ValueError("The charge cannot be isolated from the public events")
    if switched:
        change = start_events[0]
        if (change["actor"] != "self" or change["turn"] != turn or change["forced"] is not False
                or change["previous_species"] != old_team[lead]["species"]
                or change["species"] != old_team[target]["species"]):
            raise ValueError("The observed switch does not identify the intended receiver")

    announcement, hit = start_events[-1], hit_events[0]
    if (hit["kind"] != "charged" or type(hit["shielded"]) is not bool
            or not isinstance(hit["move_id"], str) or not hit["move_id"]
            or any(event["actor"] != "opponent" or event["turn"] != turn
                   or event["species"] != opening["opponent"]["active_species"]
                   for event in (announcement, hit))):
        raise ValueError("No resolved opposing charged move on the opening turn")

    if [row["hp"] for row in old_team] != [row["hp"] for row in prompt_team]:
        raise ValueError("HP changed before the charged hit resolved")
    losses = [before["hp"] - after["hp"] for before, after in zip(prompt_team, new_team, strict=True)]
    if any(loss != 0 for index, loss in enumerate(losses) if index != target):
        raise ValueError("HP changed on a different public slot")
    if (initial["shields"] != pending["shields"]
            or pending["shields"] - final["shields"] != int(hit["shielded"])):
        raise ValueError("The public shield count does not match the charged move")
    if hit["shielded"]:
        return {"status": "shielded"}
    if losses[target] <= 0:
        raise ValueError("There is no confirmed damage to the active Pokémon")
    return {"status": "caught" if switched else "lead_hit", "turn": turn,
            "receiver": new_team[target]["species"], "move_id": hit["move_id"], "hp_lost": losses[target]}


def _step(environment, current, action):
    if not current or action not in current["legal_actions"]:
        raise ValueError("The fixed exercise requires a legal action")
    next_view, _, ended, stopped, _ = environment.step(action)
    if not next_view or ended or stopped:
        raise ValueError("The fixed exercise ended before the decision could be verified")
    return battle.public_observation(next_view, environment.ui_fast_timing())


def _open(environment):
    raw, _ = environment.reset(seed=_SEED)
    if not raw:
        raise ValueError("The fixed roster is unavailable")
    view = battle.public_observation(raw, environment.ui_fast_timing())
    for action in _PREFIX:
        view = _step(environment, view, action)
    if (view["turn"] != 11 or view["phase"] != "turn" or view["own"]["active_slot"] != 0
            or not {"wait", "switch_2"} <= set(view["legal_actions"])):
        raise ValueError("The fixed switch-catch decision no longer occurs")
    return view


def _branch(environment, opening, action, expected):
    prompt = _step(environment, opening, action)
    resolved = _step(environment, prompt, "shield_no")
    evidence = _verify_hit(opening, prompt, resolved)
    if evidence["status"] != expected:
        raise ValueError("The opening does not support both move targets")
    return evidence["move_id"], evidence["turn"], resolved["elapsed_ms"]
