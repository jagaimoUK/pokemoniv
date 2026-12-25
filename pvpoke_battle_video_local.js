// Unlinked footage stays in this tab. Choosing an interval never writes a record.
function localBattleVideo({host,make,valid,accept,knownAsset}){
 const box=make('details','Local'),input=make('input','LocalFile'),movie=make('video','Preview');
 const state=make('p','LocalStatus'),list=make('div','LocalList'),range=make('div','LocalRange');
 const button=(key,text,run)=>{
  const b=make('button','Local'+key,text);b.type='button';b.onclick=run;
  b.style.cssText='max-width:100%;white-space:normal;min-height:44px;margin:3px';
  return b;
 };
 const start=make('input','LocalStart'),end=make('input','LocalEnd');
 for(const el of [start,end]){
  el.type='number';el.step='0.000001';el.min='0';el.style.width='8em';
 }
 const label=(text,el)=>{const l=node('label',text);l.append(el);return l;};
 let ticket=0,data=null,file=null,url='',paused=false,ready=false,unpause=null;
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
  ticket++;resume();file=data=null;list.replaceChildren();
  range.hidden=pause.hidden=cancel.hidden=true;
  closePreview();
  input.value=state.textContent='';
 }
 const cancel=button('Cancel','録画を閉じる',reset);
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
 const manual=button('Open','この区間を開く',()=>{
  if(![start,end].every(x=>Number.isFinite(x.valueAsNumber)&&x.validity.valid)){
   state.textContent='開始と終了を秒数で入力してください。';return;
  }
  choose(Math.round(start.valueAsNumber*1e6),Math.round(end.valueAsNumber*1e6),'manual');
 });
 range.append(label('開始（秒）',start),label(' 終了（秒）',end),manual);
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
   state.textContent=({large:'128 MiBを超える録画は試合ごとに切り出してください。',decoder:'この端末では復号できません。',clock:'元の時刻を確認できません。',layout:'対応する縦画面ではありません。'}[e.message]||'このMP4には対応していません。')+' 動画を見ながら手動で記録するか、解析ファイルを開いてください。';
  }finally{if(id===ticket)pause.hidden=true;}
 };
 return {reset,select(value){ready=value;},lock(value){range.inert=list.inert=input.disabled=value;}};
}
