// Unlinked footage stays in this tab. Choosing an interval never writes a record.
function localBattleVideo({host,make,valid,accept,knownAsset,recordRef}){
 const box=make('details','Local'),input=make('input','LocalFile'),movie=make('video','Preview');
 const state=make('p','LocalStatus'),list=make('div','LocalList'),range=make('div','LocalRange');
 const button=(key,text,run)=>{
  const b=make('button','Local'+key,text);b.type='button';b.onclick=run;
  b.style.cssText='max-width:100%;white-space:normal;min-height:44px;margin:3px';
  return b;
 };
 const start=make('input','LocalStart'),end=make('input','LocalEnd'),position=make('input','LocalPosition');
 for(const el of [start,end]){
  el.type='number';el.step='0.000001';el.min='0';el.style.width='8em';
 }
 const label=(text,el)=>{const l=node('label',text);l.append(el);return l;};
 let ticket=0,data=null,file=null,url='',paused=false,ready=false,unpause=null,measuring=false,matching=false;
 const large=()=>!!file&&file.size>videoAutoBytes;
 const resume=()=>{paused=false;unpause?.();unpause=null;pause.textContent='一時停止';};
 const pause=button('Pause','一時停止',()=>{
  if(paused)resume();
  else{paused=true;pause.textContent='再開';}
 });
 function closePreview(){
  movie.hidden=true;
  movie.pause();movie.removeAttribute('src');movie.load();
  if(url)URL.revokeObjectURL(url);
  url='';
 }
 function reset(){
  ticket++;resume();file=data=null;measuring=matching=false;range.inert=false;
  cancel.textContent='録画を閉じる';list.replaceChildren();
  range.hidden=pause.hidden=cancel.hidden=true;
  closePreview();
  input.value=state.textContent='';
 }
 const cancel=button('Cancel','録画を閉じる',()=>{
  if(!measuring){reset();return;}
  ticket++;
  measuring=false;range.inert=false;cancel.textContent='録画を閉じる';
  state.textContent=(matching?'元動画の照合':'解析')+'を中止しました。同じ区間で再試行できます。';
  matching=false;
 });
 async function choose(a,b,kind){
  if(!data||!valid())return;
  start.value=String(a/1e6);end.value=String(b/1e6);
  if(a<0||b>data.end||!(a<b)){state.textContent='開始・終了の秒数を確認してください。';return;}
  if(!ready){state.textContent='未紐付けです。保存した試合を1つ選び、この区間を開いてください。';return;}
  const id=ticket;
  const active=()=>id===ticket&&valid();
  try{
   const doc=videoStreamReview(data,a,b,0,kind,true);
   if(await accept(doc,file,active)&&active()){
    closePreview();
    state.textContent='区間を開きました。試合を確認し、保存してください。';
   }
  }catch(e){if(active())state.textContent=e.message==='empty'?'この区間に観測はありません。':'この区間を開けません。試合ごとに開始・終了を指定してください。';}
 }
 async function chooseLarge(a,b){
  if(!ready){state.textContent='保存した試合を1つ選んでください。';return;}
  if(measuring||!valid())return;
  const id=++ticket,ref=recordRef();
  const active=()=>id===ticket&&valid()&&recordRef()===ref;
  const media=file;
  movie.pause();measuring=true;range.inert=true;cancel.textContent='解析を中止';
  state.textContent='選んだ区間を端末内で確認中…';
  try{
   const result=await measureLocalRange(media,a,b,position.valueAsNumber,active,(pct,phase)=>{
    if(!active())return;
    matching=phase==='match';
    cancel.textContent=matching?'照合を中止':'解析を中止';
    state.textContent=matching?videoMatchProgress(pct):'選んだ区間を解析中　'+pct+'%';
   },knownAsset());
   if(!active())return;
   const doc=videoStreamReview(result,a,b,0,'manual',true);
   if(await accept(doc,media,active)&&active()){
    closePreview();state.textContent='区間を開きました。試合を確認し、保存してください。';
   }else if(active())state.textContent='試合と元動画を確認してください。';
  }catch(e){if(active())state.textContent=videoRangeMessage(e);}
  finally{
   if(id===ticket){
    if(!active())state.textContent='試合が変更されました。区間を選び直してください。';
    measuring=matching=false;range.inert=false;cancel.textContent='録画を閉じる';
   }
  }
 }
 const manual=button('Open','この区間を開く',()=>{
  if(![start,end].every(x=>Number.isFinite(x.valueAsNumber)&&x.validity.valid)){
   state.textContent='開始と終了を秒数で入力してください。';return;
  }
  const a=Math.round(start.valueAsNumber*1e6),b=Math.round(end.valueAsNumber*1e6);
  if(large())void chooseLarge(a,b);
  else void choose(a,b,'manual');
 });
 const timeButton=(id,text,input)=>button(id,text,()=>{
  if(movie.readyState)input.value=String(Math.round(movie.currentTime*1e6)/1e6);
 });
 const capture=node('div');
 capture.append(timeButton('SetStart','再生位置を開始にする',start),timeButton('SetEnd','再生位置を終了にする',end));
 position.type='number';position.min='0';position.max='100';position.value='50';position.style.width='5em';
 const crop=label('横長動画での対戦画面の位置（左0・中央50・右100）',position);
 range.append(label('開始（秒）',start),label(' 終了（秒）',end),capture,crop,manual);
 movie.onloadedmetadata=()=>{
  if(large()&&Number.isFinite(movie.duration)&&!end.value)end.value=String(Math.floor(Math.min(120,movie.duration)*1e6)/1e6);
 };
 movie.onerror=()=>{if(large()&&url)state.textContent='この端末では動画を再生できません。時刻が分かる場合は秒数を指定できます。';};
 input.type='file';input.accept='video/mp4,.mp4';input.style.maxWidth='100%';
 movie.controls=movie.playsInline=movie.muted=true;movie.style.cssText='width:100%;max-height:46vh';
 state.setAttribute('role','status');
 box.append(node('summary','端末の録画を分析する'),node('p','縦画面のMP4を端末内で読み取ります。動画と音声は送信しません。'),label('録画を選択',input),movie,pause,cancel,state,list,range);
 host.append(box);reset();
 input.onchange=async()=>{
  const selected=input.files?.[0];if(!selected||!valid())return;
  reset();const id=ticket;file=selected;
  const active=()=>id===ticket&&valid();
  url=URL.createObjectURL(file);movie.src=url;movie.hidden=pause.hidden=cancel.hidden=false;
  capture.hidden=crop.hidden=!large();
  manual.textContent=large()?'この区間を解析する':'この区間を開く';
  if(large()){
   pause.hidden=true;
   if(file.size>videoRangeBytes){state.textContent='この動画は再生できます。端末内の区間解析は2 GiBまでです。';return;}
   start.value='0';end.value='';position.value='50';range.hidden=false;
   state.textContent='録画を再生し、試合の開始・終了を選んでください。1回に5分まで解析できます。';
   return;
  }
  state.textContent='端末内で解析中…';
  try{
   const measured=await measureLocalStream(file,50,active,async pct=>{
    if(!active())return;
    state.textContent='映像のHP・ゲージを確認中　'+pct+'%';
    if(paused)await new Promise(resolve=>{unpause=resolve;});
   },knownAsset());
   if(!active())return;
   data=measured;start.value='0';end.value=String(data.end/1e6);range.hidden=false;
   let count=0;
   for(const [kind,a,b] of detectVideoSegments(data.frames,0,data.end)){
    const time=(a/1e6)+'〜'+(b/1e6)+'秒';
    list.append(kind==='match'?button('Game'+(++count),'試合候補 '+count+'　'+time,()=>choose(a,b,'auto')):
     node('p',(kind==='non_battle'?'対戦外候補　':'判定不能　')+time));
   }
   state.textContent=(ready?'':'未紐付け。')+'試合候補 '+count+'件。開始・終了は手動で修正できます。技・ターンは観測だけでは確定しません。';
  }catch(e){
   if(!active())return;
   state.textContent=({decoder:'この端末では復号できません。',clock:'元の時刻を確認できません。',layout:'対応する縦画面ではありません。'}[e.message]||'このMP4には対応していません。')+' 動画を見ながら手動で記録するか、解析ファイルを開いてください。';
  }finally{if(id===ticket)pause.hidden=true;}
 };
 return {reset,select(value){ready=value;},lock(value){range.inert=value||measuring;list.inert=input.disabled=value;}};
}
