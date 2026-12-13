const fs=require('fs'),vm=require('vm'),assert=require('assert'),{webcrypto:crypto}=require('node:crypto');
const script=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
const els={},calls=[],listeners={};function element(){return {value:'',hidden:false,children:[],append(x){this.children.push(x)},replaceChildren(){this.children=[]},scrollIntoView(){this.scrolled=true},focus(){this.focused=true}};}
const el=id=>els[id]??=element();el('workspace').hidden=true;
let authorized=false,importFail=false,imports=0,starts=0;
let plan,megaJobs=[];
const raw='# ヌオー\n0,11,12 CP717 | ウパー';
const stats={atk:100,def:100,hp:100};
const cpms=[Math.sqrt(717.1/(100*Math.sqrt(111*112)/10))];
const job={candidate:{species:'quagsire',fast:'MUD_SHOT',charged1:'AQUA_TAIL',charged2:'STONE_EDGE'},ivs:'0,11,12',candidate_count:1,name:'ヌオー',warnings:[],source_records:[{ivs:'0/11/12',cp:717,species:'wooper',search_string:'Wooper&0attack&3defense&3hp&cp717'}],source_sections:[1]};
const megaCatalog={
 clefable_mega:{name:'Mega Clefable',tags:['mega','supermega'],fastMoves:['FAIRY_WIND'],chargedMoves:['MOONBLAST','METEOR_MASH']},
 altaria_mega:{name:'Mega Altaria',tags:['mega'],fastMoves:['DRAGON_BREATH'],chargedMoves:['SKY_ATTACK','MOONBLAST']},
 manectric_mega:{name:'Mega Manectric',tags:['mega'],default_mega_level:4,fastMoves:['SNARL'],chargedMoves:['WILD_CHARGE','OVERHEAT']}
};
const context={URLSearchParams,Uint8Array,TextDecoder,TextEncoder,crypto,atob,location:{hash:'#ivdata='+Buffer.from(raw).toString('base64url'),pathname:'/app',search:''},history:{replaceState(){context.location.hash=''}},window:{addEventListener:(name,fn)=>listeners[name]=fn},document:{getElementById:el,createElement:element},sessionStorage:{getItem:()=>null,setItem(){},removeItem(){}},localStorage:{getItem:()=>null,setItem(){}},fetch:async(path,opts)=>{
 calls.push(path);const data=JSON.parse(opts.body);
 if(!authorized)return {status:401};
 if(path.endsWith('/catalog'))return {ok:true,json:async()=>({ready:true,server_selection_batches:true,cpms,species:{wooper:{name:'Wooper',baseStats:stats},quagsire:{name:'Quagsire',name_ja:'ヌオー',nickname_code:'Quag',baseStats:stats,fastMoves:['MUD_SHOT'],chargedMoves:['AQUA_TAIL','STONE_EDGE']},...megaCatalog},app_presets:[job.candidate]})};
 if(path.endsWith('/meta-presets'))return {ok:true,json:async()=>({items:[{id:'legacy',name:'標準',rows:10,default:true,sha256:'a'.repeat(64)}],default_id:'legacy'})};
 if(path.endsWith('/import')){imports++;assert.equal(data.text,el('importText').value);
  assert.equal(data.registered_movesets.quagsire.length,1,'Only enabled browser configurations are sent');
  assert.equal(data.registered_movesets.quagsire[0].charged2,'STONE_EDGE');
  if(importFail)return {status:400,ok:false,json:async()=>({error:'取り込み失敗'})};return {ok:true,json:async()=>({jobs:[job,...megaJobs]})};}
 if(path.endsWith('/batch-latest'))return {ok:true,json:async()=>({batch_id:null,state:null})};
 if(path.endsWith('/batch-start')){
  starts++;
  assert.equal(data.jobs[0].batch_mode,'detailed','Per-species Web setting takes precedence');
  assert.equal(data.meta_sha256,'a'.repeat(64));
  assert.equal(data.jobs[0].source_records[0].cp,717);
  plan=data;
  return {ok:true,json:async()=>({batch_id:'batch-'+starts})};
 }
 if(path.endsWith('/batch-status'))return {ok:true,json:async()=>({
  batch_id:'batch-'+starts,state:'done',index:0,total:plan.jobs.length,plan_version:0,plan})};
 throw Error('Unexpected automatic action '+path);
}};
vm.createContext(context);vm.runInContext(script,context);
context.job=job;
vm.runInContext("savedMovesets={quagsire:[{...job.candidate,enabled:true},{...job.candidate,enabled:false}]};selectionModes={quagsire:'detailed'}",context);
(async()=>{
 await new Promise(r=>setImmediate(r));
 assert.equal(imports,0,'Do not import before authentication');assert.equal(el('importText').value,raw);
 assert.equal(context.location.hash,'','Remove fragment promptly');
 authorized=true;await context.connect(true);
 assert.equal(imports,1,'Import once after catalog and meta load');
 assert.equal(el('ivs').value,'0,11,12');
 assert.equal(vm.runInContext('importedSingle.source_records[0].cp',context),717);
 assert.equal(starts,1,'Authenticated handoff starts exactly one server batch');
 assert(!calls.some(p=>p.endsWith('/run')),'The browser never starts individual jobs');
 await context.autoImportReader();assert.equal(imports,1);
 vm.runInContext('active=true',context);el('importText').value='current draft';
 context.location.hash='#ivdata='+Buffer.from(raw+'\n1,2,3').toString('base64url');listeners.hashchange();
 assert.equal(el('importText').value,'current draft','An active calculation keeps its current input');
 assert.equal(imports,1);context.setBusy(false);await new Promise(r=>setImmediate(r));
 assert.equal(imports,2,'Deferred handoff imports after active work finishes');
 assert.equal(starts,2);
 importFail=true;context.location.hash='#ivdata='+Buffer.from(raw).toString('base64url');listeners.hashchange();await new Promise(r=>setImmediate(r));
 assert(el('message').textContent.includes('取り込み失敗'));assert.equal(el('importText').value,raw);assert.equal(el('ivs').value,'0,11,12','A failed import preserves the previous imported IVs');
 assert.equal(starts,2,'Failed import does not start calculation');
 importFail=false;
 await Promise.all([el('importInput').onclick(),el('importInput').onclick()]);
 assert.equal(starts,3,'Two manual import clicks cannot create two server batches');
 megaJobs=Object.entries(megaCatalog).map(([species,p])=>({
  ...job,name:p.name,reader_mega:true,
  candidate:{species,fast:p.fastMoves[0],charged1:p.chargedMoves[0],charged2:p.chargedMoves[1]}
 }));
 await el('importInput').onclick();
 assert.equal(starts,4);
 assert.deepEqual(plan.jobs.map(j=>j.candidate.mega_level),[undefined,4,3,4]);
 assert.equal(plan.jobs[1].rules.cup_id,'great_mega');
 const clefable=megaJobs[0].candidate;
 context.clefable=clefable;
 vm.runInContext("savedMovesets.clefable_mega=[{...clefable,mega_level:2,enabled:true}]",context);
 el('autoMoves').checked=true;el('moveThreshold').value='0';el('moveStrategy').value='smart';
 await el('importInput').onclick();
 assert.equal(starts,5);
 assert.equal(plan.jobs.find(j=>j.candidate.species==='clefable_mega').candidate.mega_level,2);
 const first=await vm.runInContext("readerAutomation={nonce:'a'.repeat(64),digest:'c'.repeat(64)};readerAutomationRequestId()",context);
 const same=await vm.runInContext("readerAutomationRequestId()",context);
 const newSession=await vm.runInContext("readerAutomation.nonce='b'.repeat(64);readerAutomationRequestId()",context);
 assert.equal(first,same,'A resend of the same request can resume the existing work');
 assert.notEqual(first,newSession,'A new scan with identical IVs may calculate with new settings');
 console.log('Authenticated reader and manual imports start one server batch with frozen settings: OK');
})();
