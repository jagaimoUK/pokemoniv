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
// Fresh species and fixed opponent policies, independent of either practice version.
const timing = process.argv[3] === "--timing";
const entry = process.argv[3] === "--entry";
const timingCases = new Map([
  [83080,[0,2,"wait","switch_1"]],
  [83165,[1,43,"switch_2","wait"]],
]);
const extraLineups = process.argv[3] === "--post-charge-extra";
const resourceCheck = extraLineups || process.argv[3] === "--post-charge";
const chargedStart = resourceCheck || process.argv[3] === "--entry-pressure";
const fresh = chargedStart || process.argv[3] === "--entry-holdout";
const followUp = timing || entry || fresh || process.argv[3] === "--switch-check";
const acceptance = followUp || process.argv[3] === "--acceptance";
const validation = acceptance || process.argv[3] === "--validation";
const pool = (extraLineups ? `ariados INFESTATION CROSS_POISON MEGAHORN
beedrill BUG_BITE AERIAL_ACE SLUDGE_BOMB
butterfree BUG_BITE BUG_BUZZ PSYCHIC
raichu SPARK BRICK_BREAK THUNDER
raichu_alolan SPARK PSYCHIC THUNDER_PUNCH
venusaur RAZOR_LEAF FRENZY_PLANT PETAL_BLIZZARD
charizard AIR_SLASH BLAST_BURN DRAGON_CLAW
feraligatr BITE CRUNCH HYDRO_CANNON
sandslash METAL_CLAW BULLDOZE EARTHQUAKE
golbat BITE AIR_CUTTER OMINOUS_WIND
magneton CHARGE_BEAM DISCHARGE FLASH_CANNON
dewgong FROST_BREATH AQUA_JET AURORA_BEAM
cloyster FROST_BREATH AURORA_BEAM AVALANCHE
machamp BULLET_PUNCH CLOSE_COMBAT CROSS_CHOP
aurorus POWDER_SNOW WEATHER_BALL_ICE ANCIENT_POWER
cradily ACID BULLDOZE GRASS_KNOT` : resourceCheck ? `blastoise BITE FLASH_CANNON HYDRO_CANNON
pidgeot AIR_SLASH AERIAL_ACE BRAVE_BIRD
nidoqueen BITE EARTHQUAKE SLUDGE_WAVE
poliwrath BUBBLE DYNAMIC_PUNCH ICE_PUNCH
victreebel ACID LEAF_BLADE SLUDGE_BOMB
hypno CONFUSION FOCUS_BLAST PSYCHIC
marowak MUD_SLAP BONE_CLUB DIG
politoed BUBBLE BLIZZARD EARTHQUAKE
ludicolo BUBBLE BLIZZARD ENERGY_BALL
swellow STEEL_WING AERIAL_ACE BRAVE_BIRD
swalot INFESTATION GUNK_SHOT ICE_BEAM
drifblim ASTONISH ICY_WIND SHADOW_BALL
togekiss AIR_SLASH AERIAL_ACE ANCIENT_POWER
samurott FURY_CUTTER BLIZZARD MEGAHORN
cofagrigus ASTONISH SHADOW_BALL DARK_PULSE
galvantula VOLT_SWITCH CROSS_POISON DISCHARGE` : fresh ? `sandslash_alolan SHADOW_CLAW ICE_PUNCH DRILL_RUN
clefable CHARM SWIFT METEOR_MASH
primeape KARATE_CHOP CLOSE_COMBAT NIGHT_SLASH
slowbro CONFUSION SURF PSYCHIC
dragonite DRAGON_BREATH DRAGON_CLAW DRACO_METEOR
noctowl WING_ATTACK SKY_ATTACK SHADOW_BALL
gligar WING_ATTACK DIG NIGHT_SLASH
steelix DRAGON_TAIL PSYCHIC_FANGS EARTHQUAKE
flygon MUD_SHOT EARTH_POWER DRAGON_CLAW
toxicroak COUNTER MUD_BOMB SLUDGE_BOMB
froslass POWDER_SNOW AVALANCHE SHADOW_BALL
ferrothorn BULLET_SEED POWER_WHIP THUNDER
golurk MUD_SLAP SHADOW_PUNCH EARTH_POWER
chesnaught VINE_WHIP SUPER_POWER FRENZY_PLANT
diggersby QUICK_ATTACK FIRE_PUNCH EARTHQUAKE
greedent BULLET_SEED CRUNCH BODY_SLAM` : validation ? `guzzlord DRAGON_TAIL BRUTAL_SWING DRAGON_CLAW
araquanid BUG_BITE BUBBLE_BEAM BUG_BUZZ
gastrodon MUD_SLAP BODY_SLAM EARTH_POWER
ninetales_alolan POWDER_SNOW WEATHER_BALL_ICE PSYSHOCK
trevenant SHADOW_CLAW SEED_BOMB SHADOW_BALL
typhlosion INCINERATE BLAST_BURN THUNDER_PUNCH
hakamo_o DRAGON_TAIL BRICK_BREAK DRAGON_CLAW
golisopod SHADOW_CLAW X_SCISSOR LIQUIDATION
jellicent HEX SURF SHADOW_BALL
carbink ROCK_THROW ROCK_SLIDE MOONBLAST
corviknight SAND_ATTACK SKY_ATTACK IRON_HEAD
tropius AIR_SLASH LEAF_BLADE BRUTAL_SWING
bellibolt THUNDER_SHOCK DISCHARGE ZAP_CANNON
pangoro KARATE_CHOP CLOSE_COMBAT NIGHT_SLASH
marowak_alolan FIRE_SPIN BONE_CLUB SHADOW_BONE
scrafty COUNTER POWER_UP_PUNCH FOUL_PLAY
runerigus SHADOW_CLAW BRUTAL_SWING SHADOW_BALL
zweilous BITE DRAGON_PULSE BODY_SLAM` : `jumpluff FAIRY_WIND ACROBATICS ENERGY_BALL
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
walrein POWDER_SNOW ICICLE_SPEAR EARTHQUAKE`).split("\n").map(synthetic);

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
  stay: () => v => {
    const a = chooseTeamCpu(v);
    return a.startsWith("switch_") && v.legal_actions.includes("fast") ? "fast" : a;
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
// Frozen opening decisions only. These are interventions for scoring,
// never inputs to the chooser. 83016 is the inverse (banking won).
const interventions = new Map([
  [83020,[1,1,1]], [83044,[1,0,2]], [83058,[1,1,2]], [83082,[0,1,1]],
  [83092,[0,0,2]], [83174,[0,0,1]], [83016,[0,0,2]], [92022,[1,1,2]],
]);
function comparePlans(sides, seed, opponent) {
  if (!interventions.has(seed)) return;
  const [seat, move, slot] = interventions.get(seed);
  const opening = seed === 83020 ? ["fast","wait"] : [];
  const charge = "charge_" + move, swap = "switch_" + slot;
  const report = {seed,opponent};
  let reference;
  for (const plan of ["policy","throw","throwThenSwitch","switch","farm"]) {
    const t = createTeamSession({schema:"rl-private-3v3-handoff-v1",ruleset_id:"cp1500-lv50-v1",
      own_team:sides[0].team,opponent_team:sides[1].team},{gamemasterPath,seed,
      initial:sides.map(s=>s.initial),shields:sides.map(s=>s.shields),practiceCramorant:true,practiceSwipe:true});
    const cpu = createPracticeCpu(sides[1-seat].preview), reply = opponents[opponent]();
    let r=t.response(), n=0, pending=false, next=null;
    while (r.observation) {
      const v=t.observe(seat), w=t.observe(1-seat);
      let a=cpu(v);
      if (n < opening.length) a=opening[n];
      else if (n===opening.length) {
        reference ??= v;
        assert.deepEqual(v,reference);
        report.action=a;
        if (plan!=="policy") a=plan==="switch" ? swap : plan==="farm" ? "fast" : charge;
        pending=plan==="throwThenSwitch";
      } else if (pending && v.phase==="turn") {
        pending=false;
        if (v.legal_actions.includes(swap)) { a=swap; next=v.turn; }
      }
      // Trace legal wait/switch windows after either side attacks. A
      // shield prompt, forced replacement or cooldown wait isn't that turn.
      if (plan==="policy" && v.phase==="turn" && !v.legal_actions.includes("fast") &&
          v.legal_actions.some(x=>x.startsWith("switch_"))) {
        const m=v.own.team[v.own.active_slot];
        (report.after??=[]).push({turn:v.turn,action:a,hp:m.hp,energy:m.energy_points,
          shields:[v.own.shields,v.opponent.shields],target:v.opponent.active_species});
      }
      assert.ok(v.legal_actions.includes(a));
      const b=reply(w);
      r=t.step(seat ? [b,a] : [a,b]);
      n++;
    }
    report[plan]=r.truncated?r.info.outcome:r.reward===0?"D":r.reward===(seat?-1:1)?"W":"L";
    if (plan==="throwThenSwitch") report.swapTurn=next;
  }
  if (seed===83016) {
    assert.equal(report.policy,"W");
    assert.equal(report.action,swap);
    assert.equal(report.throw,"L");
  }
  if (seed===83020) {
    assert.equal(report.action,charge);
    assert.equal(report.policy,"W");
    assert.equal(report.switch,"L");
  }
  if (seed===92022) {
    assert.equal(report.action,charge);
    assert.deepEqual(report.after[0],{turn:2,action:"wait",hp:30,energy:48,shields:[0,0],target:"slowbro"});
    assert.equal(report.after[1].turn,4);
    assert.equal(report.after[1].target,"clefable");
    assert.equal(report.after[1].action,"switch_2");
    assert.equal(report.policy,"W");
  }
  if (seed===83082) {
    assert.equal(report.after[0].action,"wait");
    assert.equal(report.action,charge);
    assert.equal(report.policy,"W");
    assert.equal(report.throwThenSwitch,"L");
  }
  console.log(JSON.stringify(report));
}
const sample = [[], []];
function run(sides, seed, which, version, opponent, probe) {
  const t = createTeamSession({schema:"rl-private-3v3-handoff-v1", ruleset_id:"cp1500-lv50-v1",
    own_team:sides[0].team, opponent_team:sides[1].team}, {gamemasterPath, seed,
    shields:sides.map(s => s.shields), initial:sides.map(s => s.initial),
    practiceCramorant:true, practiceSwipe:true});
  // The draw creates an unordered public six. Bench identities only
  // reach the policy through a species preview, never a selection bit.
  const cpu = version ? createPracticeCpu(sides[1-which].preview) : chooseTeamCpu;
  const other = opponents[opponent]();
  let r = t.response();
  while (r.observation) {
    const views = [t.observe(), t.observe(1)];
    const v = views[which], start = performance.now();
    if (chargedStart && version && v.turn===1 && v.phase==="turn")
      assert.ok(v.legal_actions.some(a=>a.startsWith("charge_")));
    let pick = cpu(v);
    if (probe && v.turn === probe.turn && v.phase === "turn" && !probe.seen) {
      assert.equal(v.legal_actions.includes("fast"),false);
      assert.ok(v.legal_actions.includes("wait"));
      assert.equal(pick,probe.expected);
      probe.seen = true;
      if (probe.force) pick = probe.force;
    }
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
const holdout = validation || process.argv[3] === "--holdout";
let state = extraLineups ? 0x27dec0a : resourceCheck ? 0x27dec09 : chargedStart ? 0x27dec07 : fresh ? 0x27dec06 : followUp ? 0x27dec05 : acceptance ? 0x27dec04 : validation ? 0x27dec03 : holdout ? 0x26dec : 0x17a0bc0;
const rand = n => Math.floor(((state = (Math.imul(state, 1664525) + 1013904223) >>> 0) / 2**32) * n);
const reports = {};
for (let i = 0; i < (resourceCheck ? 12 : chargedStart ? 24 : fresh ? 36 : 192); i++) {
  const deck = pool.slice();
  const full = !chargedStart && i % 2 === 0;
  const seed = (extraLineups ? 95001 : resourceCheck ? 94001 : chargedStart ? 92001 : fresh ? 91001 : followUp ? 83001 : acceptance ? 81001 : validation ? 79001 : holdout ? 57001 : 41001) + i;
  const policies = holdout ? ["legacy", "heavy", "conserve", "practice", "pressure", "patient"] :
    ["legacy", "heavy", "conserve", "practice"];
  if (validation) policies[3] = "stay";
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
  // A separate stress draw: both leads have at least one legal charge
  // and two healthy substitutes. Keep all draws regardless of who wins.
  if (chargedStart) for (const side of sides) {
    side.initial = [{hp_points:25 + rand(65), energy_points:70 + rand(31)}];
    side.shields = 1 + rand(2);
  }
  if (validation) sides.forEach((side,j) => {
    side.preview = side.team.concat(deck.slice(3*j,3*j+3)).map(p => p.species).sort();
  });
  if (timing) {
    // Intervene only on the first post-throw decision under study.
    // Neither policy gets to see the other side's simultaneous reply.
    const planned = timingCases.get(seed);
    if (!planned) continue;
    const [seat,turn,expected,alternative] = planned;
    const outcomes = [null,alternative].map(force => {
      const probe = {turn,expected,force};
      const result = run(sides,seed,seat,1,opponent,probe);
      assert.ok(probe.seen);
      return result;
    });
    timingCases.delete(seed);
    console.log({seed,turn,expected,alternative,outcomes});
    assert.deepEqual(outcomes,["W","L"]);
    continue;
  }
  if (chargedStart && interventions.has(seed)) comparePlans(sides,seed,opponent);
  if (entry) {
    comparePlans(sides,seed,opponent);
    continue;
  }
  // In validation use each direction once, with no repeated mirror rows.
  // In the original draws, both teams play in both seats. These
  // correlated pairs are a sensitivity check, not independent observations.
  for (const order of validation ? [sides] : [sides, sides.slice().reverse()]) for (const seat of [0, 1]) {
    const results = [0, 1].map(version => run(order, seed, seat, version, opponent));
    if (fresh) console.log(seed,seat,results.join("/"));
    for (const group of ["total", opponent, full ? "full" : "partial", "seat" + seat]) {
      const r = reports[group] ??= {};
      const key = results.join("/");
      r[key] = (r[key] || 0) + 1;
      if (key === "W/L" && !r.firstLoss) r.firstLoss = {i, seat, opponent,
        team:order[seat].team.map(p=>p.species), foe:order[1-seat].team.map(p=>p.species)};
    }
  }
}
if (timing) assert.equal(timingCases.size,0);
if (!entry && !timing) console.log(JSON.stringify(reports));
for (const list of sample.filter(a=>a.length)) {
  list.sort((a,b) => a-b);
  console.log("choice us n/p50/p95/p99/max", list.length, ...[.5,.95,.99,1].map(q => list[Math.ceil(list.length*q)-1].toFixed(2)));
}
