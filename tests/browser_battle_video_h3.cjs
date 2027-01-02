'use strict';
// Public synthetic-only H3 smoke. No real data, font asset, token, package download, or server.
const a=require('node:assert/strict'), fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {spawn,execFileSync}=require('node:child_process'),{setTimeout:sleep}=require('node:timers/promises');
const root=path.join(__dirname,'..');
const code=fs.readFileSync(path.join(root,'pvpoke_battle_video_timeline.js'),'utf8');
const state=String.raw`
const start=71000000, source=turn=>start+(turn-1)*400000;
const doc={asset:'synthetic-h3',clock:[1,10,0,11000000],points:[[0,110,0,810,930,null,null,'ok'],[4,114,400000,770,922,null,null,'ok'],[50,160,5000000,530,0,null,null,'ok']],events:[[1,'opponent','shield'],[2,'result','win']],stream:{offset_us:60000000,end_us:16500000}};
const rows={turns:Array.from({length:13},(_,i)=>({turn:i+1,sourceUs:i===9?null:source(i+1),modelUs:i*400000,matchupId:i<8?'a':'b'})),
 matchups:[{id:'a',self:'自分側の長い名前のポケモン',opponent:'相手Ａ',startText:'盾 各2枚',endText:'盾 自分1枚'},{id:'b',self:'自分Ｂ',opponent:'相手Ｃ',startText:'交代して再開',endText:'勝ち'}],
 actions:[{id:'a5',side:'self',startTurn:1,endTurn:5,label:'とても長い日本語の通常技名',kind:'fast',points:[{turn:1,hpPercent:81},{turn:3,hpPercent:73},{turn:5,energy:27}]},
 {id:'b4',side:'opponent',startTurn:1,endTurn:4,label:'四ターン技',kind:'fast',points:[{turn:4,energy:[11,23],energyStatus:'estimated'}]},
 {id:'b1',side:'opponent',startTurn:5,endTurn:5,label:'短い技',kind:'fast',points:[{turn:5,energy:38}]},
 {id:'a3',side:'self',startTurn:6,endTurn:8,label:'三ターン技',kind:'fast'},
 {id:'b2',side:'opponent',startTurn:7,endTurn:8,label:'二ターン技',kind:'fast'},
 {id:'charge',side:'self',startTurn:8,endTurn:9,label:'区間をまたぐ技',kind:'charge',points:[{turn:8,energy:0,energyStatus:'corrected'}]},
 {id:'shield',side:'opponent',startTurn:8,endTurn:8,label:'シールド',kind:'shield',points:[{turn:8,hpPercent:33}]},
 {id:'swap',side:'opponent',startTurn:9,endTurn:9,label:'交代',kind:'switch'},
 {id:'change',side:'self',startTurn:12,endTurn:12,label:'能力変化',kind:'unknown',note:'攻撃↓'}],
 moments:[{id:'scene',sourceUs:source(8),title:'確認したシールド'}],checks:[{sourceUs:source(8),side:'opponent',energy:null,detail:'相手のゲージ残量を確認してください。'}]};
const details={turn:8,decisions:[{side:'self',decisionId:9001,originalTurn:9,action:'マジカルシャイン',startEnergy:40,recordedReason:{status:'verified_recorded',decisionId:9001,side:'self',evidenceRef:'synthetic-reason',text:'合成確認理由'},candidates:[{action:'ワイルドボルト',legality:'legal',energyCost:35,noShield:20},{action:'技名不明',legality:'unknown'}]}],hits:[{status:'verified_event',decisionId:9001,eventId:9002,originalTurn:9,move:'合成技',target:'相手',pre:50,post:40,loss:10}]};
const received={times:[],edits:[]}, media=document.querySelector('video');
const modelRows={...rows,turns:rows.turns.map(r=>({...r,sourceUs:null}))};
const model=battleVideoTimeline.mountModelTimeline(document.querySelector('#model'),modelRows,r=>r.turn===8?details:null);
const r01=battleVideoTimeline.mount(document.querySelector('#host'),{media,inspectRecordingTurns:true,onSeek(us){received.times.push(us);if(media.readyState)media.currentTime=(us-60000000)/1000000;},onEdit(value){received.edits.push(value);}});
r01.update({doc,sourceUs:start,canEdit:true,canPractice:()=>false});
r01.update({rows});
window.synthetic={rows,modelRows,details,received,r01,media,model};
`;
if(process.argv.includes('--static')){
 const vm=require('node:vm'), box=vm.createContext({document:{querySelector:()=>({})}});
 // Exercise construction only; a real browser run is a separate requirement.
 const stub='const battleVideoTimeline={mountModelTimeline:(h,v,f)=>({v,f}),mount:()=>({update(){}})};this.window=this;';
 vm.runInContext(stub+state,box);
 const x=box.synthetic;
 a.deepEqual(Array.from(x.rows.turns,t=>t.turn),Array.from({length:13},(_,i)=>i+1));
 a.equal(x.rows.turns[9].sourceUs,null);a.equal(x.rows.turns[7].sourceUs,73800000);
 a.deepEqual(Array.from(x.rows.actions.slice(0,5),v=>v.endTurn-v.startTurn+1).sort(),[1,2,3,4,5]);
 a.equal(x.details.hits[0].pre-x.details.hits[0].post,x.details.hits[0].loss);
 // Actual component model mount using a DOM-shape harness, not layout.
 const shape=require('node:vm').createContext({document:{createElement:t=>new E(t)}});
 function E(tag){this.tagName=tag;this.children=[];this.className='';this.dataset={};this.attrs={};this.style={};this._text='';this.classList={add:s=>{this.className+=' '+s}};}
 Object.defineProperties(E.prototype,{textContent:{get(){return this._text+this.children.map(x=>x.textContent).join('')},set(v){this._text=String(v);this.children=[]}},childElementCount:{get(){return this.children.length}}});
 Object.assign(E.prototype,{append(...v){this.children.push(...v);for(const n of v)n.parent=this},replaceChildren(...v){this.children=[];this._text='';this.append(...v)},setAttribute(k,v){this.attrs[k]=String(v)},getAttribute(k){return this.attrs[k]??null},toggleAttribute(k,on){if(on)this.attrs[k]='';else delete this.attrs[k]},querySelectorAll(s){const match=n=>s.startsWith('.')?n.className.split(/\s+/).includes(s.slice(1)):s.startsWith('[data-model-turn=')?String(n.dataset.modelTurn)===s.match(/"([^"]+)"/)[1]:n.tagName===s;return this.children.flatMap(c=>[...(match(c)?[c]:[]),...c.querySelectorAll(s)])},querySelector(s){return this.querySelectorAll(s)[0]??null},showModal(){this.open=true},close(){this.open=false},remove(){if(this.parent)this.parent.children=this.parent.children.filter(x=>x!==this)}});
 require('node:vm').runInContext(code+'\nthis.timeline=battleVideoTimeline;',shape);
 const host=new E('main'), controller=shape.timeline.mountModelTimeline(host,x.modelRows,t=>t.turn===8?x.details:null);
 const buttons=host.querySelectorAll('.vr-time-button');a.equal(buttons.length,13);
 const moves=host.querySelectorAll('.vr-action').filter(e=>e.dataset.action==='a5');a.equal(moves.length,5);a.equal(moves.filter(e=>e.querySelector('.vr-move')).length,1);
 buttons[7].onclick();a(host.querySelector('dialog').open);a(host.querySelector('dialog').textContent.includes('9002'));a(host.querySelector('dialog').textContent.includes('元記録T9'));
 a.equal(host.querySelector('dialog').querySelectorAll('details').length,0);
 for(const value of ['合成確認理由','マジカルシャイン','ワイルドボルト','必要E 35','無盾 20','技名不明','合法性不明','HP 50→40','実減10'])a(host.querySelector('dialog').textContent.includes(value),value);
 buttons[6].onclick();a(host.querySelector('dialog').textContent.includes('実入力は未確認'));a.equal(host.querySelector('dialog').querySelectorAll('.vr-decision-section').length,0);a(!host.querySelector('dialog').textContent.includes('候補の威力'));
 controller.destroy();a.equal(host.children.length,0);
 a(code.includes('font-weight:350'));a(code.includes('color:#19241a'));a(code.includes('color:#4b584c'));
 console.log('PASS synthetic data / H3 CSS declarations / actual model mount (DOM-shape only; not browser)');process.exit(0);
}
const bin=process.env.STRATEGY_CHROMIUM_PATH;
a(bin&&path.isAbsolute(bin)&&fs.existsSync(bin),'Installed Chrome/Chromium required (no download)');
// A generated black clip, not the existing large fixture or any recording.
// A normal seekable MP4 keeps the CDP media payload bounded.
const mediaDir=fs.mkdtempSync(path.join(os.tmpdir(),'h3-media-'));let mp4;
try{const file=path.join(mediaDir,'synthetic.mp4');
 execFileSync('ffmpeg',['-nostdin','-v','error','-f','lavfi','-i','color=c=black:s=240x480:r=10:d=20','-an','-c:v','libx264','-pix_fmt','yuv420p','-movflags','+faststart',file],{stdio:['ignore','ignore','pipe']});
 mp4=fs.readFileSync(file);a(mp4.length>0&&mp4.length<1024*1024,'synthetic MP4 budget');
}finally{fs.rmSync(mediaDir,{recursive:true,force:true});}
const html='<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><main id="model"></main><main id="host"></main><video muted playsinline preload="metadata"></video><script>'+code+'\n'+state+'</script>';
async function run(width){
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'h3-synthetic-'));let browser,ws;
 try{
  browser=spawn(bin,['--headless=new','--no-first-run','--no-default-browser-check','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--disable-sync','--disable-component-update','--disable-default-apps','--disable-extensions','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--remote-debugging-port=0','--user-data-dir='+dir,'about:blank'],{stdio:['ignore','ignore','pipe']});
  const endpoint=await new Promise((resolve,reject)=>{let buf='';const t=setTimeout(()=>reject(Error('browser startup timeout')),15000);browser.on('error',reject);browser.once('exit',()=>{clearTimeout(t);reject(Error('browser exited'));});browser.stderr.on('data',d=>{buf+=d;const m=buf.match(/DevTools listening on (ws:\/\/127\.0\.0\.1:\d+\/devtools\/browser\/[a-f0-9-]+)/);if(m){clearTimeout(t);resolve(m[1]);}});});
  ws=new WebSocket(endpoint);await new Promise((ok,no)=>{ws.onopen=ok;ws.onerror=no;});
  let serial=0,session,errors=[],net=[],pending=new Map();
  const send=(method,params={},sid=session)=>new Promise((ok,no)=>{const id=++serial,t=setTimeout(()=>{pending.delete(id);no(Error('CDP timeout '+method));},15000);pending.set(id,r=>{clearTimeout(t);r.error?no(Error(method+': '+r.error.message)):ok(r.result);});ws.send(JSON.stringify({id,method,params,...(sid?{sessionId:sid}:{})}));});
  ws.onmessage=({data})=>{const r=JSON.parse(data);if(r.id){pending.get(r.id)?.(r);pending.delete(r.id);}else if(r.method==='Runtime.exceptionThrown')errors.push('runtime exception');else if(r.method==='Network.requestWillBeSent'&&/^https?:/.test(r.params.request.url))net.push('external request');};
  const t=await send('Target.createTarget',{url:'about:blank'});session=(await send('Target.attachToTarget',{targetId:t.targetId,flatten:true})).sessionId;
  await send('Page.enable');await send('Runtime.enable');await send('Network.enable');await send('Network.setBlockedURLs',{urls:['http://*','https://*']});
  await send('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
  await send('Emulation.setDeviceMetricsOverride',{width,height:844,deviceScaleFactor:1,mobile:width<520});await send('Emulation.setTouchEmulationEnabled',{enabled:width<520});
  const js=async expression=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||'evaluation failure');return r.result.value;};
  const find=s=>'document.querySelector('+JSON.stringify(s)+')';
  const wait=async expr=>{for(let i=0;i<100;i++){if(await js(expr))return;await sleep(100);}throw Error('condition not reached '+expr);};
  const tap=async s=>{const f=find(s);await wait(f+'?.getClientRects().length>0&&!'+f+'.disabled');await js(f+'.scrollIntoView({block:"center",behavior:"instant"})');await sleep(50);const p=await js('(()=>{let e='+f+',r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;return e.contains(document.elementFromPoint(x,y))?{x,y}:null})()');a(p,'not tappable '+s);if(width<520){await send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[p]});await send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});}else{await send('Input.dispatchMouseEvent',{type:'mousePressed',...p,button:'left',clickCount:1});await send('Input.dispatchMouseEvent',{type:'mouseReleased',...p,button:'left',clickCount:1});}};
  const frame=await send('Page.getFrameTree');await send('Page.setDocumentContent',{frameId:frame.frameTree.frame.id,html});await wait('!!window.synthetic');await js('document.fonts.ready.then(()=>true)');
  await send('DOM.enable');await send('CSS.enable');const d=await send('DOM.getDocument'),fonts=[];
  for(const [s,w,c] of [['#model .vr-move','350',null],['#model .vr-metrics.vr-hp .vr-metric','400',null],['#model .vr-metrics.vr-e .vr-metric','400','rgb(25, 36, 26)'],['#model .vr-time-button strong','400',null],['#model .vr-match-head span','400',null],['#model .vr-state-change','400','rgb(75, 88, 76)']]){
   const n=await send('DOM.querySelector',{nodeId:d.root.nodeId,selector:s});a(n.nodeId);
   const f=await send('CSS.getPlatformFontsForNode',{nodeId:n.nodeId});a(f.fonts.length,'no rendered glyphs '+s);const style=await js('(()=>{const s=getComputedStyle('+find(s)+');return {weight:s.fontWeight,color:s.color}})()');a.equal(style.weight,w);if(c)a.equal(style.color,c);fonts.push({selector:s,...style,platform:f.fonts});
  }
  a.equal(await js('document.querySelectorAll("#model .vr-time-button").length'),13);
  a.equal(await js('document.querySelectorAll("#model [data-action=a5] .vr-move").length'),1);
  a.equal(await js('document.querySelectorAll("#model [data-action=a5]").length'),5);
  const layout=async s=>a.deepEqual(await js('(()=>{const root='+find(s)+',out=root.getBoundingClientRect(),bad=[];for(const e of root.querySelectorAll(".vr-action,.vr-move,.vr-metric,.vr-time-button")){const b=e.getBoundingClientRect();if(b.width&&(b.left<out.left-1||b.right>out.right+1||e.scrollWidth>e.clientWidth+1))bad.push(e.className)}for(const match of root.querySelectorAll(".vr-match")){const a=[...match.querySelectorAll(".vr-time-button")].map(e=>e.getBoundingClientRect());a.forEach((e,i)=>{if(e.height<24||i&&e.top<a[i-1].bottom-.1)bad.push("tap-overlap")})}return bad})()'),[]);
  await layout('#model .video-review-timeline');
  await tap('#model [data-model-turn="8"]');a(await js('document.querySelector("#model dialog").open'));
  a.equal(await js('document.querySelectorAll("#model dialog details,#model dialog summary").length'),0);
  const inspect=await js('(()=>{const d=document.querySelector("#model dialog"),b=d.getBoundingClientRect(),rows=[...d.querySelectorAll("h4,p")];return {text:d.innerText,visible:rows.every(e=>e.getClientRects().length>0&&getComputedStyle(e).visibility==="visible"),noOverflow:b.left>=0&&b.right<=innerWidth&&d.scrollWidth<=d.clientWidth+1&&rows.every(e=>e.scrollWidth<=e.clientWidth+1)}})()');
  a(inspect.visible&&inspect.noOverflow,'model details hidden or horizontally clipped');
  for(const value of ['9002','元記録T9','合成確認理由','マジカルシャイン','ワイルドボルト','必要E 35','無盾 20','技名不明','合法性不明','HP 50→40','実減10'])a(inspect.text.includes(value),value);
  await tap('#model dialog button');a.equal(await js('document.activeElement.dataset.modelTurn'),'8');
  await tap('#model [data-model-turn="7"]');a(await js('document.querySelector("#model dialog").innerText.includes("実入力は未確認")'));a.equal(await js('document.querySelectorAll("#model dialog .vr-decision-section").length'),0);
  await tap('#model dialog button');a.equal(await js('document.activeElement.dataset.modelTurn'),'7');
  await layout('#host .video-review-timeline');a(await js('document.querySelector("#host .vr-source-unknown>span").getClientRects().length>0'));
  const media=JSON.stringify('data:video/mp4;base64,'+mp4.toString('base64'));await js('new Promise((ok,no)=>{const m=synthetic.media;m.onloadedmetadata=()=>{synthetic.r01.update({mediaReady:true});ok(true)};m.onerror=()=>no(Error("synthetic media unavailable"));m.src='+media+'})');
  await js('document.querySelectorAll("#host .vr-time-button")[7].setAttribute("id","h3-tap")');await tap('#h3-tap');a.equal(await js('synthetic.received.times.at(-1)'),73800000);await wait('Math.abs(synthetic.media.currentTime-13.8)<0.001');
  a(await js('document.querySelector("#host dialog[open]").innerText.includes("元時刻")'));
  a.equal(await js('document.querySelectorAll("#host dialog[open].vr-model-inspector,#host dialog[open] .vr-decision-section").length'),0);
  await tap('#host dialog[open] button');const n=await js('synthetic.received.times.length');await js('document.querySelectorAll("#host .vr-time-button")[9].id="h3-unknown"');await tap('#h3-unknown');a.equal(await js('synthetic.received.times.length'),n);
  if(await js('!!document.querySelector("#host dialog[open]")'))await tap('#host dialog[open] button');
  await js('Array.from(document.querySelectorAll("#host button")).find(e=>e.textContent==="確認・修正").id="h3-edit"');
  await tap('#h3-edit');await wait('!!document.querySelector("#host dialog[open] input")');
  await js('document.querySelector("#host dialog[open] input[type=number]").value="0"');
  await js('Array.from(document.querySelectorAll("#host dialog[open] button")).find(e=>e.textContent==="修正を保存").id="h3-save"');await tap('#h3-save');
  await wait('synthetic.received.edits.length===1');a.equal(await js('synthetic.received.edits[0].energy'),0);
  a.deepEqual(errors,[]);a.deepEqual(net,[]);console.log(JSON.stringify({width,pass:true,syntheticMedia:true,fontStatus:'platform fallback observed; exact production variable font not supplied or verified',fonts}));
 }finally{if(ws)ws.close();if(browser){browser.kill();await Promise.race([new Promise(r=>browser.once('close',r)),sleep(1500)]);}fs.rmSync(dir,{recursive:true,force:true});}
}
(async()=>{for(const width of [320,390,720,1280])await run(width);})().catch(e=>{console.error(e);process.exitCode=1;});
