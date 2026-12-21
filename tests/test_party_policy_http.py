"""Run the existing party analysis HTTP path and check its final policy summary."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest
from urllib.request import Request, urlopen


class PartyPolicyHTTPTests(unittest.TestCase):
    def test_existing_party_analysis_returns_final_fixed_policy_comparison(self):
        root = Path(__file__).resolve().parents[1]
        env = dict(os.environ, PVP_TEAM_BATTLE_ENABLED="1")
        with subprocess.Popen([sys.executable, "tests/party_strategy_fixture_server.py"],
                              cwd=root, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env=env) as proc:
            try:
                first = proc.stdout.readline()
                self.assertTrue(first, "isolated party HTTP fixture could not start")
                conf = json.loads(first)

                def post(action, data):
                    req = Request(conf["url"] + "/app-api/party/" + action,
                                  json.dumps(data).encode(),
                                  {"Authorization": "Bearer " + conf["key"],
                                   "Content-Type": "application/json"})
                    with urlopen(req, timeout=15) as res:
                        return json.load(res)

                with urlopen(conf["url"] + "/app/party", timeout=15) as res:
                    self.assertIn("function renderPolicyComparison(", res.read().decode())
                rows = json.loads((root / "tests/fixtures/strategy_rows.json").read_text())[:6]
                request = {"mode": "analyze", "quality": {"intent": "current"},
                           "members": rows, "opponents": rows[1:] + rows[:1]}
                job = post("start", request)
                deadline = time.monotonic() + 35
                while time.monotonic() < deadline:
                    body = post("status", {"job_id": job["job_id"]})
                    if body["status"] == "done":
                        break
                    self.assertNotIn(body["status"], ("error", "cancelled"), body.get("message"))
                    progress = (body.get("static_result") or {}).get("quality") or {}
                    self.assertNotIn("policy_comparison", progress)
                    time.sleep(0.5)  # Local fixture job, not CI or production polling.
                else:
                    self.fail("isolated party job did not finish")
                q = body["result"]["quality"]
                self.assertEqual(q["status"], "evaluated", q)
                self.assertEqual(q["recommended"], 0)
                comp = q["policy_comparison"]
                self.assertEqual(comp["policies"], ["standard", "hold"])
                self.assertEqual(comp["requested_pairs"], 4)
                self.assertGreater(comp["completed_pairs"], 0, comp)
                self.assertEqual(comp["completed_pairs"] + comp["excluded_pairs"], 4)
                self.assertEqual(len(comp["paired_outcomes"]), comp["completed_pairs"])
                self.assertEqual(len(comp["excluded_cases"]), comp["excluded_pairs"])
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=8)
