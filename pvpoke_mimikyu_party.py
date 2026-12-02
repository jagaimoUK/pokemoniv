"""Phase 4: Mimikyu party roles, switch tactics, 6->3 selection, 3v3 execution, and future meta alignment."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

from pvpoke_battle_service import DISGUISE_MODEL
from pvpoke_child_env import child_environment
from pvpoke_party_core import choose_three, legal_triples, lookup, team_summary

ROOT = Path(__file__).resolve().parent
TEAM3V3_RUNNER = ROOT / 'pvpoke_team3v3_disguise.js'


def is_species_eligible_for_rules(species_id: str, rules: dict | None) -> tuple[bool, str | None]:
    """Verify league/cup eligibility instead of assuming Mimikyu is legal everywhere (§7.3)."""
    sid = str(species_id or '').strip().lower()
    if not rules:
        return True, None
    cup_id = str(rules.get('cup_id') or 'all').strip().lower()
    excluded = {str(x).strip().lower() for x in (rules.get('banned_species') or rules.get('exclude_species') or ())}
    included = {str(x).strip().lower() for x in (rules.get('allowed_species') or rules.get('include_species') or ())}
    if cup_id in ('competitors_cup_2026', 'worlds_2026_competitors') and sid in ('mimikyu', 'mimikyu_busted'):
        return False, f'{cup_id} ではミミッキュは参加不可'
    if sid in excluded:
        return False, f'{cup_id} の除外リストに含まれています'
    if included and sid not in included:
        return False, f'{cup_id} の参加許可リストに含まれていません'
    return True, None


def run_team3v3_script(handoff: dict, script: list[list[str]], *,
                       gamemaster_path: str | Path,
                       pvpoke_source: str | Path,
                       options: dict | None = None) -> dict:
    """Run headless PR #123-compatible 3v3 team simulation with Mimikyu Disguise support."""
    payload = {
        'handoff': handoff,
        'script': script,
        'options': {
            'gamemasterPath': str(gamemaster_path),
            **(options or {}),
        },
    }
    proc = subprocess.run(
        ['node', str(TEAM3V3_RUNNER)],
        input=json.dumps(payload, ensure_ascii=False, separators=(',', ':')),
        text=True,
        capture_output=True,
        check=True,
        timeout=20,
        env=child_environment({'PVP_PVPOKE_SOURCE': str(pvpoke_source)}),
    )
    return json.loads(proc.stdout)


def evaluate_mimikyu_switch_tactics(*, lead_row: dict, safe_switch_row: dict,
                                    opponent_lead_row: dict, chaser_row: dict,
                                    mimikyu_role_row: dict, backline_row: dict,
                                    gamemaster_path: str | Path,
                                    pvpoke_source: str | Path,
                                    shields: tuple[int, int] = (2, 2)) -> dict:
    """Evaluate catch-switch success vs fail risk and Disguise preserve/re-entry in real 3v3 (§7.2)."""
    def _team_row(row, cid):
        return {**row, 'combatant_id': cid, 'roster_clause_id': row['species']}

    own_team = [
        _team_row(lead_row, 'own_0'),
        _team_row(mimikyu_role_row, 'own_1_mimikyu'),
        _team_row(backline_row, 'own_2'),
    ]
    opp_team = [
        _team_row(opponent_lead_row, 'opp_0'),
        _team_row(chaser_row, 'opp_1'),
        _team_row(safe_switch_row, 'opp_2'),
    ]
    handoff = {
        'schema': 'rl-private-3v3-handoff-v1',
        'ruleset_id': 'great-open-1500',
        'own_team': own_team,
        'opponent_team': opp_team,
    }

    # Case 1: Catch switch onto opponent charged attack -> opponent energy spent, Mimikyu busted
    catch_success_script = [
        ['fast', 'fast'],
        ['wait', 'wait'],
        ['switch_1', 'charge_0'],
        ['shield_no', 'wait'],
        ['wait', 'wait'],
        ['fast', 'fast'],
    ]
    catch_success = run_team3v3_script(
        handoff, catch_success_script,
        gamemaster_path=gamemaster_path, pvpoke_source=pvpoke_source,
        options={'shields': list(shields), 'initial': [[{}, {}, {}], [{'energy_points': 65}, {}, {}]]},
    )

    # Case 2: Catch switch failure (opponent holds charge / throws fast + counter-switch)
    catch_fail_script = [
        ['fast', 'fast'],
        ['wait', 'wait'],
        ['switch_1', 'fast'],
        ['wait', 'wait'],
        ['wait', 'switch_1'],
        ['fast', 'fast'],
    ]
    catch_fail = run_team3v3_script(
        handoff, catch_fail_script,
        gamemaster_path=gamemaster_path, pvpoke_source=pvpoke_source,
        options={'shields': list(shields), 'initial': [[{}, {}, {}], [{'energy_points': 65}, {}, {}]]},
    )

    # Case 3: Mimikyu starts busted (+ normal buff [-2, -2]), switches out, clock resets, re-enters -> keeps busted -1 Def & clears normal buff
    mim_lead_team = [
        _team_row(mimikyu_role_row, 'own_0_mimikyu'),
        _team_row(lead_row, 'own_1'),
        _team_row(backline_row, 'own_2'),
    ]
    reentry_handoff = {**handoff, 'own_team': mim_lead_team}
    # Start busted with extra normal [0, -2] (total [0,-3]), switch to slot 1, pass turns, switch back to slot 0
    reentry_script = [
        ['switch_1', 'wait'],
        *([['wait', 'wait']] * 92),  # 46 seconds to clear switch timer (45,000ms)
        ['switch_0', 'wait'],
    ]
    reentry = run_team3v3_script(
        reentry_handoff, reentry_script,
        gamemaster_path=gamemaster_path, pvpoke_source=pvpoke_source,
        options={'shields': list(shields),
                 'initial': [[{'disguise': 'busted', 'buffs': [0, -2]}, {}, {}], [{}, {}, {}]]},
    )

    catch_mim_after = catch_success['replay']['state']['sides'][0]['team'][1]
    fail_mim_after = catch_fail['replay']['state']['sides'][0]['team'][1]
    reentry_mim_after = reentry['replay']['state']['sides'][0]['team'][0]

    return {
        'disguise_model': DISGUISE_MODEL,
        'assume_catch_always_succeeds': False,
        'switch_timer_ms_rule': 45000,
        'catch_switch_success': {
            'realized': True,
            'disguise_events': catch_success['replay']['disguise_events'],
            'mimikyu_hp_after': catch_mim_after['hp'],
            'mimikyu_disguise_after': catch_mim_after.get('disguise'),
            'mimikyu_buffs_after': catch_mim_after['buffs'],
            'opponent_energy_after': catch_success['replay']['state']['sides'][1]['team'][0]['energy_points'],
            'own_switch_timer_ms': catch_success['replay']['state']['sides'][0]['switch_timer_ms'],
        },
        'catch_switch_failure': {
            'realized_catch': False,
            'opponent_counter_switched': catch_fail['replay']['state']['sides'][1]['active_slot'] == 1,
            'mimikyu_disguise_after': fail_mim_after.get('disguise'),
            'own_switch_timer_ms': catch_fail['replay']['state']['sides'][0]['switch_timer_ms'],
            'opponent_held_energy': catch_fail['replay']['state']['sides'][1]['team'][0]['energy_points'],
        },
        'busted_reentry': {
            'mimikyu_disguise_after': reentry_mim_after.get('disguise'),
            'mimikyu_buffs_after': reentry_mim_after['buffs'],
            'native_penalty_preserved_once': reentry_mim_after.get('disguise') == 'busted' and reentry_mim_after['buffs'] == [0, -1],
            'events': [e for e in reentry['replay']['events'] if e['kind'] == 'switch'],
        },
    }


def evaluate_party_mimikyu_roles(team_3v3_baseline: dict | None,
                                 team_3v3_with_shield_save: dict | None,
                                 switch_eval: dict | None = None) -> dict:
    """Evaluate lead/safe-switch/closer roles WITHOUT awarding unconditional shield-save bonuses (§7.1)."""
    verified_backline_benefit = False
    benefit_evidence = '未検証：後続による節約シールド・相手防御低下の実利用を確認できていないため無条件加点しません'
    backline_hp_delta = None
    backline_outcome_improved = False

    if team_3v3_baseline and team_3v3_with_shield_save:
        base_out = team_3v3_baseline['replay']['result']['outcome'] if team_3v3_baseline['replay'].get('result') else None
        save_out = team_3v3_with_shield_save['replay']['result']['outcome'] if team_3v3_with_shield_save['replay'].get('result') else None
        base_hp_sum = sum(m['hp'] for m in team_3v3_baseline['replay']['state']['sides'][0]['team'])
        save_hp_sum = sum(m['hp'] for m in team_3v3_with_shield_save['replay']['state']['sides'][0]['team'])
        backline_hp_delta = save_hp_sum - base_hp_sum
        backline_outcome_improved = (save_out == 'self_ko_win' and base_out != 'self_ko_win') or (
            save_out == base_out and save_out == 'self_ko_win' and backline_hp_delta > 0
        )
        if backline_outcome_improved or (backline_hp_delta > 0 and save_out != 'opponent_ko_win'):
            verified_backline_benefit = True
            benefit_evidence = f'3対3実対戦で後続の利益を確認（HP差={backline_hp_delta:+d}, 終局={base_out}->{save_out}）'

    shield_bonus = 0.25 if verified_backline_benefit else 0.0
    role_scores = {
        'lead': 0.5 + shield_bonus,
        'safe_switch': 0.6 if (switch_eval and switch_eval['catch_switch_success']['disguise_events']) else 0.4,
        'closer': 0.5 + (0.2 if verified_backline_benefit else 0.0),
    }
    return {
        'disguise_model': DISGUISE_MODEL,
        'role_scores': role_scores,
        'unconditional_shield_bonus_applied': False,
        'verified_backline_benefit': verified_backline_benefit,
        'backline_hp_delta': backline_hp_delta,
        'backline_outcome_improved': backline_outcome_improved,
        'benefit_evidence': benefit_evidence,
    }


def choose_three_with_disguise(own_6: list[str], enemy_6: list[str], matrix: dict, *,
                               species_by_id: dict[str, str],
                               rules: dict | None = None,
                               clause: dict | None = None,
                               enemy_clause: dict | None = None,
                               actual_3v3_evaluations: dict[tuple[str, ...], dict] | None = None,
                               opponent_lineup_is_hidden: bool = True) -> dict:
    """Compute legal 6->3 selection separating 1v1 static estimates from real 3v3 simulations (§7.1, §7.3)."""
    eligible_own = []
    ineligible = []
    for member_id in own_6:
        ok, reason = is_species_eligible_for_rules(species_by_id.get(member_id, member_id), rules)
        if ok:
            eligible_own.append(member_id)
        else:
            ineligible.append({'id': member_id, 'species': species_by_id.get(member_id), 'reason': reason})

    eligible_enemy = [
        eid for eid in enemy_6
        if is_species_eligible_for_rules(species_by_id.get(eid, eid), rules)[0]
    ]
    if len(list(legal_triples(eligible_own, clause=clause))) == 0:
        return {
            'status': 'no_legal_triple',
            'ineligible_members': ineligible,
            'rules': rules or {'cup_id': 'all'},
            'from_1v1_estimate': None,
            'from_3v3_simulation': None,
        }

    # 1v1 static estimate using public 6-mon roster only (never peeking at opponent's chosen 3).
    from_1v1 = choose_three(
        eligible_own, eligible_enemy, matrix,
        clause=clause, enemy_clause=enemy_clause,
    )
    from_3v3 = None
    if actual_3v3_evaluations:
        ranked_3v3 = []
        for triple, res in actual_3v3_evaluations.items():
            if not set(triple).issubset(set(eligible_own)):
                continue
            ranked_3v3.append({
                'selection': list(triple),
                'outcome': res.get('outcome'),
                'turns': res.get('turns'),
                'elapsed_ms': res.get('elapsed_ms'),
                'disguise_events': res.get('disguise_events', []),
                'training_eligible': bool(res.get('training_eligible', False)),
            })
        from_3v3 = {
            'evaluated_triples': ranked_3v3,
            'based_on_real_3v3': True,
        }

    return {
        'status': 'calculated',
        'disguise_model': DISGUISE_MODEL,
        'cleanup_eligible': False,
        'rules_checked': True,
        'cup_id': (rules or {}).get('cup_id', 'all'),
        'ineligible_members': ineligible,
        'opponent_lineup_is_hidden': bool(opponent_lineup_is_hidden),
        'assumes_hidden_opponent_selection': False,
        'distinct_from_1v1_estimate': True,
        'from_1v1_estimate': from_1v1,
        'from_3v3_simulation': from_3v3 or {
            'evaluated_triples': [],
            'based_on_real_3v3': False,
            'note': '実際の3対3計算はまだ実行されていません（1対1推定と分離）',
        },
    }


def plus_one_shield_transition_status(disguise_model: str = DISGUISE_MODEL, *,
                                        m04_m05_m07_verified: bool = False,
                                        retire_approx: bool = False) -> dict:
    """Gate the retirement of the transitional +1-shield approximation (§5.5, Phase 5)."""
    retired = bool(m04_m05_m07_verified or retire_approx or disguise_model != 'provisional-v1')
    return {
        'disguise_model': disguise_model,
        'm04_m05_m07_verified': bool(m04_m05_m07_verified),
        'plus_one_shield_as_primary_rank': False,
        'plus_one_shield_retired': retired,
        'keep_comparison_only': not retired,
        'policy': ('実機検証（M-04/M-05/M-07）完了または廃止指定により、＋1シールド近似評価は完全廃止されました。'
                   if retired else
                   '仮仕様（provisional-v1）の移行期間中のため比較参考値のみ保持し、推薦順位の主要根拠には使用しません。'),
    }


def evaluate_future_meta_with_mimikyu(roster: list[str], meta_rows: list[dict],
                                      matrix: dict, scenario: dict, *,
                                      m04_m05_m07_verified: bool = False,
                                      retire_plus_one_approx: bool = False) -> dict:
    """Evaluate a roster under PR #126-compatible future meta weights without +1 shield ranking bias (§5.5, Phase 4/5)."""
    spec_weights = scenario.get('weights') or {}
    row_weights = {}
    groups = {}
    for row in meta_rows:
        sp = str(row.get('species', '')).lower()
        w = float(spec_weights.get(sp, 0.0))
        if w > 0:
            groups.setdefault(sp, []).append(row['id'])
    total_w = sum(float(spec_weights[sp]) for sp in groups)
    if total_w <= 0:
        raise ValueError('Scenario weights do not match any meta rows')
    for sp, ids in groups.items():
        per_row = float(spec_weights[sp]) / total_w / len(ids)
        for rid in ids:
            row_weights[rid] = per_row

    opponents = list(row_weights)
    direct_1_1 = team_summary(roster, opponents, matrix, row_weights, shields=(1, 1))
    direct_2_2 = team_summary(roster, opponents, matrix, row_weights, shields=(2, 2))

    transition = plus_one_shield_transition_status(
        DISGUISE_MODEL,
        m04_m05_m07_verified=m04_m05_m07_verified,
        retire_approx=retire_plus_one_approx,
    )
    # Optional transitional +1-shield comparison only (retired once live specs verified, §5.5).
    mim_ids = [row['id'] for row in meta_rows if str(row.get('species', '')).lower() in ('mimikyu', 'mimikyu_busted') and row['id'] in row_weights]
    plus_one_comparison = None
    if mim_ids and transition['keep_comparison_only']:
        con_matrix = dict(matrix)
        for own in roster:
            for tid in mim_ids:
                r11 = lookup(matrix, own, tid, (1, 1))
                r12 = lookup(matrix, own, tid, (1, 2))
                if r11 is not None and r12 is not None:
                    con_matrix[(own, tid, (1, 1))] = min(r11, r12)
        plus_one_comparison = team_summary(roster, opponents, con_matrix, row_weights, shields=(1, 1))

    return {
        'scenario_id': scenario.get('id'),
        'scenario_name': scenario.get('name'),
        'disguise_model': DISGUISE_MODEL,
        'cleanup_eligible': False,
        'plus_one_shield_as_primary_rank': False,
        'plus_one_shield_retired': transition['plus_one_shield_retired'],
        'plus_one_shield_transition': transition,
        'direct_summary_2_2': direct_2_2,
        'direct_summary_1_1': direct_1_1,
        'comparison_only_plus_one_shield': plus_one_comparison,
    }
