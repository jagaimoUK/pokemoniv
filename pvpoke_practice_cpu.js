"use strict";
// One observer per battle. No access to the simulator, opponent input, or private rows.
const {createPublicEvaluator} = require("./pvpoke_party_cpu.js");
const PRACTICE_CPU_VERSION = "practice-public-v1";
// Native 3v3 clock (construction has a different battle limit).
const TURN_MS = 500, CHARGE_MS = 10000, BATTLE_MS = 240000;
const cheap = (a, b) => a.cost - b.cost || b.damage - a.damage || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);

function defend(own, here, reserves, time) {
  const {member, charges, fastHit, pressure, fast, incomingCharges, threats} = here;
  if (member.hp <= 1 || member.disguise === "intact") return "shield_no";
  // The prompt reveals no move ID. Use a range even when a synthetic start
  // has nonzero energy that cannot be inferred from resolved public events.
  const hits = (threats.length ? threats : incomingCharges).map(c => c.damage_upper);
  const loss = Math.min(member.hp, Math.max(0, ...hits));
  const after = time - CHARGE_MS;
  const reach = Math.min(...charges.map(c => c.turns));
  const attack = reach * TURN_MS + CHARGE_MS <= after && member.hp - 1 > pressure * reach;
  const escape = reserves.length && own.switch_timer_ms <= CHARGE_MS && after >= TURN_MS;
  const survive = member.hp - 1 > fastHit || attack || escape;
  if (after < TURN_MS || (!survive && reserves.length)) return "shield_no";
  if (!reserves.length) return loss >= member.hp || loss * (own.shields + 1) >= member.hp
    ? "shield_yes" : "shield_no";

  // Compare the action this shield buys to spending it on a healthy successor.
  // Rate the whole bench: one good switch alone need not cover the endgame.
  const depth = reserves.reduce((sum, r) => sum + Math.max(0, Math.min(1,
    .5 + r.score * 20 + .25 * r.band)) * r.member.hp / r.member.max_hp, 0);
  const useful = attack ? 1 / (1 + reach / fast.turns) : 0;
  const value = loss / member.hp + .45 * useful + .2 * member.energy_points / 100;
  const cost = .7 + .38 * depth / own.shields - .12 * (own.shields - 1);
  return value > cost ? "shield_yes" : "shield_no";
}

function createPracticeCpu() {
  const {update, publicTarget, matchup, reserve, compare, estimateOwn} = createPublicEvaluator();
  return view => {
    const {own, legal_actions: legal} = view;
    update(view.recent_events);
    if (legal.length === 1) return legal[0];
    // Ordinary native observations do not include enemy stages.
    const foe = publicTarget({...view.opponent, active_buffs: [0, 0]});
    const time = BATTLE_MS - view.elapsed_ms;
    const shielding = legal.includes("shield_yes");
    const bench = [];
    own.team.forEach((row, slot) => {
      const action = "switch_" + slot;
      if (slot === own.active_slot || !row.hp || (!shielding && !legal.includes(action))) return;
      const member = estimateOwn(row);
      bench.push({action, ...(foe.fainted ? {member, id: member.species,
        score: member.hp / member.max_hp + member.energy_points / 100, band: 0}
        : reserve(matchup(member, foe), foe))});
    });
    bench.sort(compare);
    if (view.phase === "replace") return bench[0].action;
    const here = matchup(estimateOwn(own.team[own.active_slot]), foe);
    if (shielding) return defend(own, here, bench, time);

    const {member, fast, fastDamage, charges, pressure, fastHit, possibleKo, turnsToThreat, farmTurns} = here;
    const ready = charges.filter(c => legal.includes(c.action) && time >= CHARGE_MS);
    const canFast = legal.includes("fast");
    const safe = turns => canFast && turns * TURN_MS <= time &&
      member.hp > Math.max(fastHit, pressure * turns) &&
      (turns <= turnsToThreat || (own.shields && !possibleKo));
    if (farmTurns <= fast.turns * 2 && safe(farmTurns) && farmTurns <= turnsToThreat) return "fast";
    if (ready.length) {
      const lethal = ready.filter(c => c.damage >= foe.hp).sort(cheap);
      if (!foe.blocked && lethal.length) return lethal[0].action;
      if (foe.protected) return ready.sort(cheap)[0].action;
      // Prefer a reachable finishing blow over a chip now. Never bank energy
      // past the battle clock or through a likely fast-move KO.
      if (!foe.blocked && charges.some(c => c.turns > 0 && safe(c.turns) &&
          c.turns * TURN_MS + CHARGE_MS <= time &&
          c.damage + fastDamage * c.turns / fast.turns >= foe.hp)) return "fast";
      const urgent = member.hp <= Math.max(fastHit, pressure * fast.turns) ||
        (!own.shields && possibleKo) || time < 2 * CHARGE_MS;
      if (urgent) return ready.sort((a, b) => b.damage - a.damage || cheap(a, b))[0].action;
      const rate = c => c.efficiency + (foe.blocked ? .14 * foe.maxHp / c.cost : 0);
      const best = ready.sort((a, b) => rate(b) - rate(a) || cheap(a, b))[0];
      if (charges.some(c => c.turns > 0 && safe(c.turns) && time >= c.turns * TURN_MS + CHARGE_MS &&
          rate(c) > 1.15 * rate(best))) return "fast";
      return best.action;
    }

    if (bench.length && time > TURN_MS) {
      const next = bench[0], current = reserve(here, foe);
      const gain = next.score - current.score;
      // Pay for locking the switch clock. Preserve a charged reserve if
      // the current matchup cannot convert its energy before fainting.
      const bank = member.energy_points / 100;
      // An unseen fast move is only a worst-case bound. Do not spend the
      // switch lock to rescue stored energy based on that bound alone.
      const facedAttack = view.opponent.revealed.some(row =>
        row.species === foe.p.speciesId && row.seen_moves.includes(foe.fast[0]?.moveId));
      if (next.finish || (current.band < 0 && next.band >= 0 && gain > 0) ||
          (facedAttack && next.band >= current.band && bank > 0 && gain * bank > .006 &&
           !safe(Math.min(...charges.map(c => c.turns))))) return next.action;
    }
    return canFast ? "fast" : "wait";
  };
}

module.exports = {createPracticeCpu, PRACTICE_CPU_VERSION};
