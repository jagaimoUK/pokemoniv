// Real browser check at 320px, 390px, and 1280px across BOTH Selection (/app) and Party (/app/party).
// Uses synthetic catalogs/HTTP responses only; no live battle or real user data.
const fs=require('fs'),http=require('http'),assert=require('assert'),path=require('path');
const {execFileSync}=require('child_process');
const {chromium}=require('playwright');

const ROOT=path.resolve(__dirname,'..');
const pyEnv={...process.env,PYTHONUTF8:'1',PYTHONIOENCODING:'utf-8'};
const appHtml=execFileSync('python',['-c','import pvpoke_app_ui; print(pvpoke_app_ui.HTML)'],{cwd:ROOT,encoding:'utf8',env:pyEnv}).replace('<!--MISSING_ANALYSIS_NAV-->','<a href="/app/missing">不足<br>分析</a>');
// This page embeds both the match review and the party comparison scripts.
const partyHtml=execFileSync('python',['-c','import pvpoke_party_ui; print(pvpoke_party_ui.HTML)'],{
 cwd:ROOT,encoding:'utf8',env:pyEnv,maxBuffer:2*1024*1024,
});

const clefable={species:'clefable',fast:'FAIRY_WIND',charged1:'MYSTICAL_FIRE',charged2:'MOONBLAST'};
const corviknight={species:'corviknight',fast:'SAND_ATTACK',charged1:'IRON_HEAD',charged2:'AIR_CUTTER'};
const corsola={species:'corsola_galarian',fast:'ASTONISH',charged1:'NIGHT_SHADE',charged2:'POWER_GEM'};
const quagsire={species:'quagsire',fast:'MUD_SHOT',charged1:'AQUA_TAIL',charged2:'STONE_EDGE'};

const species={
 pyukumuku:{name:'Pyukumuku',name_ja:'ナマコブシ',aliases:['ナマコブシ'],fastMoves:['COUNTER','SOAK'],chargedMoves:['MIRROR_COAT'],tags:[]},
 clefable:{name:'Clefable',name_ja:'ピクシー',aliases:['ピクシー'],fastMoves:['FAIRY_WIND','CHARM'],chargedMoves:['MYSTICAL_FIRE','MOONBLAST','METEOR_MASH'],tags:[],default_moves:{fast:'FAIRY_WIND',charged1:'MYSTICAL_FIRE',charged2:'MOONBLAST'}},
 corviknight:{name:'Corviknight',name_ja:'アーマーガア',aliases:['アーマーガア'],fastMoves:['SAND_ATTACK','STEEL_WING'],chargedMoves:['IRON_HEAD','AIR_CUTTER'],tags:[],default_moves:{fast:'SAND_ATTACK',charged1:'IRON_HEAD',charged2:'AIR_CUTTER'}},
 corsola_galarian:{name:'Corsola (Galarian)',name_ja:'サニーゴ（ガラル）',aliases:['サニーゴ(ガラル)','ガラルサニーゴ'],fastMoves:['ASTONISH'],chargedMoves:['NIGHT_SHADE','POWER_GEM'],tags:['galarian'],default_moves:{fast:'ASTONISH',charged1:'NIGHT_SHADE',charged2:'POWER_GEM'}},
 quagsire:{name:'Quagsire',name_ja:'ヌオー',aliases:['ヌオー'],fastMoves:['MUD_SHOT'],chargedMoves:['AQUA_TAIL','STONE_EDGE'],tags:[],default_moves:{fast:'MUD_SHOT',charged1:'AQUA_TAIL',charged2:'STONE_EDGE'}},
};
const moveLabels={
 COUNTER:['カウンター','Counter'],
 SOAK:['みずびたし','Soak'],
 MIRROR_COAT:['ミラーコート','Mirror Coat'],
 FAIRY_WIND:['ようせいのかぜ','Fairy Wind'],
 CHARM:['あまえる','Charm'],
 MYSTICAL_FIRE:['マジカルフレイム','Mystical Fire'],
 MOONBLAST:['ムーンフォース','Moonblast'],
 METEOR_MASH:['コメットパンチ','Meteor Mash'],
 SAND_ATTACK:['すなかけ','Sand Attack'],
 STEEL_WING:['はがねのつばさ','Steel Wing'],
 IRON_HEAD:['アイアンヘッド','Iron Head'],
 AIR_CUTTER:['エアカッター','Air Cutter'],
 ASTONISH:['おどろかす','Astonish'],
 NIGHT_SHADE:['ナイトヘッド','Night Shade'],
 POWER_GEM:['パワージェム','Power Gem'],
 MUD_SHOT:['マッドショット','Mud Shot'],
 AQUA_TAIL:['アクアテール','Aqua Tail'],
 STONE_EDGE:['ストーンエッジ','Stone Edge'],
};
const moves=Object.fromEntries(Object.entries(moveLabels).map(([id,[name_ja,name]])=>[id,{name_ja,name}]));

function makeInitialCsv(){
 const rows=[];
 rows.push('corviknight,SAND_ATTACK,IRON_HEAD,AIR_CUTTER');
 for(let i=0;i<56;i++)rows.push('corsola_galarian,ASTONISH,NIGHT_SHADE,POWER_GEM');
 rows.push('quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE');
 return rows.join('\n')+'\n';
}

let state,csvById,conflict,calls;
function resetMockState(){
 const initialCsv=makeInitialCsv();
 csvById={
  official:initialCsv,
  'custom:base':initialCsv,
 };
 state={
  revision:0,
  default_id:'custom:base',
  retrieved:'2026-12-08',
  items:[
   {id:'custom:base',name:'カスタムメタ',source:'custom',rows:58,sha256:'a'.repeat(64),available:true,default:true},
   {id:'official',name:'テスト公式メタ',source:'pvpoke',rows:58,sha256:'b'.repeat(64),available:true,default:false},
  ],
 };
 conflict=false;
 calls=[];
}
resetMockState();

const savedParty={
 id:'party:existing',
 revision:1,
 name:'既存保存パーティ',
 ruleset:'cp1500-lv50',
 meta_preset_id:'custom:base',
 members:[corviknight,corsola,quagsire,corviknight,corsola,quagsire],
 locked_slots:[],
 group_weights:{corviknight:2},
 opponents:[],
 candidate_pool:[],
 opponent_hypotheses:[],
};

const server=http.createServer(async(req,res)=>{
 let body='';for await(const chunk of req)body+=chunk;
 const data=body?JSON.parse(body):{};
 const urlPath=req.url.split('?')[0];
 calls.push({path:urlPath,data});
 let out;
 if(urlPath==='/app-api/catalog'){
  out={ready:true,species,moves,presets:[{...corviknight,name:'アーマーガア'}]};
 }else if(urlPath==='/app-api/meta-presets'){
  out=structuredClone(state);
 }else if(urlPath==='/app-api/meta-preset-export'){
  const entry=state.items.find(x=>x.id===data.id);
  out={id:data.id,sha256:entry.sha256,csv:csvById[data.id],rows:entry.rows};
 }else if(urlPath==='/app-api/meta-preview'){
  const rows=data.csv.trim().split(/\r?\n/).filter(Boolean).length;
  out={sha256:String(state.revision+1).padStart(64,'c'),rows};
 }else if(urlPath==='/app-api/meta-preset-save'){
  if(conflict){
   res.writeHead(400,{'Content-Type':'application/json'});
   res.end(JSON.stringify({error:'別の画面で更新されました'}));
   return;
  }
  const rows=data.csv.trim().split(/\r?\n/).filter(Boolean).length;
  const sha=data.expected_sha256;
  state.revision+=1;
  let savedId=data.id;
  if(data.action==='create'){
   savedId='custom:copy'+state.revision;
   csvById[savedId]=data.csv;
   state.items.push({id:savedId,name:data.name,source:'custom',rows,sha256:sha,available:true});
  }else if(data.action==='update'){
   csvById[savedId]=data.csv;
   const target=state.items.find(x=>x.id===savedId);
   target.rows=rows;target.sha256=sha;
   if(data.name)target.name=data.name;
  }
  out={...structuredClone(state),saved_id:savedId};
 }else if(urlPath==='/app-api/party/list'){
  out={items:[{id:savedParty.id,name:savedParty.name}]};
 }else if(urlPath==='/app-api/party/get'){
  out=savedParty;
 }else if(urlPath==='/app-api/party/meta-weights'){
  out={weights:{corviknight:2}};
 }else if(urlPath==='/app-api/missing-analysis'){
  if(data.action==='selection_versions'){
   out=data.before?{items:[{revision:1,saved_at:'2026-12-08'}],next_before:null}:{items:[{revision:2,saved_at:'2026-12-10'}],next_before:2};
  }else if(data.action==='selection_latest'){
   out={snapshot:{saved_at:'2026-12-10T01:02Z',revision:2,species_id:'quagsire',needs_reevaluation:true,candidates:[{ivs:'0/11/12',role:'important',grade:'A',moves:['MUD_SHOT','AQUA_TAIL','STONE_EDGE'],evidence:['有利対面A'],nickname:'Quag0BC',goal:'育成する',instance_id:'private-id',search_string:'DO-NOT-COPY'}]}};
  }else{
   out={items:[]};
  }
 }else if(urlPath.startsWith('/app-api/')){
  res.writeHead(400,{'Content-Type':'application/json'});res.end('{}');return;
 }else if(urlPath==='/app/party'){
  res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(partyHtml);return;
 }else{
  res.writeHead(200,{'Content-Type':'text/html; charset=utf-8'});res.end(appHtml);return;
 }
 res.writeHead(200,{'Content-Type':'application/json'});res.end(JSON.stringify(out));
});

async function verifyMetaEditorFlow(page, prefix, width, entryKind){
 const isMobile=width<1024;
 // Check collapsible nav on mobile vs open sidebar on desktop
 const navOpen=await page.locator('#'+prefix+'Nav').evaluate(el=>el.open);
 assert.equal(navOpen,!isMobile,`${entryKind} ${width}px: nav should be ${isMobile?'collapsed':'open'}`);

 // 1) Initial 58-row preset shows first 50 collapsed cards (name ONLY, no moves)
 await page.locator('#'+prefix+'Rows .meta-edit-row').first().waitFor();
 assert.equal(await page.locator('#'+prefix+'Rows .meta-edit-row').count(),50);
 assert.equal(await page.locator('#'+prefix+'Rows .meta-edit-body').count(),0,'cards start collapsed');
 const firstCardText=await page.locator('#'+prefix+'Rows .meta-edit-row').first().innerText();
 assert(firstCardText.includes('アーマーガア'));
 assert(!firstCardText.includes('すなかけ'),'collapsed card must not show moves');

 // 2) Search Clefable and select -> inserted at TOP (#1) with standard moves (MYSTICAL_FIRE)
 await page.locator('#'+prefix+'AddSearch').fill('ピクシー');
 await page.locator('#'+prefix+'AddResults button').first().click();
 assert.equal(await page.locator('#'+prefix+'Rows .meta-edit-row').first().locator('.meta-edit-name').innerText(),'ピクシー');
 assert.equal(await page.locator('#'+prefix+'Rows .meta-edit-body').count(),0,'added card stays collapsed until tapped');

 // 3) Tap to expand -> verify MYSTICAL_FIRE default, clear charged2 (1 tap), verify legality block, replace with METEOR_MASH
 await page.locator('#'+prefix+'Rows .meta-edit-row').first().locator('.meta-edit-toggle').click();
 const firstCard=page.locator('#'+prefix+'Rows .meta-edit-row').first();
 await firstCard.locator('.meta-edit-body').waitFor();
 assert.equal(await firstCard.locator('[data-move-slot="charged1"] .meta-move-trigger-text').innerText(),'マジカルフレイム');
 assert.equal(await firstCard.locator('[data-move-slot="charged2"] .meta-move-trigger-text').innerText(),'ムーンフォース');

 // One-tap clear on charged2
 await firstCard.locator('[data-move-clear="charged2"]').click();
 assert.equal(await firstCard.locator('[data-move-slot="charged2"] .meta-move-trigger-text').innerText(),'未選択');
 assert(!(await firstCard.locator('[data-move-slot="charged2"]').innerText()).includes('ムーンフォース'),'cleared slot must not retain old move');
 // Legality guard: cannot save while a move slot is cleared/empty
 await page.locator('#'+prefix+'Save').click();
 await page.waitForFunction(p=>document.getElementById(p+'Status').textContent.includes('確認してください'),prefix);
 assert(await page.locator('#'+prefix).isVisible(),'editor refuses to save incomplete moveset');
 // Candidate picker is immediately open after clear -> tap replacement METEOR_MASH
 await firstCard.locator('.meta-move-picker [data-move-id="METEOR_MASH"]').click();
 assert.equal(await firstCard.locator('[data-move-slot="charged2"] .meta-move-trigger-text').innerText(),'コメットパンチ');
 assert(!(await firstCard.locator('.meta-edit-body').innerText()).includes('ムーンフォース'),'old move must not remain after replacement');

 // 4) Independent species/move language switching (ONE language only!)
 await page.locator('#'+prefix+'LangMoveEn').click();
 assert.equal(await firstCard.locator('.meta-edit-name').innerText(),'ピクシー','species stays Japanese only');
 assert.equal(await firstCard.locator('[data-move-slot="charged1"] .meta-move-trigger-text').innerText(),'Mystical Fire','move switches to English only');
 assert(!(await firstCard.locator('[data-move-slot="charged1"] .meta-move-trigger-text').innerText()).includes('マジカル'));

 await page.locator('#'+prefix+'LangSpeciesEn').click();
 await page.locator('#'+prefix+'LangMoveJa').click();
 assert.equal(await firstCard.locator('.meta-edit-name').innerText(),'Clefable','species switches to English only');
 assert.equal(await firstCard.locator('[data-move-slot="charged1"] .meta-move-trigger-text').innerText(),'マジカルフレイム','move switches back to Japanese only');

 // Switch back to JA/JA for remaining checks, then leave EN/JA on last step to verify persistence
 // 5) Jump past item 50 via collapsible nav range button (51〜59) AND direct #59 jump
 if(isMobile){
  await page.locator('#'+prefix+'Nav > summary').click();
  assert.equal(await page.locator('#'+prefix+'Nav').evaluate(el=>el.open),true,'mobile nav expands on tap');
 }
 await page.locator('#'+prefix+'Ranges button[data-range-start="50"]').click();
 await page.waitForFunction(p=>document.querySelectorAll('#'+p+'Rows .meta-edit-row').length>=51,prefix);
 if(isMobile){
  await page.locator('#'+prefix+'Nav > summary').click();
  assert.equal(await page.locator('#'+prefix+'Nav').evaluate(el=>el.open),false,'mobile nav re-collapses cleanly');
 }
 await page.locator('#'+prefix+'JumpInput').fill('59');
 await page.locator('#'+prefix+'JumpGo').click();
 await page.waitForFunction(p=>document.querySelectorAll('#'+p+'Rows .meta-edit-row').length>=59,prefix);
 const row59=page.locator('#'+prefix+'Rows .meta-edit-row[data-meta-index="58"]');
 await row59.waitFor();
 assert.equal(await row59.locator('.meta-edit-name').innerText(),'Quagsire');

 // No horizontal overflow at 320px / 390px / 1280px!
 const overflow=await page.evaluate(()=>({scrollW:document.documentElement.scrollWidth,innerW:window.innerWidth}));
 assert(overflow.scrollW<=overflow.innerW+1,`${entryKind} ${width}px horizontal overflow: ${overflow.scrollW} > ${overflow.innerW}`);

 // Copy the edited non-default row, not the catalog's default moves.
 const cards=page.locator('#'+prefix+'Rows .meta-edit-row');
 const originalUid=await cards.first().getAttribute('data-meta-uid');
 await cards.first().locator('.meta-edit-clone').click();
 assert.notEqual(await cards.first().getAttribute('data-meta-uid'),originalUid);
 assert.equal(await cards.nth(1).getAttribute('data-meta-uid'),originalUid);
 assert.equal(await cards.first().locator('[data-move-slot="charged2"]').getAttribute('data-move-id'),'METEOR_MASH');
 assert(await cards.first().locator('.meta-edit-toggle').evaluate(e=>e===document.activeElement));
 const writesBeforeCopy=calls.filter(c=>c.path==='/app-api/meta-preset-save').length;
 await page.locator('#'+prefix+'Save').click();
 await page.waitForFunction(p=>document.getElementById(p+'Status').textContent.includes('複製した構成が既存の構成と同じ'),prefix);
 assert.equal(calls.filter(c=>c.path==='/app-api/meta-preset-save').length,writesBeforeCopy);
 assert(await page.locator('#'+prefix).isVisible());
 await cards.first().locator('[data-move-slot="fast"]').click();
 await cards.first().locator('.meta-move-picker [data-move-id="CHARM"]').click();

 // 6) Conflict retention + Overwrite save + Save As
 conflict=true;
 await page.locator('#'+prefix+'Save').click();
 await page.waitForFunction(p=>document.getElementById(p+'Status').textContent.includes('保存できません'),prefix);
 assert(await page.locator('#'+prefix).isVisible(),'editor remains open on conflict');

 conflict=false;
 await page.locator('#'+prefix+'Name').fill('更新済みカスタム');
 await page.locator('#'+prefix+'Save').click();
 await page.waitForFunction(p=>document.getElementById(p).hidden,prefix);
 const lastSave=calls.filter(c=>c.path==='/app-api/meta-preset-save').at(-1).data;
 assert.equal(lastSave.action,'update');
 assert(lastSave.csv.startsWith('clefable,CHARM,MYSTICAL_FIRE,METEOR_MASH\nclefable,FAIRY_WIND,MYSTICAL_FIRE,METEOR_MASH\n'));

 // 7) Reload and verify persistence of BOTH saved moves & independent language setting (species=en, move=ja)
 await page.reload();
 if(entryKind==='party'){
  await page.locator('[data-tab="settings"]').click();
  await page.locator('#partyMetaEdit').click();
 }else{
  await page.locator('#metaEdit').click();
 }
 await page.locator('#'+prefix+'Rows .meta-edit-row').first().waitFor();
 assert.equal(await page.locator('#'+prefix+'Rows .meta-edit-row').first().locator('.meta-edit-name').innerText(),'Clefable','saved top Clefable + persisted species=EN survives reload');
 await page.locator('#'+prefix+'Rows .meta-edit-row').first().locator('.meta-edit-toggle').click();
 assert.equal(await page.locator('#'+prefix+'Rows .meta-edit-row').first().locator('[data-move-slot="charged2"] .meta-move-trigger-text').innerText(),'コメットパンチ','saved replaced move + persisted move=JA survives reload');

 assert.equal(await cards.first().locator('[data-move-slot="fast"]').getAttribute('data-move-id'),'CHARM');
 await cards.nth(1).locator('.meta-edit-toggle').click();
 assert.equal(await cards.nth(1).locator('[data-move-slot="fast"]').getAttribute('data-move-id'),'FAIRY_WIND');
 assert.equal(await cards.nth(1).locator('[data-move-slot="charged2"]').getAttribute('data-move-id'),'METEOR_MASH');

 // One real charged move is a complete moveset on both entry points.
 await page.locator('#'+prefix+'AddSearch').fill('ナマコブシ');
 await page.locator('#'+prefix+'AddResults button').first().click();
 await cards.first().locator('.meta-edit-toggle').click();
 assert.equal(await cards.first().locator('[data-move-slot="charged1"]').getAttribute('data-move-id'),'MIRROR_COAT');
 assert.equal(await cards.first().locator('[data-move-slot="charged2"]').count(),0);
 assert.match(await cards.first().innerText(),/覚えるゲージ技は1種類/);
 // Test Save As (create) as well
 await page.locator('#'+prefix+'Name').fill('別名保存テスト');
 await page.locator('#'+prefix+'SaveAs').click();
 await page.waitForFunction(p=>document.getElementById(p).hidden,prefix);
 const saveAsCall=calls.filter(c=>c.path==='/app-api/meta-preset-save').at(-1).data;
 assert.equal(saveAsCall.action,'create');
 assert.equal(saveAsCall.name,'別名保存テスト');
 assert(saveAsCall.csv.startsWith('pyukumuku,COUNTER,MIRROR_COAT,\n'));
}

(async()=>{
 await new Promise(r=>server.listen(0,'127.0.0.1',r));
 const port=server.address().port;
 let browser;
 try{
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_BIN||process.env.STRATEGY_CHROMIUM_PATH||undefined});
  for(const width of [320,390,1280]){
   // --- Entry Point 1: Selection (/app) ---
   resetMockState();
   const selPage=await browser.newPage({viewport:{width,height:900}});
   const selErrors=[];selPage.on('pageerror',e=>selErrors.push(e.message));
   await selPage.goto(`http://127.0.0.1:${port}/app`);
   await selPage.locator('#metaEdit').click();
   await verifyMetaEditorFlow(selPage,'metaEditor',width,'selection');
   // Verify screening start button (#run) is enabled after closing/saving editor!
   assert.equal(await selPage.locator('#run').isDisabled(),false,`selection ${width}px: #run must stay enabled after editor save`);
   // Verify #238 saved selection history & old-version memo copy coexist cleanly after meta edit!
   await selPage.evaluate(()=>{
    window.__copiedMemo='';
    Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>{window.__copiedMemo=t;}}});
   });
   await selPage.locator('#savedSelectionOpen').click();
   await selPage.locator('#savedSelectionSpecies').selectOption('quagsire');
   await selPage.getByRole('button',{name:'保存した版を一覧で見る'}).click();
   await selPage.getByRole('button',{name:'2026-12-10｜保存版 2'}).click();
   await selPage.getByRole('button',{name:'この保存結果をメモとしてコピー'}).click();
   const memo=await selPage.evaluate(()=>window.__copiedMemo);
   assert(memo.includes('記録用・GO操作には使えません')&&memo.includes('Quag0BC')&&memo.includes('評価 A')&&!memo.includes('DO-NOT-COPY'),`selection ${width}px: #238 history memo copy intact`);
   const histOverflow=await selPage.evaluate(()=>({scrollW:document.documentElement.scrollWidth,innerW:window.innerWidth}));
   assert(histOverflow.scrollW<=histOverflow.innerW+1,`selection ${width}px history horizontal overflow`);
   assert.deepEqual(selErrors,[],`selection ${width}px pageerrors`);
   await selPage.close();

   // --- Entry Point 2: Party (/app/party) ---
   resetMockState();
   const partyPage=await browser.newPage({viewport:{width,height:900}});
   const partyErrors=[];partyPage.on('pageerror',e=>partyErrors.push(e.message));
   await partyPage.goto(`http://127.0.0.1:${port}/app/party`);
   await partyPage.locator('[data-tab="settings"]').click();
   await partyPage.locator('#partyMetaEdit').click();
   await verifyMetaEditorFlow(partyPage,'partyMetaEditor',width,'party');
   // Verify Party meta weights refreshed to include Clefable & existing saved party still loads cleanly!
   await partyPage.waitForFunction(()=>document.getElementById('metaWeights').textContent.includes('ピクシー'));
   assert.equal(await partyPage.locator('#analyze').isDisabled(),false,`party ${width}px: #analyze must stay enabled after editor save`);
   await partyPage.getByRole('button',{name:'切り替え・保存',exact:true}).click();
   const partyLibrary=partyPage.getByRole('dialog',{name:'パーティを保存・切り替え'});
   await partyLibrary.locator('#saved').selectOption('party:existing');
   await partyLibrary.locator('#load').click();
   await partyPage.waitForFunction(()=>document.getElementById('partyName').value==='既存保存パーティ');
   await partyPage.waitForFunction(()=>document.getElementById('partyLibraryMessage').textContent.includes('読み込みました'));
   await partyLibrary.getByRole('button',{name:'閉じる',exact:true}).click();
   assert.equal(await partyLibrary.isVisible(),false,`party ${width}px: party library closes after restoring a party`);
   assert.deepEqual(partyErrors,[],`party ${width}px pageerrors`);
   await partyPage.close();
  }
  assert(!calls.some(c=>c.path==='/app-api/run'));
  console.log('Browser meta editor smoke (320px/390px/1280px, Selection + Party): add-top, collapse/expand, 1-tap picker/clear, no-stale-move, 50+ jump, independent JA/EN, overwrite/save-as, reload, existing party & screening intact: OK');
 }finally{
  if(browser)await browser.close();
  await new Promise(r=>server.close(r));
 }
})().catch(e=>{console.error(e);process.exitCode=1;});
