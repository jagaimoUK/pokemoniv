const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
process.env.PVP_PVPOKE_SOURCE = path.resolve(__dirname, "../vendor/pvpoke");
const {roleAction} = require("../pvpoke_party_continuity.js");

test("copy preserves evidence boundaries and refuses mismatched record versions", () => {
  const api = {};
  vm.runInNewContext(fs.readFileSync(path.resolve(__dirname, "../pvpoke_tournament_match_review_ui.js"), "utf8"), api);
  const slots = ["b","a","c","d","e","f"].map(species=>({species,cp:1490,privateName:"never-copy"}));
  const item = {ref:"private-ref",observation:{own_pgtm:{slots,picks:[0,1,2],display_order:[2,1,0]}},
    roles:{video:[["a","lead"],["b","switch"]],notes:"never-copy"}};
  const value = {timeline:[{ref:item.ref,match_id:"M001"}],groups:[{id:"R001",slots}],
    report:{opponents:[{id:"R001"}],observations:{matches:[{id:"M001",roster:"R001",lead:null,selected:["a","b","c"]}]}}};
  const copy = (...keys)=>api.tournamentConsultation(value,[item],new Set(keys),()=>null);
  assert.equal(copy(),null);
  const payload = copy("games","simulation");
  const match = payload.observations.matches[0];
  assert.equal(match.ownLead,null);
  assert.equal(match.enemyLead,null);
  assert.equal(match.enemyAppearances[0][0],"a");
  assert.equal(match.own.join(","),"a,b,c");
  assert.equal(payload.trials[0].uncomputed,"no_current_comparison");
  assert.doesNotMatch(JSON.stringify(payload),/1490|private-ref|never-copy|display_order/);
  item.own = [slots[1],slots[2],slots[0]];
  const corrected = copy("games","teams");
  assert.equal(corrected.observations.matches[0].ownLead,"a");
  assert.equal(corrected.opponents[0].slots[0].cp,1490);
  assert.doesNotMatch(JSON.stringify(corrected),/private-ref|never-copy/);
  item.ref = "modified";
  assert.throws(()=>copy("games"), error=>error.status===409);
});

const both = ["both", "b", "c"];
function view(hp, actions, slot = 0, ids = ["a", "b", "c"]) {
  return {
    own: {active_slot:slot, shields:1, team:ids.map((combatant_id, i) =>
      ({combatant_id, hp:i === slot ? hp : 100, max_hp:100, energy_points:60}))},
    legal_actions:actions,
    get privateReplay() { throw Error("private state"); }
  };
}
test("exact half HP banks a ready charge only when the pivot can enter", () => {
  const legal = ["fast", "charge_0", "switch_1", "switch_2"];
  assert.equal(roleAction(view(51, legal), both), "charge_0");
  assert.equal(roleAction(view(50, legal), both), "switch_1");
  assert.equal(roleAction(view(50, legal), ["both", "c", "b"]), "switch_2");
  assert.equal(roleAction(view(50, legal, 0, ["a","c","b"]), both), "switch_2");
  assert.equal(roleAction(view(50, ["fast","charge_0"]), both), "charge_0");
  assert.equal(roleAction(view(50, ["fast"]), both), "fast");
});
test("reserve the last shield only for a living closer", () => {
  const legal = ["shield_no","shield_yes"], lead = view(70, legal);
  assert.equal(roleAction(lead, ["standard","b","c"]), "shield_yes");
  assert.equal(roleAction(lead, ["pivot","b","c"]), "shield_yes");
  assert.equal(roleAction(lead, ["reserve","b","c"]), "shield_no");
  assert.equal(roleAction(view(10, legal, 2), both), "shield_yes");
  lead.own.team[2].hp = 0;
  assert.equal(roleAction(lead, both), "shield_yes");
});
test("forced replacement and a single survivor never create an illegal action", () => {
  const forced = view(0, ["switch_1","switch_2"]);
  forced.phase = "replace";
  assert.equal(roleAction(forced, ["pivot","c","b"]), "switch_2");
  forced.legal_actions = ["switch_2"];
  assert.equal(roleAction(forced, both), "switch_2");
  assert.equal(roleAction(view(10, ["fast","switch_2"]), both), "fast");
});

const ui = {};
vm.runInNewContext(fs.readFileSync(path.resolve(__dirname, "../pvpoke_tournament_roles_ui.js"),"utf8"), ui);
function row(...outcomes) {
  return {cells:outcomes.map(o=>o==="?"?{status:"uncomputed",outcome:"W"}:{status:"completed",outcome:o}),
          paired:{common:outcomes.slice(0,3).filter(o=>o!=="?").length}};
}
test("rank only the common primary cases, even when the CP sensitivity reverses",()=>{
  const base=row("W","W","L","W"), a=row("W","L","W","L"), b=row("L","?","?","W");
  const ranked=ui.closestRoleAlternative(base,[b,a],3);
  assert.equal(ranked.best,a);
  assert.deepEqual([...ranked.common],[0]);
  assert.equal(ranked.changed,0);
  assert.deepEqual([...ui.primaryRolePairs(base,b,3)],[0]);
});
test("no comparable trials or disjoint completed trials yield no recommendation",()=>{
  const base=row("W","L","W","W");
  for(const choices of [[],[row("?","?","?","W")],[row("W","?","?","W"),row("?","L","?","W")]]){
    assert.equal(ui.closestRoleAlternative(base,choices,3),null);
  }
});

test("role evidence isolates one rule on completed primary conditions only",()=>{
  const base=row("W","L","W","W"), pivot=row("W","?","L","W"), reserve=row("L","W","?","L");
  const rows=[base,{...pivot,kind:"control",mode:"pivot"},{...reserve,kind:"control",mode:"reserve"}];
  base.cells[0].role_trace={opening_end:{shields:1}};
  for(const c of [pivot.cells[1],pivot.cells[3],reserve.cells[0]])
    c.role_trace={divergence:{turn:7,chosen:"fast",other:"switch_1"}};
  assert.equal(ui.primaryRoleEvidence(rows,3,0).opening.shields,1);
  assert.equal(ui.primaryRoleEvidence(rows,3,1).change.turn,7);
  assert.equal(ui.primaryRoleEvidence(rows,3,1).standard,reserve.cells[0]);
  assert.equal(ui.primaryRoleEvidence(rows,3,2).paired,2);
  assert.equal(ui.primaryRoleEvidence(rows,3,2).j,undefined);
  assert.equal(ui.primaryRoleEvidence([base],3,1),null);
});

test("roster gaps, case, exported shadow suffix and shared species clause",()=>{
  const six=["a","b","c","d","e","f"];
  const catalog={a:{dex:1},a_shadow:{dex:1},form:{dex:1}};
  assert.match(ui.roleRosterIssue(six.slice(1),"相手",catalog),/相手.*不足/);
  assert.match(ui.roleRosterIssue([...six.slice(0,5)," "],"相手",catalog),/相手.*不足/);
  for(const duplicate of [" A "," A_SHADOW-SHADOW ","form"]){
    assert.match(ui.roleRosterIssue([...six.slice(0,5),duplicate],"自分",catalog),/自分.*重複/);
  }
  assert.equal(ui.roleSpecies(" A_SHADOW-shadow "),"a_shadow");
  assert.equal(ui.roleRosterIssue(six,"相手",catalog),"");
});
test("lead only is counted exactly once even if also present in selected",()=>{
  for(const selected of [[],["a_shadow"]]){
    const observed=ui.roleObservations({lead:" A_SHADOW-shadow ",selected});
    assert.equal(observed.lead,"a_shadow");
    assert.deepEqual([...observed.selected],["a_shadow"]);
  }
});
test("controls cannot make a lineup comparable and disjoint candidates are explained",()=>{
  const base=row("W","L","W"),none=row("?","?","?");
  const control={...base,kind:"control"};
  assert.match(ui.roleComparisonNotice([base,none,control]),/共通完走なし.*方針のみ/);
  assert.equal(ui.roleComparisonNotice([base,row("W","?","?"),control]),"");
  assert.match(ui.roleAlternativeNotice([none]),/基準との共通完走なし/);
  assert.match(ui.roleAlternativeNotice([row("W","?","?"),row("?","L","?")]),/個別に比較.*順位は未評価/);
});
test("coverage names control cells and counts repeated cutoffs separately",()=>{
  const counts={completed:0,requested:162,cut:162};
  const text=ui.roleCoverage({primary_counts:counts,sensitivity_counts:counts,
    control_counts:{completed:0,requested:18},cells:324,duplicate_cells:162});
  assert.match(text,/方針のみ変更 0\/18枠/);
  assert.equal((text.match(/計算打切り 162枠/g)||[]).length,2);
  assert.match(text,/表示 324枠.*重複 162枠/);
});
