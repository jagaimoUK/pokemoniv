"""Species-level investment evidence from the local PvPoke battle matrix."""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import urlsplit

import pvpoke_meta_presets as presets
import pvpoke_party_core as core
from pvpoke_calculation_version import calculation_version
from pvpoke_mega import base_species_id, compute_cp, evaluate_owned_for_mega, is_mega_form, pre_evolutions_for_target
from pvpoke_party_backend import PartyBuilder
from pvpoke_meta_investment_source import MOVE_FIELDS, REFERENCE, previous_moves, reference_entry


VERSION = "meta-investment-v1"
SHIELDS = ((0, 0), (1, 1), (2, 2))
KINDS = ("mega", "new_species", "new_form", "new_move", "move_adjustment")
LEAGUES = {"great": "pvpoke:great", "great_mega": "pvpoke:megagreat"}
MAX_TARGETS = 8
MAX_COMPARISONS = 3
MAX_OPPONENTS = 60
PAGE_PATH = "/app/meta-investment"
API_PATH = "/api/meta-investment/"
APP_PATH = "/app-api/meta-investment/"
ACTIONS = ("catalog", "start", "status", "cancel", "personal")
API_ROUTES = frozenset(API_PATH + action for action in ACTIONS)
APP_ROUTES = frozenset(APP_PATH + action for action in ACTIONS)


class InvestmentBuilder(PartyBuilder):
    """Use the existing bounded pool, progress and cache with isolated storage."""

    def __init__(self, work):
        super().__init__(work)
        self.path = self.path.with_name("meta_investment.sqlite3")

    def start(self, args, **context):
        return super().start({**args, "mode": "analyze"}, **context)

    def _compute(self, jid, args, catalog, species, cpms, engine, work):
        return evaluate(args, self, jid, catalog=catalog, species=species,
                        cpms=cpms, engine=engine, work=work)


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
    if catalog.get(raw["species"], {}).get("released") is False:
        raise ValueError("未リリースのポケモンは現在のメタで評価できません")
    build = service._default_member_row(raw["species"], catalog)
    if any(raw.get(key) for key in ("fast", "charged1", "charged2")):
        build.update({key: raw.get(key) for key in ("fast", "charged1", "charged2")})
    elif len(catalog[raw["species"]]["chargedMoves"]) == 1:
        build["charged2"] = ""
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
    preset_id = args.get("meta_preset_id") or REFERENCE + league
    reference = preset_id == REFERENCE + league
    if isinstance(preset_id, str) and preset_id.startswith(REFERENCE) and not reference:
        raise ValueError("リーグに対応するメタプリセットを選択してください")
    entry = reference_entry(league) if reference else presets.resolve(work, preset_id)
    if (entry.get("cp") != 1500 or
            entry.get("source") == "pvpoke" and preset_id != LEAGUES[league]):
        raise ValueError("リーグに対応するメタプリセットを選択してください")
    if args.get("meta_sha256") is not None and args["meta_sha256"] != entry["sha256"]:
        raise ValueError("選択したメタが更新されました。最新の一覧で再計算してください")
    if entry.get("available") is False:
        raise ValueError("選択したメタを利用できません")
    if reference:
        rows = entry["opponents"]
    else:
        csv_rows = list(dict.fromkeys(tuple(row) for row in csv.reader(entry["csv"].splitlines()) if row))
        if any(len(row) != 4 for row in csv_rows):
            raise ValueError("メタの形式を確認してください")
        rows = [dict(zip(engine.HEADER[:4], row)) for row in csv_rows]
    if not rows:
        raise ValueError("メタに評価対象の相手がありません")
    selected = rows[:MAX_OPPONENTS]
    raw = [dict(row) for row in selected]
    for row in raw:
        if catalog.get(row["species"], {}).get("released") is False:
            raise ValueError("メタに未リリースのポケモンが含まれています")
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
        "selection": ("全掲載技構成" if len(rows) == len(selected)
                      else f"プリセット掲載順の先頭{len(selected)}技構成"),
        "freshness": entry.get("freshness") or "シーズン一致未確認",
        "season": entry.get("season"),
        "rules_source": (entry.get("rules_source") if reference else reference_entry(league)["rules_source"]),
        "observation_start_floor": entry.get("observation_start_floor"),
        "observation_end_ceiling": entry.get("observation_end_ceiling"),
    })
    return opponents, snapshot


def _equipped(build):
    return {build.get(key) for key in ("fast", "charged1", "charged2", "charged3")} - {None, ""}


def _adjustment_baseline(target, candidate, opponents, engine, work):
    changed = target.get("adjusted_move")
    if not isinstance(changed, str) or changed not in _equipped(candidate):
        raise ValueError("評価候補が使う調整対象の技を指定してください")
    if any(changed in _equipped(opponent) for opponent in opponents):
        raise ValueError("相手も調整対象の技を使うため、このメタでは技単独の差を算出できません")
    previous_version, old_moves = previous_moves(work)
    before = old_moves.get(changed)
    after = engine.moves.get(changed)
    if before is None or after is None or all(before.get(k) == after.get(k) for k in MOVE_FIELDS):
        raise ValueError("指定の2版では比較可能な旧技性能が確認できません")
    baseline = {**candidate, "id": core.digest([candidate["id"], changed, previous_version])[:24]}
    return baseline, (changed, previous_version, before, after)


def _prior_matrix(service, jid, opponents, adjustments, version, engine, work):
    combined, stats = {}, {"hits": 0, "computed": 0}
    for changed, (previous_version, before, builds) in adjustments.items():
        prior_version = core.digest([version, previous_version, changed, before])
        old_master = {**engine.master, "moves": [
            before if move["moveId"] == changed else move for move in engine.master["moves"]
        ]}
        with TemporaryDirectory(prefix="move-before-", dir=work) as tmp:
            data = Path(tmp)
            (data / "gamemaster.json").write_text(json.dumps(old_master, ensure_ascii=False), encoding="utf-8")
            matrix, counts = service._matrix(
                jid, service._unique(builds), opponents, prior_version, SimpleNamespace(DATA=data),
                work, enemy_ids=set(), shields_list=SHIELDS,
            )
        combined.update(matrix)
        for key, value in counts.items():
            stats[key] += value
    return combined, stats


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
    if observed is not None and meta["observation_start_floor"] is not None and (
            weighting["from"] < meta["observation_start_floor"] or
            weighting["to"] > meta["observation_end_ceiling"]):
        raise ValueError("使用率の観測期間を対象シーズンと合わせてください")
    opponents = [row for row in opponents if weights[row["id"]] > 0]
    version = calculation_version(engine.DATA)
    if not version:
        raise ValueError("計算版を検証できません")

    items, plans, pool, prior_labels = [], [], [], []
    adjustments = {}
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
            adjustment = None
            if kind == "move_adjustment":
                baseline, adjustment = _adjustment_baseline(target, candidate, opponents, engine, work)
            else:
                baseline = _prepare_build(
                    baseline_raw, service, catalog, species, cpms, engine, league,
                    same_ivs=candidate if kind in ("mega", "new_move") else None,
                )
            if kind == "new_move" and (len(_equipped(candidate) - _equipped(baseline)) != 1
                                       or len(_equipped(baseline) - _equipped(candidate)) > 1):
                raise ValueError("新技の比較では変更する技を1つにしてください")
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
            item["comparison_reason"] = {
                "mega": "同じ系統の通常形態。同一IV・同一メタで比較",
                "new_species": "指定した既存の代替候補と同一メタで比較",
                "new_form": "指定した基準形態または同じ役割の候補と比較",
                "new_move": "同種・同一IVの変更前の技構成と比較",
                "move_adjustment": "同じ構成で調整前の技性能だけを差し替えて比較",
            }[kind]
            plans.append((item, candidate, replacements))
            pool.extend([candidate, *(replacements[1:] if adjustment else replacements)])
            if adjustment:
                changed, prior_version, before, after = adjustment
                adjustments.setdefault(changed, (prior_version, before, []))[2].append(baseline)
                prior_labels.append(baseline)
                item["adjustment"] = {
                    "move": changed, "previous_version": prior_version,
                    "before": {k: before[k] for k in MOVE_FIELDS if k in before},
                    "after": {k: after[k] for k in MOVE_FIELDS if k in after},
                }
        except ValueError as exc:
            item.update({"status": "unavailable", "need_percent": None, "reason": str(exc)})
        except OSError:
            item.update({"status": "unavailable", "need_percent": None,
                         "reason": "比較に必要な旧版ゲームデータを取得できません"})

    pool = service._unique(pool)
    matrix, stats = {}, {"hits": 0, "computed": 0}
    if pool:
        matrix, stats = service._matrix(jid, pool, opponents, version, engine, work,
                                        enemy_ids=set(), shields_list=SHIELDS)
    if adjustments:
        old_matrix, old_stats = _prior_matrix(service, jid, opponents, adjustments, version, engine, work)
        matrix.update(old_matrix)
        for key, value in old_stats.items():
            stats[key] += value
    for item, candidate, replacements in plans:
        item.update(summarize(candidate["id"], item["baseline"],
                              [row["id"] for row in replacements],
                              [row["id"] for row in opponents], matrix, weights))

    labels = service._labels_for(service._unique(pool + opponents + prior_labels))
    for row in prior_labels:
        labels[row["id"]]["revision"] = "技性能の旧版"
    return {
        "version": VERSION, "calculation_version": version,
        "calculated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "league": league, "meta": meta, "weighting": weighting, "cache": stats,
        "game_data_version": getattr(engine, "source_version", None),
        "game_data_timestamp": getattr(engine, "source_timestamp", None),
        "labels": labels, "items": items,
    }


def _owned_build_state(record, build, catalog, cpms):
    expected_ivs = dict(zip(("attack", "defense", "hp"), (build["atk"], build["def"], build["hp"])))
    if record["ivs"] != expected_ivs:
        return "unverified"
    sid = build["species"]
    owned_sid = record["species_id"]
    level, cp = record.get("current_level"), record.get("current_cp")
    if level is None or cp is None:
        return "unverified"
    try:
        expected_cp = compute_cp(catalog[owned_sid]["baseStats"], expected_ivs, level, cpms)
    except (KeyError, ValueError):
        return "unverified"
    if cp != expected_cp:
        return "unverified"
    if is_mega_form(sid) and owned_sid != sid:
        mega = evaluate_owned_for_mega(
            record, mega_species_id=sid, base_stats=catalog[base_species_id(sid)]["baseStats"],
            mega_stats=catalog[sid]["baseStats"], species_catalog=catalog, cpms=cpms,
            target_level=build["level"], mega_level=build["mega_level"],
            rules={"cup_id": "great_mega", "cp_cap": 1500, "allow_cp_downscaling": True},
        )
        if mega.get("eligible") is not True:
            return "unverified"
        if mega.get("needs_evolution") or mega.get("needs_power_up"):
            return "training_required"
    else:
        if level > build["level"]:
            return "unverified"
        if owned_sid != sid or level < build["level"]:
            return "training_required"
    if is_mega_form(sid):
        mega_level = record.get("mega_level")
        if mega_level is None or mega_level > build["mega_level"]:
            return "unverified"
        if mega_level < build["mega_level"]:
            return "training_required"
    moves = record.get("current_moves") or {}
    if not moves.get("fast") or not moves.get("charged"):
        return "unverified"
    charged = {build["charged1"], build["charged2"]} - {""}
    if moves["fast"] != build["fast"] or set(moves["charged"]) != charged:
        return "training_required"
    return "ready"


def _whole_box_absent(snapshot):
    return any(event.get("current") and event.get("complete") and event.get("absence_confirmed")
               and event["scope"]["search"] == "" and event["scope"]["box_range"] == [1, 100000]
               for event in snapshot["scopes"])


def personal_requirements(result, inventory, catalog, cpms):
    """Project current owner evidence without storing it in the shared result."""
    states = {
        "ready": (0, 0, "目標条件の個体を準備済み"),
        "training_required": (0, "general", "目標個体を所持。進化・強化・技・メガ段階の準備が必要"),
        "absent": ("general", None, "ボックス全体で未所持を確認済み。育成は確保後に評価"),
        "unverified": (None, None, "手持ちまたは目標条件の確認が必要"),
    }
    snapshots = {}
    revision = inventory.revision()
    items = []
    for index, item in enumerate(result["items"]):
        if item["status"] != "evaluated":
            continue
        build = item["build"]
        sid = build["species"]
        declared = [sid, *pre_evolutions_for_target(sid, catalog)]
        related = [form for form in declared if form in catalog]
        complete_family = len(related) == len(declared) and all(
            not isinstance(parent := (catalog[form].get("family") or {}).get("parent"), str)
            or parent in catalog
            for form in related
        )
        for form in related:
            if form not in snapshots:
                snapshots[form] = inventory.list_snapshot(species_id=form, limit=128, scope_limit=64)
        possibilities = {
            _owned_build_state(record, build, catalog, cpms)
            for form in related for record in snapshots[form]["items"]
            if sid in catalog and record["state"] == "confirmed_owned"
        }
        capture_forms = [form for form in related if form != sid] if is_mega_form(sid) else related
        current = all(snapshots[form]["ledger_revision"] == revision for form in related)
        if current and "ready" in possibilities:
            state = "ready"
        elif current and "training_required" in possibilities:
            state = "training_required"
        elif current and complete_family and not possibilities and capture_forms and all(
                not snapshots[form]["has_more"] and not snapshots[form]["scopes_truncated"]
                and _whole_box_absent(snapshots[form]) for form in capture_forms):
            state = "absent"
        else:
            state = "unverified"
        acquire, train, reason = states[state]
        items.append({
            "index": index, "state": state, "reason": reason,
            "acquire_percent": item["need_percent"] if acquire == "general" else acquire,
            "train_percent": item["need_percent"] if train == "general" else train,
        })
    if inventory.revision() != revision:
        return {"items": []}
    return {"items": items, "ledger_revision": revision}
