'use strict';
const assert=require('node:assert/strict');
const {spawn,spawnSync}=require('node:child_process');
const {chromium}=require('playwright');
const {capturePgtmVisible}=require('../tools/pgtm-browser-bridge/capture');
const manifest=require('../tools/pgtm-browser-bridge/manifest.json');
const oracle='https://www.pg-tournament-manager.com',
 tournament='bb000000-0000-4000-8000-000000000001',
 match='bb000000-0000-4000-8000-000000000002',
 second='bb000000-0000-4000-8000-000000000003',
 season='/ja/tournaments/'+tournament,
 self='SyntheticSelf', opposite='SyntheticRival';
const code=`
import importlib.util,os,runpy,sys,tempfile
storage=tempfile.TemporaryDirectory()
import pvpoke_tournament_public
pvpoke_tournament_public.bracket=lambda tid:dict(rows=[dict(name="SyntheticSelf",matches=[["bb000000-0000-4000-8000-000000000002","○2-1"],["bb000000-0000-4000-8000-000000000003","●0-2"]])])
os.environ.update(PVP_TOURNAMENT_AI_STORAGE_DIR=storage.name,PVP_TOURNAMENT_AI_ENABLED="0")
candidate=os.environ.get("PGTM_UI_CANDIDATE")
if candidate:
 sys.path.insert(0,os.getcwd())
 spec=importlib.util.spec_from_file_location("pvpoke_party_ui",os.path.join(candidate,"pvpoke_party_ui.py"))
 m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m
 import pathlib
 orig=pathlib.Path.read_text
 def read(self,*args,**kw):
  if str(self).startswith(candidate) and not self.exists():return orig(pathlib.Path.cwd()/self.name,*args,**kw)
  return orig(self,*args,**kw)
 pathlib.Path.read_text=read;spec.loader.exec_module(m);pathlib.Path.read_text=orig
runpy.run_path("tests/party_strategy_fixture_server.py",run_name="__main__")
`;
const game=(n,win)=>'<div data-slot="card"><div data-slot="card-header"><h3 data-slot="card-title">ゲーム '+n+'</h3><span data-slot="badge">確定</span><span data-slot="badge">勝者: '+win+'</span></div></div>';
const fixture=(url)=>{
 if(url.endsWith('/bracket'))return '<main><table><tbody><tr><th>'+self+'X</th><td><a href="'+season+'/matches/'+second+'">○2-0</a></td></tr><tr><th>'+self+'</th><td><a href="'+season+'/matches/'+match+'">○2-0</a></td><td><a hidden href="'+season+'/matches/'+second+'">○2-0</a></td><td><a href="https://other.invalid'+season+'/matches/'+match+'">別</a></td></tr></tbody></table></main>';
 return '<main><div data-slot="card"><header data-slot="card-header"><h2 data-slot="card-title">'+self+' vs '+opposite+'</h2><span data-slot="badge">BO3</span><span data-slot="badge">R7 · テーブル1</span><span data-slot="badge">確定済み</span></header></div><div data-slot="card-content">パーティ・選出情報はプレイヤーとスタッフのみ閲覧可能です</div><div data-slot="card"><header data-slot="card-header"><h2 data-slot="card-title">ゲーム履歴</h2></header>'+game(1,self)+game(2,self)+'</div></main>';
};
if(!process.env.PGTM_TEST_WIDTH){
 // Independent sessions keep the onboarding, reconnect and bulk flows below the real request limit.
 for(const width of [320,390])for(const scenario of ['public','bridge','review']){
  const child=spawnSync(process.execPath,[__filename],{
   env:{...process.env,PGTM_TEST_WIDTH:String(width),PGTM_SCENARIO:scenario},stdio:'inherit'});
  if(child.error)throw child.error;
  if(child.status!==0)process.exit(child.status||1);
 }
 process.exit(0);
}
(async()=>{
 assert.deepEqual(manifest.permissions,['activeTab','scripting','storage']);assert(!manifest.host_permissions&&!manifest.content_scripts&&!manifest.externally_connectable);
 const server=spawn('python',['-B','-c',code],{env:process.env,stdio:['ignore','pipe','pipe']});
 let browser,stderr='';
 try{
  server.stderr.on('data',s=>stderr+=s);
  const conf=await new Promise((resolve,reject)=>{
   let b='';server.stdout.on('data',x=>{b+=x;const i=b.indexOf('\n');if(i>=0)resolve(JSON.parse(b.slice(0,i)));});
   server.on('exit',c=>reject(Error('fixture '+c+' '+stderr)));
  });
  for(const width of [Number(process.env.PGTM_TEST_WIDTH)]){
   browser=await chromium.launch({headless:true,executablePath:process.env.STRATEGY_CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
   const context=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width,height:844}});
   const page=await context.newPage();
   const external=[],requests=[],errors=[];
   page.on('pageerror',e=>errors.push(e.message));
   await page.route('**/*',route=>{
    const u=route.request().url();
    if(u.startsWith(conf.url+'/')){if(u.endsWith('/app-api/tournament-analysis')){
     assert.equal(route.request().headers().authorization,'Bearer '+conf.key);
     const body=route.request().postDataJSON();
     requests.push(body);
    }return route.continue();}
    if(u.startsWith(oracle+season))return route.fulfill({body:'<!doctype html><html lang="ja"><meta charset="utf-8">'+fixture(u),contentType:'text/html'});
    external.push(u);return route.abort();
   });
   await page.goto(oracle+season+'/bracket');
   assert.deepEqual(await page.evaluate(capturePgtmVisible,self),{kind:'bracket',tournament,links:[season+'/matches/'+match]});
   assert((await page.evaluate(capturePgtmVisible,'Synthetic')).error);
   await page.goto(oracle+season+'/matches/'+match);
   assert((await page.evaluate(capturePgtmVisible,'SyntheticUnknown')).error);
   const record=await page.evaluate(capturePgtmVisible,self);
   assert.deepEqual(record,{kind:'match',name:self,tournament,match,opponent:opposite,series:7,games:[{game:1,outcome:'win'},{game:2,outcome:'win'}],restricted:true});
   const observedFake=await page.evaluate(({self,opposite})=>{
    const root=document.querySelector('main');
    root.querySelector('main > [data-slot="card-content"]')?.remove();
    const roster=document.createElement('div');roster.setAttribute('data-slot','card');
    roster.innerHTML='<h2 data-slot="card-title">両プレイヤーのパーティ</h2><div data-slot="card-content"><div></div></div>';
    root.append(roster);
    const who=[self,opposite], mon=(i,k)=>'<div><div class="flex items-center"><div><img alt="Species-'+k+'-'+i+'"></div><div><div>Synthetic Form '+i+'</div><div>CP '+(1450+k*6+i)+'</div></div></div><div><div><span>type</span><span>Move A</span></div><div><span>type</span><span>Move B</span></div><div><span>type</span><span>Move C</span></div></div></div>';
    who.forEach((who,k)=>roster.querySelector('[data-slot="card-content"] > div').insertAdjacentHTML('beforeend','<div><h4>'+who+'</h4><div>'+Array.from({length:6},(_,i)=>mon(i,k)).join('')+'</div></div>'));
    const games=Array.from(root.querySelectorAll('[data-slot="card-title"]')).filter(e=>/^ゲーム [1-3]$/.test(e.innerText.trim()));
    games.forEach((title,g)=>{
     const content=document.createElement('div');content.setAttribute('data-slot','card-content');content.append(document.createElement('div'));
     title.closest('[data-slot="card"]').append(content);
     who.forEach((name,k)=>{
      const frame=document.createElement('div');
      frame.innerHTML='<div></div><div>'+[5,g,2].map(i=>'<div><img alt="Species-'+k+'-'+i+'"><span>CP '+(1450+k*6+i)+'</span></div>').join('')+'</div>';
      frame.firstElementChild.append(document.createTextNode(name),document.createTextNode(' 勝利'));
      content.firstElementChild.append(frame);
     });
    });
    return games.length;
   },{self,opposite});
   assert.equal(observedFake,2);
   await page.addScriptTag({content:require('node:fs').readFileSync('tools/pgtm-browser-bridge/observed.js','utf8')});
   const enriched=await page.evaluate(capturePgtmVisible,self);
   assert.deepEqual(enriched.observed.rosters.map(r=>[r.player,r.cards.length]),[[self,6],[opposite,6]]);
   assert.deepEqual(enriched.observed.games.map(g=>g.groups.map(r=>r.cards.length)),[[3,3],[3,3]]);
   await page.goto(conf.url+'/app/party');await page.locator('#key').fill(conf.key);await page.locator('#login').tap();
   await page.waitForSelector('#workspace:not([hidden])');await page.locator('[data-tab=selection]').tap();
   await page.locator('#tourPgtm > summary').tap();
   if(process.env.PGTM_SCENARIO==='public'){
    await page.locator('#tourPgtmUrl').fill(oracle+season+'/bracket');
    await page.locator('#tourPgtmPublic').tap();
    await page.locator('#tourPgtmParticipant').selectOption('0');
    await page.getByText(/自分の行を保存しました/).waitFor();
    assert.match(await page.locator('#tourPgtmScores').innerText(),/セット 1勝1敗 . ゲーム 2勝3敗/);
    await page.reload();
    await page.waitForSelector('#workspace:not([hidden])');await page.locator('[data-tab=selection]').tap();
    await page.locator('#tourRegistryKey').fill(conf.key);
    await page.getByRole('button',{name:'接続して復元'}).tap();
    await page.locator('#tourRegistryReconnect').waitFor({state:'hidden'});
    await page.locator('#tourPgtm > summary').tap();
    await page.locator('#tourPgtmScores').getByText(/セット 1勝1敗/).waitFor();
    assert.equal(await page.locator('#tourPgtmSelf').inputValue(),self);
    assert.equal(requests.filter(x=>x.operation==='pgtm-bracket').length,1);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    assert.deepEqual(external,[]);assert.deepEqual(errors,[]);
    console.log(width,'public row and reload PASS');return;
   }
   await page.locator('#tourPgtmSelf').fill(self);
   await page.locator('#tourPgtmUrl').fill('https://untrusted.invalid/ja/tournaments/'+tournament);
   assert.equal(await page.locator('#tourPgtmOpen').isVisible(),false);
   await page.locator('#tourPgtmUrl').fill(oracle+season+'/bracket');
   assert.equal(await page.locator('#tourPgtmOpen').getAttribute('href'),oracle+season+'/bracket');
   const direct=oracle+season+'/matches/'+match;
   await page.locator('#tourPgtmUrl').fill(direct+'/?ignored=1#not-sent');
   assert.equal(await page.locator('#tourPgtmOpen').getAttribute('href'),direct);
   assert.match(await page.locator('#tourPgtmOpen').innerText(),/対戦詳細/);
   assert.equal(await page.locator('#tourPgtmOpen').getAttribute('rel'),'noopener noreferrer');
   await page.locator('#tourPgtmOpen').evaluate(el=>{el.addEventListener('click',ev=>ev.preventDefault(),{once:true});el.click();});
   assert.match(await page.locator('#tourPgtmStatus').innerText(),/まだ読み取っていません/);
   assert.equal(await page.locator('#tourPgtmStage').isVisible(),false);
   assert.equal(await page.locator('#tourPgtmRows li').count(),0);
   const text=await page.locator('#tourPgtm').innerText();
   assert.match(text,/Firefox版は対戦詳細を1件ずつ/);
   assert.match(text,/自分の行から取り込みたい対戦/);
   assert.match(text,/一括読み取りはPC Chromium版のみ/);
   assert.match(text,/この名前を一時記憶/);
   assert.match(text,/厳選アプリの確認画面に渡す/);
   const push=payload=>page.evaluate(data=>{document.getElementById('tourPgtm').dispatchEvent(new CustomEvent('pokemoniv:pgtm-preview',{detail:JSON.stringify(data)}));},payload);
   await push({name:self,tournament,expires:Date.now()+60000,matches:[{...record,name:'Incorrect'}]});
   assert.equal(await page.locator('#tourPgtmStage').isVisible(),false);
   await push({name:self,tournament,expires:Date.now()-1000,matches:[record]});
   assert.equal(await page.locator('#tourPgtmStage').isVisible(),false);
   assert.match(await page.locator('#tourPgtmStatus').innerText(),/期限/);
   await page.locator('[data-tab=compose]').tap();
   assert.equal(await page.locator('#tourPgtm').isVisible(),false);
   await push({name:self,tournament:'cc000000-0000-4000-8000-000000000001',expires:Date.now()+60000,
     matches:[{...record,tournament:'cc000000-0000-4000-8000-000000000001'}]});
   assert.equal(await page.locator('#tourPgtm').isVisible(),false,'Wrong event does not switch views');
   await push({name:self,tournament,expires:Date.now()+60000,matches:[record]});
   assert.equal(await page.locator('[data-tab=selection]').getAttribute('aria-pressed'),'true');
   assert.match(await page.locator('#tourPgtmRows').innerText(),/SyntheticRival.+R7.+第1試合 勝ち/);
   assert.match(await page.locator('#tourPgtmStatus').innerText(),/未保存.*編成 0対戦.*選出 0対戦/);
   const csv=page.locator('#tourCsvText');
   const details=page.locator('#tourCsv');
   if(!await details.evaluate(e=>e.open))await details.locator('summary').tap();
   await csv.fill('未保存の手入力');
   await page.locator('#tourPgtmStage').tap();assert.equal(await csv.inputValue(),'未保存の手入力');
   await csv.fill('');await page.locator('#tourPgtmStage').tap();
   assert.equal(await page.locator('#tourCsvKind').inputValue(),'games-multi');
   assert.equal(await csv.inputValue(),['相手名,大会ID,セット番号,試合番号,先発,控え1,控え2,勝敗',opposite+','+tournament+',7,1,?,?,?,勝ち',opposite+','+tournament+',7,2,?,?,?,勝ち'].join('\n'));
   // The app must enforce expiry at the user's staging click, not just at receipt.
   await page.evaluate(()=>{window.originalPgtmTestNow=Date.now;});
   const clock=n=>page.evaluate(t=>{Date.now=()=>t;},n);
   const expiry=1700000001000;
   const type=page.locator('#tourCsvKind');
   const pgtmStage=page.locator('#tourPgtmStage');
   const pgtmStatus=page.locator('#tourPgtmStatus');
   const expectedCSV=['相手名,大会ID,セット番号,試合番号,先発,控え1,控え2,勝敗',opposite+','+tournament+',7,1,?,?,?,勝ち',opposite+','+tournament+',7,2,?,?,?,勝ち'].join('\n');
   try{
    for(const delta of [-1,0,1]){
     for(const raw of ['', ' \r\n\t', ' メモ,手入力\r\n"😀",?  \r\n']){
      await csv.evaluate((e,v)=>{e.value=v;},raw);
      const before=await csv.inputValue(), beforeKind=await type.inputValue();
      await clock(expiry-1000);
      await push({name:self,tournament,expires:expiry,matches:[record]});
      assert.equal(await pgtmStage.isVisible(),true);
      await clock(expiry+delta);await pgtmStage.tap();
      if(delta<0&&before===''){
       assert.equal(await csv.inputValue(),expectedCSV);
      }else{
       assert.equal(await csv.inputValue(),before);
       assert.equal(await type.inputValue(),beforeKind);
       if(delta>=0){
        assert.equal(await pgtmStage.isVisible(),false);
        assert.equal((await page.locator('#tourPgtmRows').innerText()).trim(),'');
        assert.match(await pgtmStatus.innerText(),/期限/);
        // Do not rewind the clock for recovery; issue a fresh candidate.
        await csv.evaluate(e=>{e.value='';});
        await push({name:self,tournament,expires:expiry+1000,matches:[record]});
        await pgtmStage.tap();
        assert.equal(await csv.inputValue(),expectedCSV);
       }
      }
     }
    }
   }finally{await page.evaluate(()=>{Date.now=window.originalPgtmTestNow;delete window.originalPgtmTestNow;});}
   // Exercise extension-captured observation through the authenticated app's event
   // receiver; the preview must start hidden and never mutate legacy CSV.
   await csv.evaluate(e=>{e.value='手入力\r\n"😀"  ';});
   const oldCsvValue=await csv.inputValue(),oldKind=await type.inputValue();
   await push({name:self,tournament,expires:Date.now()+60000,matches:[enriched]});
   const observed=page.locator('.tour-pgtm-observation');
   assert.equal(await observed.locator('li').count(),0);
   await observed.getByRole('button',{name:'編成と選出を確認する（未保存）'}).tap();
   assert.equal(await observed.locator('li').count(),12);
   assert.match(await observed.innerText(),/CP 1450.*技（種別未確定）/);
   assert.match(await observed.innerText(),/Synthetic Form 0、Synthetic Form 2、Synthetic Form 5（順不同）/);
   assert.equal(await csv.inputValue(),oldCsvValue);assert.equal(await type.inputValue(),oldKind);
   const changedObservation={...enriched,observed:{...enriched.observed,rosters:enriched.observed.rosters.map((r,i)=>i===1?{...r,player:'Different Rival'}:r)}};
   await push({name:self,tournament,expires:Date.now()+60000,matches:[changedObservation]});
   assert.equal(await observed.count(),0);
   assert.match(await page.locator('#tourPgtmRows').innerText(),/SyntheticRival.+第1試合/);
   // Opening Selection restores the owner’s registry once. Receiving/staging
   // an extension observation is local and must not cause a database write.
   assert.deepEqual(requests.filter(x=>x.operation!=='pgtm-recent'),[{operation:'list-opponents'}]);
   const request= (operation,args={})=>page.evaluate(([operation,args])=>api('tournament-analysis',{operation,...args},key),[operation,args]);
   assert.deepEqual(external,[]);assert.deepEqual(errors,[]);

   // Real API via the authenticated fixture only: explicit registered opponent
   // binding, draft, backend preview, then user-equivalent Save.
   const savedName=opposite+String(width);
   const synthetic=await page.evaluate(async(name)=>{
    const ids=Object.keys(catalog).slice(0,6);
    const slots=ids.map((species,i)=>({species,cp:1456+i,fast:null,charged1:null,charged2:null}));
    const saved=await api('tournament-analysis',{operation:'save-roster',name,slots},key);
    return {ids,saved,slots};
   },savedName);
   assert.equal(synthetic.ids.length,6);
   const scoped=structuredClone(enriched);
   const ownCards=scoped.observed.rosters.find(x=>x.player===self).cards;
   const ownIcons=new Map(ownCards.map((c,i)=>[c.iconIdentity,i]));
   ownCards.forEach((c,i)=>{c.species=synthetic.ids[i];});
   for(const game of scoped.observed.games){
    const cards=game.groups.find(g=>g.player===self).cards;
    for(const c of cards)c.species=synthetic.ids[ownIcons.get(c.iconIdentity)];
    cards.sort((a,b)=>ownIcons.get(b.iconIdentity)-ownIcons.get(a.iconIdentity));
   }
   scoped.match=width===320?match:second;scoped.opponent=savedName;
   const opp=scoped.observed.rosters.find(x=>x.player===opposite);
   const iconMap=new Map();
   opp.cards.forEach((c,i)=>{iconMap.set(c.iconIdentity,i);c.species=synthetic.ids[i];c.cpLabel='CP '+synthetic.slots[i].cp;});
   for(const g of scoped.observed.games)for(const group of g.groups)if(group.player===opposite)
    for(const c of group.cards){const i=iconMap.get(c.iconIdentity);c.species=synthetic.ids[i];c.cpLabel='CP '+synthetic.slots[i].cp;}
   opp.player=savedName;
   for(const g of scoped.observed.games)for(const group of g.groups)if(group.player===opposite)group.player=savedName;
   // Give the first visible group a non-canonical display order.
   scoped.observed.games[0].groups.find(x=>x.player===savedName).cards
     .sort((a,b)=>iconMap.get(b.iconIdentity)-iconMap.get(a.iconIdentity));
   const publish=()=>push({name:self,tournament,expires:Date.now()+60000,matches:[scoped]});
   const staged=page.locator('.tour-pgtm-stage-observation');
   const separateForm=structuredClone(scoped);
   separateForm.observed.rosters.find(x=>x.player===savedName).cards[0].form='Unverified separate form';
   await csv.evaluate(e=>e.value='');
   await push({name:self,tournament,expires:Date.now()+60000,matches:[separateForm]});
   await observed.getByRole('button',{name:'編成と選出を確認する（未保存）'}).tap();
   assert.match(await observed.innerText(),/Unverified separate form/);
   const beforeUnconfirmed=requests.length;
   await staged.tap();
   await page.locator('#tourPgtmStatus').getByText(/一意に確認できません/).waitFor();
   assert.equal(await csv.inputValue(),'');
   assert.equal(requests.length,beforeUnconfirmed);
   await publish();
   await observed.getByRole('button',{name:'編成と選出を確認する（未保存）'}).tap();
   await csv.evaluate(e=>e.value=' \t\n ');
   const beforeCalls=requests.length;
   await staged.tap();
   assert.equal(await csv.inputValue(),' \t\n ');
   assert.equal(requests.length,beforeCalls);
   await csv.evaluate(e=>e.value='');
   await staged.tap();
   await page.locator('#tourPgtmStatus').getByText(/相手の順不同の選出をCSV下書き/).waitFor();
   assert.match(await csv.inputValue(),/先発,控え1,控え2,勝敗,選出確認1/);
   assert.match(await csv.inputValue(),new RegExp(synthetic.saved.roster_id));
   assert.match(await csv.inputValue(),new RegExp(scoped.match));
   assert.match(await csv.inputValue(),/\?,\?,\?,勝ち/);
   assert.deepEqual((await request('list-series',{roster_id:synthetic.saved.roster_id})).series,[]);
   assert(!requests.some(x=>x.operation==='import-games'));
   await page.locator('#tourPreviewCsv').tap();
   await page.locator('#tourSaveCsv').waitFor({state:'visible'});
   assert.deepEqual((await request('list-series',{roster_id:synthetic.saved.roster_id})).series,[]);
   assert.equal(requests.filter(x=>x.operation==='import-games'&&x.preview===true).length,1);
   await page.locator('#tourSaveCsv').tap();
   await page.locator('#tourCsvStatus').getByText(/CSVの内容を登録しました/).waitFor();
   const series=(await request('list-series',{roster_id:synthetic.saved.roster_id})).series;
   assert.equal(series.length,1);
   assert.deepEqual(series[0].games[0].display_order,[5,2,0]);
   const mine=series[0].games[0].own_pgtm;
   assert.equal(mine.slots.length,6);
   assert.equal(mine.picks.length,3);
   assert.deepEqual(mine.display_order,[...mine.picks].reverse());
   assert.deepEqual(series[0].games.map(g=>[g.lead,g.bench,g.observed_picks,g.source_match]),[
    [null,[null,null],[0,2,5],scoped.match],[null,[null,null],[1,2,5],scoped.match]]);
   if(process.env.PGTM_SCENARIO==='review'){
    // Reconnect through the normal UI. A reversed PGTM display order is never a lead.
    await page.reload();
    await page.waitForSelector('#workspace:not([hidden])');await page.locator('[data-tab=selection]').tap();
    await page.locator('#tourRegistryKey').fill(conf.key);
    await page.getByRole('button',{name:'接続して復元'}).tap();
    await page.locator('#tourRegistryReconnect').waitFor({state:'hidden'});
    await page.locator('#tourContinueAnalysis').tap();
    const rows=page.locator('#tourRecordList article:first-child details').first();
    await rows.locator('summary').first().tap();
    await rows.locator('.tour-record-review-entry button').first().tap();
    const view=page.locator('.tour-match-review');
    assert.match(await view.locator('.trv-match[aria-pressed=true] .trv-recorded-own').innerText(),/自分の選出.*先発不明/);
    await view.getByText('自分の登録6体とPGTMの表示順',{exact:true}).tap();
    await view.getByText(/表示順（先発は未確認）/).waitFor();
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    await page.evaluate(()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>window.fixtureConsultCopy=t}}));
    await page.locator('#tourReviewConsult').tap();
    for(const key of ['games','teams','simulation'])await page.locator('#tourCopy-'+key).tap();
    await page.locator('#tourReviewCopy').tap();await page.waitForFunction(()=>!!window.fixtureConsultCopy);
    const copied=await page.evaluate(()=>JSON.parse(window.fixtureConsultCopy));
    assert.equal(copied.observations.matches[0].ownLead,null);
    assert.equal(copied.observations.matches[0].own.length,3);
    assert.equal(copied.observations.matches[0].enemyLead,null);
    assert.equal(copied.registeredOwn[0].slots.length,6);
    assert.equal(copied.opponents[0].slots[0].cp,1456);
    assert.equal(copied.trials[0].uncomputed,'no_current_comparison');
    assert.doesNotMatch(JSON.stringify(copied),/Synthetic|source_match|roster_id/);
    assert.deepEqual(external,[]);assert.deepEqual(errors,[]);
    console.log('PASS',width,'PGTM full save -> reconnect -> review -> unknown lead -> anonymous copy');
    return;
   }
   await request('save-roster',{name:savedName,opponent_id:synthetic.saved.opponent_id,slots:synthetic.slots.map(x=>({...x,cp:x.cp+1}))});
   for(const c of opp.cards)c.cpLabel='';
   for(const g of scoped.observed.games)for(const group of g.groups)if(group.player===savedName)
    for(const c of group.cards)c.cpLabel='';
   await publish();await observed.getByRole('button',{name:'編成と選出を確認する（未保存）'}).tap();
   await staged.tap();
   await page.locator('#tourPgtmStatus').getByText(/一意に確認できません/).waitFor();
   assert.equal(await csv.inputValue(),'');

   // Independent first-time six staging via the old roster CSV preview/save.
   // Inject only observed names and exact catalog move IDs in the synthetic fixture.
   const newName='SyntheticNew'+String(width), freshTeam=structuredClone(scoped);
   freshTeam.opponent=newName;
   const freshOpp=freshTeam.observed.rosters.find(r=>r.player===savedName);
   freshOpp.player=newName;
   for(const g of freshTeam.observed.games)for(const group of g.groups)if(group.player===savedName)group.player=newName;
   const moves=await page.evaluate(id=>[catalog[id].fastMoves[0],catalog[id].chargedMoves[0]],synthetic.ids[0]);
   freshOpp.cards[0].observedMoves=[...moves,'Unrecognized Synthetic Move'];
   freshOpp.cards[0].cpLabel='CP 1456';
   const fresh=()=>push({name:self,tournament,expires:Date.now()+60000,matches:[freshTeam]});
   await fresh();
   const newRoster=page.locator('.tour-pgtm-stage-roster');
   assert.equal(await newRoster.isVisible(),false);
   await observed.getByRole('button',{name:'編成と選出を確認する（未保存）'}).tap();
   await csv.evaluate(e=>e.value=' \t\n ');
   const calls=requests.length;
   await newRoster.tap();assert.equal(await csv.inputValue(),' \t\n ');
   assert.equal(requests.length,calls);
   await csv.evaluate(e=>e.value='');await newRoster.tap();
   const value=await csv.inputValue();
   assert.equal(await type.inputValue(),'rosters');
   assert.match(value,new RegExp(synthetic.ids[0]+'\\|'+moves[0]+'\\|'+moves[1]+'\\|\\|1456'));
   assert(!value.includes('Unrecognized Synthetic Move'));
   assert.match(await page.locator('#tourPgtmStatus').innerText(),/特定できなかった項目は空欄/);
   assert.equal(requests.length,calls);
   await page.locator('#tourPreviewCsv').tap();
   await page.locator('#tourSaveCsv').waitFor({state:'visible'});
   assert.equal(requests.at(-1).reject_existing_name,true);
   assert(!(await request('list-opponents')).opponents.some(p=>p.name===newName));
   await page.locator('#tourSaveCsv').tap();
   await page.locator('#tourCsvStatus').getByText(/CSVの内容を登録しました/).waitFor();
   const registered=(await request('list-opponents')).opponents.find(p=>p.name===newName);
   assert.equal(registered.rosters[0].slots.length,6);
   assert.deepEqual(registered.rosters[0].slots[0],{species:synthetic.ids[0],fast:moves[0],charged1:moves[1],charged2:null,cp:1456});
   await fresh();await observed.getByRole('button',{name:'編成と選出を確認する（未保存）'}).tap();
   await newRoster.tap();await page.locator('#tourPreviewCsv').tap();
   await page.locator('#tourCsvError').getByText(/同名の相手が登録済み/).waitFor();
   assert.equal(await page.locator('#tourSaveCsv').isVisible(),false);
   assert.equal((await request('list-opponents')).opponents.filter(p=>p.name===newName).length,1);

   assert.deepEqual(external,[]);assert.deepEqual(errors,[]);

   console.log(width,'PASS PGTM draft, registration and conflicts');
   await context.close();await browser.close();browser=null;
  }
 }finally{if(browser)await browser.close();server.kill();}
})().catch(e=>{console.error(e);process.exitCode=1;});
