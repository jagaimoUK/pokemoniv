"""Offline publisher coverage; caller supplies independently reviewed immutable source bytes.
No network, signing, publishing or runtime changes. The reviewed manifest/previous
catalog/review receipt must come from trusted release inputs, never the candidate.
"""
import csv
import hashlib
import io
import json
import math
import re
import unicodedata

CAPS = (1500, 2500, 10000)
NAMES = ("スーパーリーグ", "ハイパーリーグ", "マスターリーグ")
FILES = {
    "gamemaster.json": ("pvpoke/pvpoke", "src/data/gamemaster.json"),
    **{f"rankings-{cap}.json": ("pvpoke/pvpoke", f"src/data/rankings/all/overall/rankings-{cap}.json") for cap in CAPS},
    "move_names.csv": ("PokeAPI/pokeapi", "data/v2/csv/move_names.csv"),
    "legacy.csv": ("jagaimoUK/pokemoniv", "pvpoke_meta_opponents.csv"),
    "presets.json": ("jagaimoUK/pokemoniv", "data/pvpoke_meta_presets.json"),
}
RAW = tuple(k for k in FILES if k not in ("legacy.csv", "presets.json"))
HEX = re.compile(r"[0-9a-f]{64}\Z")
COMMIT = re.compile(r"[0-9a-f]{40}\Z")
ID = re.compile(r"[A-Za-z0-9_:-]+\Z")


class Invalid(ValueError):
    pass


def require(ok, explanation):
    if not ok:
        raise Invalid(explanation)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def equal(got, wanted, reason):
    require(canonical(got) == canonical(wanted), reason)


def load(raw):
    def unique(pairs):
        result = {}
        for key, val in pairs:
            require(key not in result, "duplicate JSON key")
            result[key] = val
        return result
    def invalid(_):
        raise Invalid("nonfinite JSON value")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique, parse_constant=invalid)


def keyed(rows, key):
    require(type(rows) is list, "expected source array")
    result = {}
    for row in rows:
        require(type(row) is dict and type(row.get(key)) is str and ID.fullmatch(row[key]), "missing/invalid ID: " + key)
        require(row[key] not in result, "duplicate ID: " + row[key])
        result[row[key]] = row
    return result


def numeric(value):
    return type(value) in (int, float) and math.isfinite(value)


def verify_manifest(raw, manifest):
    require(type(manifest) is dict and set(manifest) == set(FILES) and set(raw) == set(FILES), "source set incomplete")
    for name, (repo, path) in FILES.items():
        m = manifest[name]
        require(type(m) is dict and set(m) == {"repo", "path", "commit", "sha256"}, "source manifest row")
        require((m["repo"], m["path"]) == (repo, path) and type(m["commit"]) is str and COMMIT.fullmatch(m["commit"]), "wrong repository/path/ref")
        require(type(m["sha256"]) is str and HEX.fullmatch(m["sha256"]) and type(raw[name]) is bytes and sha(raw[name]) == m["sha256"], "source byte hash mismatch: " + name)
    for repo in ("pvpoke/pvpoke", "jagaimoUK/pokemoniv"):
        require(len({m["commit"] for m in manifest.values() if m["repo"] == repo}) == 1, "mixed source revision: " + repo)


def normal(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s).lower() if c.isalnum())


def translations(raw):
    rows = csv.DictReader(io.StringIO(raw.decode("utf-8")))
    require(rows.fieldnames == ["move_id", "local_language_id", "name"], "translation header")
    result = {}
    for row in rows:
        require(None not in row and all(type(row[k]) is str and row[k] for k in rows.fieldnames), "translation fields")
        values = result.setdefault(row["move_id"], {})
        require(row["local_language_id"] not in values, "duplicate translation")
        values[row["local_language_id"]] = row["name"]
    return {normal(v["9"]): v.get("1", v.get("11")) for v in result.values() if "9" in v}


def move_pool(values, known):
    require(type(values) is list and all(type(x) is str and x in known for x in values), "invalid move reference")
    require(len(values) == len(set(values)), "duplicate source move pool")
    return list(values)


def expected_deck(raw):
    groups = {}
    for fields in csv.reader(io.StringIO(raw)):
        if not fields:
            continue
        require(len(fields) == 4 and all(fields[:3]), "preset source row")
        sid, fast, c1, c2 = fields
        # Exact existing rows_from_csv normalization. Empty charged2 is a separate
        # schema/publisher problem; do not silently drop or publish an invalid deck.
        require(bool(c2), "single-charge preset needs explicit compatible builder rule")
        if sid.endswith("_shadow-shadow"):
            sid = sid.removesuffix("-shadow")
        row = groups.setdefault((sid, fast), {"species": sid, "fast": [fast], "charged": []})
        for charge in (c1, c2):
            if charge not in row["charged"]:
                row["charged"].append(charge)
    require(bool(groups), "empty preset source")
    return list(groups.values())


def partition(rows):
    ranks = keyed(rows["rows"], "species")
    unavailable = rows["unavailable"]
    require(type(unavailable) is list and all(type(s) is str and ID.fullmatch(s) for s in unavailable), "unavailable IDs")
    require(len(unavailable) == len(set(unavailable)) and not set(unavailable) & ranks.keys(), "overlapping/duplicate rank partition")
    return {**{k: {"row": v} for k, v in ranks.items()}, **{k: {"unavailable": True} for k in unavailable}}


def verify_revision(catalog):
    require(type(catalog) is dict and catalog.get("version") == 1, "catalog version")
    without = dict(catalog)
    revision = without.pop("revision", None)
    require(type(revision) is str and HEX.fullmatch(revision) and sha(canonical(without)) == revision, "catalog revision mismatch")


def verify_coverage(candidate_raw, raw, manifest):
    verify_manifest(raw, manifest)
    candidate = load(candidate_raw)
    verify_revision(candidate)
    gm = load(raw["gamemaster.json"])
    raw_species = keyed(gm["pokemon"], "speciesId")
    raw_moves = keyed(gm["moves"], "moveId")
    japanese = translations(raw["move_names.csv"])
    projected_moves = {}
    for mid, move in raw_moves.items():
        name = move["name"]
        require(type(name) is str and bool(name), "move name")
        gain, cost, turns = move.get("energyGain", 0), move.get("energy", 0), move.get("turns") or move.get("cooldown", 0)//500
        require(all(numeric(x) for x in (gain, cost, turns)), "move metadata")
        projected_moves[mid] = {"name": name, "ja": japanese.get(normal(name)) or name, "gain": gain, "cost": cost, "turns": turns}
    equal(candidate["moves"], projected_moves, "move catalog differs from raw source")
    expected_species = {}
    for sid, row in raw_species.items():
        tags = row.get("tags") or []
        if "duplicate" in tags:
            continue
        fast = move_pool(row["fastMoves"], raw_moves)
        charges = move_pool(row["chargedMoves"], raw_moves)
        if "shadoweligible" in tags and row.get("level25CP", math.inf) <= 10000 and "RETURN" not in charges:
            require("RETURN" in raw_moves, "missing conditional RETURN")
            charges.append("RETURN")
        if "shadow" in tags and "FRUSTRATION" not in charges:
            require("FRUSTRATION" in raw_moves, "missing conditional FRUSTRATION")
            charges.append("FRUSTRATION")
        expected_species[sid] = {"name": row["speciesName"], "fast": [m for m in fast if projected_moves[m]["gain"] > 0],
                                 "charged": [m for m in charges if 0 < projected_moves[m]["cost"] <= 100]}
    require(type(candidate["species"]) is dict and set(candidate["species"]) == set(expected_species), "species coverage")
    for sid, expected in expected_species.items():
        actual = candidate["species"][sid]
        equal({k: actual[k] for k in expected}, expected, "species move pool/name: " + sid)
        require(type(actual["ja"]) is str and bool(actual["ja"]) and type(actual["aliases"]) is list and all(type(x) is str for x in actual["aliases"]), "localized label structure")
    leagues, reasons = [], {}
    for cap, name in zip(CAPS, NAMES):
        source = keyed(load(raw[f"rankings-{cap}.json"]), "speciesId")
        rows, unavailable, why = [], [], {}
        for sid, row in source.items():
            moves = row.get("moveset")
            require(numeric(row.get("score")), "ranking score")
            require(type(moves) is list and all(type(m) is str for m in moves), "ranking moveset schema")
            s = expected_species.get(sid)
            reason = ("species_missing_or_alias" if s is None else "moveset_shape" if len(moves) != 3 else
                      "duplicate_charged" if moves[1] == moves[2] else
                      "fast_unavailable" if moves[0] not in s["fast"] else
                      "charged_unavailable" if not all(m in s["charged"] for m in moves[1:]) else None)
            if reason:
                unavailable.append(sid)
                why[sid] = reason
            else:
                rows.append({"species": sid, "fast": moves[:1], "charged": moves[1:], "score": row["score"]})
        leagues.append({"id": "rank:" + str(cap), "name": name, "rows": rows, "unavailable": unavailable})
        reasons[str(cap)] = why
    equal(candidate["leagues"], leagues, "rank partition/order/score differs from raw source")
    presets = keyed(load(raw["presets.json"])["items"], "id")
    decks = [{"id": "meta:legacy", "name": "これまでのカスタムメタ", "source": "meta", "rows": expected_deck(raw["legacy.csv"].decode("utf-8"))}]
    for pid, row in presets.items():
        if row.get("available") is not False:
            decks.append({"id": "meta:" + pid, "name": row["name"], "source": "meta", "rows": expected_deck(row["csv"])})
    keyed(decks, "id")
    equal(candidate["decks"], decks, "preset provenance/rows/order differs from pinned repository source")
    equal(candidate["sources"]["sha256"], {k: manifest[k]["sha256"] for k in RAW}, "catalog source hashes")
    equal(candidate["timestamp"], gm["timestamp"], "catalog timestamp")
    unusable = {}
    for deck in decks:
        invalid = []
        for row in deck["rows"]:
            p = expected_species.get(row["species"])
            if p is None or any(m not in p["fast"] for m in row["fast"]) or any(m not in p["charged"] for m in row["charged"]):
                invalid.append(row)
        if invalid:
            unusable[deck["id"]] = invalid
    return candidate, {"rank_unavailable_reasons": reasons, "preset_unusable_rows": unusable,
                       "localization_scope": "move translations exact; species Japanese aliases structure only"}


def changes(old, new):
    return {"added": sorted(new.keys()-old.keys()), "removed": sorted(old.keys()-new.keys()),
            "changed": sorted(k for k in old.keys() & new.keys() if canonical(old[k]) != canonical(new[k]))}


def review_receipt(candidate_raw, previous_raw, raw, manifest):
    new, coverage = verify_coverage(candidate_raw, raw, manifest)
    old = load(previous_raw)
    verify_revision(old)
    previous = keyed(old["leagues"], "id")
    current = keyed(new["leagues"], "id")
    require(set(previous) == set(current) == {"rank:"+str(cap) for cap in CAPS}, "league IDs")
    delta = {"species": changes(old["species"], new["species"]), "moves": changes(old["moves"], new["moves"]),
             "decks": changes(keyed(old["decks"], "id"), keyed(new["decks"], "id")),
             "rankings": {k: {**changes(partition(previous[k]), partition(current[k])),
                              "order_changed": [r["species"] for r in previous[k]["rows"]] != [r["species"] for r in current[k]["rows"]] or previous[k]["unavailable"] != current[k]["unavailable"]} for k in sorted(current)},
             "source_hashes": changes(old["sources"]["sha256"], new["sources"]["sha256"]),
             "timestamp_before": old["timestamp"], "timestamp_after": new["timestamp"]}
    return {"schema": 1, "previous_catalog_sha256": sha(previous_raw), "previous_revision": old["revision"],
            "candidate_catalog_sha256": sha(candidate_raw), "candidate_revision": new["revision"],
            "manifest_sha256": sha(canonical(manifest)), "delta": delta, "coverage": coverage}


def verify_review(candidate_raw, previous_raw, raw, manifest, reviewed):
    # The release process must independently establish that reviewed is an
    # authorized decision (e.g. reviewed immutable commit); equality alone is not authorization.
    expected = review_receipt(candidate_raw, previous_raw, raw, manifest)
    equal(reviewed, expected, "reviewed coverage/change set is stale or missing")
    return expected
