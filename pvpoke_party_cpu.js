"use strict";
// Public matchup estimates shared by construction and practice.
// One chooser per side per battle. Inputs are that side's
// ordinary observation and the pinned public catalogue, never a live Pokemon,
// private replay, selected enemy move, learned values or an opposing lineup.
const vm = require("node:vm");
const {decideShield} = require("./pvpoke_battle_policy.js");
const {TURN_MS, CHARGE_MS, BATTLE_MS} = require("./pvpoke_party_native.js");
const PARTY_CPU_VERSION = "party-public-v2";
const byId = (a, b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
const cheap = (a, b) => a.cost - b.cost || b.damage - a.damage || byId(a, b);
const health = p => p.hp / p.max_hp;

// CP < 1501 and level <= 50. Bound each stat separately by maximizing
// its own IV and minimizing the others. These maxima need not be attainable
// together. A KO test uses the upper end of the public 5% HP bucket.
function limits({baseStats: {atk, def, hp}}) {
  const cpm = (a, d, h) => Math.min(.840300023555755, Math.sqrt(15010 / (a * Math.sqrt(d * h))));
  return {
    attack: (atk + 15) * cpm(atk + 15, def, hp),
    defense: (def + 15) * cpm(atk, def + 15, hp),
    hp: Math.max(10, Math.floor((hp + 15) * cpm(atk, def, hp + 15))),
  };
}

function createPublicEvaluator() {
  const gm = globalThis.GameMaster.getInstance();
  const {DC, DM} = vm.runInThisContext("({DC: DamageCalculator, DM: DamageMultiplier})");
  const divisor = gm.data.settings.buffDivisor;
  const stage = n => n >= 0 ? (divisor + n) / divisor : divisor / (divisor - n);
  const move = id => gm.getMoveDataById(id);
  const species = id => gm.getPokemonById(id);
  const effects = new Map();
  function effectiveness(type, defender) {
    const key = type + "/" + defender.speciesId;
    if (!effects.has(key)) effects.set(key, DC.getEffectiveness(type, defender.types));
    return effects.get(key);
  }
  function damage(source, attack, target, defense, m) {
    const stab = source.types.includes(m.type) ? DM.STAB : 1;
    return DC.damageByStats({hasTag: () => false}, {}, attack, defense,
      effectiveness(m.type, target), {power: m.power, stab});
  }

  // Public counting starts from zero in construction. Do not infer an
  // incoming attack from its announcement. Count only resolved moves, even
  // when the 24-event window repeats across shield prompts and switches.
  const energy = new Map();
  let lastSeq = 0, receivedCharges = 0;
  function update(events) {
    for (const e of events) {
      if (e.seq <= lastSeq) continue;
      lastSeq = e.seq;
      if (e.actor !== "opponent" || !["fast", "charged"].includes(e.kind)) continue;
      if (e.kind === "charged") receivedCharges++;
      const m = move(e.move_id), prior = energy.get(e.species) ?? 0;
      energy.set(e.species, Math.max(0, Math.min(100, prior +
        (e.kind === "fast" ? m.energyGain : -m.energy))));
    }
  }

  function publicTarget(opponent) {
    const p = species(opponent.active_species);
    const visible = opponent.revealed.find(v => v.species === p.speciesId);
    const stats = limits(p), shadow = p.tags?.includes("shadow");
    const [atk, def] = opponent.active_buffs;
    const known = visible.seen_moves.map(move);
    const seenFast = known.find(m => m.energyGain > 0);
    const seenCharged = known.filter(m => m.energy > 0);
    const pool = new Set(p.chargedMoves.length ? p.chargedMoves : ["STRUGGLE"]);
    if (shadow) pool.add("FRUSTRATION");
    if (p.tags?.includes("shadoweligible") && p.level25CP <= 1500) pool.add("RETURN");
    const charges = seenCharged.length >= 2 ? seenCharged :
      Array.from(pool, move).filter(m => m?.energy > 0 && !m.isMegaMove);
    return {
      p, fainted: visible.fainted, protected: opponent.active_disguise === "intact",
      attack: stats.attack * stage(atk) * (shadow ? DM.SHADOW_ATK : 1),
      defense: stats.defense * stage(def) * (shadow ? DM.SHADOW_DEF : 1),
      maxHp: stats.hp,
      hp: Math.min(stats.hp, Math.max(1, Math.ceil((visible.hp_bucket_5pct + .5) * stats.hp / 20) - 1)),
      fast: seenFast ? [seenFast] : (p.fastMoves.length ? p.fastMoves : ["SPLASH"]).map(move),
      charges, energy: energy.get(p.speciesId) ?? 0,
      blocked: opponent.shields > 0 || opponent.active_disguise === "intact",
    };
  }

  function matchup(member, foe) {
    const p = species(member.species), fast = move(member.fast_move);
    const incoming = m => damage(foe.p, foe.attack, p, member.effective_defense, m);
    const outgoing = m => damage(p, member.effective_attack, foe.p, foe.defense, m);
    const fastDamage = outgoing(fast);
    const charges = member.charged_moves.map(({move_id: id, energy_cost: cost}, slot) => {
      const m = move(id);
      const self = m.buffTarget === "self" ? m.buffs : m.buffsSelf;
      const other = m.buffTarget === "opponent" ? m.buffs : m.buffsOpponent;
      const stages = (self?.[0] ?? 0) + (self?.[1] ?? 0) - (other?.[0] ?? 0) - (other?.[1] ?? 0);
      const hit = outgoing(m);
      // Small tactical preference for stat changes. Never count a possible
      // buff as damage, or let energy efficiency override a guaranteed KO.
      const benefit = stages * Number(m.buffApplyChance || 0) * foe.maxHp * .06;
      return {id, cost, action: "charge_" + slot, damage: hit,
        efficiency: (Math.min(hit, foe.hp) + benefit) / cost,
        turns: member.energy_points >= cost ? 0 :
          Math.ceil((cost - member.energy_points) / fast.energyGain) * fast.turns};
    });
    const pressure = Math.max(0, ...foe.fast.map(m => incoming(m) / m.turns));
    const fastHit = Math.max(0, ...foe.fast.map(incoming));
    const incomingCharges = foe.charges.map(m => ({cost: m.energy, damage_upper: incoming(m)}));
    const threats = incomingCharges.filter(c => c.cost <= foe.energy);
    const nextThreat = Math.min(...incomingCharges.map(c => c.cost)) - foe.energy;
    const turnsToThreat = threats.length ? 0 : Math.min(...foe.fast.map(m =>
      Math.max(0, Math.ceil(nextThreat / m.energyGain) - 1) * m.turns + 1));
    const possibleKo = threats.some(c => c.damage_upper >= member.hp);
    const farmTurns = Math.ceil(foe.hp / fastDamage) * fast.turns;
    return {p, member, fast, fastDamage, farmTurns, charges, pressure, fastHit,
      incomingCharges, threats, possibleKo, turnsToThreat};
  }

  function shield(view, here) {
    const {member, threats, incomingCharges, fastHit, charges} = here;
    if (member.hp <= 1 || member.disguise === "intact") return "shield_no";
    const last = view.own.team.filter(m => m.hp > 0).length === 1;
    const banked = charges.some(c => !c.turns);
    // Save the shared shield if this would buy no useful action.
    if (!last && !banked && member.hp <= fastHit && view.own.switch_timer_ms > CHARGE_MS)
      return "shield_no";
    const danger = last ? .35 : banked || view.own.shields > 1 ? .65 : .9;
    const use = decideShield({
      self: {hp: member.hp, shields: view.own.shields},
      possible_charged: threats.length ? threats : incomingCharges,
      incoming_number: receivedCharges + 1,
    }, {kind: "conserve", danger_ratio: danger, reserve: last ? 0 : 1});
    return use ? "shield_yes" : "shield_no";
  }

  // Adapt the public matchup bands and 25-point health guard from #266.
  // Prefer a safe immediate finish. Within the same safe band favor a much
  // healthier reserve, otherwise compare pressure and banked energy.
  function reserve(here, foe) {
    const {p, member, fast, fastDamage, charges, pressure, incomingCharges} = here;
    const offense = effectiveness(fast.type, foe.p);
    const weak = [...foe.fast, ...foe.charges].some(m => effectiveness(m.type, p) > 1.001);
    const band = weak || offense < .999 ? -1 : offense > 1.001 ? 1 : 0;
    const finish = !foe.blocked && charges.some(c => !c.turns && c.damage >= foe.hp);
    const damageRate = fastDamage / fast.turns +
      Math.max(...charges.map(c => c.efficiency)) * fast.energyGain / fast.turns;
    const chargePressure = Math.max(0, ...incomingCharges.map(c => c.damage_upper / c.cost)) *
      Math.max(...foe.fast.map(m => m.energyGain / m.turns));
    const score = damageRate / foe.maxHp - (pressure + chargePressure) / member.max_hp +
      .012 * health(member) + .00015 * member.energy_points;
    return {id: p.speciesId, member, band, finish, score};
  }
  function compare(a, b) {
    if (a.finish !== b.finish) return a.finish ? -1 : 1;
    if (a.band !== b.band) return b.band - a.band;
    const diff = health(b.member) - health(a.member);
    if (a.band >= 0 && Math.abs(diff) >= .25) return diff;
    return b.score - a.score || byId(a, b);
  }

  // Ordinary practice exposes own HP and stages but no effective stats.
  // Apply the same public CP bounds to both sides; estimates only.
  function estimateOwn(member) {
    const p = species(member.species), stats = limits(p), shadow = p.tags?.includes("shadow");
    return {...member,
      effective_attack: stats.attack * stage(member.buffs[0]) * (shadow ? DM.SHADOW_ATK : 1),
      effective_defense: stats.defense * stage(member.buffs[1]) * (shadow ? DM.SHADOW_DEF : 1)};
  }
  return {update, publicTarget, matchup, reserve, compare, estimateOwn, shield};
}

function createPartyCpu() {
  const {update, publicTarget, matchup, reserve, compare, shield} = createPublicEvaluator();
  return view => {
    const legal = view.legal_actions, own = view.own;
    update(view.recent_events);
    if (legal.length === 1) return legal[0];
    const foe = publicTarget(view.opponent);
    const alternatives = legal.filter(a => a.startsWith("switch_"));
    const bench = () => alternatives.map(action => {
      const member = own.team[Number(action.at(-1))];
      if (foe.fainted) return {action, member, id: member.species, score: health(member) + member.energy_points / 100};
      return {action, ...reserve(matchup(member, foe), foe)};
    }).sort(compare)[0];
    if (view.phase === "replace") return bench().action;
    const here = matchup(own.team[own.active_slot], foe);
    if (legal.includes("shield_yes")) return shield(view, here);
    const {member, fast, charges, farmTurns, pressure, fastHit, possibleKo, turnsToThreat} = here;
    const canFast = legal.includes("fast");
    const time = BATTLE_MS - view.elapsed_ms;
    const ready = charges.filter(c => legal.includes(c.action) && time >= CHARGE_MS);
    const risk = member.hp <= Math.max(fastHit, pressure * fast.turns) || possibleKo && !own.shields;
    if (canFast && !risk && farmTurns <= Math.min(2 * fast.turns, turnsToThreat) &&
        member.hp > pressure * farmTurns &&
        (member.energy_points < 100 || farmTurns === fast.turns)) return "fast";
    if (ready.length) {
      const lethal = ready.filter(c => c.damage >= foe.hp).sort(cheap);
      if (!foe.blocked && lethal.length) return lethal[0].action;
      if (foe.protected) return ready.sort(cheap)[0].action;
      if (risk) return ready.sort((a,b) => b.damage - a.damage || cheap(a,b))[0].action;
      const best = charges.slice().sort((a,b) => b.efficiency - a.efficiency || cheap(a,b))[0];
      // Avoid throwing a resisted cheap move just before reaching coverage.
      if (canFast && best.turns > 0 && best.turns <= turnsToThreat &&
          time >= CHARGE_MS + best.turns * TURN_MS && member.hp > pressure * best.turns &&
          best.efficiency > 1.15 * Math.max(...ready.map(c => c.efficiency))) return "fast";
      // A shield can absorb all but one damage. Prefer a cheap threat if
      // the other option would only improve damage efficiency marginally.
      const efficiency = c => c.efficiency + (foe.blocked ? foe.maxHp * .12 / c.cost : 0);
      return ready.sort((a,b) => efficiency(b) - efficiency(a) || cheap(a,b))[0].action;
    }
    if (alternatives.length && time > TURN_MS) {
      const next = bench(), current = reserve(here, foe);
      const escape = current.band < 0 && next.band >= 0 && next.score > current.score;
      const save = risk && (member.energy_points >= 25 || health(member) > .25) &&
        next.band >= current.band && next.score > current.score + .005;
      if (escape || save) return next.action;
    }
    return canFast ? "fast" : "wait";
  };
}

module.exports = {createPartyCpu, PARTY_CPU_VERSION, createPublicEvaluator};
