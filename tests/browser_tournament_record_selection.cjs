'use strict';
// Local-only CDP smoke. Node 22+, installed Chromium, no package downloads.
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {setTimeout:sleep}=require('node:timers/promises');
const linked=process.argv.includes('--linked-practice');
const reviewSwitch=process.argv.includes('--review-switch');
const reconnect=process.argv.includes('--review-reconnect');
const integrity=process.argv.includes('--review-integrity');
const reviewRoles=integrity||reconnect||process.argv.includes('--review-roles');
const bo3=process.argv.includes('--bo3');
const matchReview=bo3||reviewRoles||reviewSwitch||process.argv.includes('--match-review');
const reviewEdges=process.argv.includes('--review-corrections');
const p1=process.argv.includes('--direct-p1');
const consultation=process.argv.includes('--consultation');
const {createHash}=require('node:crypto');
const cpEvidence=process.argv.includes('--cp-evidence');
const hypothesis=process.argv.includes('--hypothesis');
const roles=reviewRoles||process.argv.includes('--roles');
const evidence=roles||process.argv.includes('--evidence')||hypothesis||cpEvidence;
const videoVisual=!!process.env.TEST_VIDEO_VISUAL;
const videoR01=process.env.TEST_VIDEO_R01;
const videoEntry=process.env.TEST_VIDEO_ENTRY;
const videoLarge=process.env.TEST_VIDEO_LARGE;
const videoWide=!!process.env.TEST_VIDEO_WIDE;
const wideVideo=videoR01||process.env.TEST_VIDEO_TURNS||videoWide;
if(videoVisual)assert.ok(process.env.TEST_VIDEO_STREAM&&!process.env.TEST_VIDEO_GAP&&!videoWide,
 'TEST_VIDEO_VISUAL requires TEST_VIDEO_STREAM pointing to the synthetic two-game playlist');
const browserPath=process.env.STRATEGY_CHROMIUM_PATH||(process.platform==='win32'?
 'C:/Program Files/Google/Chrome/Application/chrome.exe':'/usr/bin/chromium');
const fixture=String.raw`
import json,os,runpy
from pathlib import Path
from pvpoke_tournament_registry import TournamentRegistry
from pvpoke_tournament_ai import server_actor
gm=json.loads(Path("tests/fixtures/strategy_gamemaster.json").read_text(encoding="utf8"))
if os.environ.get("PARTY_TEST_SINGLE_CHARGED")=="1":
    mono=json.loads(Path("tests/fixtures/strategy_pyukumuku.json").read_bytes())
    gm["pokemon"].append(mono["pokemon"])
if os.environ.get("PARTY_TEST_CP_EVIDENCE")=="1":
    gm["pokemon"].extend(json.loads(Path("tests/fixtures/cramorant_snapshot.json").read_bytes())["pokemon"])
cat=dict(ready=True,species={p["speciesId"]:p for p in gm["pokemon"]})
db=TournamentRegistry(Path(os.environ["PVP_TOURNAMENT_AI_STORAGE_DIR"]),lambda:cat)
actor=server_actor(private_root_key=True)
def call(operation,**kw):
    result=db.request(actor,dict(operation=operation,**kw))
    assert not result.get("errors"),result
    return result
rows=json.loads(Path("tests/fixtures/strategy_rows.json").read_text(encoding="utf8"))[:6]
if os.environ["PARTY_TEST_NATIVE_BATTLE"]=="1":
    # Keep the opponent's original six. The bulky mirror has no completed
    # reference trial, so it cannot demonstrate a measured role difference.
    own_rows=list(rows)
    if os.environ.get("PARTY_TEST_SINGLE_CHARGED")=="1":
        own_rows[1]=mono["member"]
    from pvpoke_party_backend import PartyBuilder
    PartyBuilder(Path(os.environ["PVP_ARCHIVE_DIR"])).save_party(dict(name="Explicit synthetic levels",
        ruleset="cp1500-lv50",members=[dict(r,level_override=r["level"]) for r in own_rows]))
if os.environ.get("PARTY_TEST_CP_EVIDENCE")=="1":
    rows[5]=dict(species="cramorant",fast="PECK",charged1="DIVE",charged2="FLY")
names=["Synthetic "+str(i+1) for i in range(6)]
def cp_label(row,i):
    import re
    from pvpoke_mega import compute_cp
    if os.environ.get("TEST_VIDEO_REVIEW") or os.environ.get("TEST_VIDEO_STREAM") or os.environ.get("TEST_VIDEO_R01") or os.environ.get("TEST_VIDEO_LARGE"):
        return str(row["cp"])
    if os.environ.get("PARTY_TEST_CP_EVIDENCE")!="1":
        return str(1480+i)
    if row["species"]=="cramorant":
        return "1500"
    text=Path("vendor/pvpoke/src/js/pokemon/Pokemon.js").read_text(encoding="utf8")
    cpms=[float(x) for x in re.search(r'var\s+cpms\s*=\s*\[([^\]]+)\]',text)[1].split(',')]
    pokemon=next(p for p in gm["pokemon"] if p["speciesId"]==row["species"])
    return str(compute_cp(pokemon["baseStats"],{"attack":row["atk"],"defense":row["def"],"hp":row["hp"]},5.0,cpms))
rosters="\n".join(",".join([n]+["|".join([p["species"],p["fast"],p["charged1"],p["charged2"],cp_label(p,i)]) for p in rows]) for i,n in enumerate(names))
for i in range(2):
    saved=call("import-rosters",csv=rosters,preview=False)
    assert len(saved["saved"])==6
outcomes=["loss","win","win" if os.environ.get("PARTY_TEST_MATCH_REVIEW")=="1" else "draw","?"]
games="\n".join(",".join([names[i],str(i+1),str(j+1),rows[i]["species"] if i!=1 and not (i==0 and j==0 and os.environ.get("PARTY_TEST_UNKNOWN_LEAD")=="1") else "?",
    rows[(i+1)%6]["species"],rows[(i+2)%6]["species"],outcomes[(i+j)%4]]) for i,n in enumerate([3,3,3,2,2,2]) for j in range(n))
if os.environ.get("TEST_VIDEO_REVIEW") or os.environ.get("TEST_VIDEO_STREAM") or os.environ.get("TEST_VIDEO_R01") or os.environ.get("TEST_VIDEO_LARGE"):
    games="\n".join(",".join([names[i],str(i+1),str(j+1),*[rows[k]["species"] for k in (2,3,5)],"loss"])
                    for i,n in enumerate([3,3,3,2,2,2]) for j in range(n))
for i in range(2):
    assert call("import-games",csv=games,preview=False)["counts"]["valid"]==15
event_b=call("save-event",name="Synthetic Cup B",date="2026-12-12")["event"]["event_id"]
event_a=call("save-event",name="Synthetic Cup A",date="2026-12-11")["event"]["event_id"]
if os.environ.get("PARTY_TEST_REVIEW_EDGES")=="1":
    header="相手名,編成ID,大会ID,セット番号,試合番号,先発,控え1,控え2,勝敗"
    rid=next(x["rosters"][0]["id"] for x in call("list-opponents")["opponents"] if x["name"]==names[-1])
    records=[",".join([names[-1],rid,"legacy-private-event-156","61",str(j),*[p["species"] for p in rows[:3]],"win"]) for j in [1,2]]
    call("import-games",csv="\n".join([header,*records]),preview=False)
if os.environ.get("PARTY_TEST_P1")=="1" or os.environ.get("PARTY_TEST_CONSULTATION")=="1":
    records=call("list-records")
    call("link-records",event_id=event_a,refs=[r["ref"] for r in records["records"]])
if os.environ.get("PARTY_TEST_P1")=="1":
    first=records["rosters"][0]
    reversed_roster=call("save-roster",opponent_id=first["opponent_id"],name=first["name"],slots=list(reversed(first["slots"])))
    revised=call("save-roster",opponent_id=first["opponent_id"],name=first["name"],slots=[dict(first["slots"][0],cp=1498),*first["slots"][1:]])
    distinct=call("save-roster",name=first["name"],slots=first["slots"])
    for r,event in [(reversed_roster,event_b),(revised,event_b),(distinct,None)]:
        call("save-game",roster_id=r["roster_id"],event_id=event,lead=None,bench=[1,2],outcome=None)
if os.environ.get("PARTY_TEST_INTEGRITY")=="1":
    import pvpoke_tournament_roles as roles
    from unittest.mock import patch
    compare=roles.compare
    fault=Path(os.environ["PVP_ARCHIVE_DIR"])/"fault"
    def injected(scope,payload,*args,**kwargs):
        mode=fault.read_text() if fault.exists() else ""
        if mode=="hold" and "discard_review" in payload:
            # The real worker has reserved the shared compute slot here.
            import time
            fault.with_name("reserved").touch()
            deadline=time.monotonic()+8
            while fault.read_text()=="hold":
                if time.monotonic()>=deadline:
                    raise TimeoutError("discard not released")
                time.sleep(.01)
        if mode=="restart":
            roles._REVIEWS.clear()
        if mode=="engine":
            with patch.object(roles.dynamic,"engine_revision",return_value="updated"):
                return compare(scope,payload,*args,**kwargs)
        return compare(scope,payload,*args,**kwargs)
    roles.compare=injected
if os.environ.get("PARTY_TEST_CONSULTATION")=="1":
    os.environ["PVP_API_KEY"] = "fixture-" + "x"*32
    import pvpoke_mcp_remote as gateway
    class BrowserBudget(gateway.RateBudget):
        # Accelerate the interval in the multi-step browser test. The HTTP
        # test exercises the actual 18-request bucket and returns 429.
        def allow(self, name, count, seconds):
            return super().allow(name, count, 4 if name=="tournament-ai-entry" else seconds)
    gateway.RATE_BUDGET=BrowserBudget()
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
// Optional Playwright regression with real loopback gateway, registry and worker.
async function reviewIntegrity(conf,folder,width){
 const browser=await require('playwright').chromium.launch({executablePath:browserPath,headless:true});
 try{
  const ctx=await browser.newContext({viewport:{width,height:844},isMobile:true,hasTouch:true});
  const page=await ctx.newPage(),loc=s=>page.locator(s),tap=s=>loc(s).first().tap();
  page.setDefaultTimeout(12000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.name));
  let limit=false,runs=0,lookups=0,lookup;
  const reserved=async()=>{
   const end=Date.now()+6000;
   while(!fs.existsSync(path.join(folder,'reserved'))){
    assert.ok(Date.now()<end,'discard did not reserve the worker');
    await sleep(10);
   }
  };
  await page.route('**/*',async route=>{
   const req=route.request();
   if(new URL(req.url()).origin!==conf.url)return route.abort();
   if(req.url().endsWith('/selection-roles')){
    const body=req.postDataJSON();
    if(body.review_ref){runs++;if(runs===2)await reserved();}
    if(body.review_refs){lookups++;lookup=body;}
    if(limit&&!body.discard_review)return route.fulfill({status:429,json:{error:'limited'}});
   }
   return route.continue();
  });
  await page.addInitScript(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.copied=t;}}}));
  await page.goto(conf.url+'/app/party');
  await loc('#key').fill(conf.key);await tap('#login');await tap('#partyLibraryOpen');
  const party=await loc('#saved option').evaluateAll(os=>os.find(o=>o.text.includes('Explicit synthetic levels')).value);
  await loc('#saved').selectOption(party);await tap('#load');
  await loc('#partyLibraryMessage').filter({hasText:'読み込みました'}).waitFor();
  await tap('#partyLibraryClose');await tap('.tabs [data-tab=selection]');await tap('#tourContinueAnalysis');
  const open=async()=>{
   const rows=loc('#tourRecordList article:first-child details').first();
   if(!await rows.evaluate(e=>e.open))await rows.locator('summary').first().tap();
   await rows.locator('.tour-record-review-entry').nth(1)
    .getByRole('button',{name:/振り返りを開く$/}).tap();
   await loc('#tourReviewConsult').filter({hasText:'2戦目'}).waitFor();
  };
  const run=async(hold=false)=>{
   const result=page.waitForResponse(r=>r.url().endsWith('/selection-roles')&&r.request().postDataJSON().review_ref);
   await tap('#tourReviewRoles .role-run');
   if(hold){
    try{
     await reserved();
     // An independent lookup must still see the worker's real busy response.
     const status=await page.evaluate(body=>api('team-battle/selection-roles',body)
      .then(()=>200,e=>e.status),lookup);
     assert.equal(status,409);
     if(runs>1)assert.fail('early comparison HTTP '+(await result).status());
     assert.ok(await loc('#tourReviewRoles .role-run').isDisabled());
    }finally{fault('');}
   }
   const reply=await result;
   assert.equal(reply.status(),limit?429:200);
   await loc('#tourReviewRoles .role-run:enabled').waitFor();
   if(!limit){
    const ticket=(await reply.json()).review_ticket;
    assert.ok(ticket);
    return ticket;
   }
  };
  const consult=async()=>{
   await tap('#tourReviewConsult');
   assert.equal(await loc('#tourCopy-simulation').isChecked(),false);
   await tap('#tourCopy-simulation');
  };
  const copy=async()=>{
   await page.evaluate(()=>{window.copied=null;});
   await tap('#tourReviewCopy');
   if(limit){
    await loc('.tour-match-review [role=status]').filter({hasText:'試合は保存済み'}).waitFor();
    assert.equal(await page.evaluate(()=>window.copied),null);
    assert.ok(await loc('#tourCopy-simulation').isChecked());
    return;
   }
   await page.waitForFunction(()=>!!window.copied);
   return page.evaluate(()=>JSON.parse(window.copied).trials[0]);
  };
  const back=()=>tap('.tour-match-review header .trv-header-nav > button:first-child');
  const fault=mode=>fs.writeFileSync(path.join(folder,'fault'),mode);
  await open();await tap('#tourReviewCompareRoles');const first=await run();await consult();
  const good=await copy();assert.ok(good.completed>0);
  limit=true;await copy();limit=false;
  assert.deepEqual(await copy(),good);
  fault('engine');assert.equal((await copy()).uncomputed,'no_current_comparison');
  fault('');assert.deepEqual(await copy(),good);
  const cookies=await ctx.cookies();
  await page.evaluate(()=>api('session',{}));
  assert.equal((await copy()).uncomputed,'no_current_comparison');
  await ctx.addCookies(cookies);
  assert.deepEqual(await copy(),good);
  assert.equal(lookups,7);assert.equal(runs,1);
  await back();
  await tap('#tourReviewRoles .role-review > summary');
  const memo=loc('#tourReviewRoles textarea').first();
  await memo.fill('keep this note');
  fault('hold');
  const next=await run(true);
  assert.ok(first!==next);
  assert.equal(await memo.inputValue(),'keep this note');
  await consult();
  fault('restart');assert.equal((await copy()).uncomputed,'no_current_comparison');fault('');
  await back();
  if(width===320)await tap('#tourReviewRoles .role-swap');
  else await loc('#tourReviewRoles .role-direction + * select').last().selectOption('5');
  await back();await open();await consult();
  assert.equal((await copy()).uncomputed,'no_current_comparison');
  assert.equal(lookups,9);assert.equal(runs,2);
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  assert.deepEqual(errors,[]);
  console.log(width,'PASS role integrity, 429, scope, engine, restart and edited plan');
 }finally{await browser.close();}
}
async function scenario(width,checkBo3=false){
 const folder=fs.mkdtempSync(path.join(os.tmpdir(),'record-selection-'));
 const env={...process.env,HOME:folder,USERPROFILE:folder,PVP_ARCHIVE_DIR:folder,TASK34_APPROVED_DATA_DIR:roles?(process.env.TASK34_APPROVED_DATA_DIR||''):'',
  PVP_TOURNAMENT_AI_STORAGE_DIR:folder,PVP_TOURNAMENT_AI_ENABLED:'0',PVP_TEAM_BATTLE_ENABLED:'1',PARTY_TEST_NATIVE_BATTLE:(checkBo3||evidence||linked||reviewSwitch)?'1':'0',
  ...(reviewRoles||reviewSwitch?{PVP_TACTICAL_B05_ENABLED:'1',PARTY_TEST_B05_SELECTED:'1'}:{}),
  PARTY_TEST_CP_EVIDENCE:cpEvidence||reviewSwitch?'1':'0',PARTY_TEST_P1:p1?'1':'0',PARTY_TEST_MATCH_REVIEW:matchReview?'1':'0',PARTY_TEST_REVIEW_EDGES:reviewEdges?'1':'0',
  PARTY_TEST_SINGLE_CHARGED:roles?'1':'0',PARTY_TEST_UNKNOWN_LEAD:matchReview&&!reviewRoles&&!reviewSwitch?'1':'0',
  ...(reviewRoles&&process.env.TASK34_APPROVED_DATA_DIR?{PVP_TACTICAL_B06_ENABLED:'1'}:{}),
  ...(linked?{PVP_QUICK_POSITION_HISTORY_ENABLED:'1',PVP_TACTICAL_TRIAL_ENABLED:'0',PVP_TACTICAL_FIXED_LESSONS_ENABLED:'0'}:{})};
 env.PARTY_TEST_INTEGRITY=integrity?'1':'0';
 env.PARTY_TEST_CONSULTATION=consultation?'1':'0';
 if(videoVisual)env.PARTY_TEST_WINDOWS_WORK=path.join(folder,'strategy');
 const server=launch(folder,'python',['-X','utf8','-B','-c',fixture],{env,windowsHide:true,stdio:['ignore','pipe','inherit']});
 let browser,ws,send,session,fault=false,shortPage=p1,denyBudget=false,limitWhole=false;
 const mockedRuns=[], lostCorrectionResponses=new Set();
 const lostAnswers=new Set(), delayedHistory=new Set();let limitAnswer=false, holdHistory=false, priorFailure=0, delayedReply;
 let onlyOpponent;
 let roleRequests=0,restoreRequests=0,rejectCopy=false;
 const reverseRequests=[],reflectionIds=[];
 const priorityCards=[
  {match_id:'M001',opponent:'Synthetic 2',round_label:'架空ラウンド',game:1,issues:['lead_pressure','shield_draw']},
  {match_id:'M999',opponent:'範囲外ダミー',game:3,issues:['switch_timing']},
 ];
 const savedHistory={id:'e'.repeat(32),created_at:'2026-12-18T07:45:00Z',observations:12,opponent:[],private_alias:'選択した試合',record_selection:true};
 const calls=[],errors=[],starts=[],realStarts=[],startup=new Set(),http=[],comparisons=[],videoRequests=[];
 let recordingListFailure=0,holdRecordingList=false,heldRecordingList=null;
 let sceneReadFailure=0,holdSceneRead=false,heldSceneRead=null,alternateSceneOwner=false;
 let holdRecordingOpponents=false,heldRecordingOpponents=null;
 let switchRecordingOwner=false;
 const recordingListRequests=[];
 let closing=false;
 try{
  const conf=JSON.parse(await firstLine('Python fixture',server,server.stdout,/^(\{.*\})\r?\n/));
  assert.match(conf.url,/^http:\/\/127\.0\.0\.1:\d+$/);
  console.log(width,'Python fixture ready');
  if(integrity)return await reviewIntegrity(conf,folder,width);
  browser=launch(folder,browserPath,['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check',
   ...(process.platform==='win32'?[]:['--no-sandbox']),'--disable-dev-shm-usage','--disable-breakpad','--disable-crash-reporter',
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
   pending.set(id,res=>{
    clearTimeout(timer);
    if(!res.error)return ok(res.result);
    if(closing&&method.startsWith('Fetch.')&&/browser closed|Invalid InterceptionId/.test(res.error.message))return ok();
    bad(Error(method+' '+res.error.message));
   });
   ws.send(JSON.stringify({id,method,params,sessionId:sessionId||undefined}));
  });
  ws.onmessage=({data})=>{
   const {id,method,params,...msg}=JSON.parse(data);
   if(id){pending.get(id)?.(msg);pending.delete(id);return;}
   if(method==='Inspector.targetCrashed'||method==='Target.detachedFromTarget')console.log(method);
   if(method==='Runtime.exceptionThrown')errors.push(params.exceptionDetails.exception?.description);
   if(method==='Network.responseReceived'&&params.response.url.endsWith('/app-api/tournament-analysis'))http.push(params.response.status);
   if(method!=='Fetch.requestPaused'||closing)return;
   const {requestId,request}=params;
   if(!request.url.startsWith(conf.url+'/')){
    errors.push('non-local request');return void send('Fetch.failRequest',{requestId,errorReason:'BlockedByClient'});
   }
   if(request.url.endsWith('/app-api/tournament-analysis')){
    if(consultation&&params.responseStatusCode&&delayedHistory.delete(requestId)){
     assert.equal(params.responseStatusCode,200);
     delayedReply=requestId;return;
    }
    if(consultation&&params.responseStatusCode&&lostAnswers.delete(requestId)){
     assert.equal(params.responseStatusCode,200);
     return void send('Fetch.fulfillRequest',{requestId,responseCode:502,body:''});
    }
    if(matchReview&&params.responseStatusCode&&lostCorrectionResponses.delete(requestId)){
     assert.equal(params.responseStatusCode,200);
     return void send('Fetch.fulfillRequest',{requestId,responseCode:502,body:''});
    }
    const payload=JSON.parse(request.postData),action=payload.operation;calls.push(action);
    if(process.env.TEST_VIDEO_SCENE&&action==='read-video-scene'){
     if(holdSceneRead){holdSceneRead=false;heldSceneRead=requestId;return;}
     if(sceneReadFailure){
      const responseCode=sceneReadFailure;sceneReadFailure=0;
      return void send('Fetch.fulfillRequest',{requestId,responseCode,body:''});
     }
     if(alternateSceneOwner){
      alternateSceneOwner=false;
      assert.equal(Object.entries(request.headers).find(([name])=>name.toLowerCase()==='authorization')?.[1],
       'Bearer synthetic-alternate-owner');
      const data={source_us:1250000,file_us:1250000,observation_us:1000000,quality:'ok',
       asset:'0'.repeat(64),observed:[800,700,200,300],broadcast:false};
      const body=Buffer.from(JSON.stringify(data)).toString('base64');
      return void send('Fetch.fulfillRequest',{requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'}],body});
     }
    }
    if(videoEntry==='failures'&&action==='list-opponents'&&holdRecordingOpponents){
     holdRecordingOpponents=false;heldRecordingOpponents=requestId;return;
    }
    if((videoEntry==='failures'||videoEntry==='auth')&&action==='list-records'){
     recordingListRequests.push(payload);
     if(switchRecordingOwner){
      switchRecordingOwner=false;
      assert.equal(Object.entries(request.headers).find(([name])=>name.toLowerCase()==='authorization')?.[1],
       'Bearer synthetic-alternate-owner');
      assert.equal(payload.opponent_id,undefined);assert.equal(payload.event_id,undefined);
      const body=Buffer.from(JSON.stringify({records:[],rosters:[],events:[
       {event_id:'synthetic-new-owner-event',name:'New owner synthetic cup'}],more:false})).toString('base64');
      return void send('Fetch.fulfillRequest',{requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'}],body});
     }
     if(holdRecordingList){holdRecordingList=false;heldRecordingList=requestId;return;}
     if(recordingListFailure){
      const responseCode=recordingListFailure;recordingListFailure=0;
      return void send('Fetch.fulfillRequest',{requestId,responseCode,body:''});
     }
    }
    if(videoEntry==='empty'&&action==='list-records'){
     const body=Buffer.from(JSON.stringify({records:[],rosters:[],events:[],more:false})).toString('base64');
     return void send('Fetch.fulfillRequest',{requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'}],body});
    }
    if(consultation&&action==='list-opponents'&&onlyOpponent){
     const body=Buffer.from(JSON.stringify({opponents:[onlyOpponent]})).toString('base64');
     onlyOpponent=null;
     return void send('Fetch.fulfillRequest',{requestId,responseCode:200,responseHeaders:[{name:'Content-Type',value:'application/json'}],body});
    }
    if(consultation&&action==='list-consultations'&&holdHistory){
     holdHistory=false;delayedHistory.add(requestId);
     return void send('Fetch.continueRequest',{requestId,interceptResponse:true});
    }
    if(consultation&&action==='register-prior-consultation'&&priorFailure){
     const responseCode=priorFailure;priorFailure=0;
     setTimeout(()=>void send('Fetch.fulfillRequest',{requestId,responseCode,body:''}),800);
     return;
    }
    if(consultation&&action==='save-consultation-answer'&&fault){
     fault=false;lostAnswers.add(requestId);
     return void send('Fetch.continueRequest',{requestId,interceptResponse:true});
    }
    if(consultation&&action==='save-consultation-answer'&&limitAnswer){
     limitAnswer=false;return void send('Fetch.fulfillRequest',{requestId,responseCode:429,body:''});
    }
    if(rejectCopy&&action==='prepare-record-analysis'){
     rejectCopy=false;
     return void send('Fetch.fulfillRequest',{requestId,responseCode:429,body:''});
    }
    if(matchReview&&action==='save-selection-reflection'){
     reflectionIds.push(payload.id);
     if(reflectionIds.length===1){
      lostCorrectionResponses.add(requestId);
      return void send('Fetch.continueRequest',{requestId,interceptResponse:true});
     }
    }
    if(matchReview&&fault&&action==='correct-match-review'){
     fault=false;
     lostCorrectionResponses.add(requestId);
     return void send('Fetch.continueRequest',{requestId,interceptResponse:true});
    }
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
    if((p1||matchReview)&&action==='run-record-vertex-review'){
     mockedRuns.push(payload);
     const result=denyBudget==='partial'?{status:'partial',reason:'budget_limit',analysis:null,manual_available:true}:
      denyBudget?{error:'budget_limit',manual_available:true}:{status:'complete',history_saved:!matchReview,budgeted_output:true,priority_cards:priorityCards,analysis:{
      observations:['M001'],calculation_facts:[],hypotheses:[{kind:'lead_pressure',evidence:['M001'],counterexamples:[],confidence:'limited'}]}};
     return void send('Fetch.fulfillRequest',{requestId,responseCode:denyBudget===true?429:200,responseHeaders:[{name:'Content-Type',value:'application/json'}],body:Buffer.from(JSON.stringify(result)).toString('base64')});
    }
    if(action==='prepare-record-analysis'&&fault){
     fault=false;return void send('Fetch.fulfillRequest',{requestId,responseCode:502,body:''});
    }
   }
   if(roles&&request.url.endsWith('/team-battle/selection-roles')&&!JSON.parse(request.postData).role_ref){
    const body=JSON.parse(request.postData);
    if(body.discard_review){ /* no new simulation */ }
    else if(body.review_refs)restoreRequests++;
    else if(body.side==='enemy')reverseRequests.push(body);else roleRequests++;
    assert.doesNotMatch(request.postData,/Private synthetic review|reported|video|notes/);
    if(!reviewRoles&&roleRequests===1)return void send('Fetch.fulfillRequest',{requestId,responseCode:502,body:''});
   }
   if(request.url.endsWith('/app-api/party/start'))starts.push(JSON.parse(request.postData));
   if(request.url.endsWith('/team-battle/party-continuity')||request.url.endsWith('/team-battle/switch-compare'))comparisons.push(JSON.parse(request.postData));
   if(request.url.endsWith('/team-battle/start'))realStarts.push(JSON.parse(request.postData));
   void send('Fetch.continueRequest',{requestId});
  };
  const target=await send('Target.createTarget',{url:'about:blank'});
  session=(await send('Target.attachToTarget',{targetId:target.targetId,flatten:true})).sessionId;
  const touch=!wideVideo||width<550;
  await send('Emulation.setDeviceMetricsOverride',{width,height:844,deviceScaleFactor:1,mobile:touch});
  await send('Emulation.setTouchEmulationEnabled',{enabled:touch});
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
   if(touch){
    await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[point]});
    await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
   }else{
    await send('Input.dispatchMouseEvent',{type:'mousePressed',...point,button:'left',clickCount:1});
    await send('Input.dispatchMouseEvent',{type:'mouseReleased',...point,button:'left',clickCount:1});
   }
   await sleep(90);
  };
  const select=async(s,i)=>{
   await wait(find(s)+'.options.length>'+i);
   await js('(()=>{const e='+find(s)+';if(!e.getClientRects().length||e.disabled)throw Error("hidden select");e.selectedIndex='+i+';e.dispatchEvent(new Event("change",{bubbles:true}))})()');
  };
  const text=s=>js(find(s)+'.innerText');
  const has=(s,needle)=>wait(find(s)+'?.innerText.includes('+JSON.stringify(needle)+')');
  const layout=async()=>{
   const [viewport,content,documentWidth]=await js('[innerWidth,document.documentElement.clientWidth,document.documentElement.scrollWidth]');
   assert.equal(viewport,width);
   assert.equal(documentWidth,content);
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
  if(videoEntry==='auth'){
   // With only the remembered browser cookie, app setup can succeed but the
   // actual tournament gateway still requires the owner's explicit key.
   await wait('!'+find('#workspace')+'.hidden && '+find('#auth')+'.hidden');
   await wait('(async()=> (await fetch("/app-api/catalog",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"})).ok)()');
   await send('Page.reload');
   await wait(find('#workspace')+'?.hidden===false && '+find('#auth')+'?.hidden===true');
   const dialog=find('#partyVideoPicker');
   const matches=find('#partyVideoMatches');
   const status='#partyVideoPickStatus';
   const auth='#partyVideoConnect';
   const input='#partyVideoConnectKey';
   const submit='#partyVideoConnectSubmit';
   await tap('[data-tab=selection]');
   await tap('#tourAdd');
   await tap('#tourName');await send('Input.insertText',{text:'未保存の試合相手'});
   const initial=calls.length;
   await tap('#partyVideoOpen');
   // Observe the result even on the broken version, where the first 401 closes the dialog.
   await wait(find(auth)+'?.hidden===false || !'+dialog+'.open');
   assert.ok(await js(dialog+'.open'),'cookie-only entry closed after tournament authorization failed');
   await has(status,'接続キー');
   assert.equal(calls.length,initial,'do not issue a tournament read without its required key');
   await tap(input);await send('Input.insertText',{text:'invalid-synthetic'});await tap(submit);
   await has(status,'接続キーを確認できません');
   assert.ok(await js(dialog+'.open && '+matches+'.children.length===0'));
   await tap(input);await send('Input.insertText',{text:conf.key});
   holdRecordingList=true;await tap(submit);
   assert.ok(heldRecordingList);
   await has(status,'読み込み中');
   await send('Fetch.continueRequest',{requestId:heldRecordingList});heldRecordingList=null;
   await wait(matches+'.children.length===15');
   assert.equal(await js(find('#tourName')+'.value'),'未保存の試合相手');
   await tap('#partyVideoMatches button:first-child');
   await has('#tourVideoMessage','まだ振り返りはありません');
   assert.deepEqual(calls.slice(initial).filter(op=>op!=='list-opponents'),
    ['list-records','list-records','read-video-review']);
   await layout();assert.deepEqual(errors,[]);
   console.log(width,'PASS remembered cookie, rejected key, delayed explicit connection and saved match');
   return;
  }
  if(videoLarge){
   const verify=require('./browser_battle_video_large.cjs');
   await verify({width,directory:videoLarge,calls,videoRequests,errors,send,js,find,wait,tap,has,layout});
   return;
  }
  if(videoEntry){
   await wait('!'+find('#workspace')+'.hidden');
   const screenshot=async phase=>{
    const out=process.env.VIDEO_ENTRY_SCREENSHOTS;
    if(!out)return;
    const image=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    fs.writeFileSync(path.join(out,phase+'-'+width+'.png'),Buffer.from(image.data,'base64'));
   };
   if(videoEntry==='before'){
    assert.ok(await js('!document.querySelector("#partyVideoOpen")'));
    await screenshot('before');return;
   }
   const entry=find('#partyVideoOpen');
   assert.ok(await js(`scrollY===0 && ${entry}.getBoundingClientRect().top>=0 &&
    ${entry}.getBoundingClientRect().bottom<=innerHeight && !${find('#compose')}.hidden`));
   await layout();await screenshot('after');
   const initial=calls.length;
   if(videoEntry==='failures'){
    const matches=find('#partyVideoMatches'),retry='#partyVideoRetry';
    const countRows=n=>wait(matches+'.children.length==='+n);
    const failed=async message=>{
     await has('#partyVideoPickStatus',message);
     await countRows(0);
     await wait('!'+find(retry)+'.hidden && !'+find(retry)+'.disabled');
     const n=recordingListRequests.length;
     await sleep(180);
     assert.equal(recordingListRequests.length,n,'no automatic retry');
    };
    recordingListFailure=502;
    await tap('#partyVideoOpen');await failed('読み込めませんでした');
    await tap(retry);await countRows(15);
    await tap('#partyVideoClose');
    recordingListFailure=429;
    await tap('#partyVideoOpen');await failed('HTTP 429');
    assert.equal(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length'),15);
    await tap(retry);await countRows(15);
    await tap('#partyVideoClose');

    holdRecordingOpponents=true;
    await tap('.tabs [data-tab=selection]');
    await wait(find('#selection')+'?.hidden===false');
    await tap('#partyVideoOpen');await countRows(15);
    assert.ok(heldRecordingOpponents);
    await send('Fetch.fulfillRequest',{requestId:heldRecordingOpponents,responseCode:401,body:''});
    heldRecordingOpponents=null;
    await sleep(200);
    assert.ok(await js(find('#partyVideoPicker')+'.open'));
    await countRows(15);await tap('#partyVideoClose');
    await tap('#tourReadRecords');await has('#tourRecordCount','表示 15試合');
    await select('#tourRecordOpponentScope',1);
    await wait('!'+find('#tourReadRecords')+'.disabled');
    await tap('#partyVideoOpen');
    await wait(matches+'.children.length>0 && '+matches+'.children.length<15');
    assert.equal(typeof recordingListRequests.at(-1).opponent_id,'string');
    recordingListFailure=409;
    await tap('#partyVideoAll');await failed('変更があります');
    assert.equal(recordingListRequests.at(-1).opponent_id,undefined);
    assert.ok(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length>0'));
    await tap(retry);await countRows(15);
    await tap('#partyVideoClose');

    holdRecordingList=true;
    await tap('#tourReadRecords');
    assert.ok(heldRecordingList);
    const waiting=recordingListRequests.length;
    await tap('#partyVideoOpen');await failed('別の試合処理が進行中');
    assert.equal(recordingListRequests.length,waiting,'opening must not overlap another records request');
    await send('Fetch.continueRequest',{requestId:heldRecordingList});heldRecordingList=null;
    await wait('!'+find('#tourReadRecords')+'.disabled');
    await tap(retry);await countRows(15);
    await tap('#partyVideoClose');

    holdRecordingList=true;
    await tap('#partyVideoOpen');
    assert.ok(heldRecordingList);
    const switchKey=value=>js(`key=${JSON.stringify(value)};
     document.querySelector("#selection").toggleAttribute("hidden");
     document.querySelector("#selection").toggleAttribute("hidden");`);
    await switchKey('different-synthetic-scope');
    await failed('接続が切り替わりました');
    await send('Fetch.continueRequest',{requestId:heldRecordingList});heldRecordingList=null;
    await countRows(0);
    await switchKey(conf.key);
    await tap(retry);await countRows(15);await tap('#partyVideoClose');

    holdRecordingList=true;
    await tap('#partyVideoOpen');
    assert.ok(heldRecordingList);
    await js(find('#auth')+'.hidden=false');
    await has('#partyVideoPickStatus','アプリの接続を確認できません');
    await countRows(0);
    assert.ok(await js(find('#partyVideoPicker')+'.open && '+find(retry)+'.hidden'));
    await send('Fetch.continueRequest',{requestId:heldRecordingList});heldRecordingList=null;
    await js(find('#auth')+'.hidden=true');
    await failed('接続が切り替わりました');
    await tap(retry);await countRows(15);await tap('#partyVideoClose');

    holdRecordingList=true;
    await tap('#partyVideoOpen');
    assert.ok(heldRecordingList);
    await tap('#partyVideoClose');
    await send('Fetch.continueRequest',{requestId:heldRecordingList});heldRecordingList=null;
    await wait('!'+find('#tourReadRecords')+'.disabled');
    await countRows(0);
    assert.ok(await js('!'+find('#partyVideoPicker')+'.open'));

    for(const code of [401,403]){
     recordingListFailure=code;
     await tap('#partyVideoOpen');
     await has('#partyVideoPickStatus','接続キーを確認できません');
     await countRows(0);
     assert.ok(await js(find('#partyVideoPicker')+'.open && !'+find('#partyVideoConnect')+'.hidden'));
     await tap('#partyVideoConnectKey');await send('Input.insertText',{text:conf.key});
     await tap('#partyVideoConnectSubmit');await countRows(15);
     await tap('#partyVideoClose');
    }
    await tap('#tourLoad');
    await wait(find('#tourOpponent')+'.options.length>1');
    holdRecordingOpponents=true;
    await tap('#tourLoad');
    assert.ok(heldRecordingOpponents);
    await js(find('#enemy')+'.value="KEEP SYNTHETIC DRAFT";key=""');
    await tap('#partyVideoOpen');
    await has('#partyVideoPickStatus','大会記録の接続キー');
    switchRecordingOwner=true;
    await tap('#partyVideoConnectKey');await send('Input.insertText',{text:'synthetic-alternate-owner'});
    await tap('#partyVideoConnectSubmit');
    await has('#partyVideoPickStatus','保存された試合はまだありません');
    await wait(find('#tourRecordEventScope')+'.textContent.includes("New owner synthetic cup")');
    assert.equal(await js(find('#tourOpponent')+'.options.length'),1);
    assert.equal(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length'),0);
    await send('Fetch.continueRequest',{requestId:heldRecordingOpponents});heldRecordingOpponents=null;
    await sleep(200);
    assert.equal(await js(find('#tourOpponent')+'.options.length'),1);
    assert.equal(await js(find('#enemy')+'.value'),'KEEP SYNTHETIC DRAFT');
    await tap('#partyVideoClose');
    assert.ok(calls.slice(initial).every(op=>['list-records','list-opponents'].includes(op)));
    await layout();assert.deepEqual(errors,[]);
    console.log(width,'PASS 502/429/409, stale scope, delayed restore, inline 401/403 reconnect and owner switch isolation');
    return;
   }
   await tap('#partyVideoOpen');
   if(videoEntry==='empty'){
    await has('#partyVideoPickStatus','保存された試合はまだありません');
    await tap('#partyVideoAdd');
    assert.ok(await js('!'+find('#selection')+'.hidden && document.activeElement.id==="tourStepRecordTitle"'));
    assert.deepEqual(calls.slice(initial).filter(op=>op!=='list-opponents'),['list-records']);
    console.log(width,'PASS top recording entry with no saved games');return;
   }
   await has('#partyVideoPickStatus','試合を1つ選んでください');
   await screenshot('pick');
   await tap('#partyVideoMatches button:first-child');
   await has('#tourVideoMessage','まだ振り返りはありません');
   assert.ok(await js('!'+find('#tourVideoPanel')+'.hidden && !!'+find('#tourVideoLocal')+' && !!'+find('#tourVideoStream')));
   assert.deepEqual(calls.slice(initial).filter(op=>op!=='list-opponents'),['list-records','read-video-review']);
   assert.ok(await js('document.querySelectorAll("[data-video-ref]").length===15'));
   await screenshot('review');await layout();assert.deepEqual(errors,[]);
   console.log(width,'PASS visible top recording entry, saved game chooser, local MP4 and permission-gated stream');return;
  }
  await tap('#partyLibraryOpen');
  const party=(checkBo3||evidence||reviewSwitch)?await js('[...document.querySelector("#saved").options].findIndex(o=>o.text.includes("Explicit synthetic levels"))'):1;
  assert.ok(party>0);await select('#saved',party);await tap('#load');
  await has('#partyLibraryMessage','読み込みました');await tap('#partyLibraryClose');
  await tap('.tabs [data-tab=selection]');
  if(reviewEdges){
   await tap('#tourReadEvents');
   await wait('[...document.querySelector("#tourWorkflowEvent").options].some(o=>o.value==="legacy-private-event-156")');
   const events=await js('[...document.querySelector("#tourWorkflowEvent").options].map(o=>({value:o.value,text:o.text}))');
   const legacy=events.findIndex(o=>o.value==='legacy-private-event-156');
   assert.doesNotMatch(events[legacy].text,/legacy-private-event-156/);
   await tap('#selectionTournamentSources');
   const suggestions='#tourStepPractice section[aria-label="大会のおすすめ練習"] select';
   await wait(find(suggestions)+'?.options.length>1');
   const rehearsal=await js('[...'+find(suggestions)+'.options].find(o=>o.value==="legacy-private-event-156")?.text');
   assert.ok(rehearsal);
   assert.doesNotMatch(rehearsal,/legacy-private-event-156/);
   await select('#tourWorkflowEvent',legacy);
   const who=await js('[...document.querySelector("#tourOpponent").options].findIndex(o=>o.text.includes("Synthetic 6"))');
   assert.ok(who>0);await select('#tourOpponent',who);
   await wait('[...document.querySelector("#tourSeries").options].some(o=>o.text.includes("セット 61"))');
   const legacySeries=await js('[...document.querySelector("#tourSeries").options].findIndex(o=>o.text.includes("セット 61"))');
   await select('#tourSeries',legacySeries);
   await wait('!document.querySelector("#tourClosedSeries").hidden');
   await select('#tourEventAnalysisScope',0);
   await tap('#tourPrepareEventAnalysis');
   await has('#tourEventSummary','2試合');
   await showTimeline();
   await tap('#tourRecordTimeline li button:nth-of-type(2)');
   const review='.tour-match-review';
   await has(review+' h3','大会の振り返り');
   await tap('#tourReviewEdit');
   await select(review+' fieldset>label:first-of-type select',2);
   await tap('#tourReviewCorrect');
   await has(review+' [role=status]','試合の訂正を保存しました');
   await tap(review+' header .trv-header-nav > button:first-child');
   await has('#tourGameTitle','第3試合');
   await tap('#tourPicks [data-slot="0"]');
   await tap('#tourPicks [data-slot="1"]');
   await tap('#tourPicks [data-slot="2"]');
   await tap('#tourSaveGame');
   await has('#tourPastGames','第3試合');
   assert.equal(calls.filter(op=>op==='save-game').length,1);
   assert.deepEqual(errors,[]);
   console.log(width,'PASS legacy event label and append after correction from event timeline');
   return;
  }
  await tap('#tourContinueAnalysis');
  if(checkBo3){
   const root='#tourBo3Report',examples=root+' .bo3-g2 > .bo3-examples',item=examples+' > .bo3-set > article:nth-of-type(2)',form=item+' .bo3-edit';
   await tap('#tourReadRecords');await has('#tourRecordCount','表示 15試合');
   assert.equal(await js(find('#tourBo3')+'.disabled'),true);
   await tap('#tourSelectAllRecords');await has('#tourRecordCount','6人・15試合を選択中');
   await tap('#tourBo3');await has(root,'1勝後のG2');
   await has(root,'1勝1敗からのG3');
   await captureP1('bo3-report');await layout();
   const open=async()=>{await tap(examples+' > summary');await tap(examples+' > .bo3-set > summary');};
   await open();await has(item,'控え（順不同）');
   await tap(form+' > summary');
   const url=form+' input[type=url]',seconds=form+' input[type=number]';
   const set=async(s,value)=>js(find(s)+'.value='+JSON.stringify(value));
   await set(url,'https://example.org/watch?v=abcdefghijk');await set(seconds,'37');
   await tap(form+' .bo3-save');await has(form,'両方入力');
   await set(url,'https://youtu.be/abcdefghijk?si=drop-me');
   await select(form+' select',2);await tap(form+' details summary');await select(form+' [data-tag=ABB]',1);
   await select(form+' [data-tag=back]',2);
   await layout();await captureP1('bo3-note');
   await tap(form+' .bo3-save');await has(root,'保存しました');
   await tap('#tourReadRecords');await wait('!'+find('#tourReadRecords')+'.disabled');
   await tap('#tourBo3');await has(root,'1勝後のG2');await open();
   const link=await js(find(item+' a')+'.href');
   assert.equal(link,'https://www.youtube.com/watch?v=abcdefghijk&t=37s');
   await has(examples,'海外');await has(item,'仮説　ABB');await has(item,'非該当　強い後続');
   await tap(form+' > summary');await tap(form+' details summary');
   for(const [tag,value] of [['ABB','yes'],['back','no'],['stable','']])
    assert.equal(await js(find(form+' [data-tag='+tag+']')+'.value'),value);
   await tap(form+' > summary');
   const summaries=await js('[...document.querySelectorAll("#tourBo3Report .bo3-g2 .bo3-tag > summary")].map(x=>x.textContent)');
   assert.ok(summaries.some(s=>s.startsWith('ABB ｜ 該当 1件・非該当 0件')));
   assert.ok(summaries.some(s=>s.startsWith('強い後続 ｜ 該当 0件・非該当 1件')));
   assert.ok(summaries.filter(s=>s.startsWith('安定先発')).every(s=>s.includes('該当 0件・非該当 0件')));
   await tap(item+' .bo3-roles');
   const rolesBox='#tourReviewRoles';
   await wait(find(rolesBox)+'?.open');
   await has('#tourReviewCompareRoles','2戦目');
   await has(rolesBox,'申告のない意図は不明');
   if(width===390)await select(rolesBox+' .role-side',1);
   await tap(rolesBox+' .role-run');
   await has(rolesBox,'計算から分かる選出の理由');
   await tap(rolesBox+' .role-profile > summary');
   await has(rolesBox+' .role-profile','0枚');
   await has(rolesBox+' .role-profile','実戦の集計や手動の仮説は変更しません');
   await has(rolesBox,'共通完走');
   await layout();
   await tap('.tour-match-review header .trv-header-nav > button:first-child');
   await wait('!document.querySelector(".tour-match-review[open]")');
   await has(item,'仮説　ABB');
   await tap(item+' .bo3-review');await has('.tour-match-review h3','大会の振り返り');
   await send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
   await send('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
   await wait('!document.querySelector(".tour-match-review[open]")');
   await tap('#tourDeselectAllRecords');await wait(find(root)+'.childElementCount===0');
   await tap('#tourSelectAllRecords');await has('#tourRecordCount','6人・15試合を選択中');
   await tap('#tourBo3');await has(root,'1勝後のG2');await open();
   if(width===320){
    await tap(item+' .bo3-video');await has('#tourVideoMessage','まだ振り返りはありません');
    assert.equal(await js(find(root)+'.childElementCount'),0);
    assert.equal(await js(find('#tourVideoStreamLink')+'.href'),link);
    assert.equal(await js(find('#tourVideoStreamPermission')+'.checked'),false);
    assert.equal(await js(find('#tourVideoStreamFile')+'.disabled'),true);
   }else{
    await tap(item+' .bo3-practice');await has('#practicePick','学習モード');
   }
   await layout();assert.deepEqual(errors,[]);
   console.log(width,'PASS BO3 paired report, time link, labels, revision, review, scope reset and recording/practice');
   return;
  }
  if(consultation){
   const box='#tourEventMethods .tour-consultation', status=box+' [role=status]';
   const command=name=>box+' [data-consultation="'+name+'"]';
   const selectEvent=async()=>{
    const dropdown='#tourWorkflowEvent';
    await wait('[...'+find(dropdown)+'.options].some(o=>o.text.includes("Synthetic Cup A"))');
    const index=await js('[...'+find(dropdown)+'.options].findIndex(o=>o.text.includes("Synthetic Cup A"))');
    await select(dropdown,index);await tap('#tourContinueAnalysis');
    await select('#tourEventAnalysisScope',0);
   };
   const capture=async name=>{
    const folder=process.env.CONSULTATION_SCREENSHOTS;
    if(!folder)return;
    const screenshot=await send('Page.captureScreenshot',{format:'png',captureBeyondViewport:false});
    fs.writeFileSync(path.join(folder,'consultation-'+name+'-'+width+'.png'),Buffer.from(screenshot.data,'base64'));
   };
   await tap('#tourReadEvents');await selectEvent();
   await tap(box+'>summary');
   assert.equal(await js('document.querySelectorAll('+JSON.stringify(box+' input:checked')+').length'),0);
   await tap(box+' [data-consult-item=games]');await tap(box+' [data-consult-item=teams]');await tap(box+' [data-consult-item=summary]');
   await layout();await capture('choices');
   await js('Object.defineProperty(navigator,"clipboard",{value:{writeText:async t=>{window.consultationCopy=t}}})');
   let before=calls.length;
   await tap(command('issue'));await has(status,'コピーしました');
   assert.deepEqual(calls.slice(before),['issue-consultation']);
   const copied=async()=>JSON.parse((await js('window.consultationCopy')).split('\n\n')[0]);
   const anon=await copied();
   assert.equal(anon.matches.length,15);assert.equal(anon.teams.opponents.flatMap(x=>x.slots).length,36);
   assert.equal(anon.summary.sample.games,15);
   assert.doesNotMatch(JSON.stringify(anon),/Synthetic|1480|"event_id"|"roster_id"|"cp":|own_builds/);
   await select(box+' select',1);
   const namedMatches=box+' section label:has(select):last-of-type select';
   await wait(find(namedMatches)+'.options[0]?.text.includes("Synthetic 1")');
   await tap(command('copy-again'));await has(status,'コピーしました');
   const {display,names,...common}=await copied();
   assert.equal(display,'personal_named');assert.equal(names.M001.trainer,'Synthetic 1');
   assert.equal(names.M001.event,'Synthetic Cup A');assert.deepEqual(common,anon);
   const raw='  合成回答\n<img src=x onerror="window.consultationExecuted=true">\n  ';
   await tap(command('raw'));await send('Input.insertText',{text:raw});
   fault=true;await tap(command('save'));await has(status,'保存結果を確認できません');
   assert.equal(await js(find(command('raw'))+'.value'),raw);
   assert.equal(calls.filter(op=>op==='save-consultation-answer').length,1);
   await tap(command('refresh'));await has(status,'保存済みの回答');
   assert.equal(await js(find(box+' pre').concat('.textContent')),raw);
   assert.equal(await js('window.consultationExecuted||false'),false);
   await tap(command('save'));await has(status,'同じ回答');
   await tap(box+' section details > summary');
   const structure=JSON.stringify([{kind:'selection',matches:['M002'],hypothesis:'合成仮説',
    evidence:[{match:'M002',field:'selected'}],counterexample:'合成の反例',next:'同じ3体で比較',practice:'selection'}]);
   await tap(command('structure'));await send('Input.insertText',{text:structure});
   limitAnswer=true;await tap(command('save'));await has(status,'操作が集中');
   assert.equal(await js(find(command('structure'))+'.value'),structure);
   before=calls.length;
   await tap(command('save'));await has(box+' pre', '<img');
   assert.deepEqual(calls.slice(before),['save-consultation-answer']);
   await has(box+' section','合成仮説');await has(box+' section','回答 2');
   await layout();await capture('saved');
   if(width>390){assert.deepEqual(errors,[]);console.log(width,'PASS consultation comparison');return;}
   const {targetId:otherTab}=await send('Target.createTarget',{url:conf.url+'/app/party',background:true},null);
   const {sessionId:otherSession}=await send('Target.attachToTarget',{targetId:otherTab,flatten:true},null);
   const other=async expression=>{
    const response=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true},otherSession);
    if(response.exceptionDetails)throw Error(response.exceptionDetails.exception.description);
    return response.result.value;
   };
   for(let i=0;i<100&&(await other('location.origin'))!==conf.url;i++)await sleep(100);
   assert.equal(await other('location.origin'),conf.url);
   const sideRequest=async body=>other(`fetch('/app-api/tournament-analysis',{method:'POST',
    headers:{'Content-Type':'application/json',Authorization:${JSON.stringify('Bearer '+conf.key)}},
    body:${JSON.stringify(JSON.stringify(body))}}).then(async r=>[r.status,await r.json()])`);
   const eventId=await js('document.getElementById("tourWorkflowEvent").value');
   const [recordsStatus,inventory]=await sideRequest({operation:'list-records',event_id:eventId,page_size:256});
   assert.equal(recordsStatus,200);
   const [opponentsStatus,opponentList]=await sideRequest({operation:'list-opponents'});
   assert.equal(opponentsStatus,200);
   const [savedStatus,parallel]=await sideRequest({operation:'save-consultation-answer',id:anon.consultation_id,
    version:anon.version,raw:'別タブの回答',request_id:'0'.repeat(32),previous_version:2});
   assert.equal(savedStatus,200);
   assert.equal(parallel.answer_version,3);
   await send('Target.closeTarget',{targetId:otherTab},null);
   await send('Page.bringToFront');
   const fill=async(selector,value)=>js(`(()=>{const input=${find(selector)};input.value=${JSON.stringify(value)};
    input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
   await fill(command('raw'),'競合した下書き');
   await tap(command('save'));await has(status,'別の画面で先に保存されました');
   assert.equal(await js(find(command('raw'))+'.value'),'競合した下書き');
   await tap(command('refresh'));await has(box+' pre','別タブの回答');
   assert.equal(await js(find(command('raw'))+'.value'),'競合した下書き');

   // A response for a closed scope must never restore its old answer controls.
   holdHistory=true;await tap(command('history'));
   for(let i=0;i<100&&!delayedReply;i++)await sleep(50);
   assert.ok(delayedReply);
   const eventB=await js('[...document.querySelector("#tourWorkflowEvent").options].findIndex(o=>o.text.includes("Synthetic Cup B"))');
   await select('#tourWorkflowEvent',eventB);
   await send('Fetch.continueResponse',{requestId:delayedReply});delayedReply=null;
   assert.equal(await js(find(box)+'.open'),false);
   assert.equal(await js(find(box+' section').concat('.hidden')),true);
   await tap(box+'>summary');await tap(command('history'));await has(status,'保存済みの相談はありません');
   await selectEvent();await tap(box+'>summary');await tap(command('history'));await tap(command('read'));
   assert.equal(await js(find(command('raw'))+'.value'),'競合した下書き');

   const canonical=value=>Array.isArray(value)?value.map(canonical):
    value&&typeof value==='object'?Object.fromEntries(Object.keys(value).sort().map(k=>[k,canonical(value[k])])):value;
   const digest=value=>createHash('sha256').update(JSON.stringify(canonical(value))).digest('hex');
   const {consultation_id,version,...body}=anon;
   const prior={schema:'tournament-chatgpt-prior-v1',id:'f'.repeat(32),refs:inventory.records.map(r=>r.ref),
    packet_digest:digest(body)};
   prior.version=digest([prior.id,prior.refs,body]);
   const former=box+' .tour-consult-controls>details';
   await tap(former+'>summary');await fill(former+' textarea',JSON.stringify(prior));
   for(const [code,notice] of [[502,'保存結果を確認できません'],[429,'操作が集中']]){
    before=calls.length;priorFailure=code;await tap(command('prior'));await tap(former+'>summary');
    await has(status,notice);
    assert.ok(await js(find(status)+'.getClientRects().length>0'));
    assert.deepEqual(calls.slice(before),['register-prior-consultation']);
    assert.equal(await js(find(former+' textarea')+'.value'),JSON.stringify(prior));
    await tap(former+'>summary');
   }
   before=calls.length;await tap(command('prior'));await has(status,'以前の相談を登録しました');
   assert.deepEqual(calls.slice(before),['register-prior-consultation']);
   before=calls.length;await tap(command('revoke'));await has(status,'相談の受付は終了しました');
   assert.deepEqual(calls.slice(before),['revoke-consultation']);
   await tap(command('history'));
   const originalHistory=box+' [data-consultation="read"]';
   const openOriginal=async()=>{
    await wait('[...document.querySelectorAll('+JSON.stringify(originalHistory)+')].some(b=>b.textContent.includes("回答3件"))');
    const order=await js('[...document.querySelectorAll('+JSON.stringify(originalHistory)+')].findIndex(b=>b.textContent.includes("回答3件"))');
    await tap(box+' button[data-consultation="read"]:nth-of-type('+(order+1)+')');
   };
   await openOriginal();await has(box+' pre','別タブの回答');
   assert.equal(await js(find(command('raw'))+'.value'),'競合した下書き');
   // Reload the actual party entry point and recover through consultation history.
   await send('Page.navigate',{url:conf.url+'/app/party'});
   await tap('#partyLibraryOpen');await select('#saved',party);await tap('#load');
   await has('#partyLibraryMessage','読み込みました');await tap('#partyLibraryClose');
   await tap('.tabs [data-tab=selection]');
   await tap('#tourRegistryKey');await send('Input.insertText',{text:conf.key});
   await tap('#tourRegistryReconnect button');await wait(find('#tourRegistryReconnect')+'.hidden');
   await tap('#tourReadEvents');await selectEvent();
   await tap(box+'>summary');await tap(command('history'));await openOriginal();
   await has(box+' section','回答 3');
   assert.equal(await js(find(command('raw'))+'.value'),'');
   const revisions=box+' section label:has(select):nth-of-type(2) select';
   await select(revisions,2);
   await wait(find(box+' section div:has(pre) h4')+'?.textContent==="外部AIの回答 1"');
   const match=box+' section label:has(select):last-of-type select';
   await select(match,1);await tap(command('practice'));
   await has('#tourAnalysisSource','2戦目の相手で選出を練習');
   await wait('!document.getElementById("practicePick").hidden');
   assert.equal(realStarts.length,0);
   assert.equal(calls.filter(op=>op==='save-consultation-answer').length,5);
   assert.ok(!calls.some(op=>op.startsWith('run-')&&op.includes('vertex')));

   // Linking a selected record changes its ref even without preparing the analysis.
   await tap('.tabs [data-tab=selection]');
   await select('#tourEventAnalysisScope',2);
   const record='#tourRecordList article:first-child > details:first-of-type';
   await tap(record+'> summary');await tap(record+' .tour-record-review-entry:first-of-type input');
   await has('#tourRecordCount','1試合を選択中');
   await has('#tourEventSummary','対象を選び');
   await js('Object.defineProperty(navigator,"clipboard",{value:{writeText:async t=>{window.consultationCopy=t;window.consultationWrites=(window.consultationWrites||0)+1}}})');
   const openRecordsIssue=async()=>{
    await tap(box+'>summary');
    if(!await js(find(box+' [data-consult-item=games]')+'.checked'))await tap(box+' [data-consult-item=games]');
    await tap(command('issue'));await has(status,'コピーしました');
    const packet=await copied();assert.equal(packet.matches.length,1);
    return packet;
   };
   const assertClosed=async()=>{
    assert.equal(await js(find(box)+'.open'),false,'old consultation must close immediately');
    assert.equal(await js(find(box+' section')+'.hidden'),true);
    assert.equal(await js(find(command('raw'))+'.value'),'');
    assert.equal(await js(find(status)+'.textContent'),'');
    assert.equal(await js('document.querySelectorAll('+JSON.stringify(command('read'))+').length'),0);
   };
   before=calls.length;
   const picked=await openRecordsIssue();
   await fill(command('raw'),'移動前の試合に対する下書き');
   holdHistory=true;await tap(command('history'));
   for(let i=0;i<100&&!delayedReply;i++)await sleep(50);
   assert.ok(delayedReply);
   await tap('#tourRecordPicker > details > summary');
   const destinationB=await js('[...document.getElementById("tourRecordDestination").options].findIndex(o=>o.text.includes("Synthetic Cup B"))');
   assert.ok(destinationB>0);
   await select('#tourRecordDestination',destinationB);await tap('#tourLinkRecords');
   await has('#tourRecordStatus','1試合の大会を設定');
   await has('#tourRecordList','Synthetic Cup B');await has('#tourRecordCount','1試合を選択中');
   await assertClosed();
   await send('Fetch.continueResponse',{requestId:delayedReply});delayedReply=null;
   await sleep(250);await assertClosed();
   assert.deepEqual(calls.slice(before),['issue-consultation','list-consultations','link-records']);
   assert.equal(await js('window.consultationWrites'),1);
   await layout();await capture('scope-closed');

   const moved=await openRecordsIssue();
   assert.notEqual(moved.consultation_id,picked.consultation_id);
   assert.notEqual(moved.version,picked.version);
   const eventSelector=find('#tourWorkflowEvent');
   const eventA=await js(eventSelector+'.selectedIndex');
   // A silent programmatic selector change must also stop a command at entry.
   for(const action of ['refresh','display','issue']){
    await js(eventSelector+'.selectedIndex='+eventB);
    before=calls.length;
    const writes=await js('window.consultationWrites');
    if(action==='display')await select(box+' select',1);
    else await tap(command(action));
    await assertClosed();
    assert.deepEqual(calls.slice(before),[]);
    assert.equal(await js('window.consultationWrites'),writes);
    await select('#tourWorkflowEvent',eventA);
    await openRecordsIssue();
   }

   const previousOpponent=await js(find('#tourOpponent')+'.value');
   const nextOpponent=opponentList.opponents.find(o=>o.id!==previousOpponent);
   assert.ok(nextOpponent);
   onlyOpponent=nextOpponent;
   await tap('#tourLoad');
   await wait(find('#tourOpponent')+'.value==='+JSON.stringify(nextOpponent.id));
   await assertClosed();
   console.log(width,'PASS records-scope move without prepare, delayed history discarded, no stale request or copy, automatic opponent selection closes consultation');
   await layout();assert.deepEqual(errors,[]);
   console.log(width,'PASS consultation 6 opponents, 36 slots, 15 matches, named/anonymous, lost response, 429, safe raw, revisions, revisit and practice');
   return;
  }
  if(matchReview){
   const rows='#tourRecordList article:first-child details';
   await tap(rows+' summary');await tap(rows+' .tour-record-review-entry:first-of-type button');
   const review='.tour-match-review';
   await has(review+' h3','大会の振り返り');await has(review+' .trv-score','2 – 1　WIN');
   await tap(review+' .trv-match:nth-of-type(2)');
   await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowUp',code:'ArrowUp'});
   await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowUp',code:'ArrowUp'});
   await has('#tourReviewConsult','1戦目');
   await send('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowDown',code:'ArrowDown'});
   await send('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowDown',code:'ArrowDown'});
   await has('#tourReviewConsult','2戦目');
   if(reviewRoles){
    const box='#tourReviewRoles', summary='#tourReviewCompareRoles';
    await has(summary,'2戦目');
    assert.equal(await js(find('#tourReviewCalculations')+'.open'),false);
    assert.equal(await js(find(box)+'.open'),false);
    await tap(summary);
    await has(box,'申告のない意図は不明');
    if(reconnect){
     await tap(box+' .role-run');
     await has(box,'計算から分かる選出の理由');
     await js('Object.defineProperty(navigator,"clipboard",{value:{writeText:async t=>{window.roleCopy=t}}})');
     await tap('#tourReviewConsult');
     await tap('#tourCopy-simulation');await tap('#tourReviewCopy');
     await wait('!!window.roleCopy');
     const result=JSON.parse(await js('window.roleCopy')).trials[0];
     assert.ok(result.completed>0);
     await tap(review+' header .trv-header-nav > button:first-child');
     await tap(review+' header .trv-header-nav > button:first-child');
     await tap(rows+' .tour-record-review-entry:nth-of-type(2) button');
     await has('#tourReviewConsult','2戦目');await tap('#tourReviewConsult');
     await js('window.roleCopy=null');
     await tap('#tourCopy-simulation');
     rejectCopy=true;
     await tap('#tourReviewCopy');
     await has(review+' [role=status]','時間をおいてもう一度コピー');
     assert.equal(await js('window.roleCopy'),null);
     assert.equal(await js(find('#tourCopy-simulation')+'.checked'),true);
     await tap('#tourReviewCopy');await wait('!!window.roleCopy');
     assert.deepEqual(JSON.parse(await js('window.roleCopy')).trials[0],result);
     assert.equal(restoreRequests,2);assert.equal(roleRequests,1);
     assert.equal(mockedRuns.length,0);assert.deepEqual(errors,[]);
     await layout();
     console.log(width,'PASS reopen, 429, selected copy retry without recalculation');
     return;
    }
    const side=box+' .role-side',direction=box+' .role-direction';
    const ownDirection=await text(direction);
    await select(side,1);
    await has(direction,'相手の選出を初期値に使用。自分側の選出は仮定');
    await tap(box+' .role-run');
    await has(box,'計算から分かる選出の理由');
    await has(direction,'自分側の選出は仮定');
    assert.equal(reverseRequests.length,1);
    assert.deepEqual(reverseRequests[0].observed,[]);
    assert.equal(reverseRequests[0].lead,null);
    await layout();
    await select(side,0);
    assert.equal(await text(direction),ownDirection);
    assert.equal(await js(find(box+' .role-stats')+'===null'),true);
    await tap(box+' button.role-swap');
    await tap(box+' .role-review > summary');
    await tap(box+' textarea');await send('Input.insertText',{text:'Private synthetic review'});
    await tap(box+' .role-save');
    await has(summary,'メモあり');
    await tap(review+' header .trv-header-nav > button:first-child');
    await tap(rows+' summary');
    await tap(rows+' .tour-record-review-entry:nth-of-type(2) button');
    await has(summary,'2戦目');
    await has(summary,'メモあり');
    await tap(summary);
    await tap(box+' .role-review > summary');
    assert.equal(await js(find(box+' textarea')+'.value'),'Private synthetic review');
    await tap(box+' .role-run');
    await has(box,'計算から分かる選出の理由');
    await has(box,'交代役 マリルリ');await has(box,'フィニッシャー ナマコブシ');
    assert.equal(roleRequests,1);
    assert.equal(await js(find(box+' .role-stats')+'.open'),false);
    assert.equal(await js('document.querySelectorAll("#tourReviewRoles .role-reason").length'),3);
    assert.equal(await js(find(review)+'.scrollWidth>'+find(review)+'.clientWidth'),false);
    const alt=box+' .role-reason:has(.role-switch-practice)';
    await has(box+' .role-reason','先発の残りHP');
    await tap(alt+' .role-example > summary');
    await has(alt,'別案 ｜ ');
    const colors=await js('(()=>{const s=getComputedStyle('+find(alt)+');return [s.color,s.backgroundColor]})()');
    const luminance=rgb=>rgb.match(/[0-9]+/g).slice(0,3).map(Number).reduce((sum,v,i)=>{
     const c=v/255;
     return sum+[0.2126,0.7152,0.0722][i]*(c<=0.04045?c/12.92:((c+0.055)/1.055)**2.4);
    },0);
    const light=colors.map(luminance);
    assert.ok((Math.max(...light)+0.05)/(Math.min(...light)+0.05)>=4.5,'readable alternative contrast');
    await has(alt,'対 ');
    await layout();await captureP1('review-role-choice');
    assert.equal(realStarts.length,0);assert.equal(mockedRuns.length,0);
    await js('Object.defineProperty(navigator,"clipboard",{value:{writeText:async t=>{window.roleCopy=t}}})');
    await tap('#tourReviewConsult');
    await tap('#tourCopy-simulation');await tap('#tourCopy-games');await tap('#tourCopy-teams');
    await tap('#tourReviewCopy');await wait('window.roleCopy');
    const copied=JSON.parse(await js('window.roleCopy'));
    const result=copied.trials[0];
    assert.equal(result.id,copied.observations.matches[0].id);
    assert.equal(result.side,'own');
    assert.ok(result.seed&&result.data&&result.engine&&result.completed>0&&result.requested>=result.completed);
    assert.ok(result.rows.some(x=>x.kind==='replace')&&result.rows.some(x=>x.kind==='swap'));
    assert.doesNotMatch(JSON.stringify(copied),/Private synthetic|role_ref|roster_id|source_match|Synthetic|token/);
    const consultBox=review+' .tour-consultation';
    await tap(consultBox+'>summary');await tap(consultBox+' [data-consult-item="roles"]');
    await tap(consultBox+' [data-consultation="issue"]');await has(consultBox+' [role=status]','コピーしました');
    const fixed=JSON.parse((await js('window.roleCopy')).split('\n\n')[0]);
    const fixedRoles=fixed.calculations.find(c=>c.kind==='roles');
    assert.ok(fixedRoles?.completed_cells>0);assert.deepEqual(fixedRoles.matches,['M001']);
    assert.ok(fixedRoles.results.every(r=>r.cases.every(c=>['win','loss','draw'].includes(c.candidate))));
    assert.doesNotMatch(JSON.stringify(fixed),/Private synthetic|review_ticket|seed_pvpoke|source_match|role_ref|roster_id|Synthetic|token/);
    await js('window.roleCopy="{}"');
    await tap('#tourCopy-notes');await tap('#tourReviewCopy');
    await wait('JSON.parse(window.roleCopy).notes?.[0]?.note==="Private synthetic review"');
    assert.equal(mockedRuns.length,0);
    await layout();
    await tap(review+' header .trv-header-nav > button:first-child');
    await tap(alt+' .role-switch-practice');
    await wait('location.pathname==="/app/team-battle"');
    await has('#status','比較した3体で交代判断を練習');
    assert.equal(realStarts.length,0);
    await wait('document.querySelector("#b05-selected-start")?.getBoundingClientRect().height>0');
    assert.equal(await js(find('#b05-selected-start')+'.getBoundingClientRect().bottom<=innerHeight'),true);
    assert.equal(await js(find('#quick-editor')+'.parentNode.open'),false);
    const stages=['opponent-switch-opening-v1','opponent-switch-one-fast-v1','opponent-switch-two-fast-v1'];
    const turns=[];
    stages.push('opponent-switch-fast-6-v1');
    for(const [i,stage] of stages.entries()){
     await select('#b05-selected-stage',i===3?6:i);
     await layout();
     if(i===1)await captureP1('review-role-switch');
     let compared;
     if(env.TASK34_APPROVED_DATA_DIR){
      await tap('#b06-selected-compare');
      await has('#b06-selected-result','共通完走');
      const result=await text('#b06-selected-result');
      assert.doesNotMatch(result,/計算データ版が異なる/);
      const turn=result.match(/(\d+)ターン目の応手/);
      assert.ok(turn,result);
      compared=Number(turn[1]);
      assert.equal(realStarts.length,i,'Comparison must not start a battle');
      assert.equal(comparisons.length,i+1);
      console.log(width,stage,result.split('。')[0]);
     }
     await tap('#b05-selected-start');
     await has('#fixed-lesson-result','仮想局面');
     await wait('current?.status==="battle"&&!busy');
     assert.equal(realStarts.length,i+1);
     const transfer=realStarts[i];
     assert.equal(transfer.tactical_problem,'opponent-switch-selected-opening-v1');
     assert.equal(transfer.stage,stage);
     assert.ok(transfer.role_ref);
     if(i)assert.deepEqual(transfer,{...realStarts[0],stage});
     if(compared)assert.deepEqual(transfer,{...comparisons[i],tactical_problem:transfer.tactical_problem});
     for(const row of [...transfer.own_members,...transfer.opponent_members])
      assert.deepEqual(Object.keys(row).sort(),['charged1','charged2','fast','species']);
     assert.doesNotMatch(JSON.stringify(transfer),/Private synthetic review|notes|seed/);
     const turn=await js('current.observation.recent_events.find(e=>e.kind==="switch"&&e.actor==="opponent"&&!e.forced)?.turn');
     assert.ok(Number.isInteger(turn));
     if(compared)assert.equal(turn+1,compared,'Start on the compared decision turn');
     turns.push(turn);
     await layout();
     if(i===1)await captureP1('review-role-battle');
     await tap('#close');await wait('!current&&!busy');
    }
    assert.ok(turns[0]===1&&turns[0]<turns[1]&&turns[1]<turns[2]&&turns[2]<turns[3],String(turns));
    assert.deepEqual(errors,[]);
    console.log(width,'PASS match 2 to private role note, reopen, alternatives and explicit hypothetical switches',turns);
    return;
   }
   await layout();await captureP1('match-review');
   await tap('#tourReviewConsult');
   await has(review+' h3','詳しいAI相談');
   await has(review,'自分の選出　未記録');
   await has(review,'静的 未実行 ／ 動的 未実行');
   assert.equal(mockedRuns.length,0);
   await layout();await captureP1('match-consult');
   await tap(review+' #tourReviewCalculations > summary');
   await tap('#tourReviewDynamic');
   await has('#tourReviewCalculations','観測済みの対戦から勝ち筋を試す');
   await js('Object.defineProperty(navigator,"clipboard",{value:{writeText:async t=>{window.matchCopy=t}}})');
   assert.equal(await js('document.querySelectorAll(".tour-match-review input:checked").length'),0);
   await tap('#tourReviewCopy');await has(review+' [role=status]','項目を選んで');
   assert.equal(await js('!!window.matchCopy'),false);
   await tap('#tourCopy-summary');
   await tap('#tourReviewCopy');await wait('window.matchCopy');
   assert.deepEqual(Object.keys(JSON.parse(await js('window.matchCopy')).observations),['sample']);
   assert.equal(JSON.parse(await js('window.matchCopy')).observations.sample.games,1);
   assert.doesNotMatch(await js('window.matchCopy'),/Synthetic|1480|roster_id|event_id/);
   await tap('#tourReviewConsent');await tap('#tourReviewSeries');
   assert.equal(await js('document.querySelector("#tourReviewVertex").disabled'),true);
   await tap('#tourCopy-summary');
   await tap('#tourReviewCopy');await wait('JSON.parse(window.matchCopy).observations.sample.games===3');
   await tap('#tourReviewSave');await has(review,'振り返りに保存済み');
   await tap('#tourReviewQuestion');await send('Input.insertText',{text:'Private name test'});
   await tap(review+' .trv-question button');
   await has('#tourReviewTurns','この質問には端末内で回答できません');
   denyBudget=true;
   await tap('#tourReviewConsent');await tap('#tourReviewVertex');
   await has(review+' [role=status]','利用上限に達しました');
   assert.equal(mockedRuns.length,1);
   denyBudget=false;
   await tap('#tourCopy-summary');
   await js('window.matchCopy="{}"');
   await tap('#tourReviewCopy');
   await wait('JSON.parse(window.matchCopy).observations?.sample.games===3');
   await tap('#tourReviewConsent');await tap('#tourReviewVertex');
   await has(review+' [role=status]','履歴の保存は未確認');
   assert.equal(mockedRuns.length,2);
   for(const body of mockedRuns){
    assert.equal(body.refs.length,3);assert.equal(body.consent,true);
    assert.doesNotMatch(JSON.stringify(body),/Private name test|Synthetic|composition|question/);
   }
   await tap(review+' header .trv-header-nav > button:first-child');await has('#tourReviewConsult','2戦目');
   await tap('#tourReviewEdit');
   await has(review+' h3','2戦目を編集');
   const outcome=review+' fieldset>label:first-of-type select';
   await select(outcome,3);
   fault=true;await tap('#tourReviewCorrect');
   await has(review+' [role=status]','通信結果を確認できません');
   assert.equal(await js(find(outcome)+'.value'),'draw');
   await tap('#tourReviewCorrect');
   await has(review+' [role=status]','試合の訂正を保存しました');
   await has('#tourReviewConsult','2戦目');
   await has(review+' .trv-match[aria-pressed=true]','引分');
   if(reviewSwitch){
    await tap('#tourReviewCompareRoles');
    await tap('#tourReviewRoles .role-review summary');
    await tap('#tourReviewRoles textarea');await send('Input.insertText',{text:'Unsaved role memo'});
    await tap('#tourReviewCalculations > summary');
    await tap('#tourReviewCalculate');
    await has(review+' [role=status]','対面計算を確認しました');
    await has('#tourReviewCalculations','137候補');
    assert.equal(await js(find('#tourReviewRoles textarea')+'.value'),'Unsaved role memo');
   }else{
    await tap(review+' .trv-match:first-of-type');
    await has('#tourReviewConsult','1戦目');
   }
   await tap('#tourReviewConsult');
   await tap(reviewSwitch?'#tourReviewSwitch':'#tourReviewPractice');
   await wait('document.querySelector("#practicePick")?.innerText.includes("学習モード")');
   await tap('#practicePick .think-modes button:first-child');
   for(const i of [0,2,1])await tap('#practicePick .tools button:nth-child('+(i+1)+')');
   await tap('#practicePick > button');
   await has('#practiceReview',reviewSwitch?'この試合で観測':'選んだ3体で最初から練習');
   if(!reviewSwitch){
    await has('#practiceReview','実際の選出ではありません');
    assert.doesNotMatch(await text('#practiceReview'),/この試合で観測/);
   }
   assert.deepEqual(starts.at(-1).practice_slots,[0,2,1]);
   if(reviewSwitch){
    await tap('#reviewSwitchStats summary');
    const vm=JSON.parse(fs.readFileSync('tests/fixtures/strategy_rows.json','utf8'));
    const fields=await js('[...document.querySelectorAll("#reviewSwitchStats input")].map(e=>[e.dataset.species,e.dataset.stat])');
    assert.equal(fields.length,12);
    await tap('#reviewSwitchStats button');
    assert.equal(await js('location.pathname'),'/app/party');
    assert.equal(realStarts.length,0);
    for(const [id,stat] of fields){
     const data=vm.find(r=>r.species===id);
     assert.ok(data);
     await tap('#reviewSwitchStats input:nth-of-type(1)[data-species="'+id+'"][data-stat="'+stat+'"]');
     await send('Input.insertText',{text:String(data[stat==='level_override'?'level':stat])});
    }
    await tap('#reviewSwitchStats button');
    await wait('location.pathname==="/app/team-battle"');
    assert.equal(realStarts.length,0);
    await wait('document.querySelector("#b05-selected-start") && !document.querySelector("#b05-selected-start").disabled');
    await tap('#b05-selected-start');
    await wait('document.querySelector("#fixed-lesson-result")?.innerText.includes("仮想局面")');
    assert.equal(realStarts.length,1);
    const transfer=realStarts[0];
    assert.equal(transfer.tactical_problem,'opponent-switch-selected-opening-v1');
    assert.deepEqual(transfer.own_members.map(r=>r.species),[0,2,1].map(i=>vm[i].species));
    for(const row of [...transfer.own_members,...transfer.opponent_members]){
     const entry=vm.find(r=>r.species===row.species);
     assert.deepEqual([row.atk,row.def,row.hp,row.level_override,row.fast,row.charged1,row.charged2],
      [entry.atk,entry.def,entry.hp,entry.level,entry.fast,entry.charged1,entry.charged2]);
    }
    assert.deepEqual(transfer.opponent_members.map(r=>r.species).sort(),vm.slice(0,3).map(r=>r.species).sort());
    await layout();
    console.log(width,'PASS match review to B05, explicit IV/PL, exact rosters and no automatic start');
    return;
   }
   await tap('#practiceReview details:has(select) > summary');
   await select('#practiceReview details:has(select) select',4);
   await tap('#practiceReview details:has(select) button');
   await has('#practiceReview','保存を確認できません');
   await select('#practiceReview details:has(select) select',2);
   await tap('#practiceReview details:has(select) button');
   await has('#practiceReview','振り返った回数 1件');
   assert.equal(reflectionIds.length,2);
   assert.notEqual(reflectionIds[0],reflectionIds[1]);
   assert.equal(mockedRuns.length,2);
   assert.equal(realStarts.length,0);
   assert.equal(calls.filter(x=>x==='correct-match-review').length,2);
   await layout();
   assert.deepEqual(errors,[]);
   console.log(width,'PASS match 2, one/three anonymous copies, mocked budget/success, reflection, 502 retains edit, exact 6-to-3 picks');
   return;
  }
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
  // R01 is mounted while hidden, so this also covers the default CI path.
  assert.equal(await js('getComputedStyle('+find('#tourVideoR01 .vr-box')+').backgroundColor'),'rgb(249, 248, 242)');
  if(videoR01){
   const runR01=require('./browser_battle_video_r01.cjs');
   await runR01({width,fixtures:videoR01,folder,conf,calls,videoRequests,errors,send,js,find,wait,tap,text,has,layout,select,screenshot:captureP1,
    failSceneRead:code=>{sceneReadFailure=code;},
    holdScene:()=>{holdSceneRead=true;},
    closeHeldScene:async(code=502)=>{
     for(let i=0;i<20&&!heldSceneRead;i++)await sleep(50);
     assert.ok(heldSceneRead);
     await send('Fetch.fulfillRequest',{requestId:heldSceneRead,responseCode:code,body:''});heldSceneRead=null;
    },
    switchSceneOwner:()=>{alternateSceneOwner=true;}});
   return;
  }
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
   if(process.env.TEST_VIDEO_ANDROID){
    // Synthetic output of the Android instrumentation fixture only.
    const file=path.resolve(process.env.TEST_VIDEO_ANDROID);
    const doc=JSON.parse(fs.readFileSync(file,'utf8'));
    assert.deepEqual(doc.clock,[1,1000000,0,1105000]);
    assert.equal(doc.stream.end_us,2800000);
    assert.equal(doc.points[0][1],1200000);
    await attach('#tourVideoImport',file);await has('#tourVideoMessage','未保存');
    await has('#tourVideoR01','観測時刻');
    await select('#tourVideoTimeline',doc.points.length-1);
    await tap('#tourVideoSave');await has('#tourVideoMessage','保存しました');
    const saved=videoRequests.at(-1);
    assert.deepEqual(saved.review,doc);assert.equal(saved.viewer.position,doc.points.at(-1)[1]);
    await tap(first+' label input');await tap(first+' label input');await tap('#tourVideoOpen');
    await has('#tourVideoMessage','保存した振り返り');
    assert.equal(await js(find('#tourVideoTimeline')+'.selectedIndex'),doc.points.length-1);
    await layout();assert.deepEqual(errors,[]);
    console.log(width,'PASS Android synthetic export, source PTS, private save and reload');return;
   }
   if(process.env.TEST_VIDEO_TURNS){
    // A display contract, not an inference accuracy test. Extra observations
    // make the payload exercise the large review-specific route.
    const doc={schema:'battle_video_review_v2',asset:'b'.repeat(64),clock:[1,1000,0,32000000],
     method:'portrait',sampled:true,engine:['a'.repeat(64),'c'.repeat(64),true],
     points:Array.from({length:761},(_,i)=>[i,32000+i*100,i*100000,980-i,990-i,null,null,'partial']),
     events:[[200,'opponent','switch'],[320,'self','switch']],windows:[],
     reconstruction:{anchors:Array.from({length:153},(_,i)=>[i*5,i+1]),spans:[]}};
    for(const [from,to] of [[1,40],[40,64],[64,110],[110,153]]){
     const a=(from-1)*5,b=(to-1)*5,n=to-from;
     const s=['unresolved',[0,1],[70,80],[['BUBBLE',3,11,[3,5]]]];
     doc.windows.push([a,b,[n,n],s,s]);
     const side={count:[0,1],energy:[70,80],fast:['BUBBLE',3],startTurns:[],hitTurns:[],cancelTurns:[]};
     const actions=from===1?[{turn:8,side:'self',type:'charge',move:'AQUA_TAIL',shielded:true}]:[];
     doc.reconstruction.spans.push({a,b,result:{status:'ok',rules:'current',turns:n,self:side,opponent:side},actions});
    }
    const file=path.join(folder,'synthetic-turns.json');
    fs.writeFileSync(file,JSON.stringify(doc));await attach('#tourVideoImport',file);
    await has('#tourVideoMessage','未保存');
    const turns='#tourVideoR01 .vr-time-button';
    // H3 displays the turn alone, without discarding the original timestamp.
    // Check every anchor, including the visible label, exact accessible/title
    // timestamp, and the original timestamp node retained out of the layout.
    const readTurns=()=>js('[...document.querySelectorAll('+JSON.stringify(turns)+')].map(b=>({text:b.innerText,title:b.title,aria:b.getAttribute("aria-label"),source:b.querySelector("span")?.textContent,sourceDisplay:getComputedStyle(b.querySelector("span")).display}))');
    const stamp=us=>{const t=Math.floor(us/100000),pad=n=>String(n).padStart(2,'0');return pad(Math.floor(t/600))+':'+pad(Math.floor(t/10)%60)+'.'+t%10};
    const expectedTurns=doc.reconstruction.anchors.map(([point,turn])=>{
     const us=doc.clock[3]+doc.points[point][2],title='元時刻 '+(us/1000000).toFixed(6)+'秒';
     return {text:'T'+turn,title,aria:'T'+turn+' '+title,source:stamp(us),sourceDisplay:'none'};
    });
    const rows=await readTurns();
    assert.equal(rows.length,153);assert.deepEqual(rows,expectedTurns);
    assert.equal(await js('document.querySelectorAll("#tourVideoR01 .vr-match").length'),3);
    await has('#tourVideoR01','70〜80');
    assert.ok(await js('['+['button','.vr-action','.vr-metric','.vr-move'].map(s=>find('#tourVideoR01 '+s)).join(',')+
     '].every(el=>el?.getClientRects().length)'));
    const {checkAppearance}=require('./browser_battle_video_r01.cjs');
    await checkAppearance({js,find,layout,width});
    // Check the app's actual cascade, including the workspace theme.
    const palette=await js(`['.video-review-timeline','.vr-box','.vr-match','.vr-match-pin','.vr-time-button','.vr-summary strong'].map(s=>{
     const el=document.querySelector('#tourVideoR01 '+s);
     const css=getComputedStyle(el);
     return [css.backgroundColor,css.color];
    })`);
    assert.deepEqual(palette.slice(0,4).map(pair=>pair[0]),[
     'rgb(238, 236, 227)','rgb(249, 248, 242)','rgb(240, 241, 238)','rgb(240, 241, 238)']);
    assert.ok(palette.slice(4).every(pair=>pair[1]==='rgb(57, 70, 58)'));
    assert.ok(await js(find('#tourVideoR01 .vr-footer')+'.getClientRects().length>0'));
    // This imported review has no attached MP4. Verify the real tap handler
    // and exact selected source position, including persisted restore; actual
    // media seek is covered separately by the R01/VFR and H3 browser scenarios.
    for(const index of [0,152]){
     await js('[...document.querySelectorAll('+JSON.stringify(turns)+')]['+index+'].id="embedded-turn-target"');
     await tap('#embedded-turn-target');
     const [point]=doc.reconstruction.anchors[index],us=doc.clock[3]+doc.points[point][2];
     await has('#tourVideoR01 dialog[open]','元時刻 '+stamp(us));
     assert.equal(await js(find('#tourVideoTimeline')+'.selectedIndex'),point);
     assert.equal(await js(find('#tourVideoR01 input[type=range]')+'.value'),String(us));
     await tap('#tourVideoR01 dialog[open] button');
     await js('document.querySelector("#embedded-turn-target")?.removeAttribute("id")');
    }
    await tap('#tourVideoSave');await has('#tourVideoMessage','保存しました');
    assert.deepEqual(videoRequests.at(-1).review,doc);
    assert.equal(videoRequests.at(-1).viewer.position,108000000);
    await tap(first+' label input');await tap(first+' label input');await tap('#tourVideoOpen');
    await has('#tourVideoMessage','保存した振り返り');assert.deepEqual(await readTurns(),rows);
    assert.equal(await js(find('#tourVideoTimeline')+'.selectedIndex'),760);
    assert.equal(await js(find('#tourVideoR01 input[type=range]')+'.value'),'108000000');
    await checkAppearance({js,find,layout,width});assert.deepEqual(errors,[]);
    console.log(width,'PASS embedded 153 turns, three matchups, original timestamps, E range and 761 observations');return;
   }
   if(process.env.TEST_VIDEO_LOCAL){
    const count=calls.length;
    await tap('#tourVideoLocal > summary');
    await attach('#tourVideoLocalFile',mp4);
    await has('#tourVideoLocalStatus','試合候補');
    await fill('#tourVideoLocalStart','1.25');await fill('#tourVideoLocalEnd','10');
    await tap('#tourVideoLocalOpen');
    await has('#tourVideoMessage','未保存');
    await wait(find('#tourVideoPlayer')+'.readyState>0 && !'+find('#tourVideoPlayer')+'.seeking');
    await layout();
    const mark='#tourVideoR01 .vr-support button';
    await tap(mark);await has(mark,'外す');
    await tap('#tourVideoR01 .vr-attention button');
    const edit='#tourVideoR01 dialog[open]';
    await fill(edit+' input','0');await tap(edit+' .vr-primary');
    await has('#tourVideoR01 .vr-correction','E 0');
    assert.equal(calls.length,count);
    await tap('#tourVideoSave');await has('#tourVideoMessage','保存しました');
    const saved=videoRequests.find(r=>r.operation==='save-video-review');
    assert.equal(saved.review.schema,'battle_video_review_v2');
    assert.equal(saved.review.clock[3],1250000);
    assert.equal(saved.review.stream.end_us,10000000);
    assert.deepEqual(saved.viewer.marks,[1500000]);
    assert.deepEqual(saved.viewer.edits,[[1500000,'self',0]]);
    assert.doesNotMatch(JSON.stringify(videoRequests),/\.mp4|youtube|data:video|blob:|file:|source_identity/);
    await tap(first+' label input');await tap(first+' label input');await tap('#tourVideoOpen');
    await has('#tourVideoMessage','保存した振り返り');await has(mark,'外す');
    await has('#tourVideoR01 .vr-correction','E 0');
    await layout();assert.deepEqual(errors,[]);
    console.log(width,'PASS local MP4, original PTS, R01 bookmark, private save and reload');return;
   }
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
   if(videoWide){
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
    // 33 ticks at 90 kHz add 367 µs. Stream labels retain that precision;
    // the advice uses milliseconds and the player uses the local file clock.
    assert.equal(await text('#tourVideoStreamGame1'),'第1試合候補　01:00:02.123367 〜 01:00:05.123367');
    assert.equal(await text('#tourVideoStreamGame2'),'第2試合候補　01:00:15.123367 〜 01:00:17.123367');
    await has('#tourVideoStreamList','判定不能　01:00:05.123367 〜 01:00:15.123367');
    await layout();await captureP1('stream-wide');
    await tap('#tourVideoStreamGame2');await has('#tourVideoPlayback','照合済み');
    await tap('#tourVideoEvidence > summary');await has('#tourVideoSource','PTS 1350033 × 1/90000');
    await select('#tourVideoTimeline',2);await has('#tourVideoAdvice','3616.123秒');
    const player=find('#tourVideoPlayer'),mark='#tourVideoR01 .vr-support button';
    await wait(player+'.paused && !'+player+'.seeking && Math.round('+player+'.currentTime*1e6)===16000367');
    await has('#tourVideoStreamSelected','元配信 01:00:16.123367 ／ 試合内 00:00:01');
    assert.ok(await js(find('#tourVideoStreamCurrent')+'.href.endsWith("&t=3616s")'));
    assert.equal(calls.length,count);
    await tap(mark);await has(mark,'外す');
    await tap('#tourVideoSave');await has('#tourVideoMessage','振り返りを保存しました');
    const saved=videoRequests.find(r=>r.operation==='save-video-review');
    assert.equal(saved.review.schema,'battle_video_review_v2');
    assert.equal(saved.review.stream.offset_us,3600123000);
    assert.deepEqual(saved.review.clock,[1,90000,0,15000367]);
    assert.equal(saved.review.stream.end_us,17000367);
    assert.deepEqual(saved.review.points[0].slice(0,3),[180,1350033,0]);
    assert.deepEqual(saved.review.points[saved.focus].slice(0,3),[192,1440033,1000000]);
    assert.equal(saved.viewer.position,3616123367);
    assert.deepEqual(saved.viewer.marks,[3616123367]);
    assert.ok(saved.review.points.every(p=>p[5]===null&&p[6]===null));
    assert.equal(saved.review.points.length,4);
    assert.doesNotMatch(JSON.stringify(videoRequests),/\.mp4|youtube|data:video|blob:|file:|source_identity/);
    await tap(first+' label input');await tap(first+' label input');await tap('#tourVideoOpen');
    await has('#tourVideoMessage','保存した振り返りを開きました');
    await has(mark,'外す');
    assert.equal(await js(find('#tourVideoTimeline')+'.selectedIndex'),saved.focus);
    assert.equal(await js(find('#tourVideoStreamSecond')+'.value'),'3616.123367');
    await attach('#tourVideoOriginal',mp4);await has('#tourVideoPlayback','照合済み');
    await wait(player+'.paused && !'+player+'.seeking && Math.round('+player+'.currentTime*1e6)===16000367');

    // A fractional 90 kHz clip near midnight exercises display carry without
    // creating a long MP4. A rounded observation must not advance the link.
    const review=structuredClone(saved.review),a=86396999900,b=86398999900;
    review.stream.offset_us=a-review.clock[3];
    const playlist=path.join(folder,'late-stream.json');
    fs.writeFileSync(playlist,JSON.stringify({schema:'battle_video_playlist_us_v1',segments:[['match',a,b]],reviews:[review]}));
    if(!await js(find('#tourVideoStream')+'.open'))await tap('#tourVideoStream > summary');
    await allowed();await attach('#tourVideoStreamFile',playlist);
    await tap('#tourVideoStreamScan');await has('#tourVideoStreamStatus','試合候補 1件');
    assert.equal(await text('#tourVideoStreamGame1'),'第1試合候補　23:59:56.9999 〜 23:59:58.9999');
    await tap('#tourVideoStreamGame1');await has('#tourVideoStreamSelected','元配信 23:59:56.9999');
    await has('#tourVideoAdvice','86397.000秒');
    assert.equal(await js(find('#tourVideoStreamSecond')+'.value'),'86396.9999');
    assert.ok(await js(find('#tourVideoStreamCurrent')+'.href.endsWith("&t=86396s")'));
    assert.equal(videoRequests.filter(r=>r.operation==='save-video-review').length,1);
    await layout();assert.deepEqual(errors,[]);
    console.log(width,'PASS landscape 90 kHz VFR, exact labels, local seek, saved bookmark/PTS and late-stream display carry');return;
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
  if(roles){
   const box='#tourEventPracticeCards article:first-child .tour-roles';
   await tap('#tourRecordTimeline article:first-of-type li:nth-child(2) .tour-compare-roles');
   await has('#tourEventPracticeCards article:first-child','第2試合');
   await has(box,'PGTM表示順 不明');await has(box,'申告のない意図は不明');
   await tap(box+' .role-swap');await layout();
   await tap(box+' .role-review > summary');
   await tap(box+' textarea');await send('Input.insertText',{text:'Private synthetic review'});
   await tap(box+' .role-save');
   await wait(find(box+' textarea')+'?.value==="Private synthetic review"&&'+find(box)+'?.open');
   await has('#tourEventPracticeCards article:first-child','第2試合');
   await layout();await captureP1('reopened');
   await tap(box+' .role-delete');
   await wait(find(box+' textarea')+'?.value===""&&'+find(box)+'?.open&&!'+find(box+' .role-delete'));
   await has('#tourEventPracticeCards article:first-child','第2試合');
   await tap(box+' .role-swap');
   assert.equal(await js(find('#tourEventReport')+'.value'),raw);
   await tap(box+' .role-run');await has(box,'自動再送はしません');
   assert.equal(await js(find('#tourEventReport')+'.value'),raw);
   assert.equal(roleRequests,1);assert.equal(realStarts.length,0);
   await tap(box+' .role-run');await has(box,'動的標本');assert.equal(roleRequests,2);
   await has(box,'標本外');
   await tap(box+' .role-stats > summary');await has(box,'CP別候補の感度確認');
   await has(box,'うち方針のみ変更');await has(box,'重複を除いた完走');
   await has(box,'試行上限で除外した条件');
   await has(box,'交代役 マリルリ');await has(box,'フィニッシャー ナマコブシ');
   await js(find(box+' [role=status]')+'.scrollIntoView({block:"start",behavior:"instant"})');
   await layout();await captureP1('reasons');
   await tap(box+' .role-replace > summary');await has(box,'評価済み候補内');
   await layout();await captureP1('alternatives');
   await tap(box+' .role-swap:not(button) > summary');
   await tap(box+' .role-swap > details > summary');
   await has(box,'逆転条件');await layout();
   const trial=await js('Array.from('+find(box)+'.querySelectorAll(".role-swap > details > details")).findIndex(e=>e.querySelector(".role-practice"))');
   assert.ok(trial>=0);
   await tap(box+' .role-swap > details > details:nth-of-type('+(trial+1)+') > summary');
   await has(box,'標準CPUとの行動差');await has(box,'同じ局面で初めて分かれた行動');
   const firstDifference=(await text(box+' .role-swap > details > details[open]')).split('\n').find(s=>s.includes('同じ局面で初めて分かれた行動'));
   assert.match(firstDifference,/24ターン、基準のマリルリへ交代 → ナマコブシへ交代。直前 盾1・交代まで0秒.*直後 盾1・交代まで45秒/);
   await layout();await captureP1('roles');
   console.log(width,(await text(box)).split('計算 ｜ ').at(-1).slice(0,420));
   assert.equal(await js(find('#tourEventReport')+'.value'),raw);
   await tap(box+' .role-swap .role-practice');
   await wait('location.pathname==="/app/team-battle"');
   await has('body','仮定条件で最初から練習');await has('body','交代役 ナマコブシ ／ フィニッシャー マリルリ');
   assert.equal(realStarts.length,0);assert.deepEqual(errors,[]);
   assert.equal(await js('quickOwnSlots.find(r=>r.species==="pyukumuku").charged2'),'');
   assert.equal(await js('(()=>{const row=quickOwnSlots.find(r=>r.species==="pyukumuku");for(const charged2 of [null,undefined,""]){const saved={...row,charged2};if(charged2===undefined)delete saved.charged2;supportedSavedRows({},[...quickOwnSlots,...quickCpuSlots].map(r=>r===row?saved:r));}return true;})()'),true);
   await layout();await captureP1('role-practice');
   await tap('#quick-start');await wait('current?.status==="battle"&&!busy');
   assert.equal(realStarts.length,1);assert.ok(realStarts[0].role_ref);
   await tap('#close');await wait('!current&&!busy');
   await tap('#quick-start');await wait('current?.status==="battle"&&!busy');
   assert.equal(realStarts.length,2);assert.equal(realStarts[1].role_ref,realStarts[0].role_ref);
   assert.deepEqual(await js('current.observation.own.team.find(r=>r.species==="pyukumuku").charged_moves.map(m=>m.move_id)'),['MIRROR_COAT']);
   assert.ok(!calls.some(x=>x.includes('vertex')));assert.deepEqual(errors,[]);
   console.log(width,'PASS G2 role change, alternatives, single charge, manual practice');return;
  }
  if(cpEvidence){
   await tap('#tourPrepareCpEvidence');
   await has('#tourCpEvidenceStatus','同意後のVertex分析に計算根拠が入ります');
   const consultBox='#tourEventMethods .tour-consultation';
   await tap(consultBox+'>summary');await tap(consultBox+' [data-consult-item=cp]');
   await tap(consultBox+' [data-consultation=issue]');await has(consultBox+' [role=status]','コピーしました');
   const fixed=JSON.parse((await js('window.testCopy')).split('\n\n')[0]);
   assert.ok(fixed.calculations.length>0);
   assert.ok(fixed.calculations.every(c=>c.kind==='cp'&&c.completed>0&&c.matches.every(m=>/^M[0-9]{3}$/.test(m))));
   assert.doesNotMatch(JSON.stringify(fixed),/Synthetic|level_override|cp_receipt|opponent_index|own_builds|local_candidates|calculation_version|"(?:cp|atk|def|hp|level|ivs|builds)":/);
   assert.ok(fixed.uncomputed.some(x=>x.kind==='cp'&&x.reason==='incomplete_conditions_or_pairs'));
   const raw='  合成の対面相談への回答\n根拠を確認。  ';
   await tap(consultBox+' [data-consultation=raw]');
   await send('Input.insertText',{text:raw});
   await tap(consultBox+' [data-consultation=save]');
   await has(consultBox+' [role=status]','回答を保存しました');
   await tap(consultBox+' [data-consultation=refresh]');
   await has(consultBox+' [role=status]','保存済みの回答を読み込みました');
   assert.equal(await js(find(consultBox+' pre')+'.textContent'),raw);
   await tap(consultBox+' [data-consultation=copy-again]');
   await has(consultBox+' [role=status]','コピーしました');
   assert.deepEqual(JSON.parse((await js('window.testCopy')).split('\n\n')[0]),fixed);
   await tap(consultBox+'>summary');
   const exportReport=JSON.parse(await js(find('#tourEventReport')+'.value'));
   assert.equal(exportReport.analysis.static?.id,'C004');
   assert.ok(exportReport.analysis.static.rows.some(r=>r.conditions.length===3));
   assert.ok(exportReport.analysis.static.rows.every(r=>r.sampled_count<=Math.min(5,r.candidate_count)));
   assert.doesNotMatch(JSON.stringify(exportReport),/Synthetic|level_override|opponent_index|own_builds|"cp"/);
   await has('#tourCpEvidence details summary','個体値候補と対面の結果を見る');
   await tap('#tourCpEvidence details summary');await has('#tourCpEvidenceRows','実戦勝率ではありません');
   await has('#tourCpEvidenceRows','試算例 0/14/11');
   await tap('#tourCpEvidenceRows details summary');
   await wait('document.querySelectorAll("#tourCpEvidenceRows details[open] ol li").length===137');
   await has("#tourCpEvidenceRows details[open]","本人用の候補一覧");
   await has("#tourCpEvidenceRows details[open]","全候補は試しません");
   assert.doesNotMatch(JSON.stringify(exportReport),/local_candidates|"builds"|"atk"|"def"|"hp"|"level"|"ivs"/);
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
  console.error(width,e.message,errors,calls,'browser exit',browser?.exitCode,'diagnostics',[...startup]);
  if(ws?.readyState===1&&calls.length)console.error((await send('Runtime.evaluate',{expression:'[...document.querySelectorAll("#status,#tourRecordStatus,#tourEventAnalysisStatus,#tourNotice,#tourVideoConsultStatus,#tourVideoTeamStatus,#tourVideoStreamStatus,#tourVideoMessage,#tourReviewRoles [role=status],.tour-match-review>[role=status],#tourEventPracticeCards [role=status]")].map(e=>e.innerText).slice(0,6)',returnByValue:true})).result.value);
  throw e;
 }finally{
  // A final page navigation can leave an intercepted icon or stylesheet in
  // flight. Disable interception before closing the socket, so its commands
  // settle even when the next viewport has already started.
  closing=true;
  if(send&&ws.readyState===1){
   if(session)await send('Fetch.disable').catch(()=>{});
   await send('Browser.close',{},null).catch(()=>{});
  }
  ws?.close();browser?.kill();server.kill();
 }
}
(async()=>{
 const selected=process.argv.slice(2).filter(x=>x!=='--bo3'&&x!=='--review-integrity'&&x!=='--review-reconnect'&&x!=='--review-roles'&&x!=='--roles'&&x!=='--linked-practice'&&x!=='--cp-evidence'&&x!=='--match-review'&&x!=='--review-corrections'&&x!=='--review-switch').filter(x=>x!=='--direct-p1').filter(x=>x!=='--evidence'&&x!=='--hypothesis'&&x!=='--finish-ko'&&x!=='--consultation');
 const widths=wideVideo||consultation?[320,390,720,1280]:[320,390];
 assert.ok((!consultation||selected.length<=1)&&selected.every(x=>widths.includes(Number(x))));
 for(const width of selected.length?selected.map(Number):wideVideo?widths:[320,390]){
  await scenario(width,bo3);
  // The ordinary match-review CI path also exercises the paired report in a fresh registry.
  if(!bo3&&process.argv.includes('--match-review'))await scenario(width,true);
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
