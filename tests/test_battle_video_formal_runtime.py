"""Synthetic role composition with real R01 loopback; no operational authority."""
from contextlib import closing
from dataclasses import replace
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pvpoke_battle_video_formal_runtime import FormalReviewRuntime
from pvpoke_tournament_ai import _owner
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_registry import TournamentRegistry
from test_battle_video_team import SavedGame
import test_battle_video_formal_receipt as existing
import test_battle_video_archive as archive_tests
import test_tournament_gateway as gateway_tests


class RuntimeWiringTests(SavedGame, TestCase):
    def setUp(self):
        super().setUp()
        self.storage = self.store.history.path.parent
        self.catalog = self.store.load_catalog
        self.oid = _owner(self.actor)
        self.doc = archive_tests.review(300)
        self.wrapper = dict(schema="battle_video_batch_import_v1",
            artifact_class="approved_formal_observations", formal_receipt_sha256="d"*64,
            record_ref=self.refs[0], source_sha256="a"*64, candidate_sha256="c"*64, review=self.doc)
        self.snapshot = self.call("prepare-record-analysis", refs=self.refs, own=[None]*6)
        # Reuse the existing private-writer fixture schema and trusted issue contract.
        existing.FormalReceiptTests.setup_writer(self)
        self.operator = object()
        self.authorizations = []
        self.resolutions = []
        self._runtime()

    def _runtime(self):
        def authorize(operator, owner, action, ref):
            self.authorizations.append((owner,action,ref))
            return (operator is self.operator and owner == self.oid and (
                (action == "issue" and ref == self.verified.proof_ref) or
                (action == "revoke" and ref == self.verified.binding.binding_ref)))
        def resolve(owner, ref):
            self.resolutions.append((owner,ref))
            return self.proofs.get(ref) if owner == self.oid else None
        self.runtime = FormalReviewRuntime(self.storage,self.catalog,
            verified_resolver=SimpleNamespace(resolve_verified_issue=resolve),
            operator_authorizer=authorize,allowed_owners=frozenset({self.oid}))

    def count(self, table):
        self.assertIn(table,(existing.BINDINGS,existing.RECEIPTS,existing.LINKS))
        with closing(self.store._db()) as db:
            return db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]

    def issue(self):
        return self.runtime.issue(self.operator,self.actor,self.verified.proof_ref)

    def body(self, previous=None, wrapper=None):
        return {"operation":"save-formal-video-review","ref":self.refs[0],"previous":previous,
                "import":self.wrapper if wrapper is None else wrapper,"focus":1,"topic":"timing"}

    def unchanged(self):
        self.assertEqual(self.call("list-records"),self.records)
        self.assertEqual(self.call("prepare-record-analysis",refs=self.refs,own=[None]*6),self.snapshot)

    def deny(self, callback, status):
        with self.assertRaises(Denied) as cm: callback()
        self.assertEqual(cm.exception.status,status)

    def test_scope_is_host_configured_not_request_supplied(self):
        self.assertFalse(TournamentRegistry(self.storage,self.catalog)._formal_review_enabled)
        self.assertTrue(self.runtime.registry_for_request(self.storage,self.catalog,self.actor)._formal_review_enabled)
        self.assertFalse(self.runtime.registry_for_request(self.storage,self.catalog,self.other)._formal_review_enabled)
        with TemporaryDirectory() as wrong:
            self.assertFalse(self.runtime.registry_for_request(Path(wrong),self.catalog,self.actor)._formal_review_enabled)
        for owners in ({self.oid},frozenset(),frozenset({"not-owner"})):
            with self.assertRaises(ValueError): FormalReviewRuntime(self.storage,self.catalog,
                 verified_resolver=SimpleNamespace(resolve_verified_issue=lambda *_:None),
                 operator_authorizer=lambda *_:True,allowed_owners=owners)
        self.assertEqual(self.resolutions,[])
        self.assertEqual(self.count(existing.RECEIPTS),0)
        self.unchanged()

    def test_operator_and_owner_are_separate_and_reference_only(self):
        for operator,actor,ref in ((None,self.actor,self.verified.proof_ref),
                (object(),self.actor,self.verified.proof_ref),
                (self.operator,self.other,self.verified.proof_ref),
                (self.operator,self.actor,"different-proof")):
            self.deny(lambda:self.runtime.issue(operator,actor,ref),403)
        self.deny(lambda:self.runtime.issue(self.operator,self.actor,self.wrapper),403)
        self.assertEqual(self.resolutions,[])
        self.assertEqual(self.count(existing.RECEIPTS),0)
        self.assertEqual(self.issue(),self.wrapper)
        self.assertEqual(self.issue(),self.wrapper)
        self.assertEqual(self.count(existing.RECEIPTS),1)
        for operator,actor in ((None,self.actor),(object(),self.actor),(self.operator,self.other)):
            self.deny(lambda:self.runtime.revoke(operator,actor,self.verified.binding.binding_ref,"operator_stop"),403)
        self.assertEqual(self.runtime.revoke(self.operator,self.actor,self.verified.binding.binding_ref,"operator_stop"),2)
        self.deny(self.issue,403)
        self.unchanged()

    def test_authoritative_resolver_missing_or_invalid_proof_denies(self):
        for bad in (replace(self.verified,adopted=False),
                replace(self.verified,native_pts_verified=False),
                replace(self.verified,expires_at=0),
                replace(self.verified,binding=replace(self.verified.binding,owner_acl_verified=False)),
                replace(self.verified,binding=replace(self.verified.binding,revision="wrong-revision",source_sha256="b"*64)),
                replace(self.verified,record_ref=self.refs[1])):
            self.proofs[self.verified.proof_ref]=bad
            self.deny(self.issue,403)
        self.proofs.clear();self.deny(self.issue,403)
        self.assertEqual(self.count(existing.RECEIPTS),0)
        self.assertEqual(self.count(existing.BINDINGS),0)
        self.unchanged()

    def test_unavailable_operator_or_schema_fails_closed_without_migration(self):
        def unavailable(*_): raise OSError("synthetic authorizer outage")
        for authorize,status in ((unavailable,503),(lambda *_:1,403)):
            runtime=FormalReviewRuntime(self.storage,self.catalog,
                verified_resolver=SimpleNamespace(resolve_verified_issue=lambda *_:self.verified),
                operator_authorizer=authorize,allowed_owners=frozenset({self.oid}))
            self.deny(lambda:runtime.issue(self.operator,self.actor,self.verified.proof_ref),status)
        self.assertEqual(self.count(existing.RECEIPTS),0)
        with TemporaryDirectory() as fresh:
            storage=Path(fresh)
            runtime=FormalReviewRuntime(storage,self.catalog,
                verified_resolver=SimpleNamespace(resolve_verified_issue=lambda *_:self.verified),
                operator_authorizer=lambda *_:True,allowed_owners=frozenset({self.oid}))
            self.deny(lambda:runtime.issue(self.operator,self.actor,self.verified.proof_ref),503)
            with closing(TournamentRegistry(storage,self.catalog)._db()) as db:
                self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name=?",(existing.BINDINGS,)).fetchone())
        self.unchanged()

    def test_existing_http_scope_gate_issue_and_revoke_raw_unchanged(self):
        self.exercise_http()

    def exercise_http(self):
        h=gateway_tests.TournamentGatewayTests()
        self.addCleanup(h.doCleanups);h.setUp()
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_STORAGE_DIR":str(self.storage),"PVP_TOURNAMENT_AI_ENABLED":"0"}):
            self.assertIsNone(gateway_tests.remote._FORMAL_VIDEO_RUNTIME)
            self.assertEqual(h._post(self.body())[0],503)
            raw=dict(operation="save-video-review",ref=self.refs[0],previous=None,review=self.wrapper["review"],focus=1,topic="timing")
            status,saved=h._post(raw);self.assertEqual(status,200,saved)
            body=self.body(saved["version"])
            with patch.object(gateway_tests.remote,"_FORMAL_VIDEO_RUNTIME",self.runtime):
                # Header checks execute before request body is read. A minimal
                # operation avoids TCP abort on early rejection of a large body
                # without weakening the exact bearer/origin/content-type checks.
                probe={"operation":"save-formal-video-review"}
                self.assertEqual(h._post(probe,Authorization="",Cookie="pvp_session=fixture")[0],401)
                self.assertEqual(h._post(probe,Origin="https://outside.invalid")[0],403)
                self.assertEqual(h._post(probe,**{"Content-Type":"text/plain"})[0],415)
                # Client wrapper alone cannot issue a receipt, even in enabled owner scope.
                self.assertEqual(h._post(body)[0],403)
                self.assertNotEqual(h._post({"operation":"issue-formal-video-review","proof_ref":self.verified.proof_ref})[0],200)
                self.assertEqual(self.resolutions,[])
                self.assertEqual(self.count(existing.RECEIPTS),0)
                self.assertEqual(self.issue(),self.wrapper)
                tampered=dict(self.wrapper,source_sha256="f"*64)
                self.assertNotEqual(tampered["source_sha256"],self.wrapper["source_sha256"])
                self.assertEqual(h._post(self.body(saved["version"],tampered))[0],403)
                self.assertEqual(self.count(existing.LINKS),0)
                self.assertEqual(h._post(body),(200,saved))
                self.assertEqual(h._post(body),(200,saved))
                self.assertEqual(self.count(existing.LINKS),1)
                self.assertEqual(len(self.resolutions),1) # no issue or lease renewal from HTTP
                self.assertEqual(self.runtime.revoke(self.operator,self.actor,self.verified.binding.binding_ref,"grant_revoked"),2)
                self.assertEqual(h._post(body)[0],403)
            status,read=h._post(dict(operation="read-video-review",ref=self.refs[0]))
            self.assertEqual((status,read),(200,saved))
            self.assertEqual(h.fixture.factory,0)
        self.unchanged()
