'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {buildTournamentExport,formatTournamentExport,parseTournamentHistory,SCHEMA}=require('../pvpoke_tournament_export.js');
const species=['quagsire','azumarill','clodsire','fearow','skarmory','wigglytuff','primeape','dewgong','sableye'];
const catalog=Object.fromEntries(species.map(s=>[s,{chargedMoves:['DRILL_PECK','DRILL_RUN']}]));
const own=species.slice(0,6).map(species=>({species,private_id:'secret-registered-id',fast:'PRIVATE_MOVE'}));
const opponent=species.slice(3).map(species=>({species,raw_name:'hidden opponent name'}));
const base={own,opponent,rules:{ruleset:'cp1500-lv50'},metaId:'custom:private-preset-id',
 history:'7,2,skarmory,fearow,wigglytuff\n7,1,fearow,skarmory,wigglytuff\n7,3,?,fearow,?\n?, ?,fearow,primeape,?',
 historyPermitted:true,owner:'secret-owner',url:'https://secret.example'};
function report(extra={}){return buildTournamentExport({...base,...extra},catalog);}
function staticReview(){
 const labels={lead:'fearow',comp:'skarmory',back:'wigglytuff',real1:'quagsire',real2:'azumarill',real3:'clodsire',
  private_token:'secret-state'};
 const pattern={selection:['lead','comp','back'],own_relative_floor:0.0,own_lead_rating_2_2:0};
 return {labels,request_id:'do-not-copy',review:{
  kind:'static_relative_comparison',backline_order_scored:false,
  selected:{selection:['real1','real2','real3'],complete:true,relative_floor:0},
  alternatives:[{selection:['real2','real1','real3'],complete:false,relative_floor:0.9}],
  opponent_patterns:[pattern,{...pattern,selection:['lead','back','comp']},
   {...pattern,selection:['comp','back','lead'],own_relative_floor:null,own_lead_rating_2_2:null}]}};
}
function dynamicReview(){
 return {comparison:'same_prefix_one_opponent_move',mode:'second-opponent-charge-once-v1',contrast:'selected',
  ruleset_id:'cp1500-lv50-v1',condition_key:'private-condition-key',status:'verified_comparison',seed:123,
  fork:{turn:35,decisions_before:38,active_opponent:'fearow',before:{species:'quagsire',hp:72,energy:91}},
  original:{resolved_move:'DRILL_PECK',own_after:{species:'quagsire',hp:20},outcome:'self_ko_win'},
  variant:{resolved_move:'DRILL_RUN',own_after:{species:'quagsire',hp:0},outcome:'opponent_ko_win'}};
}
test('counts use each denominator, preserve unknowns/zeros and never infer bench order',()=>{
 const r=report(),o=r.observations;
 assert.equal(r.schema,SCHEMA);
 assert.deepEqual(o.sample,{matches:4,lead_known:3,trio_known:2,lead_unknown:1,trio_unknown:2});
 assert.deepEqual(o.matches[0],{id:'M001',series:'S01',game:2,lead:'skarmory',bench:['fearow','wigglytuff']});
 assert.deepEqual(o.matches[2].bench,['fearow',null]);
 assert.equal(o.matches[3].series,null);
 const f=o.frequencies.find(f=>f.species==='fearow');
 assert.deepEqual(f,{species:'fearow',lead:{observed:2,known:3},selected:{observed:2,known:2},seen_in_partial:2});
 assert.deepEqual(o.co_picks.find(x=>x.species.join('/')==='fearow/primeape'),
    {species:['fearow','primeape'],observed:0,known:2,seen_in_partial:1});
 assert.deepEqual(o.bo3_changes,[{previous:'M002',current:'M001',lead_changed:true,trio_changed:false},
  {previous:'M001',current:'M003',lead_changed:null,trio_changed:null}]);
 assert.equal(r.scope.meta.public_preset,null);assert.equal(r.analysis.static,null);
 assert.deepEqual(report({metaId:'pvpoke:championshipseries'}).scope.meta,
  {kind:'public_preset',public_preset:'pvpoke:championshipseries'});
});
test('input must be consented, canonical, bounded and have unambiguous series slots',()=>{
 assert.throws(()=>report({historyPermitted:false}),/許諾/);
 for(const history of ['?,1,fearow,?,?','1,1,fearow,?,?\n1,1,skarmory,?,?',
  '1,1,fearow,fearow,?','1,1,=CMD(),?,?','61,4,fearow,?,?','1,1,=https://bad.example,?,?',
  '1,1,fearow,?,secret-opponent-name','1,1,?,,?','1,1,fearow,?,?,extra']){
  assert.throws(()=>report({history}),/確認してください/);
 }
 assert.throws(()=>report({history:Array(65).fill('?,?,?,? ,?').join('\n')}),/64試合/);
 assert.equal(parseTournamentHistory('1,1,オニドリル,?,?',catalog,x=>x==='オニドリル'?'fearow':x)[0].lead,'fearow');
 assert.equal(report({history:'',historyPermitted:false}).observations.sample.matches,0);
});
test('existing static evidence stays separate, includes numeric zero and fails closed on conflicting return',()=>{
 const ss=staticReview();
 const r=report({staticReview:ss});
 assert.equal(r.analysis.static.id,'C001');
 assert.equal(r.analysis.static.selected.relative_floor,0);
 assert.equal(r.analysis.static.alternatives[0].relative_floor,null);
 assert.equal(r.analysis.static.opponent_patterns.length,2);
 assert.equal(r.analysis.static.opponent_patterns[0].lead_rating_2_2,0);
 assert.equal(r.analysis.static.opponent_patterns[1].lead_rating_2_2,null);
 ss.review.opponent_patterns[1].own_relative_floor=0.5;
 assert.equal(report({staticReview:ss}).analysis.static,null);
 assert.equal(report({staticReview:staticReview(),opponent:opponent.slice(1)}).analysis.static,null);
});
test('dynamic pair exports only published move and own public result, never a false defeat',()=>{
 const native=dynamicReview();
 const result=report({dynamicReview:native});
 assert.equal(result.analysis.dynamic.variant.own_hp_after,0);
 const string=JSON.stringify(result);for(const s of ['secret-owner','hidden opponent name','secret-registered-id',
  'https://secret.example','private-condition-key','seed','energy','PRIVATE_MOVE','private-preset-id'])assert(!string.includes(s));
 assert.deepEqual(report({dynamicReview:{...native,status:'uncomputed',reason:'native_timeout'}}).analysis.dynamic,
  {id:'C002',method:'one_opponent_charge_same_prefix',status:'uncomputed',reason:'native_timeout'});
 assert.equal(report({dynamicReview:{...native,contrast:'built_in'}}).analysis.dynamic,null);
 const bad={...native,variant:{...native.variant,own_after:{...native.variant.own_after,species:'dewgong'}}};
 assert.equal(report({dynamicReview:bad}).analysis.dynamic,null);
});
test('one deterministic bundle exposes JSON, CSV and prompt with reporting counts and no freeform raw input',()=>{
 const first=report({staticReview:staticReview(),dynamicReview:dynamicReview()}), f=formatTournamentExport(first);
 assert.deepEqual(JSON.parse(f.json),first);assert(f.combined.includes('[CSV]')&&f.combined.includes('[JSON]'));
 assert(f.prompt.includes('反例')&&f.prompt.includes('分母'));
 assert(f.csv.includes('"calculation","C001","fearow/skarmory/wigglytuff","lead_rating_2_2","0",,"computed"'));
 assert(f.csv.includes('"calculation","C001","skarmory/fearow/wigglytuff","lead_rating_2_2",,,"uncomputed"'));
 assert(f.csv.includes('"bo3","M003","M001","trio_changed",,,"unknown"'));
 assert(!f.combined.includes('secret'));
 assert.deepEqual(formatTournamentExport(report({staticReview:staticReview(),dynamicReview:dynamicReview()})),f);
});
test('registered v2 input exports legal moves and outcomes, not local identifiers',()=>{
 const cards=opponent.map((p,i)=>i===0?{...p,charged1:'DRILL_PECK',local_roster_id:'do-not-send'}:p);
 const r=report({opponent:cards,outcomes:['loss','win',null,'draw'],privateAlias:'private-person'});
 assert.equal(r.schema,'pokemoniv-tournament-analysis-v2');
 assert.deepEqual(r.opponent_moves[0],{fast:null,charged1:'DRILL_PECK',charged2:null});
 assert.deepEqual(r.observations.matches.map(x=>x.outcome),['loss','win',null,'draw']);
 const f=formatTournamentExport(r);
 assert(f.csv.includes('outcome_own_view')&&f.csv.includes('slot_1_charged1'));
 assert(!f.combined.includes('do-not-send')&&!f.combined.includes('private-person'));
 assert.throws(()=>report({opponent:cards,outcomes:['loss']}),/勝敗/);
 assert.throws(()=>report({opponent:[{...cards[0],charged1:'PROHIBITED'},...cards.slice(1)],
   outcomes:['loss','win',null,'draw']}),/技を確認/);
 assert.equal(report().schema,SCHEMA);
});
