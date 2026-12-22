#!/usr/bin/env python3
"""Validate an explicit, reviewed PvPoke commit; preview unless --apply is used."""

import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from urllib.parse import urlencode, urlsplit

from pvpoke_event_sync import PVP_RAW, download, is_duplicate_species, is_unreleased_species, validate_gm


MANIFEST = Path(__file__).resolve().parents[1] / "data/pvpoke_meta_investment_reference.json"
LEAGUE_GROUPS = {"great": ("great", "GL"), "great_mega": ("megagreat", "Mega GL")}
COMMIT = re.compile(r"[a-f0-9]{40}")
SPECIES = re.compile(r"[a-z0-9_]{1,100}")
MOVE = re.compile(r"[A-Z0-9_]{1,64}")


def strict_json(data):
    def fields(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"Duplicate JSON key: {key}")
            result[key] = value
        return result

    def invalid(_value):
        raise ValueError("Non-finite JSON number")

    return json.loads(data, object_pairs_hook=fields, parse_constant=invalid)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Metadata timestamp is missing")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("Metadata timestamp requires a timezone")
    return parsed


def snapshot(commit):
    files = {}
    raw = {}
    for name, path in (("gamemaster.json", "data/gamemaster.json"), ("Pokemon.js", "js/pokemon/Pokemon.js")):
        raw[name] = download(PVP_RAW.format(commit=commit, path=path))
        files[name] = [path, hashlib.sha256(raw[name]).hexdigest()]
    gm = strict_json(raw["gamemaster.json"])
    validated = validate_gm(raw["gamemaster.json"], raw["Pokemon.js"])
    for mon in gm["pokemon"]:
        sid = mon["speciesId"]
        if not isinstance(sid, str) or not SPECIES.fullmatch(sid):
            raise ValueError("Malformed GameMaster species ID")
        if is_duplicate_species(mon):
            raise ValueError("Duplicate-form GameMaster species: " + sid)
    return {"commit": commit, "files": files}, validated


def group(commit, group_id, label, season, species):
    path = f"data/groups/{group_id}.json"
    raw = download(PVP_RAW.format(commit=commit, path=path))
    rows = strict_json(raw)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Upstream league group is missing or empty: " + group_id)
    query = urlencode({"sha": commit, "path": "src/" + path, "per_page": 1})
    history = strict_json(download("https://api.github.com/repos/pvpoke/pvpoke/commits?" + query))
    if not isinstance(history, list) or not history or not isinstance(history[0], dict):
        raise ValueError("Upstream league metadata unavailable: " + group_id)
    source_commit = history[0].get("sha")
    if not isinstance(source_commit, str) or not COMMIT.fullmatch(source_commit):
        raise ValueError("Upstream league metadata is missing a commit: " + group_id)
    updated = timestamp(history[0]["commit"]["committer"]["date"])
    opponents, exact_rows = [], set()
    for entry in rows:
        sid = entry["speciesId"]
        fast = entry["fastMove"]
        charged = entry["chargedMoves"]
        if not isinstance(sid, str) or not SPECIES.fullmatch(sid):
            raise ValueError("Malformed league species ID")
        pokemon = species.get(sid)
        if (pokemon is None or is_unreleased_species(pokemon)
                or (group_id == "great" and {"mega", "primal"}.intersection(sid.split("_")))
                or not isinstance(fast, str) or not MOVE.fullmatch(fast)
                or fast not in pokemon["fastMoves"]
                or not isinstance(charged, list) or not 1 <= len(charged) <= 3
                or any(not isinstance(move, str) or not MOVE.fullmatch(move) for move in charged)
                or len(set(charged)) != len(charged)):
            raise ValueError("Group does not match the pinned GameMaster: " + sid)
        main_pool = set(pokemon["chargedMoves"]) | {"RETURN", "FRUSTRATION"}
        if (any(move not in main_pool for move in charged[:2])
                or (len(charged) == 3 and charged[2] not in (pokemon.get("extraChargedMoves") or []))):
            raise ValueError("Group moves do not match the pinned GameMaster: " + sid)
        row = {"species": sid, "fast": fast,
               **dict(zip(("charged1", "charged2", "charged3"), charged))}
        if "ivs" in entry:
            ivs = entry["ivs"]
            if (not isinstance(ivs, list) or len(ivs) != 3
                    or any(type(iv) is not int or not 0 <= iv <= 15 for iv in ivs)):
                raise ValueError("Invalid opponent IVs: " + sid)
            row.update(dict(zip(("atk", "def", "hp"), ivs, strict=True)))
        if "level" in entry:
            level = entry["level"]
            if type(level) not in (int, float) or not 1 <= level <= 51 or level * 2 % 1:
                raise ValueError("Invalid opponent level: " + sid)
            row["level_override"] = level
        # One species may intentionally occur with multiple move/IV variants.
        identity = json.dumps(row, sort_keys=True, allow_nan=False)
        if identity in exact_rows:
            raise ValueError("Duplicate identical opponent: " + sid)
        exact_rows.add(identity)
        opponents.append(row)
    return {
        "name": f"PvPoke {season} {label}", "updated_at": updated.isoformat(),
        "source_url": f"https://github.com/pvpoke/pvpoke/blob/{commit}/src/{path}",
        "source_sha256": hashlib.sha256(raw).hexdigest(), "opponents": opponents,
    }


def atomic_write(path, original, data):
    mode = stat.S_IMODE(path.stat().st_mode)
    pending = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix="." + path.name, delete=False) as tmp:
            pending = Path(tmp.name)
            os.chmod(pending, mode)
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        if path.read_bytes() != original:
            raise ValueError("The reference manifest changed during validation; run the review again")
        os.replace(pending, path)
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("commit", help="Reviewed 40-character upstream commit")
    parser.add_argument("--season")
    parser.add_argument("--starts-at")
    parser.add_argument("--ends-at")
    parser.add_argument("--rules-source")
    parser.add_argument("--apply", action="store_true", help="Write the new manifest in this checkout")
    args = parser.parse_args(argv)
    if not COMMIT.fullmatch(args.commit):
        parser.error("Use a complete lowercase upstream commit SHA")
    season_args = (args.season, args.starts_at, args.ends_at, args.rules_source)
    supplied = [part is not None for part in season_args]
    if any(supplied) and not all(part and part.strip() for part in season_args):
        parser.error("Supply all four season fields when changing seasons")
    try:
        original = MANIFEST.read_bytes()
        current = strict_json(original)
        if args.season:
            start, end = timestamp(args.starts_at), timestamp(args.ends_at)
            if start >= end:
                raise ValueError("Season start must precede season end")
            url = urlsplit(args.rules_source)
            if url.scheme != "https" or url.netloc != "pokemongo.com" or not url.path.startswith("/news/"):
                raise ValueError("Use the official Pokémon GO rules URL")
            current.update(season=args.season, season_starts_at=start.isoformat(),
                           season_ends_at=end.isoformat(), rules_source=args.rules_source)
        proposed, gm = snapshot(args.commit)
        species = {mon["speciesId"]: mon for mon in gm["pokemon"]}
        if proposed["commit"] != current["current"]["commit"]:
            current["previous"] = current["current"]
        current["current"] = proposed
        current["leagues"] = {league: group(args.commit, group_id, label, current["season"], species)
                              for league, (group_id, label) in LEAGUE_GROUPS.items()}
        if args.apply:
            data = (json.dumps(current, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode()
            if data != original:
                atomic_write(MANIFEST, original, data)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        parser.exit(2, f"Reference update rejected: {exc}\n")
    for league, entry in current["leagues"].items():
        print(league, entry["updated_at"], len(entry["opponents"]), entry["source_sha256"])
    print("Manifest write complete." if args.apply else "Preview only. The manifest was not changed.")


if __name__ == "__main__":
    main()
