'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

const source=fs.readFileSync('pvpoke_party_quality_ui.js','utf8');
function render(quality){
 const tables=[];
 function node(tag,textContent=null,className=null){
  return {tag,textContent,className,children:[],append(...items){this.children.push(...items);},
   querySelector(name){return this.children.find(c=>c.tag===name);},setAttribute(){},classList:{add(){}}};
 }
 const root=node('main');
 const ctx={node,addLine:(r,t)=>r.append(node('p',t)),partyReadableTable:(r,caption,cols,rows)=>{
  tables.push(JSON.stringify({caption,cols,rows}));r.append(node('table'));}};
 vm.createContext(ctx);vm.runInContext(source,ctx);
 ctx.renderPolicyComparison(root,quality);
 return {root,tables};
}
function fixture(){
 return {running:false,policy_comparison:{comparison:'fixed_native_scenarios_not_probability',
  policies:['standard','hold'],requested_pairs:3,completed_pairs:2,excluded_pairs:1,
  paired_outcomes:{first:['own','draw'],second:['opponent','own']},excluded_cases:{third:'uncomputed'}}};
}
test('two common cases yield comparable counts, not a win rate or rank change',()=>{
 const input=fixture(),before=JSON.stringify(input);
 const {root,tables}=render(input);
 assert.deepEqual(JSON.parse(tables[0]).rows,[['通常どおり','1','1','0'],['ゲージ温存','1','0','1']]);
 assert.match(root.children[0].children[1].textContent,/2 \/ 3 組/);
 assert.ok(root.children[0].children.some(x=>x.textContent==='ゲージ温存：最初にゲージ技を打てる場面で、1回だけ通常技に替えます。'));
 assert.match(root.children[0].children.at(-1).textContent,/実戦勝率や推薦順位には使いません/);
 assert.equal(JSON.stringify(input),before);
 assert.match(source,/renderPolicyComparison\(pane,q\);/);
});
test('zero paired results explain missing conditions and do not show zero wins',()=>{
 const input=fixture();Object.assign(input.policy_comparison,{completed_pairs:0,excluded_pairs:3,paired_outcomes:{}});
 const {root,tables}=render(input);
 assert.equal(tables.length,0);
 assert.match(root.children[0].children[2].textContent,/比較は表示しません/);
});
test('old, interim and inconsistent payloads do not contribute analysis',()=>{
 const input=fixture();
 assert.equal(render({}).root.children.length,0);
 assert.equal(render({...input,running:true}).root.children.length,0);
 input.policy_comparison.paired_outcomes.first=['loss','own'];
 assert.equal(render(input).root.children.length,0);
 input.policy_comparison.paired_outcomes.first=['draw','own'];
 input.policy_comparison.completed_pairs=3;
 assert.equal(render(input).root.children.length,0);
});
