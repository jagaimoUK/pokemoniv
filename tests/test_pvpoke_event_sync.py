"""Offline tests for event-trigger, provenance diff, unreleased guard, and update safety."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch, MagicMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import pvpoke_data_snapshot as snapshot
import pvpoke_event_sync as sync


class EventSyncTests(unittest.TestCase):
    def test_stage_verification_accepts_reported_bytes_but_rejects_tamper_and_duplicates(self):
        commit = "a" * 40
        pinned = f"COMMIT = '{commit}'".encode()
        recommendations = json.dumps({
            "schema": 1, "league": "great", "moves": {"clefable": ["MYSTICAL_FIRE"]},
            "source_commit": "b" * 40,  # Unchanged moves retain their own provenance.
        }).encode()
        quota = b"{}"
        report = {
            "status": "ok", "due": True, "changed": True, "commit": commit,
            "source_repo": sync.PVP_REPO, "source_url": f"https://github.com/{sync.PVP_REPO}/commit/{commit}",
            "game_changed": True, "recommendations_changed": False, "quota_changed": False, "recommended_count": 1,
            "diff_summary": {"gamemaster": {"available": True, "duplicate_additions": []}},
            "staged_sha256": {
                "snapshot": hashlib.sha256(pinned).hexdigest(),
                "recommendations": hashlib.sha256(recommendations).hexdigest(),
                "quota": hashlib.sha256(quota).hexdigest(),
            },
        }
        sync.verify_staged_report(report, pinned, recommendations, quota)
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            sync.verify_staged_report(report, pinned, recommendations + b" ", quota)
        with self.assertRaisesRegex(ValueError, "missing eligibility"):
            sync.verify_staged_report({"status": "ok"}, pinned, recommendations)
        with self.assertRaisesRegex(ValueError, "digest mismatch: quota"):
            sync.verify_staged_report(report, pinned, recommendations, quota + b" ")
        report["diff_summary"]["gamemaster"]["duplicate_additions"] = ["swalotm"]
        with self.assertRaisesRegex(ValueError, "require review"):
            sync.verify_staged_report(report, pinned, recommendations, quota)

    def test_quota_write_failure_restores_all_previous_artifacts(self):
        pin = "a" * 40
        with tempfile.TemporaryDirectory() as tmp:
            files = [Path(tmp) / name for name in ("pins.py", "moves.json", "quota.json")]
            old = [b"old pinned data\r\n", b"old moves\r\n", b"old scores\r\n"]
            for path, data in zip(files, old):
                path.write_bytes(data)
            payloads = (f"COMMIT = '{pin}'\n",
                        json.dumps({"schema":1,"league":"great","moves":{},"source_commit":pin}),
                        sync.render_quota_candidate(pin, {
                            league: json.dumps([{"speciesId":f"p{i}","score":80} for i in range(100)]).encode()
                            for league in sync.RANKING_FILES
                        }, "")[0])
            result = dict(changed=True, game_changed=True, recommendations_changed=True, quota_changed=True,
                          quota_counts={"normal_gl":100,"mega_gl":100},
                          source_repo=sync.PVP_REPO, source_url=f"https://github.com/{sync.PVP_REPO}/commit/{pin}",
                          commit=pin, commit_date="", commit_message="", updated_at="", recommended_count=0, audit={},
                          diff_summary={"gamemaster":{"available":True}},
                          kingambit_has_kowtow_cleave=False, kingambit_recommended=None,
                          clefable_has_mystical_fire=False, clefable_recommended=None,
                          **dict(zip(("snapshot_content","recommendations_content","quota_content"),payloads)))
            original_replace = Path.replace
            def fail_last(src, dest):
                if dest == files[2]:
                    self.assertEqual(files[0].read_bytes(), payloads[0].encode())
                    self.assertEqual(files[1].read_bytes(), payloads[1].encode())
                    raise OSError("injected last rename failure")
                return original_replace(src, dest)
            with patch.multiple(sync, SNAPSHOT=files[0], RECOMMENDATIONS=files[1], QUOTA=files[2]), \
                 patch.object(sync, "candidate", return_value=result), \
                 patch.object(Path, "replace", fail_last), patch("builtins.print") as output:
                self.assertEqual(sync.main(["--force","--apply"]),1)
            report = json.loads(output.call_args[0][0])
            self.assertEqual(report["failure_stage"], "apply_stage")
            self.assertIn("injected last rename failure", report["error"])
            self.assertTrue(report["previous_preserved"])
            self.assertEqual([path.read_bytes() for path in files], old)
            self.assertEqual(set(Path(tmp).iterdir()), set(files))

    def test_ics_utc_jst_and_folding(self):
        ics = (b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\n"
               b"SUMMARY:Community\r\n Day\r\n"
               b"DTSTART:20261121T050000Z\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n")
        events = sync.read_event_starts(ics)
        self.assertEqual(events[0]["name"], "CommunityDay")
        starts = sync.relevant_events(events, datetime(2026, 11, 21, 6, tzinfo=timezone.utc))
        self.assertEqual(starts[0]["start_jst"], "2026-11-21T14:00:00+09:00")

    def test_day_and_long_season(self):
        ics = (b"BEGIN:VCALENDAR\nBEGIN:VEVENT\nSUMMARY:Season\n"
               b"DTSTART;VALUE=DATE:20260901\n"
               b"DTEND;VALUE=DATE:20261201\nEND:VEVENT\nEND:VCALENDAR")
        events = sync.read_event_starts(ics)
        self.assertFalse(sync.relevant_events(events, datetime(2026, 10, 13, tzinfo=timezone.utc)))
        self.assertTrue(sync.relevant_events(events, datetime(2026, 8, 31, tzinfo=timezone.utc)))

    def test_weekly_fallback_and_force(self):
        tuesday = datetime(2026, 11, 24, 4, tzinfo=timezone.utc)
        self.assertFalse(sync.eligible(tuesday, [])[0])
        self.assertTrue(sync.eligible(tuesday, [], force=True)[0])
        monday = datetime(2026, 11, 23, 4, tzinfo=timezone.utc)
        self.assertTrue(sync.eligible(monday, [])[0])

    def test_invalid_ics_does_not_pass(self):
        with self.assertRaises(ValueError):
            sync.read_event_starts(b"not an ICS")

    def test_recommendation_is_validated_and_excludes_unreleased_and_duplicates(self):
        pokemon = []
        for i in range(101):
            pokemon.append({"speciesId": f"test{i}", "fastMoves": ["FAST"],
                            "chargedMoves": ["ONE", "TWO"], "tags": [], "released": True})
        pokemon.append({"speciesId": "future_mon", "fastMoves": ["FAST"],
                        "chargedMoves": ["ONE", "TWO"], "tags": [], "released": False})
        pokemon.append({"speciesId": "tagged_unrel", "fastMoves": ["FAST"],
                        "chargedMoves": ["ONE", "TWO"], "tags": ["unreleased"], "released": True})
        pokemon.append({"speciesId": "swalotm", "fastMoves": ["FAST"],
                        "chargedMoves": ["ONE", "TWO"], "tags": ["duplicate", "duplicateeuic"], "released": True})
        gm = {"pokemon": pokemon}
        rankings = [{"speciesId": f"test{i}", "moveset": ["FAST", "ONE", "TWO"]}
                    for i in range(101)]
        rankings.append({"speciesId": "future_mon", "moveset": ["FAST", "ONE", "TWO"]})
        rankings.append({"speciesId": "tagged_unrel", "moveset": ["FAST", "ONE", "TWO"]})
        rankings.append({"speciesId": "swalotm", "moveset": ["FAST", "ONE", "TWO"]})
        ranks, audit = sync.load_recommended_with_audit(json.dumps(rankings).encode(), gm)
        self.assertEqual(len(ranks), 101)
        self.assertNotIn("future_mon", ranks)
        self.assertNotIn("tagged_unrel", ranks)
        self.assertNotIn("swalotm", ranks)
        self.assertEqual(audit["excluded_unreleased"], ["future_mon", "tagged_unrel"])
        self.assertEqual(audit["excluded_duplicates"], ["swalotm"])
        rankings[0]["moveset"] = ["FAST", "ONE", "NOT_LEGAL"]
        ranks2, audit2 = sync.load_recommended_with_audit(json.dumps(rankings).encode(), gm)
        self.assertEqual(len(ranks2), 100)
        self.assertEqual(audit2["excluded_illegal_count"], 1)

    def test_single_charged_recommendations_use_current_great_league_pool(self):
        from pvpoke_app_catalog import enrich_catalog
        from pvpoke_batch_v2 import charged_move_pool

        baseline = {
            f"test{i}": ("FAST", ["ONE", "TWO"], [], None, ["FAST", "ONE", "TWO"])
            for i in range(100)
        }
        accepted = {
            "pyukumuku": ("SOAK", ["MIRROR_COAT"], [], None, ["SOAK", "MIRROR_COAT"]),
            "explicit_empty": ("FAST", ["ONE"], [], None, ["FAST", "ONE", ""]),
            "add_return_too_high": ("FAST", ["ONE"], ["shadoweligible"], 1501, ["FAST", "ONE"]),
            "add_return_exact_cap": ("FAST", ["ONE"], ["shadoweligible"], 1500, ["FAST", "ONE", "RETURN"]),
            "shadow_two": ("FAST", ["ONE"], ["shadow"], None, ["FAST", "ONE", "FRUSTRATION"]),
            "shadow_frustration_only": ("FAST", [], ["shadow"], None, ["FAST", "FRUSTRATION"]),
        }
        illegal = {
            "multi_move_omitted": ("FAST", ["ONE", "TWO"], [], None, ["FAST", "ONE"]),
            "multi_move_explicit_empty": ("FAST", ["ONE", "TWO"], [], None, ["FAST", "ONE", ""]),
            "duplicate_charge": ("FAST", ["ONE"], [], None, ["FAST", "ONE", "ONE"]),
            "unknown_fast": ("FAST", ["ONE"], [], None, ["BAD", "ONE"]),
            "unknown_charge": ("FAST", ["ONE"], [], None, ["FAST", "BAD"]),
            "shadow_omitted": ("FAST", ["ONE"], ["shadow"], None, ["FAST", "ONE"]),
            "return_omitted": ("FAST", ["ONE"], ["shadoweligible"], 1500, ["FAST", "ONE", ""]),
            "return_too_high": ("FAST", ["ONE"], ["shadoweligible"], 1501, ["FAST", "ONE", "RETURN"]),
            "return_missing_level25_cp": ("FAST", ["ONE"], ["shadoweligible"], None, ["FAST", "ONE", "RETURN"]),
            "bad_first_charge": ("FAST", ["ONE"], [], None, ["FAST", "", "ONE"]),
            "null_second_charge": ("FAST", ["ONE"], [], None, ["FAST", "ONE", None]),
            "dict_second_charge": ("FAST", ["ONE"], [], None, ["FAST", "ONE", {}]),
            "not_array": ("FAST", ["ONE"], [], None, "FAST,ONE"),
            "four_slots": ("FAST", ["ONE"], [], None, ["FAST", "ONE", "", ""]),
        }
        excluded = {
            "unreleased_single": ("FAST", ["ONE"], ["unreleased"], None, ["FAST", "ONE"]),
            "duplicate_species_single": ("FAST", ["ONE"], ["duplicate"], None, ["FAST", "ONE"]),
        }
        species = {}
        rankings = []
        for sid, (fast, charges, tags, level25_cp, moves) in (baseline | accepted | illegal | excluded).items():
            species[sid] = {"speciesId": sid, "speciesName": sid, "dex": 771 if sid == "pyukumuku" else None,
                            "fastMoves": [fast], "chargedMoves": charges, "tags": tags}
            if level25_cp is not None:
                species[sid]["level25CP"] = level25_cp
            rankings.append({"speciesId": sid, "moveset": moves})

        recommended, audit = sync.load_recommended_with_audit(
            json.dumps(rankings).encode(), {"pokemon": list(species.values())})
        self.assertEqual(set(recommended), baseline.keys() | accepted.keys())
        self.assertEqual(audit["excluded_illegal_count"], len(illegal))
        self.assertEqual(audit["excluded_unreleased"], ["unreleased_single"])
        self.assertEqual(audit["excluded_duplicates"], ["duplicate_species_single"])
        for sid, fixture in accepted.items():
            moves = fixture[-1]
            with self.subTest(sid=sid):
                self.assertEqual(recommended[sid], moves if len(moves) == 3 else [*moves, ""])
        self.assertEqual(recommended["test0"], ["FAST", "ONE", "TWO"])

        # Exercise the real catalog reader against the updater's serialized moves.
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "data" / "pvpoke_recommended_moves.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"schema": 1, "league": "great", "moves": recommended,
                                        "source_commit": "a" * 40}), encoding="utf-8")
            catalog = {sid: {"name": species[sid]["speciesName"], "fastMoves": species[sid]["fastMoves"],
                             "chargedMoves": charged_move_pool(species[sid])} for sid in accepted}
            with patch("pvpoke_app_catalog.__file__", str(Path(tmp) / "pvpoke_app_catalog.py")):
                enrich_catalog(catalog, {sid: species[sid] for sid in accepted})
        for sid in accepted:
            with self.subTest(catalog=sid):
                self.assertEqual(catalog[sid]["default_moves"],
                                 dict(zip(("fast", "charged1", "charged2"), recommended[sid])))
                self.assertEqual(catalog[sid]["default_moves_source"], "PvPoke GL overall / " + "a" * 12)

    def test_diff_gamemaster_flags_released_moves_and_unreleased_changes(self):
        old_gm = {
            "moves": [{"moveId": "FAIRY_WIND", "power": 3}, {"moveId": "MYSTICAL_FIRE", "power": 60}],
            "pokemon": [
                {"speciesId": "clefable", "released": True, "tags": [], "fastMoves": ["FAIRY_WIND"], "chargedMoves": ["MOONBLAST"]},
                {"speciesId": "secret_mon", "released": False, "tags": ["unreleased"], "fastMoves": ["FAIRY_WIND"], "chargedMoves": ["MOONBLAST"]},
            ],
        }
        new_gm = {
            "moves": [{"moveId": "FAIRY_WIND", "power": 3}, {"moveId": "MYSTICAL_FIRE", "power": 60}, {"moveId": "NEW_MOVE", "power": 50}],
            "pokemon": [
                {"speciesId": "clefable", "released": True, "tags": [], "fastMoves": ["FAIRY_WIND"], "chargedMoves": ["MOONBLAST", "MYSTICAL_FIRE"]},
                {"speciesId": "secret_mon", "released": False, "tags": ["unreleased"], "fastMoves": ["FAIRY_WIND"], "chargedMoves": ["MOONBLAST", "NEW_MOVE"]},
                {"speciesId": "swalotm", "released": True, "tags": ["duplicate"], "fastMoves": ["FAIRY_WIND"], "chargedMoves": ["MOONBLAST"]},
            ],
        }
        diff = sync.diff_gamemaster(old_gm, new_gm)
        self.assertTrue(diff["available"])
        self.assertEqual(diff["added_moves"], ["NEW_MOVE"])
        self.assertEqual(diff["species_move_additions_count"], 1)
        self.assertEqual(diff["species_move_additions_sample"][0]["species"], "clefable")
        self.assertEqual(diff["species_move_additions_sample"][0]["charged"], ["MYSTICAL_FIRE"])
        self.assertEqual(len(diff["unreleased_changes"]), 1)
        self.assertEqual(diff["unreleased_changes"][0]["species"], "secret_mon")
        self.assertEqual(diff["duplicate_additions"], ["swalotm"])

    def test_pins_are_replaced_only_at_known_locations(self):
        original = """SOURCE_REPO = 'pvpoke/pvpoke'
COMMIT = '1111111111111111111111111111111111111111'
SOURCE_UPDATED_AT = '2026-11-01T00:00:00Z'
FILES = {
    'gamemaster.json': ('data/gamemaster.json', 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'),
    'Pokemon.js': ('js/pokemon/Pokemon.js', 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb'),
}
"""
        changed = sync.updated_snapshot(
            original, "2" * 40,
            {"gamemaster.json": "c" * 64, "Pokemon.js": "d" * 64},
            updated_at="2026-12-08T18:37:35Z",
        )
        self.assertIn("'gamemaster.json': ('data/gamemaster.json', '" + "c" * 64, changed)
        self.assertIn("COMMIT = '" + "2" * 40 + "'", changed)
        self.assertIn("SOURCE_UPDATED_AT = '2026-12-08T18:37:35Z'", changed)
        with self.assertRaises(ValueError):
            sync.updated_snapshot("COMMIT = 0", "2" * 40, {"gamemaster.json": "c" * 64,
                                                            "Pokemon.js": "d" * 64})

    def test_explicit_pin_rejects_mismatched_metadata_before_fetching_or_writing(self):
        wanted = "a" * 40
        wrong = "b" * 40
        metadata = json.dumps({
            "sha": wrong, "commit": {"message": "Different valid revision"}
        }).encode()
        fetch = MagicMock(side_effect=[metadata, RuntimeError("unexpected raw request")])
        real_candidate = sync.candidate

        with tempfile.TemporaryDirectory() as tmp:
            snap = Path(tmp) / "snapshot.py"
            rec = Path(tmp) / "moves.json"
            old_snap = f"COMMIT = '{wanted}'\n".encode()
            old_rec = b'{"moves": {}}\n'
            snap.write_bytes(old_snap)
            rec.write_bytes(old_rec)
            with patch.object(sync, "SNAPSHOT", snap), \
                 patch.object(sync, "RECOMMENDATIONS", rec), \
                 patch.object(sync, "candidate", side_effect=lambda now, **kw:
                              real_candidate(now, fetch=fetch, **kw)), \
                 patch("builtins.print") as mock_print:
                self.assertEqual(sync.main(["--force", "--apply", "--commit", wanted]), 1)

            report = json.loads(mock_print.call_args[0][0])
            self.assertEqual(report["failure_stage"], "upstream_fetch_or_validate")
            self.assertIn("does not match requested pin", report["error"])
            self.assertTrue(report["previous_preserved"])
            self.assertEqual(snap.read_bytes(), old_snap)
            self.assertEqual(rec.read_bytes(), old_rec)
            fetch.assert_called_once_with(sync.PVP_COMMIT_API.format(commit=wanted))

    def test_failed_sync_surfaces_diagnostics_and_preserves_old_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            snap_file = tmp_path / "pvpoke_data_snapshot.py"
            rec_file = tmp_path / "pvpoke_recommended_moves.json"
            summary_file = tmp_path / "summary.md"
            old_snap = "COMMIT = '797820327642f49deb8e9706492090ccac680bc7'\n"
            old_rec = '{"schema":1,"league":"great","moves":{"clefable":["FAIRY_WIND","MOONBLAST","METEOR_MASH"]}}\n'
            snap_file.write_text(old_snap, encoding="utf-8")
            rec_file.write_text(old_rec, encoding="utf-8")

            with patch.object(sync, "SNAPSHOT", snap_file), \
                 patch.object(sync, "RECOMMENDATIONS", rec_file), \
                 patch.object(sync, "candidate", side_effect=ValueError("Simulated upstream schema break")), \
                 patch("builtins.print") as mock_print:
                rc = sync.main(["--force", "--apply", "--now", "2026-12-14T06:00:00+00:00",
                                "--summary-out", str(summary_file)])
            self.assertEqual(rc, 1)
            report = json.loads(mock_print.call_args[0][0])
            self.assertEqual(report["status"], "failed")
            self.assertEqual(report["failure_stage"], "upstream_fetch_or_validate")
            self.assertTrue(report["previous_preserved"])
            self.assertIn("Simulated upstream schema break", report["error"])
            self.assertEqual(snap_file.read_text(encoding="utf-8"), old_snap)
            self.assertEqual(rec_file.read_text(encoding="utf-8"), old_rec)
            md = summary_file.read_text(encoding="utf-8")
            self.assertIn("failed", md)
            self.assertIn("旧版維持: `yes`", md)

    def test_install_snapshot_preserves_existing_file_on_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "runtime"
            seed = Path(tmp) / "empty_seed"
            target.mkdir()
            existing_gm = b'{"old":"good"}'
            (target / "gamemaster.json").write_bytes(existing_gm)
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                snapshot.install_snapshot(target, fetch=lambda _url: b'{"corrupted":true}',
                                          refresh=True, seed=seed)
            self.assertEqual((target / "gamemaster.json").read_bytes(), existing_gm)

    def test_download_authorization_header(self):
        mock_response = MagicMock()
        mock_response.read.return_value = b'{"ok": true}'
        mock_response.__enter__.return_value = mock_response

        with patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen, \
             patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_secret_test_token"}):
            sync.download("https://api.github.com/repos/pvpoke/pvpoke/commits/master")
            req = mock_urlopen.call_args[0][0]
            self.assertEqual(req.headers.get("Authorization"), "Bearer ghp_secret_test_token")

        with patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen, \
             patch.dict("os.environ", {}, clear=True):
            sync.download("https://api.github.com/repos/pvpoke/pvpoke/commits/master")
            req = mock_urlopen.call_args[0][0]
            self.assertIsNone(req.headers.get("Authorization"))

        with patch("urllib.request.urlopen", return_value=mock_response) as mock_urlopen, \
             patch.dict("os.environ", {"GITHUB_TOKEN": "ghp_secret_test_token"}):
            sync.download("https://raw.githubusercontent.com/test.json")
            req = mock_urlopen.call_args[0][0]
            self.assertIsNone(req.headers.get("Authorization"))


if __name__ == "__main__":
    unittest.main()
