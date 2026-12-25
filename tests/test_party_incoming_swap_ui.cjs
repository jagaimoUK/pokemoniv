'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const test=require('node:test');
const source=fs.readFileSync('pvpoke_party_ui.py','utf8');
const begin=source.indexOf('function partySwapSummaryComplete('),end=source.indexOf('function partySlotSwapPayload(',begin);
assert.ok(begin>=0&&end>begin);
function node(tag,text='',cls=''){
 return {tag,textContent:text||'',className:cls,attrs:{},dataset:{},children:[],
  classList:{add(){}},append(...rows){this.children.push(...rows)},replaceChildren(...rows){this.children=rows},
  setAttribute(k,v){this.attrs[k]=v},addEventListener(){},showModal(){this.open=true},close(){this.open=false}};
}
const walk=n=>[n,...n.children.flatMap(walk)];
const text=n=>walk(n).map(e=>e.textContent).join(' ');
function fixture(){
 const weakness=node('section'),messages=[];
 const ctx=vm.createContext({node,Option:function(text,value){Object.assign(this,node('option',text),{value})},
  document:{body:{style:{}},querySelector(){return null}},$:()=>weakness,
  partyDisplay:x=>x,addLine:(n,t)=>n.append(node('p',t)),status:m=>messages.push(m),
  locks:()=>[],hasQualityLock:()=>false, getMon:()=>{throw Error('unexpected apply')},catalog:{}});
 vm.runInContext(source.slice(begin,end),ctx);
 const summary=(before,after)=>({before:{complete:before,coverage:.6,severity0:.2,backup_coverage:.1},
  after:{complete:after,coverage:.8,severity0:.1,backup_coverage:.2},
  coverage_delta:.2,severity_delta:-.1,benefit_count:4,cost_count:2,before_heatmap:[],after_heatmap:[]});
 const comparison={slot:0,old:'a',new:'b',by_shield:{'2-2':summary(true,false),'0-2':summary(true,true),'0-0':summary(false,true)}};
 const res={comparison,comparison_scope:{ranking_meta_rows:35,specified_opponent_rows:6,distinct_target_rows:40,display_rows:20,display_cap:20,display_omitted_rows:20}};
 const dialog=ctx.openSwapComparisonDialog(res,()=>true);
 const find=f=>walk(dialog).find(f);
 return {dialog,find,ctx,messages};
}
test('incomplete 2-2 and nonstandard shields suppress aggregate deltas and manual apply',()=>{
 const {dialog,find,messages}=fixture();
 const metric=find(n=>n.className==='completion-card');
 const apply=()=>find(n=>n.tag==='button'&&/反映/.test(n.textContent));
 const own=find(n=>n.attrs['aria-label']==='自分のシールド');
 const enemy=find(n=>n.attrs['aria-label']==='相手のシールド');
 function uncomputed(){
  assert.match(text(metric),/全体の補完率・深刻度・改善／悪化件数は比較できません/);
  assert.doesNotMatch(text(metric),/補完率:|深刻度:|改善した相手:/);
  assert.equal(apply().disabled,true);
  apply().onclick();
  assert.match(messages.at(-1),/交換は反映していません/);
 }
 uncomputed();
 own.value='0';own.onchange();
 assert.match(text(metric),/補完率: 60.0% → 80.0%/);
 assert.match(text(metric),/改善した相手: 4件/);
 assert.equal(apply().disabled,false);
 enemy.value='0';enemy.onchange();uncomputed();
 assert.match(text(dialog),/重要度付きメタ 35 技構成/);
 assert.match(text(dialog),/指定相手6体は相性表のみ/);
 assert.match(text(dialog),/最大20件：20 \/ 40件（省略20件）/);
});
