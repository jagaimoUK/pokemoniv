'use strict';
// Scenarios reuse the ordinary authenticated /app/party fixture and SQLite.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

async function checkAppearance({js, find, layout, width}) {
 await layout();
 const issues = await js(`(()=>{
  const root=${find('#tourVideoR01 .video-review-timeline')};
  const issues=[];
  const view=root.getBoundingClientRect();
  for(let parent=root.parentElement; parent && parent.id!=="workspace"; parent=parent.parentElement){
   const bounds=parent.getBoundingClientRect();
   if(view.left<bounds.left-1 || view.right>bounds.right+1)issues.push("outside "+parent.id);
  }
  for(const child of root.querySelectorAll("button,.vr-action,.vr-metric,.vr-move")){
   const bounds=child.getBoundingClientRect();
   if(bounds.width && (bounds.left<view.left-1 || bounds.right>view.right+1 ||
      child.scrollWidth>child.clientWidth+1)){
    issues.push("overflow "+child.className+" ("+child.scrollWidth+"/"+child.clientWidth+
     ", panel "+Math.round(view.width)+") "+child.textContent.trim());
   }
  }
  const rgb=s=>s.match(/[\\d.]+/g).map(Number);
  const lum=c=>c.slice(0,3).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4)
   .reduce((a,x,i)=>a+x*[.2126,.7152,.0722][i],0);
  for(const node of root.querySelectorAll(".vr-support label,.vr-seek output,.vr-sub,.vr-time-button,.vr-match-state,.vr-axis-labels>span")){
   if(!node.getClientRects().length)continue;
   let bg=rgb(getComputedStyle(node).backgroundColor);
   for(let p=node.parentElement; bg[3]===0 && p; p=p.parentElement)bg=rgb(getComputedStyle(p).backgroundColor);
   const ls=[lum(bg),lum(rgb(getComputedStyle(node).color))];
   const ratio=(Math.max(...ls)+.05)/(Math.min(...ls)+.05);
   if(ratio<4.5)issues.push(node.className+" "+ratio.toFixed(2));
  }
  return [...new Set(issues)];
 })()`);
 assert.deepEqual(issues, [], `${width}px: R01 overflow or contrast`);
}

module.exports = async function runR01({
 width, fixtures, folder, conf, calls, videoRequests, errors, send, js, find, wait, tap, text, has, layout, select, screenshot,
 failSceneRead,holdScene,closeHeldScene,switchSceneOwner,holdVoice,releaseVoice,
 failVoiceSave,holdVoiceSave,releaseVoiceSave,changeVoiceBinding,confirmVoiceHistoryDelete,deferVoice,
}) {
 const first = '#tourRecordList article:first-child details';
 const entry = first + ' [data-video-ref]';
 const record = first + ' label input';
 const ribbon = '#tourVideoR01';
 const mark = ribbon + ' .vr-support button';
 const player = find('#tourVideoPlayer');
 const slider = ribbon + ' input[type=range]';
 assert.equal(await js('location.pathname'), '/app/party');
 await tap(first + ' summary');
 const attach = async (selector, file) => {
  const {root} = await send('DOM.getDocument');
  const {nodeId} = await send('DOM.querySelector', {nodeId:root.nodeId, selector});
  await send('DOM.setFileInputFiles', {nodeId, files:[file]});
 };
 const fill = (selector, value) => js(`(()=>{
  const input=${find(selector)};
  input.value=${JSON.stringify(String(value))};
  input.dispatchEvent(new Event("input",{bubbles:true}));
 })()`);
 const stable = () => wait(player + '.readyState>0 && !' + player + '.seeking && ' + player + '.paused');
 const openSaved = async () => {
  if (!await js(find('#tourDeselectAllRecords') + '.disabled')) await tap('#tourDeselectAllRecords');
  if (!await js(find(first) + '.open')) await tap(first + ' summary');
  await tap(entry);
  await has('#tourVideoMessage', '保存した振り返りを開きました');
 };
 const save = async () => {
  await tap('#tourVideoSave');
  await has('#tourVideoMessage', '振り返りを保存しました');
  return videoRequests.filter(r => r.operation === 'save-video-review').at(-1);
 };
 const appearance = () => checkAppearance({js,find,layout,width});

 // Analyse before choosing a game. Clicking an automatic candidate after
 // selecting a game must wait for the canonical record read.
 await tap('#tourVideoLocal > summary');
 const localFile = path.join(fixtures, 'local.mp4');
 const candidate = '#tourVideoLocalGame1';
 await attach('#tourVideoLocalFile', localFile);
 await has('#tourVideoLocalStatus', '試合候補 1件');
 await tap(candidate);
 await has('#tourVideoLocalStatus', '未紐付け');
 await tap(record);
 await tap(candidate);
 await has('#tourVideoLocalStatus', '区間を開きました');
 await has(ribbon, '映像の観測結果です。ターンは未確定です。');
 await stable();
 assert.ok(await js(find('#tourVideoPreview') + '.hidden && !' + find('#tourVideoPreview') + '.hasAttribute("src")'));
 await appearance();

 const transport = ribbon + ' .vr-transport button';
 const speed = ribbon + ' select[aria-label="再生速度"]';
 assert.equal(await js(player + '.playbackRate'), 1);
 await select(speed, 4);
 assert.equal(await js(player + '.playbackRate'), 1.5);
 await tap(ribbon + ' .vr-gear');
 const settings = ribbon + ' dialog[open]';
 await fill(settings + ' [aria-label="戻る秒数"]', 2);
 await fill(settings + ' [aria-label="進む秒数"]', 4);
 await tap(settings + ' .vr-primary');
 await tap(transport + ':last-child');
 await stable();
 assert.equal(await js(player + '.currentTime'), 4);
 await tap(transport + ':first-child');
 await stable();
 assert.equal(await js(player + '.currentTime'), 2);
 await tap(transport + ':nth-child(2)');
 await wait('!' + player + '.paused && ' + player + '.playbackRate===1.5');
 await tap(transport + ':nth-child(2)');
 await stable();
 await select(speed, 2);
 assert.equal(await js(player + '.playbackRate'), 1);

 await js(player + '.currentTime=2.21');
 await stable();
 await tap(mark);
 await has(mark, '外す');
 assert.ok(await js(find('#tourVideoSceneControls')+'.hidden'),'an unsaved mark cannot be shared');
 const localSaved = await save();
 assert.equal(localSaved.viewer.position, 2210000);
 assert.deepEqual(localSaved.viewer.marks, [2210000]);
 assert.equal(localSaved.review.points[localSaved.focus][2], 2000000);
 await openSaved();
 await has(mark, '外す');
 assert.equal(await js(find(slider) + '.value'), '2210000');
 const sceneMode=process.env.TEST_VIDEO_SCENE;
 if(['voice-auth','voice-offset','voice-history','voice-delete','voice-delete-auth'].includes(sceneMode)){
  const {checkVoiceAuth,checkVoiceOffset,checkVoiceHistory,checkVoiceDelete,checkVoiceDeleteAuth}=require('./browser_battle_video_voice_note.cjs');
  const check={'voice-auth':checkVoiceAuth,'voice-offset':checkVoiceOffset,'voice-history':checkVoiceHistory,'voice-delete':checkVoiceDelete,'voice-delete-auth':checkVoiceDeleteAuth}[sceneMode];
  await check({width,localFile,localSaved,calls,videoRequests,errors,send,js,find,wait,tap,text,has,layout,stable,fill,
   attach,openSaved,failVoiceSave,holdVoiceSave,releaseVoiceSave,changeVoiceBinding,confirmVoiceHistoryDelete,deferVoice,conf});
  return;
 }
 if(process.env.TEST_VIDEO_SCENE){
  await js('Object.defineProperty(navigator,"clipboard",{value:{writeText:async value=>window.sceneText=value}})');
  await tap('#tourVideoSceneCopy');
  await has('#tourVideoSceneStatus','時刻と場面リンクをコピーしました');
  const [time,url]=String(await js('window.sceneText')).split('\n');
  assert.equal(time,'元動画 2.210秒');
  const link=new URL(url);
  assert.equal(link.pathname,'/app/party');
  assert.equal(link.search,'');
  assert.match(link.hash,/^#scene=[0-9a-f]{32}$/);
  assert.ok(!url.includes(localSaved.ref),'the link contains only the opaque selector');
  if(process.env.TEST_VIDEO_SCENE==='voice'){
   const checkVoice=require('./browser_battle_video_voice_note.cjs');
   await checkVoice({width,fixtures,localFile,link,calls,videoRequests,errors,send,js,find,wait,
    tap,text,has,layout,stable,fill,attach,holdVoice,releaseVoice,screenshot,conf});
   return;
  }
  if(process.env.TEST_VIDEO_SCENE==='auth'){
   const beforeAuth=calls.length;
   const scenePlayer=find('#partyVideoScenePlayer');
   await js(find('#enemy')+'.value="UNSAVED SYNTHETIC LINEUP"');
   // An actual successful visit before forcing the first denied check.
   await js('location.hash='+JSON.stringify(link.hash));
   await has('#partyVideoScene','元動画 2.210秒');
   await tap('#partyVideoClose');
   const reopenHash=async()=>{
    await js('new Promise(resolve=>{window.addEventListener("hashchange",()=>resolve(),{once:true});location.hash="";})');
    await js('location.hash='+JSON.stringify(link.hash));
   };
   const opponentCount=find('#tourOpponent')+'.options.length';
   const draft=find('#tourName')+'.value';
   const emptyRegistry=async()=>{
    assert.equal(await js(opponentCount),1,'a denied current key must immediately remove prior-owner opponents');
    assert.equal(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length'),0);
    assert.equal(await js(find('#tourRecordOpponentScope')+'.options.length'),1);
    assert.equal(await js(draft),'UNSAVED SYNTHETIC OPPONENT');
    assert.equal(await js(find('#enemy')+'.value'),'UNSAVED SYNTHETIC LINEUP');
   };
   const enterKey=async value=>{
    await tap('#partyVideoConnectKey');await send('Input.insertText',{text:value});
    await tap('#partyVideoConnectSubmit');
   };
   await tap('#tourAdd');
   await fill('#tourName','UNSAVED SYNTHETIC OPPONENT');
   for(const code of [401,403]){
    await tap('#tourLoad');
    await wait(opponentCount+'>1');
    failSceneRead(code);
    await reopenHash();
    await has('#partyVideoPickStatus','接続キーを確認できません');
    await emptyRegistry();
    await tap('#partyVideoClose');await emptyRegistry();
    const before=calls.length;
    await tap('#partyVideoOpen');
    await has('#partyVideoPickStatus','接続キー');
    assert.equal(calls.length,before,'the rejected credential must not be retried automatically');
    await enterKey(conf.key);
    await has('#partyVideoScene','元動画 2.210秒');
    await emptyRegistry();
    assert.deepEqual(calls.slice(before),['read-video-scene']);
    await tap('#partyVideoClose');
   }
   await tap('#tourLoad');await wait(opponentCount+'>1');
   await reopenHash();
   await wait('!'+find('#partyVideoScene')+'.hidden && '+find('#partyVideoPicker')+'.open');
   await has('#partyVideoScene','元動画 2.210秒');
   failSceneRead(403);
   await attach('#partyVideoSceneOriginal',localFile);
   await has('#partyVideoPickStatus','接続キーを確認できません');
   await emptyRegistry();
   assert.ok(await js(scenePlayer+'.hidden'));
   await enterKey(conf.key);await has('#partyVideoScene','元動画 2.210秒');
   await tap('#partyVideoClose');

   await tap('#tourLoad');await wait(opponentCount+'>1');
   holdScene();await reopenHash();
   await has('#partyVideoPickStatus','場面を照合中');
   await tap('#partyVideoClose');await closeHeldScene(401);
   await js('new Promise(resolve=>setTimeout(resolve,120))');
   assert.ok(await js(opponentCount+'>1'),'a late denial after closure must not clear the current owner');
   assert.ok(await js('!'+find('#partyVideoPicker')+'.open'));

   holdScene();await reopenHash();
   await has('#partyVideoPickStatus','場面を照合中');
   await tap('#partyVideoClose');
   failSceneRead(401);
   await tap('#partyVideoOpen');
   await has('#partyVideoPickStatus','接続キーを確認できません');
   switchSceneOwner();
   await tap('#partyVideoConnectKey');await send('Input.insertText',{text:'synthetic-alternate-owner'});
   await tap('#partyVideoConnectSubmit');
   await has('#partyVideoScene','元動画 1.250秒');
   await closeHeldScene(403);
   await js('new Promise(resolve=>setTimeout(resolve,120))');
   await has('#partyVideoScene','元動画 1.250秒');
   assert.ok(await js(find('#partyVideoConnect')+'.hidden'));
   assert.equal(await js('key'),'synthetic-alternate-owner');
   await emptyRegistry();
   assert.equal(await js(find('#tourOpponent')+'.options.length'),1);
   assert.equal(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length'),0);
   assert.equal(await js(find('#enemy')+'.value'),'UNSAVED SYNTHETIC LINEUP');
   await send('Page.navigate',{url:new URL('/health',link).href});
   await wait('location.pathname==="/health" && document.readyState==="complete"');
   await send('Page.navigate',{url:new URL('/app/party',link).href});
   await wait('!'+find('#workspace')+'?.hidden && '+find('#auth')+'?.hidden');
   await tap('[data-tab=selection]');await tap('#tourAdd');
   await fill('#tourName','INITIAL COOKIE-ONLY DRAFT');
   await js('location.hash='+JSON.stringify(link.hash));
   await has('#partyVideoPickStatus','大会記録の接続キー');
   assert.ok(await js(find('#partyVideoPicker')+'.open && !'+find('#partyVideoConnect')+'.hidden'));
   await enterKey('invalid-synthetic');
   await has('#partyVideoPickStatus','接続キーを確認できません');
   assert.equal(await js(draft),'INITIAL COOKIE-ONLY DRAFT');
   await enterKey(conf.key);
   await has('#partyVideoScene','元動画 2.210秒');
   assert.equal(await js(draft),'INITIAL COOKIE-ONLY DRAFT');
   const reads=['read-video-scene','list-opponents','list-records','list-series','list-events','rehearsal-events','read-video-review'];
   assert.ok(calls.slice(beforeAuth).every(op=>reads.includes(op)),
    'scene authentication recovery may only read tournament data');
   await layout();assert.deepEqual(errors,[]);
   console.log(width,'PASS current and delayed 401/403, same-link reconnect, owner scope clearing and draft preservation');
   return;
  }
  const beforeRetry=calls.length;
  holdScene();
  await js(find('#enemy')+'.value="UNSAVED SYNTHETIC LINEUP";location.hash='+JSON.stringify(link.hash));
  await has('#partyVideoPickStatus','場面を照合中');
  await tap('#partyVideoClose');
  await closeHeldScene();
  failSceneRead(429);
  await tap('#partyVideoOpen');
  await has('#partyVideoPickStatus','同じ場面を再読込');
  assert.deepEqual(calls.slice(beforeRetry),['read-video-scene','read-video-scene']);
  failSceneRead(502);
  await tap('#partyVideoRetry');
  await has('#partyVideoPickStatus','同じ場面を再読込');
  assert.deepEqual(calls.slice(beforeRetry),['read-video-scene','read-video-scene','read-video-scene']);
  await tap('#partyVideoClose');
  await tap('#partyVideoOpen');
  await has('#partyVideoScene','元動画 2.210秒');
  assert.deepEqual(calls.slice(beforeRetry),Array(4).fill('read-video-scene'));
  await has('#partyVideoScene','近い観測 2.000秒');
  const scenePlayer=find('#partyVideoScenePlayer');
  assert.ok(await js(scenePlayer+'.hidden'));
  await attach('#partyVideoSceneOriginal',path.join(fixtures,'different.mp4'));
  await has('#partyVideoSceneStatus','元動画と異なります');
  assert.ok(await js(scenePlayer+'.hidden'));
  await attach('#partyVideoSceneOriginal',localFile);
  await wait('!'+scenePlayer+'.hidden && !'+scenePlayer+'.seeking && Math.abs('+scenePlayer+'.currentTime-2.21)<.002');
  await tap('#partyVideoClose');
  assert.equal(await js(find('#enemy')+'.value'),'UNSAVED SYNTHETIC LINEUP');
  assert.equal(videoRequests.filter(r=>r.operation==='save-video-review').length,1);
  await tap('#tourLoad');
  await wait(find('#tourOpponent')+'.options.length>1');
  await js('new Promise(resolve=>{window.addEventListener("hashchange",()=>resolve(),{once:true});location.hash="";})');
  failSceneRead(401);
  await js('location.hash='+JSON.stringify(link.hash));
  await has('#partyVideoPickStatus','大会記録の接続キー');
  switchSceneOwner();
  await tap('#partyVideoConnectKey');await send('Input.insertText',{text:'synthetic-alternate-owner'});
  await tap('#partyVideoConnectSubmit');
  await has('#partyVideoScene','元動画 1.250秒');
  assert.equal(await js(find('#tourOpponent')+'.options.length'),1);
  assert.equal(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length'),0);
  assert.equal(await js(find('#enemy')+'.value'),'UNSAVED SYNTHETIC LINEUP');
  await send('Page.navigate',{url:new URL('/health',link).href});
  await wait('location.pathname==="/health" && document.readyState==="complete"');
  await send('Page.navigate',{url});
  await has('#partyVideoPickStatus','大会記録の接続キー');
  assert.ok(await js(find('#partyVideoPicker')+'.open && !'+find('#partyVideoConnect')+'.hidden'));
  await tap('#partyVideoConnectKey');await send('Input.insertText',{text:conf.key});await tap('#partyVideoConnectSubmit');
  await has('#partyVideoScene','元動画 2.210秒');
  await send('Page.navigate',{url:new URL('/health',link).href});
  await wait('location.pathname==="/health" && document.readyState==="complete"');
  await send('Network.clearBrowserCookies');
  const count=calls.length;
  await send('Page.navigate',{url});
  await wait(find('#auth')+'?.hidden===false && document.readyState==="complete"');
  assert.equal(calls.length,count,'the fragment does not read a scene before authentication');
  const unauthorized=await js(`fetch('/app-api/tournament-analysis',{method:'POST',credentials:'omit',
   headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:'read-video-scene',id:${JSON.stringify(link.hash.slice(7))}})})
   .then(response=>response.status)`);
  assert.ok([401,403].includes(unauthorized));
  await tap('#key');await send('Input.insertText',{text:conf.key});await tap('#login');
  await has('#partyVideoScene','元動画 2.210秒');
  assert.ok(await js(scenePlayer+'.hidden'),'a fresh browser has no original');
  await tap('#partyVideoClose');
  await tap('#partyVideoOpen');
  await has('#partyVideoPickStatus','試合を1つ選んでください');
  await tap('#partyVideoMatches button:first-child');
  await has('#tourVideoMessage','保存した振り返りを開きました');
  await tap('#tourVideoSceneRevoke');
  await has('#tourVideoSceneStatus','リンクを無効にしました');
  await js('location.hash=""');
  await js('location.hash='+JSON.stringify(link.hash));
  await has('#partyVideoPickStatus','この場面のリンクは開けません');
  assert.ok(await js(find('#partyVideoScene')+'.hidden'));
  assert.equal(videoRequests.filter(r=>r.operation==='save-video-review').length,1);
  await layout();assert.deepEqual(errors,[]);
  console.log(width,'PASS saved scene link, exact seek, interrupted retry, 429/502, alternate owner cleanup, lineup preservation and revocation');
  return;
 }

 // Reanalyse before selecting the saved game. The same bytes must recover
 // the saved asset, even when the unlinked scan assigned another salt.
 const scanUnlinked = async file => {
  if (!await js(find('#tourDeselectAllRecords') + '.disabled')) await tap('#tourDeselectAllRecords');
  await attach('#tourVideoLocalFile', file);
  await has('#tourVideoLocalStatus', '試合候補 1件');
  if (!await js(find(first) + '.open')) await tap(first + ' summary');
  await tap(record);
  await tap(candidate);
 };
 await scanUnlinked(localFile);
 await has('#tourVideoLocalStatus', '区間を開きました');
 await has(mark, '外す');
 const reopened = await save();
 assert.equal(reopened.review.asset, localSaved.review.asset);
 assert.match(reopened.previous, /^[a-f0-9]{64}$/);
 assert.deepEqual(reopened.viewer, localSaved.viewer);

 await scanUnlinked(path.join(fixtures, 'different.mp4'));
 await has('#tourVideoMessage', '保存した試合の録画と異なります');
 assert.ok(await js(player + '.hidden'));
 assert.equal(videoRequests.filter(r => r.operation === 'save-video-review').length, 2);

 const rounded = structuredClone(localSaved.review);
 rounded.stream.end_us += 800;
 const roundedFile = path.join(folder, 'rounded.json');
 fs.writeFileSync(roundedFile, JSON.stringify(rounded));
 await attach('#tourVideoImport', roundedFile);
 await has('#tourVideoMessage', '未保存です');
 await attach('#tourVideoOriginal', localFile);
 await stable();
 await fill(slider, rounded.stream.end_us - 1);
 await stable();
 assert.ok(await js('!' + player + '.hidden && ' + player + '.currentTime===' + player + '.duration'));
 await tap(transport + ':first-child');
 await stable();
 await tap(transport + ':last-child');
 await stable();
 assert.ok(await js('!' + player + '.hidden && ' + player + '.currentTime===' + player + '.duration'));

 const android = path.join(fixtures, width === 1280 ? 'android-4096.json' : 'android.json');
 if (width === 1280) assert.ok(fs.statSync(android).size > 480000);
 const androidDoc = JSON.parse(fs.readFileSync(android, 'utf8'));
 await attach('#tourVideoImport', android);
 await has('#tourVideoR01', '観測時刻');
 await select('#tourVideoTimeline', androidDoc.points.length - 1);
 const androidSave = await save();
 assert.deepEqual(androidSave.review, androidDoc);
 assert.equal(androidSave.viewer.position, androidDoc.points.at(-1)[1]);
 await openSaved();
 assert.equal(await js(find('#tourVideoTimeline') + '.selectedIndex'), androidDoc.points.length - 1);
 await appearance();

 await attach('#tourVideoImport', path.join(fixtures, 'practice.json'));
 await has('#tourVideoMessage', '未保存です');
 await fill(slider, 850000);
 await has('#tourVideoTeamAnchor', '選択時刻 0.850秒 ／ 試算の開始 0.500秒');
 await tap(mark);
 const practiceSave = await save();
 assert.equal(practiceSave.focus, 2);
 assert.equal(practiceSave.viewer.position, 850000);
 assert.deepEqual(practiceSave.visual, []);
 await openSaved();
 await has('#tourVideoTeamAnchor', '選択時刻 0.850秒 ／ 試算の開始 0.500秒');
 await has('#tourVideoConsultBasis', '選択時刻 0.850秒 ／ 観測 1.000秒');
 await tap(ribbon + ' .vr-footer .vr-primary');
 await has('#tourVideoTeamStatus', '0.500秒');
 await tap('#tourVideoTeamStart0');
 await has('#tourVideoTeamBoard', '自分 quagsire');
 assert.equal(videoRequests.findLast(r => r.operation === 'video-team').focus, 1);
 await screenshot('r01-practice');
 await appearance();
 assert.doesNotMatch(JSON.stringify(videoRequests), /\.mp4|data:video|blob:|file:|source_identity/);
 assert.deepEqual(errors, []);
 console.log(width, 'PASS R01 local candidate, stop/bookmark/restore, rounded end, Android v2, layout and practice');
};

module.exports.checkAppearance = checkAppearance;
