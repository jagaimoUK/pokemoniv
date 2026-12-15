/**
 * Local, opt-in post-battle exercise. Consumes only the battle HTTP response's
 * public observations. Does not render, send events, or change battle state.
 */
const OBSERVATIONS = new Set(["team-3v3-disguise-v1", "rl-native-3v3-v1"]);
const identifier = /^[a-zA-Z0-9_-]{1,100}$/;
const validIdentifier = value => typeof value === "string" && identifier.test(value);
const validInteger = value => Number.isSafeInteger(value) && value >= 0;
const eventsOf = view => view &&
  OBSERVATIONS.has(view.schema) &&
  ["turn", "shield", "replace"].includes(view.phase) &&
  Array.isArray(view.recent_events) ? view.recent_events : null;
const activeSpecies = (view, side) => side === "self"
  ? view.own?.team?.[view.own.active_slot]?.species
  : view.opponent?.active_species;

// Copy no health, unrevealed team, actions, or other data outside the count contract.
function parseEvents(events) {
  if (events.length > 100) return null;
  let last = -1;
  const parsed = [];
  for (const event of events) {
    if (!event || !validInteger(event.seq) || event.seq === 0 ||
        (last >= 0 && event.seq !== last + 1) || typeof event.kind !== "string" ||
        !["self", "opponent"].includes(event.actor)) return null;
    if (event.kind === "fast" && (!validIdentifier(event.species) ||
        !validIdentifier(event.move_id))) return null;
    if (event.kind === "charge_announced" && event !== events.at(-1)) return null;
    last = event.seq;
    parsed.push([event.seq, event.kind, event.actor, event.species ?? null, event.move_id ?? null]);
  }
  return parsed;
}

export function createBattleCount(initial, {side, species, moveId, oneTurnMoveIds, requirePresentedHits = false}) {
  if (!["self", "opponent"].includes(side) || !validIdentifier(species) || !validIdentifier(moveId) ||
      !Array.isArray(oneTurnMoveIds) || !oneTurnMoveIds.includes(moveId)) {
    throw new RangeError("Select one publicly known one-turn move and its active combatant.");
  }
  const view = initial?.observation;
  const events = eventsOf(view);
  const startingEvents = events && parseEvents(events);
  const battleId = initial?.battle_id;
  if (!validIdentifier(battleId) ||
      !validInteger(initial?.revision) || initial.status !== "battle" ||
      view?.phase !== "turn" || activeSpecies(view, side) !== species ||
      !startingEvents || startingEvents.some(event => event[1] === "charge_announced")) {
    throw new RangeError("Start with a public snapshot of the selected active combatant.");
  }

  const schema = view.schema;
  let state = "observing", hits = 0, sealed = false;
  let revision = initial.revision;
  const confirmed = new Map(startingEvents.map(event => [event[0], JSON.stringify(event)]));
  let cursor = startingEvents.at(-1)?.[0] ?? 0;
  let sameFrame = JSON.stringify([view.phase, activeSpecies(view, side), startingEvents]);

  const current = () => ({state});
  function end(next) {
    state = next;
    confirmed.clear();
    if (next !== "answer") hits = 0;
    return current();
  }

  function ingest(snapshot, presentedFastSeqs) {
    if (state !== "observing" || snapshot?.battle_id !== battleId) return current();
    if (!validInteger(snapshot.revision)) return end("unverified");
    // Older responses are replayed, not a new turn. A missed response within
    // the question window is not a zero count.
    if (snapshot.revision < revision) return current();
    if (snapshot.revision > revision + 1) return end("unverified");
    if (snapshot.status === "truncated" || snapshot.status === "unavailable") return end("unverified");

    if (snapshot.status === "terminated") {
      // The current API intentionally omits the terminal observation. Only a
      // window already sealed by a public boundary can be graded in that case.
      return snapshot.revision === revision + 1 && sealed ? end("answer") : end("unverified");
    }
    if (snapshot.status !== "battle") return end("unverified");
    if (sealed) {
      revision = snapshot.revision;
      return current();
    }

    const next = snapshot.observation;
    const publicEvents = next?.schema === schema && eventsOf(next);
    const parsed = publicEvents && parseEvents(publicEvents);
    if (!parsed) return end("unverified");
    const frame = JSON.stringify([next.phase, activeSpecies(next, side), parsed]);
    if (snapshot.revision === revision) return frame === sameFrame ? current() : end("unverified");
    revision = snapshot.revision;
    sameFrame = frame;
    if ((parsed.at(-1)?.[0] ?? 0) < cursor) return end("unverified");

    for (const event of parsed) {
      const [seq, kind, actor, who, move] = event;
      if (seq <= cursor) {
        if (confirmed.has(seq) && confirmed.get(seq) !== JSON.stringify(event)) return end("unverified");
        continue;
      }
      if (seq !== cursor + 1) return end("unverified");
      // End at the first public boundary. An announced charge is provisional
      // and can reuse its sequence number, so it is never recorded as a hit.
      if (["switch", "charged", "charge_announced", "disguise_busted", "faint"].includes(kind)) {
        sealed = true;
        break;
      }
      if (kind !== "fast") return end("unverified");
      cursor = seq;
      confirmed.set(seq, JSON.stringify(event));
      if (confirmed.size > 100) confirmed.delete(confirmed.keys().next().value);
      if (actor === side && (who !== species || move !== moveId)) return end("unverified");
      if (actor === side) {
        // A confirmed engine hit is not a fair quiz input if its impact was
        // intentionally withheld (for example, during state recovery).
        if (requirePresentedHits && !presentedFastSeqs?.has(seq)) return end("unverified");
        hits++;
      }
    }
    if (!sealed && activeSpecies(next, side) !== species) return end("unverified");
    if (next.phase === "shield" || next.phase === "replace") sealed = true;
    return current();
  }

  return Object.freeze({
    current,
    ingest,
    cancel: () => ["observing", "answer"].includes(state) ? end("cancelled") : current(),
    answer(guess) {
      if (state !== "answer" || !validInteger(guess) || guess > 10000) return current();
      const actual = hits;
      const error = guess - hits;
      end("graded");
      return {state, actual, error, correct: error === 0};
    },
  });
}
