"use strict";
// Offline synthetic benchmark only. Supply the pinned, public GameMaster as argv[2].
const path = require("node:path");
const assert = require("node:assert/strict");
process.env.PVP_PVPOKE_SOURCE = path.resolve(__dirname, "../vendor/pvpoke");
const {createTeamSession, chooseTeamCpu} = require("../pvpoke_rl_team_native.js");
const {createPracticeCpu} = require("../pvpoke_practice_cpu.js");
const {loadMaster} = require("../pvpoke_node_matrix.js");
const gamemasterPath = path.resolve(process.argv[2]);
assert.equal(loadMaster(gamemasterPath), "51e2fdfa03995046f45c33211d418d24e37f9f971514cf01ce229c5592b1a776");
const {Pokemon, Battle} = require("node:vm").runInThisContext("({Pokemon, Battle})");
const pool = `jumpluff FAIRY_WIND ACROBATICS ENERGY_BALL
charizard WING_ATTACK BLAST_BURN DRAGON_CLAW
swampert MUD_SHOT HYDRO_CANNON EARTHQUAKE
mandibuzz SNARL FOUL_PLAY AERIAL_ACE
obstagoon COUNTER NIGHT_SLASH CROSS_CHOP
malamar PSYWAVE SUPER_POWER FOUL_PLAY
toxapex POISON_JAB BRINE SLUDGE_WAVE
dewgong ICE_SHARD ICY_WIND DRILL_RUN
drapion POISON_STING CRUNCH AQUA_TAIL
dunsparce ROLLOUT DRILL_RUN ROCK_SLIDE
altaria DRAGON_BREATH SKY_ATTACK MOONBLAST
whiscash MUD_SHOT BLIZZARD MUD_BOMB
feraligatr SHADOW_CLAW HYDRO_CANNON ICE_BEAM
stunfisk_galarian MUD_SHOT EARTHQUAKE ROCK_SLIDE
abomasnow POWDER_SNOW ENERGY_BALL WEATHER_BALL_ICE
medicham COUNTER ICE_PUNCH DYNAMIC_PUNCH
serperior VINE_WHIP AERIAL_ACE FRENZY_PLANT
walrein POWDER_SNOW ICICLE_SPEAR EARTHQUAKE`.split("\n").map(synthetic);

function synthetic(line) {
  const [species, fast, charged1, charged2] = line.split(" ");
  const [level, atk, def, hp] = GameMaster.getInstance().getPokemonById(species).defaultIVs.cp1500;
  const p = new Pokemon(species, 0, new Battle());
  Object.assign(p.ivs, {atk, def, hp});
  p.isCustom = true;
  p.setLevel(level, false);
  p.initialize(false);
  return {species, combatant_id: species, roster_clause_id: species, fast, charged1, charged2,
    level, atk, def, hp, cp: p.cp};
}

// Reported matchup is a development regression, excluded from the comparison pool.
function checkExamples() {
  const q = synthetic("quagsire_shadow MUD_SHOT AQUA_TAIL STONE_EDGE");
  const c = synthetic("corsola_galarian ASTONISH NIGHT_SHADE POWER_GEM");
  const a = synthetic("azumarill BUBBLE ICE_BEAM PLAY_ROUGH");
  const s = synthetic("skarmory STEEL_WING SKY_ATTACK BRAVE_BIRD");
  const l = synthetic("lanturn SPARK SURF THUNDERBOLT");
  const v = synthetic("venusaur VINE_WHIP FRENZY_PLANT SLUDGE_BOMB");
  const t = synthetic("talonflame INCINERATE FLAME_CHARGE FLY");
  for (const lead of [q, {...q, charged1:q.charged2, charged2:q.charged1}]) {
    function pick(hp, energy, enemyHp, shields, bench, prompt = false) {
      const team = createTeamSession({schema:"rl-private-3v3-handoff-v1", ruleset_id:"cp1500-lv50-v1",
        own_team:[c,a,s], opponent_team:[lead,...bench]}, {gamemasterPath, seed:17, shields:[shields,1],
        practiceCramorant:true, practiceSwipe:true,
        initial:[[{hp_points:enemyHp,energy_points:prompt ? 55 : 0}],[{hp_points:hp,energy_points:energy}]]});
      if (prompt) team.step(["charge_0","fast"]);
      const view = team.observe(1), action = createPracticeCpu()(view);
      assert.ok(view.legal_actions.includes(action));
      return action.startsWith("charge_") ? view.own.team[0].charged_moves[Number(action.at(-1))].move_id : action;
    }
    assert.equal(pick(10,55,100,0,[t,v]),"STONE_EDGE");
    assert.equal(pick(90,55,35,1,[a,s]),"AQUA_TAIL");
    assert.equal(pick(41,48,52,0,[t,v]),"fast");
    assert.equal(pick(45,0,70,0,[l,a],true),"shield_no");
    assert.equal(pick(45,0,70,0,[t,v],true),"shield_yes");
  }
}
checkExamples();

const opponents = {
  legacy: () => chooseTeamCpu,
  heavy: () => v => {
    const p = v.own.team[v.own.active_slot];
    const cost = a => p.charged_moves[Number(a.at(-1))].energy_cost;
    return v.legal_actions.filter(a => a.startsWith("charge_"))
      .sort((a, b) => cost(b) - cost(a))[0] ?? chooseTeamCpu(v);
  },
  conserve: () => v => {
    const legal = v.legal_actions;
    if (legal.includes("shield_no") && v.own.team.every(m => m.hp)) return "shield_no";
    const a = chooseTeamCpu(v);
    return a.startsWith("switch_") && legal.includes("fast") ? "fast" : a;
  },
  practice: createPracticeCpu,
  pressure: () => v => {
    const p = v.own.team[v.own.active_slot];
    const cost = a => p.charged_moves[Number(a.at(-1))].energy_cost;
    return v.legal_actions.filter(a => a.startsWith("charge_"))
      .sort((a, b) => cost(a) - cost(b))[0] ?? chooseTeamCpu(v);
  },
  patient: () => v => {
    const a = chooseTeamCpu(v), p = v.own.team[v.own.active_slot];
    if (a.startsWith("charge_") && v.legal_actions.includes("fast") &&
        p.energy_points < 60 && p.hp * 2 > p.max_hp) return "fast";
    return a;
  },
};
const sample = [[], []];
function run(sides, seed, which, version, opponent) {
  const t = createTeamSession({schema:"rl-private-3v3-handoff-v1", ruleset_id:"cp1500-lv50-v1",
    own_team:sides[0].team, opponent_team:sides[1].team}, {gamemasterPath, seed,
    shields:sides.map(s => s.shields), initial:sides.map(s => s.initial),
    practiceCramorant:true, practiceSwipe:true});
  const cpu = version ? createPracticeCpu() : chooseTeamCpu, other = opponents[opponent]();
  let r = t.response();
  while (r.observation) {
    const views = [t.observe(), t.observe(1)];
    const v = views[which], start = performance.now();
    const pick = cpu(v);
    sample[version].push((performance.now() - start) * 1000);
    assert.ok(v.legal_actions.includes(pick));
    const reply = other(views[1 - which]);
    r = t.step(which ? [reply, pick] : [pick, reply]);
  }
  if (r.truncated) return r.info.outcome;
  return r.reward === 0 ? "D" : r.reward === (which ? -1 : 1) ? "W" : "L";
}

// Independent draw after checking the single-charge regression. Do not
// combine this with the development run when reporting the candidate.
const holdout = process.argv[3] === "--holdout";
let state = holdout ? 0x26dec : 0x17a0bc0;
const rand = n => Math.floor(((state = (Math.imul(state, 1664525) + 1013904223) >>> 0) / 2**32) * n);
const reports = {};
for (let i = 0; i < 192; i++) {
  const deck = pool.slice();
  const full = i % 2 === 0, seed = (holdout ? 57001 : 41001) + i;
  const policies = holdout ? ["legacy", "heavy", "conserve", "practice", "pressure", "patient"] :
    ["legacy", "heavy", "conserve", "practice"];
  const opponent = policies[Math.floor(i / 2) % policies.length];
  const sides = [0, 1].map(() => ({
    team:Array.from({length:3}, () => {
      const p = deck.splice(rand(deck.length), 1)[0];
      if (!holdout) return p;
      const gm = GameMaster.getInstance().getPokemonById(p.species);
      const options = gm.chargedMoves.filter(id => id !== p.charged1 && id !== p.charged2);
      const second = options.length && rand(2) ? options[rand(options.length)] : p.charged2;
      return rand(2) ? {...p, charged1:second, charged2:p.charged1} : {...p, charged2:second};
    }),
    shields:full ? 2 : rand(3),
    initial:full ? [] : Array.from({length:3}, () => ({hp_points:12 + rand(79), energy_points:rand(101)})),
  }));
  // Both lineups play the tested policy, each in both engine seats. These
  // correlated pairs are a sensitivity check, not independent observations.
  for (const order of [sides, sides.slice().reverse()]) for (const seat of [0, 1]) {
    const results = [0, 1].map(version => run(order, seed, seat, version, opponent));
    for (const group of ["total", opponent, full ? "full" : "partial", "seat" + seat]) {
      const r = reports[group] ??= {};
      const key = results.join("/");
      r[key] = (r[key] || 0) + 1;
      if (key === "W/L" && !r.firstLoss) r.firstLoss = {i, seat, opponent,
        team:order[seat].team.map(p=>p.species), foe:order[1-seat].team.map(p=>p.species)};
    }
  }
}
console.log(JSON.stringify(reports));
for (const list of sample) {
  list.sort((a,b) => a-b);
  console.log("choice us n/p50/p95/p99/max", list.length, ...[.5,.95,.99,1].map(q => list[Math.ceil(list.length*q)-1].toFixed(2)));
}
