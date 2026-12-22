'use strict';
// Local-only CDP smoke. Node 22+, installed Chromium, no package downloads.
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {setTimeout:sleep}=require('node:timers/promises');
const linked=process.argv.includes('--linked-practice');
const p1=process.argv.includes('--direct-p1');
const cpEvidence=process.argv.includes('--cp-evidence');
const hypothesis=process.argv.includes('--hypothesis');
const evidence=process.argv.includes('--evidence')||hypothesis||cpEvidence;
const videoVisual=!!process.env.TEST_VIDEO_VISUAL;
if(videoVisual)assert.ok(process.env.TEST_VIDEO_STREAM&&!process.env.TEST_VIDEO_GAP&&!process.env.TEST_VIDEO_WIDE,
 'TEST_VIDEO_VISUAL requires TEST_VIDEO_STREAM pointing to the synthetic two-game playlist');
const browserPath=process.env.STRATEGY_CHROMIUM_PATH||(process.platform==='win32'?
 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe':'/usr/bin/chromium');
const fixture=String.raw`
import json,os,runpy
from pathlib import Path
from pvpoke_tournament_registry import TournamentRegistry
from pvpoke_tournament_ai import server_actor
# Windows select() accepts sockets only. Keep the real worker, inputs, output
# validation and calculations. Adapt only the test process's pipe transport.
if os.name=="nt":
    import threading
    from pvpoke_direct_backend import DirectMatrixClient,MAX_REQUEST_BYTES
    def exchange(self,request,*,timeout_message):
        frame=json.dumps(request,allow_nan=False).encode()+b"\n"
        assert len(frame)<=MAX_REQUEST_BYTES
        with self._io_lock:
            proc=self.proc
            os.set_blocking(proc.stdin.fileno(),True)
            os.set_blocking(proc.stdout.fileno(),True)
            timer=threading.Timer(self.timeout_seconds,proc.kill)
            timer.start()
            try:
                assert proc.stdin.write(frame)==len(frame)
                data=proc.stdout.readline(self.max_response_bytes+1)
                assert data.endswith(b"\n") and len(data)<=self.max_response_bytes
                return json.loads(data)
            finally:
                timer.cancel()
    DirectMatrixClient._exchange_frame=exchange
gm=json.loads(Path("tests/fixtures/strategy_gamemaster.json").read_text(encoding="utf8"))
cat=dict(ready=True,species={p["speciesId"]:p for p in gm["pokemon"]})
db=TournamentRegistry(Path(os.environ["PVP_TOURNAMENT_AI_STORAGE_DIR"]),lambda:cat)
actor=server_actor(private_root_key=True)
def call(operation,**kw):
    result=db.request(actor,dict(operation=operation,**kw))
    assert not result.get("errors"),result
    return result
rows=json.loads(Path("tests/fixtures/strategy_rows.json").read_text(encoding="utf8"))[:6]
if os.environ["PARTY_TEST_NATIVE_BATTLE"]=="1":
    from pvpoke_party_backend import PartyBuilder
    PartyBuilder(Path(os.environ["PVP_ARCHIVE_DIR"])).save_party(dict(name="Explicit synthetic levels",
        ruleset="cp1500-lv50",members=[dict(r,level_override=r["level"]) for r in rows]))
names=["Synthetic "+str(i+1) for i in range(6)]
def cp_label(row,i):
    import re
    from pvpoke_mega import compute_cp
    if os.environ.get("TEST_VIDEO_REVIEW") or os.environ.get("TEST_VIDEO_STREAM"):
        return str(row["cp"])
    if os.environ.get("PARTY_TEST_CP_EVIDENCE")!="1":
        return str(1480+i)
    text=Path("vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text(encoding="utf8")
    cpms=[float(x) for x in re.search(r'var\s+cpms\s*=\s*\[([^\]]+)\]',text)[1].split(',')]
    pokemon=next(p for p in gm["pokemon"] if p["speciesId"]==row["species"])
    return str(compute_cp(pokemon["baseStats"],{"attack":row["atk"],"defense":row["def"],"hp":row["hp"]},5.0,cpms))
rosters="\n".join(",".join([n]+["|".join([p["species"],p["fast"],p["charged1"],p["charged2"],cp_label(p,i)]) for p in rows]) for i,n in enumerate(names))
for i in range(2):
    saved=call("import-rosters",csv=rosters,preview=False)
    assert len(saved["saved"])==6
outcomes=["loss","win","draw","?"]
games="\n".join(",".join([names[i],str(i+1),str(j+1),rows[i]["species"] if i!=1 else "?",
    rows[(i+1)%6]["species"],rows[(i+2)%6]["species"],outcomes[(i+j)%4]]) for i,n in enumerate([3,3,3,2,2,2]) for j in range(n))
if os.environ.get("TEST_VIDEO_REVIEW") or os.environ.get("TEST_VIDEO_STREAM"):
    games="\n".join(",".join([names[i],str(i+1),str(j+1),*[rows[k]["species"] for k in (2,3,5)],"loss"])
                    for i,n in enumerate([3,3,3,2,2,2]) for j in range(n))
for i in range(2):
    assert call("import-games",csv=games,preview=False)["counts"]["valid"]==15
event_b=call("save-event",name="Synthetic Cup B",date="2026-12-12")["event"]["event_id"]
event_a=call("save-event",name="Synthetic Cup A",date="2026-12-11")["event"]["event_id"]
if os.environ.get("PARTY_TEST_P1")=="1":
    records=call("list-records")
    call("link-records",event_id=event_a,refs=[r["ref"] for r in records["records"]])
    first=records["rosters"][0]
    reversed_roster=call("save-roster",opponent_id=first["opponent_id"],name=first["name"],slots=list(reversed(first["slots"])))
    revised=call("save-roster",opponent_id=first["opponent_id"],name=first["name"],slots=[dict(first["slots"][0],cp=1498),*first["slots"][1:]])
    distinct=call("save-roster",name=first["name"],slots=first["slots"])
    for r,event in [(reversed_roster,event_b),(revised,event_b),(distinct,None)]:
        call("save-game",roster_id=r["roster_id"],event_id=event,lead=None,bench=[1,2],outcome=None)
runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
// Some Windows hosts deny Node's named pipes. Capture just the startup
// handshake through an unlinked temporary file on these hosts.
function launch(folder,program,args,options){
 if(!videoVisual||process.platform!=='win32')return spawn(program,args,options);
 const name=path.join(folder,'startup-'+options.stdio.indexOf('pipe'));
 const fd=fs.openSync(name,'wx+');
 try{
  fs.unlinkSync(name);
  const child=spawn(program,args,{...options,stdio:options.stdio.map(s=>s==='pipe'?fd:s)});
  child.startupFd=fd;
  return child;
 }catch(e){fs.closeSync(fd);throw e;}
}
function firstLine(stage,child,stream,re){
 if(child.startupFd!==undefined)return (async()=>{
  const buffer=Buffer.alloc(65536);
  let failed;
  child.once('error',e=>{failed=e;});
  try{
   const until=Date.now()+20000;
   while(Date.now()<until){
    if(failed)throw failed;
    const n=fs.readSync(child.startupFd,buffer,0,buffer.length,0);
    const m=buffer.toString('utf8',0,n).match(re);
    if(m)return m[1];
    if(child.exitCode!==null){
     const diagnostics=stage==='Browser'?buffer.toString('utf8',0,n).match(/[\w.-]+\.cc[:(]\d+|0x[0-9a-f]+/gi):[];
     throw Error(stage+' startup exit '+child.exitCode+' '+(diagnostics||[]).slice(-8).join(' '));
    }
    await sleep(50);
   }
   throw Error(stage+' startup timeout');
  }finally{fs.closeSync(child.startupFd);}
 })();
 return new Promise((resolve,reject)=>{
  let buf='';
  const timer=setTimeout(()=>reject(Error(stage+' startup timeout')),20000);
  child.once('error',e=>{clearTimeout(timer);reject(Error(stage+' startup '+e.code));});
  child.once('exit',(code,signal)=>{clearTimeout(timer);reject(Error(stage+' startup exit '+(code??signal)));});
  stream.on('data',s=>{
   buf=(buf+s).slice(-8192);
   const m=buf.match(re);
   if(m){clearTimeout(timer);resolve(m[1]);}
  });
 });
}
async function scenario(width){
 const folder=fs.mkdtempSync(path.join(os.tmpdir(),'record-selection-'));
 const env={...process.env,HOME:folder,USERPROFILE:folder,PVP_ARCHIVE_DIR:folder,TASK34_APPROVED_DATA_DIR:'',
  ...(videoVisual?{PARTY_TEST_WINDOWS_WORK:path.join(folder,'strategy')}:{}),
  PVP_TOURNAMENT_AI_STORAGE_DIR:folder,PVP_TOURNAMENT_AI_ENABLED:'0',PVP_TEAM_BATTLE_ENABLED:'1',PARTY_TEST_NATIVE_BATTLE:(evidence||linked)?'1':'0',
  PARTY_TEST_CP_EVIDENCE:cpEvidence?'1':'0',PARTY_TEST_P1:p1?'1':'0',
  ...(linked?{PVP_QUICK_POSITION_HISTORY_ENABLED:'1',PVP_TACTICAL_TRIAL_ENABLED:'0',PVP_TACTICAL_FIXED_LESSONS_ENABLED:'0'}:{})};
 const server=launch(folder,'python',['-X','utf8','-B','-c',fixture],{env,windowsHide:true,stdio:['ignore','pipe','inherit']});
 let browser,ws,send,session,fault=false,shortPage=p1,denyBudget=false,limitWhole=false;
 const mockedRuns=[];
 const priorityCards=[
  {match_id:'M001',opponent:'Synthetic 2',round_label:'架空ラウンド',game:1,issues:['lead_pressure','shield_draw']},
  {match_id:'M999',opponent:'範囲外ダミー',game:3,issues:['switch_timing']},
 ];
 const savedHistory={id:'e'.repeat(32),created_at:'2026-12-18T07:45:00Z',observations:12,opponent:[],private_alias:'選択した試合',record_selection:true};
 const calls=[],errors=[],starts=[],realStarts=[],startup=new Set(),http=[],comparisons=[],videoRequests=[];
 try{
  const conf=JSON.parse(await firstLine('Python fixture',server,server.stdout,/^(\{.*\})\r?\n/));
  assert.match(conf.url,/^http:\/\/127\.0\.0\.1:\d+$/);
  console.log(width,'Python fixture ready');
  browser=launch(folder,browserPath,['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check',
   '--no-sandbox','--disable-dev-shm-usage','--disable-breakpad','--disable-crash-reporter',
   '--disable-background-networking','--disable-sync','--disable-component-update','--disable-extensions',
   '--disable-default-apps','--blink-settings=imagesEnabled=false','--host-resolver-rules=MAP * ~NOTFOUND,EXCLUDE 127.0.0.1',
   '--remote-debugging-port=0','--user-data-dir='+path.join(folder,'profile'),'about:blank'],
   {windowsHide:true,stdio:['ignore','ignore','pipe']});
  browser.stderr?.on('data',chunk=>{
   for(const m of String(chunk).matchAll(/(ERROR|FATAL):[^\]\n]*?([\w.-]+\.cc:\d+)\]/g))startup.add(m[2]);
  });
  const endpoint=await firstLine('Browser',browser,browser.stderr,/DevTools listening on (ws:\/\/127\.0\.0\.1:\d+\/devtools\/browser\/[a-f0-9-]+)\s/);
  ws=new WebSocket(endpoint);
  await new Promise((ok,bad)=>{ws.onopen=ok;ws.onerror=bad;});
  const pending=new Map();let next=0;
  ws.onclose=()=>{for(const f of pending.values())f({error:{message:'browser closed'}});pending.clear();};
  send=(method,params={},sessionId=session)=>new Promise((ok,bad)=>{
   const id=++next;
   const timer=setTimeout(()=>bad(Error('timeout '+method)),15000);
   pending.set(id,res=>{clearTimeout(timer);res.error?bad(Error(method+' '+res.error.message)):ok(res.result);});
   ws.send(JSON.stringify({id,method,params,sessionId:sessionId||undefined}));
  });
  ws.onmessage=({data})=>{
   const {id,method,params,...msg}=JSON.parse(data);
   if(id){pending.get(id)?.(msg);pending.delete(id);return;}
   if(method==='Inspector.targetCrashed'||method==='Target.detachedFromTarget')console.log(method);
   if(method==='Runtime.exceptionThrown')errors.push(params.exceptionDetails.exception?.description);
   if(method==='Network.responseReceived'&&params.response.url.endsWith('/app-api/tournament-analysis'))http.push(params.response.status);
   if(method!=='Fetch.requestPaused')return;
   const {requestId,request}=params;
   if(!request.url.startsWith(conf.url+'/')){
    errors.push('non-local request');return void send('Fetch.failRequest',{requestId,errorReason:'BlockedByClient'});
   }
   if(request.url.endsWith('/app-api/tournament-analysis')){
    const payload=JSON.parse(request.postData),action=payload.operation;calls.push(action);
    if(action==='video-consult'||action==='video-team'||action==='save-video-review')videoRequests.push(payload);
    if(action==='video-consult'&&fault){
     const code=fault===429?429:502;
     fault=false;return void send('Fetch.fulfillRequest',{requestId,responseCode:code,body:''});
    }
    if(p1&&action==='list-records'&&limitWhole&&payload.page_size===256){
     limitWhole=false;return void send('Fetch.continueRequest',{requestId,postData:Buffer.from(JSON.stringify({...payload,page_size:4})).toString('base64')});
    }
    if(p1&&action==='list-records'&&shortPage){
     shortPage=false;return void send('Fetch.continueRequest',{requestId,postData:Buffer.from(JSON.stringify({...payload,page_size:4})).toString('base64')});
    }
    if(p1&&(action==='list-history'||action==='read-history')){
     const result=action==='list-history'?{entries:[savedHistory],has_more:false}:{
      ...savedHistory,analysis_record:{priority_cards:priorityCards,model:'gemini-4-hydrogen',analysis:{hypotheses:[]},
       event_report:{observations:{sample:{games:12},matches:[{id:'M001',outcome:'win',lead:null,selected:[]}]}}}};
     return void send('Fetch.fulfillRequest',{requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'}],body:Buffer.from(JSON.stringify(result)).toString('base64')});
    }
    if(p1&&action==='run-record-vertex-review'){
     mockedRuns.push(payload);
     const result=denyBudget==='partial'?{status:'partial',reason:'budget_limit',analysis:null,manual_available:true}:
      denyBudget?{error:'budget_limit',manual_available:true}:{status:'complete',history_saved:true,budgeted_output:true,priority_cards:priorityCards,analysis:{
      observations:['M001'],calculation_facts:[],hypotheses:[{kind:'lead_pressure',evidence:['M001'],counterexamples:[],confidence:'limited'}]}};
     return void send('Fetch.fulfillRequest',{requestId,responseCode:denyBudget===true?429:200,responseHeaders:[{name:'Content-Type',value:'application/json'}],body:Buffer.from(JSON.stringify(result)).toString('base64')});
    }
    if(action==='prepare-record-analysis'&&fault){
     fault=false;return void send('Fetch.fulfillRequest',{requestId,responseCode:502,body:''});
    }
   }
   if(request.url.endsWith('/app-api/party/start'))starts.push(JSON.parse(request.postData));
   if(request.url.endsWith('/team-battle/party-continuity'))comparisons.push(JSON.parse(request.postData));
   if(request.url.endsWith('/team-battle/start'))realStarts.push(JSON.parse(request.postData));
   void send('Fetch.continueRequest',{requestId});
  };
  const target=await send('Target.createTarget',{url:'about:blank'});
  session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  await send('Emulation.setDeviceMetricsOverride',{width,height:844,deviceScaleFactor:1,mobile:true});
  await send('Emulation.setTouchEmulationEnabled',{enabled:true});
  await send('Runtime.enable');await send('Network.enable');await send('Fetch.enable');
  const js=async(expression)=>{
   const x=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
   if(x.exceptionDetails)throw Error(x.exceptionDetails.exception.description);
   return x.result.value;
  };
  const find=s=>'document.querySelector('+JSON.stringify(s)+')';
  const wait=async(expr)=>{
   for(let i=0;i<120;i++){if(await js(expr))return;await sleep(100);}
   throw Error('timeout '+expr);
  };
  const tap=async(s)=>{
   const el=find(s);
   await wait(el+'?.getClientRects().length>0&&!'+el+'.disabled');
   await js(el+'.scrollIntoView({block:"center",behavior:"instant"})');
   await sleep(80);
   const point=await js('(()=>{const e='+el+',r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;return e.contains(document.elementFromPoint(x,y))?{x,y}:null})()');
   assert.ok(point,'not tappable '+s);
   await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point]});
   await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
   await sleep(90);
  };
  const select=async(s,i)=>{
   await wait(find(s)+'.options.length>'+i);
   await js('(()=>{const e='+find(s)+';if(!e.getClientRects().length||e.disabled)throw Error("hidden select");e.selectedIndex='+i+';e.dispatchEvent(new Event("change",{bubbles:true}))})()');
  };
  const text=s=>js(find(s)+'.innerText');
  const has=(s,needle)=>wait(find(s)+'?.innerText.includes('+JSON.stringify(needle)+')');
  const layout=async()=>{
   const size=await js('[innerWidth,document.documentElement.scrollWidth]');
   assert.deepEqual(size,[width,width]);
  };
  const showTimeline=async()=>{
   if(!await js(find('#tourRecordTimeline')+'?.open'))await tap('#tourRecordTimeline > summary');
  };
  const captureP1=async name=>{
   const folder=process.env.P1_SCRATCH_SCREENSHOTS;
   if(folder){
    const screenshot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    fs.writeFileSync(path.join(folder,'p1-'+name+'-'+width+'.png'),Buffer.from(screenshot.data,'base64'));
   }
  };
  await send('Page.navigate',{url:conf.url+'/app/party'});
  await tap('#key');await send('Input.insertText',{text:conf.key});await tap('#login');
  await tap('#partyLibraryOpen');
  const party=evidence?await js('[...document.querySelector("#saved").options].findIndex(o=>o.text.includes("Explicit synthetic levels"))'):1;
  assert.ok(party>0);await select('#saved',party);await tap('#load');
  await has('#partyLibraryMessage','読み込みました');await tap('#partyLibraryClose');
  await tap('.tabs [data-tab=selection]');await tap('#tourContinueAnalysis');
  if(p1){
   await has('#tourRecordCount','表示 4試合');
   assert.equal(await js('document.querySelector("#tourRunEventAnalysis").disabled'),true);
   const a=await js('[...document.querySelector("#tourRecordEventScope").options].findIndex(o=>o.text.includes("Synthetic Cup A"))');
   assert.ok(a>=2);
   await select('#tourRecordEventScope',a);await has('#tourRecordCount','表示 15試合');
   await tap('#tourSelectAllRecords');await has('#tourRecordCount','6人・15試合を選択中');
   await layout();await captureP1('choose');
   const first='#tourRecordList article:first-child';
   await tap(first+' label input');await has('#tourRecordCount','5人・12試合を選択中');
   await tap(first+' details summary');await tap(first+' details label input');await has('#tourRecordCount','6人・13試合を選択中');
   await tap('#tourDeselectAllRecords');await has('#tourRecordCount','0人・0試合を選択中');
   // Starting with a real short first page for this event, all must still collect every record.
   shortPage=true;await tap('#tourReadRecords');await has('#tourRecordCount','表示 4試合');
   limitWhole=true;await tap('#tourSelectAllRecords');await has('#tourRecordStatus','全選択していません');
   await has('#tourRecordCount','0人・0試合を選択中');
   await tap('#tourSelectAllRecords');await has('#tourRecordCount','6人・15試合を選択中');
   await js('Object.defineProperty(navigator,"clipboard",{value:{writeText:async t=>{window.directP1Copy=t}}})');
   fault=true;await tap('#tourCopyEventAnalysis');await has('#tourEventVertexBudget','送信していません');
   assert.ok(!await js('window.directP1Copy'));await has('#tourRecordCount','6人・15試合を選択中');
   await tap('#tourCopyEventAnalysis');await has('#tourEventSummary','6人・6編成・15試合');
   await has('#tourEventAnalysisStatus','外部APIには送っていません');
   const exported=await js('window.directP1Copy');assert.equal(JSON.parse(exported).observations.sample.games,15);
   assert.doesNotMatch(exported,/Synthetic|1480|"event_id"|"roster_id"/);
   assert.equal(mockedRuns.length,0);await layout();await captureP1('results');
   await tap(first+' label input');await has('#tourRecordCount','5人・12試合を選択中');
   await tap('#tourEventVertexConsent');await tap('#tourRunEventAnalysis');await has('#tourEventVertexBudget','分析を履歴に保存しました');
   assert.equal(mockedRuns.length,1);assert.equal(mockedRuns[0].refs.length,12);
   assert.equal(mockedRuns[0].consent,true);assert.ok(mockedRuns[0].digest);assert.ok(!mockedRuns[0].report&&!mockedRuns[0].event_id);
   await has('#tourEventSummary','5人・5編成・12試合');
   const priority='#tourEventAnalysisResults .tour-priority-reviews';
   await has(priority,'優先して見返す試合');await has(priority,'Synthetic 2 ｜ 架空ラウンド');
   await has(priority,'複数の根拠に挙がった');
   assert.doesNotMatch(await text(priority),/範囲外ダミー/);
   await captureP1('vertex-priority');
   await tap(priority+' button');assert.equal(await js('document.querySelector("#tourRecordTimeline").open'),true);
   await tap('#tourHistoryLink');await has('#tournamentHistoryEntries','観測 12試合');
   await tap('#tournamentHistoryEntries ul button');
   await has('#tournamentHistoryDetail','優先して見返す試合');
   await tap('#tournamentHistoryDetail .tour-priority-reviews button');
   await has('#tournamentHistoryDetail','保存時点の試合記録');await has('#tournamentHistoryDetail','先発：不明');
   assert.doesNotMatch(await text('#tournamentHistoryDetail'),/範囲外ダミー/);
   for(const rejection of ['partial',true]){
    denyBudget=rejection;await tap('#tourEventVertexConsent');await tap('#tourRunEventAnalysis');
    await has('#tourEventVertexBudget','使い切ったとは限りません。今回は送信していません。');
    await tap('#tourCopyEventAnalysis');assert.equal(JSON.parse(await js('window.directP1Copy')).observations.sample.games,12);
   }
   assert.equal(mockedRuns.length,3);
   await select('#tourRecordEventScope',0);await has('#tourRecordCount','表示 18試合');
   assert.match(await text('#tourRecordList'),/Synthetic Cup A.*2026-12-11|Synthetic Cup A｜2026-12-11/);
   assert.match(await text('#tourRecordList'),/Synthetic Cup B.*2026-12-12|Synthetic Cup B｜2026-12-12/);
   const cardCounts=await js('[...document.querySelectorAll("#tourRecordList article")].map(x=>x.querySelectorAll("details").length)');
   assert.equal(cardCounts.length,7);assert.ok(cardCounts.includes(2)); // exact reordered roster merged visually, real CP revision remains.
   await select('#tourRecordEventScope',1);await has('#tourRecordCount','表示 1試合');
   await tap('#tourSelectAllRecords');await has('#tourRecordCount','1人・1試合を選択中 ｜ 不明あり 1試合');
   await tap('#tourCopyEventAnalysis');await has('#tourEventSummary','1人・1編成・1試合');
   await layout();assert.deepEqual(errors,[]);console.log(width,'PASS direct P1 all pages, 6/36/15, consent, 502, budget, distinct identities/rosters and unassigned');return;
  }
  await tap('#tourReadRecords');await has('#tourRecordCount','表示 15試合');
  assert.equal(await js('document.querySelectorAll("#tourRecordList article").length'),6);
  assert.match(await text('#tourRecordList'),/未紐づけ/);
  if(process.env.TEST_VIDEO_STREAM){
   const first='#tourRecordList article:first-child details',source=process.env.TEST_VIDEO_CASE||'https://www.youtube.com/live/synthetic00?si=discard';
   const data=path.resolve(process.env.TEST_VIDEO_STREAM),mp4=data.replace(/\.json$/,'.mp4');
   const choose=async()=>{await tap(first+' summary');await tap(first+' label input');await tap('#tourVideoOpen');};
   const fill=async(selector,value)=>js('(()=>{const e='+find(selector)+';e.value='+JSON.stringify(value)+';e.dispatchEvent(new Event("input",{bubbles:true}))})()');
   const attach=async(selector,file)=>{
    const root=(await send('DOM.getDocument')).root.nodeId;
    const input=await send('DOM.querySelector',{nodeId:root,selector});
    await send('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[file]});
   };
   const allowed=async()=>{await fill('#tourVideoUrl',source);await tap('#tourVideoStreamPermission');};
   await choose();await has('#tourVideoMessage','まだ振り返りはありません');
   await tap('#tourVideoStream > summary');
   const count=calls.length;
   await fill('#tourVideoUrl','https://www.youtube.com.other.invalid/live/synthetic00');
   assert.ok(await js(find('#tourVideoStreamLink')+'.hidden'));
   await fill('#tourVideoUrl',source);await fill('#tourVideoStreamSecond','73.5');
   await has('#tourVideoStreamStatus','許諾を確認できない場合');
   const link=await js(find('#tourVideoStreamLink')+'.href');
   assert.ok(link.startsWith('https://www.youtube.com/watch?v=')&&link.endsWith('&t=73s')&&!link.includes('si='));
   assert.ok(await js(find('#tourVideoStreamScan')+'.disabled && '+find('#tourVideoStreamFile')+'.disabled'));
   if(process.env.TEST_VIDEO_GAP){
    await tap('#tourVideoStreamPermission');await attach('#tourVideoStreamFile',mp4);
    await tap('#tourVideoStreamScan');await has('#tourVideoStreamStatus','試合候補 2件');
    await has('#tourVideoStreamGame1','00:00:00 〜 00:00:05');
    await has('#tourVideoStreamList','判定不能　00:00:05 〜 00:00:15');
    await has('#tourVideoStreamGame2','00:00:15 〜 00:00:20');
    await tap('#tourVideoStreamGame2');await has('#tourVideoPlayback','照合済み');
    await layout();assert.equal(calls.length,count);
    await tap('#tourVideoSave');await has('#tourVideoMessage','振り返りを保存しました');
    const saved=videoRequests.find(r=>r.operation==='save-video-review');
    assert.equal(saved.review.points.length,10);
    assert.deepEqual(saved.review.points[0].slice(0,4),[150,153600,0,898]);
    assert.ok(saved.review.points.every(p=>p[0]>=150&&p[0]<200));
    assert.deepEqual(errors,[]);
    console.log(width,'PASS 10s interruption without full HP; only 10 observations in game two saved');return;
   }
   if(process.env.TEST_VIDEO_WIDE){
    await tap('#tourVideoStreamPermission');await attach('#tourVideoStreamFile',mp4);
    await tap('#tourVideoStream > details > summary');
    await fill('#tourVideoStreamOffset','3600.123');
    await tap('#tourVideoStreamScan');await has('#tourVideoStreamStatus','自動判定できません');
    await has('#tourVideoStreamList','判定不能');
    assert.equal(await js('document.querySelectorAll("#tourVideoStreamList button").length'),0);
    await fill('#tourVideoStreamPosition','100');
    // A cancelled scan is never allowed to replace a later one.
    await js(find('#tourVideoStreamScan')+'.click();'+find('#tourVideoStreamCancel')+'.click()');
    await has('#tourVideoStreamStatus','解析を中止しました');
    await tap('#tourVideoStreamScan');await has('#tourVideoStreamStatus','試合候補 2件');
    await has('#tourVideoStreamGame1','01:00:02.123 〜 01:00:05.123');
    await has('#tourVideoStreamGame2','01:00:15.123 〜 01:00:17.123');
    await has('#tourVideoStreamList','判定不能　01:00:05.123 〜 01:00:15.123');
    await layout();await captureP1('stream-wide');
    await tap('#tourVideoStreamGame2');await has('#tourVideoPlayback','照合済み');
    await tap('#tourVideoEvidence > summary');await has('#tourVideoSource','PTS 1350033 × 1/90000');
    await select('#tourVideoTimeline',2);await has('#tourVideoAdvice','3616.123秒');
    await wait('Math.abs(document.querySelector("#tourVideoPlayer").currentTime-16.000367)<0.006');
    assert.ok(await js(find('#tourVideoStreamCurrent')+'.href.endsWith("&t=3616s")'));
    assert.equal(calls.length,count);
    await tap('#tourVideoSave');await has('#tourVideoMessage','振り返りを保存しました');
    const saved=videoRequests.find(r=>r.operation==='save-video-review');
    assert.equal(saved.review.stream.offset_us,3600123000);
    assert.equal(saved.review.clock[3],15000367);assert.equal(saved.review.stream.end_us,17000367);
    assert.deepEqual(saved.review.points[0].slice(0,3),[180,1350033,0]);
    assert.ok(saved.review.points.every(p=>p[5]===null&&p[6]===null));
    assert.equal(saved.review.points.length,4);
    assert.doesNotMatch(JSON.stringify(videoRequests),/\.mp4|youtube|data:video|blob:|file:|source_identity/);
    await layout();assert.deepEqual(errors,[]);
    console.log(width,'PASS right-aligned variable frame rate, 90 kHz, no crop match, cancel, ambiguous gap and saved PTS');return;
   }
   await tap('#tourVideoStreamPermission');await attach('#tourVideoStreamFile',data);
   await tap('#tourVideoStreamScan');await has('#tourVideoStreamStatus','試合候補 2件');
   await has('#tourVideoStreamList','対戦外の候補');await has('#tourVideoStreamGame1','00:01:02');
   await tap('#tourVideoStreamGame1');await has('#tourVideoStreamSelected','元配信 00:01:02');
   await has('#tourVideoAdvice','62.000秒');
   await attach('#tourVideoOriginal',mp4);await has('#tourVideoPlayback','照合済み');
   await wait('Math.abs(document.querySelector("#tourVideoPlayer").currentTime-2)<0.06');
   // Native controls must not leave the selected match on screen when
   // seeking past its end, scrubbing back, or playing into the next gap.
   const player=find('#tourVideoPlayer');
   await js(player+'.currentTime=12');
   await wait(player+'.paused && Math.abs('+player+'.currentTime-2)<0.06');
   await js(player+'.currentTime=0');
   await wait(player+'.paused && Math.abs('+player+'.currentTime-2)<0.06');
   await js('(()=>{const e='+player+';e.currentTime=6.8;return e.play().then(()=>true)})()');
   await wait(player+'.paused && Math.abs('+player+'.currentTime-2)<0.06');
   await tap('#tourVideoStreamGame2');await has('#tourVideoStreamSelected','元配信 00:01:11');
   await tap('#tourVideoEvidence > summary');await has('#tourVideoSource','PTS 112640');
   await wait('Math.abs(document.querySelector("#tourVideoPlayer").currentTime-11)<0.06');
   if(videoVisual){
    const runVisualReview=require('./browser_battle_video_visual_review.cjs');
    await runVisualReview({width,conf,first,mp4,calls,videoRequests,errors,send,js,find,wait,tap,text,has,layout,attach});
    return;
   }
   if(process.env.TEST_VIDEO_COMPARE){
    await js(player+'.currentTime=12.5');await has('#tourVideoStreamSelected','元配信 00:01:12.500');
    await wait('Math.abs(document.querySelector("#tourVideoPlayer").currentTime-12.5)<0.06');
    await has('#tourVideoFocus','自分 命中');await has('#tourVideoFocus','相手 命中');
    await tap('#tourVideoSave');await has('#tourVideoMessage','振り返りを保存しました');
    const written=videoRequests.find(r=>r.operation==='save-video-review');
    assert.equal(written.focus,15);assert.equal(written.review.points[written.focus][1],128000);
    await tap('#tourVideoTeamInspect');await has('#tourVideoTeamStatus','候補 1件');
    await has('#tourVideoTeamOptions','エネルギー 9');await tap('#tourVideoTeamStart0');
    await tap('#tourVideoTeamMoveswitch_1');await has('#tourVideoTeamBoard','交代まで 45秒');
    await tap('#tourVideoTeamFinish');await has('#tourVideoTeamBoard','試算結果');
    await tap('#tourVideoTeamSave');await has('#tourVideoTeamStatus','練習を保存しました');
    await tap('#tourVideoConsultStart');await has('#tourVideoConsultFindings','72.500秒');
    await has('#tourVideoConsultFindings','20組×先発3通り');
    await select('#tourVideoConsultQuestion',7);await tap('#tourVideoConsultAsk');
    await tap('#tourVideoConsultSave');await has('#tourVideoConsultStatus','相談を保存しました');
    await tap('#tourDeselectAllRecords');await send('Page.reload');
    await tap('.tabs [data-tab=selection]');await tap('#tourContinueAnalysis');await tap('#tourReadRecords');
    await tap('#tourRegistryKey');await send('Input.insertText',{text:conf.key});await tap('#tourRegistryReconnect button');
    await choose();await has('#tourVideoMessage','保存した振り返りを開きました');
    await tap('#tourVideoConsultHistory summary');await tap('#tourVideoConsultHistory0');
    await has('#tourVideoConsultFindings','保存した練習');await has('#tourVideoConsultFindings','72.500秒');
    await tap('#tourVideoConsultTrypracticefast');await has('#tourVideoTeamBoard','自分の手　通常技');
    await has('#tourVideoTeamStatus','72.500秒からの試算');await layout();await captureP1('stream-practice');
    assert.ok(!JSON.stringify(videoRequests).includes(new URL(link).searchParams.get('v')));
    assert.deepEqual(errors,[]);
    console.log(width,'PASS stream match 2 -> source 72.500s -> annotated native 3v3 -> consultation -> replay');return;
   }
   await select('#tourVideoTimeline',5);await has('#tourVideoAdvice','71.500秒');
   await wait('Math.abs(document.querySelector("#tourVideoPlayer").currentTime-11.5)<0.06');
   await tap('#tourVideoStreamPermission');
   assert.ok(await js(player+'.hidden && !'+player+'.hasAttribute("src") && '+find('#tourVideoDetails')+'.hidden'));
   assert.ok(await js(find('#tourVideoStreamCurrent')+'.hidden && !'+find('#tourVideoStreamList')+'.childElementCount'));
   await allowed();
   await tap('#tourVideoStream > details > summary');
   await fill('#tourVideoStreamOffset','60');await attach('#tourVideoStreamFile',mp4);
   await tap('#tourVideoStreamScan');await has('#tourVideoStreamStatus','試合候補 2件');
   await has('#tourVideoStreamGame1','00:01:02 〜 00:01:07');await has('#tourVideoStreamGame2','00:01:11 〜 00:01:16.500');
   await layout();await captureP1('stream-candidates');
   await tap('#tourVideoStreamManual > summary');await fill('#tourVideoStreamFrom','2');await fill('#tourVideoStreamTo','7');
   await tap('#tourVideoStreamRange');await has('#tourVideoStreamSelected','手動区間');
   await tap('#tourVideoStreamGame2');await has('#tourVideoStreamSelected','自動検出の候補');
   await has('#tourVideoPlayback','照合済み');await has('#tourVideoSource','PTS 112640');
   await js(player+'.currentTime=12.17');
   await has('#tourVideoAlign','72.170秒');
   assert.ok(await js(find('#tourVideoSave')+'.disabled'));
   await tap('#tourVideoUseTimeline');await wait('Math.abs('+player+'.currentTime-11)<0.06');
   await js(player+'.currentTime=12.17');await has('#tourVideoAlign','72.170秒');
   await tap('#tourVideoUseNearest');await has('#tourVideoAdvice','72.000秒');
   await wait('Math.abs(document.querySelector("#tourVideoPlayer").currentTime-12)<0.06');
   assert.ok(await js(find('#tourVideoStreamCurrent')+'.href.endsWith("&t=72s")'));
   assert.equal(calls.length,count);
   await tap('#tourVideoSave');await has('#tourVideoMessage','振り返りを保存しました');
   const saved=videoRequests.find(r=>r.operation==='save-video-review');
   assert.equal(saved.review.clock[3],11000000);
   assert.equal(saved.focus,2);assert.equal(saved.review.points[saved.focus][1],122880);
   assert.equal(saved.review.stream.offset_us,60000000);assert.equal(saved.review.stream.end_us,16500000);
   assert.equal(saved.review.points[0][1],112640);assert.equal(saved.review.points.length,11);
   await tap('#tourVideoConsultStart');await has('#tourVideoConsultFindings','72.000秒');
   await has('#tourVideoConsultFindings','計算なし');
   await tap('#tourVideoConsultSave');await has('#tourVideoConsultStatus','相談を保存しました');
   await fill('#tourVideoUrl','https://youtu.be/synthetic02');
   assert.ok(await js(player+'.hidden && !'+player+'.hasAttribute("src") && !'+find('#tourVideoDetails')+'.hidden'));
   assert.ok(await js(find('#tourVideoStreamCurrent')+'.hidden && !'+find('#tourVideoStreamPermission')+'.checked'));
   await has('#tourVideoStreamSelected','配信URLは保存していません');
   await tap('#tourDeselectAllRecords');await send('Page.reload');
   await tap('.tabs [data-tab=selection]');await tap('#tourContinueAnalysis');await tap('#tourReadRecords');
   await tap('#tourRegistryKey');await send('Input.insertText',{text:conf.key});await tap('#tourRegistryReconnect button');
   await choose();await has('#tourVideoMessage','保存した振り返りを開きました');
   await has('#tourVideoStreamSelected','元配信 00:01:12');
   assert.equal(await js(find('#tourVideoUrl')+'.value'),'');
   assert.ok(await js(find('#tourVideoStreamCurrent')+'.hidden'));
   await tap('#tourVideoConsultHistory summary');await tap('#tourVideoConsultHistory0');
   await has('#tourVideoConsultFindings','72.000秒');await has('#tourVideoConsultStatus','保存時の相談');
   await layout();await captureP1('stream-reloaded');
   const posted=JSON.stringify(videoRequests);
   assert.ok(!posted.includes(new URL(link).searchParams.get('v')));
   assert.doesNotMatch(posted,/stream\d*\.mp4|youtube|data:video|blob:|file:|source_identity|segments|reviews/);
   assert.deepEqual(errors,[]);
   console.log(width,'PASS manual link, permission, playlist + MP4, two source ranges, PTS, consult, reload and local-only media');return;
  }
  if(process.env.TEST_VIDEO_REVIEW){
   const first='#tourRecordList article:first-child details';
   const choose=async()=>{await tap(first+' summary');await tap(first+' label input');await tap('#tourVideoOpen');};
   await choose();await has('#tourVideoMessage','まだ振り返りはありません');
   await has('#tourVideoGame','大会未設定');
   const root=(await send('DOM.getDocument')).root.nodeId;
   const input=await send('DOM.querySelector',{nodeId:root,selector:'#tourVideoImport'});
   await send('DOM.setFileInputFiles',{nodeId:input.nodeId,files:[path.resolve(process.env.TEST_VIDEO_REVIEW)]});
   await has('#tourVideoFocus','自分の通常技命中候補 3回');
   const fixture=JSON.parse(fs.readFileSync(process.env.TEST_VIDEO_REVIEW,'utf8'));
   const replacePreview=async edit=>{
    const d=JSON.parse(JSON.stringify(fixture));edit(d);
    await js(`(()=>{const el=document.querySelector('#tourVideoImport'),dt=new DataTransfer();
     dt.items.add(new File([${JSON.stringify(JSON.stringify(d))}],"review.json",{type:"application/json"}));
     el.files=dt.files;el.dispatchEvent(new Event("change"));})()`);
   };
   await replacePreview(d=>{d.windows[0][3][1]=[40];d.metadata='unexpected';});
   await has('#tourVideoMessage','形式を確認');
   await has('#tourVideoFocus','自分の通常技命中候補 3回');
   await replacePreview(d=>{delete d.practice;d.events=[[30,'self','switch']];d.points[30][3]=50;});
   await has('#tourVideoFocus','連続性は未確認');
   assert.doesNotMatch(await text('#tourVideoAdvice'),/ポイント減少/);
   assert.doesNotMatch(await text('#tourVideoTimeline'),/HP低下/);
   await select('#tourVideoTopic',2);assert.doesNotMatch(await text('#tourVideoAdvice'),/WATER_GUN/);
   await replacePreview(d=>{d.events=[[3,'opponent','fast_hit'],[20,'opponent','fast_hit']];});
   await has('#tourVideoMessage','形式を確認');
   await replacePreview(()=>{});
   await has('#tourVideoFocus','自分の通常技命中候補 3回');
   const player=await send('DOM.querySelector',{nodeId:root,selector:'#tourVideoOriginal'});
   await send('DOM.setFileInputFiles',{nodeId:player.nodeId,files:[path.resolve(process.env.TEST_VIDEO_REVIEW)]});
   await has('#tourVideoPlayback','異なります');
   await send('DOM.setFileInputFiles',{nodeId:player.nodeId,files:[path.resolve(process.env.TEST_VIDEO_REVIEW.replace(/\.json$/,'.mp4'))]});
   await has('#tourVideoPlayback','照合済み');
   await wait('Math.abs(document.querySelector("#tourVideoPlayer").currentTime-1.5)<0.06');
   await select('#tourVideoTopic',2);await has('#tourVideoAdvice','WATER_GUN');
   if(fixture.practice){
    await tap('#tourVideoDrill');await has('#tourVideoAdvice','47ターン');
    await select('#tourVideoTopic',5);await has('#tourVideoAdvice','盾を使わず37ターン');
   }
   await tap('#tourVideoSave');await has('#tourVideoMessage','振り返りを保存しました');
   if(fixture.team){
    await tap('#tourVideoConsultStart');await has('#tourVideoConsultFindings','計算なし');
    await has('#tourVideoConsultFindings','候補を選んでから');
    await select('#tourVideoTeamPoint',1);await tap('#tourVideoTeamInspect');
    await has('#tourVideoTeamStatus','候補 2件');
    await has('#tourVideoTeamOptions','エネルギー 3');await layout();
    await select('#tourVideoTeamPoint',3);await tap('#tourVideoTeamInspect');
    await has('#tourVideoTeamStatus','候補 1件');
    await has('#tourVideoTeamOptions','エネルギー 9');
    await captureP1('video-team-candidate');
    await tap('#tourVideoTeamStart0');await has('#tourVideoTeamBoard','自分 quagsire');
    await tap('#tourVideoTeamMoveswitch_1');await has('#tourVideoTeamBoard','自分 clodsire');
    await has('#tourVideoTeamBoard','交代まで 45秒');
    await tap('#tourVideoTeamFinish');await has('#tourVideoTeamBoard','試算結果');
    await tap('#tourVideoTeamSave');await has('#tourVideoTeamStatus','練習を保存しました');
    await has('#tourVideoTeamHistory','交代 → clodsire');await layout();
    await has('#tourVideoConsultBasis','保存した3対3の練習');
    fault=429;await tap('#tourVideoConsultStart');await has('#tourVideoConsultStatus','自動再送はしません');
    fault=true;await tap('#tourVideoConsultStart');await has('#tourVideoConsultStatus','通信できません');
    assert.equal(await text('#tourVideoConsultFindings'),'');
    await tap('#tourVideoConsultStart');await has('#tourVideoConsultFindings','敗因の候補');
    await has('#tourVideoConsultFindings','1.500秒');await has('#tourVideoConsultFindings','20組×先発3通り');
    await has('#tourVideoConsultFindings','保存した練習');await captureP1('video-findings');
    await select('#tourVideoConsultQuestion',1);await tap('#tourVideoConsultAsk');
    await select('#tourVideoConsultLineup',59);await has('#tourVideoConsultLineupResult','wigglytuff');
    await tap('#tourVideoConsultInput');await send('Input.insertText',{text:'abcdef'});
    await tap('#tourVideoConsultAsk');await has('#tourVideoConsultStatus','分類できません');
    await select('#tourVideoConsultQuestion',4);await tap('#tourVideoConsultAsk');
    await has('#tourVideoConsultResponse','盾の選択はできません');
    await tap('#tourVideoConsultInput');await send('Input.insertText',{text:'相手の意図は？'});
    await tap('#tourVideoConsultAsk');await has('#tourVideoConsultResponse','相手の意図は仮説');
    await select('#tourVideoConsultQuestion',7);await tap('#tourVideoConsultAsk');
    await has('#tourVideoConsultResponse','同じ局面で1手');await layout();
    await tap('#tourVideoConsultSave');await has('#tourVideoConsultStatus','相談を保存しました');
    await has('#tourVideoConsultHistory','保存した相談（1件）');
   }
   await layout();await tap('#tourDeselectAllRecords');
   assert.ok(await js('document.querySelector("#tourVideoReview").hidden'));
   await send('Page.reload');await tap('.tabs [data-tab=selection]');await tap('#tourContinueAnalysis');await tap('#tourReadRecords');
   await tap('#tourRegistryKey');await send('Input.insertText',{text:conf.key});await tap('#tourRegistryReconnect button');
   await choose();await has('#tourVideoMessage','保存した振り返りを開きました');
   if(fixture.team){
    await has('#tourVideoTeamHistory','交代 → clodsire');
    await tap('#tourVideoTeamHistory1');await has('#tourVideoTeamBoard','試算結果');
    await has('#tourVideoTeamStatus','1.500秒からの試算');await layout();
    await tap('#tourVideoConsultHistory summary');await tap('#tourVideoConsultHistory0');
    await has('#tourVideoConsultStatus','保存時の相談');await has('#tourVideoConsultResponse','相手の意図は仮説');
    assert.equal(await js('document.querySelector("#tourVideoConsultLineup").selectedIndex'),59);
    await has('#tourVideoConsultLineupResult','wigglytuff');
    await has('#tourVideoConsultFindings','保存した練習');
    await tap('#tourVideoConsultTrypracticefast');await has('#tourVideoTeamBoard','自分の手　通常技');
    await has('#tourVideoTeamStatus','1.500秒からの試算');await layout();
    assert.doesNotMatch(JSON.stringify(videoRequests),/相手の意図|review\.json|youtube\.com|data:video|blob:/);
    assert.equal(videoRequests.filter(r=>r.operation==='video-consult'&&r.confirm).length,1);
    assert.equal(videoRequests.filter(r=>r.operation==='video-team'&&r.save).length,1);
    assert.ok(!calls.some(action=>action.includes('vertex')));
   }
   await has('#tourVideoAdvice',fixture.practice?'盾を使わず37ターン':'WATER_GUN');await select('#tourVideoTopic',3);
   await has('#tourVideoAdvice','ダメージ 0');await layout();
   if(fixture.team){
    // A different synthetic game has only a shield prompt and its resolution.
    await tap(first+' label input');
    const other='#tourRecordList article:nth-child(2) details';
    await tap(other+' summary');await tap(other+' label input');await tap('#tourVideoOpen');
    await has('#tourVideoMessage','まだ振り返りはありません');
    assert.equal(await text('#tourVideoConsultHistory'),'');
    await replacePreview(d=>{
     delete d.practice;
     Object.assign(d,{asset:'f'.repeat(64),clock:[1,1000,0,0],engine:null,windows:[],
       points:[0,500,10000].map((t,i)=>[i,t,t*1000,null,null,null,null,'partial']),events:[[2,'self','shield']]});
     d.team.teams[1][0][10]=60;d.team.shields=[2,2];d.team.reserves=[];
     d.team.steps=[[1,'wait','charge_0'],[2,'shield_yes','wait']];
    });
    await has('#tourVideoMessage','未保存です');
    await select('#tourVideoTimeline',2);await tap('#tourVideoSave');await has('#tourVideoMessage','振り返りを保存しました');
    await tap('#tourVideoTeamInspect');await tap('#tourVideoTeamStart0');await has('#tourVideoTeamBoard','自分 quagsire');
    await tap('#tourVideoConsultStart');await has('#tourVideoConsultFindings','敗因の候補');
    await select('#tourVideoConsultQuestion',4);await tap('#tourVideoConsultAsk');
    await has('#tourVideoConsultResponse','直前の判断前の盾は2枚');
    await has('#tourVideoConsultResponse','盾を使わない');await has('#tourVideoConsultResponse','盾を使う');
    await layout();await captureP1('video-shield');
   }
   assert.deepEqual(errors,[]);console.log(width,'PASS video import, timeline, alternative, save and reload');return;
  }
  if(linked){
   const fixtureRows=JSON.parse(fs.readFileSync('tests/fixtures/strategy_rows.json','utf8')).slice(0,6)
    .map(({species,fast,charged1,charged2,atk,def,hp,level})=>({species,fast,charged1,charged2,atk,def,hp,level_override:level}));
   const prior=await js(`(async()=>{
    const rows=${JSON.stringify(fixtureRows)};
    let state=await api('team-battle/start',{quick_three:true,own_members:rows.slice(0,3),opponent_members:rows.slice(3)});
    for(let i=0;i<4;i++){
     const legal=state.observation.legal_actions;
     const action=legal.includes('fast')?'fast':legal.includes('wait')?'wait':legal[0];
     state=await api('team-battle/step',{battle_id:state.battle_id,revision:state.revision,action});
    }
    const saved=await api('team-battle/history',{action:'save',battle_id:state.battle_id,revision:state.revision});
    await api('team-battle/close',{battle_id:state.battle_id});
    return {id:saved.saved.battle_id,obs:state.observation};
   })()`);
   const one='#tourRecordList article:first-child details label input';
   await tap('#tourRecordList article:first-child details summary');
   await tap(one);await has('#tourAnalyzeRecords','選択した1試合');
   await tap('#tourRecordPicker > details:nth-of-type(2) > summary');
   await select('#tourMaterialKind',3);await tap('#tourReadSavedPositions');await select('#tourMaterialChoice',1);
   await tap('#tourLinkMaterial');await has('#tourRecordStatus','練習局面を設定');
   await send('Page.reload');await tap('.tabs [data-tab=selection]');await tap('#tourContinueAnalysis');await tap('#tourReadRecords');
   await tap('#tourRegistryKey');await send('Input.insertText',{text:conf.key});await tap('#tourRegistryReconnect button');
   await tap('#tourRecordList article:first-child details summary');await tap(one);await tap('#tourAnalyzeRecords');
   await showTimeline();await has('#tourRecordTimeline','実戦そのものの再現ではありません');
   await has('#tourRecordTimeline','この局面から練習：未対応');
   const exported=await js(find('#tourEventReport')+'.value');assert.ok(exported&&!exported.includes(prior.id));
   await layout();
   await tap('#tourRecordTimeline a[href*="saved-practice-positions"]');
   await wait('location.pathname==="/app/team-battle"');
   await send('Page.reload');
   await wait('location.hash.includes("position=")');
   async function openHistory(){
    await wait(find('#key')+'?.getClientRects().length>0 || '+find('#practice-history')+'?.open');
    if(!await js(find('#practice-history')+'?.open')){
     // A cookie probe can briefly display the sign-in form during page boot.
     await wait('typeof busy==="boolean"&&!busy');
     await js(`(()=>{if(!document.querySelector('#practice-history').open){
       document.querySelector('#key').value=${JSON.stringify(conf.key)};
       document.querySelector('#login-form').requestSubmit();
     }})()`);
    }
    await wait(find('#practice-history')+'?.open');
    await js(`document.querySelector('#history-key').value=${JSON.stringify(conf.key)}`);
    await tap('#history-load');
   }
   await openHistory();await wait(find('#history-select')+'?.options.length===1');
   assert.equal(await js(find('#history-select')+'.value'),'native:'+prior.id);
   assert.equal(await js('!current'),true);
   await tap('#history-replay');await wait('current?.mode==="saved_tactical_replay"');
   assert.deepEqual(await js('current.observation'),prior.obs);
   assert.deepEqual(errors,[]);
   assert.ok(!calls.some(x=>x.includes('vertex')||x.includes('review')));
   await tap('#close');await wait('!current&&!busy');
   await js('location.hash="saved-practice-positions=&position=not-a-record"');
   await openHistory();await has('#history-status','別の局面は開きません');
   assert.equal(await js('!current'),true);
   console.log(width,'PASS linked stored Quick position, refresh, exact replay, missing does not fall back, no Vertex');
   return;
  }
  await tap('#tourRecordList article:first-child label input');
  await tap('#tourRecordList article:nth-child(2) details summary');await tap('#tourRecordList article:nth-child(2) details label input');
  await has('#tourAnalyzeRecords','選択した4試合');await layout();
  await tap('#tourAnalyzeRecords');await has('#tourEventSummary','2人・2編成・4試合');
  assert.equal(calls.filter(op=>op==='prepare-record-analysis').length,1);
  await layout();
  assert.match(await text('#tourEventSummary'),/対象：選択した試合のみ/);
  assert.match(await text('#tourEventSummary'),/実戦勝率の予測ではない/);
  await showTimeline();assert.match(await text('#tourRecordTimeline'),/先発 不明/);
  assert.match(await text('#tourRecordTimeline'),/この局面から練習：未対応/);
  assert.match(await text('#tourStepImprove'),/仮説/);
  assert.equal(await js('document.querySelectorAll("#tourRecordTimeline li").length'),4);
  assert.ok(await js(find('#tourRunEventAnalysis')+'.getClientRects().length'));
  assert.equal(await js(find('#tourRunEventAnalysis')+'.disabled'),true);
  assert.equal(starts.length,0);
  // Only the synthetic copy payload is needed. Keep the system clipboard untouched.
  await js('void Object.defineProperty(navigator,"clipboard",{value:{writeText:async value=>{window.testCopy=value}}})');
  await tap('#tourCopyEventAnalysis');
  await has('#tourEventAnalysisStatus','コピーしました');
  const raw=await js('window.testCopy');
  assert.doesNotMatch(raw,/Synthetic|1480|1481|roster_id|series_id/);
  const matches=JSON.parse(raw).observations.matches;
  assert.deepEqual(matches.map(m=>[m.roster,m.game,m.outcome]),
   [['R001',1,'loss'],['R001',2,'win'],['R001',3,'draw'],['R002',1,'win']]);
  console.log(width,'PASS saved-record selection and single anonymous analysis');
  if(cpEvidence){
   await tap('#tourPrepareCpEvidence');
   await has('#tourCpEvidenceStatus','同意後のVertex分析に計算根拠が入ります');
   const exportReport=JSON.parse(await js(find('#tourEventReport')+'.value'));
   assert.equal(exportReport.analysis.static?.id,'C004');
   assert.ok(exportReport.analysis.static.rows.some(r=>r.conditions.length===3));
   assert.ok(exportReport.analysis.static.rows.every(r=>r.sampled_count<=Math.min(5,r.candidate_count)));
   assert.doesNotMatch(JSON.stringify(exportReport),/Synthetic|level_override|opponent_index|own_builds|"cp"/);
   await tap('#tourCpEvidence details summary');await has('#tourCpEvidenceRows','実戦勝率ではありません');
   await layout();
   await js(`(()=>{
    window.recordVertexCount=0;
    window.originalRecordApi=api;
    const entry={id:'d'.repeat(32),created_at:'2026-12-18T06:00:00Z',observations:4,
                 opponent:[],private_alias:'選択した試合',record_selection:true};
    api=async(path,body,credential)=>{
     if(path==='tournament-analysis'&&body?.operation==='list-history'){
      window.recordHistoryQuery=body;
      return {entries:[entry],has_more:false};
     }
     if(path==='tournament-analysis'&&body?.operation==='read-history')return {...entry,
      analysis_record:{model:'gemini-4-hydrogen',event_report:{observations:{sample:{games:4}}},
                       analysis:{hypotheses:[]}}};
     if(path!=='tournament-analysis'||body?.operation!=='run-record-vertex-review')return window.originalRecordApi(path,body,credential);
     if(!body.consent||!body.digest||!body.cp_evidence_token||!Array.isArray(body.refs)||body.refs.length!==4||body.report||body.event_id)throw Error('invalid selected-record scope');
     window.recordVertexCount++;
     return {status:'complete',history_saved:true,analysis:{observations:['M001'],calculation_facts:['C004'],hypotheses:[
      {kind:'lead_pressure',evidence:['C004'],counterexamples:[],confidence:'limited'}]}};
    };
   })()`);
   await has('label[for="tourEventVertexConsent"]','選んだ4試合');
   assert.equal(await js('window.recordVertexCount'),0);
   await tap('#tourEventVertexConsent');await tap('#tourRunEventAnalysis');
   await tap('#tourEventAnalysisResults > details > summary');await has('#tourEventAnalysisResults','使われた対面計算を見る');
   await has('#tourEventVertexBudget','分析を履歴に保存しました');
   assert.equal(await js('window.recordVertexCount'),1);
   await select('#tourWorkflowEvent',1);
   await tap('#tourHistoryLink');
   await has('#tournamentHistoryEntries','選択した試合｜観測 4試合');
   assert.deepEqual(await js('window.recordHistoryQuery'),{operation:'list-history',page:0});
   await tap('#tournamentHistoryEntries ul button');
   await has('#tournamentHistoryDetail','保存済みの選択した試合の分析（4試合）');
   await js('api=window.originalRecordApi');

   // A changed ruleset invalidates the earlier stats and the clipboard snapshot.
   await js(`(()=>{const r=document.getElementById('partyRuleset');r.value='great_mega';r.dispatchEvent(new Event('change',{bubbles:true}));})()`);
   await has('#tourCpEvidenceStatus','対面を計算し直してください');
   assert.equal(JSON.parse(await js(find('#tourEventReport')+'.value')).analysis.static,null);
   assert.equal(await js(find('#tourPrepareCpEvidence')+'.disabled'),true);
   assert.ok(!calls.some(x=>x.includes('vertex')||x.includes('review')));
   await js(`(()=>{const r=document.getElementById('partyRuleset');r.value='cp1500-lv50';r.dispatchEvent(new Event('change',{bubbles:true}));})()`);
   await tap('#tourRecordPicker > details > summary');
   await select('#tourRecordDestination',1);await tap('#tourLinkRecords');await has('#tourRecordStatus','4試合の大会を設定');
   await select('#tourEventAnalysisScope',0);await select('#tourWorkflowEvent',1);
   await tap('#tourPrepareEventAnalysis');await has('#tourEventSummary','2人・2編成・4試合');
   await tap('#tourPrepareCpEvidence');await has('#tourCpEvidenceStatus','同意後のVertex分析に計算根拠が入ります');
   assert.equal(await js(find('#tourRunEventAnalysis')+'.disabled'),true);
   await js(`(()=>{
    const original=api;
    api=async(path,body,credential)=>{
     if(path!=='tournament-analysis'||body?.operation!=='run-event-vertex-review')return original(path,body,credential);
     if(!body.consent||!body.digest||!body.cp_evidence_token||body.report||body.refs)throw Error('unexpected evidence receipt');
     return {status:'complete',history_saved:false,analysis:{observations:[],calculation_facts:['C004'],hypotheses:[
      {kind:'lead_pressure',evidence:['C004'],counterexamples:[],confidence:'limited'}]}};
    };
   })()`);
   await tap('#tourEventVertexConsent');await tap('#tourRunEventAnalysis');
   await tap('#tourEventAnalysisResults > details > summary');await has('#tourEventAnalysisResults','使われた対面計算を見る');await has('#tourEventAnalysisResults','根拠の対面計算を見る');
   assert.ok(!calls.some(x=>x.includes('vertex')||x.includes('review')));
   console.log(width,'PASS CP-based native local analysis, anonymous output, rule-change invalidation and explicit consent UI');
   return;
  }

  if(hypothesis){
   // Exercise the UI with a fixed synthetic response inside this page. No
   // generation request reaches HTTP, the gateway, a provider or a ledger.
   await tap('#tourRecordPicker > details > summary');
   await select('#tourRecordDestination',1);await tap('#tourLinkRecords');await has('#tourRecordStatus','4試合の大会を設定');
   await select('#tourEventAnalysisScope',0);await select('#tourWorkflowEvent',1);
   await tap('#tourPrepareEventAnalysis');await has('#tourEventSummary','2人・2編成・4試合');
   assert.equal(await js(find('#tourEventReport')+'.value'),raw);
   assert.equal(await js(find('#tourRunEventAnalysis')+'.disabled'),true);
   await js(`(()=>{
    const original=api;
    api=async(path,body,credential)=>{
     if(path!=='tournament-analysis'||body?.operation!=='run-event-vertex-review')return original(path,body,credential);
     if(!body.consent||!body.digest||body.report||body.refs)throw Error('unexpected projection');
     return {status:'complete',history_saved:false,analysis:{hypotheses:[
      {kind:'lead_pressure',evidence:['M001'],counterexamples:['M004'],confidence:'limited'}]}};
    };
   })()`);
   await tap('#tourEventVertexConsent');await tap('#tourRunEventAnalysis');
   await tap('#tourEventAnalysisResults > details > summary');
   await has('#tourEventAnalysisResults','反例を検証');
   await tap('#tourEventAnalysisResults > details > button:nth-of-type(2)');
   await has('#tourEventPracticeCards','AI仮説「先発への圧力」の反例');
   await has('#tourEventPracticeCards','選出3体を確認できない');
   assert.equal(comparisons.length,0);
   await tap('#tourEventAnalysisResults > details > button:first-of-type');
   await has('#tourEventPracticeCards','AI仮説「先発への圧力」の根拠');
   console.log(width,'PASS synthetic hypothesis and incomplete counterexample, no generation HTTP');
  }else if(evidence){
   await tap('#tourRecordPicker > details:nth-of-type(2) > summary');
   await select('#tourMaterialKind',2);await tap('#tourLinkMaterial');await has('#tourRecordStatus','分析の控えを設定');
   await select('#tourMaterialKind',1);await tap('#tourLinkMaterial');await has('#tourRecordStatus','パーティの控えを設定');
   await select('#tourMaterialKind',0);
   await tap('#tourVideoLabel');await send('Input.insertText',{text:'Local bookmark'});
   await tap('#tourVideoSecond');await send('Input.insertText',{text:'73'});
   await tap('#tourLinkMaterial');await has('#tourRecordStatus','動画メモを設定');
   await tap('#tourUnlinkMaterial');await has('#tourRecordStatus','動画メモを解除');
   await select('#tourMaterialChoice',1);await tap('#tourLinkMaterial');await has('#tourRecordStatus','動画メモを設定');
   await tap('#tourReadRecords');await wait('!document.querySelector("#tourReadRecords").disabled');
   await tap('#tourAnalyzeRecords');await showTimeline();await has('#tourRecordTimeline','Local bookmark（73秒）');
   assert.equal((await text('#tourRecordTimeline')).match(/Local bookmark/g)?.length,4);
   await has('#tourRecordTimeline','パーティの控え');await has('#tourRecordTimeline','分析の控え');
   await tap('#tourRecordTimeline li:first-child details > summary');
   await has('#tourRecordTimeline','保存時の観測');
   assert.equal(await js(find('#tourEventReport')+'.value'),raw);
   await layout();console.log(width,'PASS video bookmark, party, analysis, reattach, reload, private metadata excluded');
   await showTimeline();await tap('#tourRecordTimeline article:first-of-type li:first-child button');
  }
  if(evidence){
   const box='#tourEventPracticeCards article:first-child .tour-winning-line';
   const pick=(g,n)=>box+' fieldset:nth-of-type('+g+') label:nth-of-type('+n+') select';
   await has(box,'仮定条件を固定して比較');
   await has(box+' .tour-evidence-strip','観測 M001');
   await has(box+' .tour-evidence-strip','集計版');
   await has(box,'この局面から練習：未対応');
   for(const [i,n] of [1,3,4].entries())await select(pick(1,i+1),n);
   for(const [i,n] of [4,3,1].entries())await select(pick(2,i+1),n);
   assert.equal(await js(find(pick(3,1))+'.disabled'),true);
   const known=require('./fixtures/strategy_rows.json').slice(0,3).sort((a,b)=>a.species.localeCompare(b.species));
   await select(pick(3,2),1);await select(pick(3,3),2);
   const run=box+' > button';
   await tap(run);assert.equal(comparisons.length,0);
   for(const [i,row] of known.entries())for(const [j,k] of ['atk','def','hp','level'].entries()){
    const input=box+' fieldset:nth-of-type(4) div:nth-of-type('+(i+1)+') label:nth-of-type('+(j+1)+') input';
    await tap(input);await send('Input.insertText',{text:String(row[k])});
   }
   await tap(box+' input[type=checkbox]');await tap(run);
   await has(box,'0案計算済み・2案未計算');await has(box,'時間切れ');
   await has(box,'未計算（時間切れ）・優劣不明');
   assert.equal(await js('document.querySelectorAll("'+box+' div button").length'),0);
   assert.equal(comparisons.length,1);await layout();
   // Preserve the same opponent and explicit IV/levels. Change only our selection.
   for(const [i,n] of [1,2,6].entries())await select(pick(1,i+1),n);
   for(const [i,n] of [6,2,1].entries())await select(pick(2,i+1),n);
   await tap(run);await has(box,'2案計算済み・0案未計算');await has(box,'両方が敗北');
   assert.deepEqual(comparisons[1].cases,comparisons[0].cases);
   await has(box+' .tour-evidence-meta','検証ID');
   await has(box+' .tour-evidence-meta','実戦勝率ではない');
   await has(box+' .tour-resume-gap','この局面から練習：未対応');
   await has(box+' .tour-resume-gap','交代時計');
   await has(box+' .tour-resume-gap','乱数');
   assert.ok(await js('document.querySelectorAll("'+box+' .tour-tactical-timeline li").length>=2'));
   await has(box+' .tour-computed-conditions','交代まで');
   await has(box+' .tour-computed-conditions','公開HP帯');
   await has(box+' .tour-computed-conditions','終局');
   assert.doesNotMatch(await text(box+' .tour-computed-conditions'),/相手.*HP \d+\/\d+/);
   const hold=box+' .tour-computed-conditions + button';
   await tap(hold);await has(box,'温存 ｜ 通常技');
   await has(box,'温存比較ID');
   await has(box,'分岐点');
   await has(box,'標準 終局');
   await has(box,'温存 終局');
   await has(box,'直接再開は未対応');
   assert.deepEqual(comparisons[2],{...comparisons[1],policy:'native-self-hold-first-charge-once-v1'});
   await layout();assert.deepEqual(errors,[]);
   await has(box,'Bの条件で最初から対戦');await has(box,'温存 ｜ 通常技 → 勝ち');
   await tap(box+' .tour-computed-conditions ~ button:nth-of-type(3)');
   await sleep(500);await wait('location.pathname==="/app/team-battle"');
   await has('body','選出の仮の相手を設定しました');
   assert.deepEqual(await js('quickOwnSlots.map(m=>m.species)'),comparisons[1].candidates[1].members.map(m=>m.species));
   assert.deepEqual(await js('quickCpuSlots.map(m=>m.species)'),comparisons[1].cases[0].members.map(m=>m.species));
   assert.deepEqual(errors,[]);
   assert.ok(!calls.some(x=>x.includes('vertex')||x.includes('review')));
   assert.equal(realStarts.length,0);
   // Start only by tapping, then use the real engine's legal actions to exercise
   // a decisive result. Deliberately concede tempo and decline shields.
   if(!process.argv.includes('--finish-ko'))return;
   await tap('#quick-start');
   await wait('current?.status==="battle"&&!busy');
   assert.equal(realStarts.length,1,'explicit start only');
   assert.deepEqual(realStarts[0].own_members.map(m=>m.species),comparisons[1].candidates[1].members.map(m=>m.species));
   const actual=await js(`(async()=>{
    pausedAt=performance.now();stopBattleClock();
    const outcomes=new Set(['self_ko_win','opponent_ko_win','simultaneous_ko']);
    const id=current.battle_id; let ticks=0;
    while(current.status==='battle'&&ticks++<220){
      const legal=current.observation.legal_actions;
      const action=['shield_no','wait','fast'].find(x=>legal.includes(x))||legal.find(x=>x.startsWith('switch_'));
      if(!action)throw Error('no legal action at '+ticks);
      const next=await api(route+'step',{battle_id:id,revision:current.revision,action});
      if(next.revision<=current.revision)throw Error('revision did not advance');
      current=next;
    }
    const result=current.result?.outcome;
    render();return {id,ticks,status:current.status,result,ko:outcomes.has(result)};
   })()`);
   assert.equal(actual.result,'opponent_ko_win',JSON.stringify(actual));
   assert.equal(actual.status,'terminated');
   await tap('#review');
   await has('#review-output','同じCPUと乱数で');
   const summary=await text('#review-output');
   assert.match(summary,/実際：敗北|より良い結果を確認できませんでした/);
   await tap('#rematch'); await wait('current?.status==="battle"&&!busy');
   assert.equal(await js('current.battle_id'),actual.id);
   assert.equal(realStarts.length,1);
   assert.equal(await js('document.querySelector("#timeout-review-note").hidden'),true);
   assert.deepEqual(errors,[]);
   console.log(width,'PASS analysis → genuine fight → result → reflection → rematch',actual.result,actual.ticks,summary.slice(0,120));

   return;
  }
  fault=true;await tap('#tourAnalyzeRecords');await has('#tourEventAnalysisStatus','前回この条件');
  assert.equal(await js(find('#tourEventReport')+'.value'),raw);
  await showTimeline();await tap('#tourRecordTimeline article:first-of-type li:first-child button');
  await has('#tourEventPracticeCards','観測済みの対戦から');await layout();
  for(const order of [[1,0,2],[0,1,2]]){
   await tap('#tourEventPractice0');
   for(const n of order)await tap('#practicePick .tools button:nth-child('+(n+1)+')');
   await tap('#practicePick > button');await has('#practiceReview','選出の振り返り');
   await layout();
  }
  assert.deepEqual(starts.map(x=>x.practice_slots),[[1,0,2],[0,1,2]]);
  assert.deepEqual(starts[0].opponents,starts[1].opponents);
  assert.equal(starts[0].opponents.length,6);
  await tap('#tourRecordPicker > details > summary');
  await select('#tourRecordDestination',1);await tap('#tourLinkRecords');await has('#tourRecordStatus','4試合の大会を設定');
  await tap('#tourReadRecords');await has('#tourRecordList','Synthetic Cup A');
  await has('#tourRecordCount','4試合を選択');
  await select('#tourRecordDestination',2);await tap('#tourLinkRecords');await has('#tourRecordList','Synthetic Cup B');
  await tap('#tourUnlinkRecords');await has('#tourRecordStatus','解除しました');
  assert.doesNotMatch(await text('#tourRecordList'),/Synthetic Cup/);
  await tap('#tourLinkRecords');await has('#tourRecordList','Synthetic Cup B');
  await select('#tourEventAnalysisScope',0);await select('#tourWorkflowEvent',2);
  await tap('#tourPrepareEventAnalysis');await has('#tourEventSummary','2人・2編成・4試合');
  assert.equal(await js(find('#tourEventReport')+'.value'),raw);
  await send('Page.reload');
  await sleep(500);
  await tap('.tabs [data-tab=selection]');await tap('#tourContinueAnalysis');await tap('#tourReadRecords');
  await has('#tourRecordStatus','一覧だけを復元');
  assert.equal(http.at(-1),401);
  assert.equal(await js('document.querySelectorAll("#tourRegistryReconnect").length'),1);
  const at=calls.length;
  await tap('#tourRecordPicker #tourRegistryKey');
  await send('Input.insertText',{text:conf.key});await tap('#tourRecordPicker #tourRegistryReconnect button');
  await has('#tourRecordStatus','復元しました');
  assert.deepEqual(calls.slice(at),['list-records']);
  assert.equal(await js(find('#tourRegistryKey')+'.value'),"");
  assert.equal((await text('#tourRecordList')).match(/Synthetic Cup B/g)?.length,2); // two opponent cards; individual games are inside disclosures.
  await has('#tourRecordCount','0人・0試合を選択中');await layout();
  console.log(width,'PASS real 401 after reload, inline form, one read, 4 links restored');
  await tap('#tourRecordList article:first-child label input');
  await tap('#tourRecordList article:nth-child(2) details summary');await tap('#tourRecordList article:nth-child(2) details label input');
  await tap('#tourAnalyzeRecords');await has('#tourEventSummary','2人・2編成・4試合');
  const beforeLimit=await js(find('#tourEventReport')+'.value');
  assert.deepEqual(JSON.parse(beforeLimit).observations,JSON.parse(raw).observations);
  // Real gateway, no stub or budget changes. Only explicit reads up to first rejection.
  for(let i=0;i<19&&http.at(-1)!==429;i++){
   await tap('#tourReadRecords');await wait('!document.querySelector("#tourReadRecords").disabled');
  }
  assert.equal(http.at(-1),429);
  // RateBudget starts at 18 and continuously refills during the two reviews.
  const accepted=http.filter(x=>x===200).length;
  assert.ok(accepted>=18);
  await has('#tourRecordStatus','1分間に18回');await has('#tourRecordStatus','自動再送はしません');
  const stopped=calls.length;await sleep(1200);assert.equal(calls.length,stopped);
  assert.equal(await js(find('#tourEventReport')+'.value'),beforeLimit);
  await has('#tourRecordCount','4試合を選択');
  console.log(width,'PASS real 429 after',accepted,'accepted, selection and report intact, no retry');
  await layout();assert.deepEqual(errors,[]);
  assert.ok(!calls.some(x=>x.includes('vertex')||x.includes('review')));
  console.log(width,'PASS 6/36/15 -> 2/4, copy, 502, timeline, practice x2 + review, link/move/unlink, event regression, no overflow',calls.length);
 }catch(e){
  console.error(width,e.message,errors,calls,'statuses',http,'browser exit',browser?.exitCode,'diagnostics',[...startup]);
  if(ws?.readyState===1&&calls.length)console.error((await send('Runtime.evaluate',{expression:'[...document.querySelectorAll("#status,#tourRecordStatus,#tourEventAnalysisStatus,#tourNotice,#tourVideoConsultStatus,#tourVideoTeamStatus,#tourVideoStreamStatus,#tourVideoMessage,#tourEventPracticeCards [role=status]")].map(e=>e.innerText).slice(0,10)',returnByValue:true})).result.value);
  throw e;
 }finally{
  if(send&&ws.readyState===1)await send('Browser.close',{},null).catch(()=>{});
  ws?.close();browser?.kill();server.kill();
 }
}
(async()=>{
 const selected=process.argv.slice(2).filter(x=>x!=='--linked-practice'&&x!=='--cp-evidence').filter(x=>x!=='--direct-p1').filter(x=>x!=='--evidence'&&x!=='--hypothesis'&&x!=='--finish-ko');
 assert.ok(!selected.length||selected.length===1&&['320','390'].includes(selected[0]));
 for(const width of selected.length?selected.map(Number):[320,390])await scenario(width);
})().catch(e=>{console.error(e);process.exitCode=1;});
