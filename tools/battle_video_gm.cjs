"use strict";
// Isolated offline adapter: read-only pins; no engine hooks or HTTP.
const fs = require("node:fs");
const vm = require("node:vm");
const crypto = require("node:crypto");
const path = require("node:path");
const {loadMaster} = require("../pvpoke_node_matrix.js");
const {Battle, Pokemon, DamageCalculator, DamageMultiplier} =
  vm.runInThisContext("({Battle,Pokemon,DamageCalculator,DamageMultiplier})");
const sha = x => crypto.createHash("sha256").update(x).digest("hex");
const moveId = /^[A-Z0-9_]{1,100}$/;
const speciesId = /^[a-z0-9_]{1,100}$/;
const safeInt = (x, lo, hi) => Number.isSafeInteger(x) && x >= lo && x <= hi;
const specialSpecies = /^(aegislash|cramorant|minior|mimikyu|ditto)(?:_|$)/;

function prepare(gm, row, side, cpCap, maxLevel) {
  if (typeof row.species !== "string" || !speciesId.test(row.species) ||
      !gm.getPokemonById(row.species)) throw Error("Unknown species or form");
  const data = gm.getPokemonById(row.species);
  const b = new Battle();
  b.setCP(cpCap);
  const p = new Pokemon(row.species, side === "self" ? 0 : 1, b);
  const allowedFast = new Set(p.fastMovePool.map(m => m.moveId));
  const allowedCharged = new Set(p.chargedMovePool.map(m => m.moveId));
  const fast = row.fast == null ? [...allowedFast] : [row.fast];
  const charged = row.charged ?? [...allowedCharged];
  if (!fast.length || fast.some(x => !moveId.test(x) || !allowedFast.has(x)) ||
      !Array.isArray(charged) || charged.some(x => !moveId.test(x) || !allowedCharged.has(x)) ||
      new Set(charged).size !== charged.length ||
      side === "self" && (!Array.isArray(row.charged) || row.charged.length > 2)) {
    throw Error("Moves are outside the pinned species pool or own slots were not declared");
  }
  const fastMoves = Object.fromEntries(fast.map(id => {
    const m = gm.getMoveById(id);
    if (!safeInt(m.turns, 1, 5) || !safeInt(m.energyGain, 0, 100) ||
        m.cooldown !== 500 * m.turns || m.energy !== 0 || m.category !== "fast")
      throw Error("Unsupported fast move timing or energy in pinned GM");
    return [id, {turns:m.turns, energy_gain:m.energyGain}];
  }));
  const chargedMoves = Object.fromEntries(charged.map(id => {
    const m = gm.getMoveById(id);
    if (!safeInt(m.energy, 1, 100) || m.category !== "charged")
      throw Error("Unsupported charged move cost in pinned GM");
    return [id, {energy_cost:m.energy}];
  }));
  const bounds = {attack:[Infinity,-Infinity], defense:[Infinity,-Infinity], hp:[Infinity,-Infinity]};
  const floor = Math.max(1, p.baseLevelFloor);
  const ceiling = Math.min(maxLevel, p.baseLevelCap + (row.buddy_boost_possible === false ? 0 : 1));
  if (row.cp != null && !safeInt(row.cp, 10, cpCap)) throw Error("Invalid observed CP");
  const knownLevel = row.level != null;
  if (knownLevel && !safeInt(row.level * 2, floor * 2, ceiling * 2)) throw Error("Invalid level");
  const iv = row.ivs ?? {};
  if (typeof iv !== "object" || Array.isArray(iv) ||
      Object.keys(iv).some(k => !["attack","defense","hp"].includes(k) ||
        !safeInt(iv[k],0,15))) throw Error("Invalid IV hypothesis");
  let compatible = 0;
  for (let lv = knownLevel ? row.level : floor; lv <= (knownLevel ? row.level : ceiling); lv += .5) {
    const cpm = p.getCPMByLevel(lv);
    for (let ai=iv.attack ?? 0; ai <= (iv.attack ?? 15); ai++) {
      for (let di=iv.defense ?? 0; di <= (iv.defense ?? 15); di++) {
        for (let si=iv.hp ?? 0; si <= (iv.hp ?? 15); si++) {
          const a = data.baseStats.atk + ai, d = data.baseStats.def + di, s = data.baseStats.hp + si;
          const cp = Math.max(10, p.calculateCP(cpm, ai, di, si));
          if (cp > cpCap || (row.cp != null && row.cp !== cp)) continue;
          compatible++;
          const v = {attack:a*cpm, defense:d*cpm, hp:data.dex === 292 ? 10 : Math.max(10,Math.floor(s*cpm))};
          for (const k of Object.keys(bounds)) {
            bounds[k][0] = Math.min(bounds[k][0], v[k]);
            bounds[k][1] = Math.max(bounds[k][1], v[k]);
          }
        }
      }
    }
  }
  if (!compatible) throw Error("No CP/IV/level candidate in declared league limits");
  const special = !!(specialSpecies.test(row.species) || data.formChange ||
      (data.tags || []).some(tag => ["mega", "supermega"].includes(tag)));
  return {p, bounds, fastMoves, chargedMoves, compatible, special, data, charged};
}

function statMultiplier(p, index) {
  return p.getStatBuffMultiplier(index,false) *
    (p.shadowType === "shadow" ? (index === 0 ? p.shadowAtkMult : p.shadowDefMult) : 1);
}

function damageRange(gm, from, to, id, aStages, bStages, charge) {
  const move = gm.getMoveById(id);
  if (from.special || to.special || move.formChange ||
      (move.damageMethod !== "default" && move.damageMethod !== "percentMaxHP")) return null;
  move.stab = from.data.types.includes(move.type) ? DamageMultiplier.STAB : 1;
  // Unknown stages are handled as a conservative envelope; correlated IV
  // extrema are intentionally not treated as a single exact combatant.
  const x = aStages?.[0], y = bStages?.[1];
  from.p.setStartBuffs([x ?? -4,0]);
  to.p.setStartBuffs([0,y ?? 4]);
  const low = DamageCalculator.damage(
    {getEffectiveStat:()=>from.bounds.attack[0]*statMultiplier(from.p,0), hasTag:()=>false},
    {getEffectiveStat:()=>to.bounds.defense[1]*statMultiplier(to.p,1),
      typeEffectiveness:to.p.typeEffectiveness,stats:{hp:to.bounds.hp[0]}}, move, charge[0]);
  from.p.setStartBuffs([x ?? 4,0]);
  to.p.setStartBuffs([0,y ?? -4]);
  const high = DamageCalculator.damage(
    {getEffectiveStat:()=>from.bounds.attack[1]*statMultiplier(from.p,0), hasTag:()=>false},
    {getEffectiveStat:()=>to.bounds.defense[0]*statMultiplier(to.p,1),
      typeEffectiveness:to.p.typeEffectiveness,stats:{hp:to.bounds.hp[1]}}, move, charge[1]);
  if (!safeInt(low, 1, 5000) || !safeInt(high, low, 5000)) throw Error("Invalid native damage");
  return [low,high];
}

function main(req) {
  const version = loadMaster(req.gamemaster);
  if (req.gamemaster_sha256 != null && req.gamemaster_sha256 !== version)
    throw Error("GM hash differs from the declared version");
  const gm = GameMaster.getInstance();
  const roster = {self:Object.create(null), opponent:Object.create(null)};
  const profiles = {self:Object.create(null), opponent:Object.create(null)};
  for (const side of ["self","opponent"]) for (const [id, row] of Object.entries(req.roster[side])) {
    const p = prepare(gm, row, side, req.cp_cap, req.max_level);
    // Use the same engine defaults solely as a basis for its stat modifiers;
    // no default IV/level can become an observation or a damage bound.
    p.p.setLevel(p.p.baseLevelFloor, false);
    p.p.initialize(false);
    roster[side][id] = p;
    profiles[side][id] = {fast:p.fastMoves, charged:p.chargedMoves,
      hp:p.bounds.hp, iv_level_combinations:p.compatible, special:p.special};
  }
  const windows = req.windows.map(w => {
    const a = roster.self[w.self], b = roster.opponent[w.opponent];
    function related(side, attacker, defender, enemy) {
      const stages = w.stages ?? {};
      const fast = Object.fromEntries(Object.entries(attacker.fastMoves)
        .map(([key]) => [key, damageRange(gm,attacker,defender,key,stages[side],stages[enemy],[1,1])]));
      const hit = w.after_charge;
      if (!hit || hit.side !== side) return {fast, charged:null};
      if (!Object.hasOwn(attacker.chargedMoves,hit.move_id)) throw Error("Observed charged move outside declared pool");
      const move = gm.getMoveById(hit.move_id);
      const charged = hit.shielded === true ? [1,1] :
        hit.shielded == null || attacker.special || defender.special ? null :
          damageRange(gm,attacker,defender,hit.move_id,stages[side],stages[enemy],hit.charge_fraction ?? [0,1]);
      return {fast,charged,buffs_after_charge:!!move.buffs};
    }
    return {self:related("self",a,b,"opponent"),opponent:related("opponent",b,a,"self")};
  });
  const inputs = ["js/pokemon/Pokemon.js","js/battle/DamageCalculator.js","js/battle/Battle.js"];
  return {version, engine_sources:Object.fromEntries(inputs.map(p =>
    [p,sha(fs.readFileSync(path.join(process.env.PVP_PVPOKE_SOURCE,"src",p)))])),
    gm_timestamp:gm.data.timestamp ?? null, profiles, windows};
}

try {
  process.stdout.write(JSON.stringify(main(JSON.parse(fs.readFileSync(0,"utf8")))));
} catch (e) {
  process.stderr.write(String(e.message) + "\n");
  process.exitCode = 2;
}
