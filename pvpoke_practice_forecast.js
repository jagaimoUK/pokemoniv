"use strict";
// Opposing roster *species only*, sorted before selection. No handoff, actual
// lineup, moveset, private energy, IVs, seed or opposing input enters here.
const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));
const mean = xs => xs.reduce((a,b) => a+b, 0) / Math.max(1, xs.length);

function createForecast(preview, evaluator) {
  if (!Array.isArray(preview) || (preview.length && (preview.length !== 6 ||
      preview.some(x => typeof x !== "string" || !x) || new Set(preview).size !== 6)))
    throw Error("Invalid public species preview");
  const roster = preview.slice().sort();
  const gm = globalThis.GameMaster.getInstance();
  const {update, publicTarget, estimateOwn, matchup} = evaluator;
  let seq = 0, stages = [0,0], unlockedAt = 0;
  const cache = new Map();

  function observe(view) {
    // Seen moves alone don't encode repetitions. Count resolved events once.
    update(view.recent_events);
    for (const e of view.recent_events) {
      if (e.seq <= seq) continue;
      seq = e.seq;
      if (e.kind === "switch" && e.actor === "opponent") {
        stages = [0,0];
        // Only a voluntary switch starts a lock. Public event time is
        // quantized to the observation, not the opponent's private timer.
        if (!e.forced) unlockedAt = view.elapsed_ms + 45000;
      }
      if (e.kind !== "charged" && e.kind !== "fast") continue;
      const m = gm.getMoveDataById(e.move_id);
      if (Number(m?.buffApplyChance) !== 1) continue;
      const side = e.actor === "opponent" ? "self" : "opponent";
      const delta = m.buffTarget === side ? m.buffs :
        side === "self" ? m.buffsSelf : m.buffsOpponent;
      if (delta) stages = stages.map((x,i) => clamp(x + delta[i], -4, 4));
    }
    return publicTarget({...view.opponent, active_buffs: stages});
  }

  // Model different public builds, never the selected IVs. Continuous
  // CP envelopes (up to level 50), not assertions that a level is legal.
  // Ratios preserve the evaluator's public Shadow multipliers.
  function profiles(foe) {
    const {atk,def,hp} = foe.p.baseStats;
    const cap = (a,d,h) => Math.min(.840300023555755, Math.sqrt(15010 / (a * Math.sqrt(d*h))));
    const maxA = (atk+15) * cap(atk+15,def,hp), maxD = (def+15) * cap(atk,def+15,hp);
    return [[atk,def+15,hp+15],[atk+15,def,hp]].map(([a,d,h]) => {
      const m = cap(a,d,h), health = Math.max(10,Math.floor(h*m));
      return {...foe, hp:health, maxHp:health, attack:foe.attack*a*m/maxA, defense:foe.defense*d*m/maxD};
    });
  }

  // Share the static damage calculation across decisions. The observation
  // cache is local to the episode. Keep both shields and move revelations live.
  function rating(row, foe, moves, ownShields, enemyShields) {
    const key = JSON.stringify([row.species, foe.p.speciesId, moves]);
    if (!cache.has(key)) {
      const member = estimateOwn({...row, hp:row.max_hp, energy_points:0, buffs:[0,0]});
      const rate = (d,gain,turns,hits,hp) => {
        const perTurn = Math.max(0,...hits.map(c => c.damage/c.cost)) * gain / turns;
        return [d/turns/hp, perTurn/hp];
      };
      cache.set(key,profiles(foe).map(target => {
        const h = matchup(member,target);
        const attack = rate(h.fastDamage,h.fast.energyGain,h.fast.turns,h.charges,target.maxHp);
        const incoming = h.incomingCharges.map(c => ({cost:c.cost,damage:c.damage_upper}));
        const defense = rate(h.pressure,Math.max(0,...target.fast.map(m => m.energyGain/m.turns)),
          1,incoming,row.max_hp);
        return {attack,defense};
      }));
    }
    // Approximate pressure over two charges. Fast damage bypasses shields.
    const pressure = ([fast,charged], shields) => fast + charged * (1 - Math.min(2,shields)/2);
    return mean(cache.get(key).map(({attack,defense}) => {
      const a = pressure(attack,enemyShields), b = pressure(defense,ownShields);
      return (a-b)/Math.max(.001,a+b);
    }));
  }

  function outlook(view) {
    const own = view.own, enemy = view.opponent;
    const live = own.team.filter(p => p.hp > 0);
    const known = new Map(enemy.revealed.map(r => [r.species,r]));
    const candidates = roster.filter(id => !known.has(id));
    const locked = enemy.revealed.filter(r => !r.fainted && r.species !== enemy.active_species)
      .map(r => r.species);
    const missing = Math.max(0, 3 - known.size);
    // All compatible hypotheses, no hard ABB classification. At most 10 pairs.
    const branches = missing === 2 ? candidates.flatMap((a,i) =>
      candidates.slice(i+1).map(b => [...locked,a,b])) :
      missing === 1 ? candidates.map(a => [...locked,a]) : [locked];
    if (!branches.length && locked.length) branches.push(locked);
    const ids = new Set(branches.flat());
    const cells = new Map(), weights = new Map();
    for (const id of ids) {
      const row = known.get(id) ?? {species:id,seen_moves:[],hp_bucket_5pct:20,fainted:false};
      const target = publicTarget({active_species:id,active_buffs:[0,0],shields:enemy.shields,revealed:[row]});
      const weight = clamp(target.hp/target.maxHp + target.energy/100, .05, 1.5);
      weights.set(id,weight);
      cells.set(id, live.map(p => {
        const r = rating(p,target,row.seen_moves,own.shields,enemy.shields);
        return weight * (r + .16 * p.hp/p.max_hp + .14 * p.energy_points/100);
      }));
    }
    // Marginal coverage: can another surviving teammate do this job?
    // Blend mean and adverse-branch need, without fitting selection frequencies.
    const values = new Map();
    for (const [i,p] of live.entries()) {
      const need = branches.map(ids => Math.max(0,...ids.map(id => {
        const rs = cells.get(id);
        return rs[i] - Math.max(-.5,...rs.filter((_,j) => j !== i));
      })));
      values.set(p.species, clamp((mean(need) + Math.max(0,...need))/2));
    }
    const lockMs = Math.max(0, unlockedAt - view.elapsed_ms);
    // Same .06 HP-equivalent per stage as the public evaluator. Only
    // guaranteed changes carry over. Switching clears that side's stages.
    function stageValue(id, delayMs, foeSurvival, switching, actor = own.team[own.active_slot]) {
      const move = gm.getMoveDataById(id);
      if (Number(move.buffApplyChance) !== 1) return 0;
      const delta = (before, change) => before.reduce((sum,x,i) =>
        sum + clamp(x + (change?.[i] ?? 0),-4,4) - x, 0);
      const self = move.buffTarget === "self" ? move.buffs : move.buffsSelf;
      const other = move.buffTarget === "opponent" ? move.buffs : move.buffsOpponent;
      // If free to leave, blend staying and clearing the effect; an
      // unknown backline can still switch even without a six-species preview.
      const canLeave = lockMs <= delayMs && (missing || locked.length);
      const retained = foeSurvival * (canLeave ? .5 : 1);
      return .06 * ((switching ? 0 : delta(actor.buffs,self)) -
        retained * delta(stages,other));
    }
    // Value of attracting a counter versus being trapped by it. Each legal
    // lineup can decline, respond immediately, or respond one fast move later.
    // Allow a follow-up by our remaining team only at a discount (switch lock).
    function response(member, windowMs, tempo, delayMs = 0, forced = false) {
      const remaining = forced ? 0 : Math.max(0,lockMs - delayMs);
      const i = live.findIndex(p => p.species === member.species);
      if (remaining > windowMs || i < 0 || !cells.size) return 0;
      const scores = branches.map(ids => {
        const replies = ids.map(id => {
          const rs = cells.get(id);
          const best = Math.max(-1,...rs.filter((_,j) => i !== j));
          const effective = rs[i] + weights.get(id) * .14 * (member.energy_points-live[i].energy_points)/100;
          const draw = Math.max(0,best - effective) * Math.max(0,best);
          const immediate = .55 * effective + .35 * draw;
          // A delayed reply can help or hurt. Discount a tempo gain
          // and retain the worse reply rather than assuming that delay.
          if (forced) return immediate;
          const delayed = immediate + clamp(tempo,-1,1);
          return .5 * Math.min(immediate,delayed) + .25 * (immediate+delayed);
        });
        // The no-response case is the live matchup scored by the caller.
        return replies.length ? (mean(forced ? replies : [0,...replies]) + Math.min(forced ? Infinity : 0,...replies)) / 2 : 0;
      });
      // An opponent locked for most of this window has less time to
      // punish our entry. Forced replacements never restart the lock.
      const freedom = clamp(1 - remaining/Math.max(1,windowMs));
      return freedom * (mean(scores) + Math.min(0,...scores)) / 2;
    }
    return {branches, lockMs, response, stageValue, hasSuccessor:cells.size>0, value:p => values.get(p.species) ?? 0,
      cover:mean([...cells.values()].map(rs => Math.max(-1,...rs)))};
  }
  return {observe, outlook};
}

module.exports = {createForecast};
