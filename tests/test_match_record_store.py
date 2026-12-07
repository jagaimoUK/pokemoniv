from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pvpoke_app_access import AppAccess
from pvpoke_match_record_csv import normalize_record
from test_battle_api import ServerFixture, gateway, post


class MatchRecordGatewayTests(ServerFixture):
    handler = gateway.Handler
    url = "/app-api/match-record"

    def setUp(self):
        super().setUp()
        self.root = Path(self.enterContext(TemporaryDirectory()))
        archive = self.root / "pvpoke_archives"
        archive.mkdir()
        self.existing = archive / "battle_analysis.sqlite3"
        with closing(sqlite3.connect(self.existing)) as db, db:
            db.execute("CREATE TABLE existing_data (content TEXT)")
            db.execute("INSERT INTO existing_data VALUES ('original')")
        self.digest = hashlib.sha256(self.existing.read_bytes()).digest()
        self.store = archive / "match_records.sqlite3"
        self.record = json.loads(
            (Path(__file__).parent / "fixtures" / "match-record-csv-demo.json").read_bytes()
        )[0]
        self.key = "Bearer " + gateway.API_KEY
        self.oauth = "Bearer test-oauth-token"
        self.access = AppAccess()
        self.enterContext(patch.dict(os.environ, {
            "PVP_ARCHIVE_DIR": str(self.root), "PVP_MATCH_RECORD_ENABLED": "1",
        }))
        self.enterContext(patch.multiple(gateway, AUTH0_ENABLED=True,
                                       AUTH0_ISSUER="https://auth.example.invalid/",
                                       AUTH0_ALLOWED_SUB="synthetic-subject",
                                       RATE_BUDGET=gateway.RateBudget(), APP_ACCESS=self.access))
        self.enterContext(patch.object(
            gateway, "oauth_token_valid",
            side_effect=lambda token, rate_checker: token in {
                self.oauth, "Bearer test-oauth-token-renewed",
            },
        ))

    def send(self, body, token=None):
        return post(self.server, self.url, body, token=token)

    def test_owner_scopes_preserve_existing_database_and_reject_conflicts(self):
        ref = {"battle_id": self.record["battle_id"]}
        changed = dict(self.record, outcome="loss")
        self.assertEqual(self.send({"record": self.record}, self.key), (201, {"created": True}))
        self.assertEqual(self.send({"record": self.record}, self.key), (200, {"created": False}))
        self.assertEqual(self.send({"record": changed}, self.key)[0], 409)
        self.assertEqual(self.send(ref, self.oauth)[0], 404)
        self.assertEqual(self.send({"record": changed}, self.oauth)[0], 201)
        self.assertEqual(self.send(ref, "Bearer test-oauth-token-renewed"),
                         (200, {"record": normalize_record(changed)}))
        self.assertEqual(self.send(ref, self.key), (200, {"record": normalize_record(self.record)}))
        self.assertEqual(hashlib.sha256(self.existing.read_bytes()).digest(), self.digest)

    def test_disabled_unauthorized_and_spoofed_owner_requests_do_not_write(self):
        payload = {"record": self.record}
        with patch.object(gateway.BROWSER_LOGIN, "valid", return_value=True) as cookie:
            self.assertEqual(self.send(payload)[0], 401)
            cookie.assert_not_called()
        session = self.access.issue("http://127.0.0.1")["url"].split("#access=")[1]
        self.assertEqual(self.send(payload, "Bearer " + session)[0], 401)
        self.assertEqual(post(self.server, self.url, payload, token=self.key,
                              origin="https://cross-site.example.invalid")[0], 403)
        self.assertEqual(post(self.server, self.url, payload, token=self.key,
                              content_type="text/plain")[0], 415)
        self.assertEqual(self.send(dict(payload, owner="instance"), self.oauth)[0], 400)
        self.assertEqual(self.send({"record": dict(self.record, source="simulation")}, self.key)[0], 400)
        with patch.dict(os.environ, {"PVP_MATCH_RECORD_ENABLED": "0"}):
            self.assertEqual(self.send(payload, self.key)[0], 404)
        self.assertFalse(self.store.exists())

    def test_concurrent_retries_keep_one_row(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            codes = list(pool.map(lambda _: self.send({"record": self.record}, self.key)[0], range(6)))
        self.assertEqual(sorted(codes), [200, 200, 200, 200, 200, 201])
        with closing(sqlite3.connect(self.store)) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone(), ("ok",))
            self.assertEqual(db.execute("SELECT count(*) FROM match_records_v1").fetchone(), (1,))
