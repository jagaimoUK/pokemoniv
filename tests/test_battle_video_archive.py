"""Private synthetic reviews. No device or production records."""
from contextlib import closing
import json
from unittest import TestCase
from unittest.mock import patch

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

    def test_caption_candidates_v2_round_trip_and_legacy_preservation(self):
        catalog = {"pokemon": [{"speciesId": "dewgong"}],
                   "moves": [{"moveId": "DRILL_RUN", "energy": 40},
                             {"moveId": "ICE_SHARD", "energy": 0}]}
        doc = review(300)
        doc["caption_candidates"] = [[0, "charged_caption_candidate", "dewgong", "DRILL_RUN"]]
        legacy = {k: v for k, v in doc.items() if k != "caption_candidates"}
        with patch("pvpoke_battle_video_team.game_data", return_value=json.dumps(catalog).encode()):
            first = self.save(doc)
            self.assertEqual(self.read()["saved"]["review"], doc)
            preserved = self.save(legacy, previous=first["version"])
            self.assertEqual(preserved["version"], first["version"])
            self.assertEqual(self.read()["saved"]["review"], doc)
            for bad in ([-1, "charged_caption_candidate", "dewgong", "DRILL_RUN"],
                        [0, "charged_caption_candidate", "private_person", "DRILL_RUN"],
                        [0, "charged_caption_candidate", "dewgong", "ICE_SHARD"]):
                with self.assertRaises(ValueError):
                    validate(dict(doc, caption_candidates=[bad]))
            with self.assertRaises(Denied):
                self.call("read-video-review", self.other, ref=self.refs[0])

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


class SceneLinks(SavedGame, TestCase):
    def saved_scene(self, index=0, mark=750000):
        receipt = self.save(review(8), index=index, viewer=dict(marks=[mark], edits=[], position=None))
        return dict(ref=receipt["ref"], version=receipt["version"], source_us=mark)

    def unavailable(self, operation, actor=None, **args):
        with self.assertRaises(Denied) as failure:
            self.call(operation, actor, **args)
        self.assertEqual((failure.exception.status, failure.exception.reason),
                         (404, "video_scene_unavailable"))

    def test_exact_revisit_is_owner_scoped_and_idempotent(self):
        scene = self.saved_scene()
        issue = self.call("issue-video-scene", **scene)
        self.assertEqual(self.call("issue-video-scene", **scene), issue)
        other_scene = self.saved_scene(index=1)
        self.assertNotEqual(self.call("issue-video-scene", **other_scene)["id"], issue["id"])
        read = self.call("read-video-scene", id=issue["id"])
        self.assertEqual(read, dict(asset="f"*64, source_us=750000, file_us=750000,
                                    observation_us=500000, quality="ok", observed=[700,900,300,200],
                                    broadcast=False, expires=issue["expires"]))
        self.unavailable("read-video-scene", self.other, id=issue["id"])
        self.unavailable("issue-video-scene", self.other, **scene)
        self.unavailable("revoke-video-scene", self.other, **scene)
        self.unavailable("issue-video-scene", **dict(scene, source_us=500000))
        self.unavailable("issue-video-scene", **dict(scene, ref=other_scene["ref"]))
        self.assertEqual(self.call("read-video-review", ref=scene["ref"])["version"], scene["version"])

    def test_expiry_revocation_and_reissue(self):
        scene = self.saved_scene()
        with patch("pvpoke_battle_video_review.time.time", return_value=2000000000):
            issue = self.call("issue-video-scene", **scene)
        self.assertEqual(issue["expires"], 2000000000 + 7*86400)
        with patch("pvpoke_battle_video_review.time.time", return_value=issue["expires"]):
            self.unavailable("read-video-scene", id=issue["id"])
            changed = self.call("issue-video-scene", **scene)
            self.assertNotEqual(issue["id"], changed["id"])
            self.assertEqual(self.call("revoke-video-scene", **scene), {"status":"revoked"})
            self.unavailable("read-video-scene", id=changed["id"])

    def test_record_changes_and_removed_saved_marks_invalidate(self):
        scene = self.saved_scene()
        issued = self.call("issue-video-scene", **scene)
        current = self.save(review(8), previous=scene["version"], viewer=dict(marks=[], edits=[], position=None))
        self.unavailable("read-video-scene", id=issued["id"])
        self.unavailable("issue-video-scene", **dict(scene, version=current["version"]))
        current = self.save(review(8), previous=current["version"],
                            viewer=dict(marks=[scene["source_us"]], edits=[], position=None))
        new = self.call("issue-video-scene", **dict(scene, version=current["version"]))
        self.unavailable("read-video-scene", id=issued["id"])
        event = self.call("save-event", name="Synthetic date", date="2026-12-26")["event"]["event_id"]
        self.call("link-records", refs=[scene["ref"]], event_id=event)
        self.unavailable("read-video-scene", id=new["id"])
        moved = self.call("list-records", event_id=event)["records"][0]["ref"]
        moved_link = self.call("issue-video-scene", **dict(scene, ref=moved, version=current["version"]))
        with closing(self.store._db()) as db, db:
            db.execute("DELETE FROM tournament_video_reviews_v1")
        self.unavailable("read-video-scene", id=moved_link["id"])

    def test_deleted_game_cannot_be_reopened_by_its_owner(self):
        scene = self.saved_scene()
        issue = self.call("issue-video-scene", **scene)
        with closing(self.store._db()) as db, db:
            self.assertGreater(db.execute("DELETE FROM tournament_games_v1").rowcount, 0)
        self.unavailable("read-video-scene", id=issue["id"])
