"""Fixed decision about switch cooldown and a fast move still in progress."""
from dataclasses import dataclass, field
import os

import pvpoke_team_battle as battle
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, new_public_events, start as start_with_fixed_roster, step_public

PROBLEM_ID = "switch-window-v1"
ENABLE = "PVP_TACTICAL_SWITCH_WINDOW_ENABLED"
MODE = "fixed_switch_window"
_SEED = 131
_PREFIX = (
    "wait", "fast", "wait", "wait", "wait", "fast", "wait", "switch_2",
    "wait", "wait", "fast", "shield_yes", "wait", "fast", "wait", "wait",
    "wait", "fast", "wait", "wait", "wait", "wait", "fast", "wait",
    "shield_yes", "wait", "fast", "wait", "wait", "fast", "wait", "wait",
    "fast", "wait", "wait", "wait", "fast", "wait", "fast", "wait",
    "wait",
)
_SWITCH = "switch_0"


def enabled():
    return os.environ.get("PVP_TACTICAL_TRIAL_ENABLED") == "1" and os.environ.get(ENABLE) == "1"


def start(sessions, scope, payload, gamemaster, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Switch window exercise is unavailable")
    if payload != {SELECTOR: PROBLEM_ID}:
        raise battle.BattleRequestError(400, "Invalid fixed exercise selector")
    return start_with_fixed_roster(sessions, scope, gamemaster, SwitchWindowReplay, game_data)


@dataclass(frozen=True, slots=True)
class SwitchWindowReplay:
    gamemaster: bytes = field(repr=False)
    mode = MODE
    source = "synthetic_fixed"

    def restore(self, environment):
        try:
            opening = _open(environment)
            for first, follow, expected in (("wait", _SWITCH, "switched"), ("fast", "wait", "fast_delay")):
                first_view = step_public(environment, opening, first)
                if self.observe(opening, opening, first_view) is not None:
                    raise ValueError("The first step did not open a verified decision")
                after = step_public(environment, first_view, follow)
                if self.observe(opening, first_view, after)["status"] != expected:
                    raise ValueError("The switch clock and move branches are no longer distinct")
                if _open(environment) != opening:
                    raise ValueError("The fixed switch clock was not restored")
            return opening
        except (ValueError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "交代時計の固定局面を確認できません") from error

    @staticmethod
    def observe(opening, previous, current):
        try:
            return _observe(opening, previous, current)
        except (ValueError, TypeError, KeyError, IndexError):
            return {"status": "unverified"}


def _observe(opening, previous, current):
    if (not current or current["phase"] != "turn"
            or current["turn"] != previous["turn"] + 1
            or current["elapsed_ms"] != previous["elapsed_ms"] + 500):
        raise ValueError("An ordinary turn could not be verified")
    now = current["own"]
    actor = opening["own"]["active_slot"]
    if previous is opening:
        if (now["switch_timer_ms"] != 500 or now["active_slot"] != actor
                or (_SWITCH not in current["legal_actions"] and not _fast_in_progress(opening, current))):
            raise ValueError("The first public switch window is unverified")
        return None

    if _SWITCH in previous["legal_actions"] and now["active_slot"] == 0 and now["switch_timer_ms"] > 500:
        target = now["team"][0]["species"]
        switches = [event for event in new_public_events(previous, current)
                    if event["kind"] == "switch" and event["actor"] == "self"]
        if len(switches) == 1:
            change = switches[0]
            if (change["forced"] is False and change["turn"] == previous["turn"]
                    and change["species"] == target
                    and change["previous_species"] == opening["own"]["team"][actor]["species"]):
                return {"status": "switched"}
    if (previous["own"]["switch_timer_ms"] == 500 and now["switch_timer_ms"] == 0
            and now["active_slot"] == actor and _fast_in_progress(opening, previous)
            and _fast_in_progress(opening, current)):
        return {"status": "fast_delay"}
    raise ValueError("The observed choice does not establish either branch")


def _fast_in_progress(opening, view):
    return view["legal_actions"] == ["wait"] and any(
        motion["actor"] == "self" and motion["started_turn"] == opening["turn"] and motion["left"] > 0
        for motion in view["fast_timing"]
    )


def _open(environment):
    raw, _ = environment.reset(seed=_SEED)
    if not raw:
        raise ValueError("The fixed roster is unavailable")
    view = battle.public_observation(raw, environment.ui_fast_timing())
    for action in _PREFIX:
        view = step_public(environment, view, action)
    if (view["turn"] != 40 or view["phase"] != "turn" or view["own"]["active_slot"] != 2
            or view["own"]["switch_timer_ms"] != 1000 or view["own"]["team"][0]["hp"] <= 0
            or _SWITCH in view["legal_actions"] or not {"wait", "fast"} <= set(view["legal_actions"])):
        raise ValueError("The fixed switch-clock decision no longer occurs")
    return view
