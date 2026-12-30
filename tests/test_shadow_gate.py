"""R1/R2/R4/R5/R7/R8. No live account, saved game or external data required."""
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import os
import shutil
import signal

import pvpoke_role_shadow as model
from pvpoke_battle_service import BattleService
from pvpoke_direct_backend import DirectMatrixClient
from role_case import complete
from test_battle_service import FIXTURES,ROWS

MASTER=FIXTURES/"strategy_gamemaster.json"
CARDS=[dict(r,id="p"+str(i),roster_clause_id=r["species"]) for i,r in enumerate(ROWS)]
SAMPLE=model.trial(CARDS[:3],CARDS[3:])


class RoleGate(TestCase):
    def test_unresolved_before_rank_sampling_and_diagnostics(self):
        scores={k:6-i for i,k in enumerate("ABCDEF")}
        groups=[complete({k:dict(required=True,status="met" if k in yes else
                         "unknown" if k in maybe else "missed") for k in scores})
                for yes,maybe in [("AD","E"),("BE","D")]]
        for n in range(1,6):
            for seed in range(1000):
                r=model.screen(scores,groups,n,seed)
                self.assertEqual(r["status"],"unknown")
                self.assertEqual(list(r["selected"])[:2],list("DE"[:n]))
                self.assertEqual(r["omitted_unknown"],list("DE"[n:]))
                self.assertEqual(r["omitted_count"],int(n==1))
        for g in groups:
            for v in g.values():
                v["status"]="unknown"
        r=model.screen(scores,groups,2,7)
        self.assertEqual((r["status"],r["audit"],r["omitted_count"]),("unknown","no_slot",4))
        for g in groups:
            g["F"].update(status="met",terminal={"hp":1,"shields":0,"energy_points":10})
        r=model.screen(scores,groups,1,7)
        self.assertEqual((r["selected"],r["audit"]),({"F":"required"},"no_slot"))
        r=model.screen(scores,groups,4,7)
        self.assertEqual(r["missing_resources"],["F"])
        self.assertIn("rank_fallback",r["selected"].values())

    def test_no_sampling_expectation_without_an_audit_slot(self):
        from role_shadow_audit import compare_subsets
        report=compare_subsets([],{k:"needs_evidence" for k in "ABCD"},"ABCD")
        self.assertEqual(report["audit_options"],[])
        self.assertIsNone(report["full"]["audit_expected"])

    def test_real_generation_and_missing_or_different_provenance(self):
        with TemporaryDirectory() as root,closing(DirectMatrixClient(
                gamemaster=MASTER,log_dir=Path(root))) as client:
            service=BattleService(client)
            variants=[ROWS[0],dict(ROWS[0],atk=15,hp=0,cp=1492,**{"def":0})]
            roles={k:model.role(service,v,ROWS[3],max_spend=1) for k,v in zip("AB",variants)}
            self.assertEqual([r["status"] for r in roles.values()],["missed","met"])
            with patch.object(service,"simulate",return_value=dict(status="complete")):
                with self.assertRaises(ValueError):
                    model.role(service,variants[0],ROWS[3],max_spend=1)
            scores={"A":2,"B":1}
            self.assertEqual(model.screen(scores,[roles],1,1)["selected"],{"B":"required"})
            self.assertEqual(roles["A"]["source"]["versions"],service.versions)
            for path in [("inputs",),("min_hp",),("min_energy",),("max_spend",),
                         ("source",),("source","rules"),("source","policies"),
                         ("source","versions","engine"),("source","versions","game_data"),
                         ("source","calculation_version")]+[
                         ("inputs",i,"initial",k) for i in (0,1)
                         for k in ("hp","energy","stages","shields")]:
                broken=deepcopy(roles)
                for row in broken.values():
                    for part in path[:-1]:
                        row=row[part]
                    del row[path[-1]]
                with self.subTest(path=path),self.assertRaises(ValueError):
                    model.requirements(scores,[broken])
            for i in (0,1):
                different=deepcopy(roles)
                different["A"]["inputs"][i]["initial"]["shields"]=2
                with self.assertRaises(ValueError):
                    model.requirements(scores,[different])
            for key in ("game_data","engine"):
                other=deepcopy(roles)
                src=other["B"]["source"]
                src["versions"][key]="d"*64
                src["calculation_version"]=model._json_hash([src["versions"][k] for k in ("engine","game_data")])
                with self.assertRaisesRegex(ValueError,"mixed role provenance"):
                    model.requirements(scores,[other])
            for field,k,value in [("policies","bait",[False,True]),("rules","cp_cap",2500)]:
                other=deepcopy(roles)
                other["A"]["source"][field][k]=value
                with self.assertRaises(ValueError):
                    model.requirements(scores,[other])

    def test_missing_levels_and_rng(self):
        with self.assertRaises(ValueError):
            model._fixed_level(dict(level=None),dict(level=None))
        a,b=[dict(context="same",score=n,rng=str(n)) for n in (1,-1)]
        comparison=model.paired([a],[b])
        self.assertEqual((comparison["matched"],comparison["win_delta"],
                          comparison["marginal_delta"]),(0,[-1,1],[1,1]))


class WorkerGate(TestCase):
    def prefix(self,runner,rows,reason):
        self.assertEqual(len(rows),33)
        self.assertTrue(all(r["kind"]=="ko" for r in rows[:32]))
        self.assertEqual(rows[-1],dict(kind=reason,score=None))
        self.assertIsNotNone(runner.worker.poll())
        self.assertEqual(model.paired(rows,rows)["status"],"aborted")
        self.assertIsNone(model.paired(rows,rows)["win_delta"])

    def test_master_drift_before_and_after_response(self):
        for before in (True,False):
            with TemporaryDirectory() as root:
                p=Path(root)/"gm.json"
                shutil.copyfile(MASTER,p)
                with model.Trials(p) as w:
                    exchange=w._exchange
                    count=0
                    def drift(payload):
                        nonlocal count
                        count+=1
                        if before and count==2:
                            p.write_bytes(p.read_bytes()+b" ")
                        response=exchange(payload)
                        if before and count==2:
                            self.assertEqual(response,{"fatal":"context_error"})
                        if not before and count==2:
                            p.write_bytes(p.read_bytes()+b" ")
                        return response
                    with patch.object(w,"_exchange",side_effect=drift):
                        self.prefix(w,w.run([SAMPLE]*33),"context_error")

    def test_malformed_second_batch(self):
        for mode in ("master","revision","code","results","bad_score"):
            with model.Trials(MASTER) as w:
                exchange=w._exchange
                def damaged(payload):
                    response=exchange(payload)
                    if len(response["results"])==1:
                        if mode=="bad_score":
                            response["results"][0]["score"]=7
                        else:
                            del response[mode]
                    return response
                with patch.object(w,"_exchange",side_effect=damaged):
                    self.prefix(w,w.run([SAMPLE]*33),
                                "worker_error" if mode in ("results","bad_score") else "context_error")

    def test_all_failed_is_not_a_comparison(self):
        bad=deepcopy(SAMPLE)
        bad["handoff"]["own_team"][0]["cp"]=1499
        with model.Trials(MASTER) as w:
            rows=w.run([bad]*36)
        r=model.paired(rows,rows)
        self.assertEqual(r["errors"],{"trial_error":72})
        self.assertEqual((r["status"],r["matched"],r["win_delta"]),("aborted",0,None))

    def test_interrupt_fast_before_and_while_waiting(self):
        for waiting in (False,True):
            for failure in (None,RuntimeError,KeyboardInterrupt):
                with model.Trials(MASTER) as w:
                    batch=0
                    def boundary():
                        nonlocal batch
                        batch+=1
                        return False
                    def check():
                        if batch!=2:
                            return False
                        if waiting and w.worker.poll() is None and not hasattr(w,"paused"):
                            w.paused=True
                            os.kill(w.worker.pid,signal.SIGSTOP)
                            return False
                        if failure:
                            raise failure()
                        return True
                    result=w.run([SAMPLE]*33,boundary,interrupt=check)
                    self.prefix(w,result,"interrupt_error" if failure else "cancelled")

    def test_real_matrix_pin(self):
        import pvpoke_batch_v2 as engine
        from pvpoke_party_backend import PartyBuilder
        from pvpoke_data_snapshot import SEED,FILES
        with TemporaryDirectory() as root,patch.object(engine,"DATA",Path(root)/"data"):
            for f,(_,expected) in FILES.items():
                self.assertEqual(model.sha256((SEED/f).read_bytes()).hexdigest(),expected)
            engine.game_data()
            with model.Trials(engine.DATA/"gamemaster.json") as w:
                args=dict(builder=PartyBuilder(Path(root)),engine=engine,work=Path(root))
                frozen,stats=model.selection_matrix(w,CARDS[:1],CARDS[1:2],**args)
                self.assertEqual(stats["computed"],9)
                self.assertEqual(frozen["source"],model._matrix_source(w,False))
                self.assertFalse(frozen["source"]["fixture"])
                self.assertEqual(frozen["source"]["game_data"],w.digest)
