"""Versioned ordinary Web 6-to-3 opponent. Quick checkpoints and RL use the original worker."""
import subprocess
from pathlib import Path

from pvpoke_child_env import child_environment
from pvpoke_rl_team_env import SixToThreeEnvironment, ThreeVThreeEnvironment
from pvpoke_team_battle_scenario_plan import analyze_practice_scenarios

CPU_VERSION = "practice-public-v2"


class PracticeBattle(ThreeVThreeEnvironment):
    def __init__(self, *args, preview, **kwargs):
        super().__init__(*args, **kwargs)
        self._preview = preview

    def _start(self):
        if self._proc is None:
            worker = Path(__file__).resolve().with_name("pvpoke_practice_worker.js")
            self._proc = subprocess.Popen(
                ["node", "--max-old-space-size=128", str(worker)], cwd=worker.parent,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                env=child_environment({"PVP_PVPOKE_SOURCE": str(self._source)}),
            )
        super()._start()

    def _rpc(self, payload):
        if payload["op"] in ("team_reset", "team_review"):
            payload = {**payload, "public_species": self._preview}
        return super()._rpc({**payload, "cpu_version": CPU_VERSION})

    def evaluate_practice_transcript(self, handoff, actions, result, seed, *, allow_loaded_cramorant_switches=False):
        with PracticeBattle(self._gamemaster, source=self._source, timeout=7.0, preview=self._preview) as worker:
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
            cpu_version=CPU_VERSION, public_species=self._preview,
        )


class PracticeSelection(SixToThreeEnvironment):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Parent transport is lazy. Replace before first reset, never mid-battle.
        old = self._battle
        if old._web_ui:
            # Only the player's public six, independent of their chosen three.
            preview = sorted(row["species"] for row in self._rosters[0])
            self._battle = PracticeBattle(old._gamemaster, source=old._source, timeout=old._timeout,
                                          web_ui=True, preview=preview)
