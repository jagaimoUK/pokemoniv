'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const src=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
const render=src.slice(src.indexOf('function renderSaveSelection('),src.indexOf('function rankingScoreBand('));
function element(tag,text='',parent){
 const e={tag,textContent:text,children:[],value:'',hidden:false,isConnected:true,append(n){this.children.push(n)},
  replaceChildren(){this.children=[]},setAttribute(){}};
 if(parent) parent.append(e);
 return e;
}
const walk=e=>[e,...e.children.flatMap(walk)];
const find=(e,f)=>walk(e).find(f);
function fixture(){
 const root=element('main'), calls=[],messages=[],pending=[];
 let revision=0;
 const ctx={node:element,root,savedSelectionsEnabled:()=>true,isOrdinarySelectionForm:()=>true,
  summaryEvidence:()=>[],nicknameGrade:()=>null,nicknameFor:()=>null,savedBuildText:()=>'',nicknameSettings:{},
  activeSelectionContext:null,crypto:{getRandomValues:a=>a},message:s=>messages.push(s),
  api:async(path,body)=>{calls.push([path,body]);if(body.action==='selection_save')return{revision:++revision};
    return new Promise(resolve=>pending.push(resolve));}};
 vm.createContext(ctx);vm.runInContext(render,ctx);
 ctx.renderSaveSelection({candidate:{species:'quagsire',fast:'F',charged1:'A',charged2:'B'},complete:true,
  selection:{recommendations:[{ivs:'0/15/15'}]}},root);
 return{root,ctx,calls,messages,pending,save:find(root,e=>e.textContent==='最新結果として保存'),id:find(root,e=>e.tag==='input')};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
 const f=fixture();
 assert.equal(f.calls.length,0);
 await f.save.onclick();assert.deepEqual(f.calls.map(x=>x[1].action),['selection_save']);
 f.id.value='owner-record';await f.save.onclick();
 assert.equal(f.calls.at(-1)[1].revision,2);
 assert.equal(f.calls.at(-1)[1].species_id,'quagsire');
 assert.deepEqual(Object.keys(f.calls.at(-1)[1]).sort(),['action','revision','species_id']);
 assert.match(f.messages.at(-1),/保存版 2/);
 f.id.value='different-owner-record';await f.save.onclick();
 f.pending[0]({status:'overlap_only',revision:2,affected_count:7,confirmed_candidates:8});await flush();
 assert.equal(find(f.root,e=>e.href==='/app/party'),undefined);
 f.pending[1]({status:'overlap_only',revision:3,affected_count:1,confirmed_candidates:2});await flush();
 assert.ok(find(f.root,e=>e.href==='/app/party'));
 assert.ok(find(f.root,e=>e.textContent.includes('改善・採用は未確定')));
 const hint=find(f.root,e=>e.tag==='p'&&e.children.some(x=>x.href==='/app/party'));
 f.id.value='unsaved';f.id.oninput?.();
 assert.equal(hint.hidden,true,'unsaved edits hide an already rendered hint');
 await f.save.onclick();
 f.id.value='another-unsaved';f.id.oninput?.();
 f.id.value='unsaved';f.id.oninput?.();
 f.pending[2]({status:'overlap_only',revision:4,affected_count:9,confirmed_candidates:9});await flush();
 assert.equal(hint.hidden,true,'an old reply cannot reappear after edit and revert');
 assert.equal(f.id.value,'unsaved');
 assert.equal(f.calls.filter(x=>x[1].action==='selection_save').length,4);
 f.id.value='fresh-confirmed';f.id.oninput?.();await f.save.onclick();
 assert.equal(f.calls.at(-1)[1].revision,5);
 f.pending[3]({status:'overlap_only',revision:5,affected_count:3,confirmed_candidates:2});await flush();
 assert.equal(hint.hidden,false);assert.equal(f.id.value,'fresh-confirmed');
 console.log('Party hint waits for saved revision, no IDs are dispatched to the hint, and older replies cannot reappear.');
})().catch(e=>{console.error(e);process.exitCode=1;});
