"""Trusted-port joins only: synthetic authorities, real R01 writer/HTTP regression."""
from contextlib import closing
from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from pvpoke_battle_video_formal_runtime import FormalReviewRuntime
from pvpoke_battle_video_verified_resolver import CurrentAdoption, CurrentIssued, VerifiedIssueResolver
from pvpoke_battle_video_formal_store import VerifiedIssue
from pvpoke_tournament_budget import Denied
import test_battle_video_formal_receipt as existing
import test_battle_video_formal_runtime as wiring


class EvidencePorts:
    """Independently controllable synthetic ports; not production authentication."""
    def __init__(self,case):
        self.case=case
        self.issue=case.verified
        b=self.issue.binding
        self.source=b
        self.adoption=CurrentAdoption(b.owner,self.issue.adoption_ref,self.issue.observation_ref,
            self.issue.execution,self.issue.record_ref,self.issue.match_id,b.source_id,b.revision,
            b.source_bytes,b.source_sha256,b.asset,self.issue.ledger_sha256,self.issue.manifest_sha256,
            "accepted_formal_observations","authorized_adoption_registry","observations_only",True,self.issue.expires_at,
            b.checked_at,b.valid_until)
        self.issuer_active=True;self.issuer_checked=b.checked_at;self.issuer_until=b.valid_until
        self.now=b.checked_at+1
        self.calls=[]
        self.resolver=VerifiedIssueResolver(read_issued=self.read_issued,read_source=self.read_source,
            read_adoption=self.read_adoption,wall=lambda:self.now)
    def read_issued(self,owner,ref):
        self.calls.append(("issuer",owner,ref));self.case.resolutions.append((owner,ref))
        if type(self.issue) is not VerifiedIssue:return self.issue
        return CurrentIssued(self.issue,self.issuer_active,self.issuer_checked,self.issuer_until)
    def read_source(self,owner,ref):
        self.calls.append(("source",owner,ref));return self.source
    def read_adoption(self,owner,ref):
        self.calls.append(("adoption",owner,ref));return self.adoption
    def resolve(self):
        return self.resolver.resolve_verified_issue(self.case.oid,self.case.verified.proof_ref)
    def attach_runtime(self):
        c=self.case
        def authorize(operator,owner,action,ref):
            return (operator is c.operator and owner==c.oid and (
                action=="issue" and ref==c.verified.proof_ref or
                action=="revoke" and ref==c.verified.binding.binding_ref))
        c.runtime=FormalReviewRuntime(c.storage,c.catalog,verified_resolver=self.resolver,
            operator_authorizer=authorize,allowed_owners=frozenset({c.oid}))


class ResolverTests(TestCase):
    def setUp(self):
        self.case=wiring.RuntimeWiringTests("test_existing_http_scope_gate_issue_and_revoke_raw_unchanged")
        self.addCleanup(self.case.doCleanups);self.case.setUp()
        self.p=EvidencePorts(self.case)

    def test_exact_authoritative_join_uses_current_source_and_copies_wrapper(self):
        p,c=self.p,self.case
        result=p.resolve();self.assertEqual(result,c.verified)
        self.assertEqual(p.calls,[("issuer",c.oid,c.verified.proof_ref),
            ("source",c.oid,c.verified.binding.binding_ref),("adoption",c.oid,c.verified.adoption_ref)])
        result.wrapper["candidate_sha256"]="f"*64
        self.assertEqual(p.resolve(),c.verified)
        p.now+=10; p.source=replace(p.source,checked_at=p.now-1,valid_until=p.now+250)
        p.issuer_checked=p.now-1;p.issuer_until=p.now+250
        p.adoption=replace(p.adoption,checked_at=p.now-1,valid_until=p.now+250)
        self.assertEqual(p.resolve(),replace(c.verified,binding=p.source))
        self.assertEqual(p.resolve().expires_at,c.verified.expires_at)

    def test_malformed_missing_or_cross_owner_issuer_evidence_stops_before_other_ports(self):
        p,c=self.p,self.case
        for invalid in (None,{},replace(c.verified,proof_ref="other"),
                replace(c.verified,binding=replace(c.verified.binding,owner="c"*64)),
                replace(c.verified,binding=replace(c.verified.binding,whole_hash_verified=False)),
                replace(c.verified,adopted=False),replace(c.verified,native_pts_verified=False),
                replace(c.verified,issuer_ref=""),replace(c.verified,ledger_sha256="wrong")):
            with self.subTest(kind=type(invalid).__name__):
                p.issue=invalid;p.calls.clear();self.assertIsNone(p.resolve());self.assertEqual([x[0] for x in p.calls],["issuer"])
        p.issue=c.verified;p.calls.clear()
        self.assertIsNone(p.resolver.resolve_verified_issue("other",c.verified.proof_ref));self.assertEqual(p.calls,[])
        self.assertIsNone(p.resolver.resolve_verified_issue("b"*64,c.verified.proof_ref));self.assertEqual([x[0] for x in p.calls],["issuer"])

    def test_source_revision_acl_grant_hash_asset_and_freshness_fail_closed(self):
        p,c=self.p,self.case;b=c.verified.binding
        cases=[None,{},replace(b,owner="b"*64),replace(b,binding_ref="other"),replace(b,source_id="wrong"),
            replace(b,revision="revision-2"),replace(b,source_bytes=b.source_bytes+1),
            replace(b,source_sha256="b"*64),replace(b,asset="b"*64),replace(b,grant_ref="other"),
            replace(b,grant_expires_at=b.grant_expires_at+1),replace(b,grant_active=False),
            replace(b,owner_acl_verified=False),replace(b,whole_hash_verified=False),replace(b,asset_verified=False),
            replace(b,source_proof_stage="range_only"),replace(b,checked_at=b.checked_at-1),
            replace(b,valid_until=b.valid_until+1),replace(b,checked_at=p.now+1),
            replace(b,checked_at=p.now,valid_until=p.now+301)]
        for bad in cases:
            p.source=bad;self.assertIsNone(p.resolve())
        p.source=b;p.now=b.valid_until;self.assertIsNone(p.resolve())
        p.source=replace(b,checked_at=p.now-1,valid_until=p.now+230);self.assertIsNone(p.resolve())
        p.issuer_checked=p.now-1;p.issuer_until=p.now+230
        p.adoption=replace(p.adoption,checked_at=p.now-1,valid_until=p.now+230)
        self.assertIsNotNone(p.resolve())

    def test_adoption_current_exact_owner_source_observation_and_digest(self):
        p=self.p;a=p.adoption
        for field,value in (("owner","b"*64),("adoption_ref","other"),("observation_ref","other"),
                ("execution","other"),("record_ref","other"),("match_id","other"),("source_id","other"),
                ("revision","other"),("source_bytes",13),("source_sha256","b"*64),("asset","b"*64),
                ("ledger_sha256","c"*64),("manifest_sha256","b"*64),("active",False),
                ("decision","complete_local_preview_only"),("authority","self_reported"),
                ("review_scope","transport_only"),("expires_at",p.now),("expires_at",p.issue.expires_at-1),
                ("checked_at",p.now+1),("valid_until",p.now),("valid_until",p.now+301)):
            with self.subTest(field=field):
                self.assertNotEqual(getattr(a,field),value)
                p.adoption=replace(a,**{field:value});self.assertIsNone(p.resolve())
        for bad in (None,{}):p.adoption=bad;self.assertIsNone(p.resolve())
        p.adoption=a;self.assertIsNotNone(p.resolve())

    def test_issuer_and_adoption_freshness_clip_existing_source_lease(self):
        p=self.p;b=p.source
        for field,value in (("issuer_active",False),("issuer_checked",p.now+1),
                ("issuer_until",p.now),("issuer_until",p.now+301)):
            old=getattr(p,field);setattr(p,field,value)
            self.assertIsNone(p.resolve());setattr(p,field,old)
        p.issuer_until=p.now+100;p.adoption=replace(p.adoption,valid_until=p.now+80)
        result=p.resolve();self.assertEqual(result.binding.valid_until,p.now+80)
        self.assertEqual(result.binding.checked_at,b.checked_at)
        self.assertEqual(result.expires_at,p.issue.expires_at)
        p.now+=80;self.assertIsNone(p.resolve())

    def test_durable_shortest_lease_and_same_source_snapshot_cannot_extend(self):
        p,c=self.p,self.case;p.issuer_until=p.now+50
        p.adoption=replace(p.adoption,valid_until=p.now+30)
        p.attach_runtime();self.assertEqual(c.issue(),c.wrapper)
        def lease():
            with closing(c.store._db()) as db:
                return db.execute("SELECT checked_at,valid_until,epoch FROM tournament_video_formal_leases_v1").fetchone()
        self.assertEqual(lease(),(p.source.checked_at,p.now+30,1))
        # Renew only the issuer/adoption snapshots. No newly checked source
        # means the durable original lease must not be extended by the writer.
        p.issuer_until=p.now+100;p.adoption=replace(p.adoption,valid_until=p.now+80)
        self.assertEqual(p.resolve().binding.valid_until,p.now+80)
        c.deny(c.issue,403);self.assertEqual(lease(),(p.source.checked_at,p.now+30,1))
        registry=c.runtime.registry_for_request(c.storage,c.catalog,c.actor)
        with patch("pvpoke_battle_video_formal_receipt.time.time",return_value=p.now+30):
            c.deny(lambda:registry.request(c.actor,c.body()),403)
        self.assertEqual(c.count(existing.LINKS),0);c.unchanged()

    def test_expiry_measured_after_authority_lookup_and_tampered_wrapper_denies(self):
        p,c=self.p,self.case
        for change in ({"source_sha256":"b"*64},{"record_ref":"other"},{"review":dict(c.wrapper["review"],asset="b"*64)}):
            p.issue=replace(c.verified,wrapper=dict(c.wrapper,**change));self.assertIsNone(p.resolve())
        p.issue=c.verified
        def slow(owner,ref):
            p.now=p.source.valid_until
            return p.adoption
        resolver=VerifiedIssueResolver(read_issued=p.read_issued,read_source=p.read_source,
            read_adoption=slow,wall=lambda:p.now)
        self.assertIsNone(resolver.resolve_verified_issue(c.oid,c.verified.proof_ref))
        p.now=c.verified.binding.checked_at+1
        p.issue=replace(c.verified,expires_at=p.now)
        self.assertIsNone(p.resolve())

    def test_port_unavailability_and_known_revocation_denied_without_new_receipt(self):
        p,c=self.p,self.case;p.attach_runtime()
        p.issue=None;c.deny(c.issue,403);self.assertEqual(c.count(existing.RECEIPTS),0)
        p.issue=c.verified;p.adoption=replace(p.adoption,active=False);c.deny(c.issue,403)
        self.assertEqual(c.count(existing.RECEIPTS),0)
        def unavailable(*_):raise OSError("synthetic authority outage")
        p.resolver=VerifiedIssueResolver(read_issued=p.read_issued,read_source=unavailable,
            read_adoption=p.read_adoption,wall=lambda:p.now);p.attach_runtime();c.deny(c.issue,503)
        self.assertEqual(c.count(existing.BINDINGS),0);c.unchanged()

    def test_real_private_writer_http_r01_uses_resolver_and_no_aggregate_change(self):
        p,c=self.p,self.case;p.attach_runtime();c.exercise_http()
        # The prior HTTP test calls the authorized durable revoke; no automatic
        # revocation event transport is invented. Resolver rejects even renewed
        # issuance if an independent adoption is now revoked.
        p.adoption=replace(p.adoption,active=False);c.deny(c.issue,403)
        self.assertEqual(c.count(existing.RECEIPTS),1);c.unchanged()
