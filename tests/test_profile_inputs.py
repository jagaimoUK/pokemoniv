"""Opt-in integration using a local approved snapshot. No download."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pvpoke_batch_v2 as engine
import pvpoke_24_workflow as iv
from pvpoke_data_snapshot import SEED, FILES
from pvpoke_party_backend import PartyBuilder


@unittest.skipUnless(all((SEED / f).is_file() for f in FILES), "requires approved local data")
class ProfileInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for name, (_, expected) in FILES.items():
            if sha256((SEED / name).read_bytes()).hexdigest() != expected:
                raise ValueError("unverified snapshot")
        with TemporaryDirectory() as work, patch.object(engine, "DATA", Path(work)):
            _, cls.cpms, cls.species = engine.game_data()
        cls.catalog = {s: dict(fastMoves=p["fastMoves"], chargedMoves=engine.charged_move_pool(p))
                       for s, p in cls.species.items()}

    def normalize(self, rows, **opts):
        return PartyBuilder._normalize(rows, self.catalog, self.species, self.cpms, engine, "test", **opts)

    def test_preserve_default_and_explicit_levels(self):
        x = dict(species="minior_meteor", fast="ROLLOUT", charged1="POWER_GEM", charged2="ANCIENT_POWER")
        legacy, = self.normalize([x])
        current, = self.normalize([x], level_policy="preset")
        _, report, errors, _ = iv.generate_rows([x], self.species, self.cpms, full_modes=("default",))
        self.assertFalse(errors)
        fields = ("atk", "def", "hp", "level", "cp")
        values = lambda c: tuple(c[k] for k in fields)
        self.assertEqual(values(legacy), (5,14,13,44.5,1494))
        self.assertEqual(values(current), (5,14,13,44,1485))
        self.assertEqual(values(report[0]), values(current))
        self.assertNotEqual(legacy["id"], current["id"])
        for policy in ("optimize", "preset"):
            fixed = dict(x,level_override=43.5)
            self.assertEqual(self.normalize([fixed],level_policy=policy)[0]["level"],43.5)
            self.assertEqual(self.normalize([dict(x, observed_cp=1485, atk=5, hp=13, **{"def":14})],
                                            level_policy=policy)[0]["level"],44)
        with self.assertRaises(ValueError):
            self.normalize([x],level_policy="unknown")

    def test_meta_equivalence(self):
        rows, errors = iv.load_meta(Path("pvpoke_meta_opponents.csv"), self.species)
        self.assertFalse(errors)
        _, report, errors, _ = iv.generate_rows(rows, self.species, self.cpms, full_modes=("default",))
        self.assertFalse(errors)
        self.assertEqual(len(report),len(rows))
        for r,s in zip(self.normalize(rows,level_policy="preset"), report, strict=True):
            self.assertEqual([r[k] for k in engine.HEADER+["level","cp"]],
                             [s[k] for k in engine.HEADER+["level","cp"]])

    def test_saved_entry_is_opt_in_and_rejects_unsupported_forms(self):
        import json
        from pvpoke_team_battle import prepare_roster, BattleRequestError
        rows = json.loads(Path("tests/fixtures/strategy_rows.json").read_text())
        rows = [{k:r[k] for k in engine.HEADER[:4]} for r in rows]
        args = dict(catalog=self.catalog, species=self.species, cpms=self.cpms, engine=engine)
        with patch.object(engine, "DATA", SEED):
            for policy in ("optimize","preset"):
                roster = prepare_roster(rows, **args, level_policy=policy)
                self.assertEqual([r["id"] for r in self.normalize(rows,level_policy=policy)],
                                 [r["combatant_id"] for r in roster])
            rows[0] = dict(species="minior_meteor", fast="ROLLOUT", charged1="POWER_GEM", charged2="ANCIENT_POWER")
            with self.assertRaises(BattleRequestError):
                prepare_roster(rows, **args, level_policy="preset")

    def test_240_iv_and_party_ratings(self):
        from contextlib import closing
        import json
        from pvpoke_calculation_version import calculation_version
        from pvpoke_direct_backend import DirectMatrixClient
        rows = json.loads(Path("tests/fixtures/strategy_rows.json").read_text())
        base = [{k:r[k] for k in engine.HEADER[:4]} for r in rows]
        with TemporaryDirectory() as work, patch.object(engine,"DATA",Path(work)/"data"):
            engine.game_data()
            ours = self.normalize([dict(base[0],atk=a,hp=h,**{"def":d})
                                   for a,d,h in [(0,15,15),(15,0,0)]])
            raw, _, errors, _ = iv.generate_rows(base[1:],self.species,self.cpms)
            self.assertFalse(errors)
            enemies = [self.normalize([r],level_policy="preset")[0] for r in raw]
            prepared = engine.optimize(raw,self.species,self.cpms,"audit")
            shields = engine.SCENARIOS["all"]
            matrix,_ = PartyBuilder(Path(work))._matrix(None,ours,enemies,
                calculation_version(engine.DATA),engine,Path(work),enemy_ids={e["id"] for e in enemies},
                full_conditions=True,shields_list=shields)
            checked = 0
            with closing(DirectMatrixClient(gamemaster=engine.DATA/"gamemaster.json",
                                            log_dir=Path(work))) as client:
                for pair in shields:
                    values = client.simulate(ours,prepared,pair)
                    for i,r in enumerate(ours,1):
                        for j,e in enumerate(enemies,1):
                            self.assertEqual(matrix[r["id"],e["id"],pair],values[i][j])
                            checked += 1
            self.assertEqual(checked,240)
