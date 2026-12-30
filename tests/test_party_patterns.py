"""Synthetic public-six and optional pinned Native contrast regressions."""
import json
import os
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch

import pvpoke_party_core as core
from pvpoke_party_selection_practice import review_after_choice, recommendation_preview


class PublicSix(TestCase):
    ours, rivals = tuple("abcdef"), tuple("uvwxyz")
    matrix = {(a, b, s): 300 + i * 60 + j * 10 for i, a in enumerate("abcdef")
              for j, b in enumerate("uvwxyz") for s in core.ALL_SHIELDS}

    def test_ranking_inputs_do_not_depend_on_our_submitted_three(self):
        a, b = (review_after_choice(p, self.ours, self.rivals, self.matrix)
                for p in (tuple("abc"), tuple("fed")))
        self.assertEqual(a["opponent_estimates"], b["opponent_estimates"])
        self.assertNotEqual(a["opponent_patterns"], b["opponent_patterns"])
        rows = a["opponent_estimates"]
        self.assertEqual(len(rows), 60)
        self.assertEqual(len({tuple(sorted(r["selection"])) for r in rows}), 20)
        self.assertEqual(len({tuple(r["selection"]) for r in a["opponent_patterns"]}), 120)
        first = next(r for r in rows if r["selection"] == list("vuw"))
        self.assertEqual((first["lead"], first["coverage"], first["score"]), (40, 50, 45))
        self.assertEqual((first["strongest"], first["weakest"], first["covered"]), ("a", "f", 4))

    def test_partial_data_and_species_clause(self):
        matrix = dict(self.matrix)
        del matrix["f", "u", (1, 1)]
        rows = review_after_choice(tuple("abc"), self.ours, self.rivals, matrix,
                                   opponent_clause={b: b if b != "y" else "x" for b in self.rivals})
        for r in rows["opponent_estimates"]:
            self.assertEqual("u" in r["selection"], r["score"] is None)
            self.assertFalse({"x", "y"} <= set(r["selection"]))

    def test_existing_recommendations_and_cell_count(self):
        cells = []
        expected = core.choose_three(self.ours, self.rivals, self.matrix)
        with patch.object(core, "static_bounds", wraps=core.static_bounds) as bounds:
            result = core.choose_three(self.ours, self.rivals, self.matrix, comparison_rows=cells)
            preview = recommendation_preview(cells, self.ours, self.matrix)
            self.assertEqual(bounds.call_count, 3600)
        self.assertEqual(expected, result)
        self.assertEqual(preview["selected"]["selection"], expected["recommendations"][0]["selection"])
        self.assertEqual(len(preview["opponent_patterns"]), 120)
        self.assertEqual(min(r["own_relative_floor"] for r in preview["opponent_patterns"]),
                         expected["recommendations"][0]["worst"])


@skipUnless(os.environ.get("TASK34_APPROVED_DATA_DIR"), "local pinned assets required")
class PairedTactics(TestCase):
    @patch.dict(os.environ, PVP_ENGINE="direct")
    def test_four_verified_or_absent_and_no_private_output(self):
        import pvpoke_party_opponent_contrast as contrast
        import pvpoke_batch_v2 as engine
        from pvpoke_mega import load_cpms
        folder = Path(os.environ["TASK34_APPROVED_DATA_DIR"]).resolve()
        gm = json.loads((folder / "gamemaster.json").read_bytes())
        catalog = {p["speciesId"]: {"fastMoves": p["fastMoves"], "chargedMoves": engine.charged_move_pool(p)}
                   for p in gm["pokemon"]}
        raw = json.loads(Path("tests/fixtures/strategy_rows.json").read_bytes())
        cards = [{**{k: v for k, v in r.items() if k not in ("level", "cp")}, "level_override": r["level"]}
                 for r in raw]
        cards[0].update(charged1="DRAIN_PUNCH", charged2="AQUA_TAIL")
        data = dict(contrast="selected", mode=contrast.TACTICS, ruleset_id="cp1500-lv50-v1",
                    quick_three=True, own_members=[cards[i] for i in (4, 5, 2)],
                    opponent_members=[cards[i] for i in (0, 3, 1)])
        with self.assertRaises(contrast.battle.BattleRequestError):
            contrast.validate(dict(data, seed=9))
        with patch.object(engine, "DATA", folder):
            result = contrast.request(data, game_master=gm, catalog=catalog,
                                      cpms=load_cpms(str(folder/"Pokemon.js")), engine=engine)
        self.assertEqual(result["status"], "comparison_set")
        rows = result["rows"]
        self.assertEqual(tuple(r["kind"] for r in rows), contrast.KINDS)
        self.assertTrue(all(r["status"] == "verified_comparison" for r in rows))
        self.assertEqual(len({r["original"] for r in rows}), 1)
        self.assertEqual((rows[1]["normal_move"], rows[1]["other_move"], rows[1]["cheaper"]),
                         ("DRAIN_PUNCH", "AQUA_TAIL", True))
        for field in ["seed", "opponent_team", "opponent_energy", "hp", "privateReplay", "probability"]:
            self.assertNotIn('"'+field+'":', json.dumps(result))
        sessions = contrast.battle.BattleSessions()
        def launch(payload):
            return contrast.start(sessions, "synthetic", payload, folder / "gamemaster.json",
                                  get_party=None, catalog=catalog, cpms=load_cpms(str(folder/"Pokemon.js")),
                                  species={p["speciesId"]: p for p in gm["pokemon"]}, engine=engine)

        quick = {k:data[k] for k in ("own_members", "opponent_members", "quick_three")}
        with patch.object(engine, "DATA", folder), patch.dict(os.environ, PVP_TACTICAL_B05_ENABLED="1",
                PVP_TACTICAL_TRIAL_ENABLED="1", PVP_TACTICAL_FIXED_LESSONS_ENABLED="1"):
            for row in rows:
                selector = dict(condition_key=result["condition_key"], binding=result["binding"],
                                **{k:row[k] for k in ("kind","turn","decisions_before")})
                packet = dict(quick, pattern_lesson=selector)
                with self.subTest(kind=row["kind"]):
                    opened = launch(packet)
                    identity = {"battle_id":opened["battle_id"]}
                    try:
                        self.assertEqual(opened["exercise_id"], row["kind"])
                        self.assertEqual(opened["tactical_source"], "selection_pattern")
                        view = opened["observation"]
                        self.assertGreaterEqual(view["turn"], row["turn"])
                        recent = [e for e in view["recent_events"] if e["turn"] == row["turn"]]
                        if row["kind"] == "charge":
                            self.assertTrue(any(e.get("move_id") == row["other_move"] for e in recent))
                        if row["kind"] == "save_shield":
                            self.assertTrue(any(e["kind"]=="charged" and not e["shielded"] for e in recent))
                        if row["kind"] == "catch":
                            self.assertEqual(view["opponent"]["active_species"], row["entry"])
                        after = sessions.operate("synthetic","step",dict(identity, revision=opened["revision"],
                                                 action=view["legal_actions"][0]))
                        self.assertGreater(after["revision"], opened["revision"])
                    finally:
                        sessions.operate("synthetic","close",identity)
            for invalid in [dict(packet,seed=1), dict(packet,own_members=quick["own_members"][::-1]),
                            dict(packet,pattern_lesson=dict(selector, binding="a"*64)),
                            dict(packet,pattern_lesson=dict(selector, turn=selector["turn"]+1))]:
                with self.assertRaises(contrast.battle.BattleRequestError):
                    launch(invalid)
            with patch.dict(os.environ, PVP_TACTICAL_B05_ENABLED="0"):
                with self.assertRaises(contrast.battle.BattleRequestError):
                    launch(packet)


        # A legal fast alternative first appears after the old 145-prefix cutoff.
        late = dict(data, opponent_members=[cards[i] for i in (2, 1, 4)])
        with patch.object(engine, "DATA", folder):
            reply = contrast.request(late, game_master=gm, catalog=catalog,
                                     cpms=load_cpms(str(folder/"Pokemon.js")), engine=engine)
        farm = reply["rows"][3]
        self.assertEqual((farm["status"], farm["decisions_before"], farm["turn"]),
                         ("verified_comparison", 168, 161))
        self.assertNotEqual(reply["condition_key"], result["condition_key"])


class TacticsIdentity(TestCase):
    def test_nested_mapping_order_only_is_canonical(self):
        from pvpoke_party_opponent_contrast import _canonical, tactics_revision
        a, b = {"species": "a", "moves": ["x", "y"]}, {"species": "b"}
        self.assertEqual(_canonical([a, b]), _canonical([dict(reversed(list(a.items()))), b]))
        self.assertNotEqual(_canonical([a, b]), _canonical([b, a]))
        self.assertNotEqual(_canonical([a]), _canonical([dict(a, moves=["y", "x"])]))
        self.assertIsNone(tactics_revision(None))
        self.assertNotEqual(tactics_revision("one"), tactics_revision("two"))
