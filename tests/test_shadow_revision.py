from role_case import complete, setUpModule, comparison_data
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pvpoke_24_workflow as workflow
from pvpoke_party_backend import PartyBuilder
from pvpoke_team_battle import prepare_roster


class EntryChecks(unittest.TestCase):
    def test_auto_mode_clears_old_override(self):
        fake=dict(species="test",fast="x",charged1="y",charged2="z",level_override=40)
        with patch.object(workflow.iv_modes,"select_opponent_ivs",return_value=(5,14,13,None)), \
             patch.object(workflow.engine,"optimize",return_value=[dict(level=44,cp=1485)]):
            rows,*_=workflow.generate_rows([fake],{"test":{}},[],full_modes=("default",))
            self.assertIsNone(rows[0]["level_override"])
            self.assertEqual(fake["level_override"],40)

    def test_round_trip(self):
        import pvpoke_batch_v2 as engine
        rows=json.loads(Path("tests/fixtures/strategy_rows.json").read_text())
        members=[{k:r[k] for k in engine.HEADER[:4]} for r in rows]
        with TemporaryDirectory() as root, comparison_data(engine, Path(root)) as (_,cpms,species):
            catalog={s:dict(fastMoves=p["fastMoves"],chargedMoves=engine.charged_move_pool(p))
                     for s,p in species.items()}
            args=dict(catalog=catalog,species=species,cpms=cpms,engine=engine)
            db=PartyBuilder(Path(root))
            for fields in ({},{"level_override":15},{"atk":0,"def":15,"hp":15},
                           {"atk":0,"def":15,"hp":15,"level_override":15}):
                group=[dict(members[0],**fields),*members[1:]]
                before=prepare_roster(group,**args,level_policy="preset")
                saved=db.save_party(dict(name="test",members=group))
                restored=PartyBuilder(Path(root)).get_party(saved["id"])["members"]
                self.assertEqual(group,restored)
                self.assertEqual(before,prepare_roster(restored,**args,level_policy="preset"))
                if "level_override" in fields:
                    self.assertEqual(before[0]["level"],15)
                elif "atk" in fields:
                    self.assertEqual(before[0]["level"],28.5)
            for lv in (51,50,1.25):
                with self.assertRaises(ValueError):
                    prepare_roster([dict(members[0],level_override=lv),*members[1:]],
                                   **args,level_policy="preset")

    def test_web_no_comparison_flag(self):
        from test_team_battle_http import TeamBattleHTTPTests
        server=TeamBattleHTTPTests()
        self.addCleanup(server.doCleanups)
        server.setUp()
        for extra in [dict(compareRules=True),dict(ruleset_id="cp1500-lv50-go2026-270-v1")]:
            code,_=server.request("start",{"party_id":server.party["id"],**extra})
            self.assertEqual(code,400)


class ShadowChecks(unittest.TestCase):
    def test_joint_before_budget(self):
        from pvpoke_role_shadow import requirements,screen
        for names,expected,status in [("ABCD","C","met"),("ABD","D","unknown"),("AB",None,"missed")]:
            scores={k:100-ord(k) for k in names}
            groups=[{k:dict(required=True,status="met" if k in passing else
                            "unknown" if k=="D" else "missed") for k in names}
                    for passing in ["ACD","BC"]]
            groups=list(map(complete,groups))
            summary=requirements(scores,groups)
            self.assertEqual(summary["status"],status)
            self.assertEqual(summary["by_candidate"]["A"],"missed")
            self.assertEqual(summary["by_candidate"]["B"],"missed")
            if expected:
                for budget in [1,2]:
                    self.assertIn(expected,screen(scores,groups,budget,31)["selected"])
        for s in ("unknown","missed"):
            g={k:dict(required=True,status=s) for k in scores}
            complete(g)
            self.assertEqual(requirements(scores,[g])["status"],s)
        g["A"]["min_hp"]=10
        with self.assertRaises(ValueError):
            screen(scores,[g],1,31)["selected"]

    def test_wins_only_and_normalized_resources(self):
        from pvpoke_role_shadow import screen
        scores=dict(a=9,b=8,c=7,d=6)
        group={k:dict(required=True,status=status,terminal=dict(hp=hp,max_hp=100,
                    energy_points=energy,shields=shields)) for k,status,hp,energy,shields in [
                    ("a","met",100,0,0),("b","met",90,0,0),("c","missed",0,100,2),("d","met",100,0,1)]}
        complete(group)
        self.assertEqual(screen(scores,[group],3,1)["selected"]["d"],"resource")
        del group["d"]["terminal"]["shields"]
        self.assertEqual(screen(scores,[group],3,1)["selected"]["b"],"resource")

    def test_monotone_uncertainty(self):
        from pvpoke_role_shadow import paired
        win=dict(score=1,rng="a",context="a")
        loss=dict(score=-1,rng="b",context="a")
        missing=dict(score=None,context="a")
        for a,b in [(win,loss),(win,missing),(missing,loss),(missing,missing)]:
            self.assertEqual(paired([a],[b])["win_delta"],[-1,1])
        self.assertEqual(paired([win],[missing])["marginal_delta"],[0,1])

    def test_axes_and_previews(self):
        from pvpoke_role_shadow import trial, Trials, paired
        from test_battle_service import ROWS,FIXTURES
        cards=[dict(r,id=str(i),roster_clause_id=r["species"]) for i,r in enumerate(ROWS)]
        def make(x,**kwargs):
            return trial([x,*cards[1:3]],cards[3:],policy="practice",**kwargs)
        base=cards[0]
        preview=[r["species"] for r in cards]
        args=[make(base),make(dict(base,level=15,cp=777)),make(dict(base,cp=1498)),
              make(base,previews=(preview,preview))]
        with Trials(FIXTURES/"strategy_gamemaster.json") as w:
            results=w.run(args,contrast=base["species"])
            self.assertEqual(results[2]["kind"],"trial_error")  # CP mismatch rejected natively
            self.assertTrue(all(results[i]["cached"] is False for i in (0,1,3)))
            for row in results[1:]:
                with self.assertRaises(ValueError):
                    paired(results[:1],[row])
            self.assertEqual(results[0]["clock"],270000)
            self.assertTrue(w.run([args[3]])[0]["cached"])

    def test_interrupt_and_crash_leave_prefix(self):
        from pvpoke_role_shadow import trial, Trials
        from test_battle_service import ROWS,FIXTURES
        import os,signal
        cards=[dict(r,id=str(i),roster_clause_id=r["species"]) for i,r in enumerate(ROWS)]
        spec=trial(cards[:3],cards[3:])
        for stop,kind in [(signal.SIGSTOP,"cancelled"),(signal.SIGKILL,"worker_error")]:
            with Trials(FIXTURES/"strategy_gamemaster.json") as w:
                calls=0
                def boundary():
                    nonlocal calls
                    calls+=1
                    if calls==2:
                        os.kill(w.worker.pid,stop)
                    return False
                result=w.run([spec]*33,boundary,interrupt=lambda:calls==2 and stop==signal.SIGSTOP)
                self.assertTrue(all(v["score"] is not None for v in result[:32]))
                self.assertEqual(result[32]["kind"],kind)

    def test_crossed_selection_controls(self):
        from pvpoke_role_shadow import Trials,reselect,selection_digest,selection_matrix
        from pvpoke_party_core import ALL_SHIELDS
        from test_battle_service import ROWS,FIXTURES
        a,*allies=[dict(r,id="p"+str(i),roster_clause_id=r["species"]) for i,r in enumerate(ROWS)]
        b=dict(a,id="variant",atk=15,hp=0,cp=1492,**{"def":0})
        public=[a,*allies]
        # Deliberately force selection changes with a synthetic static matrix.
        # Evaluate actual prepared teams through the practice CPU afterwards.
        def matrix(sa,sb):
            return {(p["id"],q["id"],shield):score
                    for p,score in zip([a,b,*allies],[sa,sb,800,700,600,500,400])
                    for q in public for shield in ALL_SHIELDS}
        m=matrix(900,300)
        digest=selection_digest([a,b,*allies],public,m)
        m["unrelated","unrelated",(2,2)]=100
        self.assertEqual(digest,selection_digest([a,b,*allies],public,m))
        m[b["id"],a["id"],(2,1)]=100
        self.assertNotEqual(digest,selection_digest([a,b,*allies],public,m))
        with Trials(FIXTURES/"strategy_gamemaster.json") as w:
            for sa,sb,status in [(900,300,"A_only"),(300,900,"B_only"),(300,200,"unobserved"),(900,950,"both")]:
                frozen,_=selection_matrix(w,[a,b,*allies],public,fixture=matrix(sa,sb))
                result=reselect(w,[a,b],allies,public,frozen,[(3,4,5),(2,0,3)],seed=73)
                if status=="A_only":
                    # Known positive control, discovered at order 42/120.
                    cells=result["conditions"]
                    self.assertEqual([cells[k][1]["score"] for k in ("AA","AB","BA","BB")],
                                     [-1,-1,1,-1])
                    self.assertEqual(len({cells[k][1]["rng"] for k in cells}),1)
                    from pvpoke_role_shadow import paired
                    for left,right in (("BA","AA"),("BA","BB")):
                        delta=paired([cells[left][1]],[cells[right][1]])
                        self.assertEqual(delta["win_delta"],[1,1])
                        self.assertEqual(delta["marginal_delta"],[1,1])
                    for field in ("rules","game_data","engine","rollout"):
                        stale=dict(frozen,source={**frozen["source"],field:"wrong"})
                        with self.assertRaisesRegex(ValueError,"matrix context"):
                            reselect(w,[a,b],allies,public,stale,[(2,0,3)],seed=73)
                self.assertEqual(result["selection_presence"],status)
                # Keep all four presence checks, independent of RNG pairing across plans.
                missing={"A_only":3,"B_only":5,"unobserved":0,"both":2}[status]
                self.assertEqual(sum(c["counts"].get("unmatched_rng",0)
                                     for c in result["contrasts"].values()),missing)
                self.assertEqual(result["status"],"partial" if missing else "complete")
                self.assertEqual(result["contribution"],"partial" if missing else status)
                self.assertEqual(set(result["conditions"]),{"AA","AB","BA","BB"})
                for rs in result["conditions"].values():
                    self.assertIn(rs[0]["kind"],("ko","draw","clock_unresolved"))
                for idx,observed in enumerate(result["observed"]):
                    if not observed:
                        key="build_at_"+"AB"[idx]
                        self.assertEqual(result["contrasts"][key]["win_delta"],[0,0])
            with self.assertRaises(ValueError):
                reselect(w,[a,dict(b,id=a["id"])],allies,public,m,[(3,4,5)],seed=73)

    def test_denominators_all_subsets(self):
        from role_shadow_audit import compare_subsets,LABELS
        # One single winner, one missing battle without a winner, one known
        # winner with a missing alternative. Do not hide the latter by subset.
        data=[{k:dict(score=s,rng="x") for k,s in zip(LABELS,z)} for z in
              [[1,0,0,0,0,0],[None,0,0,0,0,0],[None,1,0,0,0,0]]]
        r=compare_subsets(data,{"C":"required","D":"resource","E":"resource","F":"audit"},"ABCD")
        self.assertEqual((r["full"]["n"],r["full"]["wins"],r["complete"]["n"]),(3,2,1))
        self.assertEqual(len(r["full"]["missed"]),15)
        self.assertEqual(r["full"]["unknown_opportunities"],1)
        self.assertEqual(r["full"]["indeterminate"]["ACDE"],1)
        self.assertEqual(r["full"]["missed"]["CDEF"],2)
        self.assertEqual(r["complete"]["audit_expected"],2/3)

    def test_unknown_and_known_failure(self):
        from pvpoke_role_shadow import screen,requirements
        scores=dict(a=10,b=9)
        roles=[{k:dict(status="met" if k==key else "missed",required=True)
                for k in scores} for key in scores]
        roles=list(map(complete,roles))
        self.assertEqual(requirements(scores,roles)["status"],"missed")
        self.assertEqual(screen(scores,roles,1,1)["selected"],{"a":"diagnostic"})
        roles[0]["a"].update(status="unknown")
        roles[1]["a"].update(status="partial")
        self.assertEqual(requirements(scores,roles)["by_candidate"]["a"],"partial")
