const crypto=require('crypto');
const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict'),vm=require('node:vm'),cp=require('node:child_process');
const root=path.resolve(__dirname,'..'),tool=path.join(root,'tools/battle_video_batch_bridge.cjs');
const {analyze,merge,realServices}=require(tool);
const ctx=vm.createContext({console,Math,JSON,Number,Array,Object,Set,Map,Error});
for(const n of ['pvpoke_battle_video_stream.js','pvpoke_battle_video_review_ui.js'])vm.runInContext(fs.readFileSync(path.join(root,n),'utf8'),ctx);
function parse(value,ref){ctx.value=value;ctx.ref=ref;return JSON.parse(JSON.stringify(vm.runInContext("readLocalBattleReviewImport(value,ref)",ctx)))}
const id={owner:'ownerA',record:'ownerA-m1',matchId:'fixture-one-match',sourceSha:'a'.repeat(64),asset:'b'.repeat(64),denom:90000};
function fixture(change={}){
 const frames=[];
 for(let i=0;i<80;i++){const t=i/2;let a=null,b=null,kind=null,scene=null;
  if(t<2||t>=39)scene='non_battle';
  if(t===2)kind='intro';if(t===3)kind='count_3';if(t===4)kind='count_2';if(t===5)kind='count_1';if(t===6)kind='go';
  if(t>=7&&t<14||t>=30&&t<36){a=1000-Math.round(t%10*50);b=1000-Math.round(t%9*40)}
  if(t===37||t===37.5)kind='loss';
  const r=[i,i*45000,i*500000,a,b,null,null,false,kind,scene];if(change[t])change[t](r);frames.push(r)
 }
 const contract={...id,sourceOriginPts:0,range:[0,3600000],expected:frames.map(r=>r.slice(0,2))};
 const cuts=[0,1260000,2520000,3600000],batches=[];
 for(let i=0;i<3;i++){const from=cuts[i],to=cuts[i+1],context=Math.max(0,from-90000);batches.push({identity:{...id},score:[from,to],context:[context,from],frames:frames.filter(r=>r[1]>=context&&r[1]<to).map(x=>x.slice())})}
 return{contract,batches,frames}
}
const services=realServices(root),f=fixture(),{contract,batches,frames}=f;
const merged=merge(batches,contract),a=analyze(batches,contract,services);
const single=analyze([{identity:id,score:contract.range,context:[0,0],frames}],contract,services);
let pass=0;function test(n,f){f();pass++;console.log('PASS',n)}
test('three batches complete scored and context ledger',()=>assert.deepEqual(merged,frames));
test('dense gate identical unsplit',()=>assert.deepEqual(a.gate,single.gate));
test('one 40s candidate long charge occlusion crosses batch boundaries',()=>{assert.equal(a.gate.phase_candidates.length,1);assert(a.safeReviewCandidate);assert.equal(a.manifest.exact_end,null);assert.equal(a.manifest.outcome,null)});
test('unconfirmed export rejects',()=>assert.throws(()=>a.saveRequest(null)));
const q=a.candidate,confirmation={approved:true,owner:id.owner,record:id.record,matchId:id.matchId,sourceSha:id.sourceSha,from_us:q.from_us,to_us:q.to_us,candidate_sha256:a.candidate_sha256};
const out=a.saveRequest(confirmation),baseline=single.saveRequest(confirmation);
test('manual confirmed review exactly unsplit existing v2',()=>{assert.deepEqual(out.review,baseline.review);assert.equal(out.review.schema,'battle_video_review_v2');assert.equal(out.review.events.length,0);assert.equal(out.review.engine,null);assert.equal(out.manifest.match_id,id.matchId)});
test('wrong owner/ref/source or clock confirmation rejected',()=>{for(const e of [{owner:'ownerB'},{record:'other'},{sourceSha:'c'.repeat(64)},{to_us:q.to_us+1},{candidate_sha256:'c'.repeat(64)}])assert.throws(()=>a.saveRequest({...confirmation,...e}))});
test('canonical observation change invalidates stale approval despite same bounds',()=>{const x=fixture({8:r=>r[5]=111});const c=analyze(x.batches,x.contract,services);assert.deepEqual(c.candidate,a.candidate);assert.notEqual(c.candidate_sha256,a.candidate_sha256);assert.throws(()=>c.saveRequest(confirmation))});
test('full ledger missing scored or context frame rejected',()=>{for(const i of [0,4]){const b=structuredClone(batches);b[1].frames.splice(i,1);assert.throws(()=>merge(b,contract))}});
test('wrong expected ledger ordering or duplicate rejected',()=>{let c=structuredClone(contract);c.expected[3]=c.expected[2];assert.throws(()=>merge(batches,c));});
test('duplicate overlap, missing batch, drift, wrong identity rejected',()=>{let b=structuredClone(batches);b[1].score[0]-=45000;assert.throws(()=>merge(b,contract));assert.throws(()=>merge(batches.slice(0,2),contract));b=structuredClone(batches);b[1].frames[0][3]=500;assert.throws(()=>merge(b,contract));b=structuredClone(batches);b[2].frames[2][2]++;assert.throws(()=>merge(b,contract));for(const e of [{sourceSha:'c'.repeat(64)},{matchId:'other'},{owner:'ownerB'}]){b=structuredClone(batches);Object.assign(b[1].identity,e);assert.throws(()=>merge(b,contract))}});
test('nonzero origin and unknown phase fail separably',()=>{assert.throws(()=>merge(batches,{...contract,sourceOriginPts:55}));let b=structuredClone(batches);b[0].frames[0][8]='untrusted text';assert.throws(()=>merge(b,contract))});
test('single result and source gap save/export rejected',()=>{for(const c of [{37.5:r=>r[8]=null},{20:r=>r[7]=true}]){const x=fixture(c);const z=analyze(x.batches,x.contract,services);assert(!z.safeReviewCandidate);assert.throws(()=>z.saveRequest(confirmation))}});
const wrap={schema:'battle_video_batch_import_v1',artifact_class:'approved_formal_observations',formal_receipt_sha256:'d'.repeat(64),record_ref:id.record,source_sha256:id.sourceSha,candidate_sha256:a.candidate_sha256,review:out.review};
test('existing raw v1/v2 import preserved, wrapper exact selected ref',()=>{const legacy={...out.review,schema:'battle_video_review_v1'};assert.deepEqual(parse(legacy,id.record),legacy);ctx.value=legacy;vm.runInContext('validateLocalBattleReview(readLocalBattleReviewImport(value,ref))',ctx);assert.deepEqual(parse(out.review,id.record),out.review);assert.deepEqual(parse(wrap,id.record),out.review)});
test('wrapper wrong ref/no selected ref/malformed rejects',()=>{assert.throws(()=>parse(wrap,'ownerA-m2'));assert.throws(()=>parse(wrap,null));for(const y of [{...wrap,extra:true},{...wrap,artifact_class:'development_preview'},{...wrap,artifact_class:'complete_local_preview_only'},{...wrap,development_output:{status:'complete'}},{...wrap,formal_receipt_sha256:'bad'},{...wrap,source_sha256:'bad'},{...wrap,candidate_sha256:'bad'},{...wrap,review:{...out.review,schema:'battle_video_review_v1'}}])assert.throws(()=>parse(y,id.record))});
const td=fs.mkdtempSync(path.join(os.tmpdir(),'r01-batch-cli-'));
try{
 const input=path.join(td,'input.json'),confirm=path.join(td,'confirm.json'),dest=path.join(td,'out');
 const receipt={approved:true,producer_stage:'approved_formal_observations',proof_ref:'synthetic-fixture-only',record_ref:id.record,source_sha256:id.sourceSha,asset:id.asset,batch_ledger_sha256:crypto.createHash('sha256').update(JSON.stringify([contract.expected,batches])).digest('hex')};
 const body={schema:'battle_video_batch_observations_v1',local_processing_permitted:true,contract,batches,formal_observation_receipt:receipt};
 const run=args=>cp.spawnSync(process.execPath,[tool,...args],{encoding:'utf8'});
 test('development preview and missing/changed formal receipt rejected before preview/export',()=>{for(const r of [null,{...receipt,producer_stage:'development_preview'},{...receipt,batch_ledger_sha256:'f'.repeat(64)}]){fs.writeFileSync(input,JSON.stringify({...body,formal_observation_receipt:r}));assert.notEqual(run(['preview',input]).status,0)}});
 test('exact existing development markers, runner and raw preview cannot enter new formal CLI',()=>{
  const devReceipt={...receipt,producer_stage:'complete_local_preview_only'};
  const cases=[
   {...body,formal_observation_receipt:devReceipt},
   {...body,formal_observation_receipt:{...receipt,producer_stage:'development_only_not_adopted'}},
   {...body,formal_observation_receipt:{...receipt,producer_stage:'conditional_only_not_adopted'}},
   {...body,'development-output.json':{status:'complete',final_name:'synthetic-preview',prediction_sha256:'a'.repeat(64),sidecar_sha256:'b'.repeat(64)}},
   {...body,'hp-display-calibration.json':{status:'development_only_not_adopted',action_count_calibration:{status:'conditional_only_not_adopted'}}},
   {schema:'offline-development-run-v1',mode:'synthetic_only',status:'complete_local_preview_only'},
   out.review
  ];
  for(const x of cases){fs.writeFileSync(input,JSON.stringify(x));assert.notEqual(run(['preview',input]).status,0);}
  // Legacy raw v2 has no origin marker; keep prior compatibility, do not claim provenance recognition.
  assert.deepEqual(parse(out.review,id.record),out.review);
 });
 fs.writeFileSync(input,JSON.stringify(body));
 const prev=run(['preview',input]);assert.equal(prev.status,0,prev.stderr);const j=JSON.parse(prev.stdout);
 test('actual CLI JSON preview, no write and no auto save',()=>{assert.equal(j.candidate_sha256,a.candidate_sha256);assert(!j.automatic_save);assert(!fs.existsSync(dest))});
 fs.writeFileSync(confirm,JSON.stringify({...confirmation,formal_receipt_sha256:j.formal_receipt_sha256,candidate_sha256:'c'.repeat(64)}));
 test('CLI stale approval fails before output dir',()=>{assert.notEqual(run(['export',input,confirm,dest]).status,0);assert(!fs.existsSync(dest))});
 fs.writeFileSync(confirm,JSON.stringify({...confirmation,formal_receipt_sha256:'f'.repeat(64)}));test('stale receipt confirmation rejected before export',()=>assert.notEqual(run(['export',input,confirm,dest]).status,0));
 fs.writeFileSync(confirm,JSON.stringify({...confirmation,formal_receipt_sha256:j.formal_receipt_sha256}));const ex=run(['export',input,confirm,dest]);assert.equal(ex.status,0,ex.stderr);
 const file=JSON.parse(fs.readFileSync(path.join(dest,'r01-batch-import.json'),'utf8'));
 test('actual CLI output fed to exact incoming wrapper validator',()=>{assert.deepEqual(parse(file,id.record),out.review);assert.equal(JSON.parse(ex.stdout).status,'review_json_prepared_not_saved');assert.notEqual(run(['export',input,confirm,dest]).status,0)});
 if(process.env.BATCH_TEST_OUTPUT){fs.writeFileSync(path.join(process.env.BATCH_TEST_OUTPUT,'r01-import-fixture.json'),JSON.stringify(file));fs.writeFileSync(path.join(process.env.BATCH_TEST_OUTPUT,'review-fixture.json'),JSON.stringify(parse(file,id.record)));fs.writeFileSync(path.join(process.env.BATCH_TEST_OUTPUT,'candidate-preview.json'),JSON.stringify(j))}
}finally{fs.rmSync(td,{recursive:true,force:true})}
console.log(JSON.stringify({passes:pass,logical_matches:1,scored_samples:80,context_excluded:4,source_pts_retained:true,actualVideoReads:0,productSave:false,actualDOM:false,modelAPI:0,unchangedLegacyInput:true}));
