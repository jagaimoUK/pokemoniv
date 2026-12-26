// Conditional search over an annotated stretch of normal battle turns.
// The caller supplies every non-fast action. A free turn may be idle. No
// duration, animation frame, audio peak or missing frame creates a turn.
(function (root) {
  "use strict";
  const names = ["self", "opponent"];
  const labels = ["startTurns", "hitTurns", "cancelTurns"];
  const both = fn => names.map(fn);
  const reject = status => { throw new Error(status); };
  const check = ok => { if (!ok) reject("unsupported"); };
  const integer = (n, min, max) => Number.isInteger(n) && n >= min && n <= max;
  const moveId = id => typeof id === "string" && /^[A-Z0-9_]{1,60}$/.test(id);
  const interval = (v, max) => {
    const b = Array.isArray(v) ? v : [v,v];
    check(b.length === 2 && integer(b[0],0,max) && integer(b[1],b[0],max));
    return b.slice();
  };
  const intersect = (x, y) => [Math.max(x[0],y[0]), Math.min(x[1],y[1])];
  const hull = (x, y) => [Math.min(x[0],y[0]), Math.max(x[1],y[1])];
  const valid = v => v[0] <= v[1];
  const active = s => s.members[s.slot];
  const alive = m => m.origin == null || m.origin[0] > m.damage;
  const clamp = x => Math.max(-4,Math.min(4,x));
  function stages(v) {
    check(Array.isArray(v) && v.length === 2 && v.every(x => integer(x,-4,4)));
    return v.slice();
  }
  // Raw calibrated widths can carry separate fill and outer-edge errors.
  function hpRatio(fill, width, error, widthError=0) {
    check([fill,width,error,widthError].every(Number.isFinite) && fill >= 0 &&
      error >= 0 && widthError >= 0 && width > widthError && fill <= width+error+widthError);
    return [Math.max(0,(fill-error)/(width+widthError)), Math.min(1,(fill+error)/(width-widthError))];
  }

  function initial(def) {
    const members = [def,...(def.bench || [])].map((d,index) => {
      check(moveId(d.fast.id) && integer(d.fast.turns,1,5) && integer(d.fast.gain,0,100));
      const max = d.maxHp;
      if (max != null) check(integer(max,1,10000));
      else check(d.hp == null);
      // A live recording can start mid-battle. For active slots the start
      // itself establishes survival, never full health.
      const origin = max == null ? null : intersect(interval(d.hp ?? [1,max],10000),[index ? 0 : 1,max]);
      return {origin, damage:0,
        e:interval(d.energy ?? [0,100],100), stages:stages(d.stages ?? [0,0])};
    });
    check(members.length <= 3 && integer(def.shields ?? 2,0,2) &&
      integer(def.switchLock ?? 0,0,360) && [undefined,"ready","unknown"].includes(def.phase));
    return {members, slot:0, left:0, lock:def.switchLock ?? 0, shields:def.shields ?? 2,
      pending:null, checkpoints:[]};
  }

  // Maintain the domain of *starting* HP. Narrowing it at a later checkpoint
  // immediately narrows all earlier HPs. Zero HP admits every overkill.
  function observe(s, d, obs) {
    if (!obs) return true;
    const m = active(s);
    if (obs.slot != null && obs.slot !== s.slot) return false;
    if (obs.ready && (s.left || s.pending)) return false;
    if (obs.stages && stages(obs.stages).some((x,i) => x !== m.stages[i])) return false;
    if (obs.energy != null) m.e = intersect(m.e,interval(obs.energy,100));
    if (!valid(m.e)) return false;
    if (obs.hpRatio != null || obs.alive != null || obs.hp != null) {
      check(m.origin != null);
      let limits = [0,d.maxHp];
      if (obs.hpRatio != null) {
        const [a,b] = obs.hpRatio;
        check(Number.isFinite(a) && Number.isFinite(b) && a >= 0 && b <= 1 && a <= b);
        limits = [Math.ceil(d.maxHp*a-1e-9), Math.floor(d.maxHp*b+1e-9)];
      }
      if (obs.hp != null) limits = intersect(limits,interval(obs.hp,10000));
      if (obs.alive != null) limits = intersect(limits,obs.alive ? [1,d.maxHp] : [0,0]);
      m.origin = intersect(m.origin,[limits[0] ? limits[0]+m.damage : 0,limits[1]+m.damage]);
      if (!valid(m.origin)) return false;
    }
    return true;
  }

  function damage(deal, from, target, move, a, b, action) {
    if (target.maxHp == null) return [0,0];
    if (action?.shielded) return [1,1];
    if (deal) return interval(deal(from,target,move,a.stages,b.stages,action),5000);
    // Direct input describes fixed *post-modifier* damage only. Dynamic
    // stages and target changes must use the native adapter.
    check(!a.stages.some(Boolean) && !b.stages.some(Boolean));
    return interval(action ? move.damage : from.fastDamage,5000);
  }
  function takeDamage(m, n) {
    if (m.origin == null) return [m];
    const damage = m.damage+n;
    return [[1,damage],[damage+1,10000]].map(bounds => ({...m,damage,
      origin:intersect(m.origin,bounds)})).filter(x => valid(x.origin));
  }
  function setActive(s, m) {
    const members = s.members.slice();
    members[s.slot] = m;
    return {...s,members};
  }
  function swap(s, action, defs, forced) {
    const slot = action.slot;
    check(integer(slot,0,defs.length-1));
    if (slot === s.slot || s.members[slot].origin?.[1] <= s.members[slot].damage || s.pending ||
        (forced ? alive(active(s)) : !alive(active(s)) || s.lock || s.left)) return null;
    const v = setActive(s,{...active(s),stages:[0,0]});
    v.slot = slot;
    const incoming = active(v);
    if (incoming.origin) v.members[slot] = {...incoming,
      origin:intersect(incoming.origin,[incoming.damage+1,10000])};
    v.left = 0;
    if (!forced) {
      check(integer(action.cooldown,1,360));
      v.lock = action.cooldown;
    }
    return v;
  }
  const cloneSide = s => setActive(s,{...active(s)});
  function choices(s, d, action, resolving) {
    if (s.pending) return action ? [] : ["resolve"];
    if (!alive(active(s))) return [];
    if (s.left) return action ? [] : ["continue"];
    if (resolving && action?.type !== "switch") return action && action.type !== "wait" ? [] : ["wait"];
    if (!action) return ["fast","wait"];
    if (action.type === "fast" && action.move != null && action.move !== d.fast.id) return [];
    if (action.type === "charge") {
      if (!Object.hasOwn(d.charged || {},action.move)) return [];
      const move = d.charged[action.move];
      check(integer(move.cost,1,100));
      if (active(s).e[1] < move.cost) return [];
    }
    return [action.type];
  }
  function applyBuff(s, effect) {
    if (!effect) return s;
    const inc = stages(effect);
    const m = active(s);
    return setActive(s,{...m,stages:m.stages.map((v,i) => clamp(v+inc[i]))});
  }

  // Shield and random effect are branches of the same activation, never
  // extra turns. CMP ties retain both orders until observations distinguish.
  function* charge(pair,i,defs,deal,tick) {
    const j = 1-i, s = pair[i], target = pair[j], action = s.pending;
    if (!action) { yield pair; return; }
    const from = defs[i][s.slot], to = defs[j][target.slot];
    const move = from.charged[action.move];
    const a = active(s), b = active(target);
    const paid = setActive({...s,pending:null},{...a,e:a.e.map(x => x-move.cost)});
    for (const shielded of action.shielded == null ? [false,true] : [action.shielded]) {
      if (shielded && !target.shields) continue;
      const [lo,hi] = damage(deal,from,to,move,a,b,{...action,shielded});
      const effects = move.effect && move.chance < 1 ? [true,false] : [!!move.effect];
      for (let n=lo;n<=hi;n++) for (const hit of takeDamage(b,n)) for (const apply of effects) {
        tick();
        if (action.effectApplied != null && action.effectApplied !== apply) continue;
        const next = pair.slice();
        next[i] = apply ? applyBuff(paid,move.effect.self) : paid;
        let defender = setActive({...target,shields:target.shields-Number(shielded)},hit);
        if (!alive(hit)) {
          // A shield or a confirmed secondary effect of the second
          // charged move proves that it was not preempted by a CMP KO.
          if (defender.pending?.shielded || defender.pending?.effectApplied) continue;
          defender.pending = null;
        }
        if (apply) defender = applyBuff(defender,move.effect.opponent);
        next[j] = defender;
        yield next;
      }
    }
  }
  function* activations(pair,defs,deal,tick) {
    if (!pair.some(s => s.pending)) { yield pair; return; }
    let orders = [[0,1]];
    if (pair.every(s => s.pending)) {
      const [x,y] = pair.map((s,i) => defs[i][s.slot].attack);
      if (x == null || y == null || x === y) orders.push([1,0]);
      else if (x < y) orders = [[1,0]];
    }
    for (const [i,j] of orders) for (const first of charge(pair,i,defs,deal,tick))
      yield* charge(first,j,defs,deal,tick);
  }

  function emptyLog() {
    return {count:[0,0],startTurns:[],hitTurns:[],cancelTurns:[]};
  }
  function extend(log,turn,start,hit,cancel) {
    return {count:hit ? log.count.map(x => x+1) : log.count,
      startTurns:start ? [...log.startTurns,turn] : log.startTurns,
      hitTurns:hit ? [...log.hitTurns,turn] : log.hitTurns,
      cancelTurns:cancel ? [...log.cancelTurns,turn] : log.cancelTurns};
  }
  function combine(x,y) {
    const log = {count:hull(x.count,y.count)};
    for (const key of labels) log[key] = x[key].filter(t => y[key].includes(t));
    return log;
  }
  function record(store,pair,logs) {
    // Exact state equivalence only. HP checkpoint damage remains part of
    // the key, so histories with different older HPs cannot be conflated.
    const key = JSON.stringify(pair);
    const prior = store.get(key);
    if (prior) prior.logs = logs.map((v,i) => combine(prior.logs[i],v));
    else store.set(key,{pair,logs});
  }

  function search(input, sides, deal, tick, emit, progress) {
    const defs = both(name => [sides[name],...(sides[name].bench || [])]);
    const acts = both(() => new Map()), swaps = both(() => new Map());
    const checkpoints = new Map([[0,[]],[input.turns,[]]]);
    for (const item of input.observations || []) {
      check(integer(item.turn,0,input.turns));
      if (!checkpoints.has(item.turn)) checkpoints.set(item.turn,[]);
      checkpoints.get(item.turn).push(item);
    }
    for (const action of input.actions || []) {
      const i = names.indexOf(action.side);
      check(i >= 0 && integer(action.turn,1,input.turns));
      check(["fast","charge","wait","switch","replace","post_switch"].includes(action.type));
      check(action.shielded == null || typeof action.shielded === "boolean");
      if (action.type === "charge") check(moveId(action.move));
      const map = ["replace","post_switch"].includes(action.type) ? swaps[i] : acts[i];
      check(!map.has(action.turn));
      map.set(action.turn,action);
    }
    const d = (s,i) => defs[i][s.slot];
    function checkpoint(pair, turn) {
      if (!checkpoints.has(turn)) return true;
      return pair.every((s,i) => {
        for (const o of checkpoints.get(turn)) if (!observe(s,d(s,i),o[names[i]])) return false;
        if (active(s).origin) s.checkpoints = [...s.checkpoints,[turn,s.slot,active(s).damage]];
        return true;
      });
    }
    const elapsed = both(n => sides[n].phase === "ready" ? 1 : sides[n].fast.turns);
    let frontier = new Map();
    for (let x=0;x<elapsed[0];x++) for (let y=0;y<elapsed[1];y++) {
      tick();
      const pair = both(n => initial(sides[n]));
      pair[0].left=x;
      pair[1].left=y;
      if (pair.every(s => s.members.every(m => !m.origin || valid(m.origin))) &&
          checkpoint(pair,0)) record(frontier,pair,both(emptyLog));
    }
    for (let t=1;t<=input.turns && frontier.size;t++) {
      progress(t);
      const next = new Map();
      const actions = acts.map(a => a.get(t));
      for (const {pair,logs} of frontier.values()) {
        const resolving = pair.some(s => s.pending);
        const [left,right] = pair.map((s,i) => choices(s,d(s,i),actions[i],resolving));
        for (const l of left) for (const r of right) {
          tick();
          const kinds = [l,r];
          const prepared = pair.map((s,i) => {
            const a = actions[i], def = d(s,i);
            if (kinds[i] === "switch") return swap(s,a,defs[i],false);
            const v = cloneSide(s);
            if (kinds[i] === "fast") v.left=def.fast.turns;
            if (kinds[i] === "charge") {
              active(v).e = intersect(active(v).e,[def.charged[a.move].cost,100]);
              v.pending = a;
            }
            return v;
          });
          if (!prepared.every(Boolean)) continue;
          // A new input waits for the next turn. A fast KO on this input
          // turn cannot erase an already accepted charged attack.
          const branches = resolving ? activations(prepared,defs,deal,tick) : [prepared];
          for (const after of branches) {
            const cancelled = after.map((s,i) => !!s.left &&
              (!alive(active(s)) || !alive(active(after[1-i]))));
            const hits = after.map((s,i) => !cancelled[i] && s.left > 0 && (resolving || s.left === 1));
            // Keep the post-effect attacker snapshot, as in party_native's
            // pendingFast queue. A free switch changes the recipient before
            // damage, without transferring the queued move or its energy.
            const targets = after.map((s,i) => {
              const v = cloneSide(s);
              v.left = resolving || cancelled[i] ? 0 : Math.max(0,s.left-1);
              v.lock = Math.max(0,v.lock-1);
              const change = swaps[i].get(t);
              if (change?.type !== "post_switch") return v;
              if (!resolving || !after.every(row => alive(active(row)))) return null;
              return swap(v,change,defs[i],false);
            });
            if (!targets.every(Boolean)) continue;
            const outcomes = targets.map((v,i) => {
              const j = 1-i, foe = after[j], def = d(v,i);
              if (hits[i]) {
                const owner = v.members[after[i].slot], gain = d(after[i],i).fast.gain;
                owner.e = owner.e.map(e => Math.min(100,e+gain));
              }
              if (!hits[j]) return [v];
              const attacker = d(foe,j), m = active(v);
              const [lo,hi] = damage(deal,attacker,def,attacker.fast,active(foe),m,null);
              check(lo === hi);
              return takeDamage(m,lo).map(row => setActive(v,row));
            });
            for (const own of outcomes[0]) for (const foe of outcomes[1]) {
              const rows = [own,foe];
              const endPhase = rows.some(s => !alive(active(s)) && !s.pending);
              const trace = rows.map((s,i) => extend(logs[i],t,kinds[i] === "fast",
                hits[i],cancelled[i] || (endPhase && s.left > 0)));
              const final = rows.map((s,i) => {
                const change = swaps[i].get(t);
                let v = cloneSide(s);
                if (endPhase) v.left=0;
                return change?.type === "replace" ? swap(v,change,defs[i],true) : v;
              });
              if (final.every(Boolean) && checkpoint(final,t)) record(next,final,trace);
            }
          }
        }
      }
      frontier = next;
    }
    for (const {pair,logs} of frontier.values()) emit(pair,logs,defs);
  }

  // The optional native adapter streams correlated roster hypotheses. Its
  // private integer HP projection is never part of the public review result.
  function reconstruct(input, adapter={}) {
    const rules = input.rules ?? "unknown", turns = input.turns;
    const fail = status => ({status,rules,turns});
    if (rules === "unknown") return fail("unknown_rules");
    // Legacy timing can depend on input arrival within the turn. No
    // frame-accurate legacy ordering can be inferred from these anchors.
    if (rules !== "current") return fail("unsupported");
    if (!input.gmVersion || input.verified === false) return fail("unverified");
    let result = null, operations = 0, reached = 0;
    const hp = {}, cap = input.limit ?? 50000;
    function tick() { if (++operations > cap) reject("truncated"); }
    function emit(pair,logs,defs) {
      const summary = {};
      for (const [i,key] of names.entries()) {
        const s = pair[i], f = defs[i][0].fast;
        const prev = result?.[key];
        const fast = defs[i].length > 1 ? null : [f.id,f.turns];
        summary[key] = {...(prev ? combine(prev,logs[i]) : logs[i]),
          energy:prev ? hull(prev.energy,active(s).e) : active(s).e.slice(),
          fast:prev && JSON.stringify(prev.fast) !== JSON.stringify(fast) ? null : fast};
        if (!adapter.privateHp) continue;
        for (const [turn,slot,amount] of s.checkpoints) {
          const m = s.members[slot];
          const vals = ((hp[turn] ??= {})[key] ??= new Set());
          for (let h=m.origin[0];h<=m.origin[1];h++) vals.add(Math.max(0,h-amount));
        }
      }
      result = summary;
    }
    try {
      check(integer(turns,1,60) && integer(cap,1,250000));
      const variants = adapter.variants || [input.sides];
      for (const pair of variants) search(input,pair,adapter.damage,tick,emit,t => { reached=Math.max(t,reached); });
      if (!result) {
        if (adapter.privateHp) adapter.privateHp.failedTurn = reached;
        return fail("conflict");
      }
      if (adapter.privateHp) for (const [t,values] of Object.entries(hp)) {
        adapter.privateHp[t] = Object.fromEntries(Object.entries(values).map(([key,v]) =>
          [key,Array.from(v).sort((a,b) => a-b)]));
      }
      return {status:"ok",rules,turns,...result};
    } catch (e) {
      if (e.message === "truncated" || e.message === "unsupported") return fail(e.message);
      throw e;
    }
  }

  const api = Object.freeze({reconstruct,hpRatio});
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.BattleVideoReconstruction = api;
})(globalThis);
