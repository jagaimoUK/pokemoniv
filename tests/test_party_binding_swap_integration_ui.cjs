'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const test=require('node:test');
const source=fs.readFileSync('pvpoke_party_ui.py','utf8');
function excerpt(a,b){const i=source.indexOf(a),j=source.indexOf(b,i);assert.ok(i>=0&&j>i);return source.slice(i,j);}
const binding=excerpt('let partyOwnedDraft=null;','function partyOwnedChoiceValue(');
const detail=excerpt('function partySwapSummaryComplete(','function partySlotSwapPayload(');
function node(tag,text='',cls=''){
 return {tag,textContent:text||'',className:cls,attrs:{},dataset:{},children:[],
  classList:{add(){}},append(...rows){this.children.push(...rows)},replaceChildren(...rows){this.children=rows},
  setAttribute(k,v){this.attrs[k]=v},addEventListener(){},showModal(){this.open=true},close(){this.open=false}};
}
const walk=n=>[n,...n.children.flatMap(walk)];
function fixture(explicit){
 const registry=new Map(),messages=[];
 let current=Array.from({length:6},(_,i)=>({species:'pokemon-'+i,atk:1,def:2,hp:3}));
 const original=current.map(x=>({...x}));
 const before=original.map(x=>x.species);
 const replacement={species:'incoming',atk:3,def:2,hp:1};
 const old={instance_id:'verified-old',revision:1,current_cp:1499};
 const ctx=vm.createContext({
  node,Option:function(text,value){Object.assign(this,node('option',text),{value})},
  document:{body:{style:{}},querySelector(){return null}},$:id=>{if(!registry.has(id))registry.set(id,node('div'));return registry.get(id)},
  partyDisplay:x=>x,addLine:(n,t)=>n.append(node('p',t)),status:m=>messages.push(m),locks:()=>[],hasQualityLock:()=>false,
  getMon:()=>current.map(x=>({...x})),renderSwapPreservingLocks:r=>{current=r.map(x=>({...x}));},
  refreshManualSwapControls(){},inputRevision:10,latest:null,lastReportRevision:9,catalog:{}
 });
 vm.runInContext(binding+detail,ctx);
 ctx.old=old;ctx.explicit=explicit;
 vm.runInContext("partyOwnedDraft={ledger:5,stamp:partyOwnedStamp(),explicit,slots:[old,null,null,null,null,null]}",ctx);
 const valid={before:{complete:true,coverage:.5,severity0:.2},after:{complete:true,coverage:.6,severity0:.1},
  coverage_delta:.1,severity_delta:-.1,benefit_count:1,cost_count:0,before_heatmap:[],after_heatmap:[]};
 const dialog=ctx.openSwapComparisonDialog({replacement,comparison:{slot:0,old:before[0],new:'incoming',by_shield:{'2-2':valid}}},()=>true);
 const apply=walk(dialog).find(e=>e.tag==='button'&&e.textContent.includes('この交換をパーティに反映'));
 return {ctx,original,replacement,old,apply,current:()=>current,registry};
}
test('manual exchange invalidates explicit identity draft; no saved identity leaks into replacement',()=>{
 const f=fixture(true);
 assert.equal(f.ctx.partyOwnedPayload(f.current()).owned_bindings.slots[0],f.old);
 f.apply.onclick();
 assert.deepEqual(f.current().map(x=>x.species),['incoming',...f.original.slice(1).map(x=>x.species)]);
 assert.equal(f.ctx.inputRevision,11);
 assert.throws(()=>f.ctx.partyOwnedPayload(f.current()),/手持ちの紐付けを再確認/);
 assert.doesNotMatch(JSON.stringify(f.current()),/instance_id/);
});
test('manual exchange of loaded party omits stale identity payload, with explicit preservation notice',()=>{
 const f=fixture(false);f.apply.onclick();
 assert.equal(Object.keys(f.ctx.partyOwnedPayload(f.current())).length,0);
 assert.match(f.registry.get('partyOwnedBindingMessage').textContent,/以前の保護記録は解除しません/);
});
