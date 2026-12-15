"""Observed same-turn charged-hit catch on one pinned synthetic scenario."""
from dataclasses import dataclass, field
from hashlib import sha256
import os

import pvpoke_team_battle as battle
from pvpoke_data_snapshot import snapshot_metadata
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, new_public_events, start as start_fixed, step_public

PROBLEM_ID = "switch-catch-v1"
ENABLE = "PVP_TACTICAL_SWITCH_CATCH_ENABLED"
MODE = "fixed_tactical_lesson"
_SEED = 13
_PREFIX = ("fast", "wait") * 5
_UNKNOWN = {"status": "switch_catch_unverified"}


def enabled():
    return os.environ.get(ENABLE) == "1" and all(os.environ.get(flag, "1") == "1" for flag in (
        "PVP_TACTICAL_TRIAL_ENABLED", "PVP_TACTICAL_FIXED_LESSONS_ENABLED",
    ))


def start(sessions, scope, payload, gamemaster, *, get_party=None, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Switch catch exercise is unavailable")
    if payload != {SELECTOR: PROBLEM_ID}:
        raise battle.BattleRequestError(400, "Invalid switch catch exercise selector")
    expected = snapshot_metadata()["files"]["gamemaster.json"]["sha256"]

    def checked(content):
        if len(content) > 5 * 1024 * 1024 or sha256(content).hexdigest() != expected:
            raise battle.BattleRequestError(422, "承認済み対戦データを確認できません")
        return SwitchCatchReplay(content)
    return start_fixed(sessions, scope, gamemaster, checked, game_data)


@dataclass(slots=True)
class SwitchCatchReplay:
    gamemaster: bytes = field(repr=False)
    comparison: dict = field(default_factory=dict, init=False, repr=False)
    mode = MODE
    source = "synthetic_fixed"
    problem_id = PROBLEM_ID
    supports_active_restart = True

    def restore(self, environment):
        self.comparison = {}
        try:
            opening = _open(environment)
            kept, kept_ms = _branch(environment, opening, "wait", "lead_hit")
            if _open(environment) != opening:
                raise ValueError("The opening changed between branches")
            swapped, swapped_ms = _branch(environment, opening, "switch_2", "caught")
            if (kept["move_id"], kept["turn"], kept_ms) != (swapped["move_id"], swapped["turn"], swapped_ms):
                raise ValueError("The branches did not resolve the same opposing charge")
            if not 0 < swapped["hp_lost"] < kept["hp_lost"]:
                raise ValueError("The fixed catch does not reduce damage")
            restored = _open(environment)
            if restored != opening:
                raise ValueError("The original decision could not be restored")
            self.comparison = {"lead_hit": kept, "caught": swapped}
            return restored
        except (ValueError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "交代受けの固定局面を確認できません") from error

    def observe(self, opening, previous, current):
        if not current:
            return dict(_UNKNOWN)
        if previous is opening:
            if current["phase"] == "shield" and current["turn"] == opening["turn"]:
                return None
            return dict(_UNKNOWN)
        try:
            evidence = _verify_hit(opening, previous, current)
            actual = evidence["status"]
            if actual == "shielded":
                return {"status": "switch_catch_shielded"}
            if evidence != self.comparison.get(actual):
                raise ValueError("The live public hit did not equal the verified branch")
            return {"status": "switch_catch_compared", "actual": actual,
                    "lead_hit": dict(self.comparison["lead_hit"]), "caught": dict(self.comparison["caught"])}
        except (ValueError, TypeError, KeyError, IndexError):
            return dict(_UNKNOWN)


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
    start_events = new_public_events(opening, prompt)
    hit_events = new_public_events(prompt, result)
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



def _open(environment):
    raw, _ = environment.reset(seed=_SEED)
    if not raw:
        raise ValueError("The fixed roster is unavailable")
    view = battle.public_observation(raw, environment.ui_fast_timing())
    for action in _PREFIX:
        view = step_public(environment, view, action)
    if (view["turn"] != 11 or view["phase"] != "turn" or view["own"]["active_slot"] != 0
            or not {"wait", "switch_2"} <= set(view["legal_actions"])):
        raise ValueError("The fixed switch-catch decision no longer occurs")
    return view


def _branch(environment, opening, action, expected):
    prompt = step_public(environment, opening, action)
    resolved = step_public(environment, prompt, "shield_no")
    evidence = _verify_hit(opening, prompt, resolved)
    if evidence["status"] != expected:
        raise ValueError("The opening does not support both move targets")
    return evidence, resolved["elapsed_ms"]
