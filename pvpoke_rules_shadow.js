"use strict";
// Internal opt-in only. Never infer the rules from a date or an old recording.
// The legacy simulator is a compatibility target, not a verified Worlds model.
const fs = require("node:fs");
const path = require("node:path");
const {createHash} = require("node:crypto");
const {isDeepStrictEqual} = require("node:util");
const legacy = require("./pvpoke_rl_team_native.js");
const modern = require("./pvpoke_party_native.js");

const OLD = "cp1500-lv50-v1";
const NEW = "cp1500-lv50-go2026-270-v1";
const hash = data => createHash("sha256").update(data).digest("hex");
function rules(id) {
  if (id === OLD) return {clock:240000, engine:legacy};
  // Isolated 270s model assumption, not a universal GO clock or tiebreak.
  if (id === NEW) return {clock:modern.BATTLE_MS, clockBasis:"model_assumption", engine:modern};
  throw Error("Unverified ruleset");
}

// Include the actual dependencies of these isolated runs, not UI or unrelated
// sources. No existing checkpoint key can address this schema.
const source = path.resolve(process.env.PVP_PVPOKE_SOURCE,"src/js");
const revision = hash(JSON.stringify([
  ...["rules_shadow","party_native","rl_team_native","party_cpu","practice_cpu",
      "practice_forecast","practice_review","battle_policy","minior_strategy","node_matrix"]
    .map(name => hash(fs.readFileSync(path.join(__dirname,"pvpoke_"+name+".js")))),
  ...fs.readdirSync(source,{recursive:true}).filter(name=>name.endsWith(".js")).sort()
    .map(name => [name, hash(fs.readFileSync(path.join(source,name)))])
]));

function resolution(info, id, horizon) {
  const {clock} = rules(id);
  const {outcome:code,elapsed_ms:ms}=info;
  if (code === "unsupported") return {kind:"unsupported",score:null};
  if (code === "timeout") {
    if (Number.isSafeInteger(ms) && ms>=clock) return {kind:"clock_unresolved",score:null};
    // Only legacy encodes both reasons as timeout. Require a proven horizon.
    if (id===OLD && Number.isSafeInteger(ms) && ms>=0 && Number.isSafeInteger(horizon) &&
        horizon>0 && info.turns===horizon) return {kind:"search_cutoff",score:null};
    return {kind:"unclassified",score:null};
  }
  if (!Number.isSafeInteger(ms) || ms<0 || ms>clock)
    return {kind:"unclassified",score:null};
  if (code === "turn_limit" || code === "decision_budget")
    return {kind:"search_cutoff",score:null};
  if (code === "self_ko_win" || code === "opponent_ko_win")
    return {kind:"ko", score:code === "self_ko_win" ? 1 : -1};
  if (code === "simultaneous_ko") return {kind:"draw",score:0};
  throw Error("Missing terminal evidence");
}

function start(handoff, options) {
  const {engine} = rules(handoff.ruleset_id);
  const session = engine.createTeamSession(handoff, options);
  const flags = {clock:rules(handoff.ruleset_id).clock,
    publicSpecies:[...(options.publicSpecies ?? [])],policy:options.policy ?? "actions",
    practiceCramorant:!!options.practiceCramorant,practiceSwipe:!!options.practiceSwipe};
  // Keep both committed actions, RNG draws and events private. No CPU re-decision.
  function checkpoint() {
    const replay = session.privateReplay();
    return {schema:"private-rules-shadow-v2",revision,flags:structuredClone(flags),replay};
  }
  return {...session,checkpoint};
}

function restore(record, gamemasterPath) {
  if (record?.schema !== "private-rules-shadow-v2" || record.revision !== revision)
    throw Error("Unsupported recording version");
  const r = record.replay;
  if (r.ruleset_id !== r.handoff.ruleset_id ||
      hash(fs.readFileSync(gamemasterPath)) !== r.game_data_sha256)
    throw Error("Recording inputs changed");
  const session = start(r.handoff, {gamemasterPath,seed:r.seed,horizon:r.horizon,
    initial:r.initial_conditions,shields:r.starting_shields,
    publicSpecies:record.flags.publicSpecies,policy:record.flags.policy,
    practiceCramorant:record.flags.practiceCramorant,practiceSwipe:record.flags.practiceSwipe});
  for (const decision of r.decisions) session.step(decision.actions, decision.swipe_hits ?? null);
  // Compare the serialized contract, including RNG sequence and intermediate events.
  if (!isDeepStrictEqual(JSON.parse(JSON.stringify(session.checkpoint())),record))
    throw Error("Recording diverged");
  return session;
}
module.exports = {OLD, NEW, revision, rules, resolution, start, restore};
