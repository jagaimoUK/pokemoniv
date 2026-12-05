#!/usr/bin/env python3
"""Propose a reproducible reference meta update from a reviewed PvPoke commit."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlencode

from pvpoke_event_sync import PVP_RAW, download, validate_gm


MANIFEST = Path(__file__).resolve().parents[1] / "data/pvpoke_meta_investment_reference.json"
LEAGUE_GROUPS = {"great": ("great", "GL"), "great_mega": ("megagreat", "Mega GL")}
COMMIT = re.compile(r"[a-f0-9]{40}")


def snapshot(commit):
    files = {}
    raw = {}
    for name, path in (("gamemaster.json", "data/gamemaster.json"), ("Pokemon.js", "js/pokemon/Pokemon.js")):
        raw[name] = download(PVP_RAW.format(commit=commit, path=path))
        files[name] = [path, hashlib.sha256(raw[name]).hexdigest()]
    validated = validate_gm(raw["gamemaster.json"], raw["Pokemon.js"])
    return {"commit": commit, "files": files}, validated


def group(commit, group_id, label, season, species):
    path = f"data/groups/{group_id}.json"
    raw = download(PVP_RAW.format(commit=commit, path=path))
    query = urlencode({"sha": commit, "path": "src/" + path, "per_page": 1})
    history = json.loads(download("https://api.github.com/repos/pvpoke/pvpoke/commits?" + query))
    updated = history[0]["commit"]["committer"]["date"]
    opponents = []
    for entry in json.loads(raw):
        sid = entry["speciesId"]
        pokemon = species.get(sid)
        charged = entry["chargedMoves"]
        if not pokemon or entry["fastMove"] not in pokemon["fastMoves"] or not 1 <= len(charged) <= 3:
            raise ValueError("Group does not match the pinned GameMaster: " + sid)
        main_pool = set(pokemon["chargedMoves"]) | {"RETURN", "FRUSTRATION"}
        if (any(move not in main_pool for move in charged[:2])
                or (len(charged) == 3 and charged[2] not in pokemon.get("extraChargedMoves", []))):
            raise ValueError("Group moves do not match the pinned GameMaster: " + sid)
        row = {"species": sid, "fast": entry["fastMove"],
               **dict(zip(("charged1", "charged2", "charged3"), charged))}
        if "ivs" in entry:
            row.update(dict(zip(("atk", "def", "hp"), entry["ivs"], strict=True)))
        if "level" in entry:
            row["level_override"] = entry["level"]
        opponents.append(row)
    if not opponents:
        raise ValueError("Upstream group has no opponents: " + group_id)
    return {
        "name": f"PvPoke {season} {label}", "updated_at": datetime.fromisoformat(updated).isoformat(),
        "source_url": f"https://github.com/pvpoke/pvpoke/blob/{commit}/src/{path}",
        "source_sha256": hashlib.sha256(raw).hexdigest(), "opponents": opponents,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit", help="Reviewed 40-character upstream commit")
    parser.add_argument("--season")
    parser.add_argument("--starts-at")
    parser.add_argument("--ends-at")
    parser.add_argument("--rules-source")
    parser.add_argument("--apply", action="store_true", help="Write the new manifest in this checkout")
    args = parser.parse_args()
    if not COMMIT.fullmatch(args.commit):
        parser.error("Use a complete lowercase upstream commit SHA")
    season_args = (args.season, args.starts_at, args.ends_at, args.rules_source)
    if any(season_args) and not all(season_args):
        parser.error("Supply all four season fields when changing seasons")
    current = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if args.season:
        start, end = (datetime.fromisoformat(value) for value in (args.starts_at, args.ends_at))
        if start.tzinfo is None or end.tzinfo is None or start >= end:
            parser.error("Season timestamps must include timezone offsets and start before end")
        if not args.rules_source.startswith("https://pokemongo.com/"):
            parser.error("Use the official Pokémon GO rules URL")
        current.update(season=args.season, season_starts_at=start.isoformat(),
                       season_ends_at=end.isoformat(), rules_source=args.rules_source)
    proposed, gm = snapshot(args.commit)
    species = {mon["speciesId"]: mon for mon in gm["pokemon"]}
    if proposed["commit"] != current["current"]["commit"]:
        current["previous"] = current["current"]
    current["current"] = proposed
    current["leagues"] = {league: group(args.commit, group_id, label, current["season"], species)
                          for league, (group_id, label) in LEAGUE_GROUPS.items()}
    for league, entry in current["leagues"].items():
        print(league, entry["updated_at"], len(entry["opponents"]), entry["source_sha256"])
    if args.apply:
        MANIFEST.write_text(json.dumps(current, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
