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
 await js(player+'.currentTime=2.21');
 await stable();
 await tap('#tourVideoVoiceOpen');
 await has(status,'手入力できます');
 assert.equal(await js(voiceText+'.value'),'');
 assert.ok(await js(find('#tourVideoVoiceDelete')+'.disabled'));
 assert.equal(videoRequests.filter(r=>r.operation==='save-video-review').length,1);
 assert.ok(!calls.includes('prepare-video-consult'));
 assert.match(await text('#tourVideoVoiceTargetTime'),/2\.210秒/);
 await layout();assert.deepEqual(errors,[]);
 console.log(width,'PASS manual scene note: trimmed original rejected, independent times, stale reply, conflict, reload, same link and removal');
};
