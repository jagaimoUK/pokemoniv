"""Post-game synthetic checks, using the real matrix and Native workers."""
from copy import deepcopy
from itertools import permutations
import json
import os
from pathlib import Path
import re
import time
import unittest
from unittest.mock import patch

import pvpoke_batch_v2 as engine
import pvpoke_tournament_roles as roles
from pvpoke_tournament_roles import battle, dynamic

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "tests" / "fixtures"


class SelectionRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.master = json.loads((FIX/"strategy_gamemaster.json").read_bytes())
        species = {p["speciesId"]: p for p in cls.master["pokemon"]}
        script = (ROOT/"vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text(encoding="utf8")
        cpms = list(map(float, re.search(r"var cpms = \[([^\]]+)\]", script)[1].split(",")))
        cls.data = dict(catalog=species, species=species, cpms=cpms, engine=engine)
        gm = patch.object(engine, "game_data", return_value=(cls.master, cpms, species))
        gm.start()
        cls.addClassCleanup(gm.stop)
        rows = json.loads((FIX/"strategy_rows.json").read_bytes())[:6]
        enemy = [{k: r[k] for k in roles.MOVE_KEYS} for r in rows]
        for row in rows:
            row.pop("cp")
            row["level_override"] = row.pop("level")
        cls.payload = dict(own=rows, enemy=enemy, side="own", ruleset=battle.RULESET,
                           base=[0, 1, 2], observed=[3, 4, 5], lead=None)
        cls.left = roles._cards(rows, cls.data, registered=False)[0]
        cls.right = roles._cards(enemy, cls.data, registered=True)[0]
        cls.cards = {**cls.left, **{k+6: v for k, v in cls.right.items()}}
        cls.plans = roles._plans(cls.left)
        cls.against = sorted(set(map(roles.physical, roles._plans(cls.right))))

    def test_proposed_roles_are_static_hypotheses_on_the_full_six(self):
        left = {i: dict(id="l"+str(i)) for i in range(6)}
        right = {i: dict(id="r"+str(i)) for i in range(6)}
        matrix = {(a["id"], b["id"], (n, n)): 500 for a in left.values() for b in right.values() for n in range(3)}
        for n in range(3):
            for i, high in enumerate([True, False, False]):
                matrix["l"+str(i), "r0", (n,n)] = 700 if high else 300
                matrix["l"+str(i), "r1", (n,n)] = 300 if high else 700
        matrix["l1","r2",(2,2)] = 600
        def profile(plan):
            return roles._role_profile(plan, left, right, matrix)
        base = profile((0,1,2))
        self.assertIn("ABB", base["matches"])
        self.assertEqual(base["counts"][0], [[1,1]]*3)
        self.assertEqual(base["counts"][1], [[1,1],[1,1],[2,1]])
        self.assertIn("ABB", profile((0,2,1))["matches"])
        self.assertNotIn("ABB", profile((1,0,2))["matches"])
        self.assertIsNone(roles._role_profile((0,1,2), left, dict(list(right.items())[:5]), matrix))
        matrix.pop(("l0","r1",(1,1)))
        self.assertIsNone(profile((0,1,2)))

    def test_reconnect_only_with_matching_scope_record_inputs_and_versions(self):
        ref = "a"*64
        args = deepcopy(self.payload)
        args["enemy"][0]["cp"] = 1490
        restore = {k:args[k] for k in ("ruleset","own","enemy")}
        plan = {k:args[k] for k in ("base","side","observed","lead")}
        restore.update(review_refs=[ref], shields=[2,2], plans=[plan])
        def read(scope="owner", **change):
            return roles.compare(scope, {**restore, **change}, self.master, self.data)["reviews"][0]
        with patch.object(roles, "_REVIEWS", {}):
            result = roles.compare("owner", dict(args, review_ref=ref), self.master, self.data)
            self.assertEqual(len(result["profile"]["counts"]), 3)
            plan["ticket"] = result["review_ticket"]
            with patch.object(roles, "_compare", side_effect=AssertionError("unexpected rerun")):
                cached = read()
                self.assertNotIn("profile", json.dumps(cached))
                self.assertEqual(cached["info"]["completed"], result["info"]["completed"])
                self.assertEqual(cached["rows"][0]["plan"], result["rows"][0]["plan"])
                self.assertNotRegex(json.dumps(cached), "role_ref|practice\"|role_trace|review_ref")
                self.assertIsNone(read("other"))
                self.assertIsNone(read(review_refs=["b"*64]))
                for change in (dict(side="enemy"),dict(base=[0,2,1]),dict(base=[0,2,4]),
                               dict(observed=[0,1,2]),dict(lead=3),dict(ticket="old")):
                    self.assertIsNone(read(plans=[{**plan,**change}]))
                with patch.object(dynamic.paired, "SEED", 1+dynamic.paired.SEED):
                    self.assertIsNone(read())
                with patch.object(roles, "_REVIEWS", {}):
                    self.assertIsNone(read())
                for k, v in (("cp",1491),("species","other_form"),("charged2","other_move")):
                    enemy = deepcopy(args["enemy"])
                    enemy[0][k] = v
                    self.assertIsNone(read(enemy=enemy))
                self.assertIsNone(read(own=list(reversed(args["own"]))))
                for change in (dict(ruleset="other"),dict(shields=[1,1])):
                    with self.assertRaises(battle.BattleRequestError):
                        read(**change)
                with patch.object(dynamic, "engine_revision",return_value="changed"):
                    self.assertIsNone(read())
                with patch.object(battle, "quick_gamemaster_bytes",return_value=b"changed"):
                    self.assertIsNone(read())
                with patch.dict(self.data, {"cpms": [*self.data["cpms"], 0.999]}):
                    self.assertIsNone(read())
                with patch.dict(self.data, {"catalog": {**self.data["catalog"], "synthetic": {}}}):
                    self.assertIsNone(read())
                with patch.object(roles.time, "monotonic",return_value=time.monotonic()+601):
                    self.assertIsNone(read())
                for who,ticket in (("other",plan["ticket"]),("owner","old"),("owner",plan["ticket"])):
                    roles.compare(who,dict(discard_review=ticket),self.master,self.data)
                    self.assertEqual(read() is None, who=="owner" and ticket==plan["ticket"])

    def test_paired_actions_and_private_opening(self):
        payload = deepcopy(self.payload)
        with patch.object(dynamic, "_run_stage", wraps=dynamic._run_stage) as stages:
            result = roles.compare("owner", payload, self.master, self.data)
        self.assertEqual(payload, self.payload)
        info, rows = result["info"], result["rows"]
        print("paired", {k: v for k, v in info.items() if isinstance(v, int)})
        self.assertEqual([len(call.args[3]) for call in stages.call_args_list], [48, 48, 48, 18])
        self.assertEqual((info["legal"], info["static"], info["tested"], info["cut"]), (120, 120, 24, 0))
        self.assertEqual({q[0] for q in result["cases"][:3]}, {3, 4, 5})
        base, swap = rows[:2]
        self.assertEqual({p["plan"] for p in rows[:6]}, set(permutations(self.payload["base"])))
        self.assertEqual(swap["static"], base["static"])
        self.assertEqual(swap["plan"], (0, 2, 1))
        self.assertEqual([r["mode"] for r in rows[-3:]], ["standard", "pivot", "reserve"])
        for role in range(3):
            expected = {base["plan"][:role]+(i,)+base["plan"][role+1:] for i in (3, 4, 5)}
            self.assertTrue(expected <= {r["plan"] for r in rows if r["kind"] == "replace"})
        for row in rows:
            paired = row["paired"]
            common = [(a["outcome"], b["outcome"]) for a, b in zip(base["cells"], row["cells"])
                      if a["status"] == b["status"] == "completed"]
            self.assertEqual(paired["common"], len(common))
            self.assertEqual(paired["lost"], common.count((dynamic.WIN, dynamic.LOSS)))
            self.assertEqual(paired["rescued"], common.count((dynamic.LOSS, dynamic.WIN)))
            for c in row["cells"]:
                self.assertEqual("practice" in c, c["status"] == "completed")
        changes = 0
        for a, b in zip(base["cells"], swap["cells"]):
            x, y = (c["role_trace"]["divergence"] for c in (a, b))
            if x:
                self.assertEqual((x["turn"], x["before"], x["chosen"], x["other"]),
                                 (y["turn"], y["before"], y["other"], y["chosen"]))
                self.assertNotEqual(x["chosen"], x["other"])
                changes += 1
            else:
                self.assertIsNone(y)
                self.assertEqual(a.get("outcome"), b.get("outcome"))
        self.assertGreater(changes, 0)
        self.assertFalse(any(c["role_trace"]["count"] for c in rows[-3]["cells"]))
        self.assertNotRegex(json.dumps(rows), r'"(seed|atk|private|opponent_team|combatant_id)"')
        row, j, packet = next((r, j, c["practice"]) for r in rows for j, c in enumerate(r["cells"])
                              if "practice" in c)
        own, foe, plan = roles.resolve("owner", packet, self.master)
        self.assertEqual(own, [battle.prepared_card(self.left[i]) for i in roles.physical(row["plan"])])
        self.assertEqual(foe, [battle.prepared_card(self.right[i]) for i in result["cases"][j]])
        self.assertEqual(plan, [self.left[i]["species"] for i in row["plan"]])
        changed = deepcopy(packet)
        changed["own_members"].reverse()
        for scope, body, master in [("other", packet, self.master), ("owner", changed, self.master),
                                    ("owner", packet, dict(self.master, version=123))]:
            with self.assertRaises(battle.BattleRequestError):
                roles.resolve(scope, body, master)
        with patch.object(roles.time, "monotonic", return_value=time.monotonic()+601):
            with self.assertRaises(battle.BattleRequestError):
                roles.resolve("owner", packet, self.master)

    def test_boundaries(self):
        one = roles._trial((0, 1, 2), (9, 10, 11), "both", self.cards)
        with self.assertRaises(ValueError):
            dynamic._native([one]*193, self.cards, self.master)
        with patch.object(dynamic, "_run_stage") as run:
            results, executed, *_ = dynamic._native([one]*192, self.cards, self.master, deadline=time.monotonic())
            self.assertEqual(executed, 0)
            results, executed, *_ = dynamic._native([one], self.cards, self.master, deadline=time.monotonic())
            run.assert_not_called()
            self.assertEqual((executed, results[one]["reason"]), (0, "time_budget"))
        with patch.object(dynamic, "WALL_SECONDS", 0):
            timed = roles.compare("owner", self.payload, self.master, self.data)
            self.assertEqual(timed["reason"], "time_budget")
        self.assertIsNone(roles.screen(self.plans, self.against, self.left, self.right, {}))
        for change in (dict(base=[1, 1, 3]), dict(lead=1), dict(seed=1), dict(ruleset="other")):
            with self.assertRaises(battle.BattleRequestError):
                roles.compare("owner", dict(self.payload, **change), self.master, self.data)
        bad = deepcopy(self.payload)
        bad["own"][1]["charged1"] = bad["own"][1]["charged2"]
        self.assertTrue(roles.compare("owner", bad, self.master, self.data)["missing"])

    def test_reverse_practice_uses_registered_team_against_hypothetical_own_team(self):
        payload = deepcopy(self.payload)
        payload.update(side="enemy", observed=[0, 1, 2], lead=0)
        payload["enemy"].reverse()
        result = roles.compare("owner", payload, self.master, self.data)
        self.assertEqual(result["info"]["consistent"], 0)
        row, j, packet = next((r, j, c["practice"]) for r in result["rows"] for j, c in enumerate(r["cells"])
                              if "practice" in c)
        own, foe, plan = roles.resolve("owner", packet, self.master)
        self.assertEqual(own, [battle.prepared_card(self.right[5-i]) for i in roles.physical(row["plan"])])
        self.assertEqual(foe, [battle.prepared_card(self.left[i]) for i in result["cases"][j]])
        self.assertEqual(plan, [self.right[5-i]["species"] for i in row["plan"]])

    def test_partial_cut_does_not_create_a_win_or_an_opening(self):
        def stop(path, digest, prepared, trials, seconds):
            return ([dict(status="completed", outcome=dynamic.WIN)] +
                    [dict(status="uncomputed", reason="worker_timeout")] * (len(trials)-1))
        with patch.object(dynamic, "_run_stage", side_effect=stop) as run:
            result = roles.compare("owner", dict(self.payload, side="enemy"), self.master, self.data)
        self.assertEqual(run.call_count, 1)
        info, rows = result["info"], result["rows"]
        self.assertEqual((info["cut"], info["tested"], info["completed"]), (161, 1, 1))
        self.assertEqual(sum("practice" in c for r in rows for c in r["cells"]), 1)
        self.assertTrue(all(r["paired"]["common"] == 0 for r in rows[1:]))

    def test_partial_observations_and_lead(self):
        threat = {q: i for i, q in enumerate(self.against)}
        for seen, lead in [([5], None), ([4, 5], None), ([5], 5), ([4, 5], 4)]:
            cases = roles._cases(self.against, threat, seen, lead)
            possible = [q for q in self.against if set(seen) <= set(q) and (lead is None or q[0] == lead)]
            n = min(6, len(possible))
            self.assertEqual(len(set(cases)), 6)
            self.assertTrue(set(cases[:n]) <= set(possible))
            if not lead:
                self.assertEqual(len({q[0] for q in cases}), 6)

    def test_roster_duplicate_or_unavailable_charge(self):
        for side in ("own", "enemy"):
            payload = deepcopy(self.payload)
            payload[side][-1] = payload[side][0]
            with self.assertRaises(battle.BattleRequestError):
                roles.compare("owner", payload, self.master, self.data)
        bad = deepcopy(self.payload["enemy"])
        bad[0]["charged2"] = ""
        cards, info, _ = roles._cards(bad, self.data, registered=True)
        self.assertTrue(info[0]["excluded"])
        self.assertNotIn(0, cards)

    def test_bad_second_cp_candidate_keeps_primary(self):
        enemy = deepcopy(self.payload["enemy"])
        enemy[0]["cp"] = 1499
        one = dict(atk=0, hp=10, level=5, **{"def": 10})
        with patch.object(roles, "_opponent_builds", return_value=(2, [one, dict(one, level=51)], None)):
            cards, info, variants = roles._cards(enemy, self.data, registered=True)
        self.assertEqual(len(cards), 6)
        self.assertEqual(info[0]["sampled"], 1)
        self.assertTrue(info[0]["variant_excluded"])
        self.assertFalse(info[0].get("excluded"))
        self.assertEqual(variants, {})

    def test_cp_is_separate_and_only_completed_primary_counts(self):
        enemy = [dict(row, cp=1499) for row in self.payload["enemy"]]
        one = dict(atk=0, hp=10, level=5, **{"def": 10})
        def simulate(trials, *args, **kwargs):
            results = {}
            for key in trials:
                own, foe, policy, _ = key
                if min(foe) >= 12:
                    outcome = dynamic.LOSS if policy[1] == self.left[1]["id"] else dynamic.WIN
                    results[key] = dict(status="completed", outcome=outcome)
                elif own == (0, 1, 2) and policy[0] == "both":
                    results[key] = dict(status="completed", outcome=dynamic.WIN)
                else:
                    results[key] = dict(status="uncomputed", reason="timeout", role_trace={"count": 1})
            return results, len(results), 0, "digest", "revision"
        with patch.object(roles, "_opponent_builds", return_value=(2,[one,dict(one,atk=1)],None)), \
                patch.object(dynamic, "_native", side_effect=simulate):
            result = roles.compare("owner", dict(self.payload,enemy=enemy), self.master, self.data)
        info, rows = result["info"], result["rows"]
        self.assertEqual((info["primary"], info["requested"], info["limit"]), (6,189,192))
        self.assertEqual((info["tested"], info["trios"]), (2,1))
        self.assertEqual(info["primary_counts"]["completed"], 12)
        self.assertEqual(info["sensitivity_counts"]["completed"], 27)
        self.assertEqual(rows[1]["paired"]["common"], 6)
        self.assertEqual(rows[1]["paired"]["rescued"], 0)
        self.assertEqual(rows[1]["sensitivity"]["rescued"], 1)
        self.assertEqual(rows[2]["paired"]["common"], 0)
        self.assertFalse(any("practice" in c for c in rows[2]["cells"][:6]))

    def test_sensitivity_worker_failure_does_not_drop_primary(self):
        enemy = [dict(row, cp=1499) for row in self.payload["enemy"]]
        one = dict(atk=0, hp=10, level=5, **{"def": 10})
        def simulate(trials, *args, **kwargs):
            if any(max(key[1]) >= 12 for key in trials):
                raise OSError("synthetic failure")
            return ({k:dict(status="completed",outcome=dynamic.WIN) for k in trials},
                    len(trials),0,"digest","revision")
        with patch.object(roles, "_opponent_builds", return_value=(2,[one,dict(one,atk=1)],None)), \
                patch.object(dynamic, "_native", side_effect=simulate) as calls:
            result = roles.compare("owner", dict(self.payload,enemy=enemy), self.master, self.data)
        self.assertEqual([len(c.args[0]) for c in calls.call_args_list],[162,27])
        self.assertEqual(len({c.kwargs["deadline"] for c in calls.call_args_list}),1)
        self.assertEqual(result["info"]["completed"],162)
        self.assertTrue(all(r["paired"]["common"] == 6 and r["sensitivity"]["common"] == 0
                            for r in result["rows"]))

    def test_registered_cramorant_uses_cp_compatible_cards(self):
        species = dict(self.data["species"])
        forms = json.loads((FIX/"cramorant_snapshot.json").read_bytes())["pokemon"]
        species.update({p["speciesId"]:p for p in forms})
        data = dict(self.data, catalog=species, species=species)
        enemy = deepcopy(self.payload["enemy"])
        enemy[0] = dict(species="cramorant", fast="PECK", charged1="DIVE", charged2="FLY", cp=1500)
        with patch.object(engine, "game_data", return_value=(self.master, data["cpms"], species)):
            cards, info, variants = roles._cards(enemy, data, registered=True)
        self.assertEqual(info[0], dict(matches=137, sampled=2, cp_known=True, default=False))
        self.assertEqual([cards[0][k] for k in ("cp","atk","def","hp","level")], [1500,0,14,11,27])
        self.assertEqual(variants[0]["cp"], 1500)
        self.assertNotEqual(variants[0]["id"], cards[0]["id"])

    def test_canonical_roster_and_cp_lookup_keep_shadow_form(self):
        species = dict(self.data["species"])
        species["quagsire_shadow"] = dict(species["quagsire"], speciesId="quagsire_shadow")
        data = dict(self.data, catalog=species, species=species)
        enemy = deepcopy(self.payload["enemy"])
        enemy[0].update(species=" QUAGSIRE_SHADOW-shadow ", cp=1480)
        cards, info, _ = roles._cards(enemy, data, registered=True)
        self.assertEqual((cards[0]["species"], cards[0]["roster_clause_id"]), ("quagsire_shadow", "195"))
        self.assertEqual(info[0]["matches"], 153)
        self.assertEqual(enemy[0]["species"], " QUAGSIRE_SHADOW-shadow ")
        enemy[1] = dict(self.payload["enemy"][0], species=" QUAGSIRE ")
        with self.assertRaisesRegex(battle.BattleRequestError, "Duplicate roster"):
            roles._cards(enemy, data, registered=True)
        with self.assertRaisesRegex(battle.BattleRequestError, "Six slots"):
            roles._cards(enemy[:5], data, registered=True)

    def _synthetic_grid(self, simulate, **changes):
        # Keep the actual planner, admission, pairing and tallies. Replace only
        # expensive rating / CP enumeration and the worker result source.
        scores = dict.fromkeys(self.plans, 0)
        bounds = {roles.physical(p):dict.fromkeys(self.against,0) for p in self.plans}
        enemy = [dict(row, cp=1499) for row in self.payload["enemy"]]
        one = dict(atk=0, hp=10, level=5, **{"def": 10})
        with (patch.object(roles, "_matrix", return_value={}),
              patch.object(roles, "screen", return_value=(scores,scores,scores,bounds)),
              patch.object(roles, "_opponent_builds", return_value=(2,[one,dict(one,atk=1)],None)),
              patch.object(dynamic, "_native", side_effect=simulate) as calls):
            result = roles.compare("owner", dict(self.payload,enemy=enemy,**changes), self.master, self.data)
        return result, [call.args[0] for call in calls.call_args_list]

    def test_unique_budget_overlap_failure_and_invalid_sensitivity(self):
        trial = roles._trial
        def overlap(plan, against, mode, cards):
            # Deliberately reuse 22 primary keys per column. Each CP column
            # needs only five new trials, bringing the unique total to 192.
            if min(against)>=12 and mode=="both" and plan not in ((0,1,2),(0,2,1)):
                against = tuple(i-6 for i in against)
            return trial(plan,against,mode,cards)
        def worker(keys,*args,**kwargs):
            data = {k:dict(status="completed",outcome=dynamic.WIN) for k in keys}
            if max(keys[0][1]) < 12:
                return data,len(keys),0,"digest","rev"
            if fault=="error":
                raise OSError("CP only")
            if fault=="foreign_key":
                data[trial((0,1,2),(9,10,11),"both",self.cards)] = dict(status="uncomputed")
            return data,len(keys)-1,1,"other" if fault=="digest" else "digest","other" if fault=="revision" else "rev"
        for fault in ("error","digest","revision","foreign_key",None):
            with self.subTest(fault=fault), patch.object(roles,"_trial",side_effect=overlap):
                result, runs = self._synthetic_grid(worker)
                self.assertEqual(list(map(len,runs)),[162,30])
                self.assertTrue(set(runs[0]).isdisjoint(runs[1]))
                info = result["info"]
                self.assertEqual((info["cells"],info["duplicate_cells"],info["requested"]),(324,132,192))
                self.assertEqual((info["executed"],info["reused"]),(162,0) if fault else (191,1))
                self.assertEqual(info["primary_counts"]["completed"],162)
                self.assertEqual(info["sensitivity_counts"]["completed"],132 if fault else 162)
                self.assertTrue(all(row["paired"]["common"]==6 for row in result["rows"]))

    def test_control_only_lead_only_and_reduced_trial_limits(self):
        def worker(keys,*args,**kwargs):
            data = {k:(dict(status="completed",outcome=dynamic.WIN) if k[2][0]!="both" else
                       dict(status="uncomputed",reason="worker_timeout")) for k in keys}
            return data,len(keys),0,"digest","rev"
        result, runs = self._synthetic_grid(worker, observed=[],lead=0)
        info = result["info"]
        self.assertEqual(list(map(len,runs)),[162,27])
        self.assertTrue(set(runs[0]).isdisjoint(runs[1]))
        self.assertTrue(all(q[0]==0 for q in result["cases"]))
        self.assertEqual((info["consistent"],info["tested"],info["trios"]),(6,0,0))
        self.assertEqual(info["primary_counts"]["completed"],info["control_counts"]["completed"])
        self.assertEqual(info["control_counts"]["completed"],18)
        self.assertEqual(info["sensitivity_skipped"],5)
        result, runs = self._synthetic_grid(worker, side="enemy")
        self.assertEqual(list(map(len,runs)),[162])
        with patch.object(dynamic,"MAX_TRIALS",150):
            result, runs = self._synthetic_grid(worker)
            self.assertEqual(list(map(len,runs)),[135])
            self.assertEqual(result["info"]["primary_skipped"],1)
        with patch.object(dynamic,"MAX_TRIALS",26):
            result, runs = self._synthetic_grid(worker)
            self.assertEqual((result["reason"],runs),("trial_limit",[]))

    def test_duplicate_cut_cells_are_not_extra_worker_trials(self):
        trial = roles._trial
        def alias(plan,against,mode,cards):
            return trial(plan,tuple(i-6 if i>=12 else i for i in against),mode,cards)
        def worker(keys,*args,**kwargs):
            return dict.fromkeys(keys,dict(status="uncomputed",reason="time_budget")),0,0,"digest","rev"
        with patch.object(roles,"_trial",side_effect=alias):
            result,runs = self._synthetic_grid(worker)
        info = result["info"]
        self.assertEqual(list(map(len,runs)),[162])
        self.assertEqual((info["cells"],info["duplicate_cells"],info["cut"]),(324,162,162))
        self.assertEqual((info["primary_counts"]["cut"],info["sensitivity_counts"]["cut"]),(162,162))
        self.assertEqual(info["practice_ttl"],0)

    def test_many_openings_scope_capacity_expiry_and_process_restart(self):
        with patch.object(roles, "_OPENINGS", {}), patch.object(roles, "_MAX_PER_SCOPE", 6):
            digest = roles.sha256(battle.quick_gamemaster_bytes(self.master)).hexdigest()
            revision = dynamic.engine_revision()
            def issue(scope):
                cells = [{} for _ in range(192)]
                roles._pin(scope, [(cell,(0,1,2),(9,10,11),(0,2,1)) for cell in cells],
                           self.cards, digest, revision)
                return cells[0].get("practice")
            first = issue("a")
            for _ in range(5):
                self.assertIsNotNone(issue("a"))
            self.assertIsNone(issue("a"))
            self.assertIsNotNone(issue("b"))
            self.assertEqual(len(roles._OPENINGS), 7)
            self.assertTrue(roles.resolve("a", first, self.master))
            with self.assertRaises(battle.BattleRequestError):
                roles.resolve("b", first, self.master)
            with patch.object(dynamic, "engine_revision", return_value="changed"):
                with self.assertRaises(battle.BattleRequestError):
                    roles.resolve("a", first, self.master)
            with patch.object(roles.time, "monotonic", return_value=time.monotonic()+601):
                self.assertIsNotNone(issue("b"))
                self.assertEqual(len(roles._OPENINGS), 1)
                with self.assertRaises(battle.BattleRequestError):
                    roles.resolve("a", first, self.master)
            fresh = issue("a")
            roles._OPENINGS.clear()
            with self.assertRaises(battle.BattleRequestError):
                roles.resolve("a", fresh, self.master)

    def test_exhaustive_reference(self):
        start = time.monotonic()
        matrix = roles._matrix(list(self.left.values()), list(self.right.values()), self.master, start+12)
        scores, zero, cover, _ = roles.screen(self.plans, self.against, self.left, self.right, matrix)
        selected = roles.shortlist(self.plans, (0, 1, 2), scores, zero, cover)
        # Retain a deliberately weak static probe in addition to all direct alternatives.
        bottom = min(self.plans, key=scores.get)
        self.assertEqual(min(scores[p] for p in selected), scores[bottom])
        self.assertEqual(len(selected), 24)
        self.assertEqual(len({frozenset(p) for p in selected}), 19)
        self.assertEqual(len({frozenset(p) for p in list(selected)[5:]}), len(selected)-5)
        self.assertEqual(len({frozenset(p) for p, reason in selected.items() if reason == "probe"}), 2)
        grid = [(p, (3, 4, 5)) for p in self.plans]
        small = [(p, q) for p in permutations((0, 1, 2)) for q in self.against if set(q) == {3, 4, 5}]
        keys_all = [roles._trial(p, tuple(i+6 for i in q), "both", self.cards) for p, q in grid+small]
        trials = list(dict.fromkeys(keys_all))
        results, executed, *_ = dynamic._native(trials, self.cards, self.master)
        self.assertEqual(executed, 132)
        for label, pairs, keys in (("all", grid, keys_all[:120]), ("small", small, keys_all[120:])):
            wins = [(p, q) for (p, q), key in zip(pairs, keys) if results[key].get("outcome") == dynamic.WIN]
            retained = [(p, q) for p, q in wins if p in selected]
            stats = dynamic.tally([results[k] for k in keys])
            print(label, stats, "retained", len(retained), "missed", len(wins)-len(retained),
                  "elapsed_ms", round((time.monotonic()-start)*1000))
            self.assertEqual(stats["other_uncomputed"], 0)
            if label == "small":
                self.assertGreater(stats["completed"], 0)
                self.assertTrue(all(p in selected for p, q in pairs))
            else:
                self.assertTrue(retained)
                losses = [p for (p, q), key in zip(pairs, keys) if results[key].get("outcome") == dynamic.LOSS]
                # A fixed subproblem where static top-k misses the only Native win.
                weak = (5, 1, 2)
                better = [(2, 1, 0), (1, 0, 3), (1, 3, 0)]
                self.assertIn((weak, (3, 4, 5)), retained)
                self.assertTrue(all(p in losses and scores[p] > scores[weak] for p in better))
                # Staged baseline captured on this exact grid: 14 of 58 in 20 plans.
                self.assertEqual(stats["completed"], 120)
                self.assertEqual(len(wins), 58)
                first_twenty = sum(p in list(selected)[:20] for p, q in wins)
                self.assertEqual((first_twenty, len(retained)), (15, 16))
                print("previous 14/58 in 20, current first 20", first_twenty, "in 24", len(retained))
                print("static reversal", [(p, scores[p]) for p in [weak, *better]])


class PinnedSingleCharge(unittest.TestCase):
    def test_mirror_coat_survives_native_and_role_swap(self):
        # Use only an already available snapshot. No downloads or external services.
        from pvpoke_data_snapshot import FILES
        from hashlib import sha256
        pinned = os.environ.get("TASK86_APPROVED_DATA_DIR")
        if pinned:
            self.enterContext(patch.object(engine, "DATA", Path(pinned)))
        for name, (_, digest) in FILES.items():
            path = engine.DATA / name
            if not path.is_file() or sha256(path.read_bytes()).hexdigest() != digest:
                if pinned:
                    self.fail(f"Incorrect approved data: {name}")
                self.skipTest("Local pinned data unavailable")
        gm, cpms, species = engine.game_data()
        rows = json.loads((FIX/"strategy_rows.json").read_bytes())[:6]
        rows[0] = dict(species="pyukumuku", fast="COUNTER", charged1="MIRROR_COAT", charged2="")
        members = [{k: r[k] for k in roles.MOVE_KEYS} for r in rows]
        data = dict(catalog=species, engine=engine, cpms=cpms, species=species)
        cards, _, _ = roles._cards(members, data, registered=False)
        self.assertEqual((cards[0]["charged1"], cards[0]["charged2"]), ("MIRROR_COAT", ""))
        plans = [(1, 0, 2), (1, 2, 0)]
        trials = [roles._trial(p, (3, 4, 5), "both", cards) for p in plans]
        results, count, *_ = dynamic._native(trials, cards, gm)
        self.assertEqual(count, 2)
        self.assertEqual(trials[0][0], trials[1][0])
        for row in results.values():
            self.assertIn(row.get("reason"), (None, "timeout"))
            self.assertTrue(row["role_trace"]["divergence"])
