"""One bounded farm-or-spend lesson on a pinned, synthetic battle."""
from dataclasses import dataclass, field
from hashlib import sha256
import os

import pvpoke_team_battle as battle
from pvpoke_data_snapshot import snapshot_metadata
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, _ROSTER, new_public_events, step_public

PROBLEM_ID = "farm-or-spend-v1"
ENABLE = "PVP_TACTICAL_FARM_ENABLED"
_PREFIX = tuple("f w f w f w f w f w f w c y w f w f w f w f w f w y w f w c w f w f w f w f w f w f w f w f w f w f w s f w f w w f w f w f w f w f w f w f w f w".split())
_ACTION = dict(f="fast", w="wait", c="charge_0", y="shield_yes", s="switch_1")
_PATHS = {"farm": ("fast", "wait") * 4 + ("wait",), "spend": ("charge_0", "wait")}


def enabled():
    return os.environ.get(ENABLE) == "1" and all(os.environ.get(flag, "1") == "1" for flag in (
        "PVP_TACTICAL_TRIAL_ENABLED", "PVP_TACTICAL_FIXED_LESSONS_ENABLED",
    ))


def start(sessions, scope, payload, gamemaster, *, get_party=None, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Farm exercise is unavailable")
    if payload != {SELECTOR: PROBLEM_ID}:
        raise battle.BattleRequestError(400, "Invalid farm exercise selector")
    expected = snapshot_metadata()["files"]["gamemaster.json"]["sha256"]

    def checked(content):
        if len(content) > 5 * 1024 * 1024 or sha256(content).hexdigest() != expected:
            raise battle.BattleRequestError(422, "承認済み対戦データを確認できません")
        return FarmReplay(content)

    def row(spec):
        species, fast, first, second, level = spec
        return {"species": species, "fast": fast, "charged1": first, "charged2": second,
                "atk": 0, "def": 15, "hp": 15, "level_override": level}

    own = (("primeape", "COUNTER", "CROSS_CHOP", "NIGHT_SLASH", 23.5), _ROSTER[4], _ROSTER[0])
    cpu = (("umbreon", "SNARL", "FOUL_PLAY", "LAST_RESORT", 26), _ROSTER[5], _ROSTER[3])
    try:
        own = battle.prepare_free_roster(list(map(row, own)), size=3, label="固定局面", **game_data)
        cpu = battle.prepare_free_roster(list(map(row, cpu)), size=3, label="固定局面CPU", **game_data)
        replay = checked(gamemaster.read_bytes())
    except (OSError, battle.BattleRequestError) as error:
        raise battle.BattleRequestError(422, "ゲージ選択の固定局面を確認できません") from error
    return sessions.start(scope, None, own, cpu, None, quick=True, fixed_replay=replay)


def menu():
    return (
        '<button class="ghost" id="farm-start" type="button">ゲージを貯めるか撃つか練習</button>'
        '<dialog id="farm-lesson" aria-labelledby="farm-title">'
        '<h2 id="farm-title">通常技で貯めるか、今ゲージ技を撃つか</h2>'
        '<p>固定の合成練習。次の相手が出た直後のHPとゲージを比べます。勝敗や最善手の判定ではありません。</p>'
        '<p id="farm-status" role="status" aria-live="polite"></p>'
        '<div id="farm-actions">'
        '<button id="farm-fast" type="button" hidden>はがねのつばさ</button>'
        '<button id="farm-charge" type="button" hidden>ゴッドバード</button>'
        '<button id="farm-wait" type="button" hidden>1手待つ</button>'
        '<button id="farm-retry" type="button" hidden>同じ局面でもう一度</button>'
        '<button id="farm-close" class="ghost" type="button">練習を閉じる</button>'
        '</div></dialog>'
    )


def _own(view):
    own = view["own"]
    return own["team"][own["active_slot"]]


def _evidence(view):
    if not view:
        raise ValueError("No public observation")
    # The live gateway decorates public hit events for animation; decoration
    # is not a simulator event and is absent from the deterministic verifier.
    events = [{k: v for k, v in event.items() if k != "ui_hit_effect"} for event in view["recent_events"]]
    return tuple(view[key] for key in ("turn", "elapsed_ms", "phase", "own", "opponent", "legal_actions",
                                      "fast_timing", "ruleset_id")) + (events,)


def _open(environment):
    raw, _ = environment.reset(seed=31)
    view = battle.public_observation(raw, environment.ui_fast_timing())
    for code in _PREFIX:
        view = step_public(environment, view, _ACTION[code])
    lead, opponent = _own(view), view["opponent"]
    target = next((row for row in opponent["revealed"] if row["species"] == "wigglytuff"), None)
    if (view["ruleset_id"] != battle.RULESET or view["turn"] != 71 or view["phase"] != "turn"
            or (lead["species"], lead["hp"], lead["energy_points"], lead["fast_move"])
               != ("skarmory", 65, 50, "STEEL_WING")
            or opponent["shields"] or opponent["active_species"] != "wigglytuff"
            or not target or target["hp_bucket_5pct"] != 3 or target["fainted"]
            or not {"fast", "charge_0"} <= set(view["legal_actions"])):
        raise ValueError("The fixed opening changed")
    return view


def _summary(opening, states, branch):
    faint, end = states[-2:]
    entry = new_public_events(faint, end)
    last_before_ko = states[-3] if len(states) > 2 else opening
    ko = new_public_events(last_before_ko, faint)
    actions = [action for action in end["legal_actions"] if action.startswith("charge_")]
    own = _own(end)
    expected = (53, 70, ["charge_0", "charge_1"], 79, 106000) if branch == "farm" else (65, 0, [], 72, 112000)
    if ((own["hp"], own["energy_points"], actions, end["turn"], end["elapsed_ms"]) != expected
            or _own(opening)["combatant_id"] != own["combatant_id"]
            or faint["phase"] != "replace" or faint["legal_actions"] != ["wait"]
            or (_own(faint), faint["turn"], faint["elapsed_ms"]) != (own, end["turn"], end["elapsed_ms"])
            or len([x for x in ko if x["kind"] == "faint" and x["actor"] == "opponent"
                    and x["species"] == "wigglytuff"]) != 1
            or len(entry) != 1 or entry[0]["kind"] != "switch" or entry[0]["actor"] != "opponent"
            or entry[0]["forced"] is not True or entry[0]["previous_species"] != "wigglytuff"
            or entry[0]["species"] != "umbreon" or end["opponent"]["active_species"] != "umbreon"):
        raise ValueError("Verified trade-off changed")
    return {"hp": own["hp"], "energy": own["energy_points"], "available_charges": len(actions)}


@dataclass(slots=True)
class FarmReplay:
    gamemaster: bytes = field(repr=False)
    paths: dict = field(default_factory=dict, init=False, repr=False)
    summary: dict = field(default_factory=dict, init=False, repr=False)
    active: str | None = field(default=None, init=False)
    index: int = field(default=0, init=False)
    mode = "fixed_tactical_lesson"
    source = "synthetic_fixed"
    problem_id = PROBLEM_ID

    def restore(self, environment):
        self.active, self.index = None, 0
        try:
            opening = _open(environment)
            for name, path in _PATHS.items():
                if _evidence(_open(environment)) != _evidence(opening):
                    raise ValueError("Replay opening changed")
                previous = opening
                states = []
                for action in path:
                    previous = step_public(environment, previous, action)
                    states.append(previous)
                self.summary[name] = _summary(opening, states, name)
                self.paths[name] = tuple(map(_evidence, states))
            if _evidence(_open(environment)) != _evidence(opening):
                raise ValueError("Replay could not reset")
            return opening
        except (KeyError, ValueError, TypeError, IndexError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "ゲージ選択の固定局面を確認できません") from error

    def observe(self, opening, previous, current):
        try:
            incoming = _evidence(current)
            if self.active is None:
                if previous is not opening:
                    raise ValueError("Opening no longer current")
                matches = [name for name, path in self.paths.items() if path[0] == incoming]
                if len(matches) != 1:
                    raise ValueError("Unverified first action")
                self.active = matches[0]
            path = self.paths[self.active]
            if ((self.index and _evidence(previous) != path[self.index - 1])
                    or incoming != path[self.index]):
                raise ValueError("Unverified fixed step")
            self.index += 1
            if self.index == len(path):
                return {"status": "farm_or_spend_compared", "actual": self.active, **self.summary}
            return None
        except (KeyError, ValueError, TypeError, IndexError):
            return {"status": "farm_or_spend_unverified"}
