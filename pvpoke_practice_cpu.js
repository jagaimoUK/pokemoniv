"use strict";
// One observer per battle. No access to the simulator, opponent input, or private rows.
const {createPublicEvaluator} = require("./pvpoke_party_cpu.js");
const {createForecast} = require("./pvpoke_practice_forecast.js");
const LEGACY_CPU_VERSION = "practice-public-v2";
const PRACTICE_CPU_VERSION = "practice-public-v3";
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

// Public energy is pre-spend. Keep time and damage paired per move:
// the cheapest possible follow-up need not be the hardest hit.
function nextCharges(foe, incomingCharges, plausible) {
  const available = plausible.length ? foe.energy : 100;
  const spends = plausible.length ? plausible : incomingCharges;
  const remaining = Math.max(0, available - Math.min(...spends.map(c => c.cost)));
  return incomingCharges.map(move => {
    const need = move.cost - remaining;
    const turns = need <= 0 ? 0 : Math.min(...foe.fast.map(fast => fast.energyGain > 0
      ? (Math.ceil(need / fast.energyGain) - 1) * fast.turns + 1 : Infinity));
    return {turns, damage: move.damage_upper};
  });
}

// Fraction of public race scenarios in which our fresh fast line wins.
// Give each distinct (spend, cheapest equipped reply, fast move)
// scenario one vote. This is scenario coverage, not a probability.
// A revealed charge and the one being spent must both fit in two slots.
function farmCoverage(foe, charges, threats, farmTurns, seen, margin = 0) {
  if (!foe.fast.length) return 0;
  const costs = new Set(charges.map(c => c.cost));
  const spends = new Set((threats.length ? threats : charges).map(c => c.cost));
  const known = (foe.charges || []).filter(m => seen.includes(m.moveId)).map(m => m.energy);
  let total = 0, wins = 0;
  for (const spend of spends) {
    const replies = known.length >= 2 || (known.length && !known.includes(spend))
      ? [Math.min(spend, ...known)] : [...costs].filter(cost => cost <= spend);
    // With an uncounted initial charge, bracket the remaining energy.
    const balances = threats.length ? [foe.energy - spend] : [0, 100 - spend];
    for (const balance of balances) for (const cost of replies) for (const fast of foe.fast) {
      // From the first free turn, n fresh moves occupy n full intervals.
      // Native resolves a same-turn charge before the queued fast hit.
      const need = cost - balance;
      const reply = need <= 0 ? 1 : fast.energyGain > 0
        ? Math.ceil(need / fast.energyGain) * fast.turns + 1 : Infinity;
      total++;
      if (farmTurns < reply) {
        wins++;
      } else {
        // A reply need not stop the KO. Overestimate charge damage
        // through the hit, including mixed casts, at current stages.
        const budget = balance + Math.floor((farmTurns - 1) / fast.turns) * fast.energyGain;
        const rate = Math.max(0, ...charges.filter(c => c.cost <= budget)
          .map(c => c.damage_upper / c.cost));
        if (budget * rate < margin) wins++;
      }
    }
  }
  return total ? wins / total : 0;
}

// Value one shield in units of opposing HP. Apply the same public attack
// budget to every team member. No assumption about the selected move.
function shieldDamage(h, foe, after, shields) {
  const {member, fast, charges, incomingCharges, threats} = h;
  if (member.hp <= 1 || member.disguise === "intact") return 0;
  const possible = threats.length ? threats : incomingCharges;
  const hit = Math.max(0, ...possible.map(c => c.damage_upper));
  const saved = Math.max(0, Math.min(member.hp, hit) - 1);
  const pressure = h.pressure +
    Math.max(0, ...incomingCharges.map(c => c.damage_upper / c.cost)) *
    Math.max(0, ...foe.fast.map(m => m.energyGain / m.turns));
  if (!pressure) return 0;
  // Extra fast-move time cannot exceed the clock. Price the energy
  // earned only when a charge fits. The opponent can block up to its
  // remaining shield budget; banked energy is not scored a second time.
  const extra = Math.min(saved / pressure, after / TURN_MS);
  const count = Math.max(0, Math.floor(extra / fast.turns));
  // Keep the all-fast line as an option. Each burst alternative must
  // pay its own energy and time costs, including blocked casts.
  let damage = count * h.fastDamage;
  if (!foe.protected) for (const c of charges) {
    for (let casts = 1; casts * CHARGE_MS <= after; casts++) {
      const n = Math.min(count, Math.floor((after - casts * CHARGE_MS) / (fast.turns * TURN_MS)));
      const earned = n * fast.energyGain;
      if (casts * c.cost > member.energy_points + earned) break;
      // Count only newly affordable, unblocked whole casts.
      const banked = Math.floor(member.energy_points / c.cost);
      const burst = Math.max(0, casts - Math.max(shields, banked)) * c.damage;
      damage = Math.max(damage, n * h.fastDamage + burst);
    }
  }
  return Math.min(foe.hp, damage);
}

function shieldReturn(h, foe, forecast, after, shields) {
  return shieldDamage(h, foe, after, shields) / foe.maxHp *
    (1 + .28 * hp(h.member) * forecast.value(h.member));
}

function defend(own, here, reserves, time, foe, forecast, legacy, shields, seen = []) {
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
  const left = member.hp - loss;
  const farmFlip = farm && left <= incoming(here, farmTurns);
  const chargeGain = Math.max(0, ...usable.map(c => {
    const needed = left <= incoming(here, c.turns);
    const damage = Math.min(foe.hp, c.damage + fastDamage * c.turns / fast.turns);
    return (needed ? 1 : .25) * (foe.blocked ? .65 : 1) * damage / foe.hp /
      (1 + c.turns / (fast.turns * 5));
  }));
  const value = gain => (loss-1) / member.max_hp + .72 * gain + .16 * bank + .28 * role;
  const cost = .35 + (.38 * depth + .25 * successor) / own.shields - .08 * (own.shields-1);
  // v2 is also an upper bound on spending: v3 only reallocates a
  // previously proposed shield, never creates one from a worst-case hit.
  if (!(value(farmFlip ? 1 : chargeGain) > cost)) return "shield_no";
  if (legacy) return "shield_yes";

  // Discount speculative farm beyond the next possible interruption,
  // even when we cannot charge first. Protect a second exchange only
  // if the shield can actually preserve a charged option through it.
  let coverage = farmFlip ? farmCoverage(foe, incomingCharges, threats, farmTurns,
    seen, member.hp - 1 - incoming(here, farmTurns)) : 0;
  if (coverage && own.shields === 1) {
    // A counted double can deny even the first fast hit. Include mixed
    // costs, respecting already revealed slots. Cap the speculative KO
    // credit by how much HP the extra shield time can actually buy.
    const known = incomingCharges.filter((_, i) => seen.length && seen.includes(foe.charges[i].moveId));
    const double = threats.some(c => c.damage_upper >= member.hp - 1 && threats.some(first =>
      first.cost + c.cost <= foe.energy && new Set([...known, first, c]).size <= 2));
    if (double) {
      coverage = Math.min(coverage, shieldDamage(here, foe, after, shields) / foe.hp);
    }
  }
  if (coverage === 1) return "shield_yes";
  const replies = nextCharges(foe, incomingCharges, threats);
  const reply = Math.min(...replies.map(r => r.turns));
  const follow = Math.max(0, ...replies.map(r => r.damage));
  if (usable.some(c => replies.some(r => {
    const turns = Math.max(r.turns, c.turns);
    if (after < 2 * CHARGE_MS + TURN_MS * turns || turns >= farmTurns) return false;
    const danger = r.damage + incoming(here, turns);
    return left <= danger && member.hp - 1 > danger;
  }))) return "shield_yes";
  // On contested lines credit the usable charge instead of a guaranteed KO.
  const gain = coverage + (1 - coverage) * chargeGain;
  if (!(value(gain) > cost)) return "shield_no";
  if (coverage > 0 && value(coverage) > cost) return "shield_yes";
  if (!usable.length || usable.some(c => left - follow <= incoming(here,c.turns))) return "shield_yes";
  const support = reserves.reduce((sum,r) => sum + hp(r.member) * forecast.value(r.member), 0);
  if (hp(member) * role > support) return "shield_yes";
  if ((loss-1) / member.hp * (1 + .28 * role) > cost) return "shield_yes";
  // With only one shield and a common action before the reply, retain
  // the option to protect a reserve after seeing the resolved move.
  if (own.shields === 1 && usable.some(c => c.turns < reply)) return "shield_no";
  // Price the marginal shield. If two remain, using one now still
  // leaves a shield for the best protected reserve. One use per reserve
  // is a proxy, not an assumption about the opponent's hidden backline.
  const now = shieldReturn(here, foe, forecast, after, shields);
  const later = reserves.map(r => shieldReturn(r.h, foe, forecast, after, shields)).sort((a,b) => b-a);
  return now > (later[own.shields-1] ?? 0) ? "shield_yes" : "shield_no";
}

function createPracticeCpu(preview = [], version = PRACTICE_CPU_VERSION) {
  const legacy = version === LEGACY_CPU_VERSION;
  if (!legacy && version !== PRACTICE_CPU_VERSION) throw Error("Invalid CPU version");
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
    // A charge can unlock a future entry even if no switch is legal now.
    const after = time - CHARGE_MS;
    const canFollow = after > TURN_MS && own.switch_timer_ms <= CHARGE_MS + TURN_MS &&
      legal.some(a => a.startsWith("charge_"));
    const bench = [];
    own.team.forEach((row,slot) => {
      const action = "switch_" + slot;
      if (slot === own.active_slot || !row.hp || (!shielding && !canFollow && !legal.includes(action))) return;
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
    if (shielding) {
      const seen = view.opponent.revealed.find(r => r.species === view.opponent.active_species).seen_moves;
      return defend(own,here,bench,time,foe,forecast,legacy,view.opponent.shields,seen);
    }

    const {member, fast, fastDamage, charges, fastHit, possibleKo, turnsToThreat, farmTurns} = here;
    const ready = charges.filter(c => legal.includes(c.action) && time >= CHARGE_MS);
    const canFast = legal.includes("fast");
    const safe = turns => canFast && turns * TURN_MS <= time &&
      member.hp > incoming(here,turns) && (turns <= turnsToThreat ||
        (!possibleKo && own.shields > 0 && member.hp > incoming(here,turns) + 1));
    const lethal = ready.filter(c => c.damage >= foe.hp).sort(cheap);
    if (farmTurns <= fast.turns * 2 && safe(farmTurns) && farmTurns <= turnsToThreat) return "fast";
    // Charge precedes a fast hit. With a public lethal CMP threat,
    // price both possible orders; exact attack and opposing input are private.
    const canBlock = m => m.hp > 1 && (own.shields > 0 || m.disguise === "intact");
    const resolution = (h,ms) => (h.possibleKo && !canBlock(h.member)) ||
      (h.threats.length && ms < 2 * CHARGE_MS) ? .5 : 1;
    const resolves = resolution(here,time);
    if (!foe.blocked && lethal.length && resolves === 1) return lethal[0].action;
    if (foe.protected && ready.length && resolves === 1) return ready.sort(cheap)[0].action;

    // Price the same move we would actually throw. A useful bank can
    // justify staying for coverage, even with a cheaper move already ready.
    const current = reserve(here,foe);
    const shieldChance = r => {
      const value = clamp(.5 + .5 * forecast.cover + .25 * foe.energy/100 - .25 * r.band);
      return foe.blocked ? .25 + .5 * value : 0;
    };
    let shot, build, protect = 0;
    if (ready.length) {
      protect = shieldChance(current);
      const rate = c => (1-protect) * c.efficiency + protect * foe.maxHp * .14 / c.cost;
      const urgent = member.hp <= Math.max(fastHit, incoming(here,fast.turns)) ||
        (!own.shields && possibleKo) || time < 2 * CHARGE_MS;
      shot = ready.sort((a,b) => (urgent ? b.damage-a.damage : rate(b)-rate(a)) || cheap(a,b))[0];
      build = charges.filter(c => c.turns > 0 && safe(c.turns) && time >= c.turns * TURN_MS + CHARGE_MS &&
        ((!foe.blocked && c.damage + fastDamage * c.turns / fast.turns >= foe.hp) ||
          (!urgent && rate(c) > 1.15 * rate(shot)))).sort((a,b) => rate(b)-rate(a) || cheap(a,b))[0];
    }
    const stay = build ? "fast" : shot?.action ?? (canFast ? "fast" : "wait");
    if (bench.length && time > TURN_MS) {
      const impact = (c, switching = false, h = here, p = protect, offset = 0) => {
        const delay = offset + CHARGE_MS + c.turns * TURN_MS;
        const survives = c.damage + h.fastDamage * c.turns / h.fast.turns >= foe.hp ? p : 1;
        const stages = time > delay + TURN_MS ?
          forecast.stageValue(c.id,delay + TURN_MS,survives,switching,h.member) : 0;
        return (1-p) * Math.min(c.damage,foe.hp)/foe.maxHp +
          p * (.14 + .14 / Math.max(1,view.opponent.shields)) + stages;
      };
      const farmCost = (h, duration) => {
        const span = Math.min(duration,h.farmTurns,Math.ceil(h.member.hp / h.pressure));
        const gain = Math.max(0,...foe.fast.map(m => Math.floor(span / m.turns) * m.energyGain));
        return Math.min(100-foe.energy,gain)/100;
      };
      const contest = h => {
        const m = h.member;
        const threat = Math.max(0,...h.threats.map(c => c.damage_upper));
        const block = m.disguise === "intact" ? 1/m.max_hp : .14 + .14/Math.max(1,own.shields);
        return Math.min(threat/m.max_hp,canBlock(m) ? block : 1);
      };
      const bank = Math.min(1,(1 + own.shields)/(1 + view.opponent.shields));
      const saved = (m,c) => c.cost / 100 * (.24 * bank + hp(m) * forecast.value(m));
      // Reprice our spent energy only after our move actually resolved.
      // An announcement, opposing throw alone or forced wait doesn't qualify.
      const afterOwnThrow = view.phase === "turn" && !canFast && legal.includes("wait") &&
        view.recent_events.some(e => e.turn === view.turn - 1 && e.kind === "charged" && e.actor === "self");
      const offset = afterOwnThrow ? TURN_MS : 0;
      const left = time - offset;
      const reach = Math.min(...charges.map(c => c.turns));
      const dying = member.hp <= incoming(here,reach || fast.turns) || (!own.shields && possibleKo);
      const pressure = build ? impact(build) + fastDamage * build.turns / fast.turns / foe.maxHp -
        incoming(here,build.turns)/member.max_hp : shot ? impact(shot) : 0;
      const now = utility(current) + resolves * (pressure + (shot && dying ? .35 : 0)) -
        (current.finish ? (1-resolves) * .32 : 0);
      const carry = forecast.value(member) + member.energy_points/100;
      const observed = view.opponent.revealed.some(r =>
        r.species === foe.p.speciesId && r.seen_moves.length);
      const window = Math.min(left,45000);
      const span = Math.min(reach || fast.turns,left / TURN_MS);

      const plan = (r,h,entry,response,short = false) => {
        const m = h.member;
        const due = Math.min(...h.charges.map(c => c.turns));
        const until = due || span;
        const horizon = short ? Math.min(span,1) : span;
        const exposed = Math.min(horizon,h.farmTurns);
        const loss = Math.min(1,exposed * h.pressure / (short ? m.max_hp : m.hp));
        const farm = farmCost(h,Math.min(horizon,until));

        // Price either farming or throwing, never both for the same interval.
        const base = utility(r) - (r.finish ? .32 : 0) + .25 * response;
        const risk = contest(h);
        const koDelta = (energy,delay) => {
          if (!entry || !forecast.hasSuccessor || window - delay < TURN_MS) return 0;
          const remaining = window - delay;
          const need = Math.max(0,Math.min(...h.charges.map(c => c.cost)) - energy);
          const turns = !need ? 0 : h.fast.energyGain > 0 ?
            Math.ceil(need / h.fast.energyGain) * h.fast.turns : Infinity;
          const later = forecast.response({...m,energy_points:energy},remaining,0,offset + delay,true);
          // Current pressure is an exposure proxy, not a revealed replacement.
          const live = h.pressure > 0 ? Math.min(remaining,m.hp / h.pressure * TURN_MS) : remaining;
          return .25 * (later-response) - .32 * (1 - Math.max(0,live-turns*TURN_MS) / remaining);
        };
        const fastKo = h.farmTurns === h.fast.turns && h.fast.turns <= span &&
          m.hp > incoming(h,h.fast.turns) && (!h.possibleKo || canBlock(m));
        const value = base - Math.max(0,risk - loss - .35 * farm) +
          (fastKo ? .32 + koDelta(Math.min(100,m.energy_points + h.fast.energyGain),
            h.fast.turns * TURN_MS) : 0);
        let bestShot = -Infinity;
        if (left >= CHARGE_MS) {
          const p = shieldChance(r), q = resolution(h,left);
          for (const c of h.charges) {
            if (c.turns !== 0 || c.cost > m.energy_points) continue;
            const finish = r.finish && c.damage >= foe.hp;
            const bonus = finish ? .32 + koDelta(m.energy_points - c.cost,CHARGE_MS) : 0;
            const payoff = impact(c,false,h,p,offset) - saved(m,c) + bonus;
            bestShot = Math.max(bestShot,base + q * payoff - risk * (finish ? .5 : 1));
          }
        }
        return bestShot > value - loss - .35 * farm ?
          {value:bestShot,loss:0,farm:0,throwing:true} : {value,loss,farm,fastKo};
      };

      const tempoHere = here.fastDamage/foe.maxHp - here.pressure*fast.turns/member.hp;
      const homeResponse = afterOwnThrow ? forecast.response(member,window,tempoHere,offset) : 0;
      const home = afterOwnThrow && plan(current,here,false,homeResponse);
      const immediate = afterOwnThrow && plan(current,here,false,homeResponse,true);
      const choices = afterOwnThrow && [{action:"wait",close:0,later:0}];
      let throwDelta, shieldSpent;
      if (!afterOwnThrow && shot && canFollow) {
        const energy = Math.min(100-foe.energy,Math.max(0,...foe.fast.map(m => m.energyGain)));
        const exposure = fastHit/member.max_hp + .35 * energy/100;
        const risk = Math.max(exposure,contest(here));
        throwDelta = resolves * impact(shot,true) - saved(member,shot) - risk;
      }
      let best = now, pick = afterOwnThrow ? "wait" : stay;
      for (const next of bench) {
        const lock = .18 + .1 * forecast.value(next.member);
        const n = next.h;
        const tempo = n.fastDamage / foe.maxHp - n.pressure * n.fast.turns / next.member.hp;
        const response = forecast.response(next.member,window,tempo,offset);
        if (next.member.hp <= n.fastHit) continue;
        const reason = observed || next.finish || next.band > current.band ||
          forecast.value(member) * member.energy_points / 100 > lock;
        const bankValue = (dying && observed ? .22 : .04) * carry;
        if (afterOwnThrow && legal.includes(next.action)) {
          // Compare one turn of exposure against the race to our next charge.
          const away = plan(next,n,true,response);
          const relief = home.loss - away.loss;
          const gain = relief + .35 * (home.farm - away.farm);
          if (reason || (relief > 0 && gain + .25 * response > lock)) {
            const short = plan(next,n,true,response,true);
            choices.push({action:next.action,h:n,lock,throwing:away.throwing || short.throwing,
              close:short.value - immediate.value + immediate.loss - short.loss +
                .35 * (immediate.farm-short.farm) - lock,
              later:away.value - home.value + bankValue + gain - lock});
          }
        }
        if (!reason) continue;
        // Ordinary positional evaluation also breaks disagreement between horizons.
        const relief = Math.min(1,Math.min(reach,span) * here.pressure / member.hp) -
          Math.min(1,span * n.pressure / next.member.hp);
        const until = 1 + Math.min(...n.charges.map(c => c.turns));
        const farmDelta = farmCost(here,Math.min(span,reach)) - farmCost(n,Math.min(span,until));
        const swap = utility(next) + bankValue + relief + .35 * farmDelta + .25 * response - lock;
        if (legal.includes(next.action) && swap > best) {
          best = swap;
          pick = next.action;
        }
        if (throwDelta !== undefined) {
          // Keep the same entry option after a throw. Reprice the
          // opponent's immediate / delayed counters as its lock expires.
          // No switch is queued: the next observation decides again.
          const args = [next.member,Math.min(after,45000),tempo,CHARGE_MS];
          let later = forecast.response(...args);
          if (protect && view.opponent.shields > 0) {
            // Reuse cached static matchups. Only the blocked branch
            // spends a shield; the other branch retains its full count.
            shieldSpent ??= outlook({...view, opponent:{...view.opponent,shields:view.opponent.shields-1}});
            later += resolves * protect * (shieldSpent.response(...args) - later);
          }
          const launch = swap + throwDelta + .25 * (later-response);
          if (launch > best) {
            best = launch;
            pick = shot.action;
          }
        }
      }
      if (afterOwnThrow) {
        const base = choices.find(x => x.action === pick);
        const simultaneous = forecast.lockMs <= TURN_MS && forecast.hasSuccessor;
        // On a simultaneous counter-switch the old target can disappear.
        // Compare exposure without credit for a throw landing on that target.
        const counter = x => {
          const m = x.h?.member ?? member;
          const reply = forecast.response(m,window,0,0,true);
          const exposed = canBlock(m) ? 0 : (1 - hp(m)) * m.energy_points / 100;
          return .25 * reply - exposed - (x.lock ?? 0);
        };

        // Neither side can attack now. If the same pivot remains preferred
        // next turn, waiting delays our first hit. Only credit a complete
        // fast move before the earliest estimated opposing fast response.
        const delaysPivot = () => {
          if (!base.h || base.throwing || reach === 0 || home.fastKo || !here.threats.length) return false;
          const n = base.h, m = n.member;
          const threat = Math.max(0,...n.threats.map(c => c.damage_upper));
          const first = Math.min(...foe.fast.map(f => f.turns));
          return Number.isFinite(first) && n.fast.turns <= first && n.fast.turns * TURN_MS <= left &&
            (m.hp > threat || canBlock(m)) &&
            (n.fastDamage > 0 || (m.energy_points < 100 && n.fast.energyGain > 0));
        };
        let edge = 0;
        for (const x of choices) {
          if (x === base || (x.action === "wait" && delaysPivot())) continue;
          let gain = Math.min(x.close - base.close,x.later - base.later);
          // Guard a new reliance on landing a charge. When both entries
          // already rely on one, keep their matchup and timing comparison.
          if (simultaneous && x.throwing && !base.throwing)
            gain = Math.min(gain,counter(x) - counter(base));
          if (gain > edge) { edge = gain; pick = x.action; }
        }
      }
      return pick;
    }
    return stay;
  };
}

module.exports = {createPracticeCpu, PRACTICE_CPU_VERSION, LEGACY_CPU_VERSION};
