"""Read-only public evidence for one fixed switch-clock teaching position."""
from dataclasses import dataclass, field
from hashlib import sha256
import os

import pvpoke_team_battle as battle
from pvpoke_data_snapshot import snapshot_metadata
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, new_public_events, start as start_fixed, step_public

PROBLEM_ID = "switch-window-v1"
ENABLE = "PVP_TACTICAL_SWITCH_CLOCK_ENABLED"
_SEED = 131
_PREFIX = (
    "wait", "fast", "wait", "wait", "wait", "fast", "wait", "switch_2",
    "wait", "wait", "fast", "shield_yes", "wait", "fast", "wait", "wait",
    "wait", "fast", "wait", "wait", "wait", "wait", "fast", "wait",
    "shield_yes", "wait", "fast", "wait", "wait", "fast", "wait", "wait",
    "fast", "wait", "wait", "wait", "fast", "wait", "fast", "wait", "wait",
)
_WAIT_OK = "switch_clock_wait_verified"
_BUBBLE_OK = "switch_clock_bubble_verified"
_UNKNOWN = "switch_clock_unverified"


def enabled():
    return os.environ.get(ENABLE) == "1" and all(os.environ.get(flag, "1") == "1" for flag in (
        "PVP_TACTICAL_TRIAL_ENABLED", "PVP_TACTICAL_FIXED_LESSONS_ENABLED",
    ))


def start(sessions, scope, payload, gamemaster, *, get_party=None, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Switch clock exercise is unavailable")
    if payload != {SELECTOR: PROBLEM_ID}:
        raise battle.BattleRequestError(400, "Invalid switch clock exercise selector")
    expected = snapshot_metadata()["files"]["gamemaster.json"]["sha256"]

    def checked(content):
        if len(content) > 5 * 1024 * 1024 or sha256(content).hexdigest() != expected:
            raise battle.BattleRequestError(422, "承認済み対戦データを確認できません")
        return SwitchClockReplay(content)
    return start_fixed(sessions, scope, gamemaster, checked, game_data)


def menu():
    return (
        '<button class="ghost" id="switch-clock-start" type="button">交代時計を練習</button>'
        '<dialog id="switch-clock-lesson" aria-labelledby="switch-clock-title">'
        '<h2 id="switch-clock-title">交代できる瞬間を見極める</h2>'
        '<p id="switch-clock-guide">この固定練習では「1ターン待つ」と「あわ」を比べます。</p>'
        '<p id="switch-clock-status" role="status" aria-live="polite"></p>'
        '<p id="switch-clock-feedback"></p><div id="switch-clock-actions">'
        '<button id="switch-clock-wait" type="button" hidden>1ターン待つ</button>'
        '<button id="switch-clock-bubble" type="button" hidden>あわ</button>'
        '<button id="switch-clock-swap" type="button" hidden>ヌオーに交代</button>'
        '<button id="switch-clock-retry" type="button" hidden>同じ局面でもう一度</button>'
        '<button id="switch-clock-close" class="ghost" type="button">練習を閉じる</button>'
        '</div></dialog>'
    )


@dataclass(slots=True)
class SwitchClockReplay:
    gamemaster: bytes = field(repr=False)
    _stage: str = field(default="opening", init=False, repr=False)
    problem_id = PROBLEM_ID
    mode = "fixed_tactical_lesson"
    source = "synthetic_fixed"

    def restore(self, environment):
        try:
            opening = _open(environment)
            for index, (path, expected) in enumerate((
                (("wait", "switch_0"), _WAIT_OK),
                (("fast", "wait", "wait", "switch_0"), _BUBBLE_OK),
            )):
                self._stage = "opening"
                if index and _open(environment) != opening:
                    raise ValueError("The switch clock position changed")
                previous = opening
                for index, action in enumerate(path):
                    after = step_public(environment, previous, action)
                    outcome = self._observe(opening, previous, after)
                    if outcome != (expected if index == len(path) - 1 else None):
                        raise ValueError("The fixed branch could not be verified")
                    previous = after
            self._stage = "opening"
            if _open(environment) != opening:
                raise ValueError("The fixed opening changed on restore")
            return opening
        except (ValueError, TypeError, KeyError, IndexError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "交代時計の固定局面を確認できません") from error

    def observe(self, opening, previous, current):
        try:
            status = self._observe(opening, previous, current)
            return {"status": status} if status else None
        except (ValueError, TypeError, KeyError, IndexError):
            return {"status": _UNKNOWN}

    def _observe(self, opening, previous, current):
        if (not current or current["phase"] != "turn" or current["turn"] != previous["turn"] + 1
                or current["elapsed_ms"] != previous["elapsed_ms"] + 500):
            raise ValueError("The confirmed ordinary turn was absent")
        clock = current["own"]["switch_timer_ms"]
        same_lead = _active(current)["combatant_id"] == _active(opening)["combatant_id"]
        if self._stage == "opening" and previous is opening and same_lead and clock == 500:
            if "switch_0" in current["legal_actions"] and not _own_timing(current):
                self._stage = "wait_ready"
                return None
            if _bubble(current, 2):
                self._stage = "bubble_running"
                return None
        elif self._stage == "wait_ready" and _switched(opening, previous, current):
            return _WAIT_OK
        elif self._stage == "bubble_running" and same_lead and clock == 0 and _bubble(current, 1):
            self._stage = "bubble_locked"
            return None
        elif (self._stage == "bubble_locked" and same_lead and clock == 0 and not _own_timing(current)
                and "switch_0" in current["legal_actions"]):
            self._stage = "bubble_released"
            return None
        elif self._stage == "bubble_released" and _switched(opening, previous, current):
            return _BUBBLE_OK
        raise ValueError("The switch-clock evidence did not establish either branch")


def _active(view):
    return view["own"]["team"][view["own"]["active_slot"]]


def _own_timing(view):
    return [item for item in view["fast_timing"] if item["actor"] == "self"]


def _bubble(view, remaining):
    return (view["legal_actions"] == ["wait"] and _active(view)["fast_move"] == "BUBBLE" and
            _own_timing(view) == [{"actor":"self", "turns":3, "left":remaining, "started_turn":40}])


def _switched(opening, previous, current):
    self_events = [event for event in new_public_events(previous, current)
                   if event["kind"] == "switch" and event["actor"] == "self"]
    lead, target = _active(opening), opening["own"]["team"][0]
    if len(self_events) != 1:
        return False
    switch = self_events[0]
    return ("switch_0" in previous["legal_actions"] and current["own"]["active_slot"] == 0
            and _active(previous)["combatant_id"] == lead["combatant_id"]
            and _active(current)["combatant_id"] == target["combatant_id"]
            and current["own"]["switch_timer_ms"] == 45000
            and switch["forced"] is False and switch["turn"] == previous["turn"]
            and switch["species"] == target["species"] and switch["previous_species"] == lead["species"])


def _open(environment):
    raw, _ = environment.reset(seed=_SEED)
    if not raw:
        raise ValueError("The fixed roster was unavailable")
    view = battle.public_observation(raw, environment.ui_fast_timing())
    for action in _PREFIX:
        view = step_public(environment, view, action)
    own = view["own"]
    if (view["ruleset_id"] != battle.RULESET or view["turn"] != 40 or view["elapsed_ms"] != 48000
            or view["phase"] != "turn" or own["active_slot"] != 2 or own["switch_timer_ms"] != 1000
            or _active(view)["species"] != "azumarill" or _active(view)["fast_move"] != "BUBBLE"
            or own["team"][0]["species"] != "quagsire" or own["team"][0]["hp"] <= 0
            or "switch_0" in view["legal_actions"] or not {"wait", "fast"} <= set(view["legal_actions"])):
        raise ValueError("The verified switch-clock opening changed")
    return view

