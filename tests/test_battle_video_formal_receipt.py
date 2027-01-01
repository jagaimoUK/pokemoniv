"""Formal receipt tests: production R01 registry, synthetic DB and normal HTTP harness only."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
import time
from dataclasses import replace
from types import SimpleNamespace
import sqlite3
from unittest import TestCase
from unittest.mock import patch

from pvpoke_tournament_ai import _owner, digest
from pvpoke_battle_video_formal_store import install_schema, PrivateFormalWriter, VerifiedBinding, VerifiedIssue
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import _selected
from pvpoke_tournament_gateway import decode
from pvpoke_tournament_registry import TournamentRegistry
from test_battle_video_team import SavedGame
import test_battle_video_archive as archive_tests
import test_tournament_gateway as gateway_tests

# Real additive migration is invoked on temporary test databases only.
BINDINGS = "tournament_video_formal_bindings_v1"
RECEIPTS = "tournament_video_formal_receipts_v1"
LINKS = "tournament_video_formal_review_links_v1"
REVIEWS = "tournament_video_reviews_v1"
PARTS = "tournament_video_parts_v2"


class FormalReceiptTests(SavedGame, TestCase):
    def setUp(self):
        super().setUp()
        self.doc = archive_tests.review(300)
        self.wrapper = dict(schema="battle_video_batch_import_v1",
            artifact_class="approved_formal_observations",
            formal_receipt_sha256="d"*64, record_ref=self.refs[0],
            source_sha256="a"*64, candidate_sha256="c"*64, review=self.doc)
        self.storage = self.store.history.path.parent
        self.catalog = self.store.load_catalog
        self.oid = _owner(self.actor)
        with closing(self.store._db()) as db:
            record, = _selected(db, self.oid, [self.refs[0]])
            self.roster, self.source = record.roster, record.source
        self.game_snapshot = self.call("prepare-record-analysis", refs=self.refs, own=[None]*6)

    def permit_fixture(self):
        self.store = TournamentRegistry(self.storage, self.catalog, formal_review_enabled=True)

    def setup_writer(self):
        with closing(self.store._db()) as db:
            install_schema(db)
        now=int(time.time())
        b=VerifiedBinding(self.oid,"synthetic-binding","synthetic-recording","revision-1",100000,
            self.wrapper["source_sha256"],self.doc["asset"],"whole_sha256","synthetic-grant",
            now+3600,now-1,now+240,True,True,True,True,"verified_original_complete")
        self.verified=VerifiedIssue(b,"synthetic-proof","synthetic-issuer","synthetic-run",self.refs[0],"synthetic-match",
            "synthetic-acquisition","synthetic-observation","synthetic-adoption","b"*64,"e"*64,
            now+3600,True,True,deepcopy(self.wrapper))
        self.proofs={self.verified.proof_ref:self.verified}
        self.writer=PrivateFormalWriter(self.store,SimpleNamespace(resolve_verified_issue=lambda owner,ref:self.proofs.get(ref)))
        return self.writer

    def issue_fixture(self):
        self.setup_writer()
        self.assertEqual(self.writer.issue(self.actor,self.verified.proof_ref),self.wrapper)

    def payload(self, previous=None, wrapper=None, **extra):
        return dict(operation="save-formal-video-review",ref=self.refs[0],
            previous=previous,**{"import":deepcopy(self.wrapper if wrapper is None else wrapper)},
            focus=1,topic="timing",**extra)

    def formal(self, previous=None, wrapper=None, actor=None, **extra):
        return self.store.request(actor or self.actor,self.payload(previous,wrapper,**extra))

    def read(self):
        return self.call("read-video-review",ref=self.refs[0])

    def count(self, table):
        self.assertIn(table,(BINDINGS,RECEIPTS,LINKS,REVIEWS,PARTS))
        with closing(self.store._db()) as db:
            return db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]

    def assert_games_unchanged(self):
        self.assertEqual(self.call("list-records"),self.records)
        self.assertEqual(self.call("prepare-record-analysis",refs=self.refs,own=[None]*6),self.game_snapshot)

    def denied(self, callback, status, reason=None):
        before=self.read()
        with self.assertRaises(Denied) as failure:
            callback()
        self.assertEqual(failure.exception.status,status)
        if reason is not None:self.assertEqual(failure.exception.reason,reason)
        self.assertEqual(before,self.read())
        self.assert_games_unchanged()

    def update(self, table, key, value):
        self.assertIn(table,(BINDINGS,RECEIPTS))
        self.assertTrue(key.replace("_","").isalnum())
        with closing(self.store._db()) as db, db:
            db.execute("UPDATE "+table+" SET "+key+"=?",(value,))

    def test_default_disabled_and_missing_registry_fail_closed_raw_legacy_works(self):
        self.denied(self.formal,503,"formal_receipt_unavailable")
        self.assertEqual(self.count(REVIEWS),0)
        prior=self.save(self.doc)["version"]
        self.permit_fixture()
        self.denied(lambda:self.formal(previous=prior),503,"formal_receipt_unavailable")
        self.assertEqual(self.read()["saved"]["review"],self.doc)
        self.assertEqual(self.count(REVIEWS),1)
        self.assert_games_unchanged()

    def test_trusted_fixture_exact_save_replay_reopen_and_no_provenance_in_raw(self):
        self.issue_fixture();self.permit_fixture()
        first=self.formal()
        self.assertEqual(first,self.read())
        self.assertEqual(first["saved"]["review"],self.doc)
        self.assertNotIn("formal_receipt_sha256",json.dumps(first))
        self.assertNotIn(self.wrapper["source_sha256"],json.dumps(first))
        self.assertEqual(self.count(LINKS),1)
        self.assertEqual(self.count(REVIEWS),1)
        self.permit_fixture()
        self.assertEqual(first,self.formal())
        self.assertEqual(self.count(LINKS),1)
        self.assertEqual(self.count(REVIEWS),1)
        self.assert_games_unchanged()

    def test_raw_existing_note_can_attach_only_exact_trusted_receipt(self):
        self.issue_fixture();self.permit_fixture()
        first=self.save(self.doc)["version"]
        self.assertEqual(self.count(LINKS),0)
        exact=self.formal(previous=first)
        self.assertEqual(exact,self.read())
        self.assertEqual(exact["version"],first)
        self.assertEqual(self.count(LINKS),1)
        self.assertEqual(self.count(REVIEWS),1)
        self.assert_games_unchanged()

    def test_owner_record_hash_and_modified_review_rejections(self):
        self.issue_fixture();self.permit_fixture()
        self.denied(lambda:self.formal(actor=self.other),404)
        for field,value in (("record_ref",self.refs[1]),("source_sha256","e"*64),
                ("candidate_sha256","e"*64),("formal_receipt_sha256","e"*64),
                ("artifact_class","development_only_not_adopted")):
            with self.subTest(field=field):
                w=deepcopy(self.wrapper);w[field]=value
                self.denied(lambda:self.formal(wrapper=w),403,"formal_receipt_invalid")
        w=deepcopy(self.wrapper);w["review"]["method"]="profile"
        self.denied(lambda:self.formal(wrapper=w),403,"formal_receipt_invalid")
        self.assertTrue(self.formal(review=self.doc).get("errors"))
        self.assertEqual(self.count(LINKS),0);self.assertEqual(self.count(REVIEWS),0)

    def test_actual_receipt_revocation_revision_expiration_and_source_binding(self):
        self.issue_fixture();self.permit_fixture()
        accepted=self.formal();version=accepted["version"]
        for table,key,bad,good in ((BINDINGS,"current_revision","revision-2","revision-1"),
                (BINDINGS,"source_id","wrong","synthetic-recording"),
                (BINDINGS,"source_bytes",42,100000),
                (BINDINGS,"source_proof_stage","range_only","verified_original_complete"),
                (BINDINGS,"whole_hash_verified",0,1),(BINDINGS,"asset_verified",0,1),
                (BINDINGS,"grant_active",0,1),(BINDINGS,"grant_expires_at",0,self.verified.binding.grant_expires_at),
                (RECEIPTS,"native_pts_verified",0,1),(RECEIPTS,"active",0,1),
                (RECEIPTS,"expires_at",0,self.verified.expires_at),
                (RECEIPTS,"grant_ref","other","synthetic-grant"),
                (RECEIPTS,"acquisition_ref","","synthetic-acquisition"),
                (RECEIPTS,"authority","self_reported","authorized_adoption_registry")):
            with self.subTest(key=key):
                self.update(table,key,bad)
                self.denied(lambda:self.formal(previous=version),403,"formal_receipt_invalid")
                self.update(table,key,good)
        self.assertEqual(accepted,self.formal(previous=version))
        self.assertEqual(self.count(LINKS),1)

    def test_atomic_rollback_after_review_write_then_explicit_retry(self):
        self.issue_fixture();self.permit_fixture()
        with closing(self.store._db()) as db, db:
            db.execute("CREATE TRIGGER injected_link_failure BEFORE INSERT ON "+LINKS+
                       " BEGIN SELECT RAISE(ABORT,'synthetic interruption'); END")
        self.denied(self.formal,503,"formal_receipt_unavailable")
        self.assertEqual(self.count(REVIEWS),0);self.assertEqual(self.count(PARTS),0)
        self.assertEqual(self.count(LINKS),0)
        with closing(self.store._db()) as db, db:db.execute("DROP TRIGGER injected_link_failure")
        first=self.formal()
        self.assertEqual(first,self.read())
        self.assertEqual(self.count(LINKS),1);self.assertGreater(self.count(PARTS),0)
        self.assert_games_unchanged()

    def test_caption_preservation_changes_adopted_review_and_stops_formal_save(self):
        self.issue_fixture();self.permit_fixture()
        prior=deepcopy(self.doc);prior["caption_candidates"]=[[0,"entry_candidate","synthetic_mon",None]]
        catalog=json.dumps({"pokemon":[{"speciesId":"synthetic_mon"}],"moves":[]}).encode()
        with patch("pvpoke_battle_video_team.game_data",return_value=catalog):
            saved=self.save(prior)["version"]
            self.denied(lambda:self.formal(previous=saved),403,"formal_receipt_invalid")
            self.assertEqual(self.count(LINKS),0)
            self.assertEqual(self.save(self.doc,previous=saved)["version"],saved)
        self.assert_games_unchanged()

    def test_different_receipt_cannot_replace_verified_version(self):
        self.issue_fixture();self.permit_fixture()
        first=self.formal()
        w=deepcopy(self.wrapper);w["formal_receipt_sha256"]="e"*64
        other=replace(self.verified,execution="synthetic-run-2",proof_ref="synthetic-proof-2",wrapper=w)
        self.proofs[other.proof_ref]=other
        self.assertEqual(self.writer.issue(self.actor,other.proof_ref),w)
        self.denied(lambda:self.formal(previous=first["version"],wrapper=w),409,"formal_receipt_conflict")
        self.assertEqual(self.count(LINKS),1)

    def test_concurrent_replay_and_stale_version_are_not_duplicate_games(self):
        self.issue_fixture();self.permit_fixture()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.formal(),range(2)))
        self.assertEqual(results[0],results[1])
        self.assertEqual(results[0],self.read())
        self.assertEqual(self.count(LINKS),1);self.assertEqual(self.count(REVIEWS),1)
        # R01 permits exact-snapshot idempotent replay before previous-version check.
        self.assertEqual(results[0],self.formal(previous="0"*64))
        # A changed annotation is a new snapshot and must respect the previous-version check.
        self.denied(lambda:self.formal(previous="0"*64,viewer={"marks":[10],"edits":[],"position":10}),409,"stale_input")
        self.assert_games_unchanged()

    def test_decode_retains_existing_caps_only_for_formal_v2(self):
        body=self.payload()
        body["import"]["review"]=archive_tests.review(900)
        raw=json.dumps(body).encode()
        self.assertGreater(len(raw),24000)
        self.assertEqual(decode(raw,video=True),body)
        for invalid in (raw,b'{"operation":"x","operation":"y"}',b'{"value":NaN}'):
            with self.assertRaises(Denied):
                decode(invalid,video=invalid!=raw)
        body["import"]["review"]["schema"]="battle_video_review_v1"
        with self.assertRaises(Denied):decode(json.dumps(body).encode(),video=True)

    def test_actual_http_entry_same_auth_disabled_and_enabled_fixture_no_provider(self):
        self.issue_fixture()
        h=gateway_tests.TournamentGatewayTests()
        self.addCleanup(h.doCleanups)
        h.setUp()
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_STORAGE_DIR":str(self.storage),
                                    "PVP_TOURNAMENT_AI_ENABLED":"0"}):
            self.assertEqual(h._post(self.payload(),Authorization="",Cookie="pvp_session=fixture")[0],401)
            self.assertEqual(h._post(self.payload(),Origin="https://outside.invalid")[0],403)
            self.assertEqual(h._post(self.payload(),**{"Content-Type":"text/plain"})[0],415)
            self.assertEqual(h._post(self.payload()),(503,{"error":"formal_receipt_unavailable","manual_available":True}))
            self.assertEqual(self.count(REVIEWS),0)
            raw=dict(operation="save-video-review",ref=self.refs[0],previous=None,review=self.doc,focus=1,topic="timing")
            status,result=h._post(raw)
            self.assertEqual(status,200,result)
            self.assertEqual(self.count(LINKS),0)
            with patch.object(gateway_tests.remote,"TournamentRegistry",
                              side_effect=lambda storage,catalog:TournamentRegistry(storage,catalog,formal_review_enabled=True)):
                payload=self.payload(previous=result["version"])
                self.assertEqual(h._post(payload),(200,result))
                self.assertEqual(h._post(payload),(200,result))
            self.assertEqual(self.count(LINKS),1);self.assertEqual(self.count(REVIEWS),1)
            self.assertEqual(h._post(dict(operation="read-video-review",ref=self.refs[0])),(200,result))
            self.assertEqual(h.fixture.factory,0)
        self.assert_games_unchanged()

    def test_writer_rejects_untrusted_reference_and_missing_or_wrong_source(self):
        self.setup_writer()
        for bad in (replace(self.verified,binding=replace(self.verified.binding,owner=_owner(self.other))),
                    replace(self.verified,binding=replace(self.verified.binding,asset_verified=False)),
                    replace(self.verified,binding=replace(self.verified.binding,owner_acl_verified=False)),
                    replace(self.verified,binding=replace(self.verified.binding,source_proof_stage="range_only")),
                    replace(self.verified,binding=replace(self.verified.binding,valid_until=int(time.time())+301)),
                    replace(self.verified,adopted=False),replace(self.verified,native_pts_verified=False),
                    replace(self.verified,record_ref=self.refs[1]),replace(self.verified,match_id="")):
            self.proofs[self.verified.proof_ref]=bad
            self.denied(lambda:self.writer.issue(self.actor,self.verified.proof_ref),403)
        self.denied(lambda:self.writer.issue(self.actor,"unknown-proof"),403)
        self.proofs[self.verified.proof_ref]=self.verified
        self.denied(lambda:self.writer.issue(self.other,self.verified.proof_ref),403)
        self.assertEqual(self.count(BINDINGS),0)
        self.assertEqual(self.count(RECEIPTS),0)

    def test_additive_migration_failure_rolls_back_and_raw_remains_usable(self):
        with closing(self.store._db()) as db:
            before=set(x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'"))
            db.set_authorizer(lambda op,a,b,c,d:sqlite3.SQLITE_DENY if op==sqlite3.SQLITE_CREATE_TABLE and a=="tournament_video_formal_leases_v1" else sqlite3.SQLITE_OK)
            with self.assertRaises(Denied):install_schema(db)
            db.set_authorizer(None)
            self.assertEqual(before,set(x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")))
            self.assertTrue(install_schema(db))
            self.assertFalse(install_schema(db))
        self.save(self.doc)
        self.assert_games_unchanged()

    def test_writer_registration_failure_rolls_back_binding_and_receipt(self):
        self.setup_writer()
        with closing(self.store._db()) as db,db:
            db.execute("CREATE TRIGGER writer_fault BEFORE INSERT ON tournament_video_formal_registrations_v1 BEGIN SELECT RAISE(ABORT,'synthetic fault'); END")
        self.denied(lambda:self.writer.issue(self.actor,self.verified.proof_ref),503)
        self.assertEqual(self.count(BINDINGS),0)
        self.assertEqual(self.count(RECEIPTS),0)
        with closing(self.store._db()) as db,db:db.execute("DROP TRIGGER writer_fault")
        self.assertEqual(self.writer.issue(self.actor,self.verified.proof_ref),self.wrapper)
        self.assertEqual(self.count(BINDINGS),1)
        self.assertEqual(self.count(RECEIPTS),1)
        self.assertEqual(self.writer.issue(self.actor,self.verified.proof_ref),self.wrapper)

    def test_lease_expires_formal_replay_refuses_then_fresh_snapshot_allows_exact_retry(self):
        self.issue_fixture();self.permit_fixture()
        first=self.formal()
        with closing(self.store._db()) as db,db:
            db.execute("UPDATE tournament_video_formal_leases_v1 SET valid_until=0")
        self.denied(lambda:self.formal(previous=first["version"]),403)
        now=int(time.time())
        latest=replace(self.verified,binding=replace(self.verified.binding,checked_at=now,valid_until=now+240))
        self.proofs[self.verified.proof_ref]=latest
        self.assertEqual(self.writer.issue(self.actor,self.verified.proof_ref),self.wrapper)
        self.assertEqual(first,self.formal(previous=first["version"]))
        self.assertEqual(self.count(LINKS),1)

    def test_revocation_is_owner_scoped_durable_and_does_not_delete_notes(self):
        self.issue_fixture();self.permit_fixture()
        first=self.formal()
        self.denied(lambda:self.writer.revoke(self.other,self.verified.binding.binding_ref,"grant_revoked"),403)
        self.assertEqual(self.writer.revoke(self.actor,self.verified.binding.binding_ref,"grant_revoked"),2)
        self.assertEqual(self.writer.revoke(self.actor,self.verified.binding.binding_ref,"grant_revoked"),2)
        self.denied(lambda:self.formal(previous=first["version"]),403)
        self.denied(lambda:self.writer.issue(self.actor,self.verified.proof_ref),403)
        self.assertEqual(first,self.read())
        self.assertEqual(self.count(LINKS),1)
        self.assert_games_unchanged()

    def test_durable_registration_digest_rejects_ledger_mutation(self):
        self.issue_fixture();self.permit_fixture()
        self.update(RECEIPTS,"ledger_sha256","9"*64)
        self.denied(self.formal,403)
        self.assertEqual(self.count(LINKS),0)

    def test_returned_wrapper_copy_and_same_execution_changes_conflict(self):
        self.setup_writer()
        returned=self.writer.issue(self.actor,self.verified.proof_ref)
        returned["review"]["method"]="profile"
        self.assertEqual(self.writer.issue(self.actor,self.verified.proof_ref),self.wrapper)
        self.assertEqual(self.verified.wrapper,self.wrapper)
        changed=deepcopy(self.wrapper);changed["review"]["method"]="profile"
        self.proofs[self.verified.proof_ref]=replace(self.verified,wrapper=changed)
        self.denied(lambda:self.writer.issue(self.actor,self.verified.proof_ref),409,"formal_receipt_conflict")
        self.proofs[self.verified.proof_ref]=replace(self.verified,match_id="different-match")
        self.denied(lambda:self.writer.issue(self.actor,self.verified.proof_ref),409,"formal_receipt_conflict")
        self.assertEqual(self.count(RECEIPTS),1)

    def test_same_provider_snapshot_cannot_extend_lease(self):
        self.issue_fixture();b=self.verified.binding
        # Same observation time, differing deadline; within ceiling but not exact replay.
        self.proofs[self.verified.proof_ref]=replace(self.verified,binding=replace(b,valid_until=b.valid_until+1))
        self.denied(lambda:self.writer.issue(self.actor,self.verified.proof_ref),403)
        self.assertEqual(self.count(RECEIPTS),1)
