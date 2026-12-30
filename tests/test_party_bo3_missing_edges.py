"""Synthetic boundaries for BO3 confirmation, correction, identity and replay."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from unittest import TestCase
import json

import test_party_bo3_no_video as sample
from pvpoke_tournament_bo3 import _transition, require_video_allowed, validate_note
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import _selected
from pvpoke_tournament_ai import digest


def note(**values):
    return dict(video_id=None, seconds=None, region="unknown", own=None, enemy=None, no_video=True) | values


class Coverage(TestCase):
    def setUp(self):
        self.t = sample.fixtures.TournamentBo3Tests()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()
        self.refs = self.t.add_set(("win", "loss", "win"))

    def games(self):
        return self.t.report(self.refs)["sets"][0]["games"]

    def material(self, **values):
        return dict(note=note(**values), basis=self.games()[0]["basis"])

    def test_old_role_without_video_field_is_not_video_evidence(self):
        t = self.t
        names = sample.fixtures.SPECIES
        roles = dict(own=names, side="enemy", plan=names[:3], reported=[None]*3, notes="", video=[])
        saved = t.call("link-record-material", refs=self.refs[:1], kind="roles", material=roles)
        self.refs[0] = saved["refs"][0]
        # Emulate the legacy shape only inside this test's disposable registry.
        del roles["video"]
        with closing(t.registry._db()) as db, db:
            db.execute("UPDATE tournament_materials_v1 SET content=?,summary=? WHERE owner=? AND kind='roles' AND id=?",
                       (json.dumps(roles), json.dumps(roles), t.owner.owner, saved["material_id"]))
        sample.mark(t, self.refs)
        self.assertTrue(self.games()[0]["note"]["no_video"])
        self.assertEqual(t.call("read-match-review", ref=self.refs[0])["matches"][0]["roles"], roles)

    def test_transition_and_note_without_transport(self):
        for before in ("ABC", "AB"):
            a = dict(own=dict(lead=None, picks=list(before)))
            b = dict(note=None, own=dict(lead="B" if len(before)==3 else "D", picks=list("BCD")))
            self.assertEqual(_transition(a, a, b, "own")["lead"], "unknown")
        source = dict(video_id=sample.VIDEO, seconds=0, matched=True, outcome=None)
        for field in (dict(sources=[source]), dict(appearance=dict(enemy=["B", None, None]))):
            with self.assertRaisesRegex(Denied, "invalid_input"):
                validate_note(note(**field))
        self.assertTrue(validate_note(note(sources=[], appearance={}))["no_video"])

    def check_video(self, ref):
        t = self.t
        with closing(t.registry._db()) as db:
            row, = _selected(db, t.owner.owner, [ref])
            require_video_allowed(db, t.owner.owner, row)
            return row.game

    def test_correction_history_separate_from_current_evidence(self):
        t, refs = self.t, self.refs
        observed = dict(own=[sample.fixtures.SPECIES[0], None, None])
        sample.mark(t, refs, no_video=False, video_id=sample.VIDEO, seconds=0, appearance=observed)
        with self.assertRaisesRegex(Denied, "source_review_required"):
            sample.mark(t, refs, appearance={})
        sample.mark(t, refs, no_video=False, appearance={})
        sample.mark(t, refs, appearance={})
        game = self.games()[0]
        self.assertTrue(game["note"]["no_video"])
        self.assertFalse(game["note"]["appearance"])
        self.assertIsNone(game["note"]["video_id"])
        self.assertEqual(game["source_history"][0][0]["appearance"], observed)
        self.assertNotIn("scene", game)
        with self.assertRaisesRegex(Denied, "source_review_required"):
            self.check_video(refs[0])

    def test_stale_note_sibling_evidence_and_same_number_other_series(self):
        t, refs = self.t, self.refs
        sample.mark(t, refs, own=["stable"])
        refs[0] = t.call("correct-match-review", ref=refs[0], lead=2, bench=[1, 0],
                         outcome="win", own=sample.fixtures.SLOTS[3:])["ref"]
        for i in (1, 2):
            material = dict(basis=self.games()[i]["basis"], note=note(no_video=False, video_id=sample.VIDEO,
                                                                       seconds=i*60))
            refs[i] = t.call("link-record-material", refs=[refs[i]], kind="bo3", material=material)["refs"][0]
            self.assertEqual(self.check_video(refs[i]), i+1)
        with self.assertRaisesRegex(Denied, "source_review_required"):
            self.check_video(refs[0])
        first = self.games()[0]
        self.assertTrue(first["stale"] and first["note"]["no_video"])
        self.assertIsNone(first["note"]["own"])
        with self.assertRaises(Denied):
            t.call("link-record-material", actor=t.other, refs=refs[:1], kind="bo3", material=self.material())
        other = t.add_set(("win", "win"))
        sample.mark(t, other, no_video=False, video_id=sample.VIDEO, seconds=3)
        data = t.report(refs + other)
        self.assertEqual((len(data["sets"]), data["g3"]["winner"]["overall"]["count"]), (2, 1))
        games = [g for s in data["sets"] for g in s["games"]]
        self.assertEqual(sum(bool((g["note"] or {}).get("no_video")) for g in games), 1)
        self.assertEqual(sum(bool((g["note"] or {}).get("video_id")) for g in games), 3)
        self.assertEqual(sum(g["note"] is None for g in games), 1)
        with self.assertRaisesRegex(Denied, "invalid_input"):
            t.report(refs + refs[:1])

    def test_parallel_replay_and_atomic_conflict(self):
        t, refs = self.t, self.refs
        material = self.material()
        def race(requests):
            barrier = Barrier(2)
            def run(args):
                barrier.wait(timeout=5)
                try:
                    return t.call("link-record-material", refs=refs[:1], **args)
                except Denied as e:
                    return e.reason
            with ThreadPoolExecutor(2) as pool:
                return list(pool.map(run, requests))
        req = dict(kind="bo3", material=material)
        results = race([req, req])
        self.assertEqual(sorted(x["changed"] for x in results), [0, 1])
        self.assertEqual(results[0]["refs"], results[1]["refs"])
        refs[0] = results[0]["refs"][0]
        self.assertEqual(len(t.call("list-records")["materials"]), 1)
        with self.assertRaisesRegex(Denied, "source_review_required"):
            t.call("link-record-material", refs=refs[:2], kind="video", material=dict(label="fixture", seconds=1, nonce="b"*32))
        self.assertEqual(len(t.call("list-records")["materials"]), 1)
        refs[0] = t.call("link-record-material", refs=refs[:1], kind="bo3", material=None)["refs"][0]
        answers = race([req, dict(kind="video", material=dict(label="fixture", seconds=1, nonce="b"*32))])
        success, = [x for x in answers if isinstance(x, dict)]
        self.assertIn("stale_input", answers)
        refs[0] = success["refs"][0]
        self.assertEqual(len(t.call("list-records")["materials"]), 1)
        rows = self.games()
        self.assertEqual(bool(rows[0]["note"]), isinstance(answers[0], dict))
        snap = t.call("prepare-record-analysis", refs=refs, own=sample.fixtures.SLOTS)
        self.assertEqual(len(snap["report"]["observations"]["matches"]), 3)

    def test_reimport_same_pgtm_game_different_row_and_other_owner(self):
        t = self.t
        event, match = "aa000000-0000-4000-8000-000000000001", "bb000000-0000-4000-8000-000000000002"
        def raw(rid, number=1):
            return ("opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3,source_match,PGTM表示順\n"
                    f"合成相手,{rid},{event},{number},1,?,?,?,win,skarmory,lanturn,altaria,{match},1")
        rid = t.roster["roster_id"]
        t.call("import-games", csv=raw(rid), preview=False)
        refs = [r["ref"] for r in t.call("list-records")["records"] if r["ref"] not in self.refs]
        self.assertEqual(len(refs), 1)
        sample.mark(t, refs)
        t.call("import-games", csv=raw(rid), preview=False)
        duplicate = t.registry.request(t.owner, dict(operation="import-games", csv=raw(rid, 2), preview=False))
        self.assertIn("PGTM対戦ID", duplicate["errors"][0]["message"])
        other = t.make_roster(actor=t.other)["roster_id"]
        t.call("import-games", actor=t.other, csv=raw(other), preview=False)
        row, = t.call("list-records", actor=t.other)["records"]
        t.call("link-record-material", actor=t.other, refs=[row["ref"]], kind="video",
               material=dict(label="fixture", seconds=0, nonce="d"*32))
        self.assertEqual(len(t.call("list-records")["records"]), 4)
        self.assertTrue(t.report(refs)["sets"][0]["games"][0]["note"]["no_video"])

    def test_malformed_legacy_video_is_not_silently_dropped(self):
        t = self.t
        names = sample.fixtures.SPECIES
        roles = dict(own=names, side="enemy", plan=names[:3], reported=[None]*3, notes="", video=[])
        saved = t.call("link-record-material", refs=self.refs[:1], kind="roles", material=roles)
        self.refs[0] = saved["refs"][0]
        with closing(t.registry._db()) as db, db:
            db.execute("UPDATE tournament_materials_v1 SET content=? WHERE owner=? AND kind='roles' AND id=?",
                       (json.dumps(dict(roles, video=None)), t.owner.owner, saved["material_id"]))
        with self.assertRaisesRegex(Denied, "source_review_required"):
            sample.mark(t, self.refs)
        self.assertIsNone(self.games()[0]["note"])

        # Clearing the malformed field confirms only that field, never missing footage.
        repaired = t.call("link-record-material", refs=self.refs[:1], kind="roles", material=dict(roles, repair=True))
        self.refs[0] = repaired["refs"][0]
        self.assertIsNone(self.games()[0]["note"])
        self.assertNotIn("_original", json.dumps(repaired))
        with self.assertRaisesRegex(Denied, "invalid_input"):
            t.call("link-record-material", refs=self.refs[1:2], kind="roles", material={"id": repaired["material_id"]})
        sample.mark(t, self.refs)
        self.assertTrue(self.games()[0]["note"]["no_video"])
        self.assertEqual([g["outcome"] for g in self.games()], ["win", "loss", "win"])
        with closing(t.registry._db()) as db:
            raw, = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='roles' AND id=?",
                              (t.owner.owner, repaired["material_id"])).fetchone()
        self.assertEqual(json.loads(raw)["_original"], {"video": None})

    def test_unreadable_role_is_isolated_from_other_matches(self):
        t = self.t
        names = sample.fixtures.SPECIES
        roles = dict(own=names, side="enemy", plan=names[:3], reported=[None]*3, notes="", video=[])
        saved = t.call("link-record-material", refs=self.refs[:1], kind="roles", material=roles)
        self.refs[0] = saved["refs"][0]
        for old in (None, 1, [], ["video"], "fixture-private"):
            with self.subTest(old=old), closing(t.registry._db()) as db:
                with db:
                    db.execute("UPDATE tournament_materials_v1 SET content=? WHERE owner=? AND kind='roles' AND id=?",
                               (json.dumps(old), t.owner.owner, saved["material_id"]))
                view = t.call("read-match-review", ref=self.refs[0])["matches"][0]["roles"]
                self.assertEqual(view, dict(unreadable=True, video=None, reported=None))
                self.assertEqual(len(t.call("list-records")["records"]), 3)
                with self.assertRaisesRegex(Denied, "source_review_required"):
                    t.call("link-record-material", refs=self.refs[:1], kind="roles", material=dict(roles, repair=True))
                raw, = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND kind='roles' AND id=?",
                                  (t.owner.owner, saved["material_id"])).fetchone()
                self.assertEqual(json.loads(raw), old)
        t.call("link-record-material", refs=self.refs[1:2], kind="roles", material=dict(roles, notes="other"))

    def test_identical_repairs_retain_separate_private_histories(self):
        t, owner = self.t, self.t.owner.owner
        names = sample.fixtures.SPECIES
        plain = dict(own=names, side="enemy", plan=names[:3], reported=[None]*3, notes="", video=[])

        def seed(i, content):
            key = digest([owner, "roles", content])[:32]
            with closing(t.registry._db()) as db, db:
                row, = _selected(db, owner, [self.refs[i]])
                db.execute("INSERT INTO tournament_materials_v1 VALUES(?,?,?,?,?)",
                           (owner, key, "roles", json.dumps(plain), json.dumps(content)))
                db.execute("INSERT OR REPLACE INTO tournament_record_materials_v1 VALUES(?,?,?,?,?)",
                           (owner, row.roster, row.source, "roles", key))

        def save(i, **extra):
            result = t.call("link-record-material", refs=[self.refs[i]], kind="roles", material=dict(plain, **extra))
            self.refs[i] = result["refs"][0]
            with closing(t.registry._db()) as db:
                raw, = db.execute("SELECT content FROM tournament_materials_v1 WHERE owner=? AND id=? AND kind='roles'",
                                  (owner, result["material_id"])).fetchone()
            return result["material_id"], json.loads(raw)

        seed(0, dict(plain, video="fixture-private-first"))
        seed(1, dict(plain, video="fixture-private-second"))
        with self.assertRaisesRegex(Denied, "source_review_required"):
            save(0)
        first, second, third = save(0, repair=True), save(1, repair=True), save(2)
        self.assertEqual(len({first[0], second[0], third[0]}), 3)
        self.assertEqual(second[1]["_original"], {"video": "fixture-private-second"})
        self.assertNotIn("_original", third[1])
        seed(0, dict(first[1], reported="fixture-private-other"))
        _, body = save(0, repair=True)
        seed(0, dict(body, video="fixture-private-again"))
        _, body = save(0, repair=True)
        self.assertEqual(body["_original"], dict(video="fixture-private-first", reported="fixture-private-other"))
        self.assertEqual(body["_original_history"], [dict(video="fixture-private-again")])
        for response in (t.call("read-match-review", ref=self.refs[0]), t.call("list-records"),
                         t.call("prepare-record-analysis", refs=self.refs, own=sample.fixtures.SLOTS)):
            self.assertNotIn("fixture-private-", json.dumps(response))
            self.assertNotIn("_original", json.dumps(response))
