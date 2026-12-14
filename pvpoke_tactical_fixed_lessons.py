"""Verified fixed problems ported from the isolated tactical Draft."""
from dataclasses import dataclass, field
from functools import partial
from html import escape
import os
from types import MappingProxyType

import pvpoke_team_battle as battle
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, new_public_events, start as start_fixed, step_public

ENABLE = "PVP_TACTICAL_FIXED_LESSONS_ENABLED"
MODE = "fixed_tactical_lesson"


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
})


def enabled():
    return os.environ.get("PVP_TACTICAL_TRIAL_ENABLED") == "1" and os.environ.get(ENABLE) == "1"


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
    replay_type = ShieldReplay if problem_id == "shield-choice-v1" else LessonReplay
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
