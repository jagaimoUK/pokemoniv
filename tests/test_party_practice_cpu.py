"""Exercise selection, worker lifecycle and postmatch replay without HTTP or real records."""
import unittest

from pvpoke_practice_env import CPU_VERSION, PracticeSelection
from pvpoke_rl_team_env import SixToThreeEnvironment
from test_rl_team_env import GAME_DATA, action_for, rosters


class PracticeCpuTests(unittest.TestCase):
    def test_ordinary_selection_keeps_one_opponent_version_through_review_and_reset(self):
        selection = "0,1,4|4"
        with PracticeSelection(GAME_DATA, *rosters(), ruleset_id="cp1500-lv50-v1", web_ui=True) as env:
            def episode():
                env.reset(seed=31)
                view, *_ = env.step(selection)
                actions = []
                while view:
                    self.assertNotIn("cpu_version", view)
                    self.assertNotIn("energy_points", view["opponent"])
                    actions.append(action_for(view))
                    view, _, term, trunc, info = env.step(actions[-1])
                self.assertTrue(term)
                self.assertFalse(trunc)
                replay = env.private_replay()["battle"]
                self.assertEqual(replay["cpu_version"], CPU_VERSION)
                self.assertEqual(replay["public_species"], sorted(row["species"] for row in rosters()[0]))
                return actions, info, replay

            # Exercise a native draw at the clock independently of the KO.
            env.reset(seed=31)
            view, *_ = env.step("0,1,2|0")
            while view:
                view, _, term, trunc, info = env.step(action_for(view))
            self.assertEqual((term, trunc, info["outcome"], info["elapsed_ms"]),
                             (False, True, "timeout", 240000))
            self.assertFalse(info["training_eligible"])
            actions, info, replay = episode()
            self.assertEqual(env.practice_review(selection, actions, info, 31)["status"], "complete")
            plan = env.practice_scenarios(selection, actions, info, 31)
            self.assertEqual(plan["actual"]["outcome"], info["outcome"])
            self.assertEqual(plan["patterns"][0]["shield_assumption"], CPU_VERSION)
            self.assertEqual(episode(), (actions, info, replay))

        with SixToThreeEnvironment(GAME_DATA, *rosters(), ruleset_id="cp1500-lv50-v1", web_ui=True) as legacy:
            legacy.reset(seed=31)
            legacy.step(selection)
            self.assertNotIn("cpu_version", legacy.private_replay()["battle"])
