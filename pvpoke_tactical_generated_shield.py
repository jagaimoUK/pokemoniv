"""Bounded shield-decision generation on the approved local practice engine."""
from dataclasses import dataclass, field
from hashlib import sha256
import secrets
import os

import pvpoke_team_battle as battle
from pvpoke_data_snapshot import snapshot_metadata
from pvpoke_rl_step_client import NativeStepError
from pvpoke_tactical_fixed_lessons import ENABLE as LEGACY_FIXED_FLAG, ShieldReplay
from pvpoke_tactical_fixed_replay import step_public

SELECTOR = "tactical_generated"
MODE = "generated_shield"
_MAX_OPENING_STEPS = 32
_MAX_SHIELD_PROBES = 3


def enabled():
    """Only this public-data drill is selectable by an existing authenticated owner.

    Any explicitly disabled legacy switch remains a kill switch. In an
    unconfigured environment just the isolated, no-write shield drill is offered.
    Saved history still requires its existing double opt-in.
    """
    return all(os.environ.get(flag, "1") == "1"
               for flag in ("PVP_TACTICAL_TRIAL_ENABLED", LEGACY_FIXED_FLAG))


def start(sessions, scope, payload, gamemaster, *, get_party=None, **game_data):
    if not enabled():
        raise battle.BattleRequestError(404, "Generated shield practice is unavailable")
    allowed = {SELECTOR, "own_members", "opponent_members"}
    if (payload.get(SELECTOR) != "shield" or not {SELECTOR, "own_members"} <= payload.keys() <= allowed):
        raise battle.BattleRequestError(400, "Invalid generated shield selector")
    own, opponent = battle.setup_quick_rosters(
        {"quick_three": True, **{key: value for key, value in payload.items() if key != SELECTOR}}, get_party, **game_data)
    metadata = snapshot_metadata()
    try:
        with gamemaster.open("rb") as data:
            content = data.read(5 * 1024 * 1024 + 1)
    except OSError as error:
        raise battle.BattleRequestError(422, "承認済み対戦データを確認できません") from error
    if (len(content) > 5 * 1024 * 1024
            or sha256(content).hexdigest() != metadata["files"]["gamemaster.json"]["sha256"]):
        raise battle.BattleRequestError(422, "承認済み対戦データを確認できません")
    replay = GeneratedShieldReplay(content, "shield-choice-v1", secrets.randbits(32))
    return sessions.start(scope, None, own, opponent, None, quick=True, fixed_replay=replay)


@dataclass(slots=True)
class GeneratedShieldReplay(ShieldReplay):
    seed: int
    prefix: tuple[str, ...] | None = field(default=None, init=False, repr=False)
    mode = MODE
    source = "approved_snapshot_generated"

    @property
    def public_provenance(self):
        metadata = snapshot_metadata()
        return {key: metadata[key] for key in ("source_repo", "source_commit", "source_updated_at")}

    def _reset(self, environment):
        raw, _ = environment.reset(seed=self.seed)
        if raw is None:
            raise ValueError("The generated roster could not start")
        return battle.public_observation(raw, environment.ui_fast_timing())

    def _open(self, environment):
        view = self._reset(environment)
        for action in self.prefix or ():
            view = step_public(environment, view, action)
        return view

    def restore(self, environment):
        if self.prefix is not None:
            return super(GeneratedShieldReplay, self).restore(environment)
        try:
            return generate_shield_frontier(environment, self)
        except (ValueError, NativeStepError) as error:
            self.prefix = None
            self.comparison = {}
            raise battle.BattleRequestError(422, "この編成では比較できる盾の局面を確認できません") from error


def generate_shield_frontier(environment, replay):
    """Reuse the Draft's short legal search and prove both choices through the public result."""
    view = replay._reset(environment)
    prefix = []
    attempts = 0
    for _ in range(_MAX_OPENING_STEPS):
        legal = view["legal_actions"]
        if view["phase"] == "shield" and prefix and {"shield_yes", "shield_no"} <= set(legal):
            attempts += 1
            replay.prefix = tuple(prefix)
            try:
                replay._verify(environment, view)
            except ValueError:
                if attempts >= _MAX_SHIELD_PROBES:
                    break
                view = replay._open(environment)
                action = "shield_yes"
            else:
                if replay._open(environment) != view:
                    raise ValueError("The generated public decision was not reproducible")
                return view
        elif view["phase"] == "turn":
            action = "fast" if "fast" in legal else "wait"
        else:
            break
        view = step_public(environment, view, action)
        prefix.append(action)
    raise ValueError("The bounded search did not verify a shield decision")
