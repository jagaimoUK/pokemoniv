"""Local native team environments driven by public observations and legal actions.

The coordinator owns the private roster and replay. Pass only copies returned
by observe(), reset() and step() to a policy. There is no HTTP endpoint.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from pvpoke_rl_step_client import ROOT, NativeStepError, _NativeWorkerTransport
from pvpoke_rl_team_preview import SixToThreeSelection
from pvpoke_team_battle_scenario_plan import analyze_practice_scenarios

SCHEMA = "rl-native-3v3-v1"
ACTIONS = frozenset(("wait", "fast", "charge_0", "charge_1",
                     "switch_0", "switch_1", "switch_2", "shield_yes", "shield_no"))
OUTCOME_REWARD = {"self_ko_win": 1, "opponent_ko_win": -1, "simultaneous_ko": 0}


class InvalidNativeTeamResult(NativeStepError):
    """The worker returned a result that violates the team step contract."""


def verified_6v3_return(reward, terminated, truncated, info):
    """Return a shared tactic/selection label only for a verified terminal KO."""
    if (terminated is not True or truncated is not False or
            type(reward) is not int or type(info) is not dict or
            info.get("training_eligible") is not True):
        return None
    outcome = info.get("outcome")
    selection_reward = info.get("selection_reward")
    if (type(outcome) is str and OUTCOME_REWARD.get(outcome) == reward and
            type(selection_reward) is int and selection_reward == reward):
        return reward
    return None


class ThreeVThreeEnvironment(_NativeWorkerTransport):
    """One persistent native worker, with a CPU using only its own view."""

    def __init__(self, gamemaster, *, source=ROOT / "vendor/pvpoke", timeout=10.0, web_ui=False):
        super().__init__(source, timeout=timeout)
        self._gamemaster = Path(gamemaster).resolve(strict=True)
        if not self._gamemaster.is_file():
            raise ValueError("GameMaster must be a file")
        self._observation = None
        self._fast_timing = []
        self._hit_effects = []
        self._web_ui = web_ui

    def close(self):
        super().close()
        self._observation = None
        self._fast_timing = []
        self._hit_effects = []

    def observe(self):
        return deepcopy(self._observation)

    def ui_fast_timing(self):
        return deepcopy(self._fast_timing)

    def ui_hit_effects(self):
        return deepcopy(self._hit_effects)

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
                        type(outcome) is str and OUTCOME_REWARD.get(outcome) == reward or
                        truncated and reward is None and outcome in ("timeout", "unsupported")):
                    self._observation = None
                    self._fast_timing = []
                    self._hit_effects = []
                    return None, reward, terminated, truncated, info
                if (not terminated and not truncated and reward is None and outcome is None
                        and type(observation) is dict and observation.get("schema") == SCHEMA
                        and type(observation.get("legal_actions")) is list
                        and observation["legal_actions"]
                        and all(type(action) is str and action in ACTIONS
                                for action in observation["legal_actions"])):
                    self._observation = observation
                    self._fast_timing = result.get("ui_fast_timing", []) if self._web_ui else []
                    self._hit_effects = result.get("ui_hit_effects", []) if self._web_ui else []
                    return self.observe(), None, False, False, info
        self.close()
        raise InvalidNativeTeamResult("Invalid native team result")

    def reset(self, handoff, *, seed=0, horizon=500):
        """Start from a trusted lead-first handoff and return (observation, info)."""
        if type(seed) is not int or not 0 <= seed <= 0xffffffff:
            raise ValueError("Seed must be a 32-bit unsigned integer")
        if type(horizon) is not int or not 1 <= horizon <= 500:
            raise ValueError("Invalid horizon")
        observation, _, terminated, truncated, info = self._read_result(self._rpc({
            "op": "team_reset", "handoff": handoff, "gamemaster_path": str(self._gamemaster),
            "seed": seed, "horizon": horizon,
            **({"web_ui": True} if self._web_ui else {}),
        }))
        return observation, {**info, "terminated": terminated, "truncated": truncated}

    def step(self, action):
        if self._observation is None:
            raise NativeStepError("No active team decision")
        decision = action
        if self._web_ui and type(action) is str:
            action_name, sep, count = action.partition(":")
            if sep and action_name in ("charge_0", "charge_1", "charge_2") and count in {str(i) for i in range(25)}:
                decision = action_name
        if type(action) is not str or decision not in self.legal_actions():
            raise ValueError("Illegal action for the current team decision")
        return self._read_result(self._rpc({"op": "team_step", "action": action}))

    def evaluate_practice_transcript(self, handoff, actions, result, seed, *, allow_loaded_cramorant_switches=False):
        with ThreeVThreeEnvironment(self._gamemaster, source=self._source, timeout=7.0) as worker:
            return worker._rpc({
                "op": "team_review", "gamemaster_path": str(worker._gamemaster),
                "handoff": handoff, "seed": seed,
                "actions": actions, "expected": result,
                **({"allow_loaded_cramorant_switches": True} if allow_loaded_cramorant_switches else {}),
                **({"web_ui": True} if self._web_ui else {}),
            })["review"]

    def evaluate_practice_scenarios(self, handoff, actions, result, seed):
        # Scenario search has not been calibrated to optimize user execution skill.
        # The ordinary replay still reuses the measured swipe outcomes.
        if any(":" in action for action in actions):
            return {"status": "unverified", "reason": "swipe_scenario_not_calibrated"}
        # Keep the counterfactual anchored at a decision with an observable choice.
        index = next((i for i, action in enumerate(actions)
                      if action.startswith(("charge_", "shield_", "switch_"))), 0)
        return analyze_practice_scenarios(
            handoff, self._gamemaster, seed=seed, own_actions=actions, expected=result,
            decision_index=index, include_had_full_setup=True, practice_cramorant=self._web_ui,
        )

    def private_replay(self):
        """Trusted two-sided history, RNG draws and native resource snapshots."""
        if self._proc is None:
            raise NativeStepError("No native episode to replay")
        return self._rpc({"op": "team_replay"})["replay"]


class SixToThreeEnvironment:
    """One selection action followed by the same episode's tactical decisions."""

    def __init__(self, gamemaster, own_six, opponent_public_six, opponent_private_six,
                 opponent_chosen_three, opponent_lead, *, ruleset_id, ordered_selection=False,
                 source=ROOT / "vendor/pvpoke", timeout=10.0, web_ui=False):
        self._rosters = deepcopy((own_six, opponent_public_six, opponent_private_six,
                                  opponent_chosen_three, opponent_lead))
        self._ruleset_id = ruleset_id
        self._ordered_selection = ordered_selection
        self._battle = ThreeVThreeEnvironment(gamemaster, source=source, timeout=timeout, web_ui=web_ui)
        self._selection = None
        self._chosen_action = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self._battle.close()
        self._selection = None
        self._chosen_action = None

    def reset(self, *, seed=0, horizon=500):
        if type(seed) is not int or not 0 <= seed <= 0xffffffff:
            raise ValueError("Seed must be a 32-bit unsigned integer")
        if type(horizon) is not int or not 1 <= horizon <= 500:
            raise ValueError("Invalid horizon")
        self._selection = SixToThreeSelection(*self._rosters, ruleset_id=self._ruleset_id,
                                              ordered_selection=self._ordered_selection)
        self._chosen_action = None
        self._seed, self._horizon = seed, horizon
        return self.observe(), {"training_eligible": False}

    def observe(self):
        if self._selection is None:
            return None
        if self._chosen_action is None:
            return self._selection.observe()
        return self._battle.observe()

    def ui_fast_timing(self):
        return self._battle.ui_fast_timing() if self._chosen_action is not None else []

    def ui_hit_effects(self):
        return self._battle.ui_hit_effects() if self._chosen_action is not None else []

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
                self._selection._private_engine_input(), seed=self._seed, horizon=self._horizon)
            return observation, None, info["terminated"], info["truncated"], info
        observation, reward, terminated, truncated, info = self._battle.step(action)
        if terminated:
            info = {**info, "selection_reward": reward}
        return observation, reward, terminated, truncated, info

    def practice_review(self, selection, actions, result, seed):
        # The caller supplies only a server-recorded transcript. The replay's
        # opponent team and RNG seed never leave the authenticated worker.
        replay = SixToThreeSelection(*self._rosters, ruleset_id=self._ruleset_id,
                                     ordered_selection=self._ordered_selection)
        replay.choose(selection)
        return self._battle.evaluate_practice_transcript(replay._private_engine_input(), actions, result, seed)

    def practice_scenarios(self, selection, actions, result, seed):
        replay = SixToThreeSelection(*self._rosters, ruleset_id=self._ruleset_id,
                                     ordered_selection=self._ordered_selection)
        replay.choose(selection)
        return self._battle.evaluate_practice_scenarios(
            replay._private_engine_input(), actions, result, seed)

    def private_replay(self):
        if self._chosen_action is None:
            raise NativeStepError("No committed selection to replay")
        return {"selection": self._chosen_action, "battle": self._battle.private_replay()}


class QuickPracticeEnvironment(ThreeVThreeEnvironment):
    """A lead-first 3v3 that doesn't invent a six-member preview."""

    def __init__(self, gamemaster, own, opponent, *, ruleset_id):
        super().__init__(gamemaster, web_ui=True)
        self._handoff = {"schema": "rl-private-3v3-handoff-v1", "ruleset_id": ruleset_id,
                         "own_team": deepcopy(own), "opponent_team": deepcopy(opponent)}

    def reset(self, *, seed):
        return super().reset(self._handoff, seed=seed)

    def _open_b05_fixture(self, stage):
        if type(stage) is not str or stage not in (
            "opponent-switch-opening-v1", "opponent-switch-one-fast-v1", "opponent-switch-two-fast-v1",
        ):
            raise ValueError("Invalid B05 opening")
        return self._read_result(self._rpc({"op": "team_b05_open", "stage": stage}))

    def practice_review(self, selection, actions, result, seed, *, allow_loaded_cramorant_switches=False):
        return self.evaluate_practice_transcript(
            self._handoff, actions, result, seed, allow_loaded_cramorant_switches=allow_loaded_cramorant_switches)


    def practice_scenarios(self, selection, actions, result, seed):
        return self.evaluate_practice_scenarios(self._handoff, actions, result, seed)
