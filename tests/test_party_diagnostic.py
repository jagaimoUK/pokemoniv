"""Completed strategic preview -> local, non-default comparison, no real simulations."""
from copy import deepcopy
from itertools import product
import json
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from pvpoke_party_backend import PartyBuilder
import pvpoke_party_core as core
import pvpoke_party_field as field
import pvpoke_party_diagnostic as diag


def fixture(*, two=False, future=False):
    cards = {k: dict(species=k, ivs=[1, 2, 3]) for k in "ABCDEFGabcdefg"}
    teams = [list("abcdef")] + ([list("abcdeg")] if two else [])
    enemy = list("ABCDEF")
    panel = list(map(list, core.role_orders(enemy)))
    base = "WLWDLL" + "W"*54
    other = "LWWLLL" + "W"*54
    def plan():
        def opt(trio, outcomes, policy="standard"):
            return dict(order=list(trio), outcomes=outcomes, policy=policy)
        # With B and A, a is the only defender. B+C is statically covered.
        cover = [dict(target=q, preview="p"+q,
                      all_ratings=[[650 if k=="a" or q not in "AB" else 420]*9 for k in "abcdef"])
                 for q in enemy]
        return dict(results=[opt("abc", base), opt("bde", other),
                    opt("abc", "WWLLLL"+"W"*54, "save_shield"),
                    opt("bde", "LWLLWL"+"W"*54, "save_shield")],
                    extra=opt("eaf" if not two else "eac", "WLLDLL"+"W"*54),
                    coverage=cover, practice=dict(index=1))
    def area(key, rev):
        return dict(id=key, revision=rev,
                    matches=[dict(foe=enemy, panel=panel, source="specified",
                                  plans=[plan() for _ in teams])])
    fields = [area("selected", None)]
    request = dict(group_weights={}, locked_slots=[1], mode="analyze")
    if future:
        refs = [dict(id=k, revision=i+1) for i,k in enumerate(("current","first","second"))]
        fields = [area(x["id"],x["revision"]) for x in refs]
        request.update(scenario_refs=refs, _resolved_scenarios=[
            dict(**x, rows=[dict(species=q,weight=0 if q==zero else 1,locked=True) for q in enemy])
            for x,zero in zip(refs,("A","B","C"),strict=True)])
    return (dict(kind="strategic_preview", labels=cards, teams=teams, fields=fields,
                 calculation_version="pinned", inventory="never-return"),request)


def selection(report, area=None, match=0):
    area = area or report["fields"][0]
    return dict(field=area["id"], revision=area["revision"], match=match,
                version=report["calculation_version"], foe=area["matches"][match]["foe"])


class ComparisonTests(TestCase):
    def setUp(self):
        self.report, self.request = fixture()
        self.match = self.report["fields"][0]["matches"][0]
        self.p = self.match["plans"][0]

    def review(self):
        return diag.prepare(self.report, self.request, run_key="run-private")

    def run_view(self, **kwargs):
        d = self.review()
        return d.compare(current=d.token, **kwargs)

    def test_same_positions_across_summary_detail_and_held_shields(self):
        r = self.run_view()
        self.assertEqual(r["focus_delta"],dict(common=60,improved=[1],worse=[0],draws_lost=[3],unresolved=0))
        self.assertEqual(r["coverage"]["own_unchecked"],57)
        self.assertEqual([q["key"] for q in r["choices"]],["base","other","reserve","base_hold","other_hold"])
        self.assertEqual(r["rows"][0]["other_wins"],["base_hold","reserve"])
        self.assertTrue(r["rows"][1]["rescued"])
        self.assertEqual(r["rows"][4]["remedy_from_base"],"both")
        self.assertEqual(r["rows"][5]["remedy_from_base"],"remaining")
        self.assertEqual(len(r["groups"]),35)
        self.assertEqual(sum(row["before"]["wins"] for row in r["by_lead"]),r["choices"][0]["focus"]["wins"])
        self.assertNotIn("never-return",json.dumps(r))
        self.assertNotIn("run-private",json.dumps(r))
        self.assertNotIn("ivs",json.dumps(r))

    def test_focus_enumerates_pair_trio_back_and_each_comparison(self):
        d = self.review()
        for members,back,expected in ((["A","B"],False,12), (["B","A"],True,4), (["A","B","C"],False,3)):
            r = d.compare(current=d.token,before="reserve",after="other_hold",members=members,both_in_back=back)
            self.assertEqual(len(r["rows"]),expected)
            for v in r["rows"]:
                self.assertEqual(self.match["panel"][v["index"]],v["opponent"])
                self.assertTrue(set(members)<=set(v["opponent"][int(back):]))
            self.assertEqual(r["focus_delta"]["common"],expected)
        for kwargs in (dict(members=["A","Z"]),dict(members=["A","A"]),
                       dict(members=["A","B","C"],both_in_back=True),
                       dict(after="base"),dict(before="best"),dict(plan=True)):
            with self.assertRaises(ValueError):
                d.compare(current=d.token,**kwargs)

    def test_exclusion_has_priority_and_does_not_rewrite_earlier_rows(self):
        self.request["group_weights"]={"A":0,"B":0.1}
        before=deepcopy((self.report,self.request))
        r = self.run_view(changes=[dict(members=["B","A"],weight=20)])
        self.assertEqual((r["coverage"]["active"],r["coverage"]["shown"]),(30,30))
        self.assertTrue(all("A" not in v["opponent"] for v in r["rows"]))
        self.assertEqual((r["choices"][0]["overall"]["total"],r["choices"][0]["all_rows"]["total"]),(30,60))
        self.assertEqual(r["overall_delta"]["worse"],[])
        self.assertEqual(before,(self.report,self.request))

    def test_ordinal_priority_uses_static_and_dynamic_independently(self):
        for row in self.p["results"]+[self.p["extra"]]:
            row["outcomes"]="L"*60
        info={tuple(g["members"]):g for g in self.run_view()["groups"]}
        self.assertEqual(info["A","B"]["attention"],"joint_and_losses")
        self.assertEqual(info["C","D"]["attention"],"losses_only")
        self.assertEqual(len(info["A","B"]["all_standard_lost"]),12)
        self.assertEqual(info["A","B"]["shared_shields"][0]["joint_only"],6)
        self.assertEqual(info["A","B"]["coverage"]["tested"],18)
        self.assertEqual(info["A","B"]["coverage"]["common_answers"],3)
        self.p["results"][1]["outcomes"]="W"*60
        self.assertEqual(self.run_view()["groups"][0]["attention"],"static_only")

    def test_unknown_clocks_and_missing_static_are_never_losses(self):
        self.p["results"][0]["outcomes"]="T?"+"L"*58
        self.p["results"][1]["outcomes"]="L"*60
        self.p["coverage"][1]["all_ratings"][0][0]=None
        self.p["extra"]["outcomes"]="?"*60
        r=self.run_view()
        self.assertFalse(r["static_complete"])
        self.assertEqual(r["coverage"]["own_unchecked"],58)
        self.assertEqual(r["coverage"]["opponent_complete"],0)
        self.assertEqual(r["overall_delta"]["unresolved"],2)
        self.assertEqual(r["choices"][0]["overall"]["losses"],58)
        self.assertEqual(r["choices"][0]["overall"]["timeouts"],1)
        self.assertIsNone(r["groups"][0]["lost_last_win"])
        self.assertEqual(r["groups"][0]["attention"],"incomplete")
        self.assertFalse(any(g["all_standard_lost"] for g in r["groups"]))
        self.assertFalse(any(v["remedy_from_base"]=="remaining" for v in r["rows"]))

    def test_last_win_requires_two_complete_lines(self):
        self.p["results"][0]["outcomes"]="W"+"L"*59
        self.p["results"][1]["outcomes"]="L"*60
        g=self.run_view()["groups"]
        self.assertEqual(sum(x["lost_last_win"] for x in g),4)
        self.p["results"][1]["outcomes"]="?"+"L"*59
        self.assertEqual(sum(x["lost_last_win"] is True for x in self.run_view()["groups"]),0)

    def test_last_win_in_back_can_disappear_even_when_the_pair_improves(self):
        panel = self.match["panel"]
        both = [i for i,v in enumerate(panel) if set(v[1:]) == set("AB")]
        self.p["results"][0]["outcomes"] = "".join("W" if i == both[0] else "L" for i in range(60))
        self.p["results"][1]["outcomes"] = "".join("L" if i in both else "W" for i in range(60))
        r = self.run_view(members=["A","B"], both_in_back=True)
        self.assertEqual(r["context"]["result_kind"],"calculation")
        self.assertEqual(r["context"]["static_basis"],"base")
        self.assertTrue(r["focus_review"]["lost_last_win"])
        self.assertEqual(r["focus_review"]["difference"]["worse"],both[:1])
        self.assertFalse(r["groups"][0]["lost_last_win"])
        self.assertEqual(r["groups"][0]["after"]["wins"],8)
        self.assertIsNone(self.run_view()["focus_review"])

    def test_malformed_group_inputs_are_rejected_even_outside_this_match(self):
        unrelated = dict(members=["Y","Z"],weight=4)
        for bad in ([{}],[None],[unrelated,unrelated],[dict(members=["A",{}])]):
            self.request["complement_groups"] = bad
            with self.assertRaises(ValueError):
                self.review()
        self.request["complement_groups"] = [unrelated,dict(members=["A","B"],weight=1,locked=True)]
        focus = self.run_view(members=["A","B"])["focus_review"]
        self.assertTrue(focus["locked"])
        self.assertIsNone(focus["static_suggestion"])
        self.assertEqual(focus["manual"],1)
        self.request["group_weights"] = []
        with self.assertRaises(ValueError):
            self.review()

    def test_reserve_can_be_missing_without_making_a_fifth_loss(self):
        del self.p["extra"]
        r=self.run_view()
        self.assertEqual(r["coverage"]["own_unchecked"],58)
        self.assertEqual(len(r["choices"]),4)
        self.assertEqual(r["rows"][5]["remedy_from_base"],"unknown")
        with self.assertRaises(ValueError):
            self.run_view(after="reserve")

    def test_three_visible_losses_keep_the_hidden_winning_choice_and_exact_index(self):
        self.p["results"][0]["outcomes"] = "L"*60
        self.p["results"][1]["outcomes"] = "L"*60
        self.p["results"][3]["outcomes"] = "L"*60
        r = self.run_view(before="base_hold",after="reserve")
        first, second = r["rows"][:2]
        self.assertEqual(first["unlisted_wins"],["reserve","base_hold"])
        self.assertTrue(first["displayed_lost"])
        self.assertEqual(second["unlisted_wins"],["base_hold"])
        self.assertEqual(second["index"],1)
        self.assertEqual(second["remedy_from_base"],"policy")
        self.assertFalse(r["rows"][3]["unlisted_wins"])
        self.assertEqual(r["rows"][3]["remedy_from_base"],"draw")

    def test_observations_differ_from_hypotheses_and_locked_groups_are_stable(self):
        self.request["complement_groups"]=[dict(members=["A","B"],weight=0,locked=True,registered=[1,4]),
                                            dict(members=["A","C"],weight=9,selected=[0,2])]
        before=deepcopy(self.request)
        r=self.run_view(members=["A","B"])
        self.assertEqual(r["rows"],[])
        self.assertIsNone(r["groups"][0]["selected"])
        self.assertEqual(r["groups"][1]["selected"],[0,2])
        self.assertIsNone(r["groups"][1]["registered"])
        self.assertEqual(r["coverage"]["active"],51)
        with self.assertRaises(ValueError):
            self.run_view(changes=[dict(members=["A","B"],weight=20)])
        self.assertEqual(before,self.request)

    def test_scenario_revision_owner_inputs_and_unchanged_snapshot(self):
        doc,req=fixture(future=True)
        saved=deepcopy((doc,req))
        for key,blocked in zip(("current","first","second"),"ABC",strict=True):
            d=diag.prepare(doc,req,run_key="job1",field_id=key)
            result=d.compare(current=d.token)
            self.assertEqual(result["context"]["hypothesis"],key!="current")
            self.assertTrue(all(blocked not in q["opponent"] for q in result["rows"]))
            with self.assertRaises(ValueError):
                d.compare(current=diag.context(doc,req,run_key="other-owner-job",field_id=key))
        self.assertEqual((doc,req),saved)
        req["scenario_refs"][0]["revision"]=42
        with self.assertRaises(ValueError):
            diag.prepare(doc,req,run_key="job1",field_id="first")

    def test_two_teams_no_new_simulation_or_matrix_lookup_on_repeat(self):
        doc,request=fixture(two=True)
        original=deepcopy(doc)
        with patch.object(field.dynamic,"_native",side_effect=AssertionError("battle")):
            d=diag.prepare({"workspace":doc},request,run_key="job")
            with patch.object(core,"lookup",side_effect=AssertionError("matrix")):
                r=d.compare(current=d.token,plan=1,changes=[dict(members=["B","A"],weight=20)])
                self.assertEqual(r["plan"],1)
                self.assertEqual(r["groups"][0]["manual"],20)
                self.assertIsNone(d.compare(current=d.token)["groups"][0]["manual"])
                self.assertEqual(d.compare(current=d.token)["temporary"],False)
        self.assertEqual(doc,original)

    def test_stale_panel_build_move_and_weight_are_rejected(self):
        self.report["labels"]["pA"] = dict(species="A",moves=["M1"])
        d=self.review()
        for action in (lambda q,a:q["labels"]["a"].update(moves=["M2"]),
                       lambda q,a:q["labels"]["pA"].update(moves=["M2"]),
                       lambda q,a:q["fields"][0]["matches"][0]["panel"].reverse(),
                       lambda q,a:q.update(calculation_version="new"),
                       lambda q,a:a["group_weights"].update(A=0)):
            q,a=deepcopy((self.report,self.request))
            action(q,a)
            with self.assertRaises(ValueError):
                d.compare(current=diag.context(q,a,run_key="run-private"))

    def test_generated_roster_in_current_environment_is_a_hypothesis(self):
        for source in ("meta","pressure"):
            self.match["source"]=source
            r=self.run_view()
            self.assertTrue(r["context"]["hypothesis"])
            self.assertFalse(r["context"]["environment_hypothesis"])
            self.assertEqual(r["context"]["opponent_basis"],"hypothesis")
            self.assertTrue(all(g["selected"] is g["registered"] is None for g in r["groups"]))
        self.match["source"]="specified"
        self.assertEqual(self.run_view()["context"]["opponent_basis"],"specified")

    def test_duplicate_panel_order_invalid_record_and_unrelated_edit_fail(self):
        for change in (lambda p:p["coverage"].pop(),
                       lambda p:p["coverage"][0]["all_ratings"][1].pop(),
                       lambda p:p["results"][2].update(policy="standard"),
                       lambda p:p["results"][3].update(order="ade"),
                       lambda p:p["extra"].update(order="acb"),
                       lambda p:p["results"][0].update(outcomes="X"*60)):
            q=deepcopy(self.report)
            change(q["fields"][0]["matches"][0]["plans"][0])
            with self.assertRaises(ValueError):
                diag.prepare(q,self.request,run_key="run")
        with self.assertRaises(ValueError):
            self.run_view(changes=[dict(members=["A","Z"],weight=10)])
        self.match["panel"][0]=self.match["panel"][1]
        with self.assertRaises(ValueError):
            self.review()

    def test_real_field_run_with_stubbed_worker_and_both_opt_in_paths(self):
        def card(k):
            return dict(id=k,species=k,roster_clause_id=k,charged1="c",charged2="")
        own,foe,meta=[[card(k) for k in keys] for keys in ("abcdef","ABCDEF","uvwxyz")]
        batches=[]
        def matrix(jid,left,right,*args,known,**kwargs):
            return {**known,**{(a["id"],b["id"],s):525 for a,b,s in product(left,right,core.ALL_SHIELDS)}},{}
        def outcome(trials,*args,**kwargs):
            batches.append(list(trials))
            return ({k:dict(status="completed",outcome=field.dynamic.WIN if k[1][0]=="A" else field.dynamic.LOSS)
                     for k in trials},0,len(trials),"stub","v")
        builder=SimpleNamespace(_cancel=False,_matrix=matrix,_normalize=lambda rows,*a:rows,
            _default_member_row=lambda name,*a:card(name),
            _labels_for=lambda cards:{c["id"]:dict(species=c["species"]) for c in cards})
        def produce(args):
            return field.run(builder,args,None,pool=own,locked=[],indices=[],meta=meta,
                weights=core.weight_rows(meta),enemy=foe,version="v",engine=SimpleNamespace(DATA=root),
                catalog={},species={p["species"]:{} for p in foe},cpms={},work=root,inventory=None)
        args=dict(mode="analyze",group_weights={"F":0})
        with (TemporaryDirectory() as tmp,
              patch.object(field.dynamic.battle,"enabled",return_value=True),
              patch.object(field.dynamic,"_supported",return_value=True),
              patch.object(field.dynamic,"_native",outcome),
              patch.object(field,"calculation_version",return_value="v"),
              patch("pvpoke_party_pair_build.propose",return_value=[])):
            root=Path(tmp)
            (root/"gamemaster.json").write_text('{"moves":[]}')
            with patch.object(field,"_complements",side_effect=AssertionError("non-default only")):
                normal=produce(args)
            explicit=produce(dict(args,complement_groups=[]))
        self.assertEqual(len(batches),2)
        self.assertEqual(batches[0],batches[1])
        before=deepcopy(normal)
        self.assertNotIn("complements",normal["fields"][0]["matches"][0]["plans"][0])
        a=diag.prepare(normal,args,run_key="r")
        b=diag.prepare(json.loads(json.dumps(explicit)),dict(args,complement_groups=[]),run_key="r")
        self.assertEqual(a.compare(current=a.token),b.compare(current=b.token))
        self.assertEqual(a.compare(current=a.token)["coverage"]["active"],30)
        self.assertEqual(normal,before)
        explicit["fields"][0]["matches"][0]["plans"][0]["complements"]["weights"][0]=100
        with self.assertRaises(ValueError):
            diag.prepare(explicit,dict(args,complement_groups=[]),run_key="r")

    def test_visual_projection_preserves_policy_lines_and_observation_sources(self):
        report, request = fixture()
        request["complement_groups"] = [dict(members=["B","A"], registered=[12,110],
                                              selected=[2,5], weight=4, locked=True)]
        original = deepcopy((report, request))
        view = diag.projection(dict(workspace=report), request, run_key="source",
                               selection=selection(report))
        self.assertEqual((report, request), original)
        self.assertEqual(view["unchecked"], 57)
        self.assertEqual(view["active"], list(range(60)))
        self.assertEqual(len(view["pairs"]), 15)
        selected = next(p for p in view["pairs"] if p["members"] == ["A","B"])
        self.assertEqual((selected["registered"], selected["selected"]), ([12,110],[2,5]))
        self.assertEqual((selected["locked"],selected["manual"]), (True,4))
        self.assertTrue(all(p["registered"] is None for p in view["pairs"] if p!=selected))

    def test_visual_projection_isolated_by_environment_and_exclusion(self):
        report, request = fixture(future=True, two=True)
        baseline = deepcopy((report,request))
        for area, excluded in zip(report["fields"], "ABC", strict=True):
            panel = area["matches"][0]
            view = diag.projection(report, request, run_key="scope", selection=selection(report, area))
            self.assertEqual(view["hypothetical"],area["id"]!="current")
            self.assertEqual(view["active"],[i for i,t in enumerate(panel["panel"]) if excluded not in t])
            self.assertEqual(len(view["active"]),30)
        self.assertEqual((report,request),baseline)

    def test_visual_projection_rejects_bad_cells_per_match(self):
        report, request = fixture()
        matches=report["fields"][0]["matches"]
        matches.append(deepcopy(matches[0]))
        matches[0]["plans"][0]["results"][0]["outcomes"]="W"
        with self.assertRaises(ValueError):
            diag.projection(report, request, run_key="two", selection=selection(report))
        view = diag.projection(report, request, run_key="two", selection=selection(report, match=1))
        self.assertEqual(len(view["active"]), 60)

    def test_worker_defers_comparison_and_keeps_saved_report_unchanged(self):
        report, request = fixture(future=True)
        area = report["fields"][0]
        area["matches"].append(deepcopy(area["matches"][0]))
        area["matches"][0]["plans"][0]["coverage"] = []
        request["_resolved_scenarios"][0]["source"] = "omit-scenario-note"
        target = selection(report, match=1)
        owner, job = "oauth:" + "a"*64, "my-job"
        with TemporaryDirectory() as tmp, patch.object(field, "_complements", wraps=field._complements) as run:
            work = Path(tmp)
            builder = PartyBuilder(work)
            builder._active, builder._active_run_owner = job, owner
            builder._record(job, "queued", {})
            with self.assertRaises(ValueError):
                builder.compare_selection(job, target, run_owner=owner)
            with patch.object(builder, "_compute", return_value=dict(workspace=deepcopy(report))):
                builder._worker(job, request, None, None, None, None, work, threading.RLock())

            def stored():
                with builder._db() as db:
                    return db.execute("SELECT details FROM runs WHERE id=?", (job,)).fetchone()[0]

            original = stored()
            self.assertNotIn("omit-scenario-note", original)
            saved = builder.run_status(job, run_owner=owner)
            self.assertEqual(saved["status"], "done")
            self.assertEqual(saved["result"]["workspace"], report)
            self.assertEqual(set(saved["result"]), {"workspace", "elapsed_seconds"})
            run.assert_not_called()
            for identity in (None, "instance", "oauth:" + "b"*64):
                with self.assertRaises(ValueError):
                    builder.compare_selection(job, target, run_owner=identity)
            with self.assertRaises(ValueError):
                builder.compare_selection("other-job", target, run_owner=owner)
            for bad in (None, {}, dict(target, field="first"), dict(target, revision=True),
                        dict(target, revision=2), dict(target, match=True), dict(target, match=2),
                        dict(target, version="old"), dict(target, foe=list("FEDCBA")),
                        dict(target, results=[])):
                with self.assertRaises(ValueError):
                    builder.compare_selection(job, bad, run_owner=owner)
            run.assert_not_called()
            request["_resolved_scenarios"][0]["rows"][0]["weight"] = 1
            response = builder.compare_selection(job, target, run_owner=owner)
            run.assert_called_once()
            self.assertEqual(response["selection"], target)
            self.assertEqual(len(response["comparison"]["pairs"]), 15)
            self.assertEqual(len(response["comparison"]["active"]), 30)
            self.assertEqual(stored(), original)
            self.assertNotIn("_comparison", saved)
            reopened = PartyBuilder(work).compare_selection(job, target, run_owner=owner)
            self.assertEqual(response, reopened)
            self.assertEqual(run.call_count, 2)


class RoleLossTests(TestCase):
    def test_pair_gain_hides_last_lead_win_without_changing_the_pick(self):
        report, request = fixture()
        match = report["fields"][0]["matches"][0]
        plan = match["plans"][0]
        del plan["extra"]
        def winner(row, alt):
            lead = row[0]
            if {"A", "B"} <= set(row):
                third, = set(row) - {"A", "B"}
                if lead == "B":
                    return not alt and third == "C"
                return third in ("CDE" if alt else "CD")
            return alt or lead != "B" or set(row) != set("BCD")
        for i, result in enumerate(plan["results"][:2]):
            result["outcomes"] = "".join("W" if winner(t, i) else "L" for t in match["panel"])
        original = deepcopy(report)
        review = diag.prepare(report, request, run_key="role")
        data = review.compare(current=review.token, members=["B","A"])
        self.assertEqual([r["overall"]["wins"] for r in data["choices"][:2]], [52, 54])
        self.assertEqual([r["focus"]["wins"] for r in data["choices"][:2]], [5, 6])
        pair = data["groups"][0]
        self.assertFalse(pair["lost_last_win"])
        self.assertEqual([(r["lead"], r["before"]["wins"], r["after"]["wins"], r["lost_last_win"])
                          for r in pair["roles"]], [("A",2,3,False), ("B",1,0,True), (None,2,3,False)])
        i, = pair["roles"][1]["difference"]["worse"]
        self.assertEqual(match["panel"][i][0], "B")
        self.assertEqual(report, original)
        for code in ("T", "?"):
            line = plan["results"][1]["outcomes"]
            plan["results"][1]["outcomes"] = line[:i]+code+line[i+1:]
            d = diag.prepare(report, request, run_key="pending")
            part = d.compare(current=d.token)["groups"][0]["roles"][1]
            self.assertIsNone(part["lost_last_win"])
            self.assertEqual((part["difference"]["common"], part["difference"]["worse"]), (3, []))

    def test_reweight_exclusion_and_roster_comparison_use_the_same_panel(self):
        report, request = fixture(two=True)
        request["complement_groups"] = [dict(members=["A","B"], weight=2, locked=True)]
        d = diag.prepare(report, request, run_key="two")
        with self.assertRaises(ValueError):
            d.compare(current=d.token, changes=[dict(members=["A","B"], weight=0)])
        updated = d.compare(current=d.token, plan=1, changes=[dict(members=["A","C"],weight=0)])
        g = updated["groups"][0]
        self.assertEqual([r["raw"] for r in g["roster_roles"]], [r["raw"] for r in g["roles"]])
        request["group_weights"] = {"B":0}
        item = diag.projection(report, request, run_key="two", selection=selection(report))["pairs"][0]
        self.assertTrue(item["locked"])
        self.assertEqual([(len(r["raw"]),len(r["active"])) for r in item["roles"]], [(4,0)]*3)

    def test_shared_shields_count_distinct_assignments_only(self):
        scores = [
            [[524,309,174,671,568,424,818,568,424],[372,116,116,892,375,195,892,857,271]],
            [[704,527,400,823,646,460,823,765,605],[588,366,168,731,534,391,874,676,413]],
            [[778,680,668,850,752,740,923,824,812],[627,336,119,778,385,312,930,593,353]],
            [[325,198,79,547,369,250,705,503,380],[698,364,86,945,664,399,945,910,630]]]
        names = {i:str(i) for i in range(4)}
        matrix = {(p,q,s):v for p,pair in enumerate(scores) for q,values in enumerate(pair)
                  for s,v in zip(core.ALL_SHIELDS, values, strict=True)}
        def assignments(k):
            return dict(zip(diag.groups.TWO_ALLOCATIONS,
                            diag._assignments((0,1,k),(0,1),matrix,names), strict=True))
        a,b = assignments(2),assignments(3)
        self.assertEqual([sum(bool(x) for x in r.values()) for r in (a,b)], [5,6])
        self.assertEqual([len(r[0,2]) for r in (a,b)], [0,2])
        self.assertEqual([len(r[2,0]) for r in (a,b)], [3,1])
        self.assertEqual(a[2,0][0], ["2","1",0,0])
        self.assertEqual(b[2,0], [["1","3",2,0]])
        del matrix[0,0,(2,2)]
        self.assertIsNone(assignments(2)[2,0])
        self.assertEqual(assignments(2)[0,2], [])
