"""One native invocation must source every condition and outcome in a pair."""
import json
import os
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pvpoke_batch_v2 as engine
from pvpoke_mega import load_cpms
from pvpoke_party_backend import PartyBuilder
from pvpoke_party_dynamic import evaluate_policy_pair, MAX_TRIALS


class NativePolicyTests(unittest.TestCase):
    def test_rejects_budget_and_invalid_policy_before_worker(self):
        roster = tuple("abc"), tuple("def")
        cards = {key: {} for key in "abcdef"}
        options = dict(left="standard", right="hold", foe_policy="standard")
        big = {str(i): roster for i in range(MAX_TRIALS // 2 + 1)}
        wide = {str(i): (tuple(f"a{i}-{n}" for n in range(3)), roster[1])
                for i in range(22)}
        wide_cards = {k: {} for pair in wide.values() for team in pair for k in team}
        with patch("pvpoke_party_dynamic._native") as native:
            for plan, payload, config in (
                (big, cards, options),
                (wide, wide_cards, options),
                ({"a": roster}, cards, {**options, "right": "standard"}),
                ({"a": roster, "b": roster}, cards, options),
            ):
                with self.assertRaises(ValueError):
                    evaluate_policy_pair(plan, payload, {}, **config)
            native.assert_not_called()

    @unittest.skipUnless(os.environ.get("TASK54_APPROVED_DATA_DIR"), "opt-in pinned GameMaster")
    def test_real_worker_same_conditions_and_cached_repeat(self):
        pin = Path(os.environ["TASK54_APPROVED_DATA_DIR"])
        digests = {
            "gamemaster.json": "51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776",
            "Pokemon.js": "a3646035edfe30e8136e8121ed3981aec2bcf094dca582354234b79eca34321e",
        }
        for name, digest in digests.items():
            self.assertEqual(sha256((pin / name).read_bytes()).hexdigest(), digest)
        master = json.loads((pin / "gamemaster.json").read_bytes())
        species = {row["speciesId"]: row for row in master["pokemon"]}
        catalog = {sid: {"fastMoves": row["fastMoves"],
                         "chargedMoves": engine.charged_move_pool(row)}
                   for sid, row in species.items()}
        cpms = load_cpms(str(pin / "Pokemon.js"))

        def card(s, f, m, n, lv):
            return dict(species=s, fast=f, charged1=m, charged2=n,
                        atk=0, hp=15, level_override=lv, **{"def": 15})

        own = [card("quagsire", "MUD_SHOT", "AQUA_TAIL", "STONE_EDGE", 28.5),
               card("skarmory", "STEEL_WING", "SKY_ATTACK", "BRAVE_BIRD", 27),
               card("wigglytuff", "CHARM", "ICY_WIND", "SWIFT", 29.5)]
        foe = [card("fearow", "PECK", "DRILL_PECK", "DRILL_RUN", 28),
               card("clodsire", "POISON_STING", "STONE_EDGE", "EARTHQUAKE", 30),
               card("azumarill", "BUBBLE", "ICE_BEAM", "PLAY_ROUGH", 45.5)]
        rows = (PartyBuilder._normalize(own, catalog, species, cpms, engine, "own") +
                PartyBuilder._normalize(foe, catalog, species, cpms, engine, "opponent"))
        cards = dict(zip("abcdef", rows))
        cards["x"] = dict(cards["a"], charged2=None)
        scenarios = {"fixed": (tuple("abc"), tuple("def")),
                     "unsupported": (tuple("xbc"), tuple("def"))}
        opts = dict(left="standard", right="hold", foe_policy="standard")
        with TemporaryDirectory() as folder:
            report = evaluate_policy_pair(scenarios, cards, master, **opts,
                                          cache=PartyBuilder(Path(folder)))
            self.assertEqual(report["completed_pairs"], 1, report)
            self.assertEqual(report["requested_pairs"], 2)
            self.assertEqual(report["excluded_cases"], {"unsupported": "unsupported"})
            self.assertEqual(len(report["paired_outcomes"]["fixed"]), 2)
            with patch("pvpoke_party_dynamic._run_stage", side_effect=AssertionError("cache miss")):
                again = evaluate_policy_pair(scenarios, cards, master, **opts,
                                             cache=PartyBuilder(Path(folder)))
                self.assertEqual(again, report)
                cancelled = evaluate_policy_pair(scenarios, cards, master, **opts,
                                                 cancelled=lambda: True)
            self.assertEqual(cancelled["completed_pairs"], 0)
            self.assertEqual(cancelled["excluded_cases"],
                             {"fixed": "uncomputed", "unsupported": "unsupported"})
