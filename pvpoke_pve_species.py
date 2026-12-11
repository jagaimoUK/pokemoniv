"""Phase 1: read-only PvE evidence and keep-candidate search. No live ingestion."""
import argparse
import json
import math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from pvpoke_cleanup_ranking import SEED, protected_dex, search_query

WEIGHTS = (70, 20, 10)
ROLES = {"raid": {"attacker"}, "max": {"attacker", "tank", "healer"}}
TYPES = set("normal fire water electric grass ice fighting poison ground flying psychic bug rock ghost dragon dark steel fairy".split())


def _number(value, low, high):
    if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
        raise ValueError("invalid numeric value")
    return value


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("missing evidence metadata")
    return value


def _timestamp(value):
    parsed = datetime.fromisoformat(_text(value))
    if parsed.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    return parsed


def evaluate(snapshot, catalog, weights=WEIGHTS):
    """Normalize to the best observed comparable row, not the global best."""
    if len(weights) != 3 or sum(_number(w, 0, 100) for w in weights) != 100:
        raise ValueError("weights must sum to 100")
    released = {dex for dex, _, _, live in catalog["rows"] if live}
    if snapshot is None:
        return {"status": "missing", "rankings": [], "source": None}
    if snapshot["kind"] not in {"independent", "licensed", "synthetic"}:
        raise ValueError("unsupported evidence kind")
    for field in ("source", "version", "rights"):
        _text(snapshot[field])
    if _timestamp(snapshot["source_updated_at"]) > _timestamp(snapshot["collected_at"]):
        raise ValueError("invalid source chronology")
    cohorts = defaultdict(list)
    seen = set()
    key_dex = {}
    for row in snapshot["rows"]:
        mode, role, group, target = (row[k] for k in ("mode", "role", "group", "target"))
        if role not in ROLES.get(mode, ()) or group not in {"type", "boss"}:
            raise ValueError("invalid comparison group")
        if group == "type" and target not in TYPES:
            raise ValueError("invalid type")
        cohort = (mode, role, group, _text(target), _text(row["scenario"]))
        identity, dex = _text(row["species_form"]), row["dex"]
        if type(dex) is not int or dex not in released or row["eligible"] is not True:
            raise ValueError("unconfirmed released/eligible form")
        if (identity in key_dex and key_dex[identity] != dex) or (cohort, identity) in seen:
            raise ValueError("duplicate or conflicting form evidence")
        key_dex[identity] = dex
        seen.add((cohort, identity))
        values = tuple(_number(row[k], 0, 100) for k in ("performance", "coverage", "scarcity"))
        cohorts[cohort].append((identity, dex, values))
    rankings = []
    for cohort, rows in sorted(cohorts.items()):
        best = max(values[0] for _, _, values in rows)
        for identity, dex, values in rows:
            comparison = 100 * values[0] / best if best and len(rows) >= 2 else None
            score = sum(w * v for w, v in zip(weights, (comparison, *values[1:]))) / 100 if comparison is not None else None
            tier = next((name for at, name in ((95,"S"), (90,"A"), (80,"B"), (70,"C"), (0,"D"))
                         if comparison >= at), None) if comparison is not None else None
            rankings.append(dict(zip(("mode","role","group","target","scenario"), cohort),
                                 species_form=identity, dex=dex, relative_performance=comparison,
                                 score=score, tier=tier))
    rankings.sort(key=lambda r: (
        r["mode"], r["role"], r["group"], r["target"], r["scenario"],
        r["score"] is None, -(r["score"] or 0), r["species_form"],
    ))
    meta = {k:snapshot[k] for k in ("source","version","rights","kind","source_updated_at","collected_at")}
    return {"status": "partial" if rankings else "missing", "rankings": rankings, "source": meta}


def preview(catalog, snapshot, weights=WEIGHTS, shortlist_min=90):
    """Find keep-review candidates only; do not export this as a cleanup queue."""
    threshold = _number(shortlist_min, 0, 100)
    evidence = evaluate(snapshot, catalog, weights)
    synthetic = evidence["source"] is not None and evidence["source"]["kind"] == "synthetic"
    shortlist = {r["dex"] for r in evidence["rankings"]
                 if r["relative_performance"] is not None and r["relative_performance"] >= threshold}
    # Reuse the PvP protection graph/closure without touching, rewriting or persisting its snapshot.
    shortlist_view = {**catalog, "rows": [[dex, 100 if dex in shortlist else None, None, live]
                                           for dex, _, _, live in catalog["rows"]]}
    protected = protected_dex(catalog) | protected_dex(shortlist_view)
    released = {dex for dex, _, _, live in catalog["rows"] if live}
    query = search_query(protected & released)
    if len(query) > 2000:
        raise ValueError("keep-candidate search is too long")
    return {**evidence, "keep_candidate_query": "" if synthetic else query,
            "synthetic_preview_query": query if synthetic else "", "cleanup_query": "",
            "cleanup_status": "未評価", "weights": list(weights), "shortlist_min": threshold,
            "search_scope": "図鑑番号単位の保存確認候補。別フォルムも含む。整理には使わない。"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, help="Local versioned evidence JSON; no network requests")
    args = parser.parse_args()
    data = json.loads(args.evidence.read_text(encoding="utf-8")) if args.evidence else None
    print(json.dumps(preview(json.loads(SEED.read_text(encoding="utf-8")), data), ensure_ascii=False))


if __name__ == "__main__":
    main()
