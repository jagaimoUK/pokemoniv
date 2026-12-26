const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');

module.exports=async function verify({width,directory,calls,videoRequests,errors,send,js,find,wait,tap,has,layout}){
 const first='#tourRecordList article:first-child details',movie=find('#tourVideoPreview'),player=find('#tourVideoPlayer');
 const file=path.join(directory,'large.mp4'),wrong=path.join(directory,'wrong.mp4');
 assert.ok(fs.statSync(file).size>128*1024*1024);
 const attach=async(selector,name)=>{
  const {root}=await send('DOM.getDocument');
  const {nodeId}=await send('DOM.querySelector',{nodeId:root.nodeId,selector});
  await send('DOM.setFileInputFiles',{nodeId,files:[name]});
 };
 const fill=(selector,value)=>js(find(selector)+'.value='+JSON.stringify(value));
 await js(`(()=>{
  const read=Blob.prototype.arrayBuffer,decode=VideoDecoder.prototype.decode;
  const now=performance.now.bind(performance);
  window.rangeProbe={max:0,bytes:0,decodes:0,hold:false,release:null,advanceMs:0};
  Object.defineProperty(performance,'now',{configurable:true,value:()=>now()+rangeProbe.advanceMs});
  Blob.prototype.arrayBuffer=function(){
   rangeProbe.max=Math.max(rangeProbe.max,this.size);
   rangeProbe.bytes+=this.size;
   if(rangeProbe.hold){
    rangeProbe.hold=false;
    return new Promise((resolve,reject)=>{
     rangeProbe.release=()=>{rangeProbe.release=null;read.call(this).then(resolve,reject);};
    });
   }
   return read.call(this);
  };
  VideoDecoder.prototype.decode=function(chunk){rangeProbe.decodes++;return decode.call(this,chunk);};
 })()`);
 await tap(first+' summary');
 await tap(first+' label input');
 await tap('#tourVideoLocal > summary');
 const before=calls.length;
 await attach('#tourVideoLocalFile',file);
 await has('#tourVideoLocalStatus','試合の開始・終了を選んでください');
 await wait(movie+'.readyState>0 && '+movie+'.duration===185');
 assert.equal((await js('rangeProbe')).bytes,0,'preview does not scan or hash');
 await js(movie+'.currentTime=170.111');
 await wait('!'+movie+'.seeking');
 await tap('#tourVideoLocalSetStart');
 assert.equal(await js(find('#tourVideoLocalStart')+'.value'),'170.111');
 await fill('#tourVideoLocalEnd','174.25');
 // Cancel during the first async index read, then retry only once it exits.
 await js(find('#tourVideoLocalOpen')+'.click();'+find('#tourVideoLocalCancel')+'.click()');
 await has('#tourVideoLocalStatus','解析を中止しました');
 await wait('!videoRangeBusy');
 assert.equal(calls.length,before);
 const expectedRef=await js(find(first+' [data-video-ref]')+'.dataset.videoRef');
 if(width===390){
  const startHeldRead=async()=>{
   await js('rangeProbe.hold=true');
   await tap('#tourVideoLocalOpen');
   await wait('typeof rangeProbe.release==="function" && videoRangeBusy');
  };
  await startHeldRead();
  await tap('#tourVideoLocalCancel');
  await has('#tourVideoLocalStatus','解析を中止しました');
  await tap('#tourVideoLocalOpen');
  await has('#tourVideoLocalStatus','直前の解析を終了しています');
  assert.ok(await js('videoRangeBusy'));
  await tap(first+' label input');
  await tap(first+' > div:nth-of-type(2) label input');
  await js('rangeProbe.release()');
  await wait('!videoRangeBusy');
  assert.equal(calls.length,before,'the cancelled range cannot open for a different record');
  assert.equal(videoRequests.length,0);
  assert.ok(await js(player+'.hidden'));
  await tap(first+' > div:nth-of-type(2) label input');
  await tap(first+' label input');

  await startHeldRead();
  // The actual Blob read is delayed; advance only the test clock, then
  // release the native read so the controller can observe its deadline.
  await js('rangeProbe.advanceMs=61000;rangeProbe.release()');
  await has('#tourVideoLocalStatus','この端末で処理できる量を超えました');
  await wait('!videoRangeBusy');
  await js('rangeProbe.advanceMs=0');
  assert.equal(calls.length,before);
  assert.equal(videoRequests.length,0);
  console.log(width,'PASS delayed Blob cancellation, immediate retry guard, record switch and deadline recovery');
 }
 const started=Date.now(),heap0=await send('Runtime.getHeapUsage');
 await tap('#tourVideoLocalOpen');
 await has('#tourVideoLocalStatus','区間を開きました');
 const elapsed=Date.now()-started,heap1=await send('Runtime.getHeapUsage');
 const measure=await js('rangeProbe');
 assert.ok(measure.max<=8*1024*1024);
 assert.ok(measure.decodes>=49&&measure.decodes<=76,JSON.stringify(measure));
 assert.ok(calls.slice(before).every(op=>op==='read-video-review'));
 await wait(player+'.readyState>0 && !'+player+'.seeking && Math.abs('+player+'.currentTime-170.167)<0.002');
 await js(player+'.currentTime=185');
 await wait(player+'.paused && '+player+'.currentTime<174.25 && '+player+'.currentTime>=170.111');
 await tap('#tourVideoSave');
 await has('#tourVideoMessage','振り返りを保存しました');
 const saved=videoRequests.filter(r=>r.operation==='save-video-review').at(-1);
 assert.equal(saved.ref,expectedRef);
 assert.deepEqual(saved.review.clock,[1,90000,0,170111000]);
 assert.equal(saved.review.stream.end_us,174250000);
 assert.deepEqual(saved.review.points[0].slice(0,3),[2042,15315000,55667]);
 assert.ok(saved.review.points.every(p=>p[2]>=0&&p[2]<4139000));
 assert.doesNotMatch(JSON.stringify(videoRequests),/\.mp4|youtube|data:video|blob:|file:|source_identity/);
 await tap('#tourDeselectAllRecords');
 if(!await js(find(first)+'.open'))await tap(first+' summary');
 await tap(first+' [data-video-ref]');
 await has('#tourVideoMessage','保存した振り返りを開きました');
 await attach('#tourVideoOriginal',wrong);
 await has('#tourVideoPlayback','解析した動画とは異なります');
 assert.ok(await js(player+'.hidden'));
 await attach('#tourVideoOriginal',file);
 await wait('!'+player+'.hidden && '+player+'.readyState>0 && !'+player+'.seeking && '+player+'.currentTime>=170.111 && '+player+'.currentTime<174.25');
 if(width===390){
  await tap('#tourVideoStream > summary');
  const input=async(selector,value)=>js(`(()=>{
   const e=${find(selector)};e.value=${JSON.stringify(value)};e.dispatchEvent(new Event('input',{bubbles:true}));
  })()`);
  await input('#tourVideoUrl','https://www.youtube.com/live/synthetic00');
  await tap('#tourVideoStreamPermission');
  await attach('#tourVideoStreamFile',file);
  await tap('#tourVideoStreamScan');
  await has('#tourVideoStreamStatus','試合の開始・終了を選んでください');
  await fill('#tourVideoStreamFrom','170.111');await fill('#tourVideoStreamTo','174.250');
  await tap('#tourVideoStreamRange');
  await has('#tourVideoStreamStatus','選択した区間を開きました');
  assert.equal(videoRequests.filter(r=>r.operation==='save-video-review').length,1,'opening does not write');
  const landscape=path.join(directory,'large-wide.mp4');
  if(fs.existsSync(landscape)){
   await tap('#tourDeselectAllRecords');
   if(!await js(find(first)+'.open'))await tap(first+' summary');
   await tap(first+' > div:nth-of-type(2) [data-video-ref]');
   await has('#tourVideoMessage','まだ振り返りはありません');
   await tap('#tourVideoStream > summary');
   await input('#tourVideoUrl','https://www.youtube.com/live/synthetic00');
   await tap('#tourVideoStreamPermission');
   await attach('#tourVideoStreamFile',landscape);
   await tap('#tourVideoStream > details > summary');
   await input('#tourVideoStreamOffset','3600.123');await input('#tourVideoStreamPosition','100');
   await tap('#tourVideoStreamScan');
   await has('#tourVideoStreamStatus','試合の開始・終了を選んでください');
   await fill('#tourVideoStreamFrom','15.000');await fill('#tourVideoStreamTo','17.000');
   await tap('#tourVideoStreamRange');
   await has('#tourVideoStreamStatus','選択した区間を開きました');
   await has('#tourVideoStreamSelected','元配信 01:00:15.123367');
   await tap('#tourVideoEvidence > summary');await has('#tourVideoSource','PTS 1350033 × 1/90000');
   await wait('Math.round('+player+'.currentTime*1e6)===15000367');
   console.log(width,'PASS oversized landscape VFR, permission and separate file/source clocks');
  }

 }
 await layout();assert.deepEqual(errors,[]);
 console.log(width,'PASS 185s local MP4 range, cancellation, exact seek, range save/restore and wrong-file rejection',
  JSON.stringify({elapsedMs:elapsed,largestBlobRead:measure.max,decodedFrames:measure.decodes,
   jsHeapBefore:heap0.usedSize,jsHeapAfter:heap1.usedSize}));
};
