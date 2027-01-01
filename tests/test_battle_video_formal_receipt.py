"""Formal receipt tests: production R01 registry, synthetic DB and normal HTTP harness only."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
import os
import time
from unittest import TestCase
from unittest.mock import patch

from pvpoke_tournament_ai import _owner, digest
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import _selected
from pvpoke_tournament_gateway import decode
from pvpoke_tournament_registry import TournamentRegistry
from test_battle_video_team import SavedGame
import test_battle_video_archive as archive_tests
import test_tournament_gateway as gateway_tests

# Fixture tables are not product migrations or an actual issuer.
SCHEMA = """
CREATE TABLE tournament_video_formal_bindings_v1(
 owner TEXT NOT NULL,binding_ref TEXT NOT NULL,source_revision TEXT NOT NULL,current_revision TEXT NOT NULL,
 source_sha256 TEXT NOT NULL,asset TEXT NOT NULL,whole_hash_verified INTEGER NOT NULL,asset_verified INTEGER NOT NULL,
 grant_active INTEGER NOT NULL,grant_expires_at INTEGER NOT NULL,active INTEGER NOT NULL,asset_algorithm TEXT NOT NULL,
 source_id TEXT NOT NULL,source_bytes INTEGER NOT NULL,grant_ref TEXT NOT NULL,source_proof_stage TEXT NOT NULL,
 PRIMARY KEY(owner,binding_ref));
CREATE TABLE tournament_video_formal_receipts_v1(
 owner TEXT NOT NULL,receipt_sha256 TEXT NOT NULL,record_ref TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,
 binding_ref TEXT NOT NULL,source_revision TEXT NOT NULL,source_sha256 TEXT NOT NULL,asset TEXT NOT NULL,
 candidate_sha256 TEXT NOT NULL,review_sha256 TEXT NOT NULL,ledger_sha256 TEXT NOT NULL,manifest_sha256 TEXT NOT NULL,
 execution TEXT NOT NULL,adoption_ref TEXT NOT NULL,authority TEXT NOT NULL,stage TEXT NOT NULL,active INTEGER NOT NULL,
 expires_at INTEGER NOT NULL,native_pts_verified INTEGER NOT NULL,source_id TEXT NOT NULL,source_bytes INTEGER NOT NULL,
 grant_ref TEXT NOT NULL,acquisition_ref TEXT NOT NULL,observation_ref TEXT NOT NULL,PRIMARY KEY(owner,receipt_sha256), UNIQUE(owner,execution));
CREATE TABLE tournament_video_formal_review_links_v1(
 owner TEXT NOT NULL,roster TEXT NOT NULL,source_key TEXT NOT NULL,version TEXT NOT NULL,
 receipt_sha256 TEXT NOT NULL,review_sha256 TEXT NOT NULL,PRIMARY KEY(owner,roster,source_key,version));
"""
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

    def issue_fixture(self):
        t = int(time.time())+3600
        w = self.wrapper
        with closing(self.store._db()) as db, db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO "+BINDINGS+" VALUES("+",".join("?" for _ in range(16))+")",
                (self.oid,"synthetic-binding","revision-1","revision-1",w["source_sha256"],
                 self.doc["asset"],1,1,1,t,1,"whole_sha256","synthetic-recording",100000,
                 "synthetic-grant","verified_original_complete"))
            db.execute("INSERT INTO "+RECEIPTS+" VALUES("+",".join("?" for _ in range(25))+")",
                (self.oid,w["formal_receipt_sha256"],w["record_ref"],self.roster,self.source,
                 "synthetic-binding","revision-1",w["source_sha256"],self.doc["asset"],
                 w["candidate_sha256"],digest(self.doc),"b"*64,"e"*64,"synthetic-run",
                 "synthetic-adoption","authorized_adoption_registry",w["artifact_class"],1,t,1,
                 "synthetic-recording",100000,"synthetic-grant","synthetic-acquisition","synthetic-observation"))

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
                (BINDINGS,"grant_active",0,1),(BINDINGS,"grant_expires_at",0,int(time.time())+3600),
                (RECEIPTS,"native_pts_verified",0,1),(RECEIPTS,"active",0,1),
                (RECEIPTS,"expires_at",0,int(time.time())+3600),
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
        with closing(self.store._db()) as db,db:
            cursor=db.execute("SELECT * FROM "+RECEIPTS)
            columns=[column[0] for column in cursor.description]
            row=dict(zip(columns,cursor.fetchone()))
            row.update(receipt_sha256="e"*64,execution="synthetic-run-2")
            db.execute("INSERT INTO "+RECEIPTS+" ("+",".join(columns)+") VALUES("+
                       ",".join("?" for _ in columns)+")",[row[column] for column in columns])
        w=deepcopy(self.wrapper);w["formal_receipt_sha256"]="e"*64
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
