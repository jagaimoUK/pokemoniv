"""Synthetic consultation round trip through the existing private registry."""
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_consultation import Consultations
from pvpoke_tournament_registry import TournamentRegistry
from test_tournament_registry import CAT, SLOTS


class ConsultationTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.registry = TournamentRegistry(self.root, lambda: CAT)
        self.owner = server_actor(private_root_key=True)
        self.other = server_actor(verified_subject="other", authorized_admin_subject="other")
        self.consult = Consultations(self.registry, wall=lambda: 123)

    def reg(self, operation, **args):
        result = self.registry.request(self.owner, dict(operation=operation, **args))
        self.assertFalse(result.get("errors"), result)
        return result

    def call(self, operation, *, actor=None, **args):
        return self.consult.request(actor or self.owner, dict(operation=operation, **args))

    def game(self, name="Synthetic Opponent", event=None):
        roster = self.reg("save-roster", name=name, slots=SLOTS)
        game = self.reg("save-game", roster_id=roster["roster_id"], event_id=event, lead=0,
                        bench=[1, 2], outcome="loss")
        return roster, game

    def records(self):
        return self.reg("list-records")["records"]

    def issue(self, **args):
        return self.call("issue-consultation", own=[None]*6, items=["games"], **args)["packet"]

    def save(self, packet, raw="  first\nsecond  ", request_id="a"*32, previous_version=0, **args):
        return self.call("save-consultation-answer", id=packet["consultation_id"], version=packet["version"],
                         raw=raw, request_id=request_id, previous_version=previous_version, **args)

    def test_single_match_raw_round_trip_keeps_original_revision(self):
        self.game()
        before = self.records()
        ref = before[0]["ref"]
        packet = self.issue(refs=[ref])
        self.assertEqual(packet["matches"][0]["id"], "M001")
        raw = "  first\nsecond  "
        self.assertEqual(self.save(packet, raw), {"answer_version": 1, "duplicate": False})
        restored = Consultations(TournamentRegistry(self.root, lambda: CAT))
        result = restored.request(self.owner, {"operation": "read-consultation", "id": packet["consultation_id"]})
        self.assertEqual(result["answer"], {"source":"external_ai", "raw":raw})
        self.assertEqual(result["state"], "current")
        self.assertEqual(self.records(), before)
        with closing(self.registry.history._db()) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM analyses").fetchone(), (0,))
        self.assertEqual(self.call("consultation-practice", id=packet["consultation_id"], match="M001"), {"ref":ref})

    def test_tournament_named_and_anonymous_share_refs_even_with_duplicate_and_changed_names(self):
        event = self.reg("save-event", name="Synthetic Cup")["event"]["event_id"]
        first = None
        for i, total in enumerate((3, 3, 3, 2, 2, 2)):
            roster, game = self.game("Synthetic Same" if i < 2 else f"Synthetic {i}", event)
            first = first or roster
            for j in range(1, total):
                self.reg("save-game", roster_id=roster["roster_id"], series_id=game["series_id"],
                         lead=None, bench=[1, 2], outcome="win")
        before = self.records()
        value = dict(event_id=event, own=[None]*6, items=["teams","games","summary"])
        packet = self.call("issue-consultation", **value)["packet"]
        self.assertEqual(len(packet["matches"]), 15)
        self.assertEqual(len(packet["teams"]["opponents"]), 6)
        self.assertEqual(sum(len(x["slots"]) for x in packet["teams"]["opponents"]), 36)
        self.assertEqual(packet["summary"]["sample"]["lead_known"], 6)
        self.assertNotIn("Synthetic", str(packet))
        self.assertNotIn("cp", [k for r in packet["teams"]["opponents"] for s in r["slots"] for k in s])
        for row in before:
            self.assertNotIn(row["ref"], str(packet))
            self.assertNotIn(row["roster_id"], str(packet))
        named = self.call("issue-consultation", **value, display="named")["packet"]
        names = named.pop("names")
        self.assertEqual(named.pop("display"), "personal_named")
        self.assertEqual(named, packet)
        self.assertEqual(names["M001"]["trainer"], names["M004"]["trainer"])
        self.assertEqual(names["M001"]["event"], "Synthetic Cup")
        self.assertNotEqual(self.call("consultation-practice", id=packet["consultation_id"], match="M001"),
                            self.call("consultation-practice", id=packet["consultation_id"], match="M004"))
        self.save(packet)
        with closing(self.registry._db()) as db, db:
            db.execute("UPDATE tournament_opponents_v1 SET name=? WHERE id=?", ("Synthetic Rename", first["opponent_id"]))
        read = self.call("read-consultation", id=packet["consultation_id"], display="named")
        self.assertEqual(read["packet"]["names"]["M001"]["trainer"], "Synthetic Rename")
        self.assertEqual(read["packet"]["names"]["M004"]["trainer"], "Synthetic Same")
        self.assertEqual(read["answer"]["source"], "external_ai")
        self.assertEqual(self.records(), before)

    def denied(self, reason, action):
        from pvpoke_tournament_budget import Denied
        with self.assertRaises(Denied) as failure:
            action()
        self.assertEqual(failure.exception.reason, reason)

    def test_other_owner_cannot_read_list_save_replay_revoke_or_practice(self):
        self.game()
        ref = self.records()[0]["ref"]
        packet = self.issue(refs=[ref])
        self.save(packet)
        key = packet["consultation_id"]
        self.assertEqual(self.call("list-consultations", actor=self.other), {"items": [], "more": False})
        for op, args in (
                ("read-consultation", {}),
                ("revoke-consultation", {}),
                ("consultation-practice", {"match": "M001"}),
                ("save-consultation-answer", {"raw": "  first\nsecond  ", "version": packet["version"],
                                               "request_id": "a"*32, "previous_version": 0})):
            with self.subTest(op=op):
                self.denied("consultation_not_found", lambda: self.call(op, actor=self.other, id=key, **args))
        self.denied("registry_not_found", lambda: self.call("list-consultations", actor=self.other, ref=ref))
        self.denied("invalid_consultation_input", lambda: self.call("list-consultations", owner=self.owner.owner))

    def test_checked_items_only_and_invalid_structure_does_not_store_raw(self):
        self.game()
        packet = self.call("issue-consultation", own=[None]*6, items=["teams"],
                           refs=[self.records()[0]["ref"]])["packet"]
        key = packet["consultation_id"]
        self.assertNotIn("summary", packet)
        self.assertNotIn("outcome", packet["matches"][0])
        hypothesis = dict(kind="selection", matches=["M001"], evidence=[dict(match="M001", field="selected")],
                          hypothesis="synthetic")
        self.denied("invalid_consultation_evidence", lambda: self.save(packet, structure=[hypothesis]))
        self.assertEqual(self.call("read-consultation", id=key)["answers"], [])
        self.save(packet)
        new = self.issue(refs=[self.records()[0]["ref"]])
        result = self.call("read-consultation", id=key)
        self.assertEqual(result["state"], "consultation_revoked")
        self.assertIsNotNone(result["answer"])
        self.denied("consultation_revoked", lambda: self.save(packet))
        for change in (dict(evidence=[]), dict(matches=["M999"]),
                       dict(evidence=[dict(match="M001", calc="C001")]),
                       dict(kind="matchup")):
            self.denied("invalid_consultation_evidence", lambda: self.save(new, structure=[hypothesis | change]))
        self.save(new, structure=[hypothesis])
        self.assertEqual(self.call("read-consultation", id=new["consultation_id"])["answer"]["structure"], [hypothesis])
        self.call("revoke-consultation", id=new["consultation_id"])
        self.denied("consultation_revoked", lambda: self.save(new, raw="revision"))

    def test_old_record_rejects_new_answer_but_keeps_history_and_list_by_identity(self):
        self.game()
        ref = self.records()[0]["ref"]
        packet = self.issue(refs=[ref])
        self.save(packet)
        key = packet["consultation_id"]
        new = self.reg("correct-match-review", ref=ref, lead=0, bench=[1, 2], outcome="win", own=None)["ref"]
        self.denied("stale_consultation", lambda: self.save(packet, raw="revision", request_id="b"*32, previous_version=1))
        self.denied("stale_input", lambda: self.call("consultation-practice", id=key, match="M001"))
        self.assertEqual(self.call("list-consultations", ref=new)["items"][0]["id"], key)
        result = self.call("read-consultation", id=key)
        self.assertEqual(result["state"], "stale_consultation")
        self.assertEqual(result["answer"]["raw"], "  first\nsecond  ")

    def test_event_membership_change_invalidates_whole_event_but_single_match_stays_current(self):
        event = self.reg("save-event", name="Synthetic Cup")["event"]["event_id"]
        self.game(event=event)
        one = self.issue(refs=[self.records()[0]["ref"]])
        whole = self.issue(event_id=event)
        self.game("Synthetic newcomer", event)
        self.denied("stale_consultation", lambda: self.save(whole))
        self.save(one)

    def test_idempotency_concurrency_and_previous_revision(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        self.game()
        packet = self.issue(refs=[self.records()[0]["ref"]])
        gate = Barrier(2, timeout=5)

        def submit(i):
            gate.wait()
            return self.save(packet, request_id=str(i)*32)

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(submit, (1, 2)))
        self.assertEqual(sorted(x["duplicate"] for x in results), [False, True])
        self.assertEqual({x["answer_version"] for x in results}, {1})
        self.denied("consultation_request_conflict", lambda: self.save(packet, raw="other", request_id="2"*32))
        self.denied("consultation_answer_conflict", lambda: self.save(packet, raw="other"))
        self.assertEqual(self.save(packet, raw="new version", previous_version=1)["answer_version"], 2)
        key = packet["consultation_id"]
        self.assertEqual(self.call("read-consultation", id=key, answer_version=1)["answer"]["raw"], "  first\nsecond  ")
        self.assertEqual(self.call("read-consultation", id=key, answer_version=2)["answer"]["raw"], "new version")

    def test_prior_exact_manifest_only_with_current_event_and_packet_digest(self):
        from pvpoke_tournament_ai import digest
        from pvpoke_tournament_consultation import PRIOR_SCHEMA
        event = self.reg("save-event", name="Synthetic Cup")["event"]["event_id"]
        self.game(event=event)
        packet = self.issue(event_id=event)
        ref = self.records()[0]["ref"]
        body = {k:v for k,v in packet.items() if k not in ("consultation_id","version")}
        manifest = dict(schema=PRIOR_SCHEMA, id="f"*32, refs=[ref], packet_digest=digest(body))
        manifest["version"] = digest([manifest["id"], manifest["refs"], body])
        args = dict(event_id=event, own=[None]*6, items=["games"])
        before = self.call("list-consultations")["items"]
        for change in (dict(version="f"*64), dict(refs=["x"*64]), dict(packet_digest="0"*64)):
            self.denied("stale_prior_consultation", lambda: self.call(
                "register-prior-consultation", **args, prior=manifest | change))
        self.assertEqual(self.call("list-consultations")["items"], before)
        imported = self.call("register-prior-consultation", **args, prior=manifest)["packet"]
        self.assertNotEqual(imported["consultation_id"], packet["consultation_id"])
        self.assertEqual(self.call("register-prior-consultation", **args, prior=manifest)["packet"], imported)
        self.save(imported)

    def test_cp_ticket_is_verified_at_issue_and_calculation_version_is_fixed(self):
        from unittest.mock import patch
        from pvpoke_tournament_ai import _owner
        import pvpoke_tournament_cp_projection as cp
        self.game()
        self.game("Synthetic Other Match")
        refs = [x["ref"] for x in self.records()]
        own = [{k:SLOTS[0][k] for k in cp.MOVE_FIELDS}, *([None]*5)]
        builds = [{**own[0], "atk":0, "def":15, "hp":15, "level":5.0}, *([None]*5)]
        projected = self.reg("prepare-record-analysis", refs=refs, own=own)
        data = dict(catalog="catalog-1", engine="engine-1", cp_revision="implementation-1", roles_revision="roles-1")
        self.consult.catalog_version = lambda: dict(data)
        clock = [300]
        cache = cp.EvidenceCache(now=lambda: clock[0])
        condition = dict(own_shields=1, opponent_shields=1, above_500=1, equal_500=0, below_500=0)
        fact = dict(method=cp.METHOD, rules="synthetic-rule", total_pairs=12, rows=[
            dict(roster="R001", status="partial", own_slot=0, opponent_slot=1, candidate_count=9,
                 sampled_count=1, conditions=[condition])])
        token = cache.put(_owner(self.owner), cache.binding(projected, builds, data["catalog"]), fact)
        args=dict(own=own, items=["games","cp"], refs=refs, cp_receipt=dict(token=token, own_builds=builds,
                                                                         ruleset="cp1500-lv50"))
        with patch.object(cp, "CACHE", cache):
            verified = self.call("issue-consultation", **args)["packet"]
            self.assertEqual(len(verified["calculations"]), 1)
            self.assertEqual(verified["calculations"][0]["matches"], ["M001"])
            self.assertTrue(verified["uncomputed"])
            self.assertNotIn(token, str(verified))
            self.assertNotIn("level", verified["calculations"][0])
            self.assertNotIn("teams", verified)
            clock[0] += 600
            hyp = dict(kind="matchup", matches=["M001"], evidence=[dict(match="M001", calc="C001")], hypothesis="test")
            self.denied("invalid_consultation_evidence", lambda: self.save(
                verified, structure=[hyp | dict(matches=["M002"], evidence=[dict(match="M002", calc="C001")])]))
            self.save(verified, structure=[hyp])
            data["roles_revision"] = "roles-2"
            self.assertTrue(self.save(verified, structure=[hyp])["duplicate"])
            data["cp_revision"] = "implementation-2"
            self.denied("stale_consultation", lambda: self.save(verified))
            self.assertEqual(self.call("read-consultation", id=verified["consultation_id"])["answer_version"], 1)
            expired = self.call("issue-consultation", **args)["packet"]
            self.assertEqual(expired["calculations"], [])
            self.assertEqual(expired["uncomputed"], [{"kind":"cp", "reason":"no_verified_matchup"}])

    def test_role_paired_facts_do_not_count_timeouts(self):
        self.game()
        ref = self.records()[0]["ref"]
        own = [{k:slot[k] for k in ("species","fast","charged1","charged2")} for slot in SLOTS]
        win = dict(status="completed", outcome="self_ko_win", turns=100)
        timeout = dict(status="uncomputed", reason="worker_timeout")
        review = {"side":"own", "info":{"primary":2,"version":"role-model","engine":"engine","data":"data","seed":11},
                  "cases":[[0,1,2],[0,1,3]], "rows":[
                      dict(plan=[0,1,2], cells=[win,win]),
                      dict(plan=[1,0,2], kind="swap", mode="both", paired={"common":1}, cells=[win,timeout]),
                      dict(plan=[2,0,1], kind="swap", mode="both", paired={"common":0}, cells=[timeout,timeout])]}
        self.consult.catalog_version=lambda: dict(catalog="catalog",engine="engine",roles_revision="roles-1")
        self.consult.role_lookup=lambda payload: [review]
        args=dict(own=own, refs=[ref], items=["roles"], role_receipt=
                  dict(review_refs=[ref], own=own, enemy=own, plans=[{}], ruleset="cp1500-lv50-v1", shields=[2,2]))
        checked = self.call("issue-consultation", **args)["packet"]
        evidence, = checked["calculations"]
        self.assertEqual((evidence["completed_cells"],evidence["attempted_cells"]),(1,4))
        self.assertEqual(evidence["results"][0]["cases"][0]["candidate"],"win")
        self.assertEqual(len(evidence["results"]),1)
        self.assertEqual(checked["uncomputed"][0]["reason"],"comparison_incomplete")
        self.consult.role_lookup=lambda payload: [None]
        expired=self.call("issue-consultation", **args)["packet"]
        self.assertEqual(expired["calculations"],[])


class ConsultationHTTP(unittest.TestCase):
    def setUp(self):
        import os
        from http.server import ThreadingHTTPServer
        from threading import Thread
        from unittest.mock import patch
        from test_tournament_gateway import remote
        from pvpoke_bridge_core import BridgeError

        self.origin = "https://fixture.invalid"
        self.key = "synthetic-tournament-root"
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"PVP_TOURNAMENT_AI_STORAGE_DIR": str(root),
                                                   "PVP_TOURNAMENT_AI_ENABLED": "0"}))
        self.enterContext(patch.multiple(remote, API_KEY=self.key, APP_ORIGIN=self.origin))
        self.enterContext(patch.object(remote, "RATE_BUDGET", remote.RateBudget()))
        self.backend = self.enterContext(patch.object(remote, "backend"))
        self.backend.BridgeError = BridgeError
        self.backend._request.return_value = CAT
        self.provider = self.enterContext(patch.object(remote.tournament_gateway, "live_gateway"))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), remote.Handler)
        worker = Thread(target=self.server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(worker.join, 2)
        self.addCleanup(self.server.shutdown)
        registry = TournamentRegistry(root, lambda: CAT)
        actor = server_actor(private_root_key=True)
        roster = registry.request(actor, {"operation":"save-roster", "name":"Synthetic Private", "slots":SLOTS})
        registry.request(actor, {"operation":"save-game", "roster_id":roster["roster_id"], "lead":0,
                                 "bench":[1,2],"outcome":"loss"})
        self.ref = registry.request(actor, {"operation":"list-records"})["records"][0]["ref"]

    def http(self, body, **overrides):
        import http.client
        headers = {"Content-Type":"application/json", "Origin":self.origin, "Authorization":"Bearer "+self.key}
        headers.update(overrides)
        if not isinstance(body, bytes):
            body = self.encode(body)
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)
        try:
            connection.request("POST", "/app-api/tournament-analysis", body, headers)
            response = connection.getresponse()
            body = response.read()
            return response.status, json.loads(body) if body else None
        finally:
            connection.close()

    @staticmethod
    def encode(value):
        return json.dumps(value, ensure_ascii=False, separators=(",",":")).encode()

    def test_existing_auth_body_limit_rate_and_raw_only_are_used(self):
        issue = {"operation":"issue-consultation","refs":[self.ref],"items":["games"],"own":[None]*6}
        self.assertEqual(self.http(issue, Authorization="")[0], 401)
        self.assertEqual(self.http(issue, Origin="https://other.invalid")[0], 403)
        self.assertEqual(self.http(issue, **{"Content-Type":"text/plain"})[0], 415)
        status, result = self.http(issue)
        self.assertEqual(status, 200, result)
        packet = result["packet"]
        exact = {"operation":"save-consultation-answer", "id":packet["consultation_id"],"version":packet["version"],
                 "previous_version":0,"request_id":"d"*32, "raw":"  改行\r\n<script>throw 0</script>\n"}
        exact["raw"] += " "*(24_000-len(self.encode(exact)))
        self.assertEqual(len(self.encode(exact)), 24_000)
        self.assertEqual(self.http(self.encode(exact)+b" ")[0], 413)
        self.assertEqual(self.http(exact), (200, {"answer_version":1,"duplicate":False}))
        status, read = self.http({"operation":"read-consultation","id":packet["consultation_id"]})
        self.assertEqual(status, 200)
        self.assertEqual(read["answer"]["raw"], exact["raw"])
        for _ in range(14):
            self.assertEqual(self.http({"operation":"list-consultations"})[0], 200)
        self.assertEqual(self.http({"operation":"list-consultations"})[0], 429)
        self.provider.assert_not_called()
        self.assertEqual(self.backend._request.call_args_list[0].args, ("/api/catalog",))
        self.assertEqual(len(self.backend._request.call_args_list), 1)
