"""Private synthetic reviews. No device or production records."""
from contextlib import closing
import json
from unittest import TestCase

from pvpoke_battle_video_review import MAX_VISUAL, validate, validate_visual
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_consultation import Consultations
from pvpoke_tournament_gateway import decode
from test_battle_video_team import SavedGame


def review(n=541, v=2):
    return dict(schema=f"battle_video_review_v{v}", asset="f"*64, method="portrait",
                sampled=True, clock=[1, 1000, 0, 0], engine=None, windows=[], events=[],
                points=[[i, i*500, i*500000, 700, 900, 300, 200, "ok"] for i in range(n)])


class ArchiveTests(SavedGame, TestCase):
    def read(self):
        return self.call("read-video-review", ref=self.refs[0])

    def test_video_upgrade_keeps_external_consultation_and_match_revision(self):
        ref = self.refs[0]
        old = self.save(review(260, 1))
        consultations = Consultations(self.store)
        packet = consultations.request(self.actor, dict(operation="issue-consultation",
            refs=[ref], own=[None]*6, items=["games"]))["packet"]
        consultation_id = packet["consultation_id"]
        raw = "  Synthetic first answer\nOriginal line  "
        answer = dict(operation="save-consultation-answer", id=consultation_id, version=packet["version"],
                      raw=raw, request_id="a"*32, previous_version=0)
        consultations.request(self.actor, answer)

        doc = review()
        viewer = dict(marks=[450000], edits=[], position=450000)
        updated = self.save(doc, previous=old["version"], viewer=viewer)
        saved = self.read()
        self.assertEqual(saved["version"], updated["version"])
        self.assertEqual(saved["saved"]["viewer"], viewer)
        self.assertEqual(self.call("list-records"), self.records)
        history = consultations.request(self.actor, dict(operation="read-consultation", id=consultation_id))
        self.assertEqual(history["state"], "current")
        self.assertEqual(history["packet"]["version"], packet["version"])
        self.assertEqual(history["answer"]["raw"], raw)
        self.assertTrue(consultations.request(self.actor, answer)["duplicate"])
        self.assertEqual(consultations.request(self.actor, dict(operation="consultation-practice",
            id=consultation_id, match="M001")), {"ref": ref})
        self.assertEqual(self.read(), saved)

    def test_v1_and_v2_boundaries_and_pts(self):
        validate(review(260, 1))
        validate(review(261))
        validate(review(4096))
        invalid = review()
        invalid["points"][-1][1] += 1
        for doc in [review(261, 1), review(4097), invalid]:
            with self.assertRaises(ValueError):
                validate(doc)

    def test_large_save_only(self):
        data = dict(operation="save-video-review", review=review(900))
        raw = json.dumps(data).encode()
        self.assertGreater(len(raw), 24000)
        self.assertEqual(decode(raw, video=True), data)
        with self.assertRaises(Denied):
            decode(raw)
        for extra in [dict(operation="read-video-review"), dict(review=review(900, 1))]:
            with self.assertRaises(Denied):
                decode(json.dumps({**data, **extra}).encode(), video=True)

    def test_round_trip_marks_last_sample_owner_and_retry(self):
        old = self.save(review(260, 1))
        self.assertEqual(self.read()["saved"]["review"], review(260, 1))
        viewer = dict(marks=[50, 270000000], edits=[[50, "self", 0], [50, "self", None]], position=50)
        saved = self.save(review(), previous=old["version"], viewer=viewer)
        self.assertEqual(saved, self.save(review(), previous=old["version"], viewer=viewer))
        restored = self.read()["saved"]
        self.assertEqual(restored["review"], review())
        self.assertEqual(restored["viewer"], viewer)
        self.assertEqual([r["video_saved"] for r in self.call("list-records", video_status=True)["records"]], [True, False])
        self.assertIsNone(self.call("read-video-review", ref=self.refs[1])["saved"])
        with self.assertRaises(Denied):
            self.call("read-video-review", self.other, ref=self.refs[0])
        with self.assertRaises(Denied):
            self.save(review(540), previous=old["version"])
        with self.assertRaises(Denied):
            self.save(review(260, 1), previous=saved["version"])
        self.assertEqual(self.read()["saved"], restored)

    def test_invalid_edits_and_position_do_not_erase_history(self):
        viewer = dict(marks=[20], edits=[[20, "opponent", 50]], position=20)
        key = self.save(review(), viewer=viewer)["version"]
        for change in [dict(edits=[]), dict(position=270000001), dict(marks=[21, 20]),
                       dict(edits=viewer["edits"]+[[21, "self", 101]])]:
            request = dict(operation="save-video-review", ref=self.refs[0],
                           previous=key, review=review(), focus=1, topic="timing", viewer={**viewer, **change})
            if "edits" in change and not change["edits"]:
                with self.assertRaises(Denied):
                    self.store.request(self.actor, request)
            else:
                self.assertTrue(self.store.request(self.actor, request).get("errors"))
        self.assertEqual(self.read()["saved"]["viewer"], viewer)

    def test_partial_write_rollback_and_corrupt_part(self):
        old = self.save(review())
        with closing(self.store._db()) as db, db:
            db.execute("""CREATE TRIGGER partial_failure BEFORE INSERT ON tournament_video_parts_v2
                WHEN NEW.part=2 BEGIN SELECT RAISE(ABORT,'synthetic interruption'); END""")
        with self.assertRaisesRegex(Denied, "registry_unavailable"):
            self.save(review(530), previous=old["version"])
        self.assertEqual(self.read()["saved"]["review"], review())
        with closing(self.store._db()) as db, db:
            self.assertEqual(db.execute("SELECT count(*) FROM tournament_video_parts_v2").fetchone()[0], 5)
            db.execute("UPDATE tournament_video_parts_v2 SET content='[]' WHERE part=1")
        with self.assertRaises(Denied):
            self.read()

    def test_corrupt_snapshot_header_is_conflict_for_both_versions(self):
        for v, content in ((1, "{"), (2, "null")):
            with self.subTest(schema=v):
                key = self.save(review(30, v), index=v-1)["version"]
                with closing(self.store._db()) as db, db:
                    db.execute("UPDATE tournament_video_reviews_v1 SET content=? WHERE version=?", (content, key))
                with self.assertRaisesRegex(Denied, "incomplete_video_review") as error:
                    self.call("read-video-review", ref=self.refs[v-1])
                self.assertEqual(error.exception.status, 409)

    def test_visual_annotations_are_bounded_with_legacy_edits_preserved(self):
        doc = review(30)
        legacy = [[t, "self", "switch"] for t in range(MAX_VISUAL+1)]
        validate_visual(doc, legacy[:-1])
        with self.assertRaises(ValueError):
            validate_visual(doc, legacy)
        validate_visual(doc, legacy, len(legacy))
