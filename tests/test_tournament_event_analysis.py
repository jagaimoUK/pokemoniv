"""Whole-event acceptance uses real HTTP, local SQLite and a provider double."""
from copy import deepcopy
import json
import os
from pathlib import Path
from unittest.mock import patch

from test_tournament_gateway import remote
import pvpoke_tournament_gateway as gateway
import test_tournament_vertex_admin_review as validators
from pvpoke_tournament_ai import server_actor
from pvpoke_tournament_budget import Denied
from pvpoke_tournament_event_analysis import PREPARE, RUN, RUN_RECORDS
from pvpoke_tournament_history import TournamentHistory
from pvpoke_tournament_registry import TournamentRegistry
from test_tournament_registry import CAT


EVENT="synthetic-private_event_112"
NAMES=[f"Synthetic private person {i}" for i in range(6)]
OWN=[dict(species="azumarill",fast="BUBBLE",charged1="PLAY_ROUGH",charged2=None),*([None]*5)]
ROSTERS="\n".join(f"{name},azumarill|BUBBLE|PLAY_ROUGH||1499,registeel,lanturn,skarmory,altaria,medicham" for name in NAMES)


class EventHTTP(validators.VertexAdminReviewTests):
    def setUp(self):
        super().setUp()
        remote.backend._request.return_value=CAT
        registered=dict(operation="import-rosters",csv=ROSTERS,preview=False)
        status,res=self._post(registered)
        self.assertEqual(status,200,res)
        self.rosters=res["saved"]
        self.games="\n".join(
            ["opponent,roster_id,event,series,game,lead,bench1,bench2,outcome,observed1,observed2,observed3"]+
            [f"{NAMES[i]},{self.rosters[i]['roster_id']},{EVENT},{i+1},{j+1},?,?,?,"
             f"{'loss' if j==0 else 'win'},azumarill,skarmory,lanturn"
             for i,n in enumerate((3,3,3,2,2,2)) for j in range(n)]
        )
        status,res=self._post(dict(operation="import-games",csv=self.games,preview=False))
        self.assertEqual((status,res["counts"]["valid"]), (200,15),res)
        self.menu=dict(operation=PREPARE,event_id=EVENT,own=OWN)

    def test_record_correction_rejects_old_request_after_second_edit_and_event_move(self):
        before=self._post(self.menu)[1]
        first,second=before["timeline"][:2]
        edit=dict(operation="correct-record",ref=second["ref"],lead=2,bench=[3,0],outcome="loss",
                  own_picks=["registeel","skarmory","azumarill"],note="private correction")
        self.assertEqual(self._post(edit,Authorization="")[0],401)
        self.assertEqual(self._post(edit,Origin="https://untrusted.example")[0],403)
        code,a=self._post(edit)
        self.assertEqual(code,200,a)
        self.assertEqual(a["record_id"],second["ref"][:40])
        self.assertEqual(self._post(edit)[0],409)
        edit2=dict(edit,ref=a["ref"],outcome="draw")
        code,b=self._post(edit2)
        self.assertEqual(code,200,b)
        self.assertEqual(self._post(edit)[0],409)
        self.assertEqual(self._post(dict(operation="prepare-record-analysis",refs=[a["ref"]],own=OWN))[0],409)
        after=self._post(self.menu)[1]
        self.assertEqual(after["timeline"][0],first)
        self.assertEqual(after["timeline"][1]["ref"],b["ref"])
        self.assertEqual(after["timeline"][1]["own_picks"],edit["own_picks"])
        self.assertEqual(after["timeline"][1]["note"],edit["note"])
        self.assertEqual(after["report"]["observations"]["matches"][1]["outcome"],"draw")
        event=self._post(dict(operation="save-event",name="New synthetic cup"))[1]["event"]
        moved=self._post(dict(operation="link-records",refs=[b["ref"]],event_id=event["event_id"]))[1]
        self.assertEqual(self._post(edit2)[0],409)
        self.assertEqual(self._post(dict(edit2,ref=b["ref"]))[0],409)
        current=self._post(dict(self.menu,event_id=event["event_id"]))[1]
        self.assertEqual(current["timeline"][0]["ref"],moved["refs"][0])
        self.assertEqual(current["timeline"][0]["note"],edit["note"])
        self.assertEqual(current["summary"]["draws"],1)
        self.vertex.assert_not_called()

    def test_record_note_only_does_not_export_private_fields_or_infer_a_lead(self):
        before=self._post(self.menu)[1]
        ref=before["timeline"][0]["ref"]
        edit=dict(operation="correct-record",ref=ref,lead=None,bench=[None,None],outcome="loss",
                  note="PRIVATE_NOT_EXPORTED",own_picks=["registeel","skarmory","azumarill"])
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_ENABLED":"0"}):
            code,updated=self._post(edit)
            self.assertEqual(code,200,updated)
            packet=self._post(self.menu)[1]
        self.assertEqual(packet["report"],before["report"])
        self.assertNotEqual(packet["digest"],before["digest"])
        self.assertEqual(packet["timeline"][0]["ref"],updated["ref"])
        self.vertex.assert_not_called()
        run=dict(self.menu,operation=RUN,digest=before["digest"],consent=True,request_id="a"*32)
        self.assertEqual(self._post(run)[0],409)
        self.vertex.assert_not_called()
        self.assertEqual(self._post(dict(run,digest=packet["digest"]))[0],200)
        sent=json.dumps(self.fixture.queries[0])
        for value in (edit["note"],"own_picks",updated["ref"]):
            self.assertNotIn(value,sent)

    def test_event_prepare_and_single_guarded_provider_and_private_replay(self):
        self.assertEqual(self._post(self.menu,Authorization="")[0],401)
        self.assertEqual(self._post(self.menu,Origin="https://untrusted.example")[0],403)
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_ENABLED":"0"}):
            code,a=self._post(self.menu)
        self.assertEqual(code,200,a)
        self.assertEqual((a["summary"]["opponents"],a["summary"]["roster_versions"],a["summary"]["games"]),(6,6,15))
        self.assertEqual(a["summary"]["trio_known"],15)
        self.assertEqual(a["summary"]["lead_known"],0)
        self.assertEqual(len(a["report"]["opponents"]),6)
        self.assertEqual(sum(len(r["slots"]) for r in a["report"]["opponents"]),36)
        self.assertEqual(a["report"]["own"][0],OWN[0])
        self.assertTrue(all(m["lead"] is None and m["bench"]==[None,None] and len(m["selected"])==3 for m in a["report"]["observations"]["matches"]))
        self.assertTrue(a["vertex_eligible"])
        self.assertTrue(a["practice"])
        self.assertTrue(all(p["dynamic_status"]=="uncomputed" for p in a["practice"]))
        self.vertex.assert_not_called()
        run=dict(self.menu,operation=RUN,digest=a["digest"],consent=True,request_id="9"*32)
        for body,status in ((dict(run,consent=False),400),(dict(run,digest="0"*64),409),
                            (dict(self.body,report=a["report"]),400),(dict(run,own=[None]*6),409)):
            self.assertEqual(self._post(body)[0],status)
        self.vertex.assert_not_called()
        status,paid=self._post(run)
        self.assertEqual((status,paid.get("status"),paid.get("history_saved")),(200,"complete",True),paid)
        self.assertEqual(len(self.fixture.queries),1)
        self.assertEqual(self.fixture.queries[0]["report"],a["report"])
        self.assertEqual(self.fixture.queries[0]["allow_functions"],False)
        provider_call = self.fixture.queries[0]
        # The transport deadline is a local monotonic-clock calculation, not prompt data.
        # Its decimal digits can coincidentally contain an indexed CP such as 1499.
        self.assertIsInstance(provider_call["timeout_seconds"], (float, int))
        outbound = {key: value for key, value in provider_call.items() if key != "timeout_seconds"}
        external = json.dumps(outbound)
        for private in [EVENT, "1499", *NAMES, *[i for r in self.rosters for i in r.values()]]:
            self.assertNotIn(private, external)
        for roster in outbound["report"]["opponents"]:
            for slot in roster["slots"]:
                self.assertEqual(set(slot), {"species", "fast", "charged1", "charged2"})
        saved=self._post(dict(operation="list-history",page=0,event_id=EVENT))[1]["entries"]
        self.assertEqual(len(saved),1)
        old=self._post(dict(operation="read-history",id=saved[0]["id"]))[1]
        self.assertEqual(old["analysis_record"]["event_report"],a["report"])
        self.assertEqual(old["event_id"],EVENT)
        self.assertEqual(len(self.fixture.queries),1)

    def test_cp_evidence_local_preview_provenance_and_paid_egress(self):
        from pvpoke_tournament_cp_projection import API_PATH, METHOD, OPERATION
        from pvpoke_tournament_event_analysis import valid_report
        own_builds=[dict(OWN[0],atk=1,**{"def":12},hp=15,level=45.5),*([None]*5)]
        workers=[]
        def backend_result(path,payload=None,**kwargs):
            if path != API_PATH:
                self.assertEqual(path,"/api/catalog")
                return CAT
            workers.append(payload)
            rows=[]
            for own_index, opponent_index in payload["pairs"]:
                cp=payload["opponents"][opponent_index]["cp"]
                rows.append(dict(own_slot=own_index,opponent_index=opponent_index,
                    candidate_count=31 if cp else 0,sampled_count=5 if cp else 0,
                    status="computed" if cp else "uncomputed",reason=None if cp else "missing_cp",
                    conditions=[dict(own_shields=s,opponent_shields=s,above_500=3,equal_500=0,below_500=2)
                                for s in range(3)] if cp else []))
            return {"method":METHOD,"rows":rows}
        remote.backend._request.side_effect=backend_result
        code,a=self._post(self.menu);self.assertEqual(code,200,a)
        calc=dict(self.menu,operation=OPERATION,own_builds=own_builds,digest=a["digest"],ruleset="cp1500-lv50")
        self.assertEqual(self._post(calc,Authorization="")[0],401)
        self.assertEqual(self._post({**calc,"ruleset":"mega_edition"})[0],422)
        code,data=self._post(calc);self.assertEqual(code,200,data)
        self.assertEqual(len(workers),1);self.assertTrue(data["sendable"])
        self.assertLessEqual(len(workers[0]["pairs"]),12)
        self.assertEqual(data["evidence"]["total_pairs"],36)
        self.assertTrue(valid_report(data["copy_report"], CAT["species"]))
        for extra in ({"cp":1499},{"candidate_count":2},{"roster":"R999"},{"conditions":[{"own_shields":0}]}):
            forged=deepcopy(data["copy_report"])
            forged["analysis"]["static"]["rows"][0].update(extra)
            self.assertFalse(valid_report(forged,CAT["species"]))

        self.vertex.assert_not_called()
        run=dict(self.menu,operation=RUN,digest=a["digest"],consent=True,request_id="b"*32,
                 cp_evidence_token=data["token"],own_builds=own_builds,ruleset="cp1500-lv50")
        changed=[dict(own_builds[0],atk=6),*([None]*5)]
        for body,status in ((dict(run,consent=False),400),(dict(run,digest="0"*64),409),
                            (dict(run,cp_evidence_token="5"*32),409),(dict(run,own_builds=changed),409),
                            (dict(self.body,report=data["copy_report"]),400)):
            self.assertEqual(self._post(body)[0],status)
        self.vertex.assert_not_called()
        code,answer=self._post(run)
        self.assertEqual((code,answer.get("status"),answer.get("history_saved")),(200,"complete",True),answer)
        self.assertEqual(len(workers),1,"provider consumes the verified preview rather than recalculating")
        self.assertEqual(len(self.fixture.queries),1)
        outbound=self.fixture.queries[0]["report"]
        self.assertEqual(outbound,data["copy_report"])
        packed=json.dumps(outbound)
        for value in ["1499","45.5","own_builds","opponent_index",EVENT,*NAMES,*[v for row in self.rosters for v in row.values()]]:
            self.assertNotIn(value,packed)
        self.assertEqual(outbound["analysis"]["static"]["id"],"C004")
        entries=self._post(dict(operation="list-history",page=0,event_id=EVENT))[1]["entries"]
        loaded=self._post(dict(operation="read-history",id=entries[0]["id"]))[1]
        self.assertEqual(loaded["analysis_record"]["event_report"],outbound)

    def test_selected_records_without_event_real_http_and_private_history(self):
        from pvpoke_tournament_cp_projection import API_PATH, METHOD, OPERATION
        for idx in (0,1):
            code,saved=self._post(dict(operation="save-game",roster_id=self.rosters[idx]["roster_id"],
                                       lead=0,bench=[1,2],outcome="loss"))
            self.assertEqual(code,200,saved)
        data=self._post(dict(operation="list-records"))[1]
        unassigned=[r["ref"] for r in data["records"] if r["event_id"] is None]
        self.assertEqual(len(unassigned),2)
        other=next(r["ref"] for r in data["records"] if r["event_id"]==EVENT)
        request=dict(operation="prepare-record-analysis",refs=unassigned,own=OWN)
        code,packet=self._post(request)
        self.assertEqual(code,200,packet)
        self.assertEqual(packet["summary"]["games"],2)
        self.assertTrue(packet["vertex_eligible"])
        self.assertIsNone(packet["event"]["event_id"])
        self.assertEqual(len(packet["report"]["opponents"]),2)
        def backend_result(path,payload=None,**kwargs):
            if path=="/api/catalog":
                return CAT
            self.assertEqual(path,API_PATH)
            rows=[]
            for own_idx,opp_idx in payload["pairs"]:
                cp=payload["opponents"][opp_idx]["cp"]
                rows.append(dict(own_slot=own_idx,opponent_index=opp_idx,candidate_count=5 if cp else 0,
                                 sampled_count=5 if cp else 0,status="computed" if cp else "uncomputed",
                                 reason=None if cp else "missing_cp",conditions=[
                    dict(own_shields=n,opponent_shields=n,above_500=5,equal_500=0,below_500=0)
                    for n in range(3)] if cp else []))
            return {"method":METHOD,"rows":rows}
        remote.backend._request.side_effect=backend_result
        builds=[dict(OWN[0],atk=1,**{"def":12},hp=15,level=45.5),*([None]*5)]
        code,evidence=self._post(dict(request,operation=OPERATION,digest=packet["digest"],
                                      own_builds=builds,ruleset="cp1500-lv50"))
        self.assertEqual(code,200,evidence)
        self.assertTrue(evidence["sendable"])
        run=dict(request,operation=RUN_RECORDS,consent=True,digest=packet["digest"],request_id="2"*32,
                 cp_evidence_token=evidence["token"],own_builds=builds,ruleset="cp1500-lv50")
        self.assertEqual(self._post(run,Authorization="")[0],401)
        self.assertEqual(self._post(run,Origin="https://foreign.example")[0],403)
        self.assertEqual(self._post(dict(run,consent=False))[0],400)
        self.assertEqual(self._post(dict(run,event_id=EVENT))[0],400)
        self.assertEqual(self._post(dict(run,report=evidence["copy_report"]))[0],400)
        shifted=[unassigned[0],other]
        self.assertEqual(self._post(dict(run,refs=shifted))[0],409)
        current=self._post(dict(request,refs=shifted))[1]
        self.assertEqual(self._post(dict(run,refs=shifted,digest=current["digest"]))[0],409)
        stranger=server_actor(verified_subject="another-owner",authorized_admin_subject="another-owner")
        registry=TournamentRegistry(Path(self.storage),lambda:CAT)
        with self.assertRaises(Denied) as exc:
            registry.request(stranger,request)
        self.assertEqual(exc.exception.status,404)
        self.vertex.assert_not_called()
        expected=dict(observations=["M001","M002"],calculation_facts=["C004"],
                      hypotheses=[
                        dict(kind="lead_pressure",evidence=["M001","C004"],counterexamples=["M002"],confidence="limited"),
                        dict(kind="shield_draw",evidence=["M001","M002"],counterexamples=[],confidence="limited")])
        self.fixture.proposals=[dict(usage=self.fixture.usage(),calls=[],analysis=expected)]
        code,result=self._post(run)
        self.assertEqual((code,result.get("status"),result.get("history_saved")),(200,"complete",True),result)
        outbound=self.fixture.queries[0]["report"]
        self.assertEqual(outbound,evidence["copy_report"])
        ranked=result["priority_cards"]
        self.assertEqual([card["match_id"] for card in ranked],["M001"])
        self.assertEqual(ranked[0]["issues"],["lead_pressure","shield_draw"])
        self.assertIn(ranked[0]["opponent"],NAMES)
        self.assertNotIn("priority_cards",outbound)
        self.assertNotIn(ranked[0]["opponent"],json.dumps(outbound))
        exported=json.dumps(outbound)
        for private in [EVENT,"1499","45.5",*NAMES,*unassigned,other]:
            self.assertNotIn(private,exported)
        self.assertEqual(self._post(dict(run,request_id="3"*32))[1]["error"],"duplicate_request")
        self.assertEqual(len(self.fixture.queries),1)
        rows=self._post(dict(operation="list-history",page=0))[1]["entries"]
        self.assertEqual(len(rows),1)
        self.assertNotIn("event_id",rows[0])
        self.assertIs(rows[0]["record_selection"],True)
        row=self._post(dict(operation="read-history",id=rows[0]["id"]))[1]
        self.assertIs(row["record_selection"],True)
        self.assertEqual(row["analysis_record"]["analysis"],expected)
        self.assertEqual(row["analysis_record"]["event_report"],outbound)
        self.assertEqual(row["analysis_record"]["priority_cards"],ranked)
        self.assertEqual(self._post(dict(operation="list-records"))[1]["records"],data["records"])

    def test_event_opponent_scope_and_stale_new_evidence(self):
        oid=self.rosters[-1]["opponent_id"]
        code,a=self._post(dict(self.menu,opponent_id=oid))
        self.assertEqual(code,200,a)
        self.assertEqual((len(a["groups"]),a["groups"][0]["opponent_id"],a["summary"]["games"]),(1,oid,2))
        self.assertEqual(self._post(dict(self.menu,opponent_id="0"*32))[0],404)
        stranger=server_actor(verified_subject="another-owner",authorized_admin_subject="another-owner")
        from pvpoke_tournament_event_analysis import prepare
        with self.assertRaises(Denied) as exc:
            prepare(TournamentRegistry(Path(self.storage),lambda:CAT),stranger,event_id=EVENT,own=OWN)
        self.assertEqual(exc.exception.status,404)
        code,all_before=self._post(self.menu)
        self.assertEqual(code,200)
        another_game=dict(operation="import-games",csv=self.games.splitlines()[0]+"\n"+
                          f"{NAMES[-1]},{self.rosters[-1]['roster_id']},{EVENT},6,3,?,?,?,draw,azumarill,skarmory,lanturn",preview=False)
        code,stored=self._post(another_game);self.assertEqual(code,200,stored)
        stale=dict(self.menu,operation=RUN,digest=all_before["digest"],consent=True,request_id="8"*32)
        self.assertEqual(self._post(stale)[0],409)
        self.vertex.assert_not_called()

    def test_existing_budget_rejection_leaves_manual_available(self):
        policy=deepcopy(self.policy)
        policy["caps"]=[1000,1000,1000,1000]
        code,a=self._post(self.menu);self.assertEqual(code,200)
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERIFIED_POLICY":json.dumps(policy)}):
            code,res=self._post(dict(self.menu,operation=RUN,digest=a["digest"],consent=True,request_id="7"*32))
        self.assertEqual((code,res.get("status"),res.get("reason")),(200,"partial","budget_limit"),res)
        self.vertex.assert_not_called()
        self.assertEqual(self._post(self.menu)[1]["report"],a["report"])

    def test_no_event_budget_limit_preserves_manual_copy_without_vertex(self):
        status,created=self._post(dict(operation="save-game",roster_id=self.rosters[0]["roster_id"],
                                       lead=0,bench=[1,2],outcome="win"))
        self.assertEqual(status,200,created)
        records=self._post(dict(operation="list-records"))[1]["records"]
        refs=[r["ref"] for r in records if r["event_id"] is None]
        request=dict(operation="prepare-record-analysis",refs=refs,own=OWN)
        code,packet=self._post(request)
        self.assertEqual(code,200,packet)
        policy=deepcopy(self.policy)
        policy["caps"]=[1000]*4
        run=dict(request,operation=RUN_RECORDS,request_id="f"*32,digest=packet["digest"],consent=True)
        with patch.dict(os.environ,{"PVP_TOURNAMENT_AI_VERIFIED_POLICY":json.dumps(policy)}):
            code,res=self._post(run)
        self.assertEqual((code,res.get("status"),res.get("reason")),(200,"partial","budget_limit"),res)
        self.vertex.assert_not_called()
        self.assertEqual(self._post(request)[1]["report"],packet["report"])
        self.assertEqual(self._post(dict(operation="list-history",page=0))[1]["entries"],[])

    def test_large_complete_manual_snapshot_refuses_paid_instead_of_sampling(self):
        header=self.games.splitlines()[0]
        for base in (10,30):
            csv=header+"\n"+"\n".join(
                f"{NAMES[0]},{self.rosters[0]['roster_id']},{EVENT},{s},{g},?,?,?,loss,azumarill,skarmory,lanturn"
                for s in range(base,base+20) for g in (1,2,3))
            code,res=self._post(dict(operation="import-games",csv=csv,preview=False))
            self.assertEqual((code,res["counts"]["valid"]),(200,60),res)
        code,a=self._post(self.menu)
        self.assertEqual(code,200,a)
        self.assertEqual(a["summary"]["games"],135)
        self.assertEqual(len(a["report"]["observations"]["matches"]),135)
        self.assertFalse(a["vertex_eligible"])
        code,denial=self._post(dict(self.menu,operation=RUN,digest=a["digest"],consent=True,request_id="6"*32))
        self.assertEqual((code,denial["error"],denial["manual_available"]),(422,"event_projection_unavailable",True),denial)
        self.vertex.assert_not_called()


for name in dir(validators.VertexAdminReviewTests):
    if name.startswith("test_") and name not in EventHTTP.__dict__:
        setattr(EventHTTP,name,None)
