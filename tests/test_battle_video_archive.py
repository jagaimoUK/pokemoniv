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


class SceneVoiceNotes(SavedGame, TestCase):
    def target(self, index=0, offset=0, extra_marks=()):
        doc = review(8)
        doc["stream"] = dict(schema="battle_video_stream_position_v1", boundary="manual",
                             offset_us=offset, end_us=4000000)
        mark = offset + 750000
        saved = self.save(doc, index=index, viewer=dict(marks=[mark, *extra_marks], edits=[], position=None))
        return dict(ref=saved["ref"], version=saved["version"], source_us=mark, asset=doc["asset"])

    def store_note(self, target, note, previous=0, actor=None):
        return self.call("save-video-scene-note", actor, **target, note=note, previous=previous)

    def read_note(self, target):
        data = self.call("read-video-scene-note", **target)
        self.assertRegex(data.pop("draft_scope"), r"^[0-9a-f]{64}$")
        data.pop("cleared_revision")
        return data

    def history(self, target, offset=0):
        return self.call("list-video-scene-note-history", ref=target["ref"], offset=offset)

    def remove_history(self, target, previous, *, current=None, actor=None):
        return self.call("delete-video-scene-note-history", actor, ref=(current or target)["ref"],
                         saved_ref=target["ref"], version=target["version"], source_us=target["source_us"],
                         previous=previous)

    def denied(self, status, operation, actor=None, **args):
        with self.assertRaises(Denied) as error:
            self.call(operation, actor, **args)
        self.assertEqual(error.exception.status, status)

    def test_offset_timing_same_link_and_unchanged_rehearsal_input(self):
        offset = 130000000
        target = self.target(offset=offset)
        link_args = {key: value for key, value in target.items() if key != "asset"}
        link = self.call("issue-video-scene", **link_args)
        review_before = self.call("read-video-review", ref=target["ref"])
        note = dict(text="交代を見直す\n次は時刻を確認", speech_start_us=offset+1300000,
                    speech_end_us=offset+1800000)
        self.assertEqual(self.store_note(target, note), dict(revision=1, note=note))
        self.assertEqual(self.read_note(target), dict(revision=1, note=note))
        scene = self.call("read-video-scene", id=link["id"])
        self.assertEqual(scene["source_us"], offset + 750000)
        self.assertEqual(scene["file_us"], 750000)
        self.assertEqual(scene["observation_us"], offset + 500000)
        self.assertEqual(scene["voice_note"], note)
        self.assertEqual(self.call("issue-video-scene", **link_args), link)
        self.assertEqual(self.call("read-video-review", ref=target["ref"]), review_before)
        self.assertEqual(self.call("list-records"), self.records)
        self.denied(400, "save-video-scene-note", **target, previous=1,
                    note=dict(note, speech_start_us=1300000, speech_end_us=1800000))
        with patch("pvpoke_battle_video_review.time.time", return_value=link["expires"]):
            self.denied(404, "read-video-scene", id=link["id"])
            self.assertEqual(self.call("read-video-scene-note", **target)["note"], note)

    def test_silence_missing_times_and_conflicting_edits_or_deletion(self):
        target = self.target()
        self.assertEqual(self.read_note(target), dict(revision=0, note=None))
        note = dict(text="無音の録画から手動で追記", speech_start_us=None, speech_end_us=None)
        self.assertEqual(self.store_note(target, note), dict(revision=1, note=note))
        update = dict(note, text="聞き取れた終わりだけ記録", speech_end_us=2400000)
        self.assertEqual(self.store_note(target, update, 1), dict(revision=2, note=update))
        self.denied(409, "save-video-scene-note", **target, previous=1, note=note)
        self.assertEqual(self.store_note(target, None, 2), dict(revision=3, note=None))
        self.denied(409, "save-video-scene-note", **target, previous=2, note=update)
        self.assertEqual(self.read_note(target), dict(revision=3, note=None))
        for bad in [dict(note, text=" \n "), dict(note, text="x"*301), dict(note, speech_start_us=True),
                    dict(note, speech_start_us=1600000, speech_end_us=1500000), dict(note, speech_end_us=4000001),
                    dict(note, speech_start_us=4000000), dict(note, audio="base64")]:
            self.denied(400, "save-video-scene-note", **target, previous=3, note=bad)

    def test_wrong_original_game_owner_and_review_version(self):
        target = self.target()
        other = self.target(index=1)
        note = dict(text="本人の所感", speech_start_us=None, speech_end_us=None)
        for invalid, actor in [(dict(target, asset="b"*64), self.actor), (target, self.other),
                               (dict(target, ref=other["ref"]), self.actor),
                               (dict(target, source_us=750001), self.actor)]:
            self.denied(404, "read-video-scene-note", actor, **invalid)
            self.denied(404, "save-video-scene-note", actor, **invalid, previous=0, note=note)
        self.store_note(target, note)
        changed = self.save(review(9), previous=target["version"],
                            viewer=dict(marks=[target["source_us"]], edits=[], position=None))
        self.denied(404, "read-video-scene-note", **target)
        self.denied(404, "save-video-scene-note", **target, previous=1, note=note)
        self.assertEqual(self.read_note(dict(target, version=changed["version"])), dict(revision=0, note=None))

    def test_history_preserves_original_body_and_unknown_date_then_deletes_old_version(self):
        target = self.target()
        before = dict(text="初回の本人の所感", speech_start_us=None, speech_end_us=1400000)
        after = dict(text="訂正した本人の所感", speech_start_us=1100000, speech_end_us=None)
        binding = self.call("read-video-scene-note", **target)["draft_scope"]
        self.store_note(target, before)
        # A legacy current row has no logged edit date.
        with closing(self.store._db()) as db, db:
            db.execute("DELETE FROM tournament_video_scene_note_history_v1")
        self.assertIsNone(self.history(target)["entries"][0]["edited_at_ms"])
        with patch("pvpoke_battle_video_review.time.time_ns", return_value=1_800_000_000_001_000_000):
            self.store_note(target, after, 1)
        newest, oldest = self.history(target)["entries"]
        self.assertEqual((newest["note"], oldest["note"]), (after, before))
        self.assertEqual((newest["edited_at_ms"], oldest["edited_at_ms"]), (1800000000001, None))
        self.assertEqual((newest["revision"], oldest["revision"]), (2, 1))
        self.assertTrue(all(row["current_review"] for row in (newest, oldest)))
        self.assertEqual(self.call("read-video-scene-note", **target)["draft_scope"], binding)

        other = self.target(index=1)
        self.assertNotEqual(self.call("read-video-scene-note", **other)["draft_scope"], binding)
        self.assertEqual(self.history(other)["entries"], [])
        self.denied(404, "list-video-scene-note-history", self.other, ref=target["ref"], offset=0)
        for current, actor in [(other, self.actor), (target, self.other)]:
            with self.assertRaises(Denied) as error:
                self.remove_history(target, 2, current=current, actor=actor)
            self.assertEqual(error.exception.status, 404)

        changed = self.save(review(9), previous=target["version"],
                            viewer=dict(marks=[target["source_us"]], edits=[], position=None))
        current = dict(target, version=changed["version"])
        self.assertNotEqual(self.call("read-video-scene-note", **current)["draft_scope"], binding)
        self.denied(404, "read-video-scene-note", **target)
        self.assertTrue(all(not row["current_review"] for row in self.history(current)["entries"]))
        self.store_note(current, after)
        self.denied(409, "delete-video-scene-note-history", ref=current["ref"],
                    saved_ref=target["ref"], version=target["version"], source_us=target["source_us"], previous=1)
        self.assertEqual(self.remove_history(target, 2, current=current), dict(revision=3, note=None))
        self.assertEqual([row["version"] for row in self.history(current)["entries"]], [current["version"]])
        with closing(self.store._db()) as db, db:
            row = db.execute("SELECT revision,content FROM tournament_video_scene_notes_v1 WHERE version=?",
                             (target["version"],)).fetchone()
            self.assertEqual(row, (3, None))
            self.assertFalse(db.execute("SELECT 1 FROM tournament_video_scene_note_history_v1 WHERE version=?",
                                        (target["version"],)).fetchone())

    def test_history_remains_owner_manageable_after_record_ref_changes(self):
        target = self.target()
        note = dict(text="大会を変更する前の所感", speech_start_us=None, speech_end_us=None)
        self.store_note(target, note)
        event = self.call("save-event", name="合成大会")["event"]["event_id"]
        self.call("link-records", event_id=event, refs=[target["ref"]])
        current_ref, = [r["ref"] for r in self.call("list-records")["records"] if r["event_id"] == event]
        self.assertNotEqual(current_ref, target["ref"])
        current = dict(target, ref=current_ref)
        self.denied(409, "list-video-scene-note-history", ref=target["ref"], offset=0)
        entry, = self.history(current)["entries"]
        self.assertFalse(entry["current_review"])
        self.assertEqual(entry["note"], note)
        self.assertEqual(self.remove_history(target, 1, current=current), dict(revision=2, note=None))
        self.assertEqual(self.history(current)["entries"], [])

    def test_deletion_boundary_survives_new_writes_only_for_the_same_scene(self):
        target = self.target(extra_marks=[1250000])
        other = dict(target, source_us=1250000)
        note = dict(text="本人の所感", speech_start_us=None, speech_end_us=None)

        def boundary(scene):
            return self.call("read-video-scene-note", **scene)["cleared_revision"]

        self.assertEqual(boundary(target), 0)
        self.store_note(other, note)
        self.store_note(target, note)
        self.store_note(target, dict(note, text="訂正"), 1)
        self.assertEqual(boundary(target), 0)
        self.assertEqual(self.remove_history(target, 2), dict(revision=3, note=None))
        self.assertEqual(boundary(target), 3)
        self.denied(409, "save-video-scene-note", **target, previous=2, note=note)
        self.store_note(target, dict(note, text="新規入力"), 3)
        self.store_note(target, dict(note, text="新規入力の訂正"), 4)
        self.assertEqual(boundary(target), 3)
        self.assertEqual(boundary(other), 0)
        self.assertEqual(self.read_note(other), dict(revision=1, note=note))

    def test_history_pages_and_simultaneous_correction_and_deletion(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        target = self.target()
        before = dict(text="本人の所感", speech_start_us=None, speech_end_us=None)
        for i in range(13):
            self.store_note(target, dict(before, text=f"所感 {i}"), i)
        first = self.history(target)
        second = self.history(target, first["next_offset"])
        self.assertEqual([row["revision"] for row in first["entries"] + second["entries"]], list(range(13, 0, -1)))
        self.assertIsNone(second["next_offset"])

        barrier = Barrier(2)
        def attempt(action):
            barrier.wait(timeout=5)
            try:
                return action()["revision"]
            except Denied as error:
                return error.status
        with ThreadPoolExecutor(2) as pool:
            modify = pool.submit(attempt, lambda: self.store_note(target, before, 13))
            remove = pool.submit(attempt, lambda: self.remove_history(target, 13))
            self.assertCountEqual([modify.result(), remove.result()], [14, 409])
        self.remove_history(target, 14)
        self.assertEqual(self.history(target)["entries"], [])
        self.denied(409, "save-video-scene-note", **target, previous=13, note=before)
