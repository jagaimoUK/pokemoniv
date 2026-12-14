"""Synthetic tests: no network, no live battles, no database deletion."""
import tempfile
import threading
import unittest
from pathlib import Path

from pvpoke_app_batch import DurableSelectionBatch

SHA = "a" * 64
CAND = {"species": "quagsire", "fast": "MUD_SHOT", "charged1": "AQUA_TAIL", "charged2": "STONE_EDGE"}


def plan(count=2, request="request-0123456789"):
    return {
        "request_id": request, "batch_mode": "simple", "report_format": "app",
        "meta_sha256": SHA, "meta_preset_id": "legacy",
        "policy": {"meaningful_win_lead": 20},
        "jobs": [
            {"candidate": CAND, "ivs": "0,11,12", "name": "ヌオー",
             "batch_mode": "simple", "moveset_group": str(i)}
            for i in range(count)
        ],
    }


class Runner:
    def __init__(self, gate=None, failures=0):
        self.calls = []
        self.gate = gate
        self.failures = failures

    def run(self, **kwargs):
        self.calls.append(kwargs)
        if self.gate is not None:
            self.gate.wait(2)
        if self.failures:
            self.failures -= 1
            raise RuntimeError("temporary engine failure")
        return {"run_ref": kwargs["request_id"], "state": "done", "complete": True,
                "meta_sha256": SHA, "calculation_version": "b" * 64,
                "candidate": kwargs["candidate"], "selection": {"complete": True},
                "reports": {}, "total_ratings_checked": 6}

    def result(self, ref, wait_seconds=0):
        raise AssertionError("Immediate fake jobs never require polling")

    def cancel(self, ref):
        return {"cancelled": True}


class DurableBatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "private" / "batches.sqlite3"

    def settled(self, app, batch_id, state):
        worker = app._workers.get(batch_id)
        if worker:
            worker.join(5)
        result = app.status(batch_id, include_results=True)
        self.assertEqual(result["state"], state, result)
        return result

    def test_batch_runs_to_completion_without_browser_polling(self):
        worker = Runner()
        app = DurableSelectionBatch(worker, self.path, retry_delay=0)
        bid = app.start(plan(3))["batch_id"]
        done = self.settled(app, bid, "done")
        self.assertEqual((done["index"], done["total"], len(done["results"])), (3, 3, 3))
        self.assertEqual(len(worker.calls), 3)
        self.assertEqual(done["results"][1]["display_name"], "ヌオー")
        self.assertEqual(done["results"][1]["moveset_group"], "1")
        self.assertTrue(self.path.is_file())

    def test_idempotent_start_and_no_unrelated_replay(self):
        gate = threading.Event()
        worker = Runner(gate)
        app = DurableSelectionBatch(worker, self.path, retry_delay=0)
        first = plan()
        bid = app.start(first)["batch_id"]
        self.assertEqual(app.start(first)["batch_id"], bid)
        altered = plan()
        altered["jobs"][0]["ivs"] = "2,15,13"
        with self.assertRaisesRegex(ValueError, "異なる計算条件"):
            app.start(altered)
        with self.assertRaisesRegex(ValueError, "前の計算"):
            app.start(plan(request="request-9876543210"))
        gate.set()
        self.settled(app, bid, "done")
        self.assertEqual(len(worker.calls), 2)

    def test_recover_completed_checkpoint_without_recalculating_prior_results(self):
        first = DurableSelectionBatch(Runner(), self.path, retry_delay=0)
        bid = first.start(plan(2))["batch_id"]
        self.settled(first, bid, "done")
        with first._db() as db:
            db.execute("""UPDATE batches SET state='running',idx=1,
                lease_owner=NULL,lease_until=0 WHERE id=?""", (bid,))
            db.execute("DELETE FROM batch_results WHERE batch_id=? AND idx=1", (bid,))
        recovered_worker = Runner()
        recovered = DurableSelectionBatch(recovered_worker, self.path, retry_delay=0)
        recovered.recover()
        state = self.settled(recovered, bid, "done")
        self.assertEqual(state["index"], 2)
        self.assertEqual(len(recovered_worker.calls), 1)
        self.assertEqual(len(state["results"]), 2)

    def test_bounded_failures_pause_and_explicit_resume(self):
        worker = Runner(failures=4)
        app = DurableSelectionBatch(worker, self.path, retry_delay=0)
        bid = app.start(plan(2))["batch_id"]
        paused = self.settled(app, bid, "paused")
        self.assertEqual(paused["index"], 0)
        worker.failures = 0
        app.resume(bid)
        done = self.settled(app, bid, "done")
        self.assertEqual(done["index"], 2)
        self.assertEqual(len(done["results"]), 2)

    def test_cancel_while_running_does_not_start_following_jobs(self):
        gate = threading.Event()
        worker = Runner(gate)
        app = DurableSelectionBatch(worker, self.path, retry_delay=0)
        bid = app.start(plan(3))["batch_id"]
        app.cancel(bid)
        gate.set()
        done = self.settled(app, bid, "cancelled")
        self.assertLessEqual(done["index"], 1)
        self.assertLessEqual(len(worker.calls), 1)

    def test_species_queue_removal_keeps_started_job_and_can_restore_after_completion(self):
        started, finish = threading.Event(), threading.Event()

        class BlockingRunner(Runner):
            def run(self, **kwargs):
                if not self.calls:
                    started.set()
                    if not finish.wait(3):
                        raise AssertionError("test never released first job")
                return super().run(**kwargs)

        worker = BlockingRunner()
        app = DurableSelectionBatch(worker, self.path, retry_delay=0)
        payload = plan(4)
        for job in payload["jobs"][1:3]:
            job["candidate"] = dict(CAND, species="clefable_mega", mega_level=3)
            job["batch_mode"] = "detailed"
            job["rules"] = {"cup_id": "great_mega", "allow_cp_downscaling": True}
        payload["jobs"][2]["candidate"]["charged2"] = "MOONBLAST"
        bid = app.start(payload)["batch_id"]
        try:
            self.assertTrue(started.wait(3))
            removed = app.edit_queue(bid, ["quagsire", "clefable_mega"])
            self.assertEqual((removed["total"], removed["index"], removed["started"]), (1, 0, True))
            self.assertFalse(removed["discard_safe"])
        finally:
            finish.set()
        done = self.settled(app, bid, "done")
        first_result = done["results"][0]
        self.assertEqual(len(worker.calls), 1)
        app.edit_queue(bid, undo=True)
        done = self.settled(app, bid, "done")
        self.assertEqual(len(worker.calls), 4)
        self.assertEqual(done["results"][0], first_result)
        self.assertEqual(worker.calls[1]["batch_mode"], "detailed")
        self.assertEqual(worker.calls[1]["rules"]["cup_id"], "great_mega")
        self.assertEqual(app.status(bid, result_index=2)["result"], done["results"][2])

    def test_mismatched_meta_pauses_without_checkpoint(self):
        class WrongMeta(Runner):
            def run(self, **kwargs):
                response = super().run(**kwargs)
                response["meta_sha256"] = "c" * 64
                return response
        app = DurableSelectionBatch(WrongMeta(), self.path, retry_delay=0)
        bid = app.start(plan(2))["batch_id"]
        state = self.settled(app, bid, "paused")
        self.assertEqual(state["index"], 0)
        self.assertEqual(state["results"], [])

    def test_requires_frozen_meta_before_creating_job(self):
        app = DurableSelectionBatch(Runner(), self.path, retry_delay=0)
        missing = plan()
        del missing["meta_sha256"]
        with self.assertRaisesRegex(ValueError, "SHA256"):
            app.start(missing)
        self.assertIsNone(app.latest()["batch_id"])

    def test_reject_invalid_inputs_without_overwriting_saved_data(self):
        app = DurableSelectionBatch(Runner(), self.path, retry_delay=0)
        bid = app.start(plan())["batch_id"]
        self.settled(app, bid, "done")
        bad = plan(request="request-9876543210")
        bad["jobs"][0]["ivs"] = "15,15,16"
        with self.assertRaises(ValueError):
            app.start(bad)
        with self.assertRaises(ValueError):
            app.status("not-our-id")
        self.assertEqual(app.status(bid)["state"], "done")
        self.assertEqual(app.latest()["batch_id"], bid)

    def test_update_selection_modes_updates_unstarted_and_requeues_started_or_done(self):
        started, finish = threading.Event(), threading.Event()
        requeued_started, finish_requeued = threading.Event(), threading.Event()

        class BlockingFirstRunner(Runner):
            def run(self, **kwargs):
                if not self.calls:
                    started.set()
                    if not finish.wait(3):
                        raise AssertionError("first job did not finish")
                if len(self.calls) == 4:
                    requeued_started.set()
                    if not finish_requeued.wait(3):
                        raise AssertionError("requeued job did not finish")
                return super().run(**kwargs)

        worker = BlockingFirstRunner()
        app = DurableSelectionBatch(worker, self.path, retry_delay=0)
        payload = plan(3)
        # Job 0 & 1 share moveset_group "0" (quagsire); job 2 is unstarted group "1" (clefable).
        payload["jobs"][0]["moveset_group"] = 0
        payload["jobs"][1] = {
            "candidate": dict(CAND, charged2="MUD_BOMB"), "ivs": "0,11,12", "name": "ヌオー",
            "batch_mode": "simple", "moveset_group": 0,
        }
        payload["jobs"][2] = {
            "candidate": {"species": "clefable", "fast": "FAIRY_WIND", "charged1": "MOONBLAST", "charged2": "SWIFT"},
            "ivs": "0,15,15", "name": "ピクシー", "batch_mode": "simple", "moveset_group": 1,
        }
        bid = app.start(payload)["batch_id"]
        try:
            self.assertTrue(started.wait(3))
            # Flip unstarted clefable -> detailed, and already-started quagsire -> detailed.
            updated = app.update_selection_modes(bid, {"clefable": "detailed", "quagsire": "detailed"})
            jobs = updated["plan"]["jobs"]
            # Job 0 stays simple (started), old pending job 1 dropped, clefable flipped in place,
            # and 2 new detailed quagsire jobs appended in a new moveset_group.
            self.assertEqual(jobs[0]["batch_mode"], "simple")
            self.assertTrue(jobs[0].get("superseded"))
            self.assertEqual(jobs[1]["candidate"]["species"], "clefable")
            self.assertEqual(jobs[1]["batch_mode"], "detailed")
            requeued = [j for j in jobs[2:] if j["candidate"]["species"] == "quagsire"]
            self.assertEqual(len(requeued), 2)
            self.assertTrue(all(j["batch_mode"] == "detailed" for j in requeued))
            self.assertNotEqual(requeued[0]["moveset_group"], 0)
        finally:
            finish.set()
        done = self.settled(app, bid, "done")
        self.assertEqual(done["index"], 4)
        self.assertEqual([c["batch_mode"] for c in worker.calls], ["simple", "detailed", "detailed", "detailed"])

        # After completion, switching clefable back to simple queues a fresh recalculation and respawns.
        try:
            restarted = app.update_selection_modes(bid, {"clefable": "simple"})
            self.assertTrue(requeued_started.wait(3), "the edited job must actually start")
            # The fake worker stays active until this observation is complete.
            self.assertEqual(restarted["state"], "running")
            self.assertEqual(restarted["plan"]["jobs"][-1]["candidate"]["species"], "clefable")
            self.assertEqual(restarted["plan"]["jobs"][-1]["batch_mode"], "simple")
        finally:
            finish_requeued.set()
        done2 = self.settled(app, bid, "done")
        self.assertEqual(done2["index"], 5)
        self.assertEqual(worker.calls[-1]["candidate"]["species"], "clefable")
        self.assertEqual(worker.calls[-1]["batch_mode"], "simple")

    def test_failed_engine_records_sanitized_error_detail_and_clears_on_resume(self):
        resuming = threading.Event()
        entered = threading.Event()
        release = threading.Event()

        class LeakyErrorRunner(Runner):
            def run(self, **kwargs):
                if resuming.is_set():
                    entered.set()
                    if not release.wait(5):
                        raise AssertionError("test did not release the resumed runner")
                raise RuntimeError(
                    r"crash at C:\secret\pvpoke_worker.js calling https://10.0.0.5:8080/internal Authorization: Bearer topsecret123"
                )

        worker = LeakyErrorRunner()
        app = DurableSelectionBatch(worker, self.path, retry_delay=0)
        bid = app.start(plan(1))["batch_id"]
        paused = self.settled(app, bid, "paused")
        detail = paused["error_detail"]
        self.assertIsNotNone(detail)
        self.assertIn(bid, detail)
        self.assertIn("quagsire", detail)
        self.assertIn("MUD_SHOT", detail)
        self.assertIn("[path]", detail)
        self.assertIn("[url]", detail)
        self.assertIn("[redacted]", detail)
        self.assertNotIn("topsecret123", detail)
        self.assertNotIn("C:\\secret", detail)
        # Observe the cleared status before the restarted engine can fail again.
        resuming.set()
        try:
            resumed = app.resume(bid)
            self.assertTrue(entered.wait(5))
            self.assertEqual(resumed["state"], "running")
            self.assertIsNone(resumed["error_detail"])
        finally:
            release.set()
        failed_again = self.settled(app, bid, "paused")
        self.assertIn("[redacted]", failed_again["error_detail"])
        self.assertNotIn("topsecret123", failed_again["error_detail"])


if __name__ == "__main__":
    unittest.main()
