const fs=require('fs'),vm=require('vm'),assert=require('assert');
const script=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
const els={},storage=new Map(),calls=[];
const element=()=>({value:'',children:[],hidden:false,disabled:false,textContent:'',append(x){this.children.push(x)},replaceChildren(){this.children=[]},setAttribute(){},scrollIntoView(){},focus(){}});
const ctx={document:{getElementById:id=>els[id]??=element(),createElement:element},URLSearchParams,location:{hash:''},sessionStorage:{getItem:k=>storage.get(k),setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},setTimeout:fn=>fn(),fetch:async()=>({status:401})};
vm.createContext(ctx);vm.runInContext(script,ctx);
(async()=>{
 let runTries=0,resultTries=0;
 ctx.fetch=async(path,opts)=>{const data=JSON.parse(opts.body);calls.push({path,data});
  if(path.endsWith('/run')){if(++runTries===1)throw TypeError('Failed to fetch');return {ok:true,json:async()=>({state:'running',run_ref:'same-job'})};}
  if(path.endsWith('/result')){if(++resultTries===1)return {status:502,ok:false,json:async()=>({error:'gateway'})};return {ok:true,json:async()=>({state:'done',complete:true,run_ref:'same-job'})};}
  return {status:401};
 };
 const first=await ctx.api('run',{candidate:{species:'nidoran_female'},ivs:'0,15,15'});
 assert.equal(first.run_ref,'same-job');assert.equal(calls[0].data.request_id,calls[1].data.request_id);
 const result=await ctx.api('result',{run_ref:'same-job',wait_seconds:2});assert(result.complete);assert.equal(resultTries,2);
 let saves=0;ctx.fetch=async()=>{saves++;throw TypeError('Failed to fetch')};
 await assert.rejects(ctx.api('meta-preset-save',{action:'update'}),/Failed to fetch/);assert.equal(saves,1,'mutations must not be blindly replayed');
 let unauthorized=0;ctx.fetch=async()=>{unauthorized++;return {status:401}};
 await assert.rejects(ctx.api('result',{run_ref:'same-job'}),/有効期限/);assert.equal(unauthorized,1);
 assert.equal(ctx.normalizedRegionalSearch('Nidoran♀&0attack&cp100'),'Nidoran&female&0attack&cp100');
 ctx.fetch=async()=>{throw TypeError('Failed to fetch')};
 vm.runInContext("batchState={jobs:[{name:'Nidoran',candidate:{species:'nidoran_female',fast:'FAST',charged1:'A',charged2:'B'},ivs:'0,15,15'}],index:0,results:[],report_format:'app',policy:{},batch_mode:'simple'}",ctx);
 await assert.rejects(ctx.executeBatch(),/Failed to fetch/);
 ctx.handleCalculationError(Error('Failed to fetch'));
 assert(vm.runInContext('!!batchState.start_request_id',ctx),'lost start replies retain the request identity for Resume');
 assert(storage.has('pvpoke-app-batch'));
 // Real localhost transport: accept start, persist its request identity, then
 // close the socket before sending any response. Temporary work never runs twice.
 const http=require('node:http');
 const jobs=new Map(), received=[];
 let lostStatus=false, launches=0;
 const token='fixture-account-not-for-diagnostics';
 const endpoint=http.createServer(async(req,res)=>{
  let text='';
  for await(const chunk of req)text+=chunk;
  const body=JSON.parse(text), account=req.headers.authorization;
  received.push({path:req.url,body,account});
  if(req.url==='/app-api/batch-start'){
   const key=account+'|'+body.request_id;
   if(!jobs.has(key)){
    jobs.set(key,{batch_id:'same-fixture-job',state:'done'});
    launches++;
    req.socket.destroy();return;
   }
   res.end(JSON.stringify(jobs.get(key)));return;
  }
  if(!lostStatus){lostStatus=true;req.socket.destroy();return;}
  res.end(JSON.stringify({batch_id:body.batch_id,state:'done'}));
 });
 await new Promise((resolve,reject)=>endpoint.listen(0,'127.0.0.1',resolve).once('error',reject));
 try{
  const origin='http://127.0.0.1:'+endpoint.address().port;
  ctx.fetch=(path,opts)=>fetch(origin+path,opts);
  ctx.AbortController=AbortController;ctx.clearTimeout=clearTimeout;
  ctx.setTimeout=(fn,delay)=>setTimeout(fn,delay>=45000?delay:3);
  vm.runInContext("credential='"+token+"'",ctx);
  const req={request_id:'already-saved-request',plan:{ivs:'fixture-IV-input'}};
  const reply=await ctx.api('batch-start',req);
  assert.equal(reply.batch_id,'same-fixture-job');
  assert.equal(launches,1);assert.equal(received.length,2);
  assert.deepEqual(received[0],received[1]);
  assert.equal(received[0].account,'Bearer '+token);
  assert.deepEqual(received[0].body,req);
  await assert.rejects(ctx.api('batch-status',{batch_id:reply.batch_id}),err=>{
   const report=ctx.buildErrorLog({messageText:err.message,apiPath:err.apiPath,status:err.status});
   assert(report.includes('API: /app-api/batch-status'));
   assert(!/HTTP|127\.0\.0\.1|Authorization|same-fixture-job|fixture-account|fixture-IV/.test(report));
   return true;
  });
  assert.equal(received.length,3,'a failed status poll is not automatically replayed');
  const resumed=await ctx.api('batch-status',{batch_id:reply.batch_id});
  assert.equal(resumed.batch_id,reply.batch_id);
  assert.equal(launches,1);
 }finally{endpoint.closeAllConnections();await new Promise(resolve=>endpoint.close(resolve));}
 console.log('Transient run/result recovery, stable request IDs, mutation and auth boundaries: OK');
})().catch(e=>{console.error(e);process.exitCode=1});
