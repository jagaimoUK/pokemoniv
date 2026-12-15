"""Strict single-slot pairing reuses the existing authenticated Native worker."""
from copy import deepcopy
import json
from subprocess import TimeoutExpired
import unittest
from unittest.mock import patch

import pvpoke_party_continuity as continuity
import pvpoke_party_swap_rehearsal as swap
import test_team_battle_http as http


class SelectedSwapTests(unittest.TestCase):
    def setUp(self):
        self.app = http.TeamBattleHTTPTests()
        self.app.setUp()
        self.addCleanup(self.app.doCleanups)
        scheduled = self.app._paired()
        self.op = http.battle.CONTINUITY_OPERATION
        self.body = {
            "mode": swap.MODE, "quick_three": True, "ruleset_id": http.battle.RULESET,
            "own": scheduled["candidates"][0]["members"],
            "opponent": scheduled["cases"][0]["members"], "selected_index": 0,
            "replacement": scheduled["candidates"][1]["members"][0],
        }

    def test_native_fixed_order_and_same_opponent_without_storage_effect(self):
        party_before = self.app.store.get_party(self.app.party["id"])
        original = deepcopy(self.body)
        sent = swap.parse(self.body)
        matrix = sent.matrix
        self.assertEqual([x["id"] for x in matrix["candidates"]], ["A", "B"])
        self.assertEqual(matrix["candidates"][0]["members"], self.body["own"])
        self.assertEqual(matrix["candidates"][1]["members"],
                         [self.body["replacement"], *self.body["own"][1:]])
        self.assertEqual(matrix["cases"], [{"id": "X", "members": self.body["opponent"]}])
        self.assertEqual(matrix["policy"], "native-standard-both-v1")
        code, result = self.app.request(self.op, self.body)
        self.assertEqual(code, 200, result)
        self.assertEqual(self.body, original)
        self.assertEqual(result.pop("mode"), swap.MODE)
        self.assertEqual(result.pop("selected_index"), 0)
        self.assertEqual(result.pop("change"), "different_canonical_form")
        self.assertEqual(self.app.request(self.op, matrix), (200, result))
        self.assertEqual(result["counts"], {"requested": 2, "completed": 1, "uncomputed": 1})
        a,b = result["rows"]
        self.assertEqual([(r["candidate_id"],r["case_id"]) for r in (a,b)],[("A","X"),("B","X")])
        self.assertEqual(a["status"],"completed")
        self.assertEqual((b["status"],b["reason"]),("uncomputed","timeout"))
        self.assertNotIn("outcome",b)
        self.assertEqual(a["opening"]["own"]["slots"][1:],b["opening"]["own"]["slots"][1:])
        self.assertEqual(a["opening"]["opponent"],b["opening"]["opponent"])
        self.assertTrue(a["first_ko"]["events"])
        self.assertEqual(a["opening"]["own"]["active_slot"],b["opening"]["own"]["active_slot"])
        for key in ("opponent_team","seed","combatant_id","gamemasterPath","battle_id","privateReplay",
                    "win_probability","advantaged","record_owner","scope"):
            self.assertNotIn(json.dumps(key)+":", json.dumps(result,separators=(",",":")))
        self.assertEqual(self.app.store.get_party(self.app.party["id"]),party_before)
        self.assertFalse(self.app.sessions._sessions)
        self.assertIsNone(http.web.COMPUTE_OWNER)

    def test_same_form_numeric_change_and_middle_slot_no_reordering(self):
        body = deepcopy(self.body)
        body["selected_index"] = 1
        middle = body["own"][1]
        body["replacement"] = {**middle, "hp": (middle["hp"] + 1) % 16, "level_override": middle["level_override"] - 0.5}
        comparison = swap.parse(body)
        self.assertEqual(comparison.summary(),
                         {"mode": swap.MODE, "selected_index": 1, "change": "same_canonical_form"})
        self.assertEqual(comparison.matrix["candidates"][1]["members"],
                         [body["own"][0],body["replacement"],body["own"][2]])
        code,result = self.app.request(self.op,body)
        self.assertEqual(code,200,result)
        self.assertEqual(result["change"],"same_canonical_form")
        self.assertEqual(result["selected_index"],1)
        self.assertEqual(result["counts"]["requested"],2)
        self.assertEqual([[r["candidate_id"],r["case_id"]] for r in result["rows"]],[["A","X"],["B","X"]])

    def test_rejects_silent_defaults_nonstandard_rules_and_expanded_comparisons(self):
        def without(row, key):
            result = dict(row)
            result.pop(key)
            return result
        a = self.body["own"][0]
        invalid = (
            ({"selected_index": True},400),
            ({"selected_index": 3},400),
            ({"quick_three": False},400),
            ({"policy": "native-self-hold-first-charge-once-v1"},400),
            ({"seed": 1},400),
            ({"opponent": None},400),
            ({"own": self.body["own"][:2]},400),
            ({"ruleset_id": "great_mega"},422),
            ({"replacement": a},422),
            ({"replacement": without(a,"level_override")},422),
            ({"replacement": {**a,"level_override":"20"}},422),
            ({"replacement": {**a,"level_override":51}},422),
            ({"replacement": without(a,"charged2")},422),
            ({"replacement": {**a,"charged2":a["charged1"]}},422),
            ({"replacement": {**a,"mega_level":3}},422),
            ({"replacement": {**a,"charged3":"RETURN"}},422),
            ({"replacement": {**a,"species":"venusaur_mega"}},422),
            ({"replacement": {**a,"atk":True}},422),
        )
        for changed, status in invalid:
            with self.subTest(changed=changed), self.assertRaises(http.battle.BattleRequestError) as caught:
                swap.parse({**self.body,**changed})
            self.assertEqual(caught.exception.status,status)
        # Representative end-to-end errors fit the genuine shared request budget;
        # exhaustively testing every input does not require eighteen HTTP calls.
        for changed,status in [invalid[0],invalid[7],invalid[9],invalid[12],
                               ({"replacement":self.body["own"][1]},422)]:
            with self.subTest(changed=changed), patch.object(continuity.subprocess,"run") as runner:
                code,result=self.app.request(self.op,{**self.body,**changed})
                self.assertEqual(code,status,result)
                runner.assert_not_called()
        self.assertEqual(self.app.request(self.op,self.body,headers={})[0],401)
        self.assertEqual(self.app.request(self.op,self.body,
                         headers={**self.app.root,"Origin":"https://example.invalid"})[0],403)
        self.assertFalse(self.app.sessions._sessions)

    def test_changed_prepared_card_refused_and_time_budget_does_not_mean_loss(self):
        prepare = http.battle.prepare_free_roster
        def altered(*args, **kwargs):
            rows = prepare(*args, **kwargs)
            rows[-1]["atk"] = (rows[-1]["atk"] + 1) % 16
            return rows
        with patch.object(http.battle,"prepare_free_roster",side_effect=altered),              patch.object(continuity.subprocess,"run") as runner:
            code, result = self.app.request(self.op,self.body)
            self.assertEqual(code,422,result)
            runner.assert_not_called()
        with patch.object(http.web,"try_reserve_compute",return_value=None),              patch.object(continuity.subprocess,"run") as runner:
            self.assertEqual(self.app.request(self.op,self.body)[0],409)
            runner.assert_not_called()
        with patch.object(continuity.subprocess,"run",side_effect=TimeoutExpired("fixture",15)):
            code, result = self.app.request(self.op,self.body)
        self.assertEqual(code,200,result)
        self.assertEqual(result["mode"],swap.MODE)
        self.assertEqual(result["counts"],{"requested":2,"completed":0,"uncomputed":2})
        self.assertEqual([(x["status"],x["reason"]) for x in result["rows"]],
                         [("uncomputed","time_budget")]*2)
        self.assertTrue(all("outcome" not in row and "opening" not in row for row in result["rows"]))
        self.assertIsNone(http.web.COMPUTE_OWNER)
