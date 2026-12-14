"""Deterministic, versioned recommendations from complete saved battle matrices.

No GPT calls. Grades are this project's rule-based candidates, not PvPoke grades.
Unresolved non-dominated candidates remain visible for human/GPT review.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
import csv
import io
import math
import json
import hashlib
import re
from zipfile import ZipFile

from pvpoke_selection_matrix import MODES, SHIELDS, SelectionMatrix, load_selection_matrix
from pvpoke_go_search import search_string
from pvpoke_app_sizes import pumpkin_form
from pvpoke_candidate_comparison import rating_dominators, rival_summaries
from pvpoke_classic_curator import curate_for_box
from pvpoke_selection_quota import quota_for_target, validate_quota


DISGUISE_SPECIES = frozenset(("mimikyu", "mimikyu_busted"))
DISGUISE_OPPONENT_LABEL = re.compile(r"^(?:mimikyu(?:_busted)?|ミミッキュ)(?=$|[\s(（])", re.IGNORECASE)


def _opponent_report(archive: ZipFile) -> list[dict]:
    try:
        report = archive.read("opponent_modes_report.csv").decode("utf-8-sig")
    except KeyError:
        return []
    return list(csv.DictReader(io.StringIO(report)))


def _has_disguise_opponent(report: list[dict], matrices: dict[str, SelectionMatrix]) -> bool:
    if any(row.get("mode") in matrices and (row.get("species") or "").strip().lower() in DISGUISE_SPECIES
           for row in report):
        return True
    # Older archives can lack the species report. Read the full column list,
    # including opponents absent from the winning evidence shown in the UI.
    return any(DISGUISE_OPPONENT_LABEL.match(label.lstrip())
               for matrix in matrices.values() for label in matrix.opponents)


@dataclass(frozen=True)
class SelectionPolicy:
    version: str = "box-first-v3"
    meaningful_win_lead: float = 20
    ranking_quota: dict | None = None


def validate_policy(value: dict | None) -> SelectionPolicy:
    if value is None:
        return SelectionPolicy()
    if not isinstance(value, dict) or set(value) - {"meaningful_win_lead", "ranking_quota"}:
        raise ValueError("不明な厳選設定です")
    threshold = value.get("meaningful_win_lead", 20)
    if (isinstance(threshold, bool) or not isinstance(threshold, (int, float))
            or not math.isfinite(threshold) or not 1 <= threshold <= 1000):
        raise ValueError("meaningful_win_lead must be 1..1000")
    quota = validate_quota(value["ranking_quota"]) if "ranking_quota" in value else None
    return SelectionPolicy(meaningful_win_lead=threshold, ranking_quota=quota)


def validate_focus(focus: list[str] | None) -> list[str]:
    if focus is None:
        return []
    if (not isinstance(focus, list) or len(focus) > 15
            or any(not isinstance(x, str) or not x.strip() or len(x) > 100 for x in focus)):
        raise ValueError("focus_opponents must have up to 15 nonempty names")
    return [x.strip() for x in focus]


def recommend(matrices: dict[str, SelectionMatrix], candidate: dict,
              english_name: str, focus_opponents: list[str] | None = None,
              policy: dict | None = None, *, battle_rules=None) -> dict:
    rules, focus = validate_policy(policy), validate_focus(focus_opponents)
    if set(matrices) not in ({"default"}, set(MODES)):
        raise ValueError("Recommendations require all modes for simple or detailed")
    ivs = matrices["default"].candidates
    if not ivs or any(set(m.candidates) != set(ivs) or not m.opponents for m in matrices.values()):
        raise ValueError("Missing candidates or opponents in recommendation matrices")
    # Compare the same matchup within each mode; opponent IV names can differ
    # across modes. Dominance requires one rival to dominate across ALL modes.
    cells = [(mode, shield, pos, opponent) for mode in MODES if mode in matrices
             for shield in SHIELDS for pos, opponent in enumerate(matrices[mode].opponents)]
    vectors = {iv: tuple(matrices[mode].ratings[shield][iv][pos]
                        for mode, shield, pos, _ in cells) for iv in ivs}
    equivalents: dict[str, list[str]] = {}
    owners = {}
    for iv in sorted(ivs, key=lambda v: tuple(map(int, v.split("/")))):
        vector = vectors[iv]
        if vector in owners:
            equivalents[owners[vector]].append(iv)
        else:
            owners[vector] = iv
            equivalents[iv] = []
    dominated = rating_dominators(ivs, vectors, equivalents)
    reps = [iv for iv in equivalents if not dominated[iv]]
    focus_terms = tuple(term.casefold() for term in focus)
    events = {iv: [] for iv in reps}
    losses = {iv: [] for iv in reps}
    for index, (mode, shield, pos, opponent) in enumerate(cells):
        scores = [(iv, vectors[iv][index]) for iv in reps]
        best = max(r for _, r in scores)
        best_iv = next(iv for iv, r in scores if r == best)
        focused = any(term in opponent.casefold() for term in focus_terms)
        rivals = rival_summaries({iv: vectors[iv][index] for iv in equivalents})
        for iv, rating in scores:
            # "Unique >500" means every other supplied performance group is
            # <=500, including dominated candidates. Equivalent IVs are an
            # explicitly displayed alternative, not a distinct role.
            second, losing_rival = rivals[iv]
            kind = None
            if second is None and rating >= 500:
                kind = "available_matchup"
            elif second is not None:
                if rating > 500 and second <= 500:
                    kind = "unique_gt500"
                elif rating == 500 and second < 500:
                    kind = "unique_eq500"
                elif rating > 500 and rating == best and losing_rival:
                    kind = "best_crossover"
                elif rating > 500 and rating - second >= rules.meaningful_win_lead:
                    kind = "winning_margin"
                elif len(reps) == 1 and rating >= 500:
                    kind = "available_matchup"
            event = {"mode": mode, "shield": shield, "opponent": opponent, "opponent_index": pos,
                     "rating": rating, "next_best": second, "focus": focused,
                     "disadvantage": shield in SHIELDS[3:]}
            if kind:
                events[iv].append({**event, "kind": kind})
            if rating <= 500 < best:
                losses[iv].append({**event, "best_iv": best_iv, "best_rating": best})
    def priority(e):
        return (-int(e["focus"]), -int(e["kind"] == "unique_gt500"),
                -int(e["disadvantage"]), -(e["rating"] - (e["next_best"] if e["next_best"] is not None else 500)),
                MODES.index(e["mode"]), SHIELDS.index(e["shield"]), e["opponent"])
    recommendations, held = [], []
    shadow = "shadow" in candidate["species"].split("_") or candidate["species"].endswith("-shadow")
    for iv in reps:
        found = sorted(events[iv], key=priority)
        equivalent_rows = [{"ivs": x, "search_string": search_string(english_name, x, shadow, candidate['species'])} for x in equivalents[iv]]
        if not found:
            held.append({"ivs": iv, "status": "review", "reason": "完全支配はされていません。自動推薦の採用根拠が不足しています。",
                         "equivalent_candidates": equivalent_rows})
            continue
        unique_focus = any(e["focus"] and e["kind"] == "unique_gt500" for e in found)
        cross_role = any(e["focus"] for e in found) and any(e["disadvantage"] and e["kind"] == "unique_gt500" for e in found)
        grade = "S候補" if unique_focus or cross_role else "A候補"
        role = "重要対面対応型" if unique_focus else "不利シールド対応型" if any(e["disadvantage"] for e in found) else "特定対面対応型"
        if len(reps) == 1:
            role = "比較内の代表個体" if len(ivs) > 1 else "単独候補（比較対象なし）"
        example = found[0]
        reason = f'{example["opponent"]}・{example["mode"]}/{example["shield"]}でRating {example["rating"]:g}'
        if example["next_best"] is not None:
            reason += f'（他候補の最高 {example["next_best"]:g}）'
        reason += "。"
        loss = max(losses[iv], key=lambda e: (e["focus"], e["best_rating"] - e["rating"]), default=None)
        recommendations.append({"ivs": iv, "grade": grade, "role": role, "reason": reason,
                                "search_string": search_string(english_name, iv, shadow, candidate['species']),
                                "evidence_count": len(found), "evidence": found,
                                "tradeoff_count": len(losses[iv]), "tradeoff": loss,
                                "equivalent_candidates": equivalent_rows})
    recommendations.sort(key=lambda row: (row["grade"] != "S候補", priority(row["evidence"][0]),
                                            -len(row["evidence"]), -sum(vectors[row["ivs"]]) / len(cells), row["ivs"]))
    # Compare outcomes on the FULL matrix, never the evidence excerpts or just
    # opponent names. A higher Rating in an already-won cell is not a new role.
    # Draws must also be covered, by the SAME retained candidate across modes.
    outcomes = {iv: tuple(2 if r > 500 else 1 if r == 500 else 0
                          for r in vectors[iv]) for iv in reps}
    order = {row["ivs"]: index for index, row in enumerate(recommendations)}
    def covers(other, iv):
        a, b = outcomes[other], outcomes[iv]
        return (all(x >= y for x, y in zip(a, b))
                and (a != b or order[other] < order[iv]))
    kept = [row for row in recommendations
            if not any(covers(other["ivs"], row["ivs"])
                       for other in recommendations if other is not row)]
    covered = []
    for row in recommendations:
        if row in kept:
            continue
        covering = next(other for other in kept if covers(other["ivs"], row["ivs"]))
        covered.append({"ivs": row["ivs"], "covered_by": covering["ivs"],
                        "reason": "勝ち・引き分けの全条件が、残した1個体でカバーされています。",
                        "equivalent_candidates": row["equivalent_candidates"]})
    recommendations = kept
    # The full matrix/coverage audit stays unchanged, but copying to Pokémon GO
    # gets a small S-led selection rather than all minor specialist results.
    quota = (quota_for_target(candidate["species"], rules.ranking_quota, battle_rules)
             if rules.ranking_quota is not None else None)
    recommendations, held, additional = curate_for_box(
        recommendations, held, outcomes, vectors, cells, focus,
        english_name, candidate, search_string, shadow, limit=quota["limit"] if quota else 4, original_count=len(ivs))
    selected_ivs = {row["ivs"] for row in recommendations}
    # In box-first mode an old outcome-covering representative can itself be
    # deprioritized. Do not misleadingly claim that a hidden IV is covered by
    # an IV that the user was told to save.
    visible_covered = []
    for row in covered:
        if row["covered_by"] in selected_ivs:
            visible_covered.append(row)
        else:
            additional.append({
                "ivs": row["ivs"],
                "reason": "代表個体の役割と重複しますが、代表も今回の保存対象外です。",
                "equivalent_candidates": row["equivalent_candidates"],
            })
    covered = visible_covered
    order = {row["ivs"]: index for index, row in enumerate(recommendations)}
    # A surviving IV can look redundant when the UI shows a shared win.
    # Compare it to the MOST SIMILAR higher-ranked retained IV across all
    # opponents/modes/shields. A distinct outcome is required because otherwise
    # that higher-ranked IV would have covered the current one above.
    # Do not change selection or infer differences from sparse evidence lists.
    for position, row in enumerate(recommendations):
        earlier = recommendations[:position]
        if not earlier:
            row["comparison_peer"] = None
            row["comparison_differences"] = []
            row["comparison_difference_count"] = 0
            continue
        iv = row["ivs"]
        peer = max(earlier, key=lambda other: (
            sum(a == b for a, b in zip(outcomes[iv], outcomes[other["ivs"]])),
            order[other["ivs"]]))
        peer_iv = peer["ivs"]
        differences = []
        for index, (mode, shield, pos, opponent) in enumerate(cells):
            if outcomes[iv][index] <= outcomes[peer_iv][index]:
                continue
            differences.append({
                "mode": mode, "shield": shield, "opponent": opponent, "opponent_index": pos,
                "rating": vectors[iv][index], "peer_rating": vectors[peer_iv][index],
                "focus": any(term in opponent.casefold() for term in focus_terms),
                "disadvantage": shield in SHIELDS[3:]})
        # Prefer meaningful conditions; show at most three different opponent
        # records, leaving the full recommendation evidence untouched.
        differences.sort(key=lambda e: (
            -int(e["focus"]), -int(e["disadvantage"]), -int(e["rating"] > 500),
            -e["rating"], MODES.index(e["mode"]),
            SHIELDS.index(e["shield"]), e["opponent"]))
        seen_opponents = set()
        selected = []
        for evidence in differences:
            if evidence["opponent"] in seen_opponents:
                continue
            seen_opponents.add(evidence["opponent"])
            selected.append(evidence)
            if len(selected) == 3:
                break
        row["comparison_peer"] = peer_iv
        row["comparison_differences"] = selected
        row["comparison_difference_count"] = len(differences)
    for rank, row in enumerate(recommendations, 1):
        row["rank"] = rank
    matched_focus = [x for x in focus if any(x.casefold() in name.casefold() for _, _, _, name in cells)]
    # Full matrices only: sparse recommendation evidence cannot rank movesets.
    # Union wins describe a configuration's available matchups across input IVs.
    profile = {
        "version": 1,
        "axis_sha256": hashlib.sha256(json.dumps(
            [(mode, shield, pos, opponent) for mode, shield, pos, opponent in cells],
            ensure_ascii=False, separators=(",", ":")).encode()).hexdigest(),
        "mean_rating": sum(sum(v) for v in vectors.values()) / (len(ivs) * len(cells)),
        "iv_mean_ratings": {iv: sum(v) / len(cells) for iv, v in vectors.items()},
        "available_wins": "".join("1" if any(v[i] > 500 for v in vectors.values()) else "0"
                                  for i in range(len(cells))),
        "rating_count": len(ivs) * len(cells),
    }
    public_policy = asdict(rules)
    public_policy.pop("ranking_quota")
    result = {"format": "app-recommendations-v1", "complete": True, "policy": public_policy,
            **({"ranking_quota": quota, "cleanup_eligible": False} if quota else {}),
            "moveset_summary": profile,
            "explanation_version": "pairwise-v1",
            "grade_source": "project rule-based provisional candidates", "candidate": candidate,
            "english_name": english_name, "candidate_count": len(ivs),
            "candidate_ivs": ivs,
            "mode_count": len(matrices), "condition_count": len(matrices) * 6,
            "total_ratings_checked": len(cells) * len(ivs),
            "focus_opponents": focus, "unmatched_focus": [x for x in focus if x not in matched_focus],
            "recommendations": recommendations, "review_candidates": held,
            "additional_candidates": additional,
            "covered_candidates": covered,
            "dominated_by": {iv: by for iv, by in dominated.items() if by},
            "excluded": matrices["default"].manifest.get("excluded"),
            "counts_estimated_from_rating": True}
    if candidate["species"].startswith("gourgeist_") and pumpkin_form(candidate["species"]):
        # Default opponent IVs are the common axis even in a mixed simple/detailed batch.
        common = cells[:len(matrices["default"].opponents) * len(SHIELDS)]
        # Keep the viable pool before the local four-slot cap. A specialist
        # omitted within a size may add a matchup to the combined shortlist.
        common_length = len(common)
        result["size_comparison"] = {
            "axis": hashlib.sha256(json.dumps(common, ensure_ascii=False).encode()).hexdigest(),
            "focus": "".join("1" if any(term in opponent.casefold() for term in focus_terms) else "0"
                             for _, _, _, opponent in common),
            "opponents": matrices["default"].opponents,
            "rows": {
                iv: {
                    "outcomes": "".join("2" if value > 500 else "1" if value == 500 else "0"
                                        for value in vectors[iv][:common_length]),
                    "mean": sum(vectors[iv][:common_length]) / common_length,
                    "search_string": search_string(english_name, iv, shadow, candidate["species"]),
                }
                for iv in ivs
                if not dominated[iv] and any(value >= 500 for value in vectors[iv][:common_length])
            },
        }
    return result


def _attach_sandbox_matchups(selection, candidate, matrices, report):
    manifest = matrices['default'].manifest
    rules = manifest.get('rules') or {}
    if (manifest.get('cp_cap'), manifest.get('max_level')) != (1500, 50):
        return
    if rules.get('league') not in (None, 'great') or rules.get('cup_id') not in (None, 'all'):
        return
    levels = manifest.get('candidate_battle_levels') or {}
    # Matrix CSVs do not record an explicit starting Disguise override.
    def eligible(species):
        return species and species != 'mimikyu_busted' and not species.startswith('minior')

    if not levels or candidate.get('charged3') or not eligible(candidate['species']):
        return
    opponents = {mode: [r for r in report if r.get('mode') == mode] for mode in matrices}
    shield_pairs = dict(zip(SHIELDS, ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2))))

    def combatant(build, ivs, level, shields):
        species = build['species']
        initial = {'hp': 'full', 'energy': 0, 'stages': [0, 0], 'shields': shields}
        if species == 'mimikyu':
            initial['disguise'] = 'intact'
        return {'species_id': species, 'ivs': dict(zip(('attack', 'defense', 'hp'), ivs)),
                'level': level, 'moves': {'fast': build['fast'], 'charged': [build['charged1'], build['charged2']]},
                'initial': initial}

    for row in selection['recommendations']:
        if row['ivs'] not in levels:
            continue
        matchups = []
        seen = set()
        for evidence in (*row.get('comparison_differences', ()), *row['evidence']):
            mode = evidence.get('mode')
            pos = evidence.get('opponent_index')
            if (mode not in opponents or mode not in matrices
                    or not isinstance(pos, int) or isinstance(pos, bool)
                    or not 0 <= pos < len(opponents[mode])
                    or len(opponents[mode]) != len(matrices[mode].opponents)
                    or (mode, pos) in seen):
                continue
            opponent = opponents[mode][pos]
            if not eligible(opponent.get('species')):
                continue
            if candidate['species'] not in DISGUISE_SPECIES and opponent.get('species') not in DISGUISE_SPECIES:
                continue
            if not all(opponent.get(key) for key in ('species', 'fast', 'charged1', 'charged2', 'atk', 'def', 'hp', 'level')):
                continue
            own_shields, opp_shields = shield_pairs[evidence['shield']]
            spec = {'schema': 'battle-spec-v1', 'mode': 'sandbox',
                    'rules': {'league': 'great', 'cp_cap': 1500, 'max_level': 50, 'cup_id': 'all'},
                    'combatants': [combatant(candidate, map(int, row['ivs'].split('/')), levels[row['ivs']], own_shields),
                                   combatant(opponent, (int(opponent[k]) for k in ('atk', 'def', 'hp')),
                                             float(opponent['level']), opp_shields)],
                    'actions': [], 'shield_decisions': []}
            matchups.append({'opponent': evidence['opponent'], 'mode': mode, 'shield': evidence['shield'], 'spec': spec})
            seen.add((mode, pos))
            if len(matchups) == 3:
                break
        if matchups:
            row['sandbox_matchups'] = matchups


def _default_disguise_boundary_evaluator(iv_search):
    def _evaluate(matchup, own_ivs_str, side):
        std_spec = {**matchup['spec'], 'mode': 'standard'}
        comp = iv_search.compare_disguise_boundaries(std_spec, side=side, budget=2)
        intact_rating = busted_rating = None
        for entry in comp.get('battle_comparisons', ()):
            iv_obj = entry.get('ivs') or {}
            key = f"{iv_obj.get('attack')}/{iv_obj.get('defense')}/{iv_obj.get('hp')}"
            if key == own_ivs_str:
                intact_rating = entry['intact']['rating']
                busted_rating = entry['busted']['rating']
                break
        if intact_rating is None or busted_rating is None:
            target_idx = 0 if side == 'self' else 1
            ratings = {}
            for state_name in ('intact', 'busted'):
                combatants = [dict(c) for c in std_spec['combatants']]
                combatants[target_idx] = {
                    **combatants[target_idx],
                    'initial': {**combatants[target_idx]['initial'], 'disguise': state_name},
                }
                res = iv_search.service.simulate({**std_spec, 'combatants': combatants})
                if res.get('status') not in ('complete', 'partial'):
                    raise ValueError(f'Disguise boundary simulation failed for {state_name}')
                ratings[state_name] = res['rating']
            intact_rating, busted_rating = ratings['intact'], ratings['busted']
        return comp, intact_rating, busted_rating

    return _evaluate


def _attach_disguise_boundaries(selection, candidate, *, iv_search=None, disguise_boundary_evaluator=None):
    species_lower = str(candidate.get('species', '')).lower()
    evaluator = disguise_boundary_evaluator or (
        _default_disguise_boundary_evaluator(iv_search) if iv_search is not None else None
    )
    if evaluator is None:
        selection['disguise_boundaries_verified'] = False
        for rec in selection.get('recommendations', ()):
            if rec.get('sandbox_matchups'):
                rec['disguise_boundaries'] = {'status': 'unavailable', 'verified': False, 'comparisons': []}
        return

    verified_any = False
    for rec in selection.get('recommendations', ()):
        matchup = next(
            (m for m in (rec.get('sandbox_matchups') or ())
             if any(c.get('species_id') == 'mimikyu' for c in m['spec']['combatants'])),
            None,
        )
        if matchup is None:
            continue
        side = 'self' if species_lower in DISGUISE_SPECIES else 'opponent'
        comp, intact_rating, busted_rating = evaluator(matchup, rec['ivs'], side)
        changed = list(comp.get('changed_metrics') or ())
        shifted_count = int(comp.get('shifted_iv_count', 0))
        boundary_notes = (
            f"境界変化: {', '.join(changed)}（変動IV {shifted_count}件）"
            if changed else f"境界変化なし（変動IV {shifted_count}件）"
        )
        rec['disguise_boundaries'] = {
            'status': 'complete',
            'verified': True,
            'disguise_model': comp.get('disguise_model', 'provisional-v1'),
            'opponent': matchup['opponent'],
            'mode': matchup['mode'],
            'shield': matchup['shield'],
            'target_side': comp.get('target_side', side),
            'changed_metrics': changed,
            'shifted_iv_count': shifted_count,
            'eligible_iv_count': int(comp.get('eligible_iv_count', 0)),
            'intact_boundary_counts': dict((comp.get('intact') or {}).get('boundary_counts') or {}),
            'busted_boundary_counts': dict((comp.get('busted') or {}).get('boundary_counts') or {}),
            'boundary_diff': {
                metric: {'gained_count': diff['gained_count'], 'lost_count': diff['lost_count']}
                for metric, diff in (comp.get('boundary_diff') or {}).items()
            },
            'hp_unchanged': comp.get('hp_unchanged'),
            'cmp_unchanged': comp.get('cmp_unchanged'),
        }
        rec['disguise_comparison'] = {
            'opponent': matchup['opponent'],
            'shield': matchup['shield'],
            'intact_rating': intact_rating,
            'busted_rating': busted_rating,
            'rating_delta': busted_rating - intact_rating,
            'changed_metrics': changed,
            'shifted_iv_count': shifted_count,
            'boundary_notes': boundary_notes,
        }
        verified_any = True
    selection['disguise_boundaries_verified'] = verified_any


def recommendations_from_zip(archive: ZipFile, candidate: dict, english_name: str,
                             batch_mode: str, focus_opponents=None, policy=None,
                             *, iv_search=None, disguise_boundary_evaluator=None, battle_rules=None) -> dict:
    if batch_mode not in ("simple", "detailed"):
        raise ValueError("batch_mode must be simple or detailed")
    modes = ("default",) if batch_mode == "simple" else MODES
    matrices = {mode: load_selection_matrix(archive, mode) for mode in modes}
    selection = recommend(matrices, candidate, english_name, focus_opponents, policy,
                          battle_rules=battle_rules)
    opponent_report = _opponent_report(archive)
    has_disguise_opponent = _has_disguise_opponent(opponent_report, matrices)
    selection["provisional_disguise_opponent"] = has_disguise_opponent
    if has_disguise_opponent:
        selection["cleanup_eligible"] = False
    species_lower = str(candidate.get('species', '')).lower()
    if has_disguise_opponent or species_lower in DISGUISE_SPECIES:
        _attach_sandbox_matchups(selection, candidate, matrices, opponent_report)
        _attach_disguise_boundaries(
            selection, candidate,
            iv_search=iv_search,
            disguise_boundary_evaluator=disguise_boundary_evaluator,
        )
    if species_lower in DISGUISE_SPECIES:
        from pvpoke_mimikyu_tactics import classify_tactical_aptitudes
        selection['disguise_model'] = 'provisional-v1'
        selection['cleanup_eligible'] = False
        selection['plus_one_shield_as_primary_rank'] = False
        selection['disguise_notice'] = 'ミミッキュの「ばけのかわ」は仮仕様（provisional-v1）で計算しています。この結果だけで整理候補にしないでください。'
        for rec in selection.get('recommendations', ()):
            evidence = rec.get('evidence') or ()
            focus_wins = sum(1 for e in evidence if e.get('focus') and e.get('rating', 0) > 500)
            win_count = sum(1 for e in evidence if e.get('rating', 0) > 500)
            std_rating = max((e['rating'] for e in evidence), default=500)
            synthetic_eval = {
                'ivs': rec.get('ivs'),
                'by_tactic': {
                    'standard': {'win': win_count > 0, 'rating': std_rating},
                },
                'specialist_win_count': win_count,
                'focus_win': focus_wins > 0,
            }
            apt = classify_tactical_aptitudes(synthetic_eval)
            apt['shield_order_verified'] = False
            apt['shield_order_note'] = '標準マトリクス勝敗のみのため、シールド消費順（温存／早期消費）は未検証です。'
            rec['tactical_aptitudes'] = apt
        return selection
    if not species_lower.startswith('minior'):
        return selection
    # The oracle scores are only an optimistic experimental comparison of
    # three fixed tactical policies. Never hide that from someone deciding
    # which physical Pokemon to keep.
    name = 'minior_strategy_evidence.json'
    if name not in archive.namelist():
        raise ValueError('メテノ戦術比較データが欠けています。古い計算結果を推薦に使用しません')
    evidence = json.loads(archive.read(name).decode('utf-8'))
    if evidence.get('version') != 'experimental-max-per-matchup-v1' or not isinstance(evidence.get('rows'), list):
        raise ValueError('メテノ戦術比較データの形式が不正です')
    rows = evidence['rows']
    valid_ivs = set(selection['candidate_ivs'])
    expected = len(valid_ivs) * len(modes) * 6 * len(load_selection_matrix(archive, modes[0]).opponents)
    if len(rows) != expected or any(
        entry.get('candidate_iv') not in valid_ivs or
        entry.get('selected') not in ('instant', 'hold', 'adaptive') or
        not all(type(entry.get(key)) in (int, float) and 0 <= entry[key] <= 1000
                for key in ('rating', 'instant', 'hold', 'adaptive')) or
        entry['rating'] != max(entry['instant'], entry['hold'], entry['adaptive'])
        for entry in rows
    ):
        raise ValueError('メテノ戦術比較データが計算条件と一致しません')
    for recommendation in selection['recommendations']:
        iv_rows = [entry for entry in rows if entry['candidate_iv'] == recommendation['ivs']]
        hold_flips = [entry for entry in iv_rows if entry['hold'] > 500 >= entry['instant']]
        smart_flips = [entry for entry in iv_rows if entry['adaptive'] > 500 >= max(entry['instant'], entry['hold'])]
        examples = sorted(hold_flips, key=lambda e: (
            -int(e['selected'] == 'hold'), -(e['hold'] - e['instant']),
            e['opponent'], e['shield']))[:3]
        recommendation['minior_strategy'] = {
            'hold_win_flip_count': len(hold_flips),
            'adaptive_win_flip_count': len(smart_flips),
            'hold_win_flip_examples': [{
                'opponent': e['opponent'], 'shield': e['shield'],
                'instant': e['instant'], 'hold': e['hold'],
            } for e in examples],
        }
    selection['minior_experimental'] = {
        'version': evidence['version'],
        'verified_live': False,
        'optimistic_oracle': True,
        'note': '各対面の戦術を後から選んだ上限評価です。実機のCP・レベル変動と戦術再現性は未検証です。',
    }
    return selection

