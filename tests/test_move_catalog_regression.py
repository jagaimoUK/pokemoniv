"""Regression tests: added moves appear in both Selection and Party catalogs & recommendations."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pvpoke_app_catalog as catalog_mod
import pvpoke_data_snapshot as snapshot_mod
import pvpoke_meta_presets as meta_presets
import pvpoke_web as web


def _synthetic_gm(include_mystical_fire=True):
    clefable_charged = ["MOONBLAST", "METEOR_MASH", "PSYCHIC"]
    if include_mystical_fire:
        clefable_charged.append("MYSTICAL_FIRE")
    return {
        "timestamp": "2026-12-08 18:37:35",
        "moves": [
            {"moveId": "FAIRY_WIND", "name": "Fairy Wind", "type": "fairy", "power": 3, "energyGain": 9, "cooldown": 1000},
            {"moveId": "MOONBLAST", "name": "Moonblast", "type": "fairy", "power": 110, "energy": 60, "cooldown": 500},
            {"moveId": "METEOR_MASH", "name": "Meteor Mash", "type": "steel", "power": 100, "energy": 50, "cooldown": 500},
            {"moveId": "PSYCHIC", "name": "Psychic", "type": "psychic", "power": 75, "energy": 55, "cooldown": 500},
            {"moveId": "MYSTICAL_FIRE", "name": "Mystical Fire", "type": "fire", "power": 60, "energy": 45, "cooldown": 500},
        ],
        "pokemon": [
            {
                "dex": 36,
                "speciesId": "clefable",
                "speciesName": "Clefable",
                "baseStats": {"atk": 178, "def": 162, "hp": 216},
                "types": ["fairy", "none"],
                "fastMoves": ["FAIRY_WIND"],
                "chargedMoves": clefable_charged,
                "tags": [],
                "released": True,
            },
        ],
    }


class MoveCatalogRegressionTests(unittest.TestCase):
    def test_bundled_recommendations_and_snapshot_metadata(self):
        meta = snapshot_mod.snapshot_metadata()
        self.assertEqual(meta["source_repo"], "pvpoke/pvpoke")
        self.assertEqual(meta["source_commit"], "551be0ea72262a7902443c76a31bfe6677c71525")
        self.assertEqual(meta["source_updated_at"], "2026-12-08T18:37:35Z")

        rec_path = ROOT / "data" / "pvpoke_recommended_moves.json"
        self.assertTrue(rec_path.is_file(), "Verified recommendations JSON must be committed")
        raw = json.loads(rec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema"], 1)
        self.assertEqual(raw["league"], "great")
        self.assertEqual(raw["source_commit"], meta["source_commit"])
        self.assertEqual(raw["source_commit_date"], meta["source_updated_at"])
        self.assertTrue(raw.get("updated_at"))
        self.assertTrue(raw.get("diff_summary"))
        self.assertEqual(raw["audit"]["excluded_unreleased"], [])
        self.assertEqual(raw["audit"]["excluded_duplicates"], [])
        self.assertEqual(raw["moves"]["clefable"], ["FAIRY_WIND", "MYSTICAL_FIRE", "MOONBLAST"])
        self.assertEqual(raw["moves"]["kingambit"], ["LOW_KICK", "KOWTOW_CLEAVE", "IRON_HEAD"])
        self.assertNotIn("swalotm", raw["moves"])

    def test_added_move_appears_in_both_selection_and_party_candidates(self):
        gm = _synthetic_gm(include_mystical_fire=True)
        species = {p["speciesId"]: p for p in gm["pokemon"]}
        cpms = [0.094] * 100

        saved_catalog = dict(web.CATALOG)
        try:
            with patch.object(web, "configure_engine"), \
                 patch.object(web.engine, "game_data", return_value=(gm, cpms, species)), \
                 patch.object(web.meta_variants, "start"):
                web.load_catalog()

            self.assertTrue(web.CATALOG["ready"])
            # 1) Selection side: /api/catalog payload, default moves, normalize_pokemon, meta preset validation
            clef = web.CATALOG["species"]["clefable"]
            self.assertIn("MYSTICAL_FIRE", clef["chargedMoves"])
            self.assertEqual(clef["default_moves"], {
                "fast": "FAIRY_WIND",
                "charged1": "MYSTICAL_FIRE",
                "charged2": "MOONBLAST",
            })
            self.assertEqual(web.CATALOG["moves"]["MYSTICAL_FIRE"]["name_ja"], "マジカルフレイム")
            self.assertEqual(web.CATALOG["moves"]["MYSTICAL_FIRE"]["name"], "Mystical Fire")
            self.assertEqual(web.CATALOG["game_data_meta"]["recommendations_status"], "ok")

            normalized = web.normalize_pokemon(
                {"species": "clefable", "fast": "FAIRY_WIND", "charged1": "MYSTICAL_FIRE", "charged2": "MOONBLAST"},
                web.CATALOG["species"], "候補",
            )
            self.assertEqual(normalized, ["clefable", "FAIRY_WIND", "MYSTICAL_FIRE", "MOONBLAST"])

            # Meta preset save accepts the newly added move without breaking existing presets.
            with tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp) / "work"
                with patch.dict(os.environ, {"PVP_ARCHIVE_DIR": tmp}):
                    csv_text = "clefable,FAIRY_WIND,MYSTICAL_FIRE,MOONBLAST\n"
                    res = meta_presets.save(work, {
                        "action": "create",
                        "name": "今季ピクシー確認",
                        "csv": csv_text,
                        "revision": meta_presets.listing(work)["revision"],
                        "expected_sha256": web.meta_live.digest(csv_text),
                    }, species)
                    self.assertTrue(res["saved_id"].startswith("custom:"))

            # 2) Party side: pvpoke_party_input.js resolves Japanese/English move names and selects default move
            node_probe = (
                "const assert=require('assert');"
                "const p=require('./pvpoke_party_input.js');"
                "const data=JSON.parse(process.argv[1]);"
                "const clef=data.species.clefable;"
                "const def=p.partyDefaultMoves(clef,'clefable');"
                "assert.deepEqual(def.moves,{fast:'FAIRY_WIND',charged1:'MYSTICAL_FIRE',charged2:'MOONBLAST'});"
                "assert.equal(def.source,'recommended');"
                "assert.equal(p.resolvePartyMove('マジカルフレイム',clef.chargedMoves,data.moves),'MYSTICAL_FIRE');"
                "assert.equal(p.resolvePartyMove('Mystical Fire',clef.chargedMoves,data.moves),'MYSTICAL_FIRE');"
                "assert.equal(p.partyMoveLabel('MYSTICAL_FIRE',data.moves),'マジカルフレイム');"
            )
            payload_json = json.dumps({
                "species": web.CATALOG["species"],
                "moves": web.CATALOG["moves"],
            }, ensure_ascii=False)
            proc = subprocess.run(
                ["node", "-e", node_probe, payload_json],
                cwd=str(ROOT), capture_output=True, text=True, check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)
        finally:
            web.CATALOG.clear()
            web.CATALOG.update(saved_catalog)

    def test_corrupt_recommendations_falls_back_cleanly_and_reports_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "data" / "pvpoke_recommended_moves.json"
            bad.parent.mkdir(parents=True)
            bad.write_text("{corrupt json", encoding="utf-8")
            fake_mod_file = Path(tmp) / "pvpoke_app_catalog.py"
            with patch.object(catalog_mod, "__file__", str(fake_mod_file)):
                info = catalog_mod.load_pvpoke_gl_update_info()
                self.assertEqual(info["status"], "fallback_invalid")
                self.assertEqual(info["moves"], {})
                self.assertTrue(info["error"])
                # Fallback to pinned GL_MOVES still populates legal defaults.
                gm = _synthetic_gm(include_mystical_fire=False)
                species = {p["speciesId"]: p for p in gm["pokemon"]}
                payload = {
                    "clefable": {
                        "name": "Clefable",
                        "dex": 36,
                        "fastMoves": ["FAIRY_WIND"],
                        "chargedMoves": ["MOONBLAST", "METEOR_MASH", "PSYCHIC"],
                        "tags": [],
                    }
                }
                catalog_mod.enrich_catalog(payload, species)
                self.assertEqual(payload["clefable"]["default_moves"], {
                    "fast": "FAIRY_WIND",
                    "charged1": "MOONBLAST",
                    "charged2": "METEOR_MASH",
                })


if __name__ == "__main__":
    unittest.main()
