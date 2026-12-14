const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const script = fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
const nodes = {};
function element(tag='div'){
 const e={tag,children:[],value:'',hidden:false,textContent:'',attributes:{},isConnected:true,
  append(n){this.children.push(n);},replaceChildren(){this.children=[];},
  setAttribute(k,v){this.attributes[k]=v;}};
 Object.defineProperty(e,'childElementCount',{get(){return this.children.length;}});
 Object.defineProperty(e,'id',{set(id){nodes[id]=e;}});
 return e;
}
const ctx={document:{getElementById(id){return nodes[id]??=element();},createElement:element,
  querySelector(){return true;}},navigator:{clipboard:{async writeText(value){ctx.clip=value;}}},
  URLSearchParams,location:{hash:''}};
vm.createContext(ctx);vm.runInContext(script,ctx);
const snapshot={saved_at:'2026-12-10T01:02Z',revision:2,species_id:'quagsire',
 needs_reevaluation:true,candidates:[{ivs:'0/11/12',role:'important',grade:'A',
   moves:['F','C1','C2'],evidence:['有利対面A'],nickname:'Quag0BC',goal:'育成する',
   instance_id:'private-id',search_string:'DO-NOT-COPY'}]};
const listRequests=[], readRequests=[];
ctx.testApi=async (name,payload)=>{
 assert.equal(name,'missing-analysis');
 if(payload.action==='selection_versions'){
  listRequests.push(payload);
  return payload.before ? {items:[{revision:1,saved_at:'2026-12-08'}],next_before:null}
   : {items:[{revision:2,saved_at:'2026-12-10'}],next_before:2};
 }
 assert.equal(payload.action,'selection_latest');
 readRequests.push(payload);
 return {snapshot};
};
const flat=e=>[e,...e.children.flatMap(flat)];
const find=(root,text)=>{const x=flat(root).find(n=>n.textContent===text);assert.ok(x,text);return x;};
(async()=>{
 const root=ctx.document.getElementById('savedSelectionPanel');root.hidden=true;
 vm.runInContext("catalog={quagsire:{name_ja:'ヌオー'},wooper:{name_ja:'ウパー'}};api=testApi;openSavedSelections()",ctx);
 assert.equal(nodes.savedSelectionOpen.attributes['aria-expanded'],'true');
 nodes.savedSelectionSpecies.value='quagsire';
 await find(root,'保存した版を一覧で見る').onclick();
 await find(root,'さらに古い版を表示').onclick();
 assert.deepEqual(listRequests.map(p=>p.before),[undefined,2]);
 assert.equal(find(root,'さらに古い版を表示').hidden,true);
 await find(root,'2026-12-10｜保存版 2').onclick();
 assert.equal(readRequests[0].revision,2);
 assert.equal(readRequests[0].species_id,'quagsire');
 await find(root,'この保存結果をメモとしてコピー').onclick();
 assert.match(ctx.clip,/記録用・GO操作には使えません/);
 assert.match(ctx.clip,/ヌオー.*保存版 2/);
 assert.match(ctx.clip,/旧版.*\n.*\n.*評価 A/);
 assert.equal([...ctx.clip.matchAll(/評価 A/g)].length,1);
 assert.equal([...ctx.clip.matchAll(/Quag0BC/g)].length,1);
 assert.match(ctx.clip,/有利対面A/);
 assert.doesNotMatch(ctx.clip,/private-id|DO-NOT-COPY/);
 nodes.savedSelectionSpecies.value='wooper';
 nodes.savedSelectionSpecies.onchange();
 assert.ok(!flat(root).some(n=>n.textContent==='2026-12-10｜保存版 2'));
 vm.runInContext('openSavedSelections()',ctx);
 assert.equal(root.hidden,true);
 assert.equal(nodes.savedSelectionOpen.attributes['aria-expanded'],'false');
 console.log('Saved versions, exact revision, pagination and safe memo-only copy: OK');
})().catch(error=>{console.error(error);process.exitCode=1;});
