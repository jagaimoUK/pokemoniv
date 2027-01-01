// Pure isolated bridge. No real owner/session, network, storage or automatic cut.
const crypto=require('crypto');
const hash=x=>crypto.createHash('sha256').update(JSON.stringify(x)).digest('hex');
const same=require('node:util').isDeepStrictEqual;
class BridgeError extends Error{}
const need=(x,msg)=>{if(!x)throw new BridgeError(msg)};
function merge(batches,contract){
 const {owner,record,matchId,sourceSha,asset,denom,range,expected,sourceOriginPts}=contract;
 need(sourceOriginPts===0,'nonzero source origin requires explicit clock adapter');
 need(typeof owner==='string'&&typeof record==='string'&&typeof matchId==='string'&&/^[a-f0-9]{64}$/.test(sourceSha)&&/^[a-f0-9]{64}$/.test(asset)&&Number.isSafeInteger(denom)&&denom>0&&Array.isArray(expected)&&expected.length>0,'contract');
 need(Array.isArray(range)&&range.length===2&&range.every(Number.isSafeInteger)&&range[0]>=0&&range[1]>range[0]&&Array.isArray(batches)&&batches.length>0&&batches.length<=1024&&expected.length<=250000,'range');
 let prior=[-1,range[0]-1];for(const e of expected){need(Array.isArray(e)&&e.length===2&&e.every(Number.isSafeInteger)&&e[0]>prior[0]&&e[1]>prior[1]&&e[1]>=range[0]&&e[1]<range[1],'expected ledger');prior=e;}
 const canonical=[];const scored=new Map();let cursor=range[0];
 for(const b of batches){
  need(same(b.identity,{owner,record,matchId,sourceSha,asset,denom}),'batch identity');
  const [from,to]=b.score;need(from===cursor&&to>from&&to<=range[1],'score half-open coverage');
  need(b.context[0]>=range[0]&&b.context[0]<=from&&b.context[1]===from,'context window');
  const received=new Set();let prev=-1;
  for(const r of b.frames){
   need(Array.isArray(r)&&r.length===10,'frame schema');
   const [index,pts,us,h1,h2,g1,g2,broken,kind,scene]=r;
   need([index,pts,us].every(Number.isSafeInteger)&&index>=0&&pts>prev&&Math.abs(pts/denom*1e6-us)<=.5001&&[h1,h2,g1,g2].every(v=>v===null||(Number.isInteger(v)&&v>=0&&v<=1000))&&typeof broken==='boolean'&&[null,'intro','count_3','count_2','count_1','go','loss','win','timeout'].includes(kind)&&[null,'non_battle'].includes(scene),'frame clock/shape');
   prev=pts;need(!received.has(pts)&&pts>=b.context[0]&&pts<to,'duplicate/outside batch');
   received.add(pts);
   if(pts<from){need(scored.has(pts)&&same(scored.get(pts),r),'context drift');continue}
   need(!scored.has(pts),'duplicate scored frame');scored.set(pts,r);canonical.push(r);
  }
  const wantContext=expected.filter(x=>x[1]>=b.context[0]&&x[1]<from);
  const haveContext=b.frames.filter(r=>r[1]<from).map(r=>r.slice(0,2));need(same(wantContext,haveContext),'context sample missing/extra');
  const want=expected.filter(x=>x[1]>=from&&x[1]<to);
  const have=b.frames.filter(r=>r[1]>=from).map(r=>r.slice(0,2));
  need(same(want,have),'scored sample missing/extra');
  cursor=to;
 }
 need(cursor===range[1]&&same(canonical.map(r=>r.slice(0,2)),expected),'full ledger coverage');
 return canonical;
}
function analyze(batches,contract,{fuse,makeReview}){
 const rows=merge(batches,contract),start=Math.round(contract.range[0]/contract.denom*1e6),end=Math.round(contract.range[1]/contract.denom*1e6);
 const samples=rows.map(r=>[r[2],r[3],r[4],r[7]]),annotations=rows.filter(r=>r[8]||r[9]).map(r=>({us:r[2],kind:r[8],scene:r[9]}));
 const f=fuse(samples,start,end,{annotations});
 const candidates=f.phase_candidates.filter(x=>x.review_proposal);
 const c=candidates.length===1?candidates[0]:null;
 const manifest={source_sha256:contract.sourceSha,asset:contract.asset,owner:contract.owner,record:contract.record,match_id:contract.matchId,range_pts:contract.range,denom:contract.denom,scored_samples:rows.length,canonical_sha:hash(rows),automatic_confirmed_matches:0,exact_end:null,outcome:null};
 const safe=c&&c.boundary_status==='bracketed_candidate_requires_review'&&!c.source_gap&&!c.review_proposal.left_truncated&&!c.review_proposal.right_truncated;
 const candidateSha=hash([manifest,c?.review_proposal??null]);
 return {manifest,candidate_sha256:candidateSha,candidate:c?.review_proposal??null,safeReviewCandidate:!!safe,gate:f,saveRequest(confirmation){
  need(safe,'unknown boundary; save rejected');
  const q=c.review_proposal,expected={approved:true,owner:contract.owner,record:contract.record,matchId:contract.matchId,sourceSha:contract.sourceSha,from_us:q.from_us,to_us:q.to_us,candidate_sha256:candidateSha};
  need(same(confirmation,expected),'exact explicit boundary confirmation required');
  const measured={asset:contract.asset,denom:contract.denom,end,frames:rows.map(r=>[r[2],r[3],r[4],r[7],r[0],r[1],r[5],r[6]])};
  const review=makeReview(measured,q.from_us,q.to_us);
  return {manifest:{...manifest,reviewed_boundary_us:[q.from_us,q.to_us],confirmation:'explicit_manual_candidate_confirmation'},review};
 }};
}
// CLI exports an existing R01 JSON file, never writes the application database.
function realServices(repoRoot){
 const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
 const {fuse}=require('./battle_video_boundary_anchors.cjs');
 const ctx=vm.createContext({console,Math,JSON,Number,Array,Object,Set,Map,Error});
 for(const name of ['pvpoke_battle_video_stream.js','pvpoke_battle_video_review_ui.js','pvpoke_battle_video_stream_ui.js'])
   vm.runInContext(fs.readFileSync(path.join(repoRoot,name),'utf8'),ctx,{filename:name});
 return {fuse,makeReview(measured,a,b){ctx.measured=measured;ctx.a=a;ctx.b=b;return JSON.parse(JSON.stringify(vm.runInContext("videoStreamReview(measured,a,b,0,'manual',true)",ctx)));}};
}
function readBounded(filename,cap){
 const fs=require('node:fs');const st=fs.lstatSync(filename);need(st.isFile()&&!st.isSymbolicLink()&&st.size<=cap,'invalid or oversized JSON input');
 return JSON.parse(fs.readFileSync(filename,'utf8'));
}
// This adapter receipt is not an existing recording_status field or a signature.
 // It is supplied only by a trusted upstream formal-observation producer.
function checkFormalReceipt(input){
 const r=input.formal_observation_receipt,c=input.contract;
 need(r&&c&&same(Object.keys(r).sort(),['approved','asset','batch_ledger_sha256','producer_stage','proof_ref','record_ref','source_sha256'].sort())&&r.approved===true&&
  r.producer_stage==='approved_formal_observations'&&typeof r.proof_ref==='string'&&r.proof_ref.length>0&&r.proof_ref.length<=512&&
  r.record_ref===c.record&&r.source_sha256===c.sourceSha&&r.asset===c.asset&&
  r.batch_ledger_sha256===hash([c.expected,input.batches]),'formal observation receipt required; development preview is not importable');
 return hash(r);
}
function runCLI(argv){
 const fs=require('node:fs'),path=require('node:path');
 need((argv.length===2&&argv[0]==='preview')||(argv.length===4&&argv[0]==='export'),'usage: preview INPUT or export INPUT CONFIRM OUTDIR');
 const input=readBounded(argv[1],32*1024*1024);
 need(input&&Object.keys(input).sort().join()==='batches,contract,formal_observation_receipt,local_processing_permitted,schema'&&input.schema==='battle_video_batch_observations_v1'&&input.local_processing_permitted===true,'explicit formal local input contract required; no development bundle or preview');
 const receiptSha=checkFormalReceipt(input);
 const result=analyze(input.batches,input.contract,realServices(path.resolve(__dirname,'..')));
 if(argv[0]==='preview'){console.log(JSON.stringify({manifest:result.manifest,candidate:result.candidate,candidate_sha256:result.candidate_sha256,safe_review_candidate:result.safeReviewCandidate,producer_stage:'formal_preview_not_saved',formal_receipt_sha256:receiptSha,automatic_save:false}));return;}
 const confirm=readBounded(argv[2],65536);
 need(confirm.formal_receipt_sha256===receiptSha,'stale formal observation receipt');
 const {formal_receipt_sha256,...boundaryConfirmation}=confirm;
 const output=result.saveRequest(boundaryConfirmation);
 // New directory only, no overwrite. Sidecar is NOT passed to R01 JSON input.
 const dir=path.resolve(argv[3]);fs.mkdirSync(dir,{recursive:false,mode:0o700});
 const made=[];
 try {
  for(const [name,value] of [['review.json',output.review],['r01-batch-import.json',{schema:'battle_video_batch_import_v1',artifact_class:'approved_formal_observations',formal_receipt_sha256:receiptSha,record_ref:output.manifest.record,source_sha256:output.manifest.source_sha256,candidate_sha256:result.candidate_sha256,review:output.review}],['manifest.local.json',output.manifest]]){
   const p=path.join(dir,name);const fd=fs.openSync(p,'wx',0o600);made.push(p);
   try{fs.writeFileSync(fd,JSON.stringify(value));}finally{fs.closeSync(fd);}
  }
 }catch(e){for(const p of made)fs.unlinkSync(p);fs.rmdirSync(dir);throw e;}
 console.log(JSON.stringify({status:'review_json_prepared_not_saved',review:'review.json',r01_import:'r01-batch-import.json',manifest:'manifest.local.json'}));
}
if(require.main===module){try{runCLI(process.argv.slice(2));}catch(e){console.error('bounded batch bridge rejected input'+(e instanceof BridgeError?': '+e.message:''));process.exitCode=1;}}
module.exports={merge,analyze,realServices,checkFormalReceipt};
