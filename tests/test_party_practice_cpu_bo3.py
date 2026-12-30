"""Run against the combined BO3 + Web CPU checkout, never a live session."""
import unittest
from unittest.mock import patch

import test_team_battle_http as http


class SeriesTests(unittest.TestCase):
    def test_series_counts_terminal_results_independently_of_cpu_policy(self):
        s = http.TeamBattleHTTPTests()
        self.addCleanup(s.doCleanups)
        s.setUp()
        args = dict(catalog=s.catalog, species=s.species, cpms=s.cpms, engine=http.web.engine)
        own = http.battle.prepare_free_roster(s.rows, **args)
        enemy = http.battle.prepare_free_roster(s.enemy, **args)
        scope = "synthetic-owner"
        outcomes = {"W": "self_ko_win", "L": "opponent_ko_win", "T": "timeout"}
        for trail in ("WW", "LL", "WLW", "LWL", "TWW"):
            with self.subTest(trail=trail):
                state = s.sessions.start(scope, s.master, own, enemy, [2, 3, 5],
                                         ordered_selection=True, best_of_three=True)
                start = state
                try:
                    initial = state["observation"]
                    wins = losses = 0
                    for result in trail:
                        self.assertEqual(state["observation"], initial)
                        state = s.sessions.operate(scope, "step", s.step_payload(state, "0,1,4|0"))
                        view = state["observation"]
                        self.assertEqual((view["own"]["shields"], view["opponent"]["shields"]), (2, 2))
                        self.assertEqual(len(view["opponent"]["revealed"]), 1)
                        for member in view["own"]["team"]:
                            self.assertEqual((member["hp"], member["energy_points"]), (member["max_hp"], 0))
                        # Only the terminal outcome is scripted. Use real selection, session,
                        # transport lifecycle, score, revisions and rematch.
                        env = s.sessions._sessions[state["battle_id"]].environment
                        info = dict(outcome=outcomes[result], turns=12, elapsed_ms=240000 if result=="T" else 6000)
                        last = s.step_payload(state, http.action_for(view))
                        terminal = (None, 0, result!="T", result=="T", info)
                        with patch.object(env, "step", return_value=terminal):
                            state = s.sessions.operate(scope, "step", last)
                        with self.assertRaises(http.battle.BattleRequestError):
                            s.sessions.operate(scope, "step", last)
                        wins += result == "W"
                        losses += result == "L"
                        series = state["best_of_three"]
                        complete = max(wins, losses) == 2
                        self.assertEqual((series["wins"], series["losses"], series["complete"],
                                          len(series["games"])), (wins, losses, complete, wins+losses))
                        ref = s._snapshot_revision(state)
                        if complete:
                            with self.assertRaises(http.battle.BattleRequestError):
                                s.sessions.operate(scope, "rematch", ref)
                        else:
                            state = s.sessions.operate(scope, "rematch", ref)
                            self.assertEqual(state["best_of_three"]["game"], wins+losses+1)
                    self.assertTrue(complete)
                finally:
                    s.sessions.operate(scope, "close", s.reference(start))
