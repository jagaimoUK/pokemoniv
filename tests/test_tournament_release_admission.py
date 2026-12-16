import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import pvpoke_tournament_gateway as g

class ReleaseBoundary(unittest.TestCase):
    def setUp(self):
        self.args={"operation":"run","report":{"synthetic":True},"action":"commentary","fixed_case":None}
        payload={k:self.args[k] for k in ("report","action","fixed_case")}
        self.policy={"mode":"synthetic-hydrogen-v1","project_id":"synthetic-project",
            "confirmed_until":int(time.time())+60,
            "payload_sha256":hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":")).encode()).hexdigest()}
        self.env={"PVP_TOURNAMENT_AI_ENABLED":"1","PVP_TOURNAMENT_AI_PROVIDER_ENABLED":"1",
                  "PVP_TOURNAMENT_GEMINI_KEY":"fake-for-test-only"}
    def enabled(self):
        return dict(self.env, PVP_TOURNAMENT_AI_FREE_SMOKE=json.dumps(self.policy))
    def test_old_toggle_never_enables(self):
        with self.assertRaisesRegex(g.Denied,"free_smoke_not_configured"):
            g.release_payload(self.env,self.args)
    def test_exact_synthetic_case_only(self):
        g.release_payload(self.enabled(),self.args)
        for args in [dict(self.args,report={"synthetic":True,"extra":"not approved"}),
                     dict(self.args,action="hypotheses"),dict(self.args,fixed_case={})]:
            with self.assertRaisesRegex(g.Denied,"synthetic_smoke_only"):
                g.release_payload(self.enabled(),args)
    def test_only_short_window_and_explicit_project(self):
        for change in [{"confirmed_until":0},{"confirmed_until":int(time.time())+7200},
                       {"project_id":""},{"mode":"general"}]:
            orig=self.policy.copy()
            self.policy.update(change)
            with self.assertRaisesRegex(g.Denied,"free_smoke_not_configured"):
                g.release_admission(self.enabled())
            self.policy=orig
    def test_absent_sdk_fails_before_vendor(self):
        with tempfile.TemporaryDirectory() as d, patch.object(g,"release_sdk_available",return_value=False), patch.object(g,"sdk_session") as sdk:
            with self.assertRaisesRegex(g.Denied,"provider_sdk_unavailable"):
                g.live_gateway(object(),storage=Path(d),environment=self.enabled())
            sdk.assert_not_called()

    def test_smoke_is_one_durable_attempt_even_after_reopen(self):
        with tempfile.TemporaryDirectory() as d:
            file=Path(d)/"synthetic.sqlite3"
            g.Preferences(file).claim_smoke("synthetic-project","0"*64)
            with self.assertRaisesRegex(g.Denied,"synthetic_smoke_consumed"):
                g.Preferences(file).claim_smoke("synthetic-project","0"*64)
