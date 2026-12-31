"use strict";
const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const ui = fs.readFileSync(path.join(__dirname, "../pvpoke_team_battle_ui.py"), "utf8");
function section(start, end) {
  const first = ui.indexOf("function " + start + "(");
  const last = ui.indexOf("function " + end + "(", first);
  assert(first >= 0 && last > first);
  return ui.slice(first, last);
}
const impl = section("resetRecall", "showRecallQuestion") + section("chargeReadiness", "updateHint");

function setup(id = "cramorant") {
  const forbid = () => { throw Error("unexpected private input"); };
  const moves = {tap: {cooldown: 500, energyGain: 10}, shot: {energy: 35}};
  Object.defineProperty(moves, "unseen", {get: forbid});
  const el = {reset() {}, replaceChildren() {}};
  const ctx = vm.createContext({moves, $: () => el, t: x => x, name: x => x, move: x => x,
    TURN_MS: 500, fastCountExercise: null, recall: null, current: null});
  vm.runInContext(impl + "\nresetRecall()", ctx);
  const row = {species: id, fainted: false, seen_moves: [], disguise: "intact"};
  const foe = {active_species: id, revealed: [row], active_disguise: "intact", shields: 0};
  for (const obj of [foe, row]) for (const key of ["team", "hp", "energy_points", "charged_moves", "roster"])
    Object.defineProperty(obj, key, {get: forbid});
  const view = {turn: 1, phase: "turn", legal_actions: ["fast", "wait"], recent_events: [], opponent: foe,
    own: {active_slot: 0, team: [{species: "own", charged_moves: [{move_id: "ownShot"}]}, {species: "ally"}]}};
  const event = (seq, fast = true) => ({seq, turn: 1, kind: fast ? "fast" : "charged", actor: "opponent",
    species: id, move_id: fast ? "tap" : "shot"});
  const events = [event(1), event(2), event(3), event(4), event(5, false), event(6)];
  function record(revision, turn, options = {}) {
    view.turn = turn;
    const rows = (view.recent_events || []).filter(e => ["fast","charged"].includes(e?.kind));
    const count_window = {version: "a".repeat(64), revision, tail: view.recent_events?.at(-1)?.seq ?? 0,
      resolved: rows.map(e => [e.seq, id, e.move_id, e.kind === "fast" ? [10,500] : [35]])};
    ctx.current = {battle_id: "b", revision, count_window, mode: "quick_three", status: "battle", observation: view, ...options};
    ctx.recordRecall(ctx.current, moves, ctx.recall);
    return ctx.recall.matchups.get(turn + "/" + view.phase);
  }
  function reveal() {
    view.recent_events = events;
    row.seen_moves = ["tap", "shot"];
  }
  return {ctx, row, view, moves, event, events, record, reveal};
}

test("only resolved and disclosed moves, stored at the selected turn, phase and replay", () => {
  for (const id of ["cramorant", "mimikyu"]) {
    const {ctx, view, record, reveal} = setup(id);
    const old = record(3, 1);
    reveal();
    const note = record(4, 2);
    assert.equal(note.charges[0].hits, 2);
    assert.equal(record(4, 2), note);
    assert.match(ctx.matchupText(old), /不明/);
    assert.doesNotMatch(ctx.matchupText(old), /shot/);
    view.phase = "shield";
    view.legal_actions = ["shield_yes", "shield_no"];
    const shield = record(5, 2);
    assert.match(ctx.matchupText(shield), /不明.*盾を使う.*盾を温存/);
    assert.doesNotMatch(ctx.matchupText(shield), /shot|今撃つ|交代/);
    view.phase = "replace";
    view.legal_actions = ["switch_1"];
    assert.match(ctx.matchupText(record(6, 2)), /不明.*交代/);
    ctx.current = {status: "terminated", mode: "quick_three", revision: 7, battle_id: "b"};
    assert.equal(ctx.reviewedMatchup(2, "turn", 1), note);
    assert.equal(ctx.reviewedMatchup(2, "shield", 2), shield);
    assert(!ctx.reviewedMatchup(2, "turn", 2));
    assert(!ctx.reviewedMatchup(3, "turn"));
    ctx.current.battle_id = "other";
    assert(!ctx.reviewedMatchup(2, "turn"));
    ctx.current.battle_id = "b";
    ctx.current.revision = 8;
    assert(!ctx.reviewedMatchup(2, "turn"));
    ctx.resetRecall();
    assert.equal(ctx.recall.matchups.size, 0);
  }
});

test("missing proof never fills an unseen move, a gap, or a different scope", () => {
  for (const mode of ["missing", "revision", "cost", "fast", "gain", "timing", "impossible", "fainted",
                      "hidden", "unseen", "partial", "other", "exercise", "late"]) {
    const {ctx, view, row, moves, record, reveal} = setup();
    if (mode !== "late") record(0, 1);
    reveal();
    if (mode === "missing") view.recent_events.splice(1, 1);
    if (mode === "cost") delete moves.shot.energy;
    if (mode === "fast") delete moves.tap.energyGain;
    if (mode === "gain") moves.tap.energyGain = 101;
    if (mode === "timing") moves.tap.cooldown = 750;
    if (mode === "impossible") moves.shot.energy = 90;
    if (mode === "fainted") row.fainted = true;
    if (mode === "hidden") view.opponent.revealed = [];
    if (mode === "unseen") row.seen_moves = ["tap"];
    if (mode === "partial") { view.recent_events.length = 4; row.seen_moves.push("unseen"); }
    if (mode === "exercise") ctx.fastCountExercise = {};
    const note = record(mode === "revision" ? 2 : 1, 2, mode === "other" ? {mode: "other"} : {});
    if (["fainted", "hidden", "other", "exercise"].includes(mode)) assert(!note, mode);
    else {
      assert(note, mode);
      assert.match(ctx.matchupText(note), /不明/, mode);
      assert.doesNotMatch(ctx.matchupText(note), /shot|unseen/, mode);
    }
  }
});

test("duplicate positions must not bind an earlier comparison to a later reveal", () => {
  const {ctx, view, record, reveal} = setup();
  record(0, 1);
  view.opponent.active_species = "elsewhere";
  record(1, 2);
  view.opponent.active_species = "cramorant";
  reveal();
  record(2, 2);
  ctx.current = {status: "terminated", mode: "quick_three", revision: 3, battle_id: "b"};
  assert(!ctx.reviewedMatchup(2, "turn"));
});

test("energy caps before a spend, passive effects are not hits, and new forms do not rewrite old hints", () => {
  const {ctx, view, record, reveal, event} = setup();
  record(0, 1);
  reveal();
  view.opponent.active_gulp_form = "cramorant_gorging";
  view.recent_events = Array.from({length: 12}, (_, i) => event(i + 1));
  // 12 * 10 caps at 100, then two publicly resolved 35-cost uses leave 30.
  view.recent_events.push(event(13, false), event(14, false), {...event(15), kind: "passive", move_id: "unseen"});
  const before = record(1, 2);
  assert.equal(before.charges.length, 1);
  assert.equal(before.charges[0].hits, 1);
  view.recent_events.push(event(16));
  delete view.opponent.active_gulp_form;
  const after = record(2, 3);
  assert.equal(after.charges[0].hits, 0);
  assert.match(ctx.matchupText(after), /追加の命中なし/);
  assert.doesNotMatch(ctx.matchupText(after), /ピカチュウ/);
  assert.match(ctx.matchupText(before), /ピカチュウ/);
  assert(!record(3, 4, {battle_id: "new"}));
  assert.equal(ctx.recall.matchups.size, 0);
});

test("a matched comparison requires a legal alternative, the same actor and any claimed form", () => {
  const {ctx, view, record, reveal} = setup();
  record(0, 1);
  reveal();
  view.opponent.active_gulp_form = "cramorant_gulping";
  view.own.team[0].charged_moves.push({move_id: "ownOther"});
  view.legal_actions = ["fast", "charge_0", "charge_1", "switch_1"];
  const note = record(1, 2);
  view.legal_actions = ["charge_0"];
  record(2, 3);
  view.phase = "shield";
  view.legal_actions = ["shield_no"];
  const prompt = record(3, 3);
  ctx.current = {status: "terminated", mode: "quick_three", revision: 4, battle_id: "b"};
  const compare = (type, extra) => ctx.recommendationMatchup({type, turn: 2, species: "own", ...extra});
  for (const type of ["charge_now", "other_charge", "charge_later"]) {
    assert.equal(compare(type, {move_id: "ownOther"}), note);
    assert(!compare(type, {move_id: "unseen"}));
    assert(!compare(type, {move_id: "ownShot", turn: 3}));
    assert(!compare(type, {move_id: "ownShot", species: "ally"}));
  }
  assert.equal(compare("switch", {target: "ally"}), note);
  assert.equal(compare("switch", {target: "ally", opponent_gulp_form: "cramorant_gulping"}), note);
  assert(!compare("switch", {target: "ally", opponent_gulp_form: "cramorant_gorging"}));
  assert(!compare("switch", {target: "missing"}));
  assert.equal(compare("shield", {turn: 3, use_shield: false}), prompt);
  assert(!compare("shield", {turn: 3, use_shield: true}));
  assert(!compare("shield", {turn: 3}));
});

test("no regular Minior hint and contradictory Disguise is unknown", () => {
  for (const id of ["minior_meteor", "minior_core", "other"]) {
    const {record, reveal} = setup(id);
    record(0, 1);
    reveal();
    assert(!record(1, 2));
  }
  const {record, ctx, row} = setup("mimikyu");
  row.disguise = "busted";
  const note = record(0, 1);
  assert.equal(note.disguise, null);
  assert.match(ctx.matchupText(note), /ばけのかわ不明/);
});

test("another announcement or revealed move without its spend cannot reuse an earlier count", () => {
  for (const missing of ["announcement", "unmatched", "cost drift", "resolution"]) {
    const {ctx, view, row, record, reveal, moves, event} = setup();
    record(0, 1);
    reveal();
    const prior = record(1, 2);
    assert.equal(prior.charges[0].hits, 2);
    if (missing === "announcement" || missing === "resolution") {
      view.recent_events.push({seq: 7, turn: 3, actor: "opponent", species: row.species, kind: "charge_announced"});
    }
    if (missing === "resolution") view.recent_events.push({...event(8, false), turn: 4});
    if (missing === "unmatched") row.seen_moves.push("unseen");
    if (missing === "cost drift") moves.shot.energy = 45;
    const text = ctx.matchupText(record(2, 4));
    assert.match(text, /回数は不明/, missing);
    assert.doesNotMatch(text, /shot|unseen/);
    assert.match(ctx.matchupText(prior), /消費35.*あと2回/);
  }
});

test("same revision recovery is idempotent, a resolved second shield prompt spends once", () => {
  const {ctx, view, row, record, reveal, event} = setup("mimikyu");
  record(0, 1);
  reveal();
  view.recent_events.push(event(7), event(8), event(9));
  const prior = record(1, 2);
  assert.equal(record(1, 2), prior);
  view.recent_events.push({seq: 10, turn: 3, actor: "opponent", species: row.species, kind: "charge_announced"});
  view.phase = "shield";
  assert.equal(record(2, 3).charges.length, 0);
  view.phase = "turn";
  view.recent_events.push({...event(11, false), turn: 3});
  const resolved = record(3, 4);
  assert.equal(resolved.charges[0].hits, 3); // 80 - 35 - 35 = 10
  assert.equal(record(3, 4), resolved);
  assert.equal(ctx.recall.opponents.get(row.species).points, 10);
});

test("a recovered opening with the same battle id cannot carry counts across restarts", () => {
  const {ctx, view, row, record, reveal} = setup();
  record(0, 1);
  reveal();
  const earlier = record(1, 2);
  assert.equal(earlier.charges[0].hits, 2);
  view.recent_events = [];
  row.seen_moves = [];
  const again = record(2, 1);
  assert(again);
  assert.equal(ctx.recall.start, 2);
  assert.equal(ctx.recall.opponents.size, 0);
  assert.equal(ctx.recall.matchups.size, 1);
  assert.match(ctx.matchupText(again), /回数は不明/);
  reveal();
  const next = record(3, 2);
  assert.notEqual(next, earlier);
  assert.equal(next.charges[0].hits, 2);
  ctx.current = {status: "terminated", mode: "quick_three", revision: 4, battle_id: "b"};
  assert.equal(ctx.reviewedMatchup(2, "turn", 1), next);
});

test("unknown count on unverified windows, missing tail or contradictory repeats", () => {
  for (const defect of ["legacy","tail","version","null","repeat","turn","units","order"]) {
    const {ctx,view,record,reveal} = setup();
    record(0,1);
    reveal();
    const window = {version:"a".repeat(64),revision:1,tail:6,
      resolved:view.recent_events.map(e=>[e.seq,e.species,e.move_id,e.kind==="fast"?[10,500]:[35]])};
    if (defect==="legacy") delete window.version;
    if (defect==="tail") view.recent_events.pop();
    if (defect==="version") window.version="b".repeat(64);
    if (defect==="null") view.recent_events=[null];
    if (defect==="turn") view.recent_events[2].turn=10;
    if (defect==="units") window.resolved[4][3]=[30];
    if (defect==="order") view.recent_events.reverse();
    const opts={count_window:window};
    const note=record(1,2,opts);
    if (defect==="repeat") {
      assert.equal(note.charges[0].hits,2);
      view.recent_events[0].turn=2;
      record(1,2,opts);
    }
    assert.match(ctx.matchupText(note),/回数は不明/,defect);
    assert.doesNotMatch(ctx.matchupText(note),/shot|あと2回/,defect);
  }
});

test("delayed report, failed request and state cannot cross a result boundary", async () => {
  const part = (a,b) => {
    const i=ui.indexOf(a), j=ui.indexOf(b,i);
    assert(i>=0 && j>i);
    return ui.slice(i,j);
  };
  const code=part("let reviewOwner=null;", "function render(){") +
    part("async function syncState(", "function step(") +
    part("async function replayOpening(", "$('restart-battle').addEventListener") +
    part("$('review').addEventListener", "$('practice-save-retry').addEventListener");
  const buttons={}, elements={};
  const $=id=>elements[id]??={textContent:"",replaceChildren(){this.textContent="";},addEventListener(_,fn){buttons[id]=fn;}};
  const result={mode:"quick_three",status:"terminated",revision:127,battle_id:"same"};
  let complete,fail;
  const ctx=vm.createContext({$,t:x=>x,current:result,stale:false,diag:null,diagEpoch:0,route:"",perform:fn=>fn(),
    clearFastImpact(){},diagnosticGuard(){},api:()=>new Promise((yes,no)=>{complete=yes;fail=no;})});
  vm.runInContext(code,ctx);
  for(const action of ["review","scenario-review"]) for(const error of [false,true]){
    ctx.current=result;
    ctx.syncReviewOwner();
    const response=buttons[action]();
    assert($(action==="review"?"review-output":"scenario-output").textContent);
    ctx.current={...result,revision:242};
    ctx.syncReviewOwner();
    const output=$(action==="review"?"review-output":"scenario-output");
    assert.equal(output.textContent,"");
    output.textContent="second";
    if(error) fail(Error("delayed")); else complete({});
    await response;
    assert.equal(output.textContent,"second");
  }
  const latest=ctx.current;
  for (const next of [result,{...latest,status:"battle"},{...latest,battle_id:"other"}]) {
    const pending=ctx.syncState("same");
    complete(next);
    await assert.rejects(pending);
    assert.equal(ctx.current,latest);
  }
  const pending=ctx.syncState("same");
  const newer=ctx.current={...latest,revision:243,status:"battle"};
  complete(latest);
  await pending;
  assert.equal(ctx.current,newer);
  ctx.current=result;
  for(const operation of ["rematch","restart"]){
    const req=ctx.replayOpening(operation,{});
    complete({...result,status:"battle",observation:{turn:1,phase:"turn"}});
    await assert.rejects(req,e=>e.status===409);
  }
});

test("public moves must match the same resolved set on first receipt and retry", () => {
  for (const id of ["cramorant","mimikyu"]) {
    for (const retry of [false,true]) {
      for (const mode of ["same","reverse","extra","lost","no fast","absent","duplicate","no target","ambiguous","fainted"]) {
        const {ctx,view,row,record,reveal}=setup(id);
        record(0,1);
        reveal();
        const older=record(1,2);
        if(retry) assert.equal(record(2,3).charges[0].hits,2);
        const points=ctx.recall.opponents.get(id).points;
        if(mode==="reverse") row.seen_moves.reverse();
        if(mode==="extra") row.seen_moves.push("unseen");
        if(mode==="lost") row.seen_moves=["tap"];
        if(mode==="no fast") row.seen_moves=["shot"];
        if(mode==="absent") delete row.seen_moves;
        if(mode==="duplicate") row.seen_moves.push("shot");
        if(mode==="no target") view.opponent.revealed=[];
        if(mode==="ambiguous") view.opponent.revealed.push(row);
        if(mode==="fainted") row.fainted=true;
        const note=record(2,3);
        const expected=["same","reverse"].includes(mode)?2:undefined;
        assert.equal(note?.charges[0]?.hits,expected,mode);
        if(note && !expected) assert.match(ctx.matchupText(note),/回数は不明/);
        assert.equal(ctx.recall.opponents.get(id).points,points);
        view.opponent.revealed=[row];
        row.fainted=false;
        row.seen_moves=["tap","shot"];
        // A clean retry cannot fill a disputed historical count. Adjacent turns remain valid.
        assert.equal(record(2,3)?.charges[0]?.hits,expected,mode);
        const next=record(3,4);
        ctx.current={status:"terminated",mode:"quick_three",battle_id:"b",revision:4};
        assert.equal(ctx.reviewedMatchup(3,"turn",2)?.charges[0]?.hits,expected,mode);
        assert.equal(ctx.reviewedMatchup(2,"turn",1),older);
        assert.equal(older.charges[0].hits,2);
        assert.equal(ctx.reviewedMatchup(4,"turn",3),next);
        assert.equal(next.charges[0].hits,2);
      }
    }
  }
});

const piece=(source,first,last)=>{
  const i=source.indexOf(first),j=source.indexOf(last,i);
  assert(i>=0&&j>i,first);
  return source.slice(i,j);
};
const source=file=>fs.readFileSync(path.join(__dirname,"..",file),"utf8");

function transfer(){
  const buttons={}, els={}, calls=[];
  const el=()=>({value:"",remove(){},append(){},prepend(){},before(){},after(){},addEventListener(_,fn){buttons.start=fn}});
  const $=id=>els[id]??=el();
  const rows=["a","b","c"].map(species=>({species,fast:"tap",charged1:"shot"}));
  const ctx=vm.createContext({$,calls,document:{createElement:el},busy:false,selectionPracticeFresh:()=>true,
    isLegalSpecies:()=>true,validSecond:()=>true,validateCustomRoster:members=>({ok:true,members}),
    catalog:Object.fromEntries(rows.map(r=>[r.species,{fastMoves:["tap"],chargedMoves:["shot"]}])),
    quickOwnSlots:rows.slice(),quickCpuSlots:rows.slice(),copiedStats:[],rosterStats:[],selectedSwitchOpening:null,
    applyRowsToEditor(){},updateSetupControls(){},beginOpening(){},message(){},perform:fn=>fn(),t:x=>x,
    current:null,route:"",api:async(_,body)=>{calls.push(body);return {mode:"quick_three"}}});
  vm.runInContext(piece(ui,"let roleOpening=null","const SAVED_PRACTICE_ENTRY")+
    piece(ui,"$('quick-start').addEventListener","$('start').addEventListener"),ctx);
  const packet={at:1,source:null,payload:{quick_three:true,own_members:rows,opponent_members:rows},
    intent:{kind:"save_shield",turn:5,decisions_before:2,binding:"b".repeat(64),condition_key:"a".repeat(64)}};
  return {ctx,packet,buttons,calls};
}
test("P1 rejected transfer leaves ordinary quick start available",async()=>{
  const {ctx,packet,buttons,calls}=transfer();
  ctx.updateSetupControls=()=>{throw Error("editor rejected")};
  await assert.rejects(ctx.acceptSelectionPracticeTransfer(packet),/editor rejected/);
  await buttons.start();
  assert.equal(calls.length,1);
  assert(!calls[0].pattern_lesson);
});
test("P1 truncated team cannot start a fixed lesson",async()=>{
  for(const side of ["quickCpuSlots","quickOwnSlots"]){
    const {ctx,packet,buttons,calls}=transfer();
    await ctx.acceptSelectionPracticeTransfer(packet);
    ctx[side].pop();
    await assert.rejects(buttons.start(),/比較し直して/);
    assert.equal(calls.length,0);
  }
});
test("P1 same ID after rematch already has its first event",()=>{
  const {ctx,view,row,record,reveal,event}=setup();
  record(0,1);reveal();record(1,2);
  assert(ctx.recall.matchups.has("2/turn"));
  view.recent_events=[event(1)];row.seen_moves=["tap"];
  record(4,3,{opening_revision:3});
  assert(!ctx.recall.matchups.has("2/turn"));
  assert.equal(ctx.recall.start,null);
  assert.notEqual(ctx.recall.opponents.get("cramorant")?.points,15);
});
test("P1 malformed API events do not manufacture a fresh opening or a zero increment",async()=>{
  for(const [turn,events] of [[1,null],[3,null],[3,[]]]){
    const {ctx,view,record,reveal}=setup();
    record(0,1);reveal();record(1,2);
    const bad={...ctx.current,revision:2,observation:{...view,turn,recent_events:events}};
    Object.assign(ctx,{fetch:async()=>({ok:true,json:async()=>bad}),key:"",practiceMoveVersion:"a".repeat(64)});
    vm.runInContext(piece(ui,"async function api(","function selectionAction"),ctx);
    const recovered=await ctx.api("state");
    ctx.recordRecall(recovered,ctx.moves,ctx.recall);
    assert.notEqual(ctx.recall.start,2);
    assert.equal(ctx.recall.complete,false);
    assert.notEqual(ctx.recall.opponents.get("cramorant")?.known,true);
  }
});
test("P3 surplus resolved event does not commit window or version",()=>{
  const {ctx,record,view}=setup(),tracker=ctx.recall;
  const state={revision:0,observation:view,count_window:{version:"a".repeat(64),tail:0,revision:0,resolved:[[1]]}};
  assert.equal(ctx.validateCountWindow(state,ctx.moves,tracker),false);
  assert.equal(tracker.version,undefined);
  assert.equal(tracker.window,undefined);
});
test("P3 stale terminal handler cannot write progress or issue a request",async()=>{
  const buttons={},els={},calls=[];
  const $=id=>els[id]??={textContent:"",replaceChildren(){this.textContent=""},addEventListener(_,fn){buttons[id]=fn}};
  const ctx=vm.createContext({$,current:{status:"terminated",battle_id:"s",revision:7},stale:false,
    t:s=>s,route:"",perform:fn=>fn(),api:async path=>{calls.push(path);return {}}});
  vm.runInContext(piece(ui,"let reviewOwner=null;","function render(){")+
    piece(ui,"$('review').addEventListener","$('practice-save-retry').addEventListener"),ctx);
  ctx.syncReviewOwner();
  ctx.current={...ctx.current,revision:12};
  for(const name of ["review","scenario-review"]){
    const target=$(name==="review"?"review-output":"scenario-output");
    target.textContent="new";
    await buttons[name]();
    assert.equal(target.textContent,"new");
  }
  assert.equal(calls.length,0);
});
test("P2 stock snapshot keeps its own job, never a newer report's job",()=>{
  const ctx=vm.createContext({partyViews:{stack:[]},request:{mode:"field"},still:()=>true});
  vm.runInContext(piece(source("pvpoke_party_stock.js"),"const partyStockReports","function partyStockIvs")+
    piece(source("pvpoke_party_workspace.js"),"function partyReceive","function partyShowResult")+
    "this.stocks=partyStockReports",ctx);
  const report={kind:"strategic_preview",fields:[{}]};
  ctx.rememberPartyStockResult(report,ctx.request,ctx.still,"j1");
  ctx.partyReceive(report,ctx.request,ctx.still,{stock:{}}, "j1");
  assert(!ctx.partyViews.report);
  const saved=ctx.stocks.get("field");
  ctx.partyReceive(saved.result,ctx.request,saved.still,null);
  assert.equal(ctx.partyViews.report.job,"j1");
  ctx.partyReceive({...report},ctx.request,ctx.still,null);
  assert(!ctx.partyViews.report.job);
  ctx.partyReceive(report,ctx.request,()=>false,null);
  assert(!ctx.partyViews.report.job);
});
test("P2 uncomputed selection ignores orphan preview and invalid top row",()=>{
  const body=piece(source("pvpoke_party_ui.py"),"const sel=$('selectionResult');sel.replaceChildren();if(result.selection.status","$('result').replaceChildren(node('p','キャッシュ");
  let shown=0;
  const ctx=vm.createContext({selectionHandoff:{request:{}},$:()=>({replaceChildren(){},append(){}}),
    label:x=>x,addLine(){},node:()=>({append(){}}),showOpponentPatterns(){shown++}});
  const result={selection:{status:"未計算"},labels:{},roster:["a","b","c"]};
  Object.defineProperty(result,"opponent_preview",{get(){throw Error("must not access missing preview")}});
  ctx.result=result;vm.runInContext('{'+body+'}',ctx);
  ctx.result={...result,selection:{status:"計算済み",recommendations:[{selection:result.roster,worst_opponent:["x","y","z"]}]},
    opponent_preview:{selected:{selection:["c","b","a"]},comparison:[{}],
      opponent_patterns:[{selection:["x","y","z"],own_relative_floor:0}]}};
  ctx.result.labels=Object.fromEntries("abcxyz".split("").map(id=>[id,{species:id}]));
  vm.runInContext('{'+body+'}',ctx);
  assert.equal(shown,0);
  ctx.result.opponent_preview.selected.selection=result.roster;
  vm.runInContext('{'+body+'}',ctx);
  assert.equal(shown,1);
  shown=0;
  ctx.result.opponent_preview.opponent_patterns[0].own_relative_floor=null;
  vm.runInContext('{'+body+'}',ctx);
  assert.equal(shown,0);
});
