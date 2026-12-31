"""Isolated synthetic checks. The selection controls measure wiring, not ranking quality."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import pvpoke_role_shadow as model
from pvpoke_battle_service import BattleService
from pvpoke_direct_backend import DirectMatrixClient
from pvpoke_party_core import ALL_SHIELDS
from role_case import setUpModule
from test_shadow_gate import CARDS, MASTER, SAMPLE

A = CARDS[0]
B = dict(A, id="variant", atk=15, hp=0, cp=1492, **{"def": 0})


def compare(worker, slots, orders):
    own = [A, B, *CARDS[1:]]
    high = {CARDS[i]["species"] for i in slots}
    matrix = {(p["id"], q["id"], s): 900 if p["species"] in high else 300
              for p in own for q in CARDS for s in ALL_SHIELDS}
    sealed, _ = model.selection_matrix(worker, own, CARDS, fixture=matrix)
    return model.reselect(worker, [A, B], CARDS[1:], CARDS, sealed, orders, seed=73)


class FourChecks(TestCase):
    def test_unsupported_among_judged(self):
        with TemporaryDirectory() as root, closing(DirectMatrixClient(
                gamemaster=MASTER, log_dir=Path(root))) as client:
            service = BattleService(client)
            group = {k: model.role(service, v, CARDS[3], max_spend=1)
                     for k, v in zip("AUB", [A, dict(A, charged3="unsupported"), B])}
        scores = {"A": 2, "U": 3, "B": 1}
        u = group["U"]
        self.assertEqual((u["status"], u["reason"]), ("unknown", "unsupported"))
        self.assertFalse({"rating", "terminal", "spent", "source"} & u.keys())
        result = model.screen(scores, [group], 1, 7)
        self.assertEqual(result["by_candidate"], {"A": "missed", "U": "unknown", "B": "met"})
        self.assertEqual(result["unknown_reasons"], {"U": [{"role": 0, "reason": "unsupported"}]})
        self.assertEqual(result["selected"], {"B": "required"})
        self.assertEqual(result["omitted_unknown"], ["U"])
        self.assertEqual(model.requirements({"U": 1}, [{"U": u}])["status"], "unknown")
        short = model.role(None, dict(A, charged2=""), CARDS[3], max_spend=1)
        self.assertEqual(model.requirements(scores, [dict(group, U=short)])["by_candidate"]["U"], "unknown")
        source = group["B"]["source"]
        versions = dict(source["versions"], engine="c"*64)
        other = dict(source, versions=versions, calculation_version=model._json_hash(
            [versions["engine"], versions["game_data"]]))
        with self.assertRaisesRegex(ValueError, "mixed role provenance"):
            model.requirements(scores, [dict(group, B=dict(group["B"], source=other))])
        for bad in [dict(u, status="met"), dict(u, reason=""), dict(u, rating=0),
                    dict(u, source={}), dict(group["B"], source={}),
                    {k:v for k,v in group["B"].items() if k!="source"}]:
            with self.assertRaises(ValueError):
                model.requirements({"X": 1}, [{"X": bad}])

    def test_cutoff_is_not_zero(self):
        with model.Trials(MASTER) as w:
            run = w.run
            def bounded(specs, **kwargs):
                return run([dict(specs[0], maxDecisions=1), *specs[1:]], **kwargs)
            with patch.object(w, "run", side_effect=bounded):
                for n, label in [(1, "uncomputed"), (2, "partial")]:
                    with self.subTest(n=n):
                        r = compare(w, (1,2,3), [(3,4,5),(2,0,3)][:n])
                        self.assertEqual(r["observed"], [False, False])
                        for cells in r["conditions"].values():
                            self.assertEqual((cells[0]["kind"], cells[0]["score"]), ("search_cutoff", None))
                        for c in r["contrasts"].values():
                            self.assertEqual((c["matched"], c["n"], c["status"]), (n-1, n, label))
                            self.assertEqual(c["win_delta"], [-1,1])
                        self.assertEqual(r["contribution"], label)
                        self.assertEqual(r["status"], label)
                        self.assertEqual(r["selection_presence"], "unobserved")
            complete = compare(w, (1,2,3), [(2,0,3)])
            self.assertEqual(complete["ab"]["win_delta"], [0,0])
            self.assertEqual(complete["contribution"], "unobserved")

    def test_both_plans_crossed(self):
        # Equal fixture scores induce a lead tie broken by ID. Both plans use slot 0.
        with model.Trials(MASTER) as w:
            for i,j,enemy,scores,deltas in [
                    (1,4,(2,3,4), [-1,0,1,-1], [-1,0,0,-1,0]),
                    (2,4,(1,2,4), [1,-1,1,1], [0,-1,1,0,0])]:
                with self.subTest(enemy=enemy):
                    r = compare(w, (0,i,j), [enemy])
                    self.assertTrue(r["matrix_source"]["fixture"])
                    self.assertEqual(r["observed"], [True, True])
                    self.assertEqual(r["plans"], [[CARDS[k]["species"] for k in plan]
                                                  for plan in [(0,i,j),(i,0,j)]])
                    cells = [r["conditions"][x][0] for x in ("AA","AB","BA","BB")]
                    self.assertEqual([c["score"] for c in cells], scores)
                    self.assertEqual(len({c["rng"] for c in cells}), 1)
                    keys = ("build_at_A","build_at_B","replan_A","replan_B","total")
                    for key, d in zip(keys, deltas, strict=True):
                        c = r["contrasts"][key]
                        self.assertEqual((c["status"], c["matched"]), ("complete", 1))
                        self.assertEqual(c["win_delta"], [d,d])
                        self.assertEqual(c["marginal_delta"], [d,d])

    def test_interrupt_at_second_batch_head(self):
        read = Path.read_bytes
        calls = 0
        def fault(path):
            nonlocal calls
            if path == MASTER:
                calls += 1
                if calls == 3:  # before and after batch 1, then before batch 2
                    raise KeyboardInterrupt
            return read(path)
        with model.Trials(MASTER) as w, patch.object(Path, "read_bytes", fault):
            try:
                rows = w.run([SAMPLE]*33)
            except KeyboardInterrupt:
                self.fail("batch-head interrupt escaped without returning committed prefix")
            self.assertEqual((calls, len(rows)), (3, 33))
            self.assertTrue(all(r["kind"] == "ko" for r in rows[:32]))
            self.assertEqual(rows[32], dict(kind="cancelled", score=None))
            self.assertTrue(w.stopped)
            self.assertIsNotNone(w.worker.poll())
            self.assertEqual(model.paired(rows, rows)["status"], "aborted")
