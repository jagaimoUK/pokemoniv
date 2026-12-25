"""Task210 spectator contracts; real engine test is opt-in with pinned local GM."""
import copy
import json
import os
import threading
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import pvpoke_batch_v2 as engine
from pvpoke_mega import load_cpms
from pvpoke_party_backend import PartyBuilder
import pvpoke_party_spectator as spectator


def card(species):
    return dict(species=species, fast="FAST", charged1="CHARGE1", charged2="CHARGE2")


def request():
    return dict(mode="select", spectator=True, ruleset="cp1500-lv50",
                members=[card(str(i)) for i in range(6)],
                opponents=[card(str(i)) for i in range(6, 12)])


class SpectatorTests(unittest.TestCase):
    def test_fixed_slots_are_two_distinct_triples(self):
        good = [0, 1, 5]
        spectator.validate(dict(request(), fixed_slots=[good, good]), engine)
        for wrong in (None, [good], [good,good,good], [good,None], [good,[0,1]],
                      [good,[False,1,2]], [[0,1,1],good], [good,[-1,0,2]], [good,[0,1,6]]):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                spectator.validate(dict(request(), fixed_slots=wrong), engine)

    def test_malformed_and_incompatible(self):
        for changes in ({"spectator": 1}, {"spectator": False}, {"mode": "build"},
                        {"ruleset": "ultra"}, {"practice_slots": [0, 1, 2]}, {"quality": {}},
                        {"auto_complete": False}, {"members": []}, {"mega_rules": {}},
                        {"opponents": [card("a")]*5}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                spectator.validate(dict(request(), **changes), engine)
        for extra in ({"cp": True}, {"cp": 1501}, {"level_override": True}, {"level_override": 50.5},
                      {"mega_level": 1}, {"charged3": "THIRD"}):
            payload = request()
            payload["members"][0].update(extra)
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                spectator.validate(payload, engine)

    def test_unsupported_cramorant_even_without_cp_or_with_complete_build(self):
        for sid in ("cramorant_gulping", "cramorant_gorging", "cramorant_other"):
            for fields in ({}, {"cp":1500, "atk":0, "def":14, "hp":11, "level_override":27}):
                row = dict(card(sid), **fields)
                with self.subTest(sid=sid, fields=fields), patch.object(PartyBuilder, "_normalize", return_value=[row]), \
                     patch.object(spectator.battle, "_is_legal_cpu_species", return_value=True), \
                     self.assertRaisesRegex(ValueError, "観戦では未対応"):
                    spectator._normalize(PartyBuilder, [row], {}, {}, [], engine, "相手", {})

    def test_cancel_before_worker(self):
        with TemporaryDirectory() as folder:
            party = PartyBuilder(Path(folder))
            party._cancel = True
            with patch.object(spectator.subprocess, "Popen") as process:
                with self.assertRaisesRegex(ValueError, "cancelled"):
                    spectator._run_worker(party, "job", None, "", [], [])
                process.assert_not_called()

    def test_incomplete_direction_never_selects(self):
        roster = [dict(id=str(i), roster_clause_id=str(i)) for i in range(6)]
        with self.assertRaisesRegex(ValueError, "全9"):
            spectator._select(roster, roster, {})

    def test_normal_mode_does_not_enter_spectator_and_owner_required(self):
        with TemporaryDirectory() as folder:
            party = PartyBuilder(Path(folder))
            with patch.object(spectator, "compute") as run, patch.object(party, "_mega_policy_from_args", side_effect=ValueError("normal")):
                with self.assertRaisesRegex(ValueError, "normal"):
                    party._compute("job", {"mode":"select"}, {}, {}, [], engine, Path(folder))
                run.assert_not_called()
            with self.assertRaisesRegex(ValueError,"所有者"):
                party.start(request(), catalog={}, species={}, cpms=[], engine=engine, work=Path(folder),
                            global_lock=threading.Lock(), global_status={})

    @unittest.skipUnless(os.getenv("TASK210_APPROVED_DATA_DIR"), "Use pinned local GM")
    def test_real_selection_and_replay(self):
        pin = Path(os.environ["TASK210_APPROVED_DATA_DIR"])
        old_data = engine.DATA
        engine.DATA = pin
        self.addCleanup(setattr, engine, "DATA", old_data)
        master = json.loads((pin / "gamemaster.json").read_bytes())
        species = {p["speciesId"]: p for p in master["pokemon"]}
        cpms = load_cpms(str(pin / "Pokemon.js"))
        catalog = {sid: {"fastMoves": p["fastMoves"], "chargedMoves":engine.charged_move_pool(p)}
                   for sid,p in species.items()}
        payload = request()
        for label, sids in (("members", ["azumarill","lanturn","umbreon","skarmory","machamp","altaria"]),
                ("opponents", ["quagsire","clodsire","fearow","wigglytuff","lapras","noctowl"])):
            payload[label] = [dict(species=sid,fast=catalog[sid]["fastMoves"][0],
                charged1=catalog[sid]["chargedMoves"][0],charged2=catalog[sid]["chargedMoves"][1],
                atk=0, hp=15, **{"def":15}) for sid in sids]
        registered = PartyBuilder._normalize(payload["opponents"], catalog, species, cpms, engine, "相手")
        for raw, normalized in zip(payload["opponents"], registered):
            raw["cp"] = normalized["cp"]
        # Full CP-only registered opponent roster exercises unknown IVs on
        # every selected member (not just one unselected candidate).
        for raw in payload["opponents"]:
            for key in ("atk", "def", "hp"):
                raw.pop(key)
        with TemporaryDirectory() as folder:
            work = Path(folder)
            party = PartyBuilder(work)
            with patch.dict(os.environ, {"PVP_ENGINE":"direct"}):
                fixed = dict(payload, fixed_slots=[[1,4,0],[2,5,3]])
                with patch.object(spectator, "_select", side_effect=AssertionError("no auto selection")), \
                     patch.object(party, "_matrix", side_effect=AssertionError("no static matrix")):
                    first = spectator.compute(party, None, fixed, catalog, species, cpms, engine, work)
                    reverse = dict(payload, fixed_slots=[[1,0,4],[2,3,5]])
                    second = spectator.compute(party, None, reverse, catalog, species, cpms, engine, work)
                    self.assertEqual(first["frames"], second["frames"])
                    self.assertEqual(first["practice"], second["practice"])
                    self.assertEqual(first["selection"]["reason"], {})
                    self.assertEqual([x["species"] for x in first["selection"]["own"]],
                                     [payload["members"][i]["species"] for i in [1,0,4]])
                    summary = first["comparison"]
                    self.assertEqual(summary["total"]["tested"], 49)
                    self.assertLessEqual(summary["total"]["unique"], 49)
                    for group in [*summary["profile"], *(p["counts"] for p in summary["probes"])]:
                        self.assertEqual(group["tested"], sum(group[k] for k in ("wins","losses","draws","unresolved")))
                    for line in summary["branches"]:
                        change = line["change"]
                        self.assertIn(change["action"], change["legal"])
                        self.assertNotEqual(change["before"], change["action"])
                        self.assertEqual(line["frames"][0], first["frames"][0])
                    # With seed 1225 the original worker tried to counter a step-19
                    # switch at step 1. Reorder the bench in the synthetic roster.
                    late = dict(payload, members=[payload["members"][i] for i in (3,4,2,0,1,5)],
                                opponents=[payload["opponents"][i] for i in (3,1,0,2,4,5)],
                                fixed_slots=[[0,1,2],[0,1,2]])
                    replay = spectator.compute(party, None, late, catalog, species, cpms, engine, work)
                    comparison = replay["comparison"]
                    self.assertEqual(replay["outcome"], "opponent_ko_win")
                    self.assertEqual([p["tested"] for p in comparison["profile"]], [7]*7)
                    self.assertEqual(comparison["total"]["tested"], 49)
                    self.assertEqual(comparison["probes"][0]["kind"], "alternative")
                    self.assertTrue(all(p["counts"]["tested"] <= 160 for p in comparison["probes"]))
                    branches = comparison["branches"]
                    self.assertEqual([(b["kind"], b["change"]["step"], b["outcome"]) for b in branches], [
                        ("alternative", 19, "self_ko_win"), ("counter", 21, "opponent_ko_win"),
                        ("answer", 54, "self_ko_win"), ("recounter", 56, "opponent_ko_win"),
                    ])
                    previous, step = replay["frames"], 0
                    for branch in branches:
                        at = branch["change"]["step"]
                        self.assertGreater(at, step)
                        self.assertEqual(branch["frames"][:at], previous[:at])
                        previous, step = branch["frames"], at
                    with patch.object(spectator,"calculation_version",side_effect=["1","2"]), \
                         patch.object(spectator,"_run_worker",return_value=first):
                        with self.assertRaisesRegex(ValueError, "ゲームデータが更新"):
                            spectator.compute(party, None, fixed, catalog, species, cpms, engine, work)
                result = spectator.compute(party, None, payload, catalog, species, cpms, engine, work)
                self.assertEqual(result["kind"], "ai_spectator")
                self.assertIn(result["outcome"], {"self_ko_win","opponent_ko_win","simultaneous_ko"})
                frames = result["frames"]
                self.assertGreater(len(frames), 10)
                self.assertEqual([f["step"] for f in frames], list(range(len(frames))))
                self.assertEqual([e["seq"] for f in frames for e in f["events"]],
                                 list(range(1,1+sum(len(f["events"]) for f in frames))))
                self.assertTrue(all(f["turn"]>=1 for f in frames))
                self.assertEqual(len(result["practice"]["own_members"]), 3)
                self.assertEqual(result["selection"]["reason"]["own"]["candidates"],60)
                self.assertEqual(len(result["selection"]["reason"]["own"]["worst_opponent"]),3)
                self.assertEqual(len(result["practice"]["opponent_members"]), 3)
                cp_by_species = {p["species"]:p["cp"] for p in payload["opponents"]}
                for card in result["selection"]["opponent"]:
                    self.assertEqual(card["cp"], cp_by_species[card["species"]])
                    self.assertGreater(card["cp_candidate_count"],0)
                    self.assertEqual(card["iv_assumption"], "cp_compatible_representative")
                known = {**payload["opponents"][0], "atk":0, "def":15, "hp":15}
                exact, _ = spectator._cp_representative(known, species, cpms, "相手")
                self.assertEqual([exact[k] for k in ("atk","def","hp")],[0,15,15])
                self.assertEqual(PartyBuilder._normalize([exact], catalog, species, cpms, engine, "相手")[0]["cp"], known["cp"])
                representative, count = spectator._cp_representative(payload["opponents"][0], species, cpms, "相手")
                self.assertGreater(count,1)
                prepared = PartyBuilder._normalize([representative], catalog, species, cpms, engine, "相手")[0]
                self.assertEqual(prepared["cp"], payload["opponents"][0]["cp"])
                for side, label in enumerate(("own","opponent")):
                    self.assertEqual([p["species"] for p in frames[0]["state"]["sides"][side]["team"]],
                                     [p["species"] for p in result["selection"][label]])
                    for actual, expected in zip(result["practice"][label+"_members"],result["selection"][label]):
                        self.assertEqual(actual["level_override"],expected["level"])
                repeat = spectator.compute(party, None, payload, catalog, species, cpms, engine, work)
                self.assertEqual(result, repeat)
                owner = "oauth:" + "a"*64
                other = "oauth:" + "b"*64
                released = threading.Event()
                lock, status = threading.Lock(), {"state": "idle"}
                job_id = party.start(payload, catalog=catalog, species=species, cpms=cpms,
                    engine=engine, work=work, global_lock=lock, global_status=status,
                    run_owner=owner, release_owner=released.set)["job_id"]
                for forbidden in (other, None, "instance"):
                    with self.assertRaisesRegex(ValueError, "ジョブID"):
                        party.run_status(job_id, run_owner=forbidden)
                    self.assertFalse(party.cancel(job_id, run_owner=forbidden)["cancel_requested"])
                self.assertTrue(released.wait(60))
                completed = party.run_status(job_id, run_owner=owner)
                self.assertEqual(completed["status"], "done")
                self.assertEqual({k:v for k,v in completed["result"].items() if k!="elapsed_seconds"},result)
                self.assertEqual(status["state"], "idle")
                with patch.object(spectator, "_run_worker", return_value={"outcome":"worker_timeout","frames":[],"policy":None}):
                    with self.assertRaisesRegex(ValueError,"worker_timeout"):
                        spectator.compute(party, None, payload, catalog, species, cpms, engine, work)
                invalid = copy.deepcopy(payload)
                invalid["members"][0]["cp"] = 10
                invalid["members"][0]["level_override"] = 20
                with self.assertRaisesRegex(ValueError, "指定CP"):
                    spectator.compute(party, None, invalid, catalog, species, cpms, engine, work)


if __name__ == "__main__":
    unittest.main()
