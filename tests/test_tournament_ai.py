from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier, Event
import unittest

from pvpoke_tournament_ai import (API_SCHEMA, REPORT_SCHEMA, TOOL, Actor, AnalysisService,
    Policy, Rate, Snapshot, digest, native_runner, server_actor)
from pvpoke_tournament_budget import Denied, Ledger


class TournamentTests(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(tempfile.TemporaryDirectory()))/"budget.sqlite"
        self.ledger=Ledger(self.path)
        self.now=1_800_000_000
        self.owner=server_actor(private_root_key=True)
        self.other=server_actor(verified_subject="separate",authorized_admin_subject="separate")
        rate=Rate(10_000,20_000,30000,300,("medium","high"))
        self.policy=Policy(True,self.now+1800,{"gemini-4-hydrogen":rate},(30000,30000,90000,90000),
                           2,1,(20,10),55)
        self.report=dict(schema=REPORT_SCHEMA, scope={
            "rules":{"kind":"cp1500-lv50","max_megas_in_three":0,"max_megas_in_six":0},
            "meta":{"kind":"public_preset","public_preset":"pvpoke:great"},"source":"manual_pre_tournament_review"},
            rosters={"own":["azumarill","registeel","lanturn","skarmory","altaria","medicham"],
                     "opponent":["azumarill","registeel","lanturn","skarmory","altaria","medicham"]},
            observations={"matches":[{"id":"M001","series":"S01","game":1,"lead":"azumarill",
                                      "bench":["registeel",None]}],
                          "sample":{"matches":1,"lead_known":1,"trio_known":0,"lead_unknown":0,"trio_unknown":1},
                          "frequencies":[],"co_picks":[],"bo3_changes":[]},
            analysis={"static":None,"dynamic":None})
        self.version=digest({"rev":1})
        self.queries=[]
        self.proposals=[]
        self.compute=[]
        self.factory=0
        self.vendor_should_timeout=False
        self.hook=None

    def snapshot(self,**kwargs):
        fields=dict(owner=self.owner.owner,version=self.version,report=self.report,legal_cases={},
                    current=lambda:self.version)
        return Snapshot(**(fields|kwargs))

    def body(self,id=1,**kwargs):
        return dict(schema=API_SCHEMA,action="commentary",request_id=f"{id:032x}",
                    input_digest=digest(self.report),consent=True)|kwargs

    @staticmethod
    def usage():
        return dict(input_tokens=10,visible_output_tokens=25,thinking_tokens=30)

    @staticmethod
    def analysis():
        return dict(observations=["M001"],calculation_facts=[],hypotheses=[
            dict(kind="lead_pressure",evidence=["M001"],counterexamples=[],confidence="limited")])

    def factory_vendor(self):
        self.factory+=1
        return self.vendor

    def vendor(self,**kwargs):
        self.queries.append(kwargs)
        if self.hook:
            self.hook(len(self.queries))
        if self.vendor_should_timeout:
            raise TimeoutError("synthetic secret credential")
        if self.proposals:
            return self.proposals.pop(0)
        return dict(usage=self.usage(),calls=[],analysis=self.analysis())

    def compare(self,payload):
        self.compute.append(payload)
        return dict(comparison="fixed_native_scenarios_not_probability",rows=[
            dict(candidate_id="A",case_id="X",status="completed",outcome="self_ko_win", private="redacted"),
            dict(candidate_id="B",case_id="X",status="uncomputed",reason="timeout", private="redacted")])

    def service(self,**kw):
        return AnalysisService(**(dict(ledger=self.ledger,policy=lambda:self.policy,vendor_factory=self.factory_vendor,
                                      compare=self.compare,wall=lambda:self.now)|kw))

    def amounts(self):
        with sqlite3.connect(self.path) as db:
            return db.execute("SELECT charge,settled FROM tournament_ai_call ORDER BY sequence").fetchall()

    def denied(self, reason, fn, *args):
        with self.assertRaises(Denied) as cm:
            fn(*args)
        self.assertEqual(cm.exception.reason,reason)

    @staticmethod
    def proposal(case="R001",name=TOOL):
        return dict(usage=TournamentTests.usage(),calls=[dict(name=name,case_id=case,reason="lead_pressure")],analysis=None)

    def case(self,roster=None):
        roster=roster or self.report["rosters"]["own"]
        def card(species):
            return dict(species=species,fast="MOVE",charged1="ONE",charged2="TWO",atk=0,**{
                "def":15,"hp":15,"level_override":28})
        return dict(quick_three=True,ruleset_id="cp1500-lv50-v1",policy="native-standard-both-v1",
                    candidates=[dict(id="A",members=list(map(card,roster[:3]))),
                                dict(id="B",members=list(map(card,roster[1:4])))],
                    cases=[dict(id="X",members=list(map(card,roster[3:6])))])

    def test_unauthenticated_shared_cookie_forged_role_disabled_and_unpriced_never_invoke(self):
        svc=self.service()
        for actor in (None,Actor(self.owner.owner,True),server_actor(verified_subject="another",authorized_admin_subject="owner")):
            self.denied("admin_required",svc.run,actor,self.body(model="gemini-4-neon"),self.snapshot())
        self.denied("invalid_input",svc.run,self.owner,self.body(admin=True),self.snapshot())
        self.denied("invalid_input",svc.run,self.owner,self.body(owner=self.owner.owner),self.snapshot())
        self.denied("model_or_thinking_not_allowed",svc.run,self.owner,self.body(model="gemini-4-neon"),self.snapshot())
        self.denied("model_or_thinking_not_allowed",svc.run,self.owner,self.body(thinking="xhigh"),self.snapshot())
        self.denied("invalid_input",svc.run,self.owner,self.body(consent=False),self.snapshot())
        self.policy=replace(self.policy,confirmed_until=self.now)
        self.denied("budget_unavailable",svc.run,self.owner,self.body(),self.snapshot())
        self.policy=Policy()
        self.denied("disabled",svc.run,self.owner,self.body(),self.snapshot())
        self.assertEqual((self.factory,self.queries,self.amounts()),(0,[],[]))

    def test_server_snapshot_ownership_and_stale_or_private_inputs_never_invoke(self):
        svc=self.service()
        self.denied("not_found",svc.run,self.other,self.body(),self.snapshot())
        self.denied("stale_input",svc.run,self.owner,self.body(input_digest="a"*64),self.snapshot())
        self.denied("stale_input",svc.run,self.owner,self.body(),self.snapshot(current=lambda:"stale"))
        self.report["observations"]["matches"][0]["opponent_name"]="synthetic-private"
        self.denied("invalid_input",svc.run,self.owner,self.body(),self.snapshot())
        self.report["observations"]["matches"][0].pop("opponent_name")
        self.report["observations"]["matches"][0]["lead"]="https://example.test/x"
        self.denied("invalid_input",svc.run,self.owner,self.body(),self.snapshot())
        self.report["observations"]["matches"][0]["lead"]="a"*17000
        self.denied("input_too_large",svc.run,self.owner,self.body(),self.snapshot())
        self.assertEqual((self.factory,self.queries,self.amounts()),(0,[],[]))

    def test_commentary_input_preserves_manual_facts_and_settles_once(self):
        svc=self.service()
        self.assertEqual(svc.choices(self.owner),{"gemini-4-hydrogen":["medium","high"]})
        result=svc.run(self.owner,self.body(),self.snapshot())
        self.assertEqual(result["status"],"complete")
        self.assertEqual(result["analysis"],self.analysis())
        self.assertEqual(self.queries[0]["report"],self.report)
        self.assertFalse(self.queries[0]["allow_functions"])
        self.assertEqual((self.queries[0]["model"],self.queries[0]["thinking"]),("gemini-4-hydrogen","medium"))
        self.assertEqual(self.amounts(),[(2,1)])
        self.denied("duplicate_request",self.service(ledger=Ledger(self.path)).run,self.owner,self.body(),self.snapshot())
        self.denied("duplicate_request",self.service().run,self.owner,self.body(2),self.snapshot())
        self.assertEqual(self.factory,1)

    def _paid_hydrogen(self, old=0, *, adaptive=True):
        cap=1_600_000
        rate=Rate(1_500_000,7_500_000,1_048_576,3000,("medium",))
        self.policy=replace(self.policy,caps=(cap,)*4,lifetime_cap=cap,
                            no_time_limit=adaptive,confirmed_until=0 if adaptive else self.now+60,
                            prices={"gemini-4-hydrogen":rate})
        if old:
            # Standalone already settled operator usage, not a synthetic send.
            account=self.other.owner
            self.ledger.start(account,"earlier","earlier",self.now-120,owner_slots=1,global_slots=1,minute=(3,2))
            self.ledger.reserve(account,"earlier",0,self.now-120,old,self.policy.caps,lifetime_cap=cap)
            self.ledger.settle(account,"earlier",0,old)
            self.ledger.close(account,"earlier")
        return rate

    def test_paid_commentary_budgets_output_and_retries_one_closed_unsent_attempt(self):
        rate=self._paid_hydrogen(12_479,adaptive=False)
        self.assertEqual(rate.reservation,1595364)
        blocked=self.service().run(self.owner,self.body(),self.snapshot())
        self.assertEqual(blocked["reason"],"budget_limit")
        self.assertEqual(self.factory,0)
        self.assertEqual(self.amounts(),[(12_479,1)])
        self._paid_hydrogen()
        def see_reservation(_):
            with sqlite3.connect(self.path) as db:
                amount,settled=db.execute("SELECT SUM(charge),SUM(settled) FROM tournament_ai_call").fetchone()
            self.assertEqual((amount,settled),(1_599_998,1))
        self.hook=see_reservation
        result=self.service().run(self.owner,self.body(2),self.snapshot())
        self.assertEqual((result["status"],self.queries[0]["output_tokens"]),("complete",1954))
        self.assertIs(result["budgeted_output"],True)
        self.assertEqual(len(self.amounts()),2)
        self.assertTrue(all(settled for _,settled in self.amounts()))
        self.denied("duplicate_request",self.service().run,self.owner,self.body(3),self.snapshot())
        self.assertEqual(self.factory,1)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tournament_ai_run").fetchone()[0],3)

    def test_paid_commentary_budget_below_output_floor_does_not_record_or_send(self):
        self._paid_hydrogen(20_000)
        for i in (1,2):
            result=self.service().run(self.owner,self.body(i),self.snapshot())
            self.assertEqual((result["status"],result["reason"]),("partial","budget_limit"))
        self.assertEqual(self.factory,0)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM tournament_ai_run").fetchone()[0],1)

    def test_paid_commentary_blocks_unsent_retry_if_old_call_was_ever_reserved(self):
        self._paid_hydrogen()
        self.vendor_should_timeout=True
        result=self.service().run(self.owner,self.body(),self.snapshot())
        self.assertEqual((result["reason"],self.queries[0]["output_tokens"]),("vendor_unavailable",3000))
        self.assertEqual(self.amounts(),[(1595364,0)])
        self.denied("duplicate_request",self.service().run,self.owner,self.body(2),self.snapshot())
        self.assertEqual(self.factory,1)

    def test_paid_commentary_atomically_limits_simultaneous_first_call_reservations(self):
        self._paid_hydrogen(12_479)
        start,entered,release=Barrier(2),Event(),Event()
        self.hook=lambda _:(entered.set(),self.assertTrue(release.wait(5)))
        def run(actor,n):
            separate=self.service(ledger=Ledger(self.path))
            start.wait(5)
            return separate.run(actor,self.body(n),self.snapshot(owner=actor.owner))
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs=[pool.submit(run,actor,i) for i,actor in enumerate((self.owner,self.other),1)]
            import concurrent.futures as futures
            try:
                self.assertTrue(entered.wait(5))
                done,waiting=futures.wait(jobs,timeout=5,return_when=futures.FIRST_COMPLETED)
                self.assertEqual(len(done),1)
                self.assertEqual(done.pop().result()["reason"],"budget_limit")
            finally:
                release.set()
            self.assertEqual(waiting.pop().result(5)["status"],"complete")
        self.assertEqual(self.factory,1)

    def test_paid_commentary_never_retries_legacy_zero_dollar_settled_call(self):
        self._paid_hydrogen(adaptive=False)
        self.proposals=[dict(usage=dict(input_tokens=10,visible_output_tokens=1,thinking_tokens=0),
                            calls=[],analysis=self.analysis())]
        self.assertEqual(self.service().run(self.owner,self.body(),self.snapshot())["status"],"complete")
        # Reproduce an older, legitimately known settled $0 entry without
        # creating any real provider activity or editing the live ledger.
        with sqlite3.connect(self.path) as db:
            db.execute("UPDATE tournament_ai_call SET charge=0 WHERE settled=1")
        self._paid_hydrogen()
        self.denied("duplicate_request",self.service().run,self.owner,self.body(2),self.snapshot())
        self.assertEqual(self.factory,1)

    def test_paid_commentary_refunds_definitely_unsent_hold_if_cancelled_or_stale(self):
        owner=self.owner.owner
        fixture=self
        for stale in (False,True):
            with self.subTest(stale=stale):
                self.report["scope"]["meta"]["public_preset"]="pvpoke:ultra" if stale else "pvpoke:great"
                self._paid_hydrogen()
                class BeforeCall(Ledger):
                    def start(self, *args, **kwargs):
                        reserved=super().start(*args,**kwargs)
                        if stale:
                            fixture.version=digest({"rev":3})
                        else:
                            self.cancel(owner,args[1])
                        return reserved
                result=self.service(ledger=BeforeCall(self.path)).run(self.owner,self.body(1+stale),self.snapshot())
                self.assertEqual(result["reason"],"stale_input" if stale else "cancelled")
        self.assertEqual(self.factory,0)
        self.assertEqual(self.amounts(),[(0,1),(0,1)])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT DISTINCT state FROM tournament_ai_run").fetchall(),[("closed",)])

    def test_unknown_references_and_free_text_are_not_factual_results(self):
        bad=self.analysis()
        bad["hypotheses"][0].update(evidence=["M999"])
        self.proposals=[dict(usage=self.usage(),calls=[],analysis=bad)]
        result=self.service().run(self.owner,self.body(),self.snapshot())
        self.assertEqual((result["status"],result["reason"],result["analysis"]),("partial","analysis_unverified",None))
        self.assertTrue(result["manual_available"])
        self.assertEqual(self.amounts(),[(2,1)])

    def test_real_permitted_followup_incorporates_only_normalized_result(self):
        import test_team_battle_http as http
        fixture=http.TeamBattleHTTPTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        original=deepcopy(fixture.store.get_party(fixture.party["id"]))
        matrix=fixture._paired()
        matrix["cases"]=matrix["cases"][:1]
        species=[row["species"] for row in fixture.rows]
        self.report["rosters"]={"own":species,"opponent":species}
        final=self.analysis()
        final["calculation_facts"]=["C003"]
        final["hypotheses"][0]["evidence"].append("C003")
        self.proposals=[self.proposal(),dict(usage=self.usage(),calls=[],analysis=final)]
        result=self.service(compare=native_runner(game_master=fixture.gm,catalog=fixture.catalog,cpms=fixture.cpms,
                                              engine=http.web.engine,reserve_compute=http.web.try_reserve_compute,
                                              release_compute=http.web.release_compute)).run(self.owner,self.body(action="hypotheses"),
                                                                         self.snapshot(legal_cases={"R001":matrix}))
        self.assertEqual(result["status"],"complete",result)
        self.assertEqual(len(result["calculations"]),1)
        evidence=result["calculations"][0]["result"]
        self.assertEqual(evidence["method"],"fixed_native_scenarios_not_probability")
        self.assertTrue(any(row["status"]=="completed" for row in evidence["rows"]))
        for row in evidence["rows"]:
            if row["status"]=="uncomputed":
                self.assertNotIn("outcome",row)
        self.assertEqual(self.queries[0]["case_ids"],("R001",))
        self.assertFalse(self.queries[1]["allow_functions"])
        self.assertEqual(self.queries[1]["history"],tuple(result["calculations"]))
        self.assertEqual(self.amounts(),[(2,1),(2,1)])
        self.assertEqual(original,fixture.store.get_party(fixture.party["id"]))
        self.assertFalse(fixture.sessions._sessions)

    def test_tool_not_named_or_authorized_no_execution_or_second_vendor_call(self):
        for i,(case,name) in enumerate((("R001","run_url"),("R999",TOOL)),1):
            self.report["scope"]["meta"]["public_preset"]=["pvpoke:great","pvpoke:ultra"][i-1]
            self.proposals=[self.proposal(case,name)]
            result=self.service().run(self.owner,self.body(i,action="hypotheses"),self.snapshot(legal_cases={"R001":self.case()}))
            self.assertEqual(result["reason"],"tool_unverified")
        self.assertEqual((len(self.queries),self.compute),(2,[]))

    def test_post_hoc_case_scope_blocks_unregistered_species_and_custom_cup(self):
        case=self.case()
        case["candidates"][0]["members"][0]["species"]="hidden_form"
        self.proposals=[self.proposal()]
        result=self.service().run(self.owner,self.body(action="hypotheses"),self.snapshot(legal_cases={"R001":case}))
        self.assertEqual(result["reason"],"case_unavailable")
        self.assertFalse(self.compute)

    def test_tool_cap_and_response_shape_even_if_model_requests_fourth(self):
        self.proposals=[self.proposal(f"R{i:03d}") for i in range(1,5)]
        legal={}
        for i in range(1,5):
            case=self.case()
            case["candidates"][0]["members"][0]["atk"]=i
            legal[f"R{i:03d}"]=case
        result=self.service().run(self.owner,self.body(action="hypotheses"),self.snapshot(legal_cases=legal))
        self.assertEqual((result["reason"],len(self.compute),len(self.queries)),("tool_limit",3,4))
        self.assertFalse(self.queries[-1]["allow_functions"])
        self.assertNotIn("private",json.dumps(self.queries))

    def test_tool_duplicate_without_retry(self):
        self.proposals=[self.proposal(),self.proposal()]
        result=self.service().run(self.owner,self.body(action="hypotheses"),
                                  self.snapshot(legal_cases={i:self.case() for i in ("R001","R002")}))
        self.assertEqual((result["reason"],len(self.compute),len(self.queries)),("tool_duplicate",1,2))

    def test_ambiguous_timeout_and_missing_usage_retain_worst_case(self):
        self.vendor_should_timeout=True
        result=self.service().run(self.owner,self.body(),self.snapshot())
        self.assertEqual(result["reason"],"vendor_unavailable")
        self.assertNotIn("secret",json.dumps(result))
        self.vendor_should_timeout=False
        self.proposals=[dict(usage=None,calls=[],analysis=self.analysis())]
        result=self.service().run(self.owner,self.body(2,action="hypotheses"),self.snapshot())
        self.assertEqual(result["reason"],"usage_unavailable")
        self.assertEqual(self.amounts(),[(306,0),(306,0)])

    def test_budget_cap_rechecked_between_tool_and_second_paid_call(self):
        self.policy=replace(self.policy,caps=(307,307,90000,90000))
        self.proposals=[self.proposal()]
        result=self.service().run(self.owner,self.body(action="hypotheses"),
                                  self.snapshot(legal_cases={"R001":self.case()}))
        self.assertEqual((result["reason"],len(self.compute),len(self.queries)),("budget_limit",1,1))
        self.assertEqual(len(result["calculations"]),1)

    def test_stale_cancel_and_other_owner_during_midflight(self):
        svc=self.service()
        self.proposals=[self.proposal()]
        revoked=Event()
        arrived=Event()
        self.hook=lambda _:(arrived.set(),self.assertTrue(revoked.wait(5)))
        with ThreadPoolExecutor(max_workers=1) as pool:
            pending=pool.submit(svc.run,self.owner,self.body(action="hypotheses"),
                                self.snapshot(legal_cases={"R001":self.case()}))
            self.assertTrue(arrived.wait(5))
            self.denied("not_found",svc.cancel,self.other,self.body()["request_id"])
            self.assertTrue(svc.cancel(self.owner,self.body()["request_id"])["cancel_requested"])
            self.denied("concurrent_limit",svc.run,self.owner,self.body(2),self.snapshot())
            revoked.set()
            result=pending.result(5)
        self.assertEqual((result["reason"],result["calculations"],result["analysis"]),("cancelled",[],None))
        self.assertEqual((len(self.queries),self.compute),(1,[]))
        self.hook=lambda _:setattr(self,"version",digest({"rev":2}))
        self.proposals=[self.proposal()]
        result=svc.run(self.owner,self.body(2,thinking="high"),self.snapshot())
        self.assertEqual((result["reason"],result["calculations"]),("stale_input",[]))

    def test_atomic_budget_across_independent_connections_simultaneous_owners(self):
        start=Barrier(2)
        self.policy=replace(self.policy,caps=(306,306,306,306))
        entered=Event()
        release=Event()
        self.hook=lambda _:(entered.set(),self.assertTrue(release.wait(5)))
        def run(actor,ident):
            separate=self.service(ledger=Ledger(self.path))
            start.wait(5)
            return separate.run(actor,self.body(ident),self.snapshot(owner=actor.owner))
        with ThreadPoolExecutor(max_workers=2) as pool:
            pending=[pool.submit(run,actor,i) for i,actor in enumerate((self.owner,self.other),1)]
            self.assertTrue(entered.wait(5))
            import concurrent.futures as futures
            done,waiting=futures.wait(pending,timeout=5,return_when=futures.FIRST_COMPLETED)
            self.assertEqual(len(done),1)
            self.assertEqual(done.pop().result()["reason"],"budget_limit")
            release.set()
            self.assertEqual(waiting.pop().result(5)["status"],"complete")
        self.assertEqual(self.factory,1)

    def test_same_condition_under_a_different_case_name_is_still_duplicate(self):
        self.proposals=[self.proposal("R001"),self.proposal("R002")]
        out=self.service().run(self.owner,self.body(action="hypotheses"),
              self.snapshot(legal_cases={case:self.case() for case in ("R001","R002")}))
        self.assertEqual((out["reason"],len(self.compute),len(self.queries)),("tool_duplicate",1,2))

    def test_provider_limit_breach_persistently_stops_all_owners(self):
        usage=self.usage()
        usage["thinking_tokens"]=301
        self.proposals=[dict(usage=usage,calls=[],analysis=self.analysis())]
        result=self.service().run(self.owner,self.body(),self.snapshot())
        self.assertEqual(result["reason"],"usage_limit")
        self.assertTrue(self.amounts()[0][1])
        self.denied("budget_unavailable",self.service(ledger=Ledger(self.path)).run,self.other,
                    self.body(2),self.snapshot(owner=self.other.owner))
        self.assertEqual(len(self.queries),1)

    def test_both_uncomputed_is_not_evidence_for_confirmed_analysis(self):
        incomplete=dict(comparison="fixed_native_scenarios_not_probability",rows=[
            dict(candidate_id=side,case_id="X",status="uncomputed",reason="timeout") for side in ("A","B")])
        analysis=self.analysis()
        analysis["calculation_facts"]=["C003"]
        self.proposals=[self.proposal(),dict(usage=self.usage(),calls=[],analysis=analysis)]
        result=self.service(compare=lambda _:incomplete).run(self.owner,self.body(action="hypotheses"),
                    self.snapshot(legal_cases={"R001":self.case()}))
        self.assertEqual(result["reason"],"analysis_unverified")
        self.assertEqual(len(result["calculations"]),1)
        self.assertTrue(all("outcome" not in row for row in result["calculations"][0]["result"]["rows"]))

    def observation_packet(self):
        value=deepcopy(self.report)
        o=value["observations"]
        for sid in sorted(value["rosters"]["opponent"]):
            o["frequencies"].append(dict(species=sid,
                lead={"observed":1 if sid=="azumarill" else 0,"known":1},
                selected={"observed":0,"known":0},
                seen_in_partial=1 if sid in ("azumarill","registeel") else 0))
        o["co_picks"]=[dict(species=["azumarill","registeel"],observed=0,known=0,seen_in_partial=1)]
        return value

    def test_browser_snapshot_never_trusts_calculations_or_rewritten_denominators(self):
        from pvpoke_tournament_snapshots import TournamentSnapshots
        vault=TournamentSnapshots()
        trusted=set(self.report["rosters"]["own"])
        packet=self.observation_packet()
        gate=lambda candidate,**kw:vault.capture(self.owner,candidate,catalog_ids=trusted,**kw)
        forged=deepcopy(packet)
        forged["observations"]["frequencies"][0]["lead"]["observed"]=1
        self.denied("invalid_input",gate,forged)
        forged=deepcopy(packet)
        forged["observations"]["matches"][0]["bench"][0]="unregistered"
        self.denied("invalid_input",gate,forged)
        forged=deepcopy(packet)
        forged["analysis"]["dynamic"]=dict(id="C002",method="one_opponent_charge_same_prefix",
                                           status="uncomputed",reason="native_timeout")
        self.denied("calculation_provenance_required",gate,forged)
        capture=gate(forged,verified_analysis=forged["analysis"])
        snapshot=vault.take(self.owner,capture["snapshot_id"],capture["input_digest"])
        self.assertEqual(snapshot.report,forged)
        self.assertFalse(self.queries)

    def test_browser_snapshot_owner_single_use_expiry_and_same_revision_dedup(self):
        from pvpoke_tournament_snapshots import TournamentSnapshots,TTL
        stamp=100
        vault=TournamentSnapshots(monotonic=lambda:stamp)
        packet=self.observation_packet()
        trusted=set(self.report["rosters"]["own"])
        self.denied("admin_required",lambda:vault.capture(None,packet,catalog_ids=trusted))
        first=vault.capture(self.owner,packet,catalog_ids=trusted)
        self.denied("not_found",vault.take,self.other,first["snapshot_id"],first["input_digest"])
        self.denied("stale_input",vault.take,self.owner,first["snapshot_id"],"a"*64)
        snapshot=vault.take(self.owner,first["snapshot_id"],first["input_digest"])
        self.denied("duplicate_request",vault.take,self.owner,first["snapshot_id"],first["input_digest"])
        self.assertEqual(snapshot.current(),snapshot.version)
        packet["scope"]["meta"]["kind"]="changed input"
        self.assertEqual(snapshot.report["scope"]["meta"]["kind"],"public_preset")
        packet["scope"]["meta"]["kind"]="public_preset"
        second=vault.capture(self.owner,packet,catalog_ids=trusted)
        self.assertIsNone(snapshot.current())
        subsequent=vault.take(self.owner,second["snapshot_id"],second["input_digest"])
        self.assertEqual(subsequent.version,snapshot.version)
        third=vault.capture(self.owner,packet,catalog_ids=trusted)
        stamp+=TTL
        self.assertIsNone(subsequent.current())
        self.denied("not_found",vault.take,self.owner,third["snapshot_id"],third["input_digest"])
        self.assertFalse(self.queries)

    def test_browser_packet_never_registers_function_cases_itself(self):
        from pvpoke_tournament_snapshots import TournamentSnapshots
        vault=TournamentSnapshots()
        trusted=set(self.report["rosters"]["own"])
        forged=self.observation_packet()
        forged["approved_cases"]={"R001":self.case()}
        self.denied("invalid_input",lambda:vault.capture(self.owner,forged,catalog_ids=trusted))
        valid=self.observation_packet()
        ack=vault.capture(self.owner,valid,catalog_ids=trusted,approved_cases={"R001":self.case()})
        snapshot=vault.take(self.owner,ack["snapshot_id"],ack["input_digest"])
        self.assertEqual(list(snapshot.legal_cases),["R001"])
        self.assertNotIn("approved_cases",snapshot.report)
        self.assertFalse(self.queries)

    def test_browser_snapshot_concurrent_take_allows_one_actor_call(self):
        from pvpoke_tournament_snapshots import TournamentSnapshots
        vault=TournamentSnapshots()
        ack=vault.capture(self.owner,self.observation_packet(),catalog_ids=set(self.report["rosters"]["own"]))
        tasks=Barrier(2)
        def claim():
            tasks.wait(5)
            try:
                return vault.take(self.owner,ack["snapshot_id"],ack["input_digest"])
            except Denied as denied:
                return denied.reason
        with ThreadPoolExecutor(2) as pool:
            result=[future.result(5) for future in (pool.submit(claim),pool.submit(claim))]
        self.assertEqual(sum(isinstance(item,Snapshot) for item in result),1)
        self.assertIn("duplicate_request",result)

    def test_daily_monthly_and_minute_cap_separate(self):
        s=self.ledger
        def admit(n,stamp):
            s.start("u",str(n),str(n),stamp,owner_slots=1,global_slots=2,minute=(2,2))
        base=self.now
        admit(1,base);s.reserve("u","1",0,base,30,(60,50,100,80));s.close("u","1")
        admit(2,base)
        self.denied("budget_limit",s.reserve,"u","2",0,base,21,(60,50,100,80))
        s.reserve("u","2",0,base,20,(60,50,100,80));s.close("u","2")
        self.denied("rate_limit",admit,3,base)
        tomorrow=base+86400
        admit(3,tomorrow)
        self.denied("budget_limit",s.reserve,"u","3",0,tomorrow,31,(60,50,100,80))
        s.reserve("u","3",0,tomorrow,30,(60,50,100,80))
        s.close("u","3")
        later=base+40*86400
        admit(4,later);s.reserve("u","4",0,later,50,(60,50,100,80))


if __name__=="__main__":
    unittest.main()
