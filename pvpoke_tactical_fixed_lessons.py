"""Verified fixed problems ported from the isolated tactical Draft."""
from dataclasses import dataclass, field
from functools import partial
from hashlib import sha256
from pvpoke_data_snapshot import snapshot_metadata
from html import escape
import os
from types import MappingProxyType

import pvpoke_team_battle as battle
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, new_public_events, start as start_fixed, step_public

ENABLE = "PVP_TACTICAL_FIXED_LESSONS_ENABLED"
MODE = "fixed_tactical_lesson"
BANKED_ID = "banked-charge-v1"


@dataclass(frozen=True, slots=True)
class Problem:
    seed: int
    prefix: tuple[str, ...]
    phase: str
    choices: tuple[str, ...]
    turn: int
    title: str
    english_title: str
    own_order: tuple[int, ...] = (0, 1, 2)
    cpu_order: tuple[int, ...] = (0, 1, 2)


PROBLEMS = MappingProxyType({
    "shield-choice-v1": Problem(
        73, ('fast', 'wait') * 5 + ('fast',),
        "shield", ('shield_yes', 'shield_no'), 11, "盾を使うか温存するか", "Use or save a shield",
    ),
    "banked-charge-v1": Problem(31, ('fast', 'wait') * 4, "turn",
        ('charge_0', 'switch_1'), 9, "ゲージ技を残して交代", "Switch and save a charged move"),
})


def enabled():
    return os.environ.get("PVP_TACTICAL_TRIAL_ENABLED") == "1" and os.environ.get(ENABLE) == "1"


def banked_enabled():
    return all(os.environ.get(flag, "1") == "1" for flag in (
        "PVP_TACTICAL_TRIAL_ENABLED", ENABLE, "PVP_TACTICAL_BANKED_CHARGE_ENABLED",
    ))


def start_banked(sessions, scope, payload, gamemaster, *, get_party=None, **game_data):
    if not banked_enabled():
        raise battle.BattleRequestError(404, "Banked charge exercise is unavailable")
    if payload != {SELECTOR: BANKED_ID}:
        raise battle.BattleRequestError(400, "Invalid banked charge exercise selector")
    expected = snapshot_metadata()["files"]["gamemaster.json"]["sha256"]

    def checked(content):
        if len(content) > 5 * 1024 * 1024 or sha256(content).hexdigest() != expected:
            raise battle.BattleRequestError(422, "承認済み対戦データを確認できません")
        return BankedReplay(content, BANKED_ID)

    return start_fixed(sessions, scope, gamemaster, checked, game_data)


def menu():
    options = "".join(
        f'<option value="{key}" data-en="{escape(problem.english_title, quote=True)}">'
        f'{escape(problem.title)}</option>' for key, problem in PROBLEMS.items()
    )
    return (
        '<div class="subbox" id="fixed-lesson-menu">'
        '<label id="fixed-lesson-label" for="fixed-lesson-select">固定局面を選ぶ</label>'
        f'<select id="fixed-lesson-select">{options}</select>'
        '<button id="fixed-lesson-start" type="button">固定局面を始める</button></div>'
    )


def start(sessions, scope, payload, gamemaster, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Fixed lessons are unavailable")
    problem_id = payload.get(SELECTOR)
    if payload.keys() != {SELECTOR} or not isinstance(problem_id, str) or problem_id not in PROBLEMS:
        raise battle.BattleRequestError(400, "Invalid fixed exercise selector")
    problem = PROBLEMS[problem_id]
    replay_type = ShieldReplay if problem_id == "shield-choice-v1" else BankedReplay
    return start_fixed(sessions, scope, gamemaster, partial(replay_type, problem_id=problem_id), game_data,
                       own_order=problem.own_order, cpu_order=problem.cpu_order)


@dataclass(slots=True)
class LessonReplay:
    gamemaster: bytes = field(repr=False)
    problem_id: str
    mode = MODE
    source = "synthetic_fixed"

    def _open(self, environment):
        problem = PROBLEMS[self.problem_id]
        raw, _ = environment.reset(seed=problem.seed)
        if not raw:
            raise ValueError("The fixed roster is unavailable")
        view = battle.public_observation(raw, environment.ui_fast_timing())
        for action in problem.prefix:
            view = step_public(environment, view, action)
        if (view["turn"] != problem.turn or view["phase"] != problem.phase
                or not set(problem.choices) <= set(view["legal_actions"])):
            raise ValueError("The fixed decision no longer occurs")
        return view

    def restore(self, environment):
        try:
            initial = self._open(environment)
            self._verify(environment, initial)
            if self._open(environment) != initial:
                raise ValueError("The verified decision could not be restored")
            return initial
        except (ValueError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "固定局面を確認できません") from error

    def _verify(self, environment, initial):
        raise NotImplementedError


@dataclass(slots=True)
class ShieldReplay(LessonReplay):
    comparison: dict = field(default_factory=dict, init=False, repr=False)

    def _verify(self, environment, opening):
        used = shield_result(opening, step_public(environment, opening, "shield_yes"))
        if self._open(environment) != opening:
            raise ValueError("The shield branches started from different public boards")
        saved = shield_result(opening, step_public(environment, opening, "shield_no"))
        if (used["choice"] != "used" or saved["choice"] != "saved" or used["move_id"] != saved["move_id"]
                or used["hp_lost"] >= saved["hp_lost"]):
            raise ValueError("Both legal shield choices must resolve the same attack")
        self.comparison = {"used": used, "saved": saved}

    def observe(self, opening, previous, current):
        try:
            actual = shield_result(opening, current)
            if previous is not opening or self.comparison[actual["choice"]] != actual:
                raise ValueError("The observed outcome differs from the verified shield decision")
        except (ValueError, KeyError, TypeError, IndexError):
            return {"status": "unverified"}
        return {"status": "shield_compared", "actual": actual["choice"], **self.comparison}


@dataclass(slots=True)
class BankedReplay(LessonReplay):
    stage: str = field(default="opening", init=False)

    def restore(self, environment):
        self.stage = "opening"
        return LessonReplay.restore(self, environment)

    def _verify(self, environment, opening):
        spent = self.observe(opening, opening, step_public(environment, opening, "charge_0"))
        if not spent or spent["status"] != "banked_charge_spent" or self._open(environment) != opening:
            raise ValueError("The immediate charged branch changed")
        self.stage = "opening"
        previous = opening
        action = "switch_1"
        for _ in range(110):
            current = step_public(environment, previous, action)
            result = self.observe(opening, previous, current)
            if result is not None:
                if result["status"] != "banked_charge_verified":
                    raise ValueError("The banked charged branch changed")
                self.stage = "opening"
                return
            legal = current["legal_actions"]
            if self.stage == "returned" and "charge_0" in legal:
                action = "charge_0"
            elif self.stage == "bench" and "switch_0" in legal:
                action = "switch_0"
            else:
                action = next((candidate for candidate in ("shield_yes", "shield_no", "fast", "wait")
                               if candidate in legal), "")
            previous = current
        raise ValueError("The banked charged branch never resolved")

    def observe(self, opening, previous, current):
        try:
            return self._observe(opening, previous, current)
        except (ValueError, KeyError, TypeError, IndexError):
            return {"status": "banked_charge_unverified"}

    def _observe(self, opening, previous, current):
        if (not current or current["phase"] == "replace" or previous["phase"] == "replace"
                or not 0 <= current["turn"] - previous["turn"] <= 1
                or current["elapsed_ms"] > opening["elapsed_ms"] + 120_000):
            raise ValueError("Interrupted or forced replacement")
        lead = opening["own"]["team"][0]
        energy = lead["energy_points"]
        move = lead["charged_moves"][0]
        own, prior = current["own"], previous["own"]
        next_lead = own["team"][0]
        if next_lead["combatant_id"] != lead["combatant_id"] or next_lead["hp"] <= 0:
            raise ValueError("Original combatant could not be verified")
        events = ([] if previous["recent_events"] == current["recent_events"]
                  else new_public_events(previous, current))
        switches = [event for event in events if event["kind"] == "switch" and event["actor"] == "self"]
        charged = [event for event in events if event["kind"] == "charged" and event["actor"] == "self"]
        if charged:
            if (self.stage not in ("opening", "returned") or len(charged) != 1 or switches
                    or own["active_slot"] != 0 or prior["active_slot"] != 0
                    or charged[0]["species"] != lead["species"] or charged[0]["move_id"] != move["move_id"]
                    or "charge_0" not in previous["legal_actions"]
                    or prior["team"][0]["energy_points"] != energy
                    or next_lead["energy_points"] != energy - move["energy_cost"]):
                raise ValueError("The charged resolution does not match the banked move")
            return {"status": "banked_charge_verified" if self.stage == "returned" else "banked_charge_spent",
                    "move_id": move["move_id"], "energy_before": energy,
                    "energy_cost": move["energy_cost"], "energy_after": next_lead["energy_points"]}
        if next_lead["energy_points"] != energy:
            raise ValueError("Banked energy did not remain unchanged")
        if switches:
            if len(switches) != 1 or switches[0].get("forced") is not False or previous["phase"] != "turn":
                raise ValueError("Only verified voluntary switches count")
            switch = switches[0]
            if (self.stage == "opening" and previous is opening and prior["active_slot"] == 0
                    and own["active_slot"] == 1 and "switch_1" in previous["legal_actions"]
                    and switch["previous_species"] == lead["species"]
                    and switch["species"] == own["team"][1]["species"] and own["switch_timer_ms"] > 500):
                self.stage = "bench"
            elif (self.stage == "bench" and prior["active_slot"] == 1 and own["active_slot"] == 0
                    and "switch_0" in previous["legal_actions"] and prior["switch_timer_ms"] <= 500
                    and switch["previous_species"] == prior["team"][1]["species"]
                    and switch["species"] == lead["species"]):
                self.stage = "returned"
            else:
                raise ValueError("Unexpected return sequence")
        elif self.stage == "opening" or prior["active_slot"] != own["active_slot"]:
            raise ValueError("Initial bank/spend choice or switch evidence absent")
        return None



def shield_result(opening, after):
    """Use only a single public hit and its corroborated resource changes."""
    if not after or opening["phase"] != "shield" or after["turn"] != opening["turn"] + 1:
        raise ValueError("The shield prompt did not resolve")
    initial, final = opening["own"], after["own"]
    slot = initial["active_slot"]
    if final["active_slot"] != slot or after["phase"] != "turn":
        raise ValueError("The charged defender changed")
    events = new_public_events(opening, after)
    announcement = opening["recent_events"][-1]
    hit = events[0]
    if (len(events) != 1 or announcement["kind"] != "charge_announced" or hit["kind"] != "charged"
            or type(hit["shielded"]) is not bool or not hit.get("move_id")
            or any(e["actor"] != "opponent" or e["turn"] != opening["turn"]
                   or e["species"] != opening["opponent"]["active_species"] for e in (announcement, hit))):
        raise ValueError("No confirmed opposing charged attack")
    teams = zip(initial["team"], final["team"], strict=True)
    losses = []
    for index, (before, current) in enumerate(teams):
        lost = before["hp"] - current["hp"]
        if (before["combatant_id"] != current["combatant_id"] or lost < 0
                or (index != slot and lost != 0) or (index == slot and current["hp"] <= 0)):
            raise ValueError("Damage could not be isolated on the public defender")
        losses.append(lost)
    shields = initial["shields"] - final["shields"]
    if shields != int(hit["shielded"]):
        raise ValueError("The public shield count does not match the hit")
    return {"choice": "used" if hit["shielded"] else "saved", "hp_lost": losses[slot],
            "shields_used": shields, "move_id": hit["move_id"]}
