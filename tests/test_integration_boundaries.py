"""Synthetic owner and restart boundaries of the party workspace."""
import ast
from copy import deepcopy
from email.message import Message
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from test_party_diagnostic import fixture, selection
from pvpoke_party_backend import PartyBuilder
import pvpoke_tactical_history as history


class IntegrationBoundaries(TestCase):
    def test_reopen_after_other_owners_jobs(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, PVP_ARCHIVE_DIR=tmp):
            work = Path(tmp)
            b = PartyBuilder(work)
            report, args = fixture(future=True)
            target = selection(report)
            def finish(jid, owner):
                b._active, b._active_run_owner = jid, owner
                b._record(jid, "queued", {})
                with patch.object(b, "_compute", return_value=dict(workspace=deepcopy(report))):
                    b._worker(jid, args, None, None, None, None, work, threading.RLock())
            other = "oauth:" + "b"*64
            finish("first", "instance")
            expected = b.compare_selection("first", target, run_owner="instance")
            for i in range(33):
                finish(str(i), other)
            for reader in [b, PartyBuilder(work)]:
                with self.subTest(reopened=reader is not b):
                    self.assertNotIn("_comparison", reader.run_status("first", run_owner="instance"))
                    with self.assertRaises(ValueError):
                        reader.compare_selection("first", target, run_owner=other)
                    self.assertEqual(expected, reader.compare_selection("first", target, run_owner="instance"))
            # A pre-upgrade job must still open without manufacturing missing filters.
            b._record("legacy", "done", {"result": {"workspace": report}})
            self.assertEqual(report, b.run_status("legacy")["result"]["workspace"])
            with self.assertRaisesRegex(ValueError, "再分析"):
                b.compare_selection("legacy", target, run_owner="instance")

    def test_missing_owner(self):
        import pvpoke_web as web
        for action, payload in [("status", dict(job_id="a", selection_comparison={})),
                                ("pattern-favorites", dict(job_id="a", op="list"))]:
            with self.subTest(action=action):
                data = json.dumps(payload).encode()
                req = object.__new__(web.Handler)
                req.path, req.headers, req.rfile = "/api/party/"+action, Message(), BytesIO(data)
                req.headers["Content-Length"] = str(len(data))
                req.headers["Content-Type"] = "application/json"
                req.headers["X-PvPoke-Token"] = web.TOKEN
                req._trusted_local_host = lambda: True
                req.respond = Mock()
                with patch.object(web, "PARTY") as party:
                    party.compare_selection.side_effect = ValueError("missing owner")
                    req.do_POST()
                    self.assertEqual(403, req.respond.call_args.args[0])
                    party.compare_selection.assert_not_called()

    def test_fixture_scope(self):
        path = Path(__file__).with_name("party_strategy_fixture_server.py")
        fn = next(f for f in ast.parse(path.read_text()).body if getattr(f, "name", "") == "request")
        party = Mock()
        env = dict(NATIVE=False, party=party, catalog={}, species={}, cpms={}, engine=None,
                   work=None, lock=None, state=None, history=history, tactical_history=history)
        exec(compile(ast.Module([fn], []), str(path), "exec"), env)
        for principal in ["instance", "oauth:"+"b"*64]:
            for op, body, method in [("start", {}, party.start), ("status", {}, party.run_status),
                    ("status", {"selection_comparison":{}}, party.compare_selection), ("cancel",{},party.cancel)]:
                with self.subTest(op=method._mock_name, principal=principal=="instance"):
                    env["request"]("/api/party/"+op, dict(job_id="j", **body), headers={history.OWNER_HEADER:principal})
                    self.assertEqual(principal, method.call_args.kwargs.get("run_owner"))
