"""Real Web proxy, internal gateway and optional approved native context."""
import os
import unittest
from unittest import mock

import pvpoke_tactical_b05 as b05
import pvpoke_tactical_b06 as b06
import test_tactical_b05_http as previous


class B06HTTPTests(unittest.TestCase):
    setUp = previous.B05HTTPTests.setUp
    server = previous.B05HTTPTests.server
    request = previous.B05HTTPTests.request
    close_battles = previous.B05HTTPTests.close_battles
    page = previous.B05HTTPTests.page

    def test_default_off_and_upstream_toggle(self):
        request = {"stage": b05.STAGES[0]}
        with mock.patch.dict(os.environ, {"PVP_TACTICAL_B06_ENABLED": "0"}):
            self.assertNotIn(b'id="b06-compare"', self.page())
            self.assertEqual(self.request(b06.OPERATION, request)[0], 404)
        with mock.patch.dict(os.environ, {"PVP_TACTICAL_B06_ENABLED": "1", b05.ENABLE: "0"}):
            self.assertNotIn(b'id="b06-compare"', self.page())
            self.assertEqual(self.request(b06.OPERATION, request)[0], 404)

    def test_auth_strict_schema_and_global_compute_gate(self):
        request = {"stage": b05.STAGES[0]}
        with mock.patch.dict(os.environ, {"PVP_TACTICAL_B06_ENABLED": "1"}):
            self.assertIn(b'id="b06-compare"', self.page())
            self.assertEqual(self.request(b06.OPERATION, request, headers={}, headers_only=True)[0], 401)
            self.assertEqual(self.request(b06.OPERATION, request, headers={
                **self.root, "Origin": "https://untrusted.example.invalid"}, headers_only=True)[0], 403)
            self.assertEqual(self.request(b06.OPERATION, {**request, "seeds": [0]})[0], 400)
            self.assertEqual(self.request(b06.OPERATION, {"stage": b05.SELECTED_STAGE})[0], 400)
            with mock.patch.object(previous.real.web, "try_reserve_compute", return_value=None):
                self.assertEqual(self.request(b06.OPERATION, request)[0], 409)
            self.assertFalse(self.sessions._sessions)

    def test_existing_owner_compute_limit_applies(self):
        payload = {"stage": b05.STAGES[0]}
        with mock.patch.dict(os.environ, {"PVP_TACTICAL_B06_ENABLED": "1"}), mock.patch.object(
            b06, "compare", return_value={"stage": b05.STAGES[0], "status": "uncomputed"}
        ) as worker:
            for _ in range(12):
                self.assertEqual(self.request(b06.OPERATION, payload)[0], 200)
            self.assertEqual(self.request(b06.OPERATION, payload)[0], 429)
            self.assertEqual(worker.call_count, 12)

    @unittest.skipUnless(os.environ.get("PINNED_GM"), "requires pinned approved battle data")
    def test_exact_native_comparison_no_live_session_or_history(self):
        with mock.patch.dict(os.environ, {"PVP_TACTICAL_B06_ENABLED": "1"}):
            for stage, wins in zip(b05.STAGES, ([4, 4, 0], [4, 0, 4], [4, 4, 4]), strict=True):
                status, result = self.request(b06.OPERATION, {"stage": stage})
                self.assertEqual(status, 200, result)
                self.assertEqual(result["status"], "complete", result)
                self.assertEqual([row["wins"] for row in result["choices"]], wins)
                self.assertEqual(result["completed_pairs"], 4)
                self.assertNotIn("opponent_team", result)
            self.assertFalse(self.sessions._sessions)
            self.assertFalse(previous.history.HistoryStore(self.work).path.exists())
