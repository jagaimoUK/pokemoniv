"""Gated synthetic opponent-switch fixtures; excluded from saved history."""
from dataclasses import dataclass, field
from hashlib import sha256
import os
from pathlib import Path
import subprocess

import pvpoke_team_battle as battle
from pvpoke_data_snapshot import snapshot_metadata
from pvpoke_child_env import child_environment
from pvpoke_rl_team_env import QuickPracticeEnvironment
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, start as start_fixed

STAGES = ("opponent-switch-opening-v1", "opponent-switch-one-fast-v1", "opponent-switch-two-fast-v1")


# Bounded repetitions for exact selected teams only. Each repetition advances
# both fast moves to a shared decision, never to a client-supplied HP value.
LATER_STAGES = {f"opponent-switch-fast-{n}-v1": n for n in range(3, 13)}
SELECTED_TIMINGS = (*STAGES, *LATER_STAGES)
ENABLE = "PVP_TACTICAL_B05_ENABLED"
SELECTED_STAGE = "opponent-switch-selected-opening-v1"
_IDENTITY_FIELDS = {"species", *battle.MOVE_FIELDS, "atk", "def", "hp"}
_SELECTED_FIELDS = {*_IDENTITY_FIELDS, "level_override"}
_SELECTED_KEYS = {SELECTOR, "own_members", "opponent_members"}
_MAX_GAMEMASTER = 5 * 1024 * 1024


def accepts_selector(value):
    return type(value) is str and (value in STAGES or value == SELECTED_STAGE)


def validate(payload):
    selector = payload.get(SELECTOR) if type(payload) is dict else None
    expected = (_SELECTED_KEYS, _SELECTED_KEYS | {"stage"}) if selector == SELECTED_STAGE else ({SELECTOR},)
    if not accepts_selector(selector) or payload.keys() not in expected or (
        "stage" in payload and payload["stage"] not in SELECTED_TIMINGS
    ):
        raise battle.BattleRequestError(400, "Invalid B05 exercise selector")
    return selector


def prepare_exact(rows, label, game_data):
    if type(rows) is not list or len(rows) != 3:
        raise battle.BattleRequestError(400, "Provide three exact members on each side")
    for row in rows:
        if type(row) is not dict or row.keys() != _SELECTED_FIELDS:
            raise battle.BattleRequestError(400, "Exact moves, IVs, and level are required")
        # An empty second slot is legal only for a verified single-move
        # species. prepare_free_roster below checks both catalogs.
        if any(type(row[k]) is not str or (not row[k] and k != "charged2")
               for k in ("species", *battle.MOVE_FIELDS)):
            raise battle.BattleRequestError(400, "Exact species and moves are required")
        if any(type(row[k]) is not int or not 0 <= row[k] <= 15 for k in ("atk", "def", "hp")):
            raise battle.BattleRequestError(400, "Invalid IV")
        level = row["level_override"]
        if type(level) not in (int, float) or not 1 <= level <= 50 or (level * 2) % 1:
            raise battle.BattleRequestError(400, "Invalid level")
    normalized = battle.prepare_free_roster(rows, size=3, label=label, **game_data)
    if any(any(out.get(key) != submitted[key] for key in _IDENTITY_FIELDS) or
           out.get("level") != submitted["level_override"]
           for submitted, out in zip(rows, normalized, strict=True)):
        raise battle.BattleRequestError(422, "編成をそのまま再現できません")
    return normalized


def enabled():
    return os.environ.get(ENABLE) == "1" and all(os.environ.get(flag, "1") == "1" for flag in (
        "PVP_TACTICAL_TRIAL_ENABLED", "PVP_TACTICAL_FIXED_LESSONS_ENABLED",
    ))


def start(sessions, scope, payload, gamemaster, *, get_party=None, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Synthetic switch timing exercise is unavailable")
    selector = validate(payload)
    expected = snapshot_metadata()["files"]["gamemaster.json"]["sha256"]

    def checked(content):
        if len(content) > _MAX_GAMEMASTER or sha256(content).hexdigest() != expected:
            raise battle.BattleRequestError(422, "承認済み対戦データを確認できません")
        return SwitchTimingReplay(content, selector, payload.get("stage"))

    if selector == SELECTED_STAGE:
        own = prepare_exact(payload["own_members"], "自分の3体", game_data)
        cpu = prepare_exact(payload["opponent_members"], "相手の3体", game_data)
        try:
            with gamemaster.open("rb") as source:
                replay = checked(source.read(_MAX_GAMEMASTER + 1))
        except OSError as error:
            raise battle.BattleRequestError(422, "承認済み対戦データを確認できません") from error
        return sessions.start(scope, None, own, cpu, None, quick=True, fixed_replay=replay)
    return start_fixed(sessions, scope, gamemaster, checked, game_data)


class B05Environment(QuickPracticeEnvironment):
    def _start(self):
        if self._proc is None:
            worker = Path(__file__).resolve().with_name("pvpoke_b05_step_worker.js")
            self._proc = subprocess.Popen(
                ["node", "--max-old-space-size=128", str(worker)], cwd=worker.parent,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=child_environment({"PVP_PVPOKE_SOURCE": str(self._source)}),
            )
        super()._start()

    def open_fixture(self, stage, *, selected=False):
        return self._read_result(self._rpc({"op": "team_b05_open", "stage": stage,
                                           **({"selected": True} if selected else {})}))


@dataclass(slots=True)
class SwitchTimingReplay:
    gamemaster: bytes = field(repr=False)
    problem_id: str
    selected_stage: str | None = None
    mode = "fixed_tactical_lesson"
    source = "synthetic_fixed"
    supports_rematch = False
    environment_type = B05Environment

    def restore(self, environment):
        try:
            opening, _ = environment.reset(seed=0)
            if not opening:
                raise ValueError("B05 roster unavailable")
            selected = self.problem_id == SELECTED_STAGE
            stage = (self.selected_stage or STAGES[0]) if selected else self.problem_id
            view, _, ended, stopped, _ = environment.open_fixture(stage, selected=selected)
            if not view or ended or stopped:
                raise ValueError("B05 opening unavailable")
            return battle.public_observation(view, environment.ui_fast_timing(), environment.ui_hit_effects())
        except (ValueError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "交代の固定局面を確認できません") from error
