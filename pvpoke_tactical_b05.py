"""Gated synthetic opponent-switch fixtures; excluded from saved history."""
from dataclasses import dataclass, field
from hashlib import sha256
import os

import pvpoke_team_battle as battle
from pvpoke_data_snapshot import snapshot_metadata
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_replay import SELECTOR, start as start_fixed

STAGES = ("opponent-switch-opening-v1", "opponent-switch-one-fast-v1", "opponent-switch-two-fast-v1")


ENABLE = "PVP_TACTICAL_B05_ENABLED"


def enabled():
    return os.environ.get(ENABLE) == "1" and all(os.environ.get(flag, "1") == "1" for flag in (
        "PVP_TACTICAL_TRIAL_ENABLED", "PVP_TACTICAL_FIXED_LESSONS_ENABLED",
    ))


def start(sessions, scope, payload, gamemaster, *, get_party=None, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Synthetic switch timing exercise is unavailable")
    if (type(payload) is not dict or payload.keys() != {SELECTOR} or
            type(payload[SELECTOR]) is not str or payload[SELECTOR] not in STAGES):
        raise battle.BattleRequestError(400, "Invalid B05 exercise selector")
    expected = snapshot_metadata()["files"]["gamemaster.json"]["sha256"]

    def checked(content):
        if len(content) > 5 * 1024 * 1024 or sha256(content).hexdigest() != expected:
            raise battle.BattleRequestError(422, "承認済み対戦データを確認できません")
        return SwitchTimingReplay(content, payload[SELECTOR])

    return start_fixed(sessions, scope, gamemaster, checked, game_data)


@dataclass(slots=True)
class SwitchTimingReplay:
    gamemaster: bytes = field(repr=False)
    problem_id: str
    mode = "fixed_tactical_lesson"
    source = "synthetic_fixed"
    supports_rematch = False

    def restore(self, environment):
        try:
            opening, _ = environment.reset(seed=0)
            if not opening:
                raise ValueError("B05 roster unavailable")
            view, _, ended, stopped, _ = environment._open_b05_fixture(self.problem_id)
            if not view or ended or stopped:
                raise ValueError("B05 opening unavailable")
            return battle.public_observation(view, environment.ui_fast_timing(), environment.ui_hit_effects())
        except (ValueError, NativeStepError) as error:
            raise battle.BattleRequestError(422, "交代の固定局面を確認できません") from error
