"""Phase 5 tests for Disguise cache invalidation, freshness/history protection, collapsible UI/Sandbox handoff, Android contract, and +1-shield retirement."""
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

from pvpoke_battle_store import BattleStore
from pvpoke_matchup_cache import cache_namespace
from pvpoke_mega import evaluate_selection_freshness
from pvpoke_mimikyu_party import (
    evaluate_future_meta_with_mimikyu,
    plus_one_shield_transition_status,
)
from pvpoke_party_core import ALL_SHIELDS
from pvpoke_selection_history import app_operation


class MimikyuPhase5Tests(unittest.TestCase):
    def test_cache_namespace_separates_disguise_versions_without_affecting_other_species(self):
        base = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1',
        )
        empty_explicit = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', disguise_model='',
        )
        prov = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', disguise_model='provisional-v1',
        )
        verified = cache_namespace(
            gamemaster_hash='gm1', pokemonjs_hash='pk1', cp_cap=1500, max_level=50,
            epoch='e1', engine_hash='eng1', disguise_model='verified-v1',
        )
        # T-15: non-Disguise namespace hash is strictly unchanged.
        self.assertEqual(base, empty_explicit)
        # T-11: Disguise versions never collide with non-Disguise or older Disguise namespaces.
        self.assertNotEqual(base, prov)
        self.assertNotEqual(prov, verified)

    def test_selection_history_detects_disguise_spec_updates_and_preserves_old_records(self):
        with tempfile.TemporaryDirectory() as d:
            store = BattleStore(Path(d) / 'history.sqlite3')
            species_ids = {'mimikyu', 'quagsire'}
            saved = app_operation(store, {
                'action': 'selection_save',
                'species_id': 'mimikyu',
                'request_id': 'req_mim_save_01',
                'meta_sha256': 'a' * 64,
                'calculation_version': 'b' * 64,
                'policy_version': 'box-first-v3',
                'disguise_model': 'provisional-v1',
                'candidates': [{
                    'ivs': '4/14/15',
                    'role': 'important',
                    'moves': ['SHADOW_CLAW', 'SHADOW_SNEAK', 'PLAY_ROUGH'],
                    'evidence': ['1-1 Clodsire 勝ち'],
                }],
            }, species_ids=species_ids)
            self.assertEqual(saved['revision'], 1)

            # Same version -> fresh
            latest_fresh = app_operation(store, {'action': 'selection_latest', 'species_id': 'mimikyu'},
                                         species_ids=species_ids,
                                         current_context={
                                             'species_id': 'mimikyu',
                                             'calculation_version': 'b' * 64,
                                             'meta_sha256': 'a' * 64,
                                             'policy_version': 'box-first-v3',
                                             'disguise_model': 'provisional-v1',
                                         })
            snap_fresh = latest_fresh['snapshot']
            self.assertFalse(snap_fresh['needs_reevaluation'])
            self.assertTrue(snap_fresh['freshness']['fresh'])

            # Updated Disguise spec -> needs_reevaluation=True while preserving old snapshot read-only.
            latest_stale = app_operation(store, {'action': 'selection_latest', 'species_id': 'mimikyu'},
                                         species_ids=species_ids,
                                         current_context={
                                             'species_id': 'mimikyu',
                                             'calculation_version': 'b' * 64,
                                             'meta_sha256': 'a' * 64,
                                             'policy_version': 'box-first-v3',
                                             'disguise_model': 'verified-v1',
                                         })
            snap_stale = latest_stale['snapshot']
            self.assertTrue(snap_stale['needs_reevaluation'])
            self.assertIn('disguise_spec_changed', snap_stale['freshness']['reasons'])
            self.assertTrue(snap_stale['freshness']['old_result_preserved'])
            self.assertEqual(snap_stale['candidates'][0]['ivs'], '4/14/15')

            # Non-Mimikyu freshness without disguise_model remains unaffected (T-15).
            non_mim = evaluate_selection_freshness(
                {'species_id': 'quagsire', 'calculation_version': 'b' * 64, 'meta_sha256': 'a' * 64},
                {'species_id': 'quagsire', 'calculation_version': 'b' * 64, 'meta_sha256': 'a' * 64},
            )
            self.assertTrue(non_mim['fresh'])
            self.assertNotIn('disguise_spec', non_mim['checked_axes'])

    def test_app_ui_collapsible_mimikyu_details_and_sandbox_handoff(self):
        html = Path('pvpoke_app_ui.py').read_text(encoding='utf-8')
        # Verify responsive mobile rule & collapsible Mimikyu detail functions exist.
        self.assertIn('@media(max-width:760px)', html)
        self.assertIn('function buildMimikyuSandboxSpec(', html)
        self.assertIn('function renderMimikyuDetails(', html)
        self.assertIn("sessionStorage.setItem('pokemoniv:sandbox-input-v1'", html)

        # Extract buildMimikyuSandboxSpec and renderMimikyuDetails and run them in Node with a lightweight DOM mock.
        m_spec = re.search(r'function buildMimikyuSandboxSpec\(row,result\)\{[\s\S]*?\n\}', html)
        m_render = re.search(r'function renderMimikyuDetails\(row,parent,result\)\{[\s\S]*?\n\}', html)
        self.assertIsNotNone(m_spec)
        self.assertIsNotNone(m_render)
        js_harness = f"""
const assert = require('node:assert/strict');
const catalog = {{
  clodsire: {{fastMoves: ['POISON_STING'], chargedMoves: ['SLUDGE_BOMB', 'EARTHQUAKE']}}
}};
const opponentLabel = () => ({{sid: 'clodsire', name: 'ドオー'}});
const parseIvsText = s => {{
  const [a, d, h] = String(s || '').split('/').map(Number);
  return Number.isInteger(a) ? {{attack: a, defense: d, hp: h}} : null;
}};
const currentBattleRules = () => ({{league: 'great', cp_cap: 1500, max_level: 50, cup_id: 'all'}});
const stored = {{}};
const navigated = [];
globalThis.sessionStorage = {{ setItem: (k, v) => {{ stored[k] = v; }} }};
globalThis.location = {{ assign: url => {{ navigated.push(url); }} }};
function node(tag, text, parent, cls) {{
  const el = {{
    tagName: tag.toUpperCase(), textContent: text || '', className: cls || '',
    children: [], open: false, type: '', onclick: null,
    append(c) {{ this.children.push(c); }}
  }};
  if (parent) parent.append(el);
  return el;
}}
{m_spec.group(0)}
{m_render.group(0)}

const card = node('article', '', null, 'recommendation');
const row = {{
  ivs: '4/14/15',
  level: 25,
  tactical_aptitudes: {{
    label_names_ja: ['ばけのかわ温存型', '条件付き戦術型'],
    reasons: {{disguise_preserve: '通常シールドによるばけのかわ温存で評価向上'}}
  }},
  disguise_comparison: {{ intact_rating: 540, busted_rating: 444, boundary_notes: '防御-1で被弾境界変化' }},
  tactical_eval: {{ by_tactic: {{ preserve_1: {{ label: 'シールド1枚温存', rating: 540, terminal: [{{ shields: 0 }}] }} }} }},
  party_role: '引き先 / 対面特化',
  ownership_substitution: '保有個体 4/14/15 と一致',
  evidence: [{{ opponent: 'Clodsire' }}]
}};
const result = {{
  candidate: {{ species: 'mimikyu', fast: 'SHADOW_CLAW', charged1: 'SHADOW_SNEAK', charged2: 'PLAY_ROUGH' }},
  disguise_model: 'provisional-v1',
  saved_selection: {{ needs_reevaluation: true }},
  selection: {{ unexplored: true }}
}};
renderMimikyuDetails(row, card, result);
const details = card.children.find(c => c.tagName === 'DETAILS');
assert.ok(details, 'collapsible details element rendered');
assert.equal(details.open, false, 'details starts collapsed for mobile UX (T-18)');
const summary = details.children.find(c => c.tagName === 'SUMMARY');
assert.ok(summary.textContent.includes('ばけのかわ・戦術詳細'));
const actions = details.children.find(c => c.className === 'actions');
const btn = actions.children[0];
assert.equal(btn.tagName, 'BUTTON');
btn.onclick();
const savedSpec = JSON.parse(stored['pokemoniv:sandbox-input-v1']);
assert.equal(savedSpec.schema, 'battle-spec-v1');
assert.equal(savedSpec.mode, 'sandbox');
assert.equal(savedSpec.combatants[0].species_id, 'mimikyu');
assert.equal(savedSpec.combatants[0].initial.disguise, 'intact');
assert.equal(navigated[0], '/sandbox');
console.log('PHASE5_UI_OK');
"""
        proc = subprocess.run(['node', '-e', js_harness], capture_output=True, text=True, check=True)
        self.assertIn('PHASE5_UI_OK', proc.stdout)

    def test_plus_one_shield_retirement_gate(self):
        # Transitional provisional-v1 keeps comparison-only +1-shield value (never primary rank).
        t_prov = plus_one_shield_transition_status('provisional-v1', m04_m05_m07_verified=False)
        self.assertFalse(t_prov['plus_one_shield_retired'])
        self.assertTrue(t_prov['keep_comparison_only'])
        self.assertFalse(t_prov['plus_one_shield_as_primary_rank'])

        # Once M-04/M-05/M-07 live specs are verified (or retired), +1-shield approximation is retired completely.
        t_ret = plus_one_shield_transition_status('provisional-v1', m04_m05_m07_verified=True)
        self.assertTrue(t_ret['plus_one_shield_retired'])
        self.assertFalse(t_ret['keep_comparison_only'])

        enemy_6 = ['clod', 'mim', 'azu']
        species_map = {'clod': 'clodsire', 'mim': 'mimikyu', 'azu': 'azumarill'}
        matrix = {(o, e, s): 520 for o in ('quag', 'mim', 'azu') for e in enemy_6 for s in ALL_SHIELDS}
        meta_rows = [{'id': e, 'species': species_map[e]} for e in enemy_6]
        scenario = {'id': 'builtin:mimikyu_rise', 'name': 'ミミッキュ普及', 'weights': {'mimikyu': 5.0, 'clodsire': 3.0, 'azumarill': 2.0}}

        retired_eval = evaluate_future_meta_with_mimikyu(
            ['quag', 'mim', 'azu'], meta_rows, matrix, scenario, m04_m05_m07_verified=True,
        )
        self.assertTrue(retired_eval['plus_one_shield_retired'])
        self.assertIsNone(retired_eval['comparison_only_plus_one_shield'])
        self.assertFalse(retired_eval['plus_one_shield_as_primary_rank'])


if __name__ == '__main__':
    unittest.main()
