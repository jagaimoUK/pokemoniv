const {test}=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright');
const capture=require('./observed').captureDracovizVisible.toString();
const url='https://www.dracoviz.gg/en/tournament/123456789abc';
let browser;
test.before(async()=>{browser=await chromium.launch({...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{}),headless:true,args:['--no-sandbox']})});
test.after(async()=>{await browser?.close()});
async function fixture(options={}, fn){
  const page=await browser.newPage();try{
    await page.route('**/*',route=>route.abort());
    await page.setContent('<h1>Example tournament</h1><p id="count"></p><div id="players"></div><div id="rounds"></div>');
    await page.evaluate(o=>{
      const make=(tag,text,par)=>{const e=document.createElement(tag);if(tag==='img'){e.width=15;e.height=15}if(text!=null)e.textContent=text;par?.append(e);return e};
      const n=o.n??2;
      document.querySelector('#count').textContent=(o.declared??n)+' Players';
      for(let i=0;i<n;i++){
        const wrap=make('div',null,document.querySelector('#players'));
        const card=make('div',null,wrap),header=make('div',null,card),name=make('div',null,header);
        make('h4',o.sameName?'Same':'Player '+i,name);make('button','View Profile',header);
        if(i>=(o.empty??n))continue;
        const grid=make('div',null,card);
        for(let j=0;j<(o.badSlots&&i===0?5:6);j++){
          const slot=make('div',null,grid),icon=make('div',null,slot);
          if(o.purified&&j===0) make('img',null,icon).alt='purified';
          const detail=make('div',null,slot);make('h5','Species '+j,detail);
          const p=make('p',null,detail);
          if(!o.noCp)make('div','CP: '+(o.cp1&&j===0?1:1500),p);
          const fast=make('div',null,p);make('img',null,fast).alt='fighting';fast.append(' Low Kick');
          const charged=make('div',null,p);
          if(o.noIcon&&j===0) charged.append(' MOVE_WITHOUT_ICON');
          else {make('img',null,charged).alt='fire';charged.append(' Weather Ball')}
          make('br',null,charged);
          if(o.single&&j===0)charged.append(' None');
          else {make('img',null,charged).alt='steel';charged.append(' Iron Head')}
        }
        if(o.hidden){const h=make('h5','Hidden slot',grid);h.hidden=true}
      }
      if(o.rounds){const section=make('section',null,document.querySelector('#rounds'));make('h3','Round 1',section);const row=make('div',null,section);['1','Player 0','2','Player 1','1'].forEach(x=>make('div',x,row));const bye=make('div',null,section);['2','Player 2','1','Bye','0','*Host has edited this outcome'].forEach(x=>make('div',x,bye))}
    },options);
    const read=()=>page.evaluate(({capture,url})=>(0,eval)('('+capture+')')(document,url),{capture,url:options.url??url});
    return await fn(read,page);
  }finally{await page.close()}
}
test('native id and 110 complete + 3 unavailable rosters',()=>fixture({n:113,empty:110},async read=>{const x=await read();assert.equal(x.provider,'dracoviz');assert.equal(x.nativeTournamentId,'123456789abc');assert.equal(x.players.length,113);assert.equal(x.players.flatMap(p=>p.slots).length,660);assert.equal(x.players.filter(p=>!p.slots.length).length,3);assert.equal(x.rounds.length,0)}));
test('two same-named participants remain distinct, duplicate snapshot deterministic',()=>fixture({sameName:true},async read=>{const x=await read();assert.deepEqual(x.players.map(p=>p.snapshotParticipantIndex),[0,1]);assert.deepEqual(x,await read())}));
test('CP 1, single charged, type-less raw move and purified observation',()=>fixture({cp1:true,single:true,noIcon:true,purified:true},async read=>{const x=(await read()).players[0].slots[0];assert.equal(x.cp,1);assert.deepEqual(x.moves[1],{raw:'MOVE_WITHOUT_ICON',label:'MOVE_WITHOUT_ICON',type:null});assert.deepEqual(x.moves[2],{raw:'None',label:null,type:null});assert.deepEqual(x.marks,['purified'])}));
test('hidden fields are not read',()=>fixture({hidden:true},async read=>assert.equal((await read()).players[0].slots.length,6)));
test('missing CP and set score stay observations; do not invent games',()=>fixture({noCp:true,rounds:true,n:3},async read=>{const x=await read();assert.equal(x.players[0].slots[0].cp,null);assert.deepEqual(x.rounds[0].rows[1],['2','Player 2','1','Bye','0','*Host has edited this outcome']);assert.equal(x.games,undefined);assert.equal(x.players[0].selected,undefined)}));
test('wrong origin rejected',()=>fixture({url:'https://invalid.example/en/tournament/123456789abc'},async read=>assert.rejects(read,/Dracoviz route/)));
test('wrong id rejected',()=>fixture({url:'https://www.dracoviz.gg/en/tournament/01234567-abcd-1234-abcd-123456789abc'},async read=>assert.rejects(read,/Dracoviz route/)));
test('incomplete participant load rejected',()=>fixture({declared:3},async read=>assert.rejects(read,/count incomplete/)));
test('partial roster rejected rather than silently paired',()=>fixture({badSlots:true},async read=>assert.rejects(read,/roster boundary/)));
test('type label retains Weather Ball distinction',()=>fixture({},async read=>{const x=(await read()).players[0].slots[0];assert.deepEqual(x.moves[1],{raw:'Weather Ball',label:'Weather Ball',type:'fire'})}));
test('two headings in one card rejected',()=>fixture({n:1},async (read,page)=>{
  await page.evaluate(()=>{const [a,b]=document.querySelectorAll('h5');const h=document.createElement('h5');h.textContent='Other species';b.parentElement.parentElement.remove();a.parentElement.append(h)});
  await assert.rejects(read,/slot boundary/)
}));
test('two details in one card rejected even with form marker',()=>fixture({n:1,purified:true},async (read,page)=>{
  await page.evaluate(()=>{const [a,b]=document.querySelectorAll('h5');const d=b.parentElement,c=d.parentElement;c.remove();a.parentElement.parentElement.append(d)});
  await assert.rejects(read,/slot boundary/)
}));
test('two move containers rejected',()=>fixture({n:1},async (read,page)=>{
  await page.evaluate(()=>{const p=document.createElement('p');p.textContent='CP: 1300';document.querySelector('h5').parentElement.append(p)});
  await assert.rejects(read,/slot boundary/)
}));
test('round header and unavailable bracket do not imply known zero matches',()=>fixture({n:3,rounds:true},async (read,page)=>{
  assert.equal((await read()).bracketCoverage,'visible_rows');
  await page.evaluate(()=>{for(const child of [...document.querySelector('section').children])if(child.tagName!=='H3')child.remove()});
  assert.equal((await read()).bracketCoverage,'not_observed');
}));
