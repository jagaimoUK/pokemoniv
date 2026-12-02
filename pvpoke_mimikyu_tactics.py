"""Mimikyu Disguise tactical evaluation, aptitude classification, and staged counter search."""
from __future__ import annotations

import math
from time import perf_counter

from pvpoke_battle_service import DISGUISE_MODEL
from pvpoke_direct_backend import DirectMatrixError

APTITUDE_LABELS = {
    'stable': '安定型',
    'disguise_preserve': 'ばけのかわ温存型',
    'early_consume': '早期消費型',
    'matchup_specialist': '対面特化型',
    'conditional_tactic': '条件付き戦術型',
}

COUNTER_TAGS = {
    'consistent_winner': '安定勝利',
    'iv_flip': 'IV境界逆転',
    'shield_tactic_flip': '戦術で勝敗変化',
    'low_cost_disguise_breaker': '低コストばけのかわ剥がし',
    'favorable_residual': '不利対面でも後続有利残し',
    'irreplaceable_role': 'パーティ内代替困難',
}


OPEN_TEAMSHEET_CUPS = frozenset({
    'open_teamsheet', 'play_pokemon_championship', 'show_six_open_teamsheet',
})


def _combat_row(service_row: dict) -> dict:
    keys = ('species', 'fast', 'charged1', 'charged2', 'atk', 'def', 'hp', 'level', 'cp')
    row = {k: service_row[k] for k in keys}
    for opt in ('mega_level', 'charged3'):
        if opt in service_row and service_row[opt] is not None:
            row[opt] = service_row[opt]
    return row


def _public_moves_allowed(spec: dict, *, open_teamsheet: bool | None = None) -> bool:
    """Allow opponent equipped moves only when open-teamsheet tournament rules apply (§5.4)."""
    if open_teamsheet is not None:
        if type(open_teamsheet) is not bool:
            raise ValueError('open_teamsheet must be a boolean')
        return open_teamsheet
    rules = spec.get('rules') or {}
    if 'open_team_sheets' in rules:
        return rules.get('open_team_sheets') is True
    cup_id = str(rules.get('cup_id') or 'all').strip().lower()
    return cup_id in OPEN_TEAMSHEET_CUPS


def _legal_policies_for_side(shields_count: int, disguise_state: str | None,
                             *, backline_shield_value: float = 0.0,
                             public_moves: bool = False) -> tuple[list[dict], list[dict]]:
    """Return (legal_tactics, excluded_illegal_tactics) enforcing shield legality."""
    pm = bool(public_moves)
    legal = [
        {'id': 'standard', 'label': '標準PvPoke戦術',
         'policy': {'kind': 'standard'}, 'bait': True, 'public_moves': False, 'live_observable': False},
        {'id': 'consume_first', 'label': 'ばけのかわを先に消費',
         'policy': {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0, 'disguise_mode': 'consume_first'},
         'bait': True, 'public_moves': pm, 'live_observable': True},
    ]
    excluded = []

    if shields_count >= 1 and disguise_state == 'intact':
        legal.append({
            'id': 'preserve_1', 'label': 'シールド1枚で温存',
            'policy': {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0, 'disguise_mode': 'preserve_1'},
            'bait': True, 'public_moves': pm, 'live_observable': True,
        })
    else:
        reason = 'ばけのかわが未発動ではないため選択不可' if disguise_state != 'intact' else 'シールド残数0のため選択不可'
        excluded.append({'id': 'preserve_1', 'reason': reason})

    if shields_count >= 2 and disguise_state == 'intact':
        legal.append({
            'id': 'preserve_2', 'label': 'シールド2枚で温存',
            'policy': {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0, 'disguise_mode': 'preserve_2'},
            'bait': True, 'public_moves': pm, 'live_observable': True,
        })
    else:
        reason = 'ばけのかわが未発動ではないため選択不可' if disguise_state != 'intact' else f'シールド残数{shields_count}（2枚未満）のため選択不可'
        excluded.append({'id': 'preserve_2', 'reason': reason})

    if shields_count >= 1:
        legal.append({
            'id': 'conserve_backline', 'label': '後続のためにシールド温存',
            'policy': {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': max(1, min(2, shields_count)),
                       'disguise_mode': 'dynamic' if disguise_state == 'intact' else 'consume_first'},
            'bait': True, 'public_moves': pm, 'live_observable': True,
            'backline_shield_value': max(0.5, float(backline_shield_value or 0.5)),
        })
    else:
        excluded.append({'id': 'conserve_backline', 'reason': 'シールド残数0のため後続温存の分岐なし'})

    legal.append({
        'id': 'dynamic', 'label': '公開観測による動的判断',
        'policy': {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0,
                   'disguise_mode': 'dynamic' if disguise_state == 'intact' else 'consume_first'},
        'bait': True, 'public_moves': pm, 'live_observable': True,
        'backline_shield_value': float(backline_shield_value or 0.0),
    })
    return legal, excluded


def _run_policy(service, base_payload: dict, *, self_policy: dict, opp_policy: dict,
                bait=(True, True), public_moves: bool = True,
                backline_shield_value: float = 0.0) -> dict:
    req = {
        'self': _combat_row(base_payload['self']),
        'opponent': _combat_row(base_payload['opponent']),
        'shields': list(base_payload['shields']),
        'initial': [dict(s) for s in base_payload['initial']],
        'bait': list(bait),
        'attack_policies': list(base_payload.get('attack_policies', ['standard', 'standard'])),
        'shield_policies': [self_policy, opp_policy],
        'public_moves': bool(public_moves),
        'backline_shield_value': float(backline_shield_value),
    }
    if 'cp_cap' in base_payload:
        req['cp_cap'] = int(base_payload['cp_cap'])
    return service.client.strategy('detail', req)


def _side_outcome_metrics(res: dict, eval_side: int) -> tuple[int, int, bool, bool, bool]:
    """Return (side_rating, self_rating, is_win, is_loss, is_timeout) from eval_side's perspective."""
    self_rating = int(res['rating'])
    if eval_side == 0:
        side_rating = self_rating
        win_outcome, loss_outcome = 'self_ko_win', 'opponent_ko_win'
    else:
        terminal = res.get('terminal') or ()
        if (len(terminal) >= 2 and terminal[0].get('max_hp', 0) > 0
                and terminal[1].get('max_hp', 0) > 0):
            hp0, max0 = terminal[0]['hp'], terminal[0]['max_hp']
            hp1, max1 = terminal[1]['hp'], terminal[1]['max_hp']
            side_rating = math.floor((hp1 / max1 + (max0 - hp0) / max0) * 500)
        else:
            side_rating = 1000 - self_rating
        win_outcome, loss_outcome = 'opponent_ko_win', 'self_ko_win'
    outcome = res.get('outcome')
    is_timeout = outcome == 'timeout'
    is_win = outcome == win_outcome
    is_loss = outcome == loss_outcome
    return side_rating, self_rating, is_win, is_loss, is_timeout


def _summarize_run(tactic_id: str, label: str, res: dict, *,
                   live_observable: bool, eval_side: int = 0) -> dict:
    side_rating, self_rating, is_win, is_loss, is_timeout = _side_outcome_metrics(res, eval_side)
    return {
        'tactic_id': tactic_id,
        'label': label,
        'live_observable': live_observable,
        'target_side': 'self' if eval_side == 0 else 'opponent',
        'outcome': res.get('outcome'),
        'rating': side_rating,
        'self_rating': self_rating,
        'win': is_win,
        'loss': is_loss,
        'timed_out': is_timeout,
        'turns': res.get('turns'),
        'shields_used': list(res.get('shields_used', [0, 0])),
        'terminal': [
            {
                'hp': s['hp'],
                'max_hp': s['max_hp'],
                'energy_points': s['energy_points'],
                'shields': s['shields'],
                'buffs': list(s.get('buffs', [0, 0])),
                **({'disguise': s['disguise']} if 'disguise' in s else {}),
            }
            for s in res['terminal']
        ],
    }


def evaluate_mimikyu_tactics(service, request: dict, *, target_side: str = 'auto',
                             backline_shield_value: float = 0.0,
                             open_teamsheet: bool | None = None) -> dict:
    """Evaluate legal shield tactics and emit the 5 independent Spec §5.3 outputs."""
    if target_side not in ('auto', 'self', 'opponent'):
        raise ValueError('target_side must be auto, self, or opponent')
    if not isinstance(backline_shield_value, (int, float)) or not 0.0 <= float(backline_shield_value) <= 2.0:
        raise ValueError('backline_shield_value must be between 0.0 and 2.0')

    spec, payload = service._prepare(request)
    if spec['mode'] != 'standard':
        raise ValueError('Tactical comparison requires a standard battle spec')
    combatants = spec['combatants']
    mim_sides = [i for i, c in enumerate(combatants) if c['species_id'] == 'mimikyu']
    if not mim_sides:
        raise ValueError('At least one side must be mimikyu')
    eval_side = mim_sides[0] if target_side == 'auto' else (0 if target_side == 'self' else 1)

    public_moves_allowed = _public_moves_allowed(spec, open_teamsheet=open_teamsheet)
    shields_on_side = payload['shields'][eval_side]
    disguise_state = payload['initial'][eval_side].get('disguise', 'intact')
    legal_tactics, excluded_illegal = _legal_policies_for_side(
        shields_on_side, disguise_state, backline_shield_value=backline_shield_value,
        public_moves=public_moves_allowed,
    )

    by_tactic = {}
    standard_eval = None
    for spec_item in legal_tactics:
        pol = spec_item['policy']
        if eval_side == 0:
            s_pol, o_pol = pol, {'kind': 'standard'}
            bait_pair = (spec_item['bait'], True)
        else:
            s_pol, o_pol = {'kind': 'standard'}, pol
            bait_pair = (True, spec_item['bait'])
        res = _run_policy(
            service, payload, self_policy=s_pol, opp_policy=o_pol,
            bait=bait_pair,
            public_moves=spec_item['public_moves'],
            backline_shield_value=spec_item.get('backline_shield_value', backline_shield_value),
        )
        summary = _summarize_run(
            spec_item['id'], spec_item['label'], res,
            live_observable=spec_item['live_observable'], eval_side=eval_side,
        )
        by_tactic[spec_item['id']] = summary
        if spec_item['id'] == 'standard':
            standard_eval = summary

    live_runs = [row for row in by_tactic.values() if row['live_observable']]
    worst_explored_case = (
        min(live_runs, key=lambda r: (r['win'], not r['loss'], r['rating'], r['tactic_id']))
        if live_runs else standard_eval
    )

    # Compare opponent-action-dependent win conditions (e.g. opponent no-bait or alternate shield policy)
    # without conflating them with guaranteed live wins.
    opp_action_wins = []
    other_side = 1 - eval_side
    opp_variants = [
        ('opponent_no_bait', {'kind': 'standard'}, (True, False)),
    ]
    if payload['shields'][other_side] >= 1:
        opp_variants.append((
            'opponent_conserve',
            {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 1, 'disguise_mode': 'consume_first'},
            (True, True),
        ))
    for var_id, var_opp_pol, var_bait in opp_variants:
        s_pol = {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0, 'disguise_mode': 'dynamic' if disguise_state == 'intact' else 'consume_first'}
        if eval_side == 0:
            res = _run_policy(service, payload, self_policy=s_pol, opp_policy=var_opp_pol,
                              bait=var_bait, public_moves=public_moves_allowed,
                              backline_shield_value=backline_shield_value)
        else:
            res = _run_policy(service, payload, self_policy=var_opp_pol, opp_policy=s_pol,
                              bait=(var_bait[1], var_bait[0]), public_moves=public_moves_allowed,
                              backline_shield_value=backline_shield_value)
        side_rating, self_rating, is_win, _, _ = _side_outcome_metrics(res, eval_side)
        if is_win:
            opp_action_wins.append({
                'condition': var_id,
                'rating': side_rating,
                'self_rating': self_rating,
                'outcome': res['outcome'],
                'depends_on_opponent_action': True,
            })

    complete_info_theoretical_wins = [
        row for row in by_tactic.values()
        if not row['live_observable'] and row['win']
    ]
    if not public_moves_allowed:
        open_pol = {'kind': 'conserve', 'danger_ratio': 0.95, 'reserve': 0,
                    'disguise_mode': 'dynamic' if disguise_state == 'intact' else 'consume_first'}
        if eval_side == 0:
            open_res = _run_policy(service, payload, self_policy=open_pol, opp_policy={'kind': 'standard'},
                                  bait=(True, True), public_moves=True,
                                  backline_shield_value=backline_shield_value)
        else:
            open_res = _run_policy(service, payload, self_policy={'kind': 'standard'}, opp_policy=open_pol,
                                  bait=(True, True), public_moves=True,
                                  backline_shield_value=backline_shield_value)
        _, _, open_win, _, _ = _side_outcome_metrics(open_res, eval_side)
        if open_win:
            complete_info_theoretical_wins.append(
                _summarize_run(
                    'theoretical_open_info', '完全情報（相手技公開仮定）', open_res,
                    live_observable=False, eval_side=eval_side,
                )
            )

    return {
        'target_side': 'self' if eval_side == 0 else 'opponent',
        'disguise_model': DISGUISE_MODEL,
        'cleanup_eligible': False,
        'plus_one_shield_used': False,
        'plus_one_shield_as_primary_rank': False,
        'public_observation_only': True,
        'information_regime': 'open_teamsheet' if public_moves_allowed else 'blind_public_observation',
        'public_moves_used': public_moves_allowed,
        'naive_average_is_live_winrate': False,
        'mathematically_guaranteed_worst': False,
        'standard_eval': standard_eval,
        'by_tactic': by_tactic,
        'excluded_illegal_tactics': excluded_illegal,
        'worst_explored_case': {
            **worst_explored_case,
            'mathematically_guaranteed_worst': False,
            'scope_note': '探索済みかつ実戦で合法に成立する戦術範囲内の最悪条件',
        },
        'opponent_action_dependent_wins': opp_action_wins,
        'complete_info_theoretical_wins': complete_info_theoretical_wins,
    }


def _is_tactic_win(row: object) -> bool:
    if not isinstance(row, dict):
        return False
    if row.get('outcome') == 'timeout' or row.get('timed_out'):
        return False
    if 'win' in row:
        return bool(row['win'])
    return row.get('rating', 0) > 500


def classify_tactical_aptitudes(candidate_eval: dict, *, owned_ivs: tuple[str, ...] | list[str] = ()) -> dict:
    """Classify a Mimikyu candidate into non-exclusive explanatory tactical labels (§6.2).

    Never overrides primary selection with mean rating alone and never splits storage per label.
    """
    by_tactic = candidate_eval.get('by_tactic') or {}
    std = by_tactic.get('standard') or candidate_eval.get('standard_eval') or {}
    consume = by_tactic.get('consume_first') or {}
    preserve_1 = by_tactic.get('preserve_1') or {}
    preserve_2 = by_tactic.get('preserve_2') or {}
    dynamic = by_tactic.get('dynamic') or {}
    backline = by_tactic.get('conserve_backline') or {}
    side_idx = 1 if candidate_eval.get('target_side') == 'opponent' else 0

    labels = []
    reasons = {}

    live_rows = [r for r in by_tactic.values() if isinstance(r, dict) and 'rating' in r]
    if _is_tactic_win(std) and sum(1 for r in live_rows if _is_tactic_win(r)) >= max(2, len(live_rows) // 2 + 1):
        labels.append('stable')
        reasons['stable'] = '標準戦術および複数の合法戦術で安定して勝利を維持'

    best_preserve = max(
        (r for r in (preserve_1, preserve_2) if isinstance(r, dict) and 'rating' in r),
        key=lambda r: (int(_is_tactic_win(r)), r['rating']),
        default=None,
    )
    if best_preserve and (_is_tactic_win(best_preserve) and (
        not _is_tactic_win(consume) or best_preserve['rating'] >= consume.get('rating', 0) + 15
    )):
        labels.append('disguise_preserve')
        reasons['disguise_preserve'] = '通常シールドによるばけのかわ温存で評価または勝敗が向上'

    if _is_tactic_win(consume) and consume.get('shields_used', [2, 2])[side_idx] <= min(
        r.get('shields_used', [2, 2])[side_idx] for r in by_tactic.values() if isinstance(r, dict)
    ):
        labels.append('early_consume')
        reasons['early_consume'] = 'ばけのかわを先に消費してシールドを温存しつつ勝利可能'
    elif _is_tactic_win(backline) and not _is_tactic_win(std):
        labels.append('early_consume')
        reasons['early_consume'] = '後続温存戦術でシールドを残して成立'

    if candidate_eval.get('specialist_win_count', 0) > 0 or candidate_eval.get('focus_win') or candidate_eval.get('cmp_or_early_ko'):
        labels.append('matchup_specialist')
        reasons['matchup_specialist'] = '重要対面・劣勢シールド・早期決着など特定対面に強い特化要素あり'

    has_tactic_flip = any(
        _is_tactic_win(r) for r in by_tactic.values()
    ) and not _is_tactic_win(std)
    if has_tactic_flip or candidate_eval.get('opponent_action_dependent_wins') or candidate_eval.get('complete_info_theoretical_wins'):
        labels.append('conditional_tactic')
        reasons['conditional_tactic'] = '標準戦術以外（特定戦術・相手行動・条件付き）で勝ち筋が成立'

    if not labels and _is_tactic_win(std):
        labels.append('stable')
        reasons['stable'] = '標準条件でのみ勝利を確認'

    owned_set = set(owned_ivs or ())
    cand_iv = candidate_eval.get('ivs')
    replaces_owned = None
    if cand_iv is not None and owned_set:
        replaces_owned = cand_iv in owned_set

    return {
        'labels': labels,
        'label_names_ja': [APTITUDE_LABELS[k] for k in labels],
        'reasons': reasons,
        'for_explanation_only': True,
        'split_storage_by_label': False,
        'ranked_by_mean_only': False,
        'matches_owned_iv': replaces_owned,
    }


def staged_counter_search(iv_search, mimikyu_spec: dict, meta_targets: list[dict], *,
                          owned_counter_ivs: dict[str, set[str]] | None = None,
                          budget: int = 8, resume_after: int = 0) -> dict:
    """Staged, bounded search for Mimikyu counter candidates across meta species (§6.3, §6.4)."""
    if type(budget) is not int or not 1 <= budget <= 64:
        raise ValueError('budget must be 1..64')
    if type(resume_after) is not int or resume_after < 0:
        raise ValueError('resume_after must be >= 0')
    if not isinstance(meta_targets, list) or not meta_targets:
        raise ValueError('meta_targets must be a non-empty list')

    started = perf_counter()
    service = iv_search.service
    mim_norm, mim_payload = service._prepare(mimikyu_spec)
    if mim_norm['mode'] != 'standard':
        raise ValueError('mimikyu_spec must be standard mode')
    mim_combatant = mim_norm['combatants'][0]
    if mim_combatant['species_id'] != 'mimikyu':
        raise ValueError('mimikyu_spec combatant[0] must be mimikyu')
    rules = mim_norm['rules']
    owned_map = owned_counter_ivs or {}

    results = []
    tactic_evaluations = 0
    explored_count = 0
    cursor = resume_after

    for idx in range(resume_after, len(meta_targets)):
        if explored_count >= budget:
            break
        target = meta_targets[idx]
        counter_combatant = dict(target['combatant'])
        # Stage 1: Lightweight standard matchup with intact Disguise
        pair_spec = {
            'schema': mim_norm['schema'],
            'mode': 'standard',
            'rules': dict(rules),
            'combatants': [counter_combatant, mim_combatant],
        }
        std_res = service.simulate(pair_spec)
        if std_res.get('status') != 'complete':
            explored_count += 1
            cursor = idx + 1
            results.append({
                'species_id': counter_combatant['species_id'],
                'status': 'unknown',
                'reason': std_res.get('reason') or 'simulation_incomplete',
                'overall_importance_denied_by_mimikyu_loss': False,
            })
            continue

        _, pair_payload = service._prepare(pair_spec)
        std_rating = int(std_res['rating'])

        # Stage 2: Check low-cost Disguise breaker moves & static boundary diff even if standard loses
        charged_moves = counter_combatant.get('moves', {}).get('charged', [])
        low_cost_moves = []
        for mid in charged_moves:
            mdata = next((m for m in service.client.gamemaster_data.get('moves', []) if m['moveId'] == mid), None) if hasattr(service.client, 'gamemaster_data') else None
            if mdata and int(mdata.get('energy', 100)) <= 40:
                low_cost_moves.append({'move_id': mid, 'energy': int(mdata['energy'])})
        if not low_cost_moves:
            # Fallback via cached gamemaster json file
            try:
                import json
                gm_json = json.loads(service.client.gamemaster.read_text(encoding='utf-8'))
                by_move = {m['moveId']: m for m in gm_json.get('moves', ())}
                for mid in charged_moves:
                    mdata = by_move.get(mid)
                    if mdata and int(mdata.get('energy', 100)) <= 40:
                        low_cost_moves.append({'move_id': mid, 'energy': int(mdata['energy'])})
            except OSError:
                pass

        # Boundary comparison across target IVs (floors=(14,14,14) fast boundary check; full 4096 not forced)
        b_cmp = iv_search.compare_disguise_boundaries(pair_spec, side='opponent', iv_floors=(14, 14, 14), budget=0)

        # Stage 3–4: Policy comparison (consume_first vs preserve_1 on Mimikyu side or conserve_backline on counter)
        tactic_eval = None
        shield_tactic_flip = False
        residual_favorable = False
        if tactic_evaluations < budget:
            tactic_evaluations += 1
            tactic_eval = evaluate_mimikyu_tactics(service, pair_spec, target_side='opponent')
            tactic_runs = list(tactic_eval['by_tactic'].values())
            if any(r['win'] for r in tactic_runs) and any(not r['win'] for r in tactic_runs):
                shield_tactic_flip = True
            # Check favorable residual even on loss: Mimikyu becomes busted (-1 Def) or shields forced > 0 or terminal energy advantage
            std_term = tactic_eval['standard_eval']['terminal']
            opp_term = std_term[1]
            if opp_term.get('disguise') == 'busted' and (
                std_res['shields_used'][1] > std_res['shields_used'][0]
                or opp_term.get('energy_points', 0) <= 20
            ):
                residual_favorable = True

        tags = []
        if std_res.get('outcome') == 'self_ko_win':
            tags.append('consistent_winner')
        if std_rating <= 500 and (abs(std_rating - 500) <= 60 or b_cmp['shifted_iv_count'] > 0):
            if b_cmp['shifted_iv_count'] > 0 and abs(std_rating - 500) <= 80:
                tags.append('iv_flip')
        if shield_tactic_flip:
            tags.append('shield_tactic_flip')
        if low_cost_moves:
            tags.append('low_cost_disguise_breaker')
        if residual_favorable and std_rating <= 500:
            tags.append('favorable_residual')
        if target.get('irreplaceable_role'):
            tags.append('irreplaceable_role')

        owned_set = set(owned_counter_ivs.get(counter_combatant['species_id'], ()) if owned_counter_ivs else ())
        counter_iv_str = '/'.join(str(counter_combatant['ivs'][k]) for k in ('attack', 'defense', 'hp'))
        results.append({
            'species_id': counter_combatant['species_id'],
            'ivs': counter_iv_str,
            'owned_iv_match': counter_iv_str in owned_set if owned_set else None,
            'standard_rating': std_rating,
            'boundary_shifted_iv_count': b_cmp['shifted_iv_count'],
            'boundary_changed_metrics': b_cmp['changed_metrics'],
            'low_cost_disguise_moves': low_cost_moves,
            'tactic_eval': tactic_eval,
            'counter_tags': tags,
            'counter_tag_names_ja': [COUNTER_TAGS[t] for t in tags],
            'priority_detailed_candidate': bool(tags),
            'overall_importance_denied_by_mimikyu_loss': False,
            'cleanup_eligible': False,
        })
        explored_count += 1
        cursor = idx + 1

    remaining_targets = [
        target['combatant']['species_id'] for target in meta_targets[cursor:]
    ]
    return {
        'disguise_model': DISGUISE_MODEL,
        'cleanup_eligible': False,
        'overall_importance_denied_by_mimikyu_loss': False,
        'exhaustive': False,
        'resumable': bool(remaining_targets),
        'budget': budget,
        'resume_after': resume_after,
        'next_cursor': cursor,
        'explored_target_count': explored_count,
        'total_target_count': len(meta_targets),
        'unexplored_target_count': len(remaining_targets),
        'unexplored_targets': remaining_targets,
        'unexplored_note': '全4096IVと全戦術の総当たりは未実施。未探索対象は budget を指定して再開可能。',
        'elapsed_ms': round((perf_counter() - started) * 1000.0, 2),
        'candidates': results,
        'priority_candidates': [r for r in results if r.get('priority_detailed_candidate')],
    }
