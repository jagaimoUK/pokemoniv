'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const https=require('node:https'),{EventEmitter}=require('node:events'),{Readable}=require('node:stream');
const {chromium}=require('playwright');
const {publicURL,allowedAsset,readPublicResource,acquirePublic}=require('./acquire-public.cjs');
const URL='https://www.dracoviz.gg/en/tournament/123456789abc';
const launch=()=>chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})});
const fixture=`<!doctype html><h1>Fixture tournament</h1><p>1 Players</p><div id="container"></div><script>
const add=(par,t,x)=>{const e=document.createElement(t);if(x!==undefined)e.textContent=x;par.append(e);return e;};
const wrap=add(document.querySelector('#container'),'div'),card=add(wrap,'div'),header=add(card,'div'),name=add(header,'div');add(name,'h4','Fixture player');add(header,'button','View Profile');
const grid=add(card,'div');for(let j=0;j<6;j++){const slot=add(grid,'div'),detail=add(slot,'div');add(detail,'h5','Fixture species '+j);const p=add(detail,'p');add(p,'div','CP: 1500');add(p,'div','Low Kick');const c=add(p,'div');c.append('Weather Ball');add(c,'br');c.append('None');}
fetch('/private-api').catch(()=>{});fetch('https://untrusted.invalid/data').catch(()=>{});
const i=new Image();i.src='/assets/fixture.png';document.body.append(i);
const iframe=document.createElement('iframe');iframe.src='/en/tournament/aaaaaaaaaaaa';document.body.append(iframe);
try{new WebSocket('wss://www.dracoviz.gg/private-stream')}catch{}
</script>`;
const html=s=>({status:200,headers:{'content-type':'text/html; charset=utf-8'},body:Buffer.from(s)});
test('exact public URL; rejects credentials, port, query, traversal, newline and lookalike',()=>{
 for(const bad of [URL+'?x=1',URL+'#x',URL+'/',URL+'\n',URL.replace('www.',''),URL.replace('https:','http:'),URL.replace('www.','user@www.'),URL.replace('.gg/','.gg:443/'),URL.replace('.gg/','.gg.evil/'),URL.replace('/en/','/en/../en/'),URL.slice(0,-1)+'G'])assert.throws(()=>publicURL(bad),/URL_INVALID/);
 assert.equal(publicURL(URL),URL);
 assert.equal(allowedAsset('https://www.dracoviz.gg/assets/app.js','script'),true);
 for(const [u,t] of [['https://evil.invalid/assets/app.js','script'],['https://www.dracoviz.gg/api/data.js','script'],['https://www.dracoviz.gg/assets/app.js?a=1','script'],['https://www.dracoviz.gg/assets/app.js','fetch'],['https://www.dracoviz.gg/assets/app.js','xhr']])assert.equal(allowedAsset(u,t),false);
});
test('actual rendered DOM, document + allowed static only; no hidden or external data',async()=>{
 const seen=[];const result=await acquirePublic(URL,{launch,readResource:async(u,t,{consume})=>{seen.push([u,t]);const r=t==='document'?html(fixture):{status:200,headers:{'content-type':'image/png'},body:Buffer.alloc(0)};assert(consume(r.body.length));return r;}});
 assert.equal(result.nativeTournamentId,'123456789abc');assert.equal(result.players.length,1);assert.equal(result.players[0].slots.length,6);assert.equal(result.players[0].slots[0].cp,1500);assert.equal(result.players[0].slots[0].moves[2].label,null);assert.equal(result.bracketCoverage,'not_observed');
 assert.equal(seen.filter(([,t])=>t==='document').length,1);assert(seen.every(([u,t])=>u===URL||allowedAsset(u,t)));assert(!seen.some(([u])=>u.includes('private')));
});
test('302 is rejected without following or emitting snapshot',async()=>{
 const seen=[];await assert.rejects(acquirePublic(URL,{launch,readResource:async(u,t)=>{seen.push([u,t]);return {status:302,headers:{'location':'https://evil.invalid/','content-type':'text/html'},body:Buffer.from('redirect')};}}));assert.deepEqual(seen,[[URL,'document']]);
});
test('partial participant list never accepted; deadline and browser cleanup',async()=>{
 let closed=false;const read=async()=>html('<h1>Fixture</h1><p>2 Players</p>');
 await assert.rejects(acquirePublic(URL,{deadlineMs:5000,readResource:read,launch:async()=>{const b=await launch();b.on('disconnected',()=>closed=true);return b;}}));assert(closed);
});
function mockResponse(t,opts){
 t.mock.method(https,'get',(_u,_o,callback)=>{
   const req=new EventEmitter();req.setTimeout=()=>req;
   queueMicrotask(()=>{const res=Readable.from(opts.chunks||[]);res.statusCode=opts.status||200;res.headers=opts.headers||{'content-type':'text/html'};res.complete=true;callback(res);});return req;
 });
}
test('stream content-length and redirect fail before acceptance',async t=>{
 mockResponse(t,{status:302,headers:{'location':'https://evil.invalid','content-type':'text/html'}});
 await assert.rejects(readPublicResource(URL,'document',{signal:new AbortController().signal,consume:()=>true}),/RESOURCE_REJECTED/);
});
test('stream cap without content length fails',async t=>{
 mockResponse(t,{chunks:[Buffer.alloc(8*1024*1024+1)]});
 await assert.rejects(readPublicResource(URL,'document',{signal:new AbortController().signal,consume:()=>true}),/RESOURCE_REJECTED/);
});
test('shared budget consumed on chunks and rejects overrun',async t=>{
 mockResponse(t,{chunks:[Buffer.from('a'),Buffer.from('bc')]});let n=0;
 await assert.rejects(readPublicResource(URL,'document',{signal:new AbortController().signal,consume:b=>(n+=b)<=2}),/RESOURCE_REJECTED/);assert.equal(n,3);
});
