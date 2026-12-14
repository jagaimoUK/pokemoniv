const fs=require('fs'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync('pvpoke_app_ui.py','utf8');
assert.match(html,/id="autoMoves" type="checkbox">/);
assert.match(html,/id="cancelRun".*hidden>/);
const script=html.split('<script>')[1].split('</script>')[0],els={};
const element=()=>({value:'',hidden:false,disabled:false,append(){},replaceChildren(){},scrollIntoView(){},focus(){}});
const ctx={URLSearchParams,location:{hash:''},document:{getElementById:id=>els[id]??=element(),createElement:element},sessionStorage:{setItem(){},removeItem(){},getItem(){return null}},fetch:async()=>({status:401})};
vm.createContext(ctx);vm.runInContext(script,ctx);
ctx.jobs=[{candidate:{species:'quagsire',fast:'MUD_SHOT',charged1:'AQUA_TAIL',charged2:'STONE_EDGE'},ivs:'0,11,12',name:'Quagsire',moveset_group:0}];
ctx.calls=[];
ctx.fetch=async(path,opts)=>{
 const data=JSON.parse(opts.body);ctx.calls.push({path,data});
 if(path.endsWith('/run')){vm.runInContext('stopRequested=true',ctx);return {ok:true,json:async()=>({run_ref:'job123',state:'running'})};}
 if(path.endsWith('/cancel'))return {ok:true,json:async()=>({state:'cancelling',cancelled:true,run_ref:'job123'})};
 if(path.endsWith('/result'))return {ok:true,json:async()=>({state:'cancelled',run_ref:'job123'})};
 throw Error(path);
};
vm.runInContext("batchState={jobs,auto_moves:false,index:0,results:[],batch_mode:'simple',focus:[],report_format:'app',policy:{},force_recalculate:false}",ctx);
(async()=>{
 await assert.rejects(ctx.executeBatch(),/計算を中止しました/);
 assert.equal(ctx.calls.filter(x=>x.path.endsWith('/run')).length,1);
 assert.equal(ctx.calls.filter(x=>x.path.endsWith('/cancel')).length,1);
 assert.equal(ctx.calls.find(x=>x.path.endsWith('/cancel')).data.run_ref,'job123');
 assert.equal(vm.runInContext('batchState.results.length',ctx),0);
 // Paused server batch restored on reload/Android handoff exposes both cancel buttons
 // and clears the stale paused batch so pending Android import can run immediately.
 let importedAfterCancel=0;
 ctx.autoImportReader=()=>{importedAfterCancel++;};
 ctx.fetch=async(path)=>path.endsWith('/batch-cancel')
  ? {ok:true,json:async()=>({batch_id:'b'.repeat(32),state:'cancelled',index:19,total:25,plan_version:1})}
  : {ok:false,status:404,json:async()=>({})};
 vm.runInContext("active=false;calculating=false;readerImportPending=true;batchState={server_id:'b'.repeat(32),results:[],jobs:[]};applyServerStatus({batch_id:'b'.repeat(32),state:'paused',index:19,total:25,plan_version:1,error_detail:'計算版が途中で変わりました'})",ctx);
 assert.equal(els.cancelRun.hidden,false,'cancelRun must unhide on paused restore');
 assert.equal(els.cancelPausedBatch.hidden,false,'cancelPausedBatch must show under error banner');
 await vm.runInContext("el('cancelPausedBatch').onclick()",ctx);
 assert.equal(vm.runInContext("batchState===null&&serverStatus===null",ctx),true);
 await new Promise(r=>setTimeout(r,0));
 assert.equal(importedAfterCancel,1,'pending Android import runs right after cancelling paused batch');
 console.log('Default OFF and exact-run cancellation: OK');
})().catch(e=>{console.error(e);process.exitCode=1;});
