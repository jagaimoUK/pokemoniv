'use strict';
const {test}=require('node:test'), A=require('node:assert/strict'), http=require('node:http'),fs=require('node:fs');
const {execFileSync}=require('node:child_process');
const {chromium}=require('playwright');
const py=[
 "import sys,json;sys.path.insert(0,'tests');from test_app_batch_notification_http_isolated import ExactHandler",
 "out={}",
 "for p in ('/','/app','/app/selection-notification/worker.js'):",
 " h=ExactHandler(p);h.do_GET();out[p]={'status':h.status,'headers':h.response_headers,'body':h.wfile.getvalue().decode('utf-8')}",
 "print(json.dumps(out))"
].join('\n');
const rendered=JSON.parse(execFileSync('python',['-c',py],{encoding:'utf8',maxBuffer:8*1024*1024,env:{...process.env,PYTHONDONTWRITEBYTECODE:'1'}}));
const candidate={species:'quagsire',fast:'MUD_SHOT',charged1:'AQUA_TAIL',charged2:'STONE_EDGE'};
const species={quagsire:{name:'Quagsire',name_ja:'ヌオー',speciesId:'quagsire',aliases:[],baseStats:{atk:152,def:143,hp:216},fastMoves:['MUD_SHOT'],chargedMoves:['AQUA_TAIL','STONE_EDGE'],tags:[],default_moves:candidate}};
const moves=Object.fromEntries(['MUD_SHOT','AQUA_TAIL','STONE_EDGE'].map(x=>[x,{name:x,name_ja:x}]));
const preset={...candidate,name:'ヌオー'};
const meta={revision:0,default_id:'great',items:[{id:'great',name:'合成メタ',available:true,count:1,rows:1,sha256:'b'.repeat(64),default:true,source:'synthetic'}]};
for(const width of [320,390]) test('actual browser notification flow '+width+'px',{timeout:60000},async()=>{
 const batches=new Map(),starts=[];let browser,ctx;
 const server=http.createServer(async(req,res)=>{
  try{
   if(rendered[req.url]){const v=rendered[req.url];res.writeHead(v.status,v.headers);res.end(v.body);return;}
   let raw='';for await(const chunk of req)raw+=chunk;
   const data=raw?JSON.parse(raw):{};let out;
   switch(req.url){
    case '/app-api/session':case '/app-api/logout':out={ok:true};break;
    case '/app-api/catalog':out={ready:true,species,moves,presets:[preset],app_presets:[preset],server_selection_batches:true,cpms:[]};break;
    case '/app-api/meta-presets':out=meta;break;
    case '/app-api/batch-latest':{const b=starts.at(-1);out=b?{state:'done',batch_id:b.id}:{state:'none'};break;}
    case '/app-api/batch-start':{
     A.equal(data.jobs.length,1);A.match(data.request_id,/^web-[a-z0-9-]{12,76}$/);
     const existing=starts.find(b=>b.data.request_id===data.request_id);
     if(existing){out={batch_id:existing.id};break;}
     const id=String(starts.length+1).padStart(32,'0'), b={id,data};starts.push(b);batches.set(id,b);out={batch_id:id};break;
    }
    case '/app-api/batch-status':{
     const b=batches.get(data.batch_id);if(!b){res.writeHead(404);res.end('{}');return;}const j=b.data.jobs[0];
     out={batch_id:b.id,request_id:b.data.request_id,state:'done',index:1,total:1,plan_version:1,can_undo:false,cancel_requested:false,plan:b.data};
     if(data.result_index===0)out.result={candidate:j.candidate,display_name:'合成ヌオー',moveset_group:j.moveset_group,moveset_plan:j.moveset_plan,source_records:[],source_sections:[],rules:b.data.rules,calculation_version:'a'.repeat(64),meta_sha256:b.data.meta_sha256,selection:{recommendations:[],covered_candidates:[],additional_candidates:[],review_candidates:[],unmatched_focus:[],dominated_by:{}}};
     break;
    }
    default:res.writeHead(404);res.end('{}');return;
   }
   res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(out));
  }catch(err){res.writeHead(400,{'Content-Type':'application/json'});res.end(JSON.stringify({error:'synthetic fixture mismatch'}));}
 });
 try{
  await new Promise((resolve,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',resolve);});const origin='http://127.0.0.1:'+server.address().port;
  browser=await chromium.launch({headless:true,chromiumSandbox:true});ctx=await browser.newContext({viewport:{width,height:820},isMobile:true,hasTouch:true});
  await ctx.route('**/*',route=>route.request().url().startsWith(origin+'/')?route.continue():route.abort());
  await ctx.addInitScript(()=>{
   // Keep the actual service-worker registration and Web Locks; never grant a real notification permission or invoke OS notification UI.
   Object.defineProperty(Notification,'permission',{configurable:true,get:()=>localStorage.getItem('synthetic-notification-permission')==='yes'?'granted':'default'});
   Object.defineProperty(Notification,'requestPermission',{configurable:true,value:async()=>{localStorage.setItem('synthetic-notification-permission','yes');return 'granted';}});
   globalThis.__notices=[];globalThis.__noticeFinishes=[];
   Object.defineProperty(ServiceWorkerRegistration.prototype,'showNotification',{configurable:true,value:function(title,options){globalThis.__notices.push({title,options});return new Promise(resolve=>globalThis.__noticeFinishes.push(resolve));}});
  });
  const p=await ctx.newPage();await p.goto(origin+'/');await p.waitForSelector('#workspace:not([hidden])');
  await p.waitForFunction(()=>document.querySelector('#selectedMeta')?.textContent.includes('合成メタ'));
  await p.locator('#selectionSettingsOpen').click();
  A.equal(await p.locator('#batchNotifyStatus').textContent(),'完了通知はオフです。');
  await p.locator('#batchNotifyEnable').click();
  await p.waitForFunction(()=>document.querySelector('#batchNotifyStatus').textContent==='完了通知は有効です。');
  A.equal(await p.evaluate(async()=>{const r=await navigator.serviceWorker.getRegistration('/app/selection-notification/');return r?.active?.state;}),'activated');
  fs.mkdirSync('qa-task26-ui',{recursive:true});await p.locator('#batchNotifyStatus').scrollIntoViewIfNeeded();await p.screenshot({path:'qa-task26-ui/'+width+'-1-enabled.png'});
  await p.locator('#selectionSettingsClose').click();await p.locator('#ivs').fill('0,11,12');
  if(await p.locator('#autoMoves').isChecked())await p.locator('#autoMoves').uncheck();
  await p.locator('#run').click();await p.waitForFunction(()=>globalThis.__notices.length===1&&document.querySelector('#message').textContent.includes('計算結果を保存しました'));
  A.equal(starts.length,1);A.equal(await p.evaluate(()=>globalThis.__notices[0].title),'個体値の計算が完了しました');
  // First mocked OS display remains pending; ordinary subsequent calculation must finish.
  await p.locator('#run').click();await p.waitForFunction(()=>globalThis.__notices.length===2&&document.querySelector('#message').textContent.includes('計算結果を保存しました'));
  A.equal(starts.length,2);A.notEqual(starts[0].data.request_id,starts[1].data.request_id);
  await p.evaluate(([req,id])=>maybeNotifyBatchDone(req,id),[starts[0].data.request_id,starts[0].id]);A.equal(await p.evaluate(()=>globalThis.__notices.length),2);
  await p.evaluate(()=>globalThis.__noticeFinishes.forEach(resolve=>resolve()));
  await p.waitForFunction(()=>!localStorage.getItem('iv-selection-notify-intents-v3'));
  await p.locator('#results').scrollIntoViewIfNeeded();await p.screenshot({path:'qa-task26-ui/'+width+'-2-result.png'});
  const q=await ctx.newPage();await q.goto(origin+'/app');await q.waitForSelector('#workspace:not([hidden])');
  await q.waitForFunction(()=>document.querySelector('#selectedMeta')?.textContent.includes('合成メタ'));
  await q.waitForFunction(()=>document.querySelector('#message').textContent.includes('計算結果を保存しました'));
  A.equal(await q.evaluate(()=>globalThis.__notices.length),0,'reopened completed batch does not display duplicate notification');
  await q.locator('#selectionSettingsOpen').click();await q.locator('#batchNotifyDisable').click();
  await q.waitForFunction(()=>document.querySelector('#batchNotifyStatus').textContent==='完了通知はオフです。');
  await p.locator('#selectionSettingsOpen').click();await p.waitForFunction(()=>document.querySelector('#batchNotifyStatus').textContent==='完了通知はオフです。');
  await p.locator('#batchNotifyStatus').scrollIntoViewIfNeeded();await p.screenshot({path:'qa-task26-ui/'+width+'-3-disabled.png'});
 }finally{await ctx?.close();await browser?.close();if(server.listening)await new Promise(r=>server.close(r));}
});
