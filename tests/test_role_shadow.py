from role_case import complete, setUpModule
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pvpoke_role_shadow import OLD, NEW, Trials, paired, screen, trial
from test_battle_service import ROWS, FIXTURES


class ContractTests(TestCase):
    def test_unique_required_answers_are_retained(self):
        scores=dict(a=10,b=9,c=8,d=0)
        group={k:dict(required=True,status="met" if k=="d" else "missed") for k in scores}
        alternative={k:dict(required=True,status="met" if k=="b" else "unknown") for k in scores}
        complete(group); complete(alternative)
        self.assertEqual(screen(scores,[group],1,31)["selected"],{"d":"required"})
        # d may be the only joint solution. Keep it unresolved, even at budget 1.
        self.assertEqual(screen(scores,[group,alternative],1,31)["selected"],{"d":"needs_evidence"})
        self.assertEqual(set(screen(scores,[group,alternative],2,31)["selected"]),{"d","b"})

    def test_bounds_distinguish_missing_events_and_empty_sample(self):
        win=dict(context="test",score=1,rng="none")
        loss=dict(context="test",score=-1,rng="none")
        draw=dict(context="test",score=0,rng="none")
        cutoff=dict(context="test",score=None,kind="search_cutoff")
        self.assertEqual(paired([win,draw,loss],[draw,loss,win])["win_delta"],[0,0])
        bounds=paired([win,loss],[cutoff,cutoff])
        self.assertEqual(bounds["win_delta"],[-2,2])
        self.assertEqual(bounds["marginal_delta"],[-1,1])
        self.assertEqual(paired([win],[dict(loss,rng="other")])["win_delta"],[-1,1])
        self.assertIsNone(paired([],[])["win_delta"])
        with self.assertRaises(ValueError):
            paired([win],[])

    def test_cancel_resume_versioned_inputs_and_cutoff(self):
        cards=[dict(row,id=f"m{i}",roster_clause_id=row["species"]) for i,row in enumerate(ROWS)]
        def spec(**kwargs):
            return trial(cards[:3],cards[3:],**kwargs)
        args=[spec(),spec(rules=OLD,policy="practice"),spec(policy="practice"),
              spec(shields=(0,1)),spec(reply="hold"),spec(seed=37),
              spec(initial=([dict(energy_points=80)],[]))]
        with Trials(FIXTURES/"strategy_gamemaster.json") as runner:
            a=runner.run(args)
            for r in a[1:]:
                with self.assertRaisesRegex(ValueError,"unmatched conditions"):
                    paired(a[:1],[r])
            self.assertFalse(any(x["cached"] for x in a))
            self.assertTrue(all(x["cached"] for x in runner.run(args) if x["score"] is not None))
            self.assertEqual(runner.run([spec()])[0]["score"],a[0]["score"])
            for row in runner.run([spec(decisions=1)]*2):
                self.assertFalse(row["cached"])
                self.assertIsNone(row["score"])
                self.assertEqual(row["kind"],"search_cutoff")
            changed=deepcopy(cards[0])
            changed.update(atk=15,hp=0,cp=1492,**{"def":0})
            self.assertFalse(runner.run([trial([changed,*cards[1:3]],cards[3:])])[0]["cached"])

            alt=trial([changed,*cards[1:3]],cards[3:])
            swapped=trial([changed,cards[2],cards[1]],cards[3:])
            x,y,z=runner.run([spec(),alt,swapped],contrast=changed["species"])
            self.assertEqual(paired([x],[y])["n"],1)
            with self.assertRaisesRegex(ValueError,"unmatched conditions"):
                paired([x],[z])
            it=iter([False,True])
            prefix=runner.run([spec()]*35,lambda:next(it))
            self.assertEqual(sum(r.get("kind")=="cancelled" for r in prefix),3)
            self.assertIsNotNone(runner.worker.poll())
        with TemporaryDirectory() as temp:
            path=Path(temp)/"test.json"
            path.write_bytes((FIXTURES/"strategy_gamemaster.json").read_bytes())
            with Trials(path) as runner:
                runner.run([spec()])
                path.write_bytes(path.read_bytes()+b" ")
                self.assertEqual(runner.run([spec()])[0]["kind"],"context_error")
                self.assertIsNotNone(runner.worker.poll())

    def test_role_budget_and_unknown(self):
        from unittest.mock import Mock
        from pvpoke_role_shadow import role
        from pvpoke_battle_service import BattleService, _json_hash
        from pvpoke_direct_backend import DirectMatrixClient
        from test_battle_service import battle_spec
        work=Path(self.enterContext(TemporaryDirectory()))
        client=DirectMatrixClient(gamemaster=FIXTURES/"strategy_gamemaster.json",log_dir=work)
        self.addCleanup(client.close)
        service=BattleService(client)
        spec,_=service._prepare(battle_spec(0,1))
        proof=dict(spec=spec,versions=service.versions,battle_key=_json_hash(spec))
        service.simulate=Mock()
        def evaluate(**kwargs):
            return role(service,ROWS[0],ROWS[1],**kwargs)
        for status in ("unsupported","failed"):
            service.simulate.return_value=dict(status=status)
            result=evaluate(max_spend=1)
            self.assertEqual((result["status"],result["reason"]),("unknown",status))
        service.simulate.return_value=dict(status="partial",outcome="timeout",**proof)
        self.assertEqual(evaluate(max_spend=1)["reason"],"timeout")
        service.simulate.return_value=dict(status="complete",outcome="self_win",rating=544,**proof,
            terminal=[dict(hp=4,energy_points=5,shields=0),{}],shields_used=[1,0],turns=5,
            damage=[dict(fast=10,charged=0),{}],executed_moves=[])
        self.assertEqual(evaluate(max_spend=0)["status"],"partial")
        self.assertEqual(evaluate(max_spend=1,min_energy=6)["status"],"partial")
        self.assertEqual(evaluate(max_spend=1,min_hp=4,min_energy=5)["status"],"met")

    def test_missing_matrix_is_not_a_reselection(self):
        from pvpoke_role_shadow import reselect
        cards=[dict(row,id=f"m{i}",roster_clause_id=row["species"]) for i,row in enumerate(ROWS)]
        variants=[cards[0],dict(cards[0],id="alt")]
        result=reselect(None,variants,cards[1:],cards,{},[(0,1,2)],seed=31)
        self.assertEqual(result,dict(contribution="uncomputed"))
        with self.assertRaises(ValueError):
            reselect(None,variants,cards[1:],cards,{},[(0,0,2)],seed=31)
