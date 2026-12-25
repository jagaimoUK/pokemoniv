"""Synthetic approved-file fixture and offline native matrix; no provider."""
from contextlib import ExitStack
from hashlib import sha256
import http.client
from http.server import ThreadingHTTPServer
from itertools import product
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from pvpoke_mega import compute_cp, load_cpms
import pvpoke_tournament_cp_evidence as cp
import pvpoke_web as web


FIXTURES = Path(__file__).parent / "fixtures"
ROOT = FIXTURES.parent.parent
GM = FIXTURES / "strategy_gamemaster.json"
PK_JS = ROOT / "vendor/pvpoke/src/js/pokemon/Pokemon.js"
MASTER = json.loads(GM.read_bytes())
SPECIES = {row["speciesId"]: row for row in MASTER["pokemon"]}
CPMS = load_cpms(str(PK_JS))
ROWS = json.loads((FIXTURES / "strategy_rows.json").read_bytes())


def known(index=0, **changes):
    return dict({k: ROWS[index][k] for k in cp.OWN_FIELDS}, **changes)


def unknown(index=1, **changes):
    return dict({k: ROWS[index][k] for k in cp.OPP_FIELDS}, **changes)


class CramorantTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.species = {**SPECIES, **{p["speciesId"]: p for p in
                       json.loads((FIXTURES / "cramorant_snapshot.json").read_bytes())["pokemon"]}}
        cls.row = unknown(species="cramorant", cp=1500, fast="PECK", charged1="DIVE", charged2="FLY")

    def test_registration_matches_brute_force_and_spectator(self):
        from pvpoke_party_spectator import _cp_representative
        base = self.species["cramorant"]["baseStats"]
        expected = {cp.CPCandidate(half/2, a, d, h)
                    for half in range(2, 101) for a, d, h in product(range(16), repeat=3)
                    if compute_cp(base, dict(attack=a, defense=d, hp=h), half/2, CPMS) == 1500}
        actual = cp.enumerate_cp_candidates("cramorant", 1500, self.species, CPMS)
        self.assertEqual(set(actual), expected)
        self.assertEqual((len(actual), actual[0].level, actual[-1].level), (137, 25, 28.5))
        for constraints, n in [({}, 137), ({"atk":0,"def":14,"hp":11}, 1),
                               ({"level_override":27}, sum(c.level == 27 for c in expected))]:
            card, count = _cp_representative({**self.row, **constraints}, self.species, CPMS, "test")
            self.assertEqual(count, n)
            self.assertEqual([card[k] for k in ("atk","def","hp","level_override")], [0,14,11,27])
        count, builds, why = cp._opponent_builds(self.row, self.species, CPMS, {})
        self.assertEqual((count, why), (137, None))
        self.assertEqual([builds[0][k] for k in ("atk","def","hp","level")], [0,14,11,27])
        self.assertTrue(all(cp.CPCandidate(b["level"], b["atk"], b["def"], b["hp"]) in expected for b in builds))

    def test_only_registered_base_and_valid_cp_are_eligible(self):
        from pvpoke_party_spectator import _cp_representative
        for sid in ("cramorant_gulping", "cramorant_gorging", "cramorant_other"):
            data = {sid:dict(self.species["cramorant"], speciesId=sid, formChange=None)}
            self.assertFalse(cp.enumerate_cp_candidates(sid, 1500, data, CPMS))
            with self.assertRaises(ValueError):
                _cp_representative(dict(self.row, species=sid), data, CPMS, "test")
        for sid in ("unknown", "minior", "mimikyu", "other_change"):
            data = {sid:dict(self.species["cramorant"], speciesId=sid)} if sid != "unknown" else {}
            self.assertFalse(cp.enumerate_cp_candidates(sid, 1500, data, CPMS))
        for value, reason in ((None,"missing_cp"), (1501,"cp_outside_league"), (10,"no_cp_match")):
            self.assertEqual(cp._opponent_builds(dict(self.row,cp=value), self.species, CPMS, {})[2], reason)

    def test_local_candidates_with_no_static_rating_or_moves(self):
        import pvpoke_tournament_cp_projection as projection
        from pvpoke_tournament_budget import Denied
        local = []
        opponents = [self.row, dict(self.row, fast=None), unknown()]
        pairs = [(0,0), (1,0), (0,1), (1,2)]
        own = [known(), known(species="cramorant")]
        result = cp.build_matchup_evidence(own=own, opponents=opponents, pairs=pairs,
            species=self.species, cpms=CPMS, local_candidates=local,
            simulate=lambda *_: self.fail("No static Cramorant battle"))
        self.assertEqual([x["reason"] for x in result["rows"]],
                         ["unsupported_form","unsupported_form","missing_moves","unsupported_form"])
        self.assertEqual(len(local), 2)
        refs = [("R001", i) for i in range(3)]
        fact = projection.project_worker(result, refs, pairs, 4)
        self.assertFalse(projection.has_calculation(fact))
        self.assertNotIn("builds", json.dumps(fact))
        preview = projection.project_local_candidates(local, opponents, refs, fact)
        for i, entry in enumerate(preview):
            self.assertEqual((entry["opponent_slot"], entry["cp"]), (i, 1500))
            self.assertEqual(entry["builds"][0], [0,14,11,27])
            self.assertEqual(len(set(map(tuple, entry["builds"]))), 137)
        for bad in ([local[0]]*2, [dict(local[0], opponent_index=2)],
                    [dict(local[0], builds=[[16,0,0,27]]*137)], [dict(local[0], builds=[])]):
            with self.assertRaises(Denied):
                projection.project_local_candidates(bad, opponents, refs, fact)


class TournamentCPTests(TestCase):
    def test_binary_search_matches_brute_force_with_level_floors(self):
        for stats, bounds, chosen in (
                (dict(atk=9, defn=9, hp=9), (1, 5), 10),
                (dict(atk=152, defn=156, hp=216), (24, 26), 1497),
                (dict(atk=58, defn=80, hp=87), (48, 50), 300)):
            with self.subTest(stats=stats, cp=chosen):
                stats["def"] = stats.pop("defn")
                species = {"form_test": dict(baseStats=stats, levelFloor=bounds[0], levelCap=bounds[1])}
                lower, upper = map(lambda level: level*2, bounds)
                expected = {cp.CPCandidate(half/2, a, d, h)
                            for half in range(lower, upper+1)
                            for a, d, h in product(range(16), repeat=3)
                            if compute_cp(stats, dict(attack=a, defense=d, hp=h), half/2, CPMS) == chosen}
                actual = set(cp.enumerate_cp_candidates("form_test", chosen, species, CPMS))
                self.assertEqual(actual, expected)
                if chosen == 10:
                    self.assertGreater(len({x.level for x in actual}), 1)

    def test_real_exact_form_distinct_candidates_and_stable_sample(self):
        row = unknown()
        species = row["species"]
        builds = cp.enumerate_cp_candidates(species, row["cp"], SPECIES, CPMS)
        self.assertGreater(len(builds),cp.SAMPLE_LIMIT)
        expected = ROWS[1]
        self.assertIn(cp.CPCandidate(expected["level"], expected["atk"], expected["def"], expected["hp"]), builds)
        calls = []
        def engine(a, b, shields):
            calls.append((a,b,shields))
            return [[300, 500, 600, 650, 700] for _ in a]
        payload = dict(own=[known(), known(2)], opponents=[row], pairs=[(0,0),(1,0)])
        result = cp.build_matchup_evidence(**payload, species=SPECIES, cpms=CPMS, simulate=engine)
        self.assertEqual(len(calls),3)
        self.assertEqual(len(calls[0][0]),2)
        self.assertEqual(len(calls[0][1]),cp.SAMPLE_LIMIT)  # Same unknown sampled once.
        self.assertEqual(calls[0][0][0]["level"], known()["level"])
        self.assertEqual(calls[0][0][0]["atk"], known()["atk"])
        for hypothesis in calls[0][1]:
            self.assertEqual(hypothesis["species"], species)
            self.assertEqual(hypothesis["cp"], row["cp"])
            self.assertEqual(hypothesis["charged2"], row["charged2"])
            self.assertEqual(compute_cp(SPECIES[species]["baseStats"],
                                       dict(attack=hypothesis["atk"], defense=hypothesis["def"], hp=hypothesis["hp"]),
                                       hypothesis["level"], CPMS), row["cp"])
        for row in result["rows"]:
            self.assertEqual(row["candidate_count"],len(builds))
            self.assertEqual(row["sampled_count"],5)
            self.assertEqual(row["status"],"computed")
            self.assertIsNone(row["reason"])
            self.assertEqual([(c["above_500"],c["equal_500"],c["below_500"]) for c in row["conditions"]],[(3,1,1)]*3)
        text = json.dumps(result)
        for secret in ('"species"', '"level"', '"atk"', '"cp"', species, "AQUA_TAIL"):
            self.assertNotIn(secret,text)
        again = cp.build_matchup_evidence(**payload, species=SPECIES, cpms=CPMS, simulate=engine)
        self.assertEqual(result,again)
        self.assertEqual(calls[:3],calls[3:])

    def test_uncertainty_never_replaces_missing_levels_moves_cp_or_forms(self):
        standard = unknown()
        own = [known(), known(level=None), known(level=51)]
        opp = [None, unknown(cp=99999), unknown(species="quagsire_mega"),
               unknown(charged2=None), unknown(cp=10),
               unknown(species="clodsire", cp=12)]
        payload = dict(own=own, opponents=opp+[standard],
                       pairs=[(0,i) for i in range(len(opp))]+[(1,6),(2,6)])
        result=cp.build_matchup_evidence(**payload, species=SPECIES, cpms=CPMS,
                                         simulate=lambda *_: self.fail("Impossible cases must not simulate"))
        reasons=[r["reason"] for r in result["rows"]]
        self.assertEqual(reasons,["missing_cp","cp_outside_league","unsupported_form","missing_moves",
                                  "no_cp_match","no_cp_match","missing_own_build","own_level_outside_rules"])
        self.assertTrue(all(row["status"]=="uncomputed" and not row["conditions"] for row in result["rows"]))

    def test_malformed_and_partial_matrix_never_counts_missing_scenarios(self):
        seen=[]
        def engine(a,b,shields):
            seen.append(shields)
            return [[500]*len(b)] if len(seen)==1 else [[True]*len(b)]
        payload=dict(own=[known()],opponents=[unknown()],pairs=[[0,0]])
        answer=cp.build_matchup_evidence(**payload,species=SPECIES,cpms=CPMS,simulate=engine)
        part=answer["rows"][0]
        self.assertEqual(part["status"],"partial")
        self.assertEqual(part["reason"],"compute_unavailable")
        self.assertEqual(len(part["conditions"]),1)
        self.assertEqual(seen,[(0,0),(1,1)])
        for bad in ([[0,0],[0,0]],[[True,0]],[[0,1]],[]):
            with self.assertRaises(ValueError): cp.validate({**payload,"pairs":bad})

    def test_worker_requires_local_token_and_no_network_or_mutation(self):
        with ExitStack() as s:
            tmp=Path(s.enter_context(TemporaryDirectory()))
            assets={"gamemaster.json":GM.read_bytes(),"Pokemon.js":PK_JS.read_bytes()}
            for name,body in assets.items():
                (tmp/name).write_bytes(body)
            checks={name:(name,sha256(body).hexdigest()) for name,body in assets.items()}
            s.enter_context(patch.object(web.engine, "DATA", tmp))
            s.enter_context(patch.object(web.engine, "game_data", side_effect=AssertionError("must not fetch")))
            s.enter_context(patch.object(web, "SNAPSHOT_FILES", checks))
            s.enter_context(patch.object(web, "CATALOG", {"ready":True, "species":{}}))
            s.enter_context(patch.object(web, "STATUS", {"state":"idle"}))
            s.enter_context(patch.object(web, "COMPUTE_OWNER", None))
            owners_at_response=[]
            class CheckedHandler(web.Handler):
                def respond(self, status, value):
                    if self.path==cp.API_PATH and status in (200,503):
                        owners_at_response.append(web.COMPUTE_OWNER is not None)
                    return super().respond(status,value)
            server=ThreadingHTTPServer(("127.0.0.1",0),CheckedHandler)
            th=Thread(target=server.serve_forever,kwargs={"poll_interval":.05},daemon=True)
            th.start()
            s.callback(server.server_close)
            s.callback(server.shutdown)
            def call(body, token=None):
                conn=http.client.HTTPConnection(*server.server_address,timeout=15)
                try:
                    headers={"Content-Type":"application/json"}
                    if token: headers["X-PvPoke-Token"]=token
                    conn.request("POST",cp.API_PATH,json.dumps(body),headers)
                    r=conn.getresponse()
                    return r.status,json.loads(r.read())
                finally:
                    conn.close()
            payload=dict(own=[known()],opponents=[unknown()],pairs=[[0,0]])
            self.assertEqual(call(payload)[0],403)
            from pvpoke_tournament_versions import API_PATH as version_path
            def probe(token=None):
                conn=http.client.HTTPConnection(*server.server_address,timeout=15)
                try:
                    conn.request("GET",version_path,headers={"X-PvPoke-Token":token} if token else {})
                    response=conn.getresponse()
                    return response.status,json.loads(response.read())
                finally:
                    conn.close()
            self.assertEqual(probe()[0],403)
            version_status, version = probe(web.TOKEN)
            self.assertEqual(version_status,200)
            self.assertEqual(set(version), {"catalog","engine","cp_revision","roles_revision","roles_catalog"})
            self.assertTrue(all(version.values()))
            self.assertEqual(call({**payload,"pairs":[[0,0],[0,0]]},web.TOKEN)[0],400)
            lease=web.try_reserve_compute("test-existing")
            try:
                self.assertEqual(call(payload,web.TOKEN)[0],409)
            finally:
                web.release_compute(lease)
            status,result=call(payload,web.TOKEN)
            self.assertEqual(status,200,result)
            self.assertEqual(result["rows"][0]["status"],"computed",result)
            self.assertEqual(len(result["rows"][0]["conditions"]),3)
            self.assertIsNone(web.COMPUTE_OWNER)
            self.assertEqual({p.name:p.read_bytes() for p in tmp.iterdir()},assets)
            (tmp/"Pokemon.js").write_bytes(b"not a valid snapshot")
            self.assertEqual(call(payload,web.TOKEN),(503,{"error":"game_data_unavailable"}))
            self.assertEqual(probe(web.TOKEN)[0],503)
            self.assertIsNone(web.COMPUTE_OWNER)
            self.assertEqual(owners_at_response,[False,False],"release the lease before writing either terminal response")


class CPProjectionTests(unittest.TestCase):
    def test_windows_prioritize_calculable_slots_and_keep_full_denominator(self):
        from pvpoke_tournament_cp_projection import plan_pairs
        slot={"species":"one","fast":"FAST","charged1":"CHARGE","charged2":None}
        groups=[{"id":f"R{i:03d}","slots":[dict(slot) for _ in range(6)],
                 "matches":[{"selected":["one"]} for _ in range(6)]} for i in range(1,4)]
        groups[-1]["slots"][-1]["cp"]=1499
        opponents, refs, pairs, total=plan_pairs({"groups":groups},[{"level":10},*([None]*5)])
        self.assertEqual(len(pairs),12)
        self.assertEqual(total,18)
        self.assertEqual(opponents[0]["cp"],1499)
        self.assertEqual(refs[0],("R003",5))

    def test_cache_cannot_return_foreign_expired_or_mutated_evidence(self):
        from pvpoke_tournament_cp_projection import EvidenceCache
        from pvpoke_tournament_budget import Denied
        now=[10]
        cache=EvidenceCache(now=lambda:now[0])
        data={"rows":[{"candidate_count":10}]}
        receipt=cache.put("owner","source",data)
        data["rows"][0]["candidate_count"]=0
        self.assertEqual(cache.get("owner",receipt,"source")["rows"][0]["candidate_count"],10)
        with self.assertRaises(Denied):
            cache.get("other",receipt,"source")
        with self.assertRaises(Denied):
            cache.get("owner",receipt,"other_build")
        now[0]=611
        with self.assertRaises(Denied):
            cache.get("owner",receipt,"source")
