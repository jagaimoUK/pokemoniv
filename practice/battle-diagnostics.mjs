// Volatile, local-only diagnostic trace. Call with narrow primitive projections
// from an accepted public observation; do not pass the transport payload/DOM event.
export function createBattleDiagnostics({
  // This list is the already public move dictionary, not a private roster.
  publicMoveIds = [], capacity = 160, now = () => globalThis.performance.now(),
} = {}) {
  const MAX_CAPACITY = 256;
  const MAX_EVENT_WINDOW = 64;
  const MOVE_ID = /^[A-Z][A-Z0-9_]{0,39}$/;
  const SURFACES = new Set(['battle_field', 'wait_button', 'charge_button', 'swipe_board']);
  const DEVICES = new Set(['touch', 'pen', 'mouse', 'keyboard']);
  const STEP_ERRORS = new Set(['conflict', 'transport_error', 'server_error', 'rejected']);
  const SYNC_REASON = new Set(['conflict', 'transport_error', 'server_error', 'manual']);
  const STATES = new Map([
    ['visibility', new Set(['visible', 'hidden'])],
    ['fullscreen', new Set(['windowed', 'native', 'expanded'])],
    ['pause', new Set(['running', 'settings', 'hint'])],
  ]);
  const uint = (value, maximum = 2147483647) =>
    Number.isInteger(value) && value >= 0 && value <= maximum;
  const opaque = () => Object.freeze(Object.create(null));
  const own = (row, field) => row && Object.getOwnPropertyDescriptor(row, field)?.value;

  function actionProjection(wire) {
    if (wire === 'fast' || wire === 'wait') return {action: wire};
    if (typeof wire !== 'string' || wire.length > 11) return null;
    const charge = /^charge_([012])(?::(?:[0-9]|1[0-9]|2[0-4]))?$/.exec(wire);
    return charge ? {action: 'charge', slot: +charge[1]} : null;
  }

  if (!uint(capacity, MAX_CAPACITY) || capacity < 1 || typeof now !== 'function')
    throw new TypeError('invalid diagnostic bounds');
  if (!Array.isArray(publicMoveIds) || publicMoveIds.length > 4096)
    throw new TypeError('invalid diagnostic move dictionary');
  const allowedMoveIds = new Set(publicMoveIds.filter(id =>
    typeof id === 'string' && MOVE_ID.test(id)));
  const ring = new Array(capacity);
  let head = 0, size = 0, dropped = 0, started = 0, lastMs = 0;
  let epoch = null, pending = null, previous = null, initial = null, lastEvent = -1;
  const uiState = new Map();

  function clock() {
    const sample = now();
    return Number.isFinite(sample) ? sample : started;
  }

  function add(type, fields = {}, timed = true) {
    // Monotonic elapsed time only, no system/recording timestamps.
    lastMs = Math.max(lastMs, Math.min(3_600_000, Math.floor((clock() - started) / 10) * 10));
    ring[head] = timed ? {type, at_ms: lastMs, ...fields} : {type, ...fields};
    head = (head + 1) % capacity;
    if (size < capacity) size++;
    else dropped = Math.min(2147483647, dropped + 1);
  }

  function reset() {
    ring.fill(undefined); head = size = dropped = lastMs = 0;
    epoch = pending = previous = initial = null; lastEvent = -1; uiState.clear();
  }

  const active = token => epoch !== null && token === epoch;

  function begin() {
    reset(); started = clock(); epoch = opaque();
    return epoch;
  }

  function end(token) {
    if (!active(token)) return false;
    // Keep the completed local copy until clear/new battle, but reject callbacks.
    epoch = pending = null;
    return true;
  }

  function touch(token, phase, surface, device) {
    if (!active(token) || !SURFACES.has(surface) || !DEVICES.has(device)) return false;
    if (phase !== 'start' && phase !== 'cancel') return false;
    add(phase === 'start' ? 'touch_start' : 'touch_cancel', {surface, device});
    return true;
  }

  function acceptInput(token, wire) {
    if (!active(token)) return false;
    const action = actionProjection(wire);
    if (!action) return false;
    add('input_accepted', action);
    return true;
  }

  function state(token, area, value) {
    if (!active(token) || !STATES.get(area)?.has(value) || uiState.get(area) === value)
      return false;
    uiState.set(area, value); add(area, {state: value});
    return true;
  }

  function project(raw) {
    const revision = own(raw, 'revision'), turn = own(raw, 'turn');
    if (!uint(revision) || !uint(turn, 10000)) return null;
    const e = own(raw, 'ownEnergy'), slot = own(raw, 'ownSlot');
    const energy = uint(e, 100) ? e : null;
    const ownSlot = uint(slot, 5) ? slot : null;
    const rows = own(raw, 'settledAttacks');
    const attacks = [];
    if (Array.isArray(rows) && rows.length <= MAX_EVENT_WINDOW) {
      for (const row of rows) {
        const n = own(row, 'seq'), tt = own(row, 'turn'), kind = own(row, 'kind'),
          actor = own(row, 'actor'), move = own(row, 'moveId');
        if (!uint(n) || !uint(tt, turn) || typeof move !== 'string' || !allowedMoveIds.has(move) ||
            (actor !== 'self' && actor !== 'opponent') || (kind !== 'fast' && kind !== 'charged'))
          continue;
        attacks.push({seq: n, turn: tt, kind, actor, move});
      }
    }
    return {revision, turn, energy, ownSlot, attacks};
  }

  function projectedState(next) {
    if (previous === null) return 'advanced';
    if (next.revision < previous.revision || next.turn < previous.turn) return 'stale';
    return next.revision === previous.revision ? 'unchanged' : 'advanced';
  }

  function apply(next, source) {
    const prev = previous;
    previous = {revision: next.revision, turn: next.turn, energy: next.energy, ownSlot: next.ownSlot};
    if (initial === null) initial = {turn: next.turn, own_energy: next.energy};
    if (next.energy !== null) {
      const known = prev?.energy !== null && prev?.energy !== undefined &&
        next.ownSlot !== null && prev.ownSlot === next.ownSlot &&
        next.revision === prev.revision + 1;
      if (known && prev.energy !== next.energy)
        add('own_energy', {turn: next.turn, value: next.energy, delta: next.energy - prev.energy, source});
      else if (!known)
        add('own_energy', {turn: next.turn, value: next.energy, source, baseline: true});
    }
    // Older events arrive again on a state refresh. A duplicate sequence with
    // different visible content is ambiguous; skip it instead of choosing a side.
    next.attacks.sort((a, b) => a.seq - b.seq);
    for (let i = 0; i < next.attacks.length;) {
      const first = next.attacks[i++];
      let same = true;
      while (i < next.attacks.length && next.attacks[i].seq === first.seq) {
        const row = next.attacks[i++];
        same &&= row.turn === first.turn && row.actor === first.actor &&
          row.kind === first.kind && row.move === first.move;
      }
      if (first.seq <= lastEvent) continue;
      lastEvent = first.seq;
      if (!same) continue;
      if (first.actor === 'opponent') {
        // No opponent time, slot, private energy, species, or event kind.
        add('opponent_move', {turn: first.turn, move: first.move}, false);
      } else {
        add('own_move', {turn: first.turn, kind: first.kind, move: first.move, source});
      }
    }
  }

  function observe(token, observation) {
    if (!active(token) || pending) return false;
    const next = project(observation);
    if (!next || projectedState(next) !== 'advanced') return false;
    apply(next, 'observation');
    return true;
  }

  function beginStep(token, wire) {
    if (!active(token) || pending) return null;
    const action = actionProjection(wire);
    if (!action) return null;
    const receipt = opaque();
    pending = {receipt, kind: 'step', action};
    add('send', action);
    return receipt;
  }

  function finishStep(token, receipt, outcome, observation) {
    if (!active(token) || pending?.kind !== 'step' || pending.receipt !== receipt ||
        (outcome !== 'ok' && !STEP_ERRORS.has(outcome))) return false;
    const action = pending.action;
    pending = null;
    if (outcome !== 'ok') {
      add('response', {...action, outcome}); return true;
    }
    const next = project(observation);
    const freshness = next ? projectedState(next) : 'invalid';
    add('response', {...action, outcome: freshness, ...(freshness === 'advanced' ? {turn: next.turn} : {})});
    if (freshness === 'advanced') apply(next, 'step');
    return true;
  }

  function beginRecovery(token, reason) {
    if (!active(token) || !SYNC_REASON.has(reason) || pending?.kind === 'recovery') return null;
    if (pending?.kind === 'step')
      add('response', {...pending.action, outcome: 'superseded'});
    const receipt = opaque();
    pending = {receipt, kind: 'recovery'};
    add('network', {state: 'recovering', reason});
    return receipt;
  }

  function finishRecovery(token, receipt, outcome, observation) {
    if (!active(token) || pending?.kind !== 'recovery' || pending.receipt !== receipt ||
        (outcome !== 'ok' && outcome !== 'failed')) return false;
    pending = null;
    if (outcome === 'failed') { add('network', {state: 'failed'}); return true; }
    const next = project(observation);
    const freshness = next ? projectedState(next) : 'invalid';
    add('network', {state: freshness, ...(freshness === 'advanced' ? {turn: next.turn} : {})});
    if (freshness === 'advanced') apply(next, 'recovery');
    return true;
  }

  function snapshot() {
    const rows = Array.from({length: size}, (_, i) => ({...ring[(head - size + i + capacity) % capacity]}));
    return {schema: 1, dropped, initial: initial === null ? null : {...initial}, rows};
  }

  return Object.freeze({begin, end, clear: reset, touch, acceptInput, state, observe,
    beginStep, finishStep, beginRecovery, finishRecovery, snapshot,
    copyText: () => JSON.stringify(snapshot(), null, 2)});
}
