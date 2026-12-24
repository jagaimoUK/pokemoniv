const assert = require('node:assert/strict');
const path = require('node:path');
const {spawn} = require('node:child_process');
const {test} = require('node:test');
const {chromium} = require('playwright');

test('S04 shows verified readiness, training, unknowns, and explicit absence', async () => {
 const browser = await chromium.launch({
  headless:true, executablePath:process.env.STRATEGY_CHROMIUM_PATH || undefined
 });
 try {
  const page = await browser.newPage({viewport:{width:390,height:844}});
  await page.setContent(`<div id="compose"><div id="partyQualityResult"><button data-plan-choice="1">案1</button></div>
   <select id="partyBuildSource"><option value="confirmed_inventory">手持ち</option><option value="theory">理想</option></select>
   <button id="build">構築</button><button id="futureRun">未来</button><button id="loadOwnedPool">台帳</button></div>
   <button id="compareIndividuals">個体</button><button id="compareReplacements">入替</button>
   <select id="partyRuleset"><option value="cp1500-lv50">通常スーパーリーグ</option></select>
   <input id="partyName" value="合成パーティ"><h1></h1><main></main><script>
   const $=id=>document.getElementById(id);
   function node(tag, text, cls) {
    const el=document.createElement(tag);
    if(text!=null) el.textContent=text;
    if(cls) el.className=cls;
    return el;
   }
   const inputRevision=0,qualityCard=c=>c;
   const partyDisplay=id=>id;
   const partyMoveLabel=id=>id;
   const partySearch=()=>[];
   const resolvePartyName=name=>{
    if(name==='invalid') throw Error('ポケモン名を確認し、候補から選んでください');
    return name;
   };
   const getMon=()=>window.members || [];
   const tab=target=>window.lastTab=target;
   function partyPage(title, build) {
    document.querySelector('h1').textContent=title;
    const root=node('div');
    document.querySelector('main').replaceChildren(root);
    build(root);
   }
   function partyPanel(parent,title) {
    const panel=node('section');
    panel.append(node('h3',title)); parent.append(panel);
    return panel;
   }
   function partyButton(text,action,cls) {
    return Object.assign(node('button',text,cls),{type:'button',onclick:action});
   }
   function partyCards(parent,labels) {
    parent.append(...labels.map(label=>node('span',label)));
   }
   function partyReadableTable(root,title,cols,rows) {
    const table=node('table');
    table.createCaption().textContent=title;
    for(const row of [cols,...rows]) {
     const tr=table.insertRow();
     for(const val of row) tr.insertCell().textContent=val;
    }
    root.append(table);
   }
   const observed=(species_id,state='confirmed_owned')=>({species_id,state,ivs:{attack:1,defense:15,hp:14},
    current_cp:1400,current_level:25,current_moves:{fast:'FAST',charged:['A','B']}});
   const ids=['ready','two','three','four','five','six'];
   const card=(species,cp=1400,level=25)=>({species,cp,level,ivs:[1,15,14],moves:['FAST','A','B']});
   const labels=Object.fromEntries(ids.map(id=>[id,card(id)]));
   const items=[...ids.map(id=>observed(id)),observed('absent','confirmed_absent')];
   const ledger={ledger_revision:3,items};
   const latest={kind:'analyze',labels:{...labels, origin:card('ready'), train:card('train',1499,29),
    unknown:card('unknown')},quality:{status:'evaluated',ranking:[1,0],source:'confirmed_inventory',
    inventory:{ledger_revision:3},
    plans:[{roster:ids},{roster:['train','unknown',...ids.slice(2)],
    paired:{common:2,before:{wins:1},after:{wins:2},regressed:0}}],
    variants:{train:{requires_training:true,current:'origin',kind:'evolve'}}}};
   const field={kind:'strategic_preview',labels:{...labels,unknown:card('unknown')},
    teams:[ids,['unknown',...ids.slice(1)]],fields:[{id:'current',matches:[{plans:[
     {results:[{outcomes:'WLD?T'}]}, {results:[{outcomes:'WWTDL'}]}
    ]}]}]};
   window.requests=[];
   const recorded=new Map();
   async function api(path, body) {
    requests.push([path,body]);
    if (body.action==='ownership') {
     if(!recorded.has(body.event_id)) {
      if ([...recorded.values()].includes(body.instance_id))
       throw Object.assign(Error('revision conflict'),{status:409});
      ledger.items.push({state:'confirmed_owned', ...body.observation});
      ledger.ledger_revision++;
      recorded.set(body.event_id,body.instance_id);
      throw Error('通信が途切れました');
     }
     return {instance_id:recorded.get(body.event_id),state:'confirmed_owned',revision:1};
    }
    return ledger;
   }
   // randomUUID is restricted to secure contexts and the application runs over HTTPS.
   if (!crypto.randomUUID) {
    let n=0;
    crypto.randomUUID=()=>String(++n);
   }
   $('build').onclick=()=>window.buildSource=$('partyBuildSource').value;
   $('compareReplacements').onclick=()=>window.replacementSource=$('partyBuildSource').value;
   </script>`);
  await page.addScriptTag({path:path.resolve(__dirname,'../pvpoke_party_stock.js')});
  await page.evaluate(() => {
   window.current = true;
   rememberPartyStockResult(latest,{mode:'analyze'},() => window.current);
   rememberPartyStockResult(field,{mode:'analyze'},() => window.current);
   partyPage('手持ち・育成候補',renderPartyStock);
  });
  const waitForText = async (text, exact = false) => page.getByText(text,{exact}).first().waitFor();
  await waitForText('手持ちの記録 7件');
  await waitForText('表示中の6体は、対戦に使うCP・技が手持ちの記録で確認済みです。');
  const row = page.getByRole('row').filter({hasText:'現行メタ'});
  assert.deepEqual(await row.locator('td').allTextContents(),['現行メタ','1勝','2勝','2 / 5戦']);
  await page.getByRole('button',{name:/train.*育成が必要/}).click();
  await waitForText('必要なすな・アメ・アメXLは未計算です。');
  await waitForText('構築全体の比較　1勝 → 2勝 ／ 共通完走 2戦');
  await page.evaluate(() => partyPage('手持ち・育成候補',renderPartyStock));
  await waitForText('手持ちの記録 7件');
  await page.getByText('読み込んだ手持ちの記録（7件）').click();
  await page.getByRole('button',{name:/absent.*持っていないと確認済み/}).click();
  await waitForText('入手候補。現在の入手経路は未確認です。');
  await page.evaluate(() => partyPage('手持ち・育成候補',renderPartyStock));
  await page.getByRole('button',{name:/unknown.*手持ち未確認/}).click();
  await page.getByRole('button',{name:'手入力で確認'}).click();
  assert.equal(await page.getByLabel('ポケモン・フォルム').inputValue(),'unknown');
  assert.equal(await page.getByLabel('攻撃',{exact:true}).inputValue(),'');
  await page.getByLabel('攻撃',{exact:true}).fill('1');
  await page.getByLabel('防御',{exact:true}).fill('15');
  await page.getByLabel('HP',{exact:true}).fill('14');
  await page.getByLabel('実測CP').fill('1380');
  await page.getByLabel('ポケモン・フォルム').fill('invalid');
  await page.getByRole('button',{name:'所持確認済みとして記録する'}).click();
  await waitForText('ポケモン名を確認し、候補から選んでください');
  assert.equal(await page.evaluate(() => requests.filter(([,body]) => body.action==='ownership').length),0);
  await page.getByLabel('ポケモン・フォルム').fill('unknown');
  await page.getByRole('button',{name:'所持確認済みとして記録する'}).click();
  await waitForText('通信が途切れました');
  await page.getByLabel('実測CP').fill('1382');
  await page.getByRole('button',{name:'所持確認済みとして記録する'}).click();
  await waitForText('同じ登録が先に確定した可能性があります。手持ち台帳で確認してください。');
  await page.getByLabel('実測CP').fill('1380');
  await page.getByRole('button',{name:'所持確認済みとして記録する'}).click();
  await waitForText('手持ち台帳に記録しました。');
  assert.ok(await page.getByRole('button',{name:'所持確認済みとして記録する'}).isDisabled());
  const writes=await page.evaluate(() => requests.filter(([,body]) => body.action==='ownership'));
  assert.equal(writes.length,3);
  assert.equal(writes[0][1].instance_id,writes[1][1].instance_id);
  assert.notEqual(writes[0][1].event_id,writes[1][1].event_id);
  assert.deepEqual(writes[0],writes[2]);
  assert.deepEqual(await page.evaluate(() => recorded.size),1);
  assert.equal(writes[0][1].state,'confirmed_owned');
  assert.deepEqual(writes[0][1].observation,{species_id:'unknown',ivs:{attack:1,defense:15,hp:14},current_cp:1380});
  await page.getByRole('button',{name:'手持ち・育成候補を開く'}).click();
  await waitForText('同じフォルム・個体値の手持ちあり、構成未照合');
  await page.getByRole('button',{name:'手持ちで空き枠を補う'}).click();
  assert.equal(await page.evaluate(() => window.buildSource),'confirmed_inventory');
  await page.getByRole('button',{name:'理想の個体で空き枠を補う'}).click();
  assert.equal(await page.evaluate(() => window.buildSource),'theory');
  await page.evaluate(() => {
   window.current=false;
   window.members=ids.map(id => labels[id]);
   partyPage('手持ち・育成候補',renderPartyStock);
  });
  await waitForText('手持ち案と比較案の同条件での対戦は未計算です。');
  assert.equal(await page.getByRole('table').count(),0);
  await page.getByRole('button',{name:'理想の交換候補を比較する'}).click();
  assert.equal(await page.evaluate(() => window.replacementSource),'theory');
 } finally {
  await browser.close();
 }
});

test('S04 opens from the builder and returns to the same draft', async () => {
 const fixture = spawn('python',['tests/party_strategy_fixture_server.py'],{
  cwd:path.resolve(__dirname,'..'),
  env:{...process.env, PARTY_TEST_OWNED_BUILD:'1'},
  stdio:['ignore','pipe','inherit']
 });
 let browser;
 try {
  const config = await new Promise((resolve,reject) => {
   fixture.stdout.once('data',data => resolve(JSON.parse(data)));
   fixture.once('error',reject);
   fixture.once('exit',code => reject(Error('fixture exited ' + code)));
  });
  browser = await chromium.launch({headless:true, executablePath:process.env.STRATEGY_CHROMIUM_PATH || undefined});
  const page = await browser.newPage({viewport:{width:390,height:844}});
  const errors = [];
  page.on('pageerror',err => errors.push(err.message));
  await page.goto(config.url + '/app/party');
  await page.locator('#key').fill(config.key);
  await page.locator('#login').click();
  await page.locator('#workspace:not([hidden])').waitFor();
  await page.locator('#partyLibraryOpen').click();
  await page.locator('#partyName').fill('合成構築の編集中');
  await page.locator('#partyLibraryClose').click();
  await page.locator('#openStock').click();
  const stock = page.locator('#partyPages');
  await stock.getByText(/確認済みの手持ちを 6件取得/).waitFor();
  await stock.getByRole('button',{name:'読み取りアプリで確認'}).click();
  await stock.getByRole('link',{name:'厳選アプリの登録・確認を開く'}).waitFor();
  await stock.getByRole('button',{name:'‹ 戻る'}).click();
  await stock.getByRole('button',{name:'手入力で確認'}).click();
  await stock.getByLabel('ポケモン・フォルム').waitFor();
  for (const width of [390,1000]) {
   await page.setViewportSize({width,height:844});
   assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
  }
  await stock.getByRole('button',{name:'‹ 戻る'}).click();
  await stock.getByRole('button',{name:'‹ 戻る'}).click();
  assert.equal(await page.locator('#partyName').inputValue(),'合成構築の編集中');
  assert.deepEqual(errors,[]);
 } finally {
  await browser?.close();
  fixture.kill();
 }
});
