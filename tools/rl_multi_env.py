"""Multi-roster, multi-opponent local 6v3 environment reusing native PvPoke 3v3.

Keeps train and held-out unseen rosters strictly disjoint, passes only public
observations to policies and opponent tactical policies, and reuses a persistent
Node worker across episodes for fast local experimentation.
"""
from __future__ import annotations

from copy import deepcopy
from itertools import combinations
import json
from pathlib import Path
import random

from pvpoke_rl_step_client import ROOT, NativeStepError, _NativeWorkerTransport
from pvpoke_rl_team_env import ACTIONS, SCHEMA, InvalidNativeTeamResult
from pvpoke_rl_team_preview import SixToThreeSelection

MULTI_WORKER = ROOT / "tools" / "rl_multi_opponent_worker.cjs"
GAME_DATA = ROOT / "tests" / "fixtures" / "strategy_gamemaster.json"

OPPONENT_TACTIC_POLICIES = (
    "standard",
    "shield_conserve",
    "aggressive_switch",
    "exploratory_mix",
)
TRAIN_ONLY_OPPONENT_TACTIC_POLICIES = (
    "bait_pressure",
    "swap_pressure",
)
ALL_TRAIN_OPPONENT_TACTIC_POLICIES = OPPONENT_TACTIC_POLICIES + TRAIN_ONLY_OPPONENT_TACTIC_POLICIES
OPPONENT_SELECTION_POLICIES = (
    "random_uniform",
    "front_biased",
    "back_heavy",
    "rotating_spread",
)
_ALL_TRIOS = tuple(
    (combo, lead)
    for combo in combinations(range(6), 3)
    for lead in combo
)


def _member(species, fast, charged1, charged2, iv_profile="0/15/15"):
    stats = {
        ("azumarill", "0/15/15"): (0, 15, 15, 45.5, 1499),
        ("azumarill", "4/14/12"): (4, 14, 12, 43.0, 1492),
        ("clodsire", "0/15/15"): (0, 15, 15, 30.0, 1496),
        ("clodsire", "4/14/12"): (4, 14, 12, 29.0, 1480),
        ("fearow", "0/15/15"): (0, 15, 15, 28.0, 1476),
        ("fearow", "4/14/12"): (4, 14, 12, 28.0, 1490),
        ("quagsire", "0/15/15"): (0, 15, 15, 28.5, 1476),
        ("quagsire", "4/14/12"): (4, 14, 12, 28.0, 1474),
        ("skarmory", "0/15/15"): (0, 15, 15, 27.0, 1476),
        ("skarmory", "4/14/12"): (4, 14, 12, 27.0, 1500),
        ("wigglytuff", "0/15/15"): (0, 15, 15, 29.5, 1481),
        ("wigglytuff", "4/14/12"): (4, 14, 12, 29.0, 1479),
        ("primeape", "0/15/15"): (0, 15, 15, 24.5, 1493),
        ("primeape", "4/14/12"): (4, 14, 12, 24.0, 1473),
    }
    atk, defense, hp, level, cp = stats[(species, iv_profile)]
    return {
        "species": species,
        "fast": fast,
        "charged1": charged1,
        "charged2": charged2,
        "atk": atk,
        "def": defense,
        "hp": hp,
        "level": level,
        "cp": cp,
    }


def _load_base_fixture_roster():
    rows = json.loads((ROOT / "tests" / "fixtures" / "strategy_rows.json").read_text(encoding="utf-8"))
    if type(rows) is not list or len(rows) != 6:
        raise ValueError("Expected six synthetic fixture rows")
    return tuple(rows)


TRAIN_ROSTERS = {
    "train_base": _load_base_fixture_roster(),
    "train_mud_flyer": (
        _member("quagsire", "MUD_SHOT", "AQUA_TAIL", "EARTHQUAKE"),
        _member("clodsire", "MUD_SHOT", "SLUDGE_BOMB", "EARTHQUAKE"),
        _member("azumarill", "BUBBLE", "HYDRO_PUMP", "PLAY_ROUGH"),
        _member("fearow", "PECK", "DRILL_PECK", "DRILL_RUN"),
        _member("skarmory", "AIR_SLASH", "SKY_ATTACK", "BRAVE_BIRD"),
        _member("wigglytuff", "CHARM", "ICY_WIND", "PLAY_ROUGH"),
    ),
    "train_steel_charm": (
        _member("quagsire", "MUD_SHOT", "MUD_BOMB", "STONE_EDGE"),
        _member("clodsire", "POISON_STING", "SLUDGE_BOMB", "STONE_EDGE"),
        _member("azumarill", "BUBBLE", "ICE_BEAM", "HYDRO_PUMP"),
        _member("fearow", "STEEL_WING", "DRILL_PECK", "DRILL_RUN"),
        _member("skarmory", "STEEL_WING", "SKY_ATTACK", "DRILL_RUN"),
        _member("wigglytuff", "CHARM", "DISARMING_VOICE", "ICY_WIND"),
    ),
    "train_tank_alt": (
        _member("quagsire", "WATER_GUN", "AQUA_TAIL", "STONE_EDGE"),
        _member("clodsire", "POISON_STING", "ACID_SPRAY", "EARTHQUAKE"),
        _member("azumarill", "BUBBLE", "ICE_BEAM", "PLAY_ROUGH"),
        _member("fearow", "PECK", "AERIAL_ACE", "DRILL_RUN"),
        _member("skarmory", "AIR_SLASH", "FLASH_CANNON", "SKY_ATTACK"),
        _member("wigglytuff", "FEINT_ATTACK", "ICY_WIND", "SWIFT"),
    ),
}

# Held-out rosters intentionally introduce unseen species (primeape), unseen
# movesets, and an alternate IV/level profile (4/14/12).
HELDOUT_UNSEEN_ROSTERS = {
    "unseen_primeape_alpha": (
        _member("primeape", "COUNTER", "NIGHT_SLASH", "ICE_PUNCH", "0/15/15"),
        _member("clodsire", "MUD_SHOT", "MEGAHORN", "SLUDGE_BOMB", "4/14/12"),
        _member("azumarill", "ROCK_SMASH", "ICE_BEAM", "PLAY_ROUGH", "4/14/12"),
        _member("fearow", "PECK", "FLY", "DRILL_RUN", "4/14/12"),
        _member("skarmory", "AIR_SLASH", "SKY_ATTACK", "DRILL_RUN", "4/14/12"),
        _member("wigglytuff", "CHARM", "DAZZLING_GLEAM", "ICY_WIND", "4/14/12"),
    ),
    "unseen_primeape_beta": (
        _member("primeape", "KARATE_CHOP", "RAGE_FIST", "CLOSE_COMBAT", "4/14/12"),
        _member("quagsire", "WATER_GUN", "MUD_BOMB", "SLUDGE_BOMB", "4/14/12"),
        _member("azumarill", "BUBBLE", "HYDRO_PUMP", "ICE_BEAM", "4/14/12"),
        _member("fearow", "STEEL_WING", "SKY_ATTACK", "AERIAL_ACE", "4/14/12"),
        _member("skarmory", "STEEL_WING", "BRAVE_BIRD", "DRILL_RUN", "4/14/12"),
        _member("clodsire", "POISON_STING", "WATER_PULSE", "EARTHQUAKE", "4/14/12"),
    ),
    "unseen_primeape_gamma": (
        _member("primeape", "COUNTER", "CROSS_CHOP", "NIGHT_SLASH", "4/14/12"),
        _member("quagsire", "MUD_SHOT", "EARTHQUAKE", "AQUA_TAIL", "4/14/12"),
        _member("wigglytuff", "POUND", "PLAY_ROUGH", "DISARMING_VOICE", "4/14/12"),
        _member("fearow", "PECK", "SKY_ATTACK", "DRILL_PECK", "4/14/12"),
        _member("skarmory", "AIR_SLASH", "BRAVE_BIRD", "FLASH_CANNON", "4/14/12"),
        _member("azumarill", "BUBBLE", "PLAY_ROUGH", "HYDRO_PUMP", "4/14/12"),
    ),
}


def member_signature(row):
    return (
        row["species"], row["fast"], row["charged1"], row["charged2"],
        int(row["atk"]), int(row["def"]), int(row["hp"]),
        float(row["level"]), int(row["cp"]),
    )


def roster_signature(roster):
    return tuple(sorted(member_signature(row) for row in roster))


def assert_disjoint_rosters(train_rosters=TRAIN_ROSTERS, unseen_rosters=HELDOUT_UNSEEN_ROSTERS):
    train_sigs = {roster_signature(r) for r in train_rosters.values()}
    unseen_sigs = {roster_signature(r) for r in unseen_rosters.values()}
    if train_sigs & unseen_sigs:
        raise ValueError("Train and held-out unseen rosters must not overlap")
    train_members = {member_signature(m) for r in train_rosters.values() for m in r}
    for name, roster in unseen_rosters.items():
        if all(member_signature(m) in train_members for m in roster):
            raise ValueError(f"Held-out roster {name!r} has no unseen members")


assert_disjoint_rosters()


def build_matchup_rosters(own_roster, opponent_roster):
    """Build (own_six, opponent_public_six, opponent_private_six) with 6 unique species."""
    if len(own_roster) != 6 or len(opponent_roster) != 6:
        raise ValueError("Each roster must contain exactly 6 Pokemon")
    own_six = [
        {**deepcopy(row), "combatant_id": f"own{i}", "roster_clause_id": row["species"]}
        for i, row in enumerate(own_roster)
    ]
    opp_private = [
        {**deepcopy(row), "combatant_id": f"opponent{i}", "roster_clause_id": row["species"]}
        for i, row in enumerate(opponent_roster)
    ]
    opp_public = [
        {"species": row["species"], "roster_clause_id": row["roster_clause_id"]}
        for row in opp_private
    ]
    return own_six, opp_public, opp_private


def select_opponent_trio(selection_policy, seed):
    """Public-only / blind opponent 6-to-3 choice (never reads own_six)."""
    if selection_policy not in OPPONENT_SELECTION_POLICIES:
        raise ValueError(f"Unsupported opponent selection policy: {selection_policy}")
    rng = random.Random(seed)
    if selection_policy == "random_uniform":
        chosen = tuple(sorted(rng.sample(range(6), 3)))
        lead = rng.choice(chosen)
        return chosen, lead
    if selection_policy == "front_biased":
        front = [0, 1, 2]
        back = [3, 4, 5]
        pick_front = rng.sample(front, 2)
        pick_back = rng.sample(back, 1)
        chosen = tuple(sorted(pick_front + pick_back))
        lead = chosen[0] if rng.random() < 0.7 else rng.choice(chosen)
        return chosen, lead
    if selection_policy == "back_heavy":
        front = [0, 1, 2]
        back = [3, 4, 5]
        pick_front = rng.sample(front, 1)
        pick_back = rng.sample(back, 2)
        chosen = tuple(sorted(pick_front + pick_back))
        lead = chosen[-1] if rng.random() < 0.7 else rng.choice(chosen)
        return chosen, lead
    # rotating_spread
    idx = seed % len(_ALL_TRIOS)
    return _ALL_TRIOS[idx]


class MultiOpponentNativeBattle(_NativeWorkerTransport):
    """Persistent native 3v3 worker supporting selectable public opponent policies."""

    def __init__(self, gamemaster=GAME_DATA, *, source=ROOT / "vendor/pvpoke", timeout=10.0):
        super().__init__(source, timeout=timeout)
        self._gamemaster = Path(gamemaster).resolve(strict=True)
        if not self._gamemaster.is_file():
            raise ValueError("GameMaster must be a file")
        self._observation = None

    def _start(self):
        if self._proc is None:
            from queue import Queue
            from threading import Thread
            import subprocess
            from pvpoke_child_env import child_environment
            from pvpoke_rl_step_client import _pipe_exchange

            self._proc = subprocess.Popen(
                ["node", "--max-old-space-size=128", str(MULTI_WORKER)],
                cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=child_environment({"PVP_PVPOKE_SOURCE": str(self._source)}),
            )
            self._requests = Queue()
            self._replies = Queue()
            thread = Thread(
                target=_pipe_exchange, args=(self._proc, self._requests, self._replies),
                name="pvpoke-multi-pipe", daemon=True,
            )
            try:
                thread.start()
            except RuntimeError as error:
                raise NativeStepError("Could not start the multi-opponent native worker") from error
            self._pipe_thread = thread

    def close(self):
        super().close()
        self._observation = None

    def observe(self):
        return deepcopy(self._observation)

    def legal_actions(self):
        return tuple(self._observation["legal_actions"]) if self._observation else ()

    def _read_result(self, response):
        result = response.get("result")
        if type(result) is dict:
            observation = result.get("observation")
            reward = result.get("reward")
            terminated = result.get("terminated")
            truncated = result.get("truncated")
            info = result.get("info")
            if (type(info) is dict and info.get("schema") == SCHEMA and
                    type(terminated) is bool and type(truncated) is bool and
                    not (terminated and truncated) and
                    info.get("training_eligible") is terminated):
                outcome = info.get("outcome")
                if observation is None and (
                        terminated and type(reward) is int and
                        type(outcome) is str and
                        {"self_ko_win": 1, "opponent_ko_win": -1, "simultaneous_ko": 0}.get(outcome) == reward or
                        truncated and reward is None and outcome in ("timeout", "unsupported")):
                    self._observation = None
                    return None, reward, terminated, truncated, info
                if (not terminated and not truncated and reward is None and outcome is None
                        and type(observation) is dict and observation.get("schema") == SCHEMA
                        and type(observation.get("legal_actions")) is list
                        and observation["legal_actions"]
                        and all(type(action) is str and action in ACTIONS
                                for action in observation["legal_actions"])):
                    self._observation = observation
                    return self.observe(), None, False, False, info
        self.close()
        raise InvalidNativeTeamResult("Invalid native team result")

    def reset(self, handoff, *, seed=0, horizon=500,
              opponent_policy="standard", opponent_policy_seed=None):
        if type(seed) is not int or not 0 <= seed <= 0xffffffff:
            raise ValueError("Seed must be a 32-bit unsigned integer")
        if type(horizon) is not int or not 1 <= horizon <= 500:
            raise ValueError("Invalid horizon")
        if opponent_policy not in ALL_TRAIN_OPPONENT_TACTIC_POLICIES:
            raise ValueError("Invalid opponent tactic policy")
        policy_seed = seed if opponent_policy_seed is None else opponent_policy_seed
        if type(policy_seed) is not int or not 0 <= policy_seed <= 0xffffffff:
            raise ValueError("Invalid opponent policy seed")
        observation, _, terminated, truncated, info = self._read_result(self._rpc({
            "op": "team_reset",
            "handoff": handoff,
            "gamemaster_path": str(self._gamemaster),
            "seed": seed,
            "horizon": horizon,
            "opponent_policy": opponent_policy,
            "opponent_policy_seed": policy_seed,
        }))
        return observation, {**info, "terminated": terminated, "truncated": truncated}

    def step(self, action):
        if self._observation is None:
            raise NativeStepError("No active team decision")
        if type(action) is not str or action not in self.legal_actions():
            raise ValueError("Illegal action for the current team decision")
        return self._read_result(self._rpc({"op": "team_step", "action": action}))

    def private_replay(self):
        if self._proc is None:
            raise NativeStepError("No native episode to replay")
        return self._rpc({"op": "team_replay"})["replay"]


class MultiOpponentEpisodeEnv:
    """Adapter exposing reset()/step() over a reusable MultiOpponentNativeBattle."""

    def __init__(self, battle_worker, own_six, opponent_public_six,
                 opponent_private_six, opponent_chosen_three, opponent_lead, *,
                 ruleset_id="great-league-v1", opponent_policy="standard",
                 opponent_policy_seed=None):
        self._battle = battle_worker
        self._rosters = deepcopy((
            own_six, opponent_public_six, opponent_private_six,
            opponent_chosen_three, opponent_lead,
        ))
        self._ruleset_id = ruleset_id
        self._opponent_policy = opponent_policy
        self._opponent_policy_seed = opponent_policy_seed
        self._selection = None
        self._chosen_action = None

    def reset(self, *, seed=0, horizon=500):
        self._selection = SixToThreeSelection(*self._rosters, ruleset_id=self._ruleset_id)
        self._chosen_action = None
        self._seed, self._horizon = seed, horizon
        return self.observe(), {"training_eligible": False}

    def observe(self):
        if self._selection is None:
            return None
        if self._chosen_action is None:
            return self._selection.observe()
        return self._battle.observe()

    def legal_actions(self):
        if self._selection is None:
            return ()
        if self._chosen_action is None:
            return tuple(self._selection.observe()["legal_actions"])
        return self._battle.legal_actions()

    def step(self, action):
        if self._selection is None:
            raise NativeStepError("Call reset() before step()")
        if self._chosen_action is None:
            self._selection.choose(action)
            self._chosen_action = action
            observation, info = self._battle.reset(
                self._selection._private_engine_input(),
                seed=self._seed,
                horizon=self._horizon,
                opponent_policy=self._opponent_policy,
                opponent_policy_seed=self._opponent_policy_seed,
            )
            return observation, None, info["terminated"], info["truncated"], info
        observation, reward, terminated, truncated, info = self._battle.step(action)
        if terminated:
            info = {**info, "selection_reward": reward}
        return observation, reward, terminated, truncated, info
