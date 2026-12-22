"""Pinned, league-specific PvPoke reference data for investment estimates."""
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
import os
from pathlib import Path
from types import SimpleNamespace

from pvpoke_app_catalog import enrich_catalog
import pvpoke_batch_v2 as engine
from pvpoke_calculation_version import calculation_version
from pvpoke_data_snapshot import install_snapshot
from pvpoke_flashcards import public_catalog
from pvpoke_mega import base_species_id
from pvpoke_party_core import digest


MANIFEST = Path(__file__).with_name("data") / "pvpoke_meta_investment_reference.json"
RUNTIME_SEED = MANIFEST.parent / "pvpoke_investment_runtime"
REFERENCE = "investment-reference:"
MOVE_FIELDS = (
    "type", "power", "energy", "energyGain", "cooldown", "buffs", "buffTarget", "buffApplyChance",
)


@lru_cache(maxsize=1)
def manifest():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def reference_entry(league):
    source = manifest()
    entry = source["leagues"][league]
    now = datetime.now(timezone.utc)
    end = datetime.fromisoformat(source["season_ends_at"])
    start = datetime.fromisoformat(source["season_starts_at"])
    published = datetime.fromisoformat(entry["updated_at"])
    active = start <= now < end and published <= now
    return {
        **entry, "id": REFERENCE + league, "league": league, "cp": 1500,
        "source": "pvpoke_reference", "season": source["season"], "current": active,
        "rules_source": source["rules_source"],
        "freshness": ("現行シーズンの参照メタ" if active else "対象シーズン外の参照メタ"),
        "rows": len(entry["opponents"]), "sha256": digest([league, entry]),
        "observation_start_floor": start.date().isoformat(),
        "observation_end_ceiling": (end - timedelta(microseconds=1)).date().isoformat(),
    }


def seed_snapshots(fetch):
    """Called during image build; runtime never downloads in bundled-only mode."""
    source = manifest()
    for mode in ("current", "previous"):
        snapshot = source[mode]
        install_snapshot(RUNTIME_SEED / snapshot["commit"], fetch,
                         commit=snapshot["commit"], files=snapshot["files"])


def _missing_bundled_reference(_url):
    raise OSError("Pinned investment reference is missing or invalid")


def _open_snapshot(snapshot, work, fetch):
    commit = snapshot["commit"]
    data = work / "meta_investment_data" / commit
    if os.environ.get("PVP_META_INVESTMENT_BUNDLED_ONLY") == "1":
        fetch = _missing_bundled_reference
    install_snapshot(data, fetch, commit=commit, files=snapshot["files"],
                     seed=RUNTIME_SEED / commit)
    return data


@lru_cache(maxsize=1)
def load_context(work):
    """Build an isolated catalog from the pinned reference, without changing the app's data."""
    snapshot = manifest()["current"]
    data = _open_snapshot(snapshot, work, engine.urlget)
    gm, cpms, species = engine.read_game_data(data)
    catalog = {sid: {**row, "chargedMoves": engine.charged_move_pool(row)}
               for sid, row in species.items()}
    enrich_catalog(catalog, species)
    game = SimpleNamespace(
        DATA=data, HEADER=engine.HEADER, CP_CAP=engine.CP_CAP,
        MAX_LEVEL=engine.MAX_LEVEL, optimize=engine.optimize, master=gm,
        moves={move["moveId"]: move for move in gm["moves"]},
        source_version=snapshot["commit"], source_timestamp=gm.get("timestamp"),
    )
    return catalog, species, cpms, game


@lru_cache(maxsize=1)
def previous_moves(work):
    snapshot = manifest()["previous"]
    data = _open_snapshot(snapshot, work, engine.urlget)
    gm = json.loads((data / "gamemaster.json").read_text(encoding="utf-8"))
    return snapshot["commit"], {move["moveId"]: move for move in gm["moves"]}


def catalog_response(work, leagues, existing_presets, limits):
    catalog, _, _, game = load_context(work)
    labels = public_catalog().get("moves", {})
    variants = []
    for league in leagues:
        reference = reference_entry(league)
        variants.append({key: value for key, value in reference.items() if key != "opponents"})
    return {
        "species": {sid: {key: row.get(key) for key in (
            "name_ja", "aliases", "fastMoves", "chargedMoves", "extraChargedMoves",
            "defaultMoves", "default_moves",
        )} | {"name": row.get("speciesName"), "base_species": base_species_id(sid)}
            for sid, row in catalog.items() if row.get("released") is not False},
        "moves": {mid: {"name": move.get("name"), "name_ja": labels.get(mid, {}).get("ja")}
                  for mid, move in game.moves.items()},
        "meta": variants + existing_presets,
        "game_data_version": game.source_version,
        "calculation_version": calculation_version(game.DATA),
        "limits": limits,
    }
