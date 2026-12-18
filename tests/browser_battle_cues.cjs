// Offline mobile smoke. Node 24+, Python and an existing Chromium browser.
// The page, input handlers, Web Animations and oscillators are real. All HTTP
// responses, combatants, effects, timing of replies and energy are synthetic.
'use strict';
const assert=require('node:assert/strict');
const {spawn,execFileSync}=require('node:child_process');
const {mkdtempDisposableSync}=require('node:fs');
const {resolve}=require('node:path');
const {once}=require('node:events');
const delay=ms=>new Promise(done=>setTimeout(done,ms));
const root=resolve(__dirname,'..');
const html=execFileSync('python',['-B','-c',
  'import sys,pvpoke_team_battle_ui as ui;sys.stdout.buffer.write(ui.HTML.encode())'],{cwd:root,encoding:'utf8'});

function fixture(){
  const species={},moves={WATER_GUN:{cooldown:500,energyGain:10},LICK:{cooldown:500,energyGain:10},
    FORCE_PALM:{cooldown:1500},INFESTATION:{cooldown:1500}};
  for(const name of ['one','two','three','four','five','six'])
    species[name]={name,fastMoves:[name==='four'?'LICK':'WATER_GUN'],chargedMoves:['LOW','HIGH']};
  const member=(row,i)=>({species:row.species,combatant_id:'slot'+i,hp:100,max_hp:100,
    energy_points:i?0:70,fast_move:row.fast,cooldown_ms:0,
    charged_moves:[{move_id:'LOW',energy_cost:30,swipe_profile:'normal'},{move_id:'HIGH',energy_cost:45}]});
  let state,seq=0,attempt=0;
  window.trace={actions:[],sounds:[],starts:[],recoveries:0,errors:[]};
  window.addEventListener('error',e=>trace.errors.push(e.message));
  const start=OscillatorNode.prototype.start;
  OscillatorNode.prototype.start=function(...args){trace.starts.push(this.type);return start.apply(this,args);};
  window.fetch=async(path,request)=>{
    const body=JSON.parse(request.body);
    if(path==='/app-api/party/list')return Response.json({items:[]});
    if(path==='/app-api/catalog')return Response.json({species,moves});
    if(path==='/app-api/team-battle/close')return Response.json({ok:true});
    if(path==='/app-api/team-battle/start'){
      const enemy=body.opponent_members[0].species;
      seq=0;attempt=0;
      state={battle_id:'synthetic',mode:'quick_three',status:'battle',revision:0,
        observation:{schema:'rl-native-3v3-v1',turn:1,phase:'turn',elapsed_ms:0,
          own:{team:body.own_members.map(member),active_slot:0,shields:2,switch_timer_ms:0},
          opponent:{active_species:enemy,shields:2,revealed:[{species:enemy,hp_bucket_5pct:20,seen_moves:[]}]},
          recent_events:[],fast_timing:[],legal_actions:['fast','wait','switch_1','switch_2','charge_0','charge_1']}};
    }else if(path==='/app-api/team-battle/state'){
      trace.recoveries++;
      if(window.syncSnapshot)return Response.json(window.syncSnapshot);
    }else if(path==='/app-api/team-battle/step'){
      const action=body.action,v=state.observation,own=v.own.team[v.own.active_slot],enemy=v.opponent.active_species;
      if(body.revision!==state.revision||!v.legal_actions.includes(action.split(':')[0]))trace.errors.push('bad step');
      trace.actions.push(action);
      const emit=(kind,actor,species,extra)=>v.recent_events.push({kind,actor,species,seq:++seq,turn:v.turn,...extra});
      if(window.quiz){
        if(state.revision)return Response.json({...state,status:'terminated',revision:2,observation:null,
          result:{outcome:'self_ko_win',turns:3,elapsed_ms:1500}});
        const self=window.quiz==='self';
        if(action!=='fast')trace.errors.push('missed quiz tap');
        // With a delayed bundled response the next 500 ms tick can return
        // the terminal result before the second 1T wind-up has completed.
        if(!self)await new Promise(done=>setTimeout(done,290));
        for(let i=0;i<(self?1:2);i++){
          emit('fast',window.quiz,self?own.species:enemy,{move_id:self?'WATER_GUN':'LICK',shielded:false});
          v.turn++;v.elapsed_ms+=500;
        }
        emit('charged',self?'opponent':'self',self?enemy:own.species,{move_id:'LOW',shielded:false});
        state.revision++;
        return Response.json(state);
      }
      if(action==='fast'){
        attempt++;
        if(attempt===1)await new Promise(done=>setTimeout(done,630));
        own.energy_points+=10;
        emit('fast','self',own.species,{move_id:own.fast_move,shielded:false,ui_hit_effect:{kind:'super',target_species:enemy}});
        emit('fast','opponent',enemy,{move_id:'LICK',shielded:false,ui_hit_effect:{kind:'resisted',target_species:own.species}});
        own.hp-=3;
        v.opponent.revealed[0].hp_bucket_5pct--;
      }else if(action.startsWith('charge_0:')){
        own.energy_points-=own.charged_moves[0].energy_cost;
        emit('charged','self',own.species,{move_id:'LOW',shielded:false});
      }else if(action==='switch_1'){
        v.own.active_slot=1;
        v.own.switch_timer_ms=60000;
        v.legal_actions=['fast','wait'];
        emit('switch','self',v.own.team[1].species,{previous_species:own.species});
      }
      state.revision++;v.turn++;v.elapsed_ms+=500;
      if(action==='fast'&&attempt===2)return Response.json({error:'synthetic lost reply'},{status:502});
    }else throw Error('unexpected request');
    return Response.json(state);
  };
}
// Synthetic public snapshots. Each side winds up once across two timing
// updates and gets exactly one impact despite repeated packets and renders.
async function checkMotifs(){
  const opening=structuredClone(current), before=trace.sounds.length;
  const sleep=ms=>new Promise(done=>setTimeout(done,ms));
  stopBattleClock({reset:true});
  const present=view=>{
    current={...current,revision:current.revision+1,observation:view};
    render();stopBattleClock({reset:true});
  };
  const snapshot=structuredClone(opening.observation);
  snapshot.own.team[0].fast_move='FORCE_PALM';
  const sides=['self','opponent'];
  for(const turn of [2,3]){
    present({...snapshot,turn,fast_timing:sides.map(actor=>({actor,turns:3,left:4-turn,started_turn:1}))});
    await sleep(170);
  }
  const early=document.querySelectorAll('.hit-spark[data-visible=true]').length;
  const hits=sides.map((actor,i)=>({kind:'fast',actor,turn:3,seq:i+1,species:i?'four':'one',
    move_id:i?'INFESTATION':'FORCE_PALM',shielded:false}));
  const packet={...snapshot,turn:4,recent_events:[...hits,...hits]};
  present(packet);
  const visuals=['hit-spark','hit-own'].map(id=>{
    const node=$(id);
    return [node.dataset.visible,node.dataset.seq,node.textContent,node.dataset.fastStyle,
      getComputedStyle(node,'::after').content,node.getAnimations().length];
  });
  const tail=['hit-spark','hit-own'].map(id=>{
    const node=$(id),animation=node.getAnimations()[0];
    if(!animation)return null;
    const currentTime=animation.currentTime;
    animation.pause();
    const sample=t=>{animation.currentTime=t;return Number(getComputedStyle(node).opacity);};
    const result=[animation.effect.getTiming().duration,sample(36),sample(120)];
    animation.currentTime=currentTime;animation.play();
    return result;
  });
  present(structuredClone(packet));
  await sleep(430);
  const after=document.querySelectorAll('.hit-spark[data-visible=true]').length;
  const audio=trace.sounds.slice(before).map(x=>x.slice(0,2));
  current=opening;
  return {early,visuals,after,audio,tail};
}
// The HTTP contract has no terminal observation. Feed the last visible
// packet (with a public faint boundary), then the real terminal shape.
// Observe the production collector without calling render from the probe.
async function countChecks(){
  const opening=structuredClone(current), results=[];
  stopBattleClock({reset:true});
  const sleep=ms=>new Promise(done=>setTimeout(done,ms));
  const actions=trace.actions.length;
  for(const [side,n,cancel,early=false,separateFaint=false] of [
    ['self',1,''],['opponent',2,''],['self',1,'pause'],['opponent',2,'sync'],
    ['self',1,'','timeout'],['self',1,'',true],['opponent',2,'',true],['self',1,'',false,true]
  ]){
    const timeout=early==='timeout';
    const self=side==='self',species=self?'one':'four',moveId=self?'WATER_GUN':'LICK';
    current=structuredClone(opening);
    current.battle_id='count-'+side+'-'+(cancel||'ok')+(timeout?'-timeout':early?'-early':'')+(separateFaint?'-split':'');
    const collector=createFastCount(current,{side,species,moveId,oneTurnMoveIds:[moveId],requirePresentedHits:true});
    const feeds=[];
    fastCountExercise={battleId:current.battle_id,side,species,moveId,collector:{...collector,
      ingest(snapshot,presented){
        if(snapshot.revision===1)feeds.push([...(presented||[])]);
        return collector.ingest(snapshot,presented);
      }}};
    beginOpening();render();stopBattleClock({reset:true});
    const before=trace.sounds.length;
    const v=structuredClone(current.observation);
    v.turn=n+1;
    for(let seq=1;seq<=n;seq++)
      v.recent_events.push({seq,turn:seq,actor:side,species,kind:'fast',move_id:moveId,shielded:false});
    const beforeFaint=structuredClone(v);
    v.recent_events.push({seq:n+1,turn:v.turn,actor:self?'opponent':'self',species:self?'four':'one',kind:'faint'});
    if(self)v.opponent.revealed[0].fainted=true;
    else v.own.team[0].hp=0;
    v.phase='replace';v.legal_actions=self?['wait']:['switch_1','switch_2'];
    current={...current,revision:1,observation:(separateFaint||timeout)?beforeFaint:v};
    render();stopBattleClock({reset:true});
    const spark=$(self?'hit-spark':'hit-own');
    const visible=[];
    const observer=new MutationObserver(()=>{
      if(spark.dataset.visible==='true'&&spark.getClientRects().length)visible.push(Number(spark.dataset.seq));
    });
    observer.observe(spark,{attributes:true,attributeFilter:['data-visible']});
    const premature=feeds.length;
    if(separateFaint){
      // The follow-up response arrives during wind-up, without a switch.
      current={...current,revision:2,observation:v};
      render();stopBattleClock({reset:true});
    }
    if(cancel==='pause')$('hint-open').click();
    if(n===2)await sleep(FAST_WINDUP_MS+50);
    const partial=feeds.length;
    if(cancel==='sync'){
      await sleep(180);
      window.syncSnapshot=structuredClone(current);
      await syncState(current.battle_id);
      delete window.syncSnapshot;
    }
    const finish=()=>{
      current={...current,revision:current.revision+1,status:timeout?'truncated':'terminated',observation:null,
        result:{outcome:timeout?'timeout':'self_ko_win',turns:n,elapsed_ms:n*500}};
      render();
    };
    const hidden=$('fast-count-result').hidden;
    if(early){
      finish();
      if(!$('battle').inert||$('end').hidden||!$('fast-count-form').hidden)
        throw Error('end controls must be available without exposing a premature grade');
    }
    await sleep(650);
    observer.disconnect();
    const atRest=structuredClone(feeds);
    const audio=trace.sounds.slice(before).map(x=>x[0]);
    if(cancel==='pause')$('hint-close').click();
    if(!early)finish();
    const note=$('timeout-review-note');
    if(note.hidden===timeout||$('review-wrap').hidden!==timeout||$('rematch').hidden||
       (timeout?!note.textContent.includes('勝敗は未判定'):!!note.textContent))
      throw Error('timeout reflection, KO review or rematch visibility incorrect');
    if(!$('battle').hidden||$('battle').inert)throw Error('terminal field was not retired');
    const answer=!!$('fast-count-form').getClientRects().length;
    if(answer){
      $('fast-count-guess').value=String(n);
      $('fast-count-form').requestSubmit();
    }
    results.push({side,n,cancel,early,separateFaint,premature,partial,visible,atRest,audio,hidden,answer,
      state:collector.current().state,actual:fastCountExercise.grade?.actual??null,feeds});
  }
  return {results,extraSteps:trace.actions.length-actions,errors:trace.errors};
}
async function browserTest(send,width){
  const {targetId}=await send('Target.createTarget',{url:'about:blank'});
  const {sessionId}=await send('Target.attachToTarget',{targetId,flatten:true});
  const call=(method,params)=>send(method,params,sessionId);
  const evaluate=async expression=>{
    const r=await call('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
    if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
    return r.result.value;
  };
  const wait=async(expr,ms=3000)=>{
    for(const end=Date.now()+ms;Date.now()<end;){
      if(await evaluate(expr))return;
      await delay(15);
    }
    throw Error(expr+' timed out '+JSON.stringify(await evaluate('[trace,document.getElementById("status")?.textContent]')));
  };
  const touch=(type,point)=>call('Input.dispatchTouchEvent',{type,touchPoints:point?[point]:[]});
  const tap=async(selector,i=0)=>{
    if(process.argv.includes('--verbose'))console.log(width,'tap',selector,i);
    const point=await evaluate('('+((selector,i)=>{
      const el=document.querySelectorAll(selector)[i];
      el.scrollIntoView({block:'center',behavior:'instant'});
      const r=el.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;
      if(!el.closest('button')?.contains(document.elementFromPoint(x,y))&&!el.contains(document.elementFromPoint(x,y)))throw Error('obstructed '+selector+' '+x+' '+y);
      return {x,y};
    })+')('+JSON.stringify(selector)+','+i+')');
    await touch('touchStart',point);await touch('touchEnd');await delay(45);
  };
  const select=async(id,value)=>{
    await evaluate("(()=>{const el=$('"+id+"');el.scrollIntoView({block:'center'});if(!el.getClientRects().length)throw Error('select hidden');el.value='"+value+"';el.dispatchEvent(new Event('change',{bubbles:true}));})()");
  };
  const reduced=width===320;
  await call('Emulation.setDeviceMetricsOverride',{width,height:800,deviceScaleFactor:1,mobile:true});
  await call('Emulation.setTouchEmulationEnabled',{enabled:true});
  await call('Emulation.setEmulatedMedia',{features:[{name:'prefers-reduced-motion',value:reduced?'reduce':'no-preference'}]});
  await call('Page.enable');
  await call('Page.bringToFront');
  await call('Network.enable');
  await call('Network.setBlockedURLs',{urls:['*']});
  const {frameTree}=await call('Page.getFrameTree');
  await call('Page.setDocumentContent',{frameId:frameTree.frame.id,
    html:html.replace('<script>',()=>'<script>('+fixture+')()</script><script>')});
  await wait('loaded&&!busy');
  await evaluate("(()=>{const play=battleSfx.play;battleSfx.play=(ctx,kind,options)=>{const ok=play(ctx,kind,options);if(ok)trace.sounds.push([kind,options.actor,options.key]);return ok;};})()");
  await tap('#settings-open');
  if(await evaluate("document.querySelector('[data-show=lastmove]').checked"))await tap('[data-show=lastmove]');
  assert(await evaluate("!document.querySelector('[data-show]:checked')"),'all optional battle helpers off');
  await tap('#enemy-sound');await tap('#scene-sound');await tap('#settings-close');
  await select('practice-format','quick');await select('quick-opponent','custom');
  for(const [side,names] of [['own',['one','two','three']],['cpu',['four','five','six']]]){
    for(const [i,text] of names.entries()){
      await tap('#quick-'+side+'-slots .slot-species',i);
      await call('Input.insertText',{text});
    }
  }
  await wait("!$('quick-start').disabled");
  await tap('#quick-start');await wait("!$('battle').hidden&&!busy");
  async function verifyCount(){
    const report=await evaluate('('+countChecks+')()');
    console.log(width+'px counts',JSON.stringify(report.results.map(r=>[r.side,r.separateFaint?'split faint':r.early==='timeout'?'timeout':r.early?'early end':r.cancel,r.visible,r.atRest,r.actual,r.state])));
    assert.deepEqual(report.errors,[]);assert.equal(report.extraSteps,0);
    for(const r of report.results){
      const expected=r.n===1?[1]:[1,2];
      const shown=r.cancel?expected.slice(0,-1):expected;
      assert.equal(r.premature,0);
      if(r.n===2)assert.equal(r.partial,0);
      assert.deepEqual(r.visible,shown);
      assert.deepEqual(r.atRest,[shown]);
      assert.deepEqual(r.feeds,[shown]);
      const phases=r.cancel==='pause'?['windup']:r.n===1?['windup','fast']:
        r.cancel?['windup','fast','windup']:['windup','fast','windup','fast'];
      assert.deepEqual(r.audio,r.early==='timeout'?phases:r.separateFaint?['windup','faint','fast']:['faint',...phases]);
      const ungraded=!!r.cancel||r.early==='timeout';
      assert(r.hidden);assert.equal(r.answer,!ungraded);
      assert.equal(r.state,ungraded?'unverified':'graded');assert.equal(r.actual,ungraded?null:r.n);
    }
  }
  if(process.argv.includes('--counts-only')){await verifyCount();return;}
  const gauge=()=>evaluate("Array.from(document.querySelectorAll('#actions button[data-action^=charge_]:not([hidden])'),b=>{const s=getComputedStyle(b.querySelector('i'));return [b.querySelector('.move-stacks').textContent,s.backgroundImage,s.backgroundColor,b.disabled]})");
  const startGauge=await gauge();
  assert.equal(startGauge[0][0],'×2');assert.match(startGauge[0][1],/33\.33/);
  assert.match(startGauge[1][1],/55\.55/);
  const layout=await evaluate("(()=>{const box=s=>document.querySelector(s).getBoundingClientRect(),a=box('#fighter-own'),b=box('#fighter-enemy'),g=box('.move-gauge'),f=box('.field-plane'),sw=box('#field-switch');return [innerWidth,document.documentElement.scrollWidth,a.x<b.x&&a.y>b.y,g.width,g.height,g.bottom<=f.bottom&&g.top>=sw.bottom,g.x>=0&&sw.right<=innerWidth];})()");
  assert.deepEqual(layout.slice(0,3),[width,width,true]);assert(layout[3]>=54&&layout[3]===layout[4]&&layout[5]&&layout[6],JSON.stringify(layout));
  await tap('#battle-tap');await tap('#battle-tap');
  await wait("trace.actions[0]==='fast'");
  await delay(340);
  assert.deepEqual(await evaluate("[trace.starts.length,document.querySelectorAll('.hit-spark[data-visible=true]').length,document.querySelectorAll('[data-motion-kind=fast]').length]"),[0,0,0]);
  await wait('trace.sounds.length>=2');
  const launch=await evaluate("['own','enemy'].map(s=>{const f=$('fighter-'+s),anim=f.querySelector('.fighter-body').getAnimations()[0];return [f.dataset.motionKind,f.dataset.cueVisible,anim?new DOMMatrix(anim.effect.getKeyframes()[2].transform).m41:0,$(s+'-hit-label').hidden]})");
  assert.deepEqual(launch,[['fast','true',reduced?0:19,true],['fast','true',reduced?0:-19,true]]);
  assert(await evaluate("!document.querySelector('.hit-spark[data-visible=true]')"));
  assert.deepEqual(await evaluate("trace.starts"),['triangle','triangle']);
  await wait('trace.sounds.length===4');
  const impacts=await evaluate("['hit-spark','hit-own'].map((id,i)=>{const el=$(id),r=el.getBoundingClientRect(),label=$((i?'own':'enemy')+'-hit-label');return [el.dataset.visible,el.dataset.fastStyle,el.getAnimations().length,label.textContent,!label.hidden,r.width>0&&r.left>=0&&r.right<=innerWidth&&r.top>0&&r.bottom<innerHeight]})");
  assert.deepEqual(impacts,[['true','shot',reduced?0:1,'効果ばつぐん！',true,true],['true','sweep',reduced?0:1,'いまひとつ…',true,true]]);
  assert(await evaluate("['own','enemy'].every(s=>{const l=$(s+'-hit-label').getBoundingClientRect(),hp=$(s+'-hp').getBoundingClientRect();return l.left>=0&&l.right<=innerWidth&&l.bottom<hp.top&&hp.top-l.bottom<5})"));
  assert.deepEqual(await evaluate("trace.sounds.map(x=>x.slice(0,2))"),[['windup','self'],['windup','opponent'],['fast','self'],['fast','opponent']]);
  await delay(350);
  await tap('#battle-tap');await wait('trace.recoveries===1&&!busy');
  await delay(250);
  assert.equal(await evaluate("trace.starts.length"),4);
  assert(await evaluate("!document.querySelector('.hit-spark[data-visible=true]')&&$('own-hit-label').hidden&&$('enemy-hit-label').hidden"));
  const exact=await gauge();assert.equal(exact[0][0],'×3');assert.equal(exact[0][1],'none');
  const brightness=color=>color.match(/\d+/g).reduce((sum,n)=>sum+Number(n),0);
  assert(brightness(exact[0][2])<brightness(exact[1][2]),'third full layer darker than second');
  await tap('#battle-tap');await wait('trace.starts.length===8');
  assert.deepEqual(await evaluate('trace.starts'),Array(2).fill(['triangle','triangle','sine','sine']).flat());
  assert.equal(await evaluate('new Set(trace.sounds.map(x=>x[2])).size'),8);
  const cap=await gauge();assert.match(cap[0][1],/33\.33/);assert.match(cap[1][1],/22\.22/);
  await tap('[data-action=charge_0] .move-gauge');
  await wait("!$('swipe-board').hidden");
  await wait("!!document.querySelector('.swipe-target:not([hidden])')");
  const p=await evaluate("(()=>{const el=document.querySelector('.swipe-target:not([hidden])'),r=el.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2};})()");
  if(process.argv.includes('--verbose'))console.log(width,'swipe',p);
  await touch('touchStart',p);await touch('touchMove',{x:p.x-20,y:p.y+12});await touch('touchEnd');
  await wait("+$('swipe-board').dataset.hitCount>0");
  await wait("trace.actions.some(x=>/^charge_0:[1-9]/.test(x))&&!busy",6500);
  assert.deepEqual(await gauge(),startGauge);
  await tap('[data-action=switch_1]');await wait("trace.actions.includes('switch_1')&&!busy");
  const switched=await gauge();
  assert(switched.every(([n,img,color,disabled])=>!n&&img==='none'&&color==='rgba(0, 0, 0, 0)'&&disabled));
  await tap('#settings-open');await tap('#menu-end-battle');await wait("!$('setup').hidden&&!busy");
  const trace=await evaluate('window.trace');
  assert.deepEqual(trace.errors,[]);
  assert.deepEqual(trace.actions.filter(x=>x!=='wait').map(x=>x.split(':')[0]),['fast','fast','fast','charge_0','switch_1']);
  console.log(width+'px reduced='+reduced+' PASS',JSON.stringify({layout,launch,impacts,starts:trace.starts,actions:trace.actions}));
  // Exercise the visible quiz entry, a real paced turn and the result form.
  const side=reduced?'self':'opponent',guess=reduced?1:2;
  await evaluate("window.quiz='"+side+"'");
  await tap('#fast-count-setup summary');await select('fast-count-side',side);
  await tap('#quick-start');await wait("!$('battle').hidden&&!busy");
  await tap('#battle-tap');
  await wait("!$('end').hidden",4500);
  await wait("$('battle').hidden");
  assert(await evaluate("!$('fast-count-form').hidden"),'a complete visible window must be graded');
  await tap('#fast-count-guess');await call('Input.insertText',{text:String(guess)});
  await tap('#fast-count-submit');
  const score=await evaluate("$('fast-count-feedback').textContent");
  assert.equal(score,'正解！実際の命中：'+guess+'回 · 誤差：0回');
  assert.deepEqual(await evaluate('trace.actions.slice(-2)'),['fast','wait']);
  console.log(width+'px '+side+' quiz PASS',score);
  await tap('#close');await wait("!$('setup').hidden&&!busy");
  await evaluate('delete window.quiz');
  await tap('#quick-start');await wait("!$('battle').hidden&&!busy");
  const motifs=await evaluate('('+checkMotifs+')()');
  const animations=reduced?0:1;
  const {tail,...cues}=motifs;
  assert.deepEqual(cues,{early:0,after:0,visuals:[
    ['true','1','◉','pulse','"✧"',animations],['true','2','∴','swarm','"∵"',animations]],
    audio:[['windup','self'],['windup','opponent'],['fast','self'],['fast','opponent']]});
  if(reduced)assert.deepEqual(tail,[null,null]);
  else{
    assert.equal(tail[0][0],240);assert.equal(tail[1][0],240);
    assert.ok(tail.every(sample=>sample[1]>.90),JSON.stringify(tail));
    assert.ok(tail[0][2]<.80&&tail[1][2]>.85,JSON.stringify(tail));
  }
  console.log(width+'px pulse/swarm, tails and duplicate packets PASS');
  await verifyCount();
  await send('Target.closeTarget',{targetId});
}

async function main(width){
  const dir=mkdtempDisposableSync(resolve(require('node:os').tmpdir(),'.battle-browser-'));
  const child=spawn(process.env.CHROME_BIN||'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
    ['--headless=new','--no-sandbox','--disable-gpu','--disable-background-networking','--disable-sync','--disable-extensions',
     '--disable-component-update','--no-first-run','--no-default-browser-check','--host-resolver-rules=MAP * ~NOTFOUND',
     '--disable-backgrounding-occluded-windows','--disable-renderer-backgrounding','--disable-background-timer-throttling',
     '--remote-debugging-port=0','--user-data-dir='+dir.path,'about:blank'],{windowsHide:true,stdio:['ignore','ignore','pipe']});
  const exited=once(child,'exit');
  let socket,send;
  try{
    const url=await new Promise((done,fail)=>{
      const timeout=setTimeout(()=>fail(Error('browser startup timeout')),12000);
      child.stderr.on('data',chunk=>{
        const match=chunk.toString().match(/DevTools listening on (ws:\/\/127\.0\.0\.1:\d+\/devtools\/browser\/[^\s]+)/);
        if(match){clearTimeout(timeout);done(match[1]);}
      });
      exited.then(()=>{clearTimeout(timeout);fail(Error('browser exited'));},fail);
    });
    socket=new WebSocket(url);
    await once(socket,'open');
    let id=0;
    const pending=new Map();
    socket.onmessage=e=>{
      const msg=JSON.parse(e.data);
      if(msg.method?.includes('Dialog')||msg.method?.includes('crashed'))console.log(msg.method);
      pending.get(msg.id)?.(msg);pending.delete(msg.id);
    };
    send=(method,params={},sessionId)=>new Promise((done,fail)=>{
      // Cold Windows touch dispatch and the multi-round count probe can
      // outlast 10s. Only extend CDP transport, not in-page cue deadlines.
      const transportMs=method==='Input.dispatchTouchEvent'||params.expression?.includes('function countChecks(')?65000:10000;
      const timeout=setTimeout(()=>fail(Error(method+' timeout '+(params.expression||params.type||'').slice(0,90))),transportMs);
      pending.set(++id,msg=>{clearTimeout(timeout);if(msg.error)fail(Error(msg.error.message));else done(msg.result);});
      socket.send(JSON.stringify({id,method,params,sessionId}));
    });
    console.log((await send('Browser.getVersion')).product);
    await browserTest(send,width);
  }finally{
    if(send)await send('Browser.close').catch(()=>{});
    else child.kill();
    socket?.close();
    await exited;
    dir.remove();
  }
}
const requested=process.argv.find(arg=>arg.startsWith('--width='));
const widths=requested?[Number(requested.slice(8))]:[320,390];
assert(widths.every(width=>[320,390].includes(width)),'expected --width=320 or --width=390');
(async()=>{for(const width of widths)await main(width);})().catch(error=>{console.error(error);process.exitCode=1;});
