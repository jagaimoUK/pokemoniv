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
    "charge-timing-v1": Problem(
        223, (
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "charge_0",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "charge_0", "wait", "fast", "shield_no", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "charge_0", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "switch_1", "fast", "wait", "fast", "shield_no",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "charge_0", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "fast", "wait", "fast", "shield_no", "wait", "charge_0",
            "switch_0", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "charge_0", "shield_no", "switch_1", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "wait", "fast", "wait", "fast", "wait", "charge_0",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "switch_2", "fast",
            "wait", "wait", "fast", "shield_no", "wait", "fast", "wait", "wait", "fast",
            "wait", "wait", "fast", "wait", "wait",
        ),
        "turn", ('charge_0', 'fast'), 115, "技カウントとゲージ技の発動", "Count fast moves and time a charge", cpu_order=(1, 0, 2),
    ),
    "comeback-v1": Problem(
        233, (
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "charge_0", "wait", "fast", "shield_yes", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "wait", "fast", "wait", "fast",
            "shield_yes", "wait", "fast", "wait", "fast", "wait", "charge_0", "wait",
            "fast", "wait", "fast", "wait", "fast", "switch_1", "fast", "wait",
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "fast", "wait", "charge_0", "wait", "wait", "fast",
            "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "wait", "fast", "wait", "fast",
            "wait", "fast", "wait", "fast", "switch_0", "fast", "wait", "charge_0",
            "wait", "fast", "wait", "switch_1", "fast", "wait", "fast", "wait",
            "charge_0", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
            "switch_2", "fast", "wait", "wait", "fast", "wait", "wait", "fast",
            "wait", "wait", "fast", "wait", "fast", "wait", "wait", "charge_0",
            "wait", "fast", "wait", "wait", "fast", "wait", "wait", "fast",
            "wait",
        ),
        "turn", ('wait', 'fast'), 117, "不利対面から勝ち筋を作る", "Play from behind",
    ),
    "hold-lead-v1": Problem(
        223, (
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
            "wait", "fast", "shield_yes", "wait", "fast", "wait", "charge_0", "wait", "fast",
            "wait", "fast", "wait", "fast", "wait", "fast", "shield_yes", "wait", "fast",
            "wait", "fast", "wait", "charge_0", "wait", "fast", "wait", "fast", "wait",
            "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "charge_0",
            "wait", "wait", "fast", "wait", "fast", "wait", "switch_1", "fast", "wait",
            "wait", "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait",
            "wait", "fast", "wait", "wait", "charge_0", "wait", "fast", "wait", "wait",
            "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait",
            "fast", "wait", "wait", "charge_0", "wait", "fast", "wait", "wait",
        ),
        "turn", ('switch_0', 'switch_2'), 87, "有利な状況を守る", "Protect an advantage", own_order=(1, 2, 0),
    ),
    "faint-replacement-v1": Problem(
        211, ('wait',) * 11 + ('shield_no',) + ('wait',) * 11,
        "turn", ('wait', 'switch_1'), 23, "先発を倒させて控えを無傷で出す", "Let the lead faint to bring in a healthy reserve",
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
        if self.problem_id == "charge-timing-v1":
            self._prove_charge_timing(environment, initial)
        elif self.problem_id == "comeback-v1":
            self._prove_comeback(environment, initial)
        elif self.problem_id == "hold-lead-v1":
            self._prove_hold_lead(environment, initial)
        elif self.problem_id == "faint-replacement-v1":
            self._prove_faint_replacement(environment, initial)

    def _prove_charge_timing(self, environment, view):
        # Only completed, visible moves since the opponent's last charge.
        # This is not a promise about its unpublished energy or future inputs.
        own, foe = view["own"], view["opponent"]
        active = own["active_slot"]
        move = own["team"][active]["charged_moves"][0]["move_id"]
        enemy = foe["active_species"]
        public_events = view["recent_events"]
        last_charge = next((e for e in reversed(public_events) if e["actor"] == "opponent" and
                            e["species"] == enemy and e["kind"] == "charged"), None)
        if not last_charge or foe["shields"] != 0:
            raise ValueError("The public tactical charge count is unavailable")
        count = sum(e["seq"] > last_charge["seq"] and e["actor"] == "opponent" and
                    e["species"] == enemy and e["kind"] == "fast" for e in public_events)
        observed = [e["seq"] for e in public_events if e["seq"] >= last_charge["seq"]]
        if observed != list(range(last_charge["seq"], observed[-1] + 1)) or count != 3:
            raise ValueError("The public tactical charge count changed")
        before = own["team"][active]["hp"]

        def resolve(sequence, enemy_fast, enemy_charge, shields):
            out = view
            for action in sequence:
                if not out or action not in out["legal_actions"]:
                    raise ValueError("The tactical charge timing line is no longer legal")
                out, _, ended, stopped, _ = environment.step(action)
                if not out or ended or stopped or out["own"]["active_slot"] != active:
                    raise ValueError("The tactical charge timing line did not finish normally")
            events = new_public_events(view, out)
            hits = [e for e in events if e["actor"] == "self" and e["kind"] == "charged" and
                    e["move_id"] == move and not e["shielded"]]
            reply = [e for e in events if e["actor"] == "opponent" and e["kind"] == "charged" and
                     e["species"] == enemy and e["move_id"] == last_charge["move_id"]]
            fast = [e for e in events if e["actor"] == "opponent" and e["kind"] == "fast" and
                    e["species"] == enemy]
            hp = out["own"]["team"][active]["hp"]
            if (out["phase"] != "replace" or out["own"]["shields"] != shields or
                    len(hits) != 1 or len(fast) != enemy_fast or len(reply) != enemy_charge or
                    (reply and not fast[0]["seq"] < reply[0]["seq"] < hits[0]["seq"]) or
                    not any(e["kind"] == "faint" and e["actor"] == "opponent" and
                            e["species"] == enemy and e["seq"] > hits[0]["seq"] for e in events)):
                raise ValueError("The tactical charge timing damage exchange changed")
            return hp

        now = resolve(("charge_0",), 0, 0, own["shields"])
        self._open(environment)
        late = ("fast", "wait", "wait", "charge_0")
        later = resolve(late + ("shield_no",), 1, 1, own["shields"])
        self._open(environment)
        shielded = resolve(late + ("shield_yes",), 1, 1, own["shields"] - 1)
        if not 0 < later < shielded < now == before:
            raise ValueError("The tactical charge timing trade-off disappeared")

    def _prove_comeback(self, environment, view):
        # These two bounded continuations are witnesses, not policies or advice
        # that expose the opponent's bench/energy or guarantee a live win.
        remaining = sum(row["hp"] > 0 for row in view["own"]["team"])
        seen_alive = sum(not row["fainted"] for row in view["opponent"]["revealed"])
        if remaining != 1 or seen_alive != 2 or view["own"]["shields"] > view["opponent"]["shields"]:
            raise ValueError("Tactical comeback no longer has a public disadvantage")
        self._prove_ko_lines(environment, view, "comeback", (
                (("wait", "fast", "wait", "wait", "fast", "wait", "wait", "charge_0",
                  "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait"), "self_ko_win", 1),
                (("fast", "wait", "wait", "fast", "wait", "wait", "charge_0", "wait", "wait",
                  "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait", "fast"),
                 "opponent_ko_win", -1)))

    def _prove_hold_lead(self, environment, view):
        own, enemy = view["own"], view["opponent"]
        active, reserve = own["team"][1], own["team"][2]
        live = sum(row["hp"] > 0 for row in own["team"])
        seen_alive = sum(not row["fainted"] for row in enemy["revealed"])
        if (live != 3 or len(enemy["revealed"]) != 3 or seen_alive != 2 or
                own["active_slot"] != 1 or reserve["hp"] != reserve["max_hp"] or
                active["hp"] * 2 >= active["max_hp"] or own["shields"] < enemy["shields"]):
            raise ValueError("Tactical hold-lead no longer has a public advantage")
        self._prove_ko_lines(environment, view, "hold-lead", (
            ((
                "switch_0", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
                "charge_0", "wait", "fast", "switch_1", "wait", "fast", "wait", "wait", "fast",
                "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait", "charge_0",
                "switch_2", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "charge_0", "wait", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "fast", "wait", "charge_0",
            ), "self_ko_win", 1),
            ((
                "switch_2", "fast", "wait", "fast", "wait", "fast", "wait", "fast", "wait",
                "charge_0", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "charge_0", "wait", "fast", "wait", "fast", "wait", "switch_0", "switch_1",
                "fast", "wait", "wait", "fast", "wait", "wait", "fast", "wait", "wait",
                "switch_0", "wait", "fast", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "charge_0", "wait", "wait", "fast", "wait", "fast", "wait", "fast",
                "wait", "fast", "wait", "fast", "wait", "fast", "wait", "charge_0",
            ), "opponent_ko_win", -1),
        ))

    def _prove_ko_lines(self, environment, view, label, lines):
        for sequence, expected, reward in lines:
            for index, action in enumerate(sequence):
                if not view or action not in view["legal_actions"]:
                    raise ValueError(f"Tactical {label} line is no longer legal")
                view, score, ended, stopped, info = environment.step(action)
                last = index == len(sequence) - 1
                if (stopped or ended != last or (last and
                        (score != reward or info.get("outcome") != expected or not info.get("training_eligible")))):
                    raise ValueError(f"Tactical {label} line no longer returns the expected KO")
            view = self._open(environment)

    def _prove_faint_replacement(self, environment, view):
        # Benchmark the same incoming charge without shielding in either
        # branch. This proves damage routing and the clock, not a winning line.
        own = view["own"]
        lead, reserve = own["active_slot"], 1
        action = f"switch_{reserve}"
        turn = view["turn"]
        start_hp = [row["hp"] for row in own["team"]]
        species = [row["species"] for row in own["team"]]
        last_seq = max((event["seq"] for event in view["recent_events"]), default=-1)
        if lead == reserve or min(start_hp[lead], start_hp[reserve]) <= 0 or own["switch_timer_ms"] != 0:
            raise ValueError("Tactical faint replacement cannot start")

        def resolve(first, receiver):
            out, _, ended, stopped, _ = environment.step(first)
            if (not out or ended or stopped or out["phase"] != "shield" or out["turn"] != turn or
                    "shield_no" not in out["legal_actions"] or out["own"]["active_slot"] != receiver):
                raise ValueError("No same-turn charge for tactical faint replacement")
            out, _, ended, stopped, _ = environment.step("shield_no")
            if not out or ended or stopped or out["own"]["shields"] != own["shields"]:
                raise ValueError("Tactical faint-replacement charge did not resolve")
            hits = [event for event in new_public_events(view, out) if
                    event["kind"] == "charged" and event["actor"] == "opponent" and
                    event["turn"] == turn and not event["shielded"]]
            if len(hits) != 1:
                raise ValueError("Tactical faint-replacement charge changed")
            return out, hits[0]

        replaced, hit = resolve("wait", lead)
        faint_events = [e for e in replaced["recent_events"] if e["seq"] > hit["seq"] and
                        e["kind"] == "faint" and e["actor"] == "self" and e["species"] == species[lead]]
        saved_hp = [0 if slot == lead else hp for slot, hp in enumerate(start_hp)]
        if (replaced["phase"] != "replace" or replaced["own"]["active_slot"] != lead or
                replaced["own"]["switch_timer_ms"] != 0 or len(faint_events) != 1 or
                action not in replaced["legal_actions"] or
                [p["hp"] for p in replaced["own"]["team"]] != saved_hp):
            raise ValueError("Waiting no longer causes an eligible forced replacement")
        incoming, _, ended, stopped, _ = environment.step(action)
        if (not incoming or ended or stopped or incoming["phase"] != "turn" or
                incoming["turn"] != replaced["turn"] or incoming["elapsed_ms"] != replaced["elapsed_ms"] or
                incoming["own"]["active_slot"] != reserve or incoming["own"]["switch_timer_ms"] != 0 or
                [p["hp"] for p in incoming["own"]["team"]] != saved_hp or
                not any(e["seq"] > faint_events[0]["seq"] and e["kind"] == "switch" and
                        e["actor"] == "self" and e["species"] == species[reserve] and e.get("forced") is True
                        for e in incoming["recent_events"])):
            raise ValueError("Tactical forced replacement did not preserve the reserve and clock")

        self._open(environment)
        voluntary, other_hit = resolve(action, reserve)
        hp = [p["hp"] for p in voluntary["own"]["team"]]
        if (voluntary["phase"] != "turn" or voluntary["own"]["active_slot"] != reserve or
                voluntary["turn"] != replaced["turn"] or voluntary["elapsed_ms"] != replaced["elapsed_ms"] or
                (hit["species"], hit["move_id"]) != (other_hit["species"], other_hit["move_id"]) or
                voluntary["own"]["switch_timer_ms"] <= 0 or
                not 0 < hp[reserve] < start_hp[reserve] or
                any(hp[i] != initial for i, initial in enumerate(start_hp) if i != reserve) or
                not any(last_seq < e["seq"] < other_hit["seq"] and e["kind"] == "switch" and
                        e["actor"] == "self" and e["species"] == species[reserve] and e.get("forced") is False
                        for e in voluntary["recent_events"])):
            raise ValueError("Tactical voluntary switch did not preserve the lead at a cost")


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
