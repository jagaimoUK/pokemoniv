'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('fs'),path=require('path');
const {chromium}=require('playwright');
const js=fs.readFileSync(path.join(__dirname,'pvpoke_tournament_dracoviz_ui.js'),'utf8');
const css=fs.readFileSync(path.join(__dirname,'pvpoke_tournament_dracoviz_ui.css'),'utf8');
const adapter=fs.readFileSync(path.join(__dirname,'dracoviz_actions.js'),'utf8');
let browser;test.before(async()=>{browser=await chromium.launch({headless:true});});test.after(async()=>{await browser?.close();});
async function fixture(width,fn){
 const page=await browser.newPage({viewport:{width,height:820}});
 try{
  await page.route('**/*',r=>r.abort());
  await page.setContent('<meta name="viewport" content="width=device-width,initial-scale=1"><style>body{margin:0}</style><div id="import"></div>');
  await page.addStyleTag({content:css});await page.addScriptTag({content:js});await page.addScriptTag({content:adapter});
  await page.evaluate(()=>{
   const participants=Array.from({length:113},(_,i)=>({snapshotParticipantIndex:i,name:'Player '+i,participantToken:i.toString(16).padStart(64,'0'),reviewedRosterToken:(1000+i).toString(16).padStart(64,'0'),slots:i>=110?[]:Array.from({length:6},(_,j)=>({species:'Species '+j,cp:i===109?1:1499,marks:j===0?['purified']:[],moves:[{raw:'Counter',label:'Counter',type:'fighting'},{raw:'Iron Head',label:'Iron Head',type:'steel'},{raw:'None',label:null,type:null}]}))}));
   const v={snapshot_id:7,imported_at:'2026-12-24T00:00:00Z',raw:{provider:'dracoviz',nativeTournamentId:'123456789abc',title:'大会A',declaredPlayers:113,bracketCoverage:'explicit_no_bracket'},participants};
   window.calls={public:[],save:[],preview:[]};window.failSave=false;window.badPreview=false;window.pageList=false;
   const actions={close:()=>{},listSaved:async a=>{calls.list??=[];calls.list.push(a);return {entries:a.before_snapshot_id?[{snapshot_id:6,title:'大会B',declaredPlayers:113,completeRosters:110}]:[{snapshot_id:7,title:'大会A',declaredPlayers:113,completeRosters:110,imported_at:'2026-12-24T00:00:00Z'}],next_before:window.pageList&&!a.before_snapshot_id?7:null};},
    readSaved:async()=>v,
    previewPublic:async u=>{calls.public.push(u);return {...v,snapshot_id:null,candidate_ref:'synthetic'};},
    saveEvent:async a=>{calls.save.push(a);if(window.failSave)throw Error('save');return {...v,own_participant_index:a.own_participant_index};},
    previewRoster:async a=>{calls.preview.push(a);return {status:'catalog_validated_not_calculated',provider:'dracoviz',nativeTournamentId:v.raw.nativeTournamentId,snapshot_id:a.snapshot_id,participant_index:a.participant_index,source_index:window.badPreview?777:a.participant_index,slots:participants[a.participant_index].slots.map(s=>({species:s.species,cp:s.cp,fast:'COUNTER',charged1:'IRON_HEAD',charged2:null}))};}};
   window.startAdapter=()=>{window.current?.close();window.protocolCalls=[];
    const transport=async (path,args,signal)=>{protocolCalls.push({path,args});if(signal.aborted)throw Error('aborted');
      let result;
      if(args.operation==='list-dracoviz-saved')result=await actions.listSaved({page_size:args.page_size,...(args.before_snapshot_id?{before_snapshot_id:args.before_snapshot_id}:{})});
      else if(args.operation==='read-dracoviz-saved')result=await actions.readSaved(args.snapshot_id);
      else if(args.operation==='stage-dracoviz-public')result={...(await actions.previewPublic(args.url)),candidate_ref:'a'.repeat(64)};
      else if(args.operation==='save-dracoviz-candidate')result=await actions.saveEvent({candidate_ref:args.candidate_ref,own_participant_index:args.own_participant_index});
      else if(args.operation==='preview-dracoviz-reviewed-roster')result=await actions.previewRoster(args);
      else return new Response('{}',{status:400});
      return new Response(JSON.stringify(result),{headers:{'Content-Type':'application/json'}});
    };
    window.current=mountDracovizImport(document.querySelector('#import'),createDracovizActions(transport));
   };
   window.start=withActions=>{window.current?.close();window.current=mountDracovizImport(document.querySelector('#import'),withActions?actions:{});};window.start(true);
  });
  await fn(page);
 }finally{await page.close();}
}
async function screenshot(page,width,stage){if(!process.env.DRACOVIZ_UI_SCREENSHOTS)return;const dir=process.env.DRACOVIZ_UI_SCREENSHOTS;fs.mkdirSync(dir,{recursive:true});await page.screenshot({path:path.join(dir,width+'-'+stage+'.png')});}
async function fits(page){assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);}
async function saved(page){await page.getByRole('button',{name:/大会A/}).click();await page.getByRole('heading',{name:'大会の内容を確認'}).waitFor();}
async function publicReview(page){const input=page.getByRole('textbox',{name:'Dracovizの大会URL'});await input.fill('https://www.dracoviz.gg/en/tournament/123456789abc');await page.getByRole('button',{name:'大会の内容を確認'}).click();await page.getByRole('heading',{name:'大会の内容を確認'}).waitFor();}
for(const width of [320,390])test('saved review → frequencies → exact selected preview '+width,()=>fixture(width,async page=>{
 await page.getByRole('button',{name:/大会A/}).waitFor();await fits(page);await screenshot(page,width,'1-home');await publicReview(page);
 const saveBtn=page.getByRole('button',{name:'大会データを保存'});const saveBox=await saveBtn.boundingBox();assert(saveBox&&saveBox.y+saveBox.height<=820,'primary save is not exposed in the initial phone viewport');
 await screenshot(page,width,'2-review');await page.getByRole('button',{name:/大会一覧へ/}).click();await saved(page);
 assert.equal(await page.getByText('未表示3編成').count(),1);
 assert.equal(await page.getByText(/CP10未満の6枠/).count(),1);await fits(page);
 await page.getByRole('combobox',{name:'登録済みの名前から選ぶ'}).selectOption('0');
 await page.getByRole('button',{name:'この大会を開く'}).click();
 await screenshot(page,width,'3-browse');await page.getByRole('button',{name:'環境統計を見る'}).click();
 assert.equal(await page.getByRole('progressbar',{name:'Species 0 110/110編成'}).count(),1);await screenshot(page,width,'4-frequencies');
 await page.getByRole('searchbox').fill('Player 1');
 const opponent=page.getByRole('heading',{name:'Player 1 ｜ 6体',exact:true}).locator('..');
 await opponent.getByText('CP・技を確認').click();
 await opponent.getByRole('button',{name:'分析する ›'}).click();
 await page.getByText('Player 1の計算用6体を確認').waitFor();
 assert.deepEqual(await page.evaluate(()=>calls.preview),[{operation:'preview-dracoviz-reviewed-roster',snapshot_id:7,participant_index:1,participant_token:'1'.padStart(64,'0'),reviewed_roster_token:'3e9'.padStart(64,'0')}]);
 assert.equal(await page.getByRole('button',{name:'この版を分析に使う'}).isDisabled(),true);
 await fits(page);
}));
test('missing transport honestly disabled, public validation and save receipt',()=>fixture(320,async page=>{
 await page.evaluate(()=>start(false));assert.equal(await page.getByRole('button',{name:'大会の内容を確認'}).isDisabled(),true);
 await page.evaluate(()=>start(true));const input=page.getByRole('textbox',{name:'Dracovizの大会URL'});await input.fill('https://evil.example/en/tournament/123456789abc');
 await page.getByRole('button',{name:'大会の内容を確認'}).click();assert.equal(await page.evaluate(()=>calls.public.length),0);
 await publicReview(page);await page.getByRole('combobox',{name:'登録済みの名前から選ぶ'}).selectOption('0');await page.getByRole('button',{name:'大会データを保存'}).click();
 await page.getByRole('searchbox').waitFor();assert.equal(await page.evaluate(()=>calls.save.length),1);
 assert.equal(await page.getByRole('heading',{name:'Player 0 ｜ 6体',exact:true}).count(),0);
 await page.getByRole('searchbox').fill('Player 109');assert.equal(await page.getByRole('button',{name:'分析する ›'}).isDisabled(),true);await fits(page);
}));
test('save error preserves record and does not retry',()=>fixture(390,async page=>{
 await publicReview(page);await page.evaluate(()=>window.failSave=true);
 const b=page.getByRole('button',{name:'大会データを保存'});await b.click();
 await page.getByText(/保存を確認できませんでした/).waitFor();assert.equal(await b.isDisabled(),true);
 assert.equal(await page.evaluate(()=>calls.save.length),1);
 await page.getByRole('button',{name:/大会一覧へ/}).click();
 assert.equal(await page.getByRole('textbox',{name:'Dracovizの大会URL'}).inputValue(),'https://www.dracoviz.gg/en/tournament/123456789abc');
}));
test('mismatched source does not enable analysis',()=>fixture(390,async page=>{
 await saved(page);await page.getByRole('button',{name:'この大会を開く'}).click();await page.getByRole('searchbox').fill('Player 1');
 await page.evaluate(()=>window.badPreview=true);await page.getByRole('heading',{name:'Player 1 ｜ 6体',exact:true}).locator('..').getByRole('button',{name:'分析する ›'}).click();
 await page.getByText('確認結果が保存版と一致しません。').waitFor();assert.equal(await page.getByRole('button',{name:'この版を分析に使う'}).count(),0);
}));

test('saved-event list uses the server cursor without silently reloading old rows',()=>fixture(320,async page=>{
 await page.evaluate(()=>{window.pageList=true;calls.list=[];start(true);});
 await page.getByRole('button',{name:'保存済み大会をさらに表示'}).click();await page.getByRole('button',{name:/大会B/}).waitFor();
 assert.deepEqual(await page.evaluate(()=>calls.list),[{page_size:8},{page_size:8,before_snapshot_id:7}]);assert.equal(await page.getByRole('button',{name:/大会A/}).count(),1);assert.equal(await page.getByRole('button',{name:'保存済み大会をさらに表示'}).count(),0);
}));

test('actual protocol adapter connects synthetic list, stage, explicit save and roster review',()=>fixture(390,async page=>{
 await page.evaluate(()=>startAdapter());await page.getByRole('button',{name:/大会A/}).waitFor();await publicReview(page);
 assert.deepEqual((await page.evaluate(()=>protocolCalls)).map(c=>c.args.operation),['list-dracoviz-saved','stage-dracoviz-public']);
 await page.getByRole('combobox',{name:'登録済みの名前から選ぶ'}).selectOption('0');await page.getByRole('button',{name:'大会データを保存'}).click();
 await page.getByRole('searchbox').waitFor();await page.getByRole('searchbox').fill('Player 1');await page.getByRole('heading',{name:'Player 1 ｜ 6体',exact:true}).locator('..').getByRole('button',{name:'分析する ›'}).click();await page.getByText('Player 1の計算用6体を確認').waitFor();
 const calls=await page.evaluate(()=>protocolCalls);assert(calls.every(c=>c.path==='/app-api/dracoviz-preview'));
 assert.deepEqual(calls.map(c=>c.args.operation),['list-dracoviz-saved','stage-dracoviz-public','save-dracoviz-candidate','preview-dracoviz-reviewed-roster']);
 assert.equal(calls[2].args.candidate_ref,'a'.repeat(64));assert.equal(calls[2].args.own_participant_index,0);
 assert.equal(await page.getByRole('button',{name:'この版を分析に使う'}).isDisabled(),true);await fits(page);
}));
