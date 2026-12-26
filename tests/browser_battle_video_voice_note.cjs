'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');

module.exports=async function checkVoice({
 width,fixtures,localFile,link,calls,videoRequests,errors,js,find,wait,tap,text,has,layout,stable,fill,attach,
 holdVoice,releaseVoice,screenshot,conf,
}){
 const voicePanel=find('#tourVideoVoicePanel');
 const voiceText=find('#tourVideoVoiceText');
 const saves=()=>videoRequests.filter(r=>r.operation==='save-video-scene-note');
 const status='#tourVideoVoiceStatus';
 const player=find('#tourVideoPlayer');
 const markTime=2210000;
 holdVoice();
 await tap('#tourVideoVoiceOpen');
 await has(status,'所感を確認しています');
 await tap('#tourVideoVoiceClose');
 await releaseVoice();
 await js('new Promise(resolve=>setTimeout(resolve,120))');
 assert.ok(await js(voicePanel+'.hidden'));
 assert.equal(await js(voiceText+'.value'),'');
 await tap('#tourVideoVoiceOpen');
 await has(status,'手入力できます');
 assert.ok(await js(find('#tourVideoVoiceSave')+'.disabled'));
 await attach('#tourVideoOriginal',path.join(fixtures,'trimmed.mp4'));
 await has('#tourVideoPlayback','解析した動画とは異なります');
 assert.ok(await js(find('#tourVideoVoiceSave')+'.disabled'));
 assert.equal(saves().length,0);

 await attach('#tourVideoOriginal',localFile);
 await stable();
 await wait('!'+find('#tourVideoVoiceSave')+'.disabled');
 await tap('#tourVideoVoiceSave');
 await has(status,'所感を入力してください');
 await fill('#tourVideoVoiceText','  交代が遅れた\n次は相手の技を数える  ');
 await fill('#tourVideoVoiceStart','2.900');
 await fill('#tourVideoVoiceEnd','1.600');
 await tap('#tourVideoVoiceSave');
 await has(status,'終了は開始より後');
 assert.equal(saves().length,0);
 await fill('#tourVideoVoiceStart','1.100');
 await fill('#tourVideoVoiceEnd','1.600');
 await tap('#tourVideoVoiceSave');
 await has(status,'所感を保存しました');
 assert.deepEqual(saves()[0].note,{speech_start_us:1100000,speech_end_us:1600000,text:'交代が遅れた\n次は相手の技を数える'});
 assert.equal(saves()[0].source_us,markTime);
 assert.deepEqual(Object.keys(saves()[0]).sort(),['asset','note','operation','previous','ref','source_us','version']);
 await tap('#tourVideoVoiceJump');
 await stable();
 assert.ok(Math.abs(await js(player+'.currentTime')-1.1)<.002);
 await has('#tourVideoVoiceTargetTime','2.210秒');
 await tap('#tourVideoVoiceCopy');
 const clipboard=String(await js('window.sceneText'));
 assert.match(clipboard,/本人の所感[\s\S]*2\.210秒[\s\S]*1\.100秒[\s\S]*1\.600秒[\s\S]*交代が遅れた/);
 await screenshot('voice-note');

 const anotherTab={...saves()[0],previous:1,note:{...saves()[0].note,text:'別画面で保存した所感'}};
 const changed=await js(`fetch('/app-api/tournament-analysis',{method:'POST',
   headers:{'Content-Type':'application/json','Authorization':${JSON.stringify('Bearer '+conf.key)}},
   body:${JSON.stringify(JSON.stringify(anotherTab))}}).then(r=>r.status)`);
 assert.equal(changed,200);
 await fill('#tourVideoVoiceText','修正した所感');
 await tap('#tourVideoVoiceSave');
 await has(status,'別の画面で所感が更新');
 assert.equal(await js(voiceText+'.value'),'修正した所感');
 assert.ok(await js(find('#tourVideoVoiceSave')+'.disabled'));
 await tap('#tourVideoVoiceReload');
 await has(status,'入力は残しています');
 await has('#tourVideoVoiceStored','別画面で保存した所感');
 assert.equal(await js(voiceText+'.value'),'修正した所感');
 assert.ok(await js(find('#tourVideoVoiceCopy')+'.disabled'));
 await fill('#tourVideoVoiceEnd','');
 await tap('#tourVideoVoiceSave');
 await has(status,'所感を保存しました');
 assert.equal(saves().at(-1).previous,2);
 assert.equal(saves().at(-1).note.speech_end_us,null);

 await js('location.hash='+JSON.stringify(link.hash));
 await has('#partyVideoScene','元動画 2.210秒');
 await has('#partyVideoSceneVoice','修正した所感');
 await has('#partyVideoSceneVoice','1.100秒 〜 不明');
 await attach('#partyVideoSceneOriginal',localFile);
 const linkedPlayer=find('#partyVideoScenePlayer');
 await wait('!'+linkedPlayer+'.hidden && !'+linkedPlayer+'.seeking && Math.abs('+linkedPlayer+'.currentTime-2.21)<.002');
 await tap('#partyVideoSceneVoiceJump');
 await wait('!'+linkedPlayer+'.seeking && Math.abs('+linkedPlayer+'.currentTime-1.1)<.002');
 await tap('#partyVideoClose');

 assert.ok(await js('!'+voicePanel+'.hidden'));
 await tap('#tourVideoVoiceDelete');
 await has(status,'所感を削除しました');
 assert.equal(saves().at(-1).note,null);
 await tap('#tourVideoVoiceClose');
 await tap('#tourVideoVoiceHistory > summary');
 await has('#tourVideoVoiceHistoryStatus','表示できる所感はありません');
 await js(player+'.currentTime=2.21');
 await stable();
 await tap('#tourVideoVoiceOpen');
 await has(status,'手入力できます');
 assert.equal(await js(voiceText+'.value'),'');
 assert.ok(await js(find('#tourVideoVoiceDelete')+'.disabled'));
 assert.equal(videoRequests.filter(r=>r.operation==='save-video-review').length,1);

 assert.ok(!calls.includes('prepare-video-consult'));
 await layout();assert.deepEqual(errors,[]);
 console.log(width,'PASS manual scene note: wrong trim, independent times, stale reply, conflict, link and removal');
};

async function registeredRequest(js,conf,args){
 const headers=JSON.stringify({'Content-Type':'application/json','Authorization':'Bearer '+conf.key});
 const body=JSON.stringify(JSON.stringify(args));
 return js(`fetch('/app-api/tournament-analysis',{method:'POST',headers:${headers},body:${body}})
  .then(async response=>({status:response.status,data:await response.json().catch(()=>null)}))`);
}

module.exports.checkVoiceAuth=async function({
 width,localFile,localSaved,calls,videoRequests,errors,send,js,find,wait,tap,has,layout,stable,fill,attach,openSaved,
 failVoiceSave,holdVoiceSave,releaseVoiceSave,changeVoiceBinding,conf,
}){
 const status='#tourVideoVoiceStatus',input=find('#tourVideoVoiceText'),saves=()=>
  videoRequests.filter(r=>r.operation==='save-video-scene-note');
 const save='#tourVideoVoiceSave';
 const openEditor=async()=>{
  await tap('#tourVideoVoiceOpen');
  await attach('#tourVideoOriginal',localFile);
  await stable();await wait('!'+find(save)+'.disabled');
 };
 const auth=width===320?401:403;
 await openEditor();
 await fill('#enemy','UNSAVED SYNTHETIC LINEUP');
 await fill('#tourVideoVoiceText','認証切れを越える所感');
 await fill('#tourVideoVoiceStart','1.100');
 await fill('#tourVideoVoiceEnd','1.600');
 failVoiceSave(502);
 await tap(save);
 await has(status,'入力を残しました');
 assert.equal(await js(input+'.value'),'認証切れを越える所感');
 await tap('#tourVideoVoiceReload');
 await has(status,'入力は残しています');
 failVoiceSave(auth);
 await tap(save);
 await has('#tourRecordStatus','未保存の所感はこの画面に一時保持');
 assert.equal(await js(input+'.value'),'');
 assert.equal(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length'),0);
 assert.equal(await js(find('#enemy')+'.value'),'UNSAVED SYNTHETIC LINEUP');
 assert.equal(saves().length,2);
 const afterRejection=calls.length;
 await tap('#partyVideoOpen');
 await has('#partyVideoPickStatus','接続キーを入力してください');
 assert.equal(calls.length,afterRejection,'the rejected credential must not be reused by the recording entry');
 await tap('#partyVideoClose');

 const reconnect=async()=>{
  await tap('#tourRegistryKey');
  await send('Input.insertText',{text:conf.key});
  await tap('#tourRegistryReconnect button');
  await has('#tourRecordStatus','保存した試合を復元しました');
  await openSaved();
 };
 await reconnect();
 await tap('#tourVideoVoiceOpen');
 await has(status,'未保存の入力を戻しました');
 assert.equal(await js(input+'.value'),'認証切れを越える所感');
 assert.equal(await js(find('#tourVideoVoiceStart')+'.value'),'1.100');
 assert.equal(await js(find('#tourVideoVoiceEnd')+'.value'),'1.600');
 assert.ok(await js(find(save)+'.disabled'),'reattach the exact original before saving');
 await attach('#tourVideoOriginal',localFile);await stable();
 await wait('!'+find(save)+'.disabled');
 assert.equal(saves().length,2,'reauthentication and opening must never resend a save');

 holdVoiceSave();
 await tap(save);await has(status,'所感を保存しています');
 await tap('#tourVideoVoiceClose');
 await releaseVoiceSave(auth);
 await js('new Promise(resolve=>setTimeout(resolve,120))');
 assert.ok(await js(find('#tourRegistryReconnect')+'.hidden'),'a delayed rejection after closing cannot clear the owner');
 assert.ok(await js('document.querySelectorAll("#tourRecordList [data-video-ref]").length>0'));
 await tap('#tourVideoVoiceOpen');await has(status,'手入力できます');
 assert.equal(await js(input+'.value'),'','discard in-flight edits explicitly closed before the error');
 await fill('#tourVideoVoiceText','別の認証済みスコープには表示しない');
 failVoiceSave(auth);await tap(save);
 await has('#tourRecordStatus','未保存の所感はこの画面に一時保持');
 if(width===390){
  const version=(await registeredRequest(js,conf,{operation:'read-video-review',ref:localSaved.ref})).data.version;
  const updated=await registeredRequest(js,conf,{...localSaved,previous:version,topic:'selection'});
  assert.equal(updated.status,200);
  assert.notEqual(updated.data.version,version);
 }
 await reconnect();
 // Isolate the binding mismatch at 320 px. SQLite tests also exercise real foreign-owner rejection.
 if(width===320)changeVoiceBinding();
 await tap('#tourVideoVoiceOpen');await has(status,'手入力できます');
 assert.equal(await js(input+'.value'),'');
 await tap('#tourVideoVoiceClose');
 await tap('#tourVideoVoiceOpen');await has(status,'手入力できます');
 assert.equal(await js(input+'.value'),'','the rejected draft must not return after a verified mismatch');
 assert.equal(saves().length,4);
 await layout();assert.deepEqual(errors,[]);
 console.log(width,'PASS 502 retention,',auth,'explicit same-scope recovery, mismatch rejection, closed late failure, no replay');
};

module.exports.checkVoiceOffset=async function({
 width,localFile,localSaved,videoRequests,errors,js,find,wait,tap,has,layout,stable,fill,attach,openSaved,conf,
}){
 const delta=130000000;
 const shifted={...localSaved,previous:(await registeredRequest(js,conf,
  {operation:'read-video-review',ref:localSaved.ref})).data.version};
 shifted.review={...shifted.review,stream:{...shifted.review.stream,offset_us:delta}};
 shifted.viewer={...shifted.viewer,marks:[delta+2210000],position:delta+2210000};
 const advanced=await registeredRequest(js,conf,shifted);
 assert.equal(advanced.status,200);
 assert.equal(advanced.data.saved.review.stream.offset_us,delta);
 await openSaved();
 await attach('#tourVideoOriginal',localFile);await stable();
 await wait('!'+find('#tourVideoSceneControls')+'.hidden');
 await tap('#tourVideoVoiceOpen');
 const status='#tourVideoVoiceStatus';
 await has('#tourVideoVoiceTargetTime','132.210秒');
 await has(status,'手入力できます');
 await fill('#tourVideoVoiceText','元配信の本人の所感');
 await fill('#tourVideoVoiceStart','1.100');
 await tap('#tourVideoVoiceSave');
 await has(status,'保存済み区間内');
 await fill('#tourVideoVoiceStart','131.100');
 await tap('#tourVideoVoiceSave');await has(status,'所感を保存しました');
 const actual=videoRequests.filter(r=>r.operation==='save-video-scene-note');
 assert.equal(actual.length,1);
 assert.equal(actual[0].source_us,132210000);
 assert.equal(actual[0].note.speech_start_us,131100000);
 await tap('#tourVideoVoiceJump');await stable();
 assert.ok(Math.abs(await js(find('#tourVideoPlayer')+'.currentTime')-1.1)<.002);
 await layout();assert.deepEqual(errors,[]);
 console.log(width,'PASS 130 s source offset: scene 132.210 s, speech 131.100 s seeks to file 1.100 s');
};

module.exports.checkVoiceHistory=async function({
 width,localFile,localSaved,errors,js,find,wait,tap,text,has,layout,stable,fill,attach,openSaved,
 confirmVoiceHistoryDelete,conf,
}){
 const status='#tourVideoVoiceStatus';
 const history='#tourVideoVoiceHistoryList';
 await attach('#tourVideoOriginal',localFile);await stable();
 await tap('#tourVideoVoiceOpen');
 await wait('!'+find('#tourVideoVoiceSave')+'.disabled');
 await fill('#tourVideoVoiceText','訂正前の本文');
 await fill('#tourVideoVoiceStart','1.100');
 await fill('#tourVideoVoiceEnd','1.600');
 await tap('#tourVideoVoiceSave');await has(status,'所感を保存しました');
 await fill('#tourVideoVoiceText','旧版の訂正後');
 await fill('#tourVideoVoiceEnd','');
 await tap('#tourVideoVoiceSave');await has(status,'所感を保存しました');
 await tap('#tourVideoVoiceClose');
 await tap('#tourVideoVoiceHistory > summary');
 await has(history,'現行の録画版');
 await has(history,'訂正前の所感');
 await has(history,'訂正前の本文');
 await has(history,'1.100秒 〜 1.600秒');
 await has(history,'1.100秒 〜 不明');

 const version=(await registeredRequest(js,conf,{operation:'read-video-review',ref:localSaved.ref})).data.version;
 const advanced=await registeredRequest(js,conf,{...localSaved,previous:version,topic:'selection'});
 assert.equal(advanced.status,200);
 const stale=await registeredRequest(js,conf,{operation:'read-video-scene-note',asset:localSaved.review.asset,
  ref:localSaved.ref,version,source_us:2210000});
 assert.equal(stale.status,404);
 await openSaved();
 await tap('#tourVideoVoiceHistory > summary');
 await has(history,'旧版の訂正後');
 await has(history,'訂正前の本文');
 await has(history,'記録・訂正日時');
 assert.match(await text(history),/旧版 [a-f0-9]{8}/);
 assert.doesNotMatch(await text(history),/現行の録画版/);
 confirmVoiceHistoryDelete();
 await tap(history+' button');
 await has('#tourVideoVoiceHistoryStatus','所感と訂正履歴を削除しました');
 assert.doesNotMatch(await text(history),/旧版の訂正後|訂正前の本文/);
 await tap('#tourVideoVoiceHistory > summary');
 await tap('#tourVideoVoiceHistory > summary');
 await has('#tourVideoVoiceHistoryStatus','表示できる所感はありません');
 await layout();assert.deepEqual(errors,[]);
 console.log(width,'PASS current/old version correction history, dated revisions, unknown speech end and explicit full deletion');
};
