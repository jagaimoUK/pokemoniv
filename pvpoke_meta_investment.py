"""Species-level investment evidence from the local PvPoke battle matrix."""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import urlsplit

import pvpoke_meta_presets as presets
import pvpoke_party_core as core
from pvpoke_calculation_version import calculation_version
from pvpoke_mega import base_species_id, is_mega_form


VERSION = "meta-investment-v1"
SHIELDS = ((0, 0), (1, 1), (2, 2))
KINDS = ("mega", "new_species", "new_form", "new_move", "move_adjustment")
LEAGUES = {"great": "pvpoke:great", "great_mega": "pvpoke:megagreat"}
MAX_TARGETS = 8
MAX_COMPARISONS = 3
MAX_OPPONENTS = 40


def summarize(target, baseline, alternatives, opponents, matrix, weights):
    """Summarize a complete matrix using the approved fixed denominator."""
    missing = []
    evidence = []
    coverage = baseline_coverage = unique = 0.0
    wins = baseline_wins = unfavorable = improved = rating_delta = 0.0
    for enemy in opponents:
        for shield in SHIELDS:
            weight = weights[enemy] / len(SHIELDS)
            rating = core.lookup(matrix, target, enemy, shield)
            refs = {cid: core.lookup(matrix, cid, enemy, shield) for cid in alternatives}
            row = {"opponent": enemy, "shields": list(shield), "weight": weight,
                   "rating": rating, "comparison_ratings": refs}
            evidence.append(row)
            if rating is None or any(value is None for value in refs.values()):
                missing.append({"opponent": enemy, "shields": list(shield)})
                continue
            before = refs[baseline]
            strength = core.strength(rating)
            coverage += weight * strength
            baseline_coverage += weight * core.strength(before)
            if all(value <= 500 for value in refs.values()):
                unique += weight * strength
            wins += weight * (rating > 500)
            baseline_wins += weight * (before > 500)
            rating_delta += weight * (rating - before)
            if before < 500:
                unfavorable += weight
                improved += weight * (rating > 500)
    if missing or not evidence:
        return {"status": "unavailable", "need_percent": None,
                "reason": "比較に必要な対面結果が不足しています", "missing": missing}
    points = {"coverage": 50 * coverage, "unique": 30 * unique,
              "improvement": 20 * max(0.0, coverage - baseline_coverage)}
    total = round(min(100.0, max(0.0, sum(points.values()))), 12)
    percent = Decimal(str(total)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return {
        "status": "evaluated",
        "need_percent": float(percent),
        "points": points,
        "coverage": coverage,
        "baseline_coverage": baseline_coverage,
        "weighted_win_rate": wins,
        "baseline_win_rate": baseline_wins,
        "win_rate_delta": wins - baseline_wins,
        "rating_delta": rating_delta,
        "unfavorable_improvement": improved / unfavorable if unfavorable else None,
        "matchups": evidence,
    }


def observation_weights(observed, opponents):
    if observed is None:
        return core.weight_rows(opponents), {"kind": "equal", "label": "暫定（シミュレーション・等重み）"}
    if not isinstance(observed, dict):
        raise ValueError("使用率データは観測情報を含むオブジェクトで指定してください")
    source = observed.get("source")
    if not isinstance(source, str) or len(source) > 500:
        raise ValueError("使用率の出典URLを確認してください")
    parsed = urlsplit(source)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("使用率の出典はHTTPS URLで指定してください")
    try:
        start = date.fromisoformat(observed["from"])
        end = date.fromisoformat(observed["to"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("使用率の観測期間を確認してください") from exc
    if start > end or end > datetime.now(timezone.utc).date():
        raise ValueError("使用率の観測期間を確認してください")
    sample = observed.get("opponent_slots")
    counts = observed.get("counts")
    groups = {row["meta_group_id"] for row in opponents}
    if (type(sample) is not int or not 1 <= sample <= 10**9 or not isinstance(counts, dict)
            or not groups.issubset(counts) or not counts
            or any(type(value) is not int or value < 0 for value in counts.values())
            or not 0 < sum(counts[group] for group in groups) <= sum(counts.values()) <= sample):
        raise ValueError("使用率には対象全種の確認済み件数と全相手枠数を指定してください")
    return core.weight_rows(opponents, counts), {
        "kind": "observed_input", "label": "提供された実測使用率で重み付け",
        "source": source, "from": start.isoformat(), "to": end.isoformat(),
        "opponent_slots": sample,
        "represented_share": sum(counts[group] for group in groups) / sample,
    }


def _prepare_build(raw, service, catalog, species, cpms, engine, league, *, same_ivs=None):
    if not isinstance(raw, dict) or not isinstance(raw.get("species"), str):
        raise ValueError("ポケモンを指定してください")
    build = service._default_member_row(raw["species"], catalog)
    if any(raw.get(key) for key in ("fast", "charged1", "charged2")):
        build.update({key: raw.get(key) for key in ("fast", "charged1", "charged2")})
    if is_mega_form(raw["species"]):
        if league != "great_mega":
            raise ValueError("このリーグにメガ形態は参加できません")
        build["mega_level"] = 3
        if raw.get("charged3"):
            build["charged3"] = raw["charged3"]
    if same_ivs is not None:
        build.update({key: same_ivs[key] for key in ("atk", "def", "hp")})
    return service._normalize([build], catalog, species, cpms, engine, "評価候補")[0]


def _meta_snapshot(args, service, catalog, species, cpms, engine, work):
    league = args.get("league")
    if league not in LEAGUES:
        raise ValueError("通常スーパーリーグまたはメガスーパーリーグを指定してください")
    preset_id = args.get("meta_preset_id") or LEAGUES[league]
    entry = presets.resolve(work, preset_id)
    if (entry.get("cp") != 1500 or
            entry.get("source") == "pvpoke" and preset_id != LEAGUES[league]):
        raise ValueError("リーグに対応するメタプリセットを選択してください")
    if args.get("meta_sha256") is not None and args["meta_sha256"] != entry["sha256"]:
        raise ValueError("選択したメタが更新されました。最新の一覧で再計算してください")
    if entry.get("available") is False:
        raise ValueError("選択したメタを利用できません")
    rows = list(dict.fromkeys(tuple(row) for row in csv.reader(entry["csv"].splitlines()) if row))
    if not rows:
        raise ValueError("メタに評価対象の相手がありません")
    selected = rows[:MAX_OPPONENTS]
    raw = [dict(zip(engine.HEADER[:4], row)) for row in selected]
    for row in raw:
        if is_mega_form(row["species"]):
            if league != "great_mega":
                raise ValueError("通常スーパーリーグのメタにメガ形態が含まれています")
            row["mega_level"] = 3
    opponents = service._unique(service._normalize(raw, catalog, species, cpms, engine, "メタ"))
    snapshot = {key: entry.get(key) for key in ("id", "name", "sha256", "source", "source_url")}
    snapshot.update({
        "updated_at": entry.get("updated_at") or (
            presets.bundled().get("retrieved") if entry.get("source") == "pvpoke" else None),
        "rows_total": len(rows), "rows_used": len(opponents),
        "selection": f"プリセット掲載順の先頭{len(selected)}技構成",
        "freshness": "シーズン一致未確認",
    })
    return opponents, snapshot


def evaluate(args, service, jid, *, catalog, species, cpms, engine, work):
    league = args.get("league")
    targets = args.get("targets")
    if (not isinstance(targets, list) or not 1 <= len(targets) <= MAX_TARGETS
            or any(not isinstance(target, dict) or target.get("kind") not in KINDS for target in targets)):
        raise ValueError(f"評価候補と変更種別を1〜{MAX_TARGETS}件指定してください")
    opponents, meta = _meta_snapshot(args, service, catalog, species, cpms, engine, work)
    observed = args.get("observed_usage")
    if observed is not None and (not isinstance(observed, dict) or observed.get("league") != league):
        raise ValueError("使用率の観測リーグを評価リーグと合わせてください")
    weights, weighting = observation_weights(observed, opponents)
    opponents = [row for row in opponents if weights[row["id"]] > 0]
    version = calculation_version(engine.DATA)
    if not version:
        raise ValueError("計算版を検証できません")

    items, plans, pool = [], [], []
    for target in targets:
        kind = target["kind"]
        sid = target.get("species")
        item = {"kind": kind, "species": sid if isinstance(sid, str) else None}
        items.append(item)
        try:
            candidate = _prepare_build(target, service, catalog, species, cpms, engine, league)
            item["build"] = candidate
            baseline_raw = target.get("baseline")
            if kind == "mega":
                if not is_mega_form(sid):
                    raise ValueError("評価にはメガ形態を選択してください")
                base = base_species_id(sid)
                if baseline_raw is None:
                    baseline_raw = {"species": base}
                if not isinstance(baseline_raw, dict) or baseline_raw.get("species") != base:
                    raise ValueError("メガの基準には対応する通常形態を指定してください")
            if kind == "new_move" and (
                    not isinstance(baseline_raw, dict) or baseline_raw.get("species") != sid):
                raise ValueError("新技の基準には同種の変更前の技構成を指定してください")
            if kind == "move_adjustment":
                raise ValueError("同じ相手条件で比較できる旧技性能のデータが必要です")
            baseline = _prepare_build(
                baseline_raw, service, catalog, species, cpms, engine, league,
                same_ivs=candidate if kind in ("mega", "new_move") else None,
            )
            raw_alternatives = target.get("alternatives", [])
            if not isinstance(raw_alternatives, list) or len(raw_alternatives) >= MAX_COMPARISONS:
                raise ValueError(f"基準候補を含めて代替は最大{MAX_COMPARISONS}件です")
            replacements = service._unique([baseline] + [
                _prepare_build(raw, service, catalog, species, cpms, engine, league)
                for raw in raw_alternatives
            ])
            if candidate["id"] in {row["id"] for row in replacements}:
                raise ValueError("評価候補と比較候補の条件が同じです")
            item.update({"baseline": baseline["id"], "comparisons": [row["id"] for row in replacements]})
            plans.append((item, candidate, replacements))
            pool.extend([candidate, *replacements])
        except ValueError as exc:
            item.update({"status": "unavailable", "need_percent": None, "reason": str(exc)})

    pool = service._unique(pool)
    matrix, stats = {}, {"hits": 0, "computed": 0}
    if pool:
        matrix, stats = service._matrix(jid, pool, opponents, version, engine, work,
                                        enemy_ids=set(), shields_list=SHIELDS)
    for item, candidate, replacements in plans:
        item.update(summarize(candidate["id"], item["baseline"],
                              [row["id"] for row in replacements],
                              [row["id"] for row in opponents], matrix, weights))

    return {
        "version": VERSION, "calculation_version": version,
        "calculated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "league": league, "meta": meta, "weighting": weighting, "cache": stats,
        "labels": service._labels_for(service._unique(pool + opponents)), "items": items,
    }
