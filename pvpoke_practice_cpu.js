"use strict";
// One observer per battle. No access to the simulator, opponent input, or private rows.
const {createPublicEvaluator} = require("./pvpoke_party_cpu.js");
const {createForecast} = require("./pvpoke_practice_forecast.js");
const PRACTICE_CPU_VERSION = "practice-public-v2";
// Native 3v3 clock (construction has a different battle limit).
const TURN_MS = 500, CHARGE_MS = 10000, BATTLE_MS = 240000;
const cheap = (a, b) => a.cost - b.cost || b.damage - a.damage || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
const hp = m => m.hp / m.max_hp;
const clamp = x => Math.max(0, Math.min(1, x));

// A fast hit that KOs us on the energy-gaining turn does not buy a charge.
// Round to a whole opposing hit, without reading the opposing move queue.
function incoming(h, turns) {
  if (turns <= 0) return 0;
  if (!h.fastHit) return 0;
  // Exact hit intervals for a revealed fast move. For unknown moves the
  // largest hit / highest pressure form a conservative envelope.
  return Math.ceil(turns * h.pressure / h.fastHit - 1e-9) * h.fastHit;
}

function defend(own, here, reserves, time, foe, forecast) {
  const {member, charges, fast, fastDamage, farmTurns, incomingCharges, threats} = here;
  if (member.hp <= 1 || member.disguise === "intact") return "shield_no";
  const hits = (threats.length ? threats : incomingCharges).map(c => c.damage_upper);
  const loss = Math.min(member.hp, Math.max(0, ...hits));
  const after = time - CHARGE_MS;
  const reaches = turns => member.hp - 1 > incoming(here, turns);
  const usable = charges.filter(c => c.turns * TURN_MS + CHARGE_MS <= after && reaches(c.turns));
  const farm = farmTurns * TURN_MS <= after && reaches(farmTurns);
  if (!reserves.length) return loss >= member.hp || loss * (own.shields + 1) >= member.hp
    ? "shield_yes" : "shield_no";

  const role = forecast.value(member);
  const bank = member.energy_points / 100;
  const escape = own.switch_timer_ms <= CHARGE_MS && after >= TURN_MS &&
    charges.some(c => !c.turns) && role > 0;
  if (!usable.length && !farm && !escape) return "shield_no";

  const depth = reserves.reduce((sum, r) => sum + clamp(.5 + r.score * 20 + .25 * r.band) *
    hp(r.member), 0) / reserves.length;
  const successor = Math.max(...reserves.map(r => forecast.value(r.member)));
  // Count only actions the shield adds. A protected target can still spend
  // a shield but we cannot assume the charged move will land.
  const gain = Math.max(farm && member.hp-loss <= incoming(here,farmTurns) ? 1 : 0,
    ...usable.map(c => {
      const needed = member.hp-loss <= incoming(here,c.turns);
      const damage = Math.min(foe.hp, c.damage + fastDamage * c.turns / fast.turns);
      return (needed ? 1 : .25) * (foe.blocked ? .65 : 1) * damage / foe.hp /
        (1 + c.turns / (fast.turns * 5));
    }));
  const value = (loss-1) / member.max_hp + .72 * gain + .16 * bank + .28 * role;
  const cost = .35 + (.38 * depth + .25 * successor) / own.shields - .08 * (own.shields-1);
  return value > cost ? "shield_yes" : "shield_no";
}

function createPracticeCpu(preview = []) {
  const evaluator = createPublicEvaluator();
  const {matchup, reserve, estimateOwn} = evaluator;
  const {observe, outlook} = createForecast(preview, evaluator);
  return view => {
    const {own, legal_actions: legal} = view;
    const foe = observe(view);
    if (legal.length === 1) return legal[0];
    const forecast = outlook(view);
    const time = BATTLE_MS - view.elapsed_ms;
    const shielding = legal.includes("shield_yes");
    const bench = [];
    own.team.forEach((row,slot) => {
      const action = "switch_" + slot;
      if (slot === own.active_slot || !row.hp || (!shielding && !legal.includes(action))) return;
      const member = estimateOwn(row);
      const h = matchup(member,foe);
      const r = reserve(h,foe);
      bench.push({...r, action, h});
    });
    // Rank future entries by coverage, current pressure and ability to act.
    // In a double KO the fainted foe is not a target.
    const utility = r => (foe.fainted ? hp(r.member) + r.member.energy_points/100 :
      r.score * 10 + r.band * .08 + (r.finish ? .32 : 0)) - .20 * forecast.value(r.member);
    bench.sort((a,b) => utility(b)-utility(a) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
    if (view.phase === "replace") return bench[0].action;
    const here = matchup(estimateOwn(own.team[own.active_slot]),foe);
    if (shielding) return defend(own,here,bench,time,foe,forecast);

    const {member, fast, fastDamage, charges, fastHit, possibleKo, turnsToThreat, farmTurns} = here;
    const ready = charges.filter(c => legal.includes(c.action) && time >= CHARGE_MS);
    const canFast = legal.includes("fast");
    const safe = turns => canFast && turns * TURN_MS <= time &&
      member.hp > incoming(here,turns) && (turns <= turnsToThreat ||
        (!possibleKo && own.shields > 0 && member.hp > incoming(here,turns) + 1));
    const lethal = ready.filter(c => c.damage >= foe.hp).sort(cheap);
    if (farmTurns <= fast.turns * 2 && safe(farmTurns) && farmTurns <= turnsToThreat) return "fast";
    if (!foe.blocked && lethal.length) return lethal[0].action;
    if (foe.protected && ready.length) return ready.sort(cheap)[0].action;

    // Compare banking with throwing now, not only on turns with no legal charge.
    // A switch buys a fresh entry but locks the matchup and consumes a turn.
    if (bench.length && time > TURN_MS) {
      const current = reserve(here,foe);
      const reach = Math.min(...charges.map(c => c.turns));
      const dying = member.hp <= incoming(here,reach || fast.turns) || (!own.shields && possibleKo);
      const pressure = Math.max(0,...ready.map(c => Math.min(c.damage,foe.hp)/foe.maxHp));
      const now = utility(current) + pressure * (foe.blocked ? .35 : 1) +
        (ready.length && dying ? .35 : 0);
      const carry = forecast.value(member) + member.energy_points/100;
      const observed = view.opponent.revealed.some(r =>
        r.species === foe.p.speciesId && r.seen_moves.length);
      const window = Math.min(time,45000);
      const farmCost = (h, duration) => {
        // Uncontested energy before we can throw, force a KO or faint.
        const span = Math.min(duration,h.farmTurns,Math.ceil(h.member.hp / h.pressure));
        const gain = Math.max(0,...foe.fast.map(m => Math.floor(span / m.turns) * m.energyGain));
        return Math.min(100-foe.energy,gain)/100;
      };
      // Compare equal windows, up to the next decision to throw.
      const span = Math.min(reach || fast.turns, time / TURN_MS);
      const give = farmCost(here,Math.min(span,reach));
      let best = now, pick;
      for (const next of bench) {
        const lock = .18 + .1 * forecast.value(next.member);
        // Compare the fast damage taken over a common window. A healthy
        // soft counter can absorb pressure even with a lower matchup band.
        // A ready throw needs no extra fast turn. Do not award a
        // switch for avoiding damage we needn't take, or discard the
        // incoming teammate's cost when the switch worsens exposure.
        const relief = Math.min(1,Math.min(reach,span) * here.pressure / member.hp) -
          Math.min(1,span * next.h.pressure / next.member.hp);
        const n = next.h;
        const until = 1 + Math.min(...n.charges.map(c => c.turns));
        const tempo = n.fastDamage / foe.maxHp - n.pressure * n.fast.turns / next.member.hp;
        const response = forecast.response(next.member,window,tempo);
        const farmDelta = give - farmCost(n,Math.min(span,until));
        const swap = utility(next) + (dying && observed ? .22 : .04) * carry +
          relief + .35 * farmDelta + .25 * response - lock;
        // Until an attack is observed, require independent evidence for
        // spending the switch lock: coverage, a finisher or a banked role.
        const reason = observed || next.finish || next.band > current.band ||
          forecast.value(member) * member.energy_points / 100 > lock;
        if (reason && swap > best && next.member.hp > next.h.fastHit &&
            (ready.length === 0 || !dying)) {
          best = swap;
          pick = next.action;
        }
      }
      if (pick) return pick;
    }
    if (ready.length) {
      if (!foe.blocked && charges.some(c => c.turns > 0 && safe(c.turns) &&
          c.turns * TURN_MS + CHARGE_MS <= time &&
          c.damage + fastDamage * c.turns / fast.turns >= foe.hp)) return "fast";
      const urgent = member.hp <= Math.max(fastHit, incoming(here,fast.turns)) ||
        (!own.shields && possibleKo) || time < 2 * CHARGE_MS;
      if (urgent) return ready.sort((a,b) => b.damage-a.damage || cheap(a,b))[0].action;
      // Two hypotheses (shield / take the hit), not a learned probability.
      // A valuable active facing poor substitutes is more worth protecting.
      const value = clamp(.5 + .5 * forecast.cover + .25 * foe.energy/100 -
        .25 * reserve(here,foe).band);
      const protect = foe.blocked ? .25 + .5 * value : 0;
      const rate = c => (1-protect) * c.efficiency + protect * foe.maxHp * .14 / c.cost;
      const best = ready.sort((a,b) => rate(b)-rate(a) || cheap(a,b))[0];
      if (charges.some(c => c.turns > 0 && safe(c.turns) &&
          time >= c.turns * TURN_MS + CHARGE_MS && rate(c) > 1.15 * rate(best))) return "fast";
      return best.action;
    }
    return canFast ? "fast" : "wait";
  };
}

module.exports = {createPracticeCpu, PRACTICE_CPU_VERSION};
