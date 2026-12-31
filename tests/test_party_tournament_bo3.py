"""BO3 transition counts against the owner-scoped tournament registry."""
from copy import deepcopy
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry
from test_tournament_registry import CAT, SLOTS, SPECIES


DEFAULT_PICKS = (0, 1, 2)
TRANSITIONS = {"same", "lead", "same_set", "swap1", "swap2", "swap3", "unknown"}


class TournamentBo3Tests(TestCase):
    def setUp(self):
        path = Path(self.enterContext(TemporaryDirectory()))
        self.registry = TournamentRegistry(path, lambda: CAT)
        self.owner = server_actor(private_root_key=True)
        self.other = server_actor(verified_subject="other-owner", authorized_admin_subject="other-owner")
        self.event = self.call("save-event", name="合成大会")["event"]["event_id"]
        self.roster = self.make_roster()

    def call(self, operation, *, actor=None, **args):
        result = self.registry.request(actor or self.owner, dict(operation=operation, **args))
        self.assertFalse(result.get("errors"), result)
        return result

    def make_roster(self, *, actor=None, slots=SLOTS, **args):
        return self.call("save-roster", actor=actor, name="合成相手", slots=slots, **args)

    def add_game(self, number, outcome, *, series=None, own=DEFAULT_PICKS, enemy=DEFAULT_PICKS,
                 roster=None, event=None, actor=None):
        roster = self.roster if roster is None else roster
        recorded = self.call("save-game", actor=actor, roster_id=roster["roster_id"],
                             event_id=event, series_id=series, game=number, outcome=outcome,
                             lead=enemy[0], bench=list(enemy[1:]))
        record = next(row for row in self.call("list-records", actor=actor)["records"]
                      if row["series_id"] == recorded["series_id"] and row["game"] == number)
        ref = record["ref"]
        if own is not None:
            ref = self.call("correct-match-review", actor=actor, ref=ref, lead=enemy[0],
                            bench=list(enemy[1:]), outcome=outcome, own=[SLOTS[i] for i in own])["ref"]
        return recorded["series_id"], ref

    def add_set(self, outcomes, *, own_g2=DEFAULT_PICKS, enemy_g2=DEFAULT_PICKS, own_g3=DEFAULT_PICKS):
        series, first = self.add_game(1, outcomes[0])
        _, second = self.add_game(2, outcomes[1], series=series, own=own_g2, enemy=enemy_g2)
        if len(outcomes) == 2:
            return [first, second]
        _, third = self.add_game(3, outcomes[2], series=series, own=own_g3)
        return [first, second, third]

    def report(self, refs, *, actor=None):
        return self.call("bo3-report", actor=actor, refs=refs)

    def assert_counts(self, result, k, n, r):
        self.assertEqual({key: result[key] for key in ("k", "n", "r", "u")},
                         dict(k=k, n=n, r=r, u=r - n))
        if n:
            self.assertAlmostEqual(result["rate"], k / n)
        else:
            for key in ("rate", "low", "high"):
                self.assertIsNone(result[key])

    def test_g2_exclusive_changes_and_hand_calculated_counterexamples(self):
        refs = []
        for own, enemy, outcomes in (
            (DEFAULT_PICKS, (3, 4, 5), ("win", "win")),
            ((0, 2, 1), (1, 0, 2), ("win", "loss", "loss")),
            ((1, 0, 2), DEFAULT_PICKS, ("win", "loss", "win")),
            ((0, 1, 3), DEFAULT_PICKS, ("win", "loss", "win")),
            ((0, 3, 4), DEFAULT_PICKS, ("win", "win")),
            ((3, 4, 5), DEFAULT_PICKS, ("win", "loss")),
            (None, DEFAULT_PICKS, ("win", "win")),
        ):
            refs.extend(self.add_set(outcomes, own_g2=own, enemy_g2=enemy))

        result = self.report(refs)
        g2 = result["g2"]
        self.assertEqual(len(result["sets"]), 7)
        self.assertEqual(set(g2["winner"]["rows"]), TRANSITIONS)
        self.assertEqual(set(g2["loser"]["rows"]), TRANSITIONS)
        winner, loser = g2["winner"], g2["loser"]
        self.assertEqual({kind: row["count"] for kind, row in winner["rows"].items()},
                         dict(same_set=0, same=2, lead=1, swap1=1, swap2=1, swap3=1, unknown=1))
        self.assertEqual({kind: row["count"] for kind, row in loser["rows"].items()},
                         dict(same_set=0, same=5, lead=1, swap1=0, swap2=0, swap3=1, unknown=0))
        self.assert_counts(winner["rows"]["same"]["frequency"], 2, 6, 7)
        self.assert_counts(loser["rows"]["same"]["frequency"], 5, 7, 7)
        self.assert_counts(winner["overall"]["win"], 3, 7, 7)
        self.assert_counts(loser["overall"]["win"], 4, 7, 7)
        self.assert_counts(winner["overall"]["final"], 5, 6, 7)
        self.assert_counts(loser["overall"]["final"], 1, 6, 7)
        self.assert_counts(winner["rows"]["lead"]["win"], 0, 1, 1)
        self.assert_counts(winner["rows"]["lead"]["final"], 1, 1, 1)
        self.assert_counts(winner["rows"]["swap3"]["final"], 0, 0, 1)
        self.assert_counts(winner["rows"]["unknown"]["win"], 1, 1, 1)
        self.assert_counts(loser["rows"]["swap2"]["win"], 0, 0, 0)
        pairs = {tuple(pair["changes"]): pair for pair in g2["pairs"]}
        self.assertEqual(sum(pair["winner"]["count"] for pair in pairs.values()), 7)
        self.assert_counts(pairs[("same", "swap3")]["winner"]["frequency"], 1, 7, 7)
        self.assert_counts(pairs[("same", "swap3")]["winner"]["win"], 1, 1, 1)
        self.assert_counts(pairs[("same", "swap3")]["loser"]["win"], 0, 1, 1)
        balanced = winner["rows"]["same"]["win"]
        self.assert_counts(balanced, 1, 2, 2)
        # Wilson 95% at p=1/2, n=2 reduces to 1/2 ± z/(2√(n+z²)).
        margin = 1.96 / (2 * (2 + 1.96**2)**0.5)
        self.assertAlmostEqual(balanced["low"], 0.5 - margin, places=4)
        self.assertAlmostEqual(balanced["high"], 0.5 + margin, places=4)

    def test_g3_return_and_outcomes_are_from_g1_winner_and_loser(self):
        refs = self.add_set(("loss", "win", "win"), own_g2=(3, 4, 5),
                            enemy_g2=(0, 1, 3), own_g3=(2, 1, 0))
        refs.extend(self.add_set(("win", "win")))
        result = self.report(refs)
        reversed_set = next(series for series in result["sets"] if series["g1"] == "enemy")
        self.assertEqual([game["outcome"] for game in reversed_set["games"]], ["loss", "win", "win"])
        self.assertEqual(reversed_set["games"][2]["own"]["lead"], SPECIES[2])
        self.assertEqual(set(reversed_set["games"][2]["own"]["picks"]), set(SPECIES[:3]))
        self.assert_counts(result["g2"]["winner"]["rows"]["swap1"]["win"], 0, 1, 1)
        self.assert_counts(result["g2"]["loser"]["rows"]["swap3"]["win"], 1, 1, 1)
        for side, wins in (("winner", 0), ("loser", 1)):
            g3 = result["g3"][side]
            self.assertEqual(set(g3["rows"]), TRANSITIONS | {"return"})
            self.assertEqual(g3["rows"]["return"]["count"], 1)
            self.assert_counts(g3["overall"]["final"], wins, 1, 1)
            self.assert_counts(g3["rows"]["return"]["win"], wins, 1, 1)

    def test_only_selected_refs_enter_analysis_even_if_siblings_exist(self):
        first, second, third = self.add_set(("win", "loss", "win"))
        for selection in ([second, first], [first, third], [second]):
            with self.subTest(selection=len(selection)):
                result = self.report(selection)
                self.assertEqual(result["sets"], [])
                self.assertEqual(result["excluded"], {"partial": 1})
                self.assert_counts(result["g2"]["winner"]["overall"]["win"], 0, 0, 0)

        result = self.report([third, first, second])
        self.assertEqual([[game["ref"] for game in series["games"]] for series in result["sets"]],
                         [[first, second, third]])
        self.assert_counts(result["g2"]["winner"]["overall"]["win"], 0, 1, 1)
        self.assert_counts(result["g3"]["winner"]["overall"]["win"], 1, 1, 1)

    def test_unconfirmed_g1_and_nondecisive_g2_are_accounted_for(self):
        refs = self.add_set(("draw", "win"))
        refs.extend(self.add_set((None, "win")))
        refs.extend(self.add_set(("loss", "draw")))
        refs.extend(self.add_set(("win", None)))
        _, first = self.add_game(1, "loss")
        refs.append(first)
        result = self.report(refs)
        self.assertEqual(len(result["sets"]), 3)
        self.assertEqual(sum(result["excluded"].values()), 2)
        self.assertEqual(result["g2"]["draws"], 1)
        self.assertEqual(sorted(len(series["games"]) for series in result["sets"]), [1, 2, 2])
        for side in ("winner", "loser"):
            self.assert_counts(result["g2"][side]["overall"]["win"], 0, 0, 2)
            self.assertEqual(result["g2"][side]["overall"]["win"]["draws"], 1)
            self.assert_counts(result["g2"][side]["overall"]["final"], 0, 0, 3)
            self.assert_counts(result["g3"][side]["overall"]["win"], 0, 0, 0)

    def test_draw_in_g3_keeps_observed_g2_and_does_not_invent_final_result(self):
        refs = self.add_set(("win", "loss", "draw"))
        result = self.report(refs)
        self.assertEqual([game["outcome"] for game in result["sets"][0]["games"]], ["win", "loss", "draw"])
        self.assertEqual(result["g3"]["draws"], 1)
        self.assert_counts(result["g2"]["winner"]["overall"]["win"], 0, 1, 1)
        self.assert_counts(result["g2"]["loser"]["overall"]["win"], 1, 1, 1)
        for side in ("winner", "loser"):
            self.assert_counts(result["g2"][side]["overall"]["final"], 0, 0, 0)
            self.assert_counts(result["g3"][side]["overall"]["win"], 0, 0, 0)
            self.assertEqual(result["g3"][side]["overall"]["win"]["draws"], 1)

    def test_ambiguous_sets_and_unassigned_rows_do_not_inflate_rates(self):
        refs = self.add_set(("win", "win", "loss"))
        refs.extend(self.add_set(("loss", None, "win")))
        first, second = self.add_set(("win", "win"))
        second, = self.call("link-records", refs=[second], event_id=self.event)["refs"]
        refs.extend((first, second))
        self.call("import-games", csv="合成相手,1,?,azumarill,registeel,lanturn,win", preview=False)
        unassigned, = [row["ref"] for row in self.call("list-records")["records"] if row["series_id"] is None]
        result = self.report([*refs, unassigned])
        self.assertEqual(result["sets"], [])
        self.assertEqual(result["unassigned"], 1)
        self.assertEqual(result["excluded"], {"after_sweep": 1, "unresolved_g2": 1, "mixed_event": 1})
        self.assert_counts(result["g2"]["winner"]["overall"]["win"], 0, 0, 0)

    def test_registered_same_name_and_reordered_version_are_separate_sets(self):
        slots = deepcopy(SLOTS)
        slots[0], slots[3] = slots[3], slots[0]
        version = self.make_roster(opponent_id=self.roster["opponent_id"], slots=slots)
        namesake = self.make_roster()
        self.assertEqual(version["opponent_id"], self.roster["opponent_id"])
        self.assertNotEqual(namesake["opponent_id"], self.roster["opponent_id"])
        self.assertNotEqual(version["roster_id"], self.roster["roster_id"])

        refs = []
        expected = {}
        for roster, outcome in ((self.roster, "win"), (version, "loss"), (namesake, "win")):
            series, g1 = self.add_game(1, outcome, roster=roster, event=self.event)
            _, g2 = self.add_game(2, outcome, roster=roster, event=self.event, series=series)
            refs.extend((g1, g2))
            expected[g1] = ([g1, g2], SPECIES[3 if roster == version else 0])

        result = self.report(refs)
        self.assertEqual(len(result["sets"]), 3)
        for series in result["sets"]:
            games = series["games"]
            wanted_refs, lead = expected[games[0]["ref"]]
            self.assertEqual([game["ref"] for game in games], wanted_refs)
            self.assertEqual([game["enemy"]["lead"] for game in games], [lead, lead])
        self.assert_counts(result["g2"]["winner"]["overall"]["final"], 3, 3, 3)

    def pgtm_pair(self):
        header = ["opponent", "roster_id", "event", "series", "game", "lead", "bench1", "bench2", "outcome",
                  "observed1", "observed2", "observed3", "source_match", "PGTM表示順",
                  *[f"自分枠{i}" for i in range(1, 7)], *[f"自分表示{i}" for i in range(1, 4)]]
        content = io.StringIO()
        writer = csv.writer(content)
        writer.writerow(header)
        for game, enemy, own, outcome in (
            (1, (0, 1, 2), (3, 0, 5), "win"),
            (2, (2, 0, 1), (5, 1, 3), "win"),
        ):
            writer.writerow(["合成相手", self.roster["roster_id"], "aa000000-0000-4000-8000-000000000001",
                             1, game, "?", "?", "?", outcome, *[SPECIES[i] for i in enemy],
                             "bb000000-0000-4000-8000-000000000002", 1, *SPECIES, *[i + 1 for i in own]])
        self.call("import-games", csv=content.getvalue(), preview=False)
        return [row["ref"] for row in self.call("list-records")["records"]]

    def test_pgtm_display_order_is_unconfirmed_even_when_it_reorders(self):
        refs = self.pgtm_pair()
        report = self.report(refs)
        g1, g2 = report["sets"][0]["games"]
        for game, own in ((g1, {0, 3, 5}), (g2, {1, 3, 5})):
            self.assertEqual(game["source"], "pgtm")
            self.assertIsNone(game["own"]["lead"])
            self.assertIsNone(game["enemy"]["lead"])
            self.assertEqual(set(game["own"]["picks"]), {SPECIES[i] for i in own})
            self.assertEqual(set(game["enemy"]["picks"]), set(SPECIES[:3]))
        self.assertEqual(report["g2"]["winner"]["rows"]["swap1"]["count"], 1)
        self.assertEqual(report["g2"]["loser"]["rows"]["same_set"]["count"], 1)
        self.assert_counts(report["g2"]["loser"]["rows"]["same_set"]["frequency"], 1, 1, 1)

    def test_confirmed_video_order_only_updates_the_retroactive_bo3_view(self):
        refs = self.pgtm_pair()
        baseline = self.report(refs)
        games = baseline["sets"][0]["games"]
        refs = [game["ref"] for game in games]
        for i, (own, enemy) in enumerate([([3,5,None], [1,0,2]), ([3,None,1], [2,1,None])]):
            def ids(indices):
                return [SPECIES[n] if n is not None else None for n in indices]
            note = dict(video_id="synthetic01", seconds=60+i*90, region="unknown", own=None, enemy=None,
                        appearance={"own":ids(own), "enemy":ids(enemy)})
            refs[i], = self.call("link-record-material", refs=refs[i:i+1], kind="bo3",
                                  material=dict(basis=games[i]["basis"], note=note))["refs"]
        report = self.report(refs)
        first, second = report["sets"][0]["games"]
        self.assertEqual(first["own"]["lead"], SPECIES[3])
        self.assertEqual(second["enemy"]["lead"], SPECIES[2])
        self.assertEqual(second["note"]["appearance"]["own"], [SPECIES[3],None,SPECIES[1]])
        self.assert_counts(report["g2"]["winner"]["leads"]["kept"]["frequency"], 1,1,1)
        self.assert_counts(report["g2"]["loser"]["rows"]["lead"]["frequency"], 1,1,1)
        self.assertEqual(report["g2"]["winner"]["overall"], baseline["g2"]["winner"]["overall"])
        for obj in (self.call("list-records"), self.call("prepare-record-analysis", refs=refs, own=[None]*6)):
            self.assertNotIn("appearance", str(obj))
            self.assertNotIn("synthetic01", str(obj))
        # Removing the note restores both unknown leads and leaves PGTM intact.
        for i in range(2):
            refs[i], = self.call("link-record-material", refs=refs[i:i+1], kind="bo3",material=None)["refs"]
        self.assertEqual(self.report(refs)["g2"], baseline["g2"])

    def test_seen_back_line_does_not_impute_an_unobserved_opening(self):
        refs = self.pgtm_pair()
        refs[1] = self.annotate(refs, appearance={"enemy":[None,SPECIES[1],SPECIES[2]]})
        report = self.report(refs)
        self.assertIsNone(report["sets"][0]["games"][1]["enemy"]["lead"])
        self.assert_counts(report["g2"]["loser"]["rows"]["lead"]["frequency"],0,0,1)
        self.assert_counts(report["g2"]["loser"]["rows"]["same_set"]["frequency"],1,1,1)

    def test_conflicting_order_is_quarantined_and_earlier_edits_expire_it(self):
        refs = self.add_set(("win","win"))
        disputed = {"enemy":[SPECIES[1],None,SPECIES[0]]}
        refs[1] = self.annotate(refs, appearance=disputed, own=None, enemy=None)
        report = self.report(refs)
        self.assertEqual(report["excluded"], {"source_order":1})
        self.assertEqual(report["sets"], [])
        game = report["conflicts"][0]["games"][1]
        observed = {"enemy":[SPECIES[0],SPECIES[2],SPECIES[1]]}
        refs[1], = self.call("link-record-material", refs=refs[1:], kind="bo3", material=dict(
            note=dict(game["note"], appearance=observed), basis=game["basis"]))["refs"]
        game = self.report(refs)["sets"][0]["games"][1]
        self.assertEqual(game["source_history"][0][0]["appearance"], disputed)
        self.assertEqual(game["note"]["appearance"], observed)
        refs[0] = self.call("correct-match-review", ref=refs[0], lead=2, bench=[0,1],
                            outcome="win", own=SLOTS[:3])["ref"]
        game = self.report(refs)["sets"][0]["games"][1]
        self.assertTrue(game["stale"])
        self.assertNotIn("appearance", game["note"])
        self.assertEqual(game["note"]["seconds"], 37)

    def test_appearance_must_be_partial_unique_and_from_recorded_picks(self):
        refs = self.add_set(("win","win"))
        confirmed = [SPECIES[0], None, None]
        for invalid in (None, [], {"other":confirmed}, {"own":[None]*3}, {"own":[SPECIES[0]]},
                        {"enemy":[SPECIES[0],SPECIES[0],None]}, {"own":[SPECIES[5],None,None]},
                        {"enemy":[False,None,None]}, {"enemy":[{},None,None]}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(Denied,"invalid_input"):
                self.annotate(refs, appearance=invalid)
        with self.assertRaisesRegex(Denied,"invalid_input"):
            self.annotate(refs, video_id=None, seconds=None, appearance={"own":confirmed})
        self.assertEqual(self.call("list-records")["materials"], [])

    def test_unordered_csv_without_source_match_retains_registry_provenance(self):
        header = "opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3"
        row = f"合成相手,{self.roster['roster_id']},{self.event},1,1,?,?,?,win,azumarill,registeel,lanturn"
        self.call("import-games", csv=f"{header}\n{row}", preview=False)
        ref, = [row["ref"] for row in self.call("list-records")["records"]]
        game, = self.report([ref])["sets"][0]["games"]
        self.assertEqual(game["source"], "registry")
        self.assertIsNone(game["enemy"]["lead"])
        self.assertEqual(set(game["enemy"]["picks"]), set(SPECIES[:3]))

    def test_unordered_same_trio_is_unresolved_for_both_lead_choices(self):
        header = "opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3"
        rows = [f"合成相手,{self.roster['roster_id']},{self.event},1,{i},?,?,?,{result},{picks}"
                for i, result, picks in ((1, "win", "azumarill,registeel,lanturn"),
                                         (2, "loss", "lanturn,azumarill,registeel"),
                                         (3, "win", "registeel,lanturn,azumarill"))]
        self.call("import-games", csv="\n".join([header, *rows]), preview=False)
        refs = [r["ref"] for r in self.call("list-records")["records"]]
        unordered = self.report(refs)
        for stage in ("g2", "g3"):
            view = unordered[stage]["loser"]
            with self.subTest(stage=stage):
                self.assert_counts(view["rows"]["same_set"]["frequency"], 1, 1, 1)
                self.assert_counts(view["rows"]["swap1"]["frequency"], 0, 1, 1)
                self.assert_counts(view["leads"]["kept"]["frequency"], 0, 0, 1)
                for key in ("same", "lead"):
                    self.assert_counts(view["rows"][key]["frequency"], 0, 0, 1)

        # One confirmed pair and one possible pair, with opposite G2 outcomes.
        mixed = self.report(refs + self.add_set(("win", "win")))["g2"]
        self.assert_counts(mixed["loser"]["rows"]["same"]["frequency"], 1, 1, 2)
        self.assert_counts(mixed["loser"]["rows"]["lead"]["frequency"], 0, 1, 2)
        pair = next(p for p in mixed["pairs"] if tuple(p["changes"]) == ("same", "same"))
        for side in ("winner", "loser"):
            self.assert_counts(pair[side]["frequency"], 1, 1, 2)
            self.assert_counts(mixed[side]["overall"]["win"], 1, 2, 2)

    def test_owner_boundary_duplicate_and_stale_refs(self):
        own_ref, second_ref = self.add_set(("win", "win"))
        other_roster = self.make_roster(actor=self.other)
        _, other_ref = self.add_game(1, "loss", roster=other_roster, actor=self.other)
        self.assertEqual(len(self.report([other_ref], actor=self.other)["sets"]), 1)
        for actor, refs, status in (
            (self.other, [own_ref], 404),
            (self.owner, [own_ref, other_ref], 404),
            (self.owner, [own_ref, own_ref], 400),
            (self.owner, [], 400),
        ):
            with self.subTest(refs=len(refs), status=status):
                with self.assertRaises(Denied) as denial:
                    self.report(refs, actor=actor)
                self.assertEqual(denial.exception.status, status)

        corrected = self.call("correct-match-review", ref=second_ref, lead=0, bench=[1, 2],
                              outcome="loss", own=None)["ref"]
        with self.assertRaises(Denied) as stale:
            self.report([own_ref, second_ref])
        self.assertEqual(stale.exception.status, 409)
        self.assert_counts(self.report([own_ref, corrected])["g2"]["winner"]["overall"]["final"], 0, 0, 1)

    def annotate(self, refs, **changes):
        game = self.report(refs)["sets"][0]["games"][1]
        note = dict(video_id="abcde_123-4", seconds=37, region="overseas", own=["ABB", "adapt"], enemy=[])
        note.update(changes)
        material = dict(note=note, basis=game["basis"])
        return self.call("link-record-material", refs=[refs[1]], kind="bo3", material=material)["refs"][0]

    def assert_no_bo3_note(self, value):
        if isinstance(value, dict):
            self.assertNotIn("video_id", value)
            for key, item in value.items():
                self.assert_no_bo3_note(key)
                self.assert_no_bo3_note(item)
        elif isinstance(value, list):
            for item in value:
                self.assert_no_bo3_note(item)
        elif isinstance(value, str):
            self.assertNotIn("abcde_123-4", value)
            # Short tags are complete values or keys. Opaque IDs can contain them.
            self.assertNotIn(value, {"ABA", "ABB", "adapt"})

    def test_note_check_accepts_id_collisions_and_rejects_private_values(self):
        self.assert_no_bo3_note({"records": [{"ref": "one_ABB_two", "record_id": "three_ABA_four"}]})
        for leaked in (
            {"own": ["ABB"]},
            {"enemy": ["ABA"]},
            {"labels": {"ABB": 1}},
            {"own": ["adapt"]},
            {"video_id": "another-id"},
            {"url": "https://example.invalid/watch?v=abcde_123-4"},
        ):
            with self.subTest(leaked=leaked), self.assertRaises(AssertionError):
                self.assert_no_bo3_note({"records": [{"ref": "one_ABB_two", "material": leaked}]})

    def test_notes_are_private_and_hypotheses_expire_on_earlier_correction(self):
        refs = self.add_set(("win", "win"))
        refs[1] = self.annotate(refs)
        data = self.call("bo3-report", refs=refs, region="overseas")
        self.assertEqual(len(data["sets"]), 1)
        self.assertEqual(self.call("bo3-report", refs=refs, region="domestic")["sets"], [])
        for tag in ("ABB", "adapt"):
            self.assert_counts(data["g2"]["winner"]["labels"][tag]["win"], 1, 1, 1)
        self.assert_counts(data["g2"]["loser"]["labels"]["ABB"]["frequency"], 0, 1, 1)
        for obj in (self.call("list-records"), self.call("prepare-record-analysis", refs=refs, own=[None]*6)):
            self.assert_no_bo3_note(obj)
        game = data["sets"][0]["games"][1]
        refs[0] = self.call("correct-match-review", ref=refs[0], lead=2, bench=[1, 0],
                            outcome="win", own=SLOTS[3:])["ref"]
        changed = self.report(refs)
        self.assert_counts(changed["g2"]["winner"]["labels"]["ABB"]["frequency"], 0, 0, 1)
        fresh = changed["sets"][0]["games"][1]
        self.assertTrue(fresh["stale"])
        self.assertEqual(fresh["note"]["seconds"], 37)
        with self.assertRaises(Denied) as stale:
            self.call("link-record-material", refs=refs[1:], kind="bo3",
                      material=dict(note=game["note"], basis=game["basis"]))
        self.assertEqual(stale.exception.status, 409)
        refs[1] = self.annotate(refs, own=["stable"])
        self.assertEqual(len(self.call("list-records")["materials"]), 1)
        result = self.call("link-record-material", refs=refs[1:], kind="bo3", material=None)
        self.assertEqual(result["materials"], [])

    def test_duplicate_timestamp_quarantine_and_recovery(self):
        left = self.add_set(("win", "win"))
        right = self.add_set(("loss", "loss"))
        left[1] = self.annotate(left)
        right[1] = self.annotate(right)
        report = self.report(left+right)
        self.assertEqual(report["excluded"], {"duplicate_time": 2})
        self.assertEqual(len(report["conflicts"]), 2)
        self.assertEqual(report["sets"], [])
        right[1] = self.annotate(right, seconds=271)
        self.assertEqual(len(self.report(left+right)["sets"]), 2)

    def test_two_verified_feeds_one_game_one_denominator_and_correction_history(self):
        refs = self.add_set(("win", "loss", "win"))
        before = self.report(refs)
        second = dict(video_id="synthetic02", seconds=4234, outcome="loss", matched=True)
        refs[1] = self.annotate(refs, seconds=4234, sources=[second], own=None, enemy=None)
        report = self.report(refs)
        self.assertEqual(len(report["sets"]), 1)
        for stage in ("g2", "g3"):
            self.assertEqual(report[stage], before[stage])
            for perspective in ("winner", "loser"):
                self.assertEqual(report[stage][perspective]["overall"]["win"]["n"], 1)
        g = report["sets"][0]["games"][1]
        self.assertEqual(g["note"]["sources"], [second])
        different_start = dict(second, seconds=4200)
        changed = dict(note=dict(g["note"], sources=[different_start]), basis=g["basis"])
        def save():
            return self.call("link-record-material", refs=[g["ref"]], kind="bo3", material=changed)
        result = save()
        self.assertEqual(save()["changed"], 0)  # harmless replay of the same edit
        refs[1], = result["refs"]
        after = self.report(refs)["sets"][0]["games"][1]
        self.assertEqual(after["note"]["sources"], [different_start])
        self.assertEqual(after["source_history"], [[dict(video_id="abcde_123-4", seconds=4234), second]])
        refs[1] = self.annotate(refs, seconds=4234, sources=[different_start], region="domestic")
        self.assertEqual(self.report(refs)["sets"][0]["games"][1]["source_history"], after["source_history"])
        for obj in (self.call("list-records"), self.call("prepare-record-analysis", refs=refs, own=[None]*6)):
            self.assertNotIn("synthetic02", str(obj))
            self.assertNotIn("source_history", str(obj))
        with self.assertRaises(Denied):
            self.report(refs, actor=self.other)

    def test_secondary_source_quarantined_until_reconciled_without_assigning_a_win(self):
        refs = self.add_set(("loss", "win", "loss"))
        marker = dict(video_id="synthetic02", seconds=37, outcome="loss", matched=True)
        refs[1] = self.annotate(refs, sources=[marker])
        for expected, fix in (("source_outcome", dict(marker, outcome=None, matched=False)),
                              ("source_time", dict(marker, outcome=None))):
            data = self.report(refs)
            self.assertEqual(data["excluded"], {expected:1})
            self.assertEqual(data["sets"], [])
            for stage in ("g2", "g3"):
                self.assert_counts(data[stage]["winner"]["overall"]["win"], 0, 0, 0)
            game = data["conflicts"][0]["games"][1]
            refs[1], = self.call("link-record-material", refs=refs[1:2], kind="bo3",
                material=dict(basis=game["basis"], note=dict(game["note"], sources=[fix])))["refs"]
        data = self.report(refs)
        self.assertEqual(len(data["sets"]), 1)
        self.assert_counts(data["g2"]["winner"]["overall"]["win"], 0, 1, 1)
        self.assert_counts(data["g3"]["winner"]["overall"]["win"], 1, 1, 1)
        self.assertEqual(len(data["sets"][0]["games"][1]["source_history"]), 2)

    def test_secondary_marker_cannot_also_count_as_a_different_set(self):
        first = self.add_set(("win", "loss", "win"))
        repeat = self.add_set(("win", "loss", "win"))
        other = self.add_set(("win", "win"))
        marker = dict(video_id="synthetic02", seconds=42, outcome="loss", matched=True)
        first[1] = self.annotate(first, sources=[marker])
        repeat[1] = self.annotate(repeat, video_id="synthetic02", seconds=42)
        both = self.report(first+repeat+other)
        self.assertEqual(both["excluded"], {"duplicate_time":2})
        self.assertEqual(len(both["conflicts"]),2)
        self.assertEqual(len(both["sets"]),1)
        self.assertEqual(len(self.report(first+other)["sets"]),2)
        # Independently timed rematches stay distinct even with the same players and choices.
        repeat[1] = self.annotate(repeat, video_id="synthetic02", seconds=240)
        self.assertEqual(len(self.report(first+repeat+other)["sets"]),3)

    def test_two_feeds_disagree_even_when_registry_has_no_result(self):
        refs = self.add_set(("win",None))
        feeds = [dict(video_id="synthetic01", seconds=30, outcome="win", matched=True),
                 dict(video_id="synthetic02", seconds=32, outcome="loss", matched=True)]
        refs[1] = self.annotate(refs, sources=feeds)
        report = self.report(refs)
        self.assertEqual(report["excluded"], {"source_outcome":1})
        self.assert_counts(report["g2"]["winner"]["overall"]["win"], 0,0,0)
        self.assertIsNone(report["conflicts"][0]["games"][1]["outcome"])

    def test_outdated_client_cannot_silently_discard_multiple_sources(self):
        refs = self.add_set(("win","win"))
        feed = dict(video_id="synthetic02", seconds=32, outcome="win", matched=True)
        refs[1] = self.annotate(refs, sources=[feed])
        with self.assertRaisesRegex(Denied,"stale_input"):
            self.annotate(refs, region="domestic")
        refs[1] = self.annotate(refs, sources=[])
        game = self.report(refs)["sets"][0]["games"][1]
        self.assertEqual(game["source_history"][0][1], feed)
        self.assertFalse(game["note"].get("sources"))

    def test_reverse_time_on_secondary_feed_excludes_entire_set(self):
        refs = self.add_set(("win","win"))
        for i, second in enumerate((90,60)):
            game = self.report(refs)["sets"][0]["games"][i]
            alt = dict(video_id="synthetic02", seconds=second, outcome="win", matched=True)
            note = dict(video_id="synthetic01", seconds=30+i*30, region="unknown",
                        own=None, enemy=None, sources=[alt])
            refs[i], = self.call("link-record-material", refs=[refs[i]], kind="bo3",
                material=dict(note=note, basis=game["basis"]))["refs"]
        self.assertEqual(self.report(refs)["excluded"], {"source_time":1})

    def test_source_input_rejects_untrusted_fields_and_does_not_override_outcomes(self):
        refs = self.add_set(("win","win"))
        source = dict(video_id="synthetic02", seconds=40, outcome=None, matched=True)
        for bad in ([dict(source,seconds=True)], [dict(source,video_id="abcde_123-4")],
                    [dict(source,video_id="https://example.org")], [dict(source,matched=1)],
                    [dict(source,outcome="victory")], [source,source], [dict(source,owner="other")],
                    [None], {}, None):
            with self.subTest(bad=bad), self.assertRaisesRegex(Denied, "invalid_input"):
                self.annotate(refs, sources=bad)
        self.assertEqual(self.call("list-records")["materials"], [])
        refs[1] = self.annotate(refs, sources=[source])
        refs[1] = self.call("correct-match-review", ref=refs[1], lead=0, bench=[1,2],
                            outcome="loss", own=None)["ref"]
        data = self.report(refs)
        self.assert_counts(data["g2"]["winner"]["overall"]["win"],0,1,1)
        self.assert_counts(data["g2"]["winner"]["overall"]["final"],0,0,1)

    def test_reject_untrusted_metadata_without_changing_any_record(self):
        refs = self.add_set(("win", "win"))
        for invalid in (dict(video_id="https://evil"), dict(seconds=None), dict(seconds=-1),
                        dict(seconds=True), dict(seconds=86400), dict(own=["ABB", "ABB"]),
                        dict(enemy=["unknown"]), dict(v="metadata"), dict(region="arbitrary")):
            with self.subTest(invalid=invalid), self.assertRaises(Denied):
                self.annotate(refs, **invalid)
        self.assertEqual(self.call("list-records")["materials"], [])
        self.assertEqual(len(self.report(refs)["sets"]), 1)

    def test_known_set_retained_even_without_leads_and_lead_only_decisions(self):
        header = "opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3"
        rows = [f"合成相手,{self.roster['roster_id']},{self.event},{i},{j},?,?,?,win,azumarill,registeel,{last}"
                for i in (1, 2) for j in (1, 2)
                for last in ["skarmory" if i == j == 2 else "lanturn"]]
        self.call("import-games", csv="\n".join([header, *rows]), preview=False)
        refs = [r["ref"] for r in self.call("list-records")["records"]]
        loser = self.report(refs)["g2"]["loser"]
        self.assert_counts(loser["rows"]["swap1"]["frequency"], 1, 2, 2)
        self.assert_counts(loser["rows"]["same_set"]["frequency"], 1, 2, 2)
        self.assert_counts(loser["leads"]["kept"]["frequency"], 0, 0, 2)
        series, first = self.add_game(1, "loss", enemy=(1, None, None))
        _, second = self.add_game(2, "loss", series=series, enemy=(3, None, None))
        winner = self.report([first, second])["g2"]["winner"]
        self.assert_counts(winner["leads"]["changed"]["frequency"], 1, 1, 1)
        self.assertEqual(winner["rows"]["unknown"]["count"], 1)

    def test_period_filter_is_inclusive_and_holds_out_unknown_dates(self):
        event = self.call("save-event", name="開催日あり", date="2026-12-17")["event"]["event_id"]
        first = self.call("link-records", refs=self.add_set(("win", "win")), event_id=event)["refs"]
        refs = first + self.add_set(("loss", "loss"))
        selected = self.call("bo3-report", refs=refs, start="2026-12-17", end="2026-12-17")
        self.assertEqual(selected["excluded"], {"undated": 1})
        self.assertEqual(selected["sets"][0]["day"], "2026-12-17")
        self.assertEqual(self.call("bo3-report", refs=refs, end="2026-12-16")["sets"], [])
        with self.assertRaises(Denied):
            self.call("bo3-report", refs=refs, start="2026-02-29")

    def test_three_manually_aligned_stream_windows_keep_unknown_and_non_battle_out(self):
        from test_battle_video_stream import source, split, playlist
        data, plan = source()
        plan["segments"] = [["non_battle", 0, 2000], ["match", 2000, 7000], ["unknown", 7000, 9000],
                            ["match", 9000, 14000], ["match", 14000, 19000], ["non_battle", 19000, 20000]]
        index, games = split(data, plan, v2=True)
        windows = [s for s in playlist(index, games)["segments"] if s[0] == "match"]
        self.assertEqual([w[1] for w in windows], [62000, 69000, 74000])
        refs = self.add_set(("win", "loss", "win"))
        for i, (_, start, end) in enumerate(windows):
            game = self.report(refs)["sets"][0]["games"][i]
            note = dict(video_id="abcde_123-4", seconds=start//1000, region="domestic", own=None, enemy=None)
            refs[i], = self.call("link-record-material", refs=[refs[i]], kind="bo3",
                                 material=dict(note=note, basis=game["basis"]))["refs"]
        result = self.report(refs)
        self.assertEqual([g["note"]["seconds"] for g in result["sets"][0]["games"]], [62, 69, 74])
        self.assert_counts(result["g2"]["winner"]["overall"]["win"], 0, 1, 1)
        self.assert_counts(result["g2"]["winner"]["overall"]["final"], 1, 1, 1)

    def test_sensitivity_drops_whole_groups_without_double_counting_the_pair(self):
        second = self.call("save-event", name="別大会")["event"]["event_id"]
        other = self.make_roster()
        refs = []
        for opponent, event, outcomes in (
                (self.roster, self.event, ("win", "win")),
                (self.roster, self.event, ("loss", "loss")),
                (self.roster, second, ("win", "loss")),
                (other, second, ("win", "loss"))):
            series, first = self.add_game(1, outcomes[0], roster=opponent, event=event)
            _, next_ref = self.add_game(2, outcomes[1], roster=opponent, event=event, series=series)
            refs.extend([first, next_ref])
        report = self.report(refs)
        winner = report["g2"]["winner"]["overall"]["win"]
        loser = report["g2"]["loser"]["overall"]["win"]
        self.assert_counts(winner, 2, 4, 4)
        self.assertEqual(winner["by_event"], dict(groups=2, low=0, high=1))
        self.assertEqual(winner["by_opponent"], dict(groups=2, low=0, high=2/3))
        self.assertEqual(loser["by_opponent"], dict(groups=2, low=1/3, high=1))
        # G3 is missing for both games in the second event.
        self.assertNotIn("by_event", report["g2"]["winner"]["overall"]["final"])
        extra = self.add_set(("win", "win"))
        self.assertNotIn("by_event", self.report(refs+extra)["g2"]["winner"]["overall"]["win"])

    def test_known_draw_cannot_inflate_missing_upper_bound_or_create_a_split(self):
        refs = self.add_set(("win", "draw", "win"))
        refs += self.add_set(("loss", "draw", "win"))
        refs += self.add_set(("win", "loss", "draw"))
        report = self.report(refs)
        self.assertEqual(len(report["sets"]), 3)
        second = report["g2"]["winner"]["overall"]
        self.assert_counts(second["win"], 0, 1, 1)
        self.assertEqual(second["win"]["draws"], 2)
        self.assert_counts(second["final"], 1, 1, 1)
        self.assertEqual(second["final"]["draws"], 2)
        self.assertEqual(report["g3"]["winner"]["overall"]["count"], 1)
        for side in ("winner", "loser"):
            rate = report["g3"][side]["overall"]["win"]
            self.assertEqual(rate["draws"], 1)
            self.assertEqual(rate["u"], 0)
            self.assertIsNone(rate["best"])

    def test_pair_bounds_respect_the_other_side_and_drop_whole_opponents(self):
        refs = self.add_set(("win", "win"))
        self.roster = self.make_roster()
        refs += self.add_set(("win", "win"), own_g2=(0, 1, 3), enemy_g2=(0, None, None))
        report = self.report(refs)
        pair = next(p for p in report["g2"]["pairs"] if tuple(p["changes"]) == ("same", "same"))
        self.assert_counts(pair["winner"]["frequency"], 1, 2, 2)
        self.assertEqual(pair["winner"]["frequency"]["by_opponent"], dict(groups=2, low=0, high=1))
        self.assertEqual(pair["winner"]["frequency"]["best"], .5)
        self.assertEqual(pair["loser"]["frequency"]["best"], .5)
        self.assertEqual(report["g2"]["loser"]["rows"]["swap3"]["frequency"]["best"], 0)

    def test_lead_change_can_be_certain_without_guessing_the_next_lead(self):
        from pvpoke_tournament_bo3 import _transition
        def team(lead, choices):
            return {"note": None, "own": dict(lead=lead, picks=list(choices))}
        first = team("a", "abc")
        for previous, current in [(first, team(None, "bcd")), (team(None, "bcd"), first),
                                  (team(None, "abc"), team(None, "def"))]:
            self.assertEqual(_transition(previous, previous, current, "own")["lead"], "changed")
        self.assertEqual(_transition(first, first, team(None, "bc"), "own")["lead"], "unknown")
        incomplete, other = team(None, ""), team(None, "abd")
        self.assertIs(_transition(first, incomplete, other, "own")["restored"], False)
        self.assertIs(_transition(incomplete, other, other, "own")["restored"], False)
        self.assertIsNone(_transition(first, incomplete, first, "own")["restored"])

    def test_sensitivity_for_frequency_includes_singleton_groups(self):
        refs = []
        for i in range(3):
            roster = self.make_roster()
            series, first = self.add_game(1, "win", roster=roster)
            _, second = self.add_game(2, "win" if i < 2 else "loss", roster=roster, series=series,
                                      own=DEFAULT_PICKS if i < 2 else (0, 1, 3))
            refs.extend([first, second])
        view = self.report(refs)["g2"]["winner"]
        for rate in (view["overall"]["win"], view["rows"]["same"]["frequency"]):
            self.assertEqual(rate["by_opponent"], dict(groups=3, low=.5, high=1))

    def test_known_negatives_are_in_the_denominator_only_for_ruled_out_rows(self):
        refs = self.add_set(("win", "win"))
        refs += self.add_set(("win", "win"), enemy_g2=(3, None, None))
        rows = self.report(refs)["g2"]["loser"]["rows"]
        self.assert_counts(rows["same"]["frequency"], 1, 2, 2)
        self.assert_counts(rows["swap1"]["frequency"], 0, 1, 2)
        for row in rows.values():
            rate = row["frequency"]
            if rate and rate["n"]:
                self.assertLessEqual(rate["worst"], rate["rate"])
                self.assertLessEqual(rate["rate"], rate["best"])

    def test_all_partial_trios_agree_with_legal_completions_for_restoration(self):
        from itertools import combinations, product
        from pvpoke_tournament_bo3 import _transition
        teams = [frozenset(c) for n in range(4) for c in combinations("abcdef", n)]
        games = {t: dict(own=dict(picks=sorted(t), lead=None), note=None) for t in teams}
        options = {t: [x for x in teams if len(x) == 3 and t <= x] for t in teams}
        for first, middle, last in product(teams, repeat=3):
            outcomes = {a == c and a != b for a, b, c in product(options[first], options[middle], options[last])}
            expected = outcomes.pop() if len(outcomes) == 1 else None
            observed = _transition(dict(games[first]), games[middle], games[last], "own")
            self.assertIs(observed["restored"], expected, (first, middle, last))
        complete = games[frozenset("abc")]
        self.assertIs(_transition(dict(complete), complete, None, "own")["restored"], False)

    def test_labels_have_separate_denominators_and_counterexamples(self):
        refs = []
        for i, (outcome, own) in enumerate((("win", {"ABB": True, "back": False}),
                                            ("loss", {"ABB": False, "stable": True}),
                                            ("win", {"stable": False}),
                                            ("win", ["back"]))):
            pair = self.add_set(("win", outcome))
            pair[1] = self.annotate(pair, seconds=90+i, own=own, enemy=None)
            refs.extend(pair)
        result = self.report(refs)["g2"]
        labels = result["winner"]["labels"]
        for key in ("ABB", "stable", "back"):
            self.assert_counts(labels[key]["frequency"], 1, 2, 4)
        self.assert_counts(labels["ABB"]["win"], 1, 1, 1)
        self.assert_counts(labels["ABB"]["negative"]["win"], 0, 1, 1)
        self.assert_counts(labels["ACC"]["frequency"], 0, 0, 4)
        self.assert_counts(result["loser"]["labels"]["ABB"]["frequency"], 0, 0, 4)
        for invalid in ({"ABB": 1}, {"back": None}, {"unknown": False}, {}):
            with self.assertRaises(Denied):
                self.annotate(refs[:2], own=invalid)
