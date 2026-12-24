'use strict';
const path = require('node:path');
const assert = require('node:assert/strict');
const test = require('node:test');
const {spawnSync} = require('node:child_process');
const rows = require('./fixtures/strategy_rows.json');
const labels = ['opponent-switch-opening-v1', 'opponent-switch-one-fast-v1', 'opponent-switch-two-fast-v1'];
const pick = (indices, side) => indices.map(i => ({...rows[i], combatant_id: side + i, roster_clause_id: rows[i].species}));
const handoff = {schema: 'rl-private-3v3-handoff-v1', ruleset_id: 'great-league-v1',
  own_team: pick([0, 1, 4], 'self'), opponent_team: pick([2, 3, 5], 'enemy')};
const reset = {op: 'team_reset', handoff, seed: 0, web_ui: true,
  gamemaster_path: path.join(__dirname, 'fixtures', 'strategy_gamemaster.json')};
const request = stage => ({op: 'team_b05_open', stage});
const step = {op: 'team_step', action: 'wait'};
function run(commands, worker = "pvpoke_b05_step_worker.js") {
  const child = spawnSync(process.execPath, [path.resolve(__dirname, '../'+worker)], {
    encoding: 'utf-8', timeout: 5000,
    input: commands.map(x => JSON.stringify(x)).join('\n') + '\n',
    env: {...process.env, PVP_PVPOKE_SOURCE: path.resolve(__dirname, '../vendor/pvpoke')}
  });
  assert.ifError(child.error);
  return {code: child.status, responses: child.stdout.trim().split('\n').map(JSON.parse)};
}
for (const [i, stage] of labels.entries()) {
  test(stage, () => {
    const {code, responses} = run([reset, request(stage), step, {op: 'close'}]);
    assert.equal(code, 0);
    assert(responses.every(r => r.ok));
    const view = responses[1].result.observation;
    assert(view.recent_events.some(e =>
      e.kind === 'switch' && e.actor === 'opponent' && e.turn === [1, 6, 11][i] && !e.forced));
    assert.notEqual(view.opponent.active_species, responses[0].result.observation.opponent.active_species);
    assert(!Object.hasOwn(view.opponent, 'energy_points'));
    assert(responses[2].result.observation);
  });
}
test('reject non-web, unknown fields, illegal stages, mid-battle, and repeat', () => {
  const invalid = [
    [{...reset, web_ui: false}, request(labels[0])], [reset, request('unknown')],
    [reset, request(null)], [reset, {...request(labels[0]), actions: ['wait', 'switch_1']}],
    [reset, step, request(labels[0])], [reset, request(labels[0]), request(labels[0])],
  ];
  for (const commands of invalid) {
    const {code, responses} = run(commands);
    assert.equal(code, 1);
    assert.deepEqual(responses.at(-1), {ok: false, error: 'invalid_or_unsupported_request'});
  }
});

test('existing worker cannot start B05', () => {
  const {code, responses} = run([reset, request(labels[0])], 'pvpoke_rl_step_worker.js');
  assert.equal(code, 1);
  assert.equal(responses[0].ok, true);
  assert.equal(responses[1].ok, false);
});
