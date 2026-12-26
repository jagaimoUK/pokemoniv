// Reject unexpected fields before any preview content can become a request body.
function validateLocalBattleReview(d){
 const check=value=>{if(!value)throw Error('invalid review');};
 const int=(x,max=Number.MAX_SAFE_INTEGER,min=0)=>Number.isSafeInteger(x)&&x>=min&&x<=max;
 const tuple=(a,n)=>Array.isArray(a)&&a.length===n;
 const hash=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
 const pair=(a,n)=>tuple(a,2)&&int(a[0],n)&&int(a[1],n,a[0]);
 const v2=d.schema==='battle_video_review_v2';
 const keys=Object.keys(d).filter(k=>!['practice','team','stream'].includes(k)&&!(v2&&k==='reconstruction'));
 check(keys.length===9&&keys.sort().join()==='asset,clock,engine,events,method,points,sampled,schema,windows');
 check((v2||d.schema==='battle_video_review_v1')&&hash(d.asset)&&['portrait','profile'].includes(d.method)&&typeof d.sampled==='boolean');
 check(tuple(d.clock,4)&&d.clock.slice(0,2).every(v=>int(v,1e9,1))&&int(d.clock[2],Number.MAX_SAFE_INTEGER,-1e14)&&int(d.clock[3],864e8));
 check(Array.isArray(d.points)&&d.points.length>0&&d.points.length<=(v2?4096:260)&&JSON.stringify(d).length<=(v2?240000:22000));
 let prev=[-1,0,-1];
 for(const p of d.points){
  check(tuple(p,8)&&int(p[0])&&int(p[1],Number.MAX_SAFE_INTEGER,-1e14)&&int(p[2],864e8)&&p[0]>prev[0]&&p[2]>prev[2]);
  check(Math.abs((p[1]-d.clock[2])*d.clock[0]/d.clock[1]*1e6-p[2]-d.clock[3])<=.5001);
  check(['ok','excluded','gap','partial'].includes(p[7])&&p.slice(3,7).every(x=>x===null||(int(x,1000)&&p[7]!=='excluded')));
  prev=p;
 }
 check(Array.isArray(d.events)&&d.events.length<=160);
 const seen=new Set(),shields={self:0,opponent:0};
 let last=0,finished=false;
 for(const e of d.events){
  check(tuple(e,3)&&int(e[0],d.points.length-1,last)&&!finished);
  const [i,who,kind]=e;last=i;
  check(typeof who==='string'&&typeof kind==='string'&&!seen.has(e.join()));
  seen.add(e.join());finished=who==='result';
  check(finished?['win','loss','draw','interrupt','unknown'].includes(kind):
   ['self','opponent'].includes(who)&&['fast_start','fast_hit','fast_cancel','switch','shield'].includes(kind));
  if(kind==='shield')check(++shields[who]<=2);
  check(!(seen.has([i,who,'fast_hit'].join())&&seen.has([i,who,'fast_cancel'].join())));
 }
 check(Array.isArray(d.windows)&&d.windows.length<=(v2?240:60));
 check(d.windows.length?tuple(d.engine,3)&&hash(d.engine[0])&&hash(d.engine[1])&&typeof d.engine[2]==='boolean':d.engine===null);
 last=0;
 for(const w of d.windows){
  check(tuple(w,5)&&int(w[0],d.points.length-1,last)&&int(w[1],d.points.length-1,w[0]+1));
  last=w[1];
  check(w[2]===null||(pair(w[2],60)&&w[2][1]<=Math.ceil((d.points[w[1]][2]-d.points[w[0]][2])/500000)+3));
  for(const [n,side] of w.slice(3).entries()){
   check(tuple(side,4));
   const [status,counts,energy,moves]=side;
   check(['contradiction','conditional_unique','unresolved'].includes(status)&&Array.isArray(counts)&&counts.length<=61);
   check((status==='contradiction')===!counts.length&&(status!=='conditional_unique'||counts.length===1));
   check(counts.every((x,i)=>w[2]&&int(x,w[2][1],i?counts[i-1]+1:0))&&(energy===null||pair(energy,100)));
   check(Array.isArray(moves)&&moves.length<=24&&!!moves.length===!!counts.length);
   for(const m of moves)check(tuple(m,4)&&typeof m[0]==='string'&&/^[A-Z0-9_]{1,60}$/.test(m[0])&&int(m[1],5,1)&&int(m[2],100)&&(m[3]===null||pair(m[3],5000)));
   check(new Set(moves.map(m=>m[0])).size===moves.length);
   if(status==='conditional_unique')check(moves.every(m=>counts[0]<=Math.ceil(w[2][1]/m[1])));
   const hits=d.events.filter(([i,who,k])=>w[0]<i&&i<=w[1]&&who===(n?'opponent':'self')&&k==='fast_hit');
   if(counts.length)check(hits.length<=counts[counts.length-1]);
  }
 }
 if(Object.hasOwn(d,'reconstruction'))validateVideoReconstruction(d,{check,int,pair,tuple});
 if(Object.hasOwn(d,'stream'))videoValidateStream(d,{check,int});
 if(Object.hasOwn(d,'team'))validateVideoTeam(d,{check,int,tuple,hash});
 if(Object.hasOwn(d,'practice')){
  check(tuple(d.practice,5));
  const [i,own,foe,outcomes,version]=d.practice;
  const w=d.windows.find(r=>r[1]===i);
  check(w&&hash(version)&&d.points[i][3]&&d.points[i][4]);
  check(d.points.slice(w[0],i+1).every(p=>!['gap','excluded'].includes(p[7])));
  check(d.events.every(([j,a,k])=>j>i||(a!=='result'&&(j<w[0]||!['shield','switch'].includes(k)))));
  for(const [n,s] of [own,foe].entries()){
   const v=w[n+3],spent=d.events.filter(([j,a,k])=>j<=i&&a===(n?'opponent':'self')&&k==='shield').length;
   check(tuple(s,13)&&typeof s[0]==='string'&&/^[a-z0-9_-]{1,60}$/.test(s[0]));
   check(s.slice(1,4).every(m=>typeof m==='string'&&/^[A-Z0-9_]{1,60}$/.test(m))&&new Set(s.slice(1,4)).size===3);
   check(v[0]==='conditional_unique'&&v[3].length===1&&v[3][0][0]===s[1]&&v[2]);
   check(int(s[4],1500,10)&&int(s[12],1000,1)&&int(s[5],s[12],1)&&int(s[6],v[2][1],v[2][0])&&int(s[7],2-spent));
   check(s.slice(8,11).every(x=>int(x,15))&&int(s[11],102,2));
  }
  check(own[7]===1&&tuple(outcomes,2));
  for(const [j,r] of outcomes.entries()){
   check(tuple(r,3)&&['self_ko_win','opponent_ko_win','simultaneous_ko','timeout'].includes(r[0]));
   check(int(r[1],2000,1)&&(j?r[2]===null:int(r[2],r[1],1)));
  }
 }
}

function videoVoiceTimes(note){
 const time=us=>us===null?'不明':battleVideoVisual.seconds(us);
 return '発言の時刻 '+time(note.speech_start_us)+' 〜 '+time(note.speech_end_us);
}

function videoVoiceInput(value){
 const text=value.trim();
 if(!text)return null;
 if(!/^\d{1,5}(?:\.\d{1,6})?$/.test(text))throw Error();
 const [seconds,fraction='']=text.split('.');
 return Number(seconds)*1e6+Number(fraction.padEnd(6,'0'));
}

// Local preview. Only a deliberate save sends a compact note to this owner's registry.
function battleVideoReview({host,call,valid,caption,fail}){
 const section=node('section');section.id='tourVideoReview';section.hidden=true;
 section.style.cssText='min-width:0;overflow-wrap:anywhere;max-width:100%';
 const make=(tag,id,text)=>{const e=node(tag,text);e.id='tourVideo'+id;return e;};
 const open=make('button','Open','録画を振り返る'),body=make('div','Panel');
 const message=make('p','Message');message.setAttribute('role','status');
 const sceneControls=make('div','SceneControls'),sceneCopy=make('button','SceneCopy','場面リンクをコピー');
 const sceneRevoke=make('button','SceneRevoke','この場面のリンクを無効にする');
 const voiceOpen=make('button','VoiceOpen','この場面の所感を開く');
 const sceneText=make('textarea','SceneText'),sceneStatus=make('p','SceneStatus');
 sceneText.readOnly=true;sceneText.hidden=true;sceneText.rows=3;
 sceneText.setAttribute('aria-label','コピーする場面リンクと時刻');
 sceneText.style.cssText='width:100%;max-width:100%;box-sizing:border-box';
 sceneStatus.setAttribute('role','status');
 for(const button of [sceneCopy,sceneRevoke,voiceOpen]){
  button.type='button';button.style.cssText='max-width:100%;white-space:normal;min-height:44px';
 }
 sceneControls.hidden=true;
 sceneControls.append(node('p','本人のログインが必要です。有効期間は7日です。再生には同じ元動画を選んでください。'),
  sceneCopy,sceneRevoke,voiceOpen,sceneText,sceneStatus);
 const voicePanel=make('section','VoicePanel'),voiceHeading=make('h4','VoiceHeading','本人の所感');
 const voiceTargetTime=make('p','VoiceTargetTime'),voiceStatus=make('p','VoiceStatus');
 const voiceMediaHint=node('p','編集するには同じ元動画を照合してください。');
 const voiceStored=make('p','VoiceStored');voiceStored.hidden=true;
 voiceStored.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere';
 voicePanel.hidden=true;voicePanel.setAttribute('aria-labelledby',voiceHeading.id);
 voiceStatus.setAttribute('role','status');
 const voiceStart=make('input','VoiceStart'),voiceEnd=make('input','VoiceEnd');
 const voiceText=make('textarea','VoiceText'),voiceClipboard=make('textarea','VoiceClipboard');
 for(const input of [voiceStart,voiceEnd]){
  input.inputMode='decimal';input.maxLength=12;input.placeholder='不明なら空欄';
 }
 for(const area of [voiceText,voiceClipboard]){
  area.rows=3;area.style.cssText='width:100%;box-sizing:border-box';
 }
 voiceText.maxLength=300;voiceClipboard.readOnly=true;voiceClipboard.hidden=true;
 voiceClipboard.setAttribute('aria-label','コピーする時刻と確定した所感');
 const voiceLabel=(title,input)=>{const label=node('label',title);label.append(input);return label;};
 const voiceSave=make('button','VoiceSave','所感を保存'),voiceDelete=make('button','VoiceDelete','所感と訂正履歴を削除');
 const voiceReload=make('button','VoiceReload','保存した所感を確認'),voiceClose=make('button','VoiceClose','所感を閉じる');
 const voiceCopy=make('button','VoiceCopy','時刻と確定した所感をコピー');
 const voiceJump=make('button','VoiceJump','発言開始へ移動');
 for(const button of [voiceSave,voiceDelete,voiceReload,voiceClose,voiceCopy,voiceJump]){
  button.type='button';button.style.cssText='max-width:100%;white-space:normal;min-height:44px';
 }
 voicePanel.append(voiceHeading,voiceTargetTime,voiceMediaHint,voiceLabel('発言開始（元時刻の秒）',voiceStart),
  voiceLabel('発言終了（元時刻の秒）',voiceEnd),voiceLabel('聞き取った内容や本人の所感',voiceText),
  voiceSave,voiceDelete,voiceReload,voiceJump,voiceCopy,voiceClose,voiceStatus,voiceStored,voiceClipboard);
 let voiceTarget=null,voiceData=null,voiceBusy=false,voiceReadRequired=false;
 let rejectedVoiceDraft=null;
 const history=make('details','VoiceHistory'),historyStatus=make('p','VoiceHistoryStatus');
 const historyList=make('div','VoiceHistoryList');
 const historyRead=make('button','VoiceHistoryRead','履歴を読み直す');
 const historyPrevious=make('button','VoiceHistoryPrevious','前の履歴');
 const historyNext=make('button','VoiceHistoryNext','続きの履歴');
 for(const button of [historyRead,historyPrevious,historyNext]){
  button.type='button';button.style.cssText='max-width:100%;min-height:44px;white-space:normal';
 }
 historyPrevious.hidden=historyNext.hidden=true;
 historyStatus.setAttribute('role','status');
 history.append(node('summary','この試合の所感の履歴'),
  node('p','旧版と訂正前の本文も確認できます。場面ごとに本文と訂正履歴を削除できます。'),
  historyStatus,historyList,historyRead,historyPrevious,historyNext);
 let historyRequest=0,historyPage=0,historyOffsets=[0],historyBusy=false,historyDeletion=null;

 const title=make('h4','Game'),details=make('div','Details'),summary=make('p','Focus');
 const file=make('input','Import');file.type='file';file.accept='.json,application/json';file.style.maxWidth='100%';
 const label=node('label','解析ファイルを開く（JSON）');label.append(file);
 const timeline=make('select','Timeline'),topic=make('select','Topic'),save=make('button','Save','振り返りを保存');
 for(const el of [open,save])el.type='button';
 for(const el of [timeline,topic])el.style.cssText='width:100%;max-width:100%;min-width:0';
 for(const [v,t] of [['timing','試合中の判断を見直す'],['selection','6体からの選出を見直す'],['fast','通常技を1回使うと仮定'],['wait','同じ時間待つと仮定']])topic.append(new Option(t,v));
 const drill=make('button','Drill','この局面から1対1で再戦する（試算）');
 drill.type='button';drill.hidden=true;
 const timeLabel=node('label','映像の時系列'),topicLabel=node('label','相談・別の手を試す（端末内の試算）');
 timeLabel.append(timeline);topicLabel.append(topic);
 const advice=make('p','Advice'),evidence=make('details','Evidence'),source=make('p','Source');
 evidence.append(node('summary','元の時刻と計算条件'),source);
 const original=make('input','Original'),originalCancel=make('button','OriginalCancel','照合を中止');
 const local=make('video','Player'),playback=make('p','Playback');playback.setAttribute('role','status');
 const visualHost=make('div','Visual'),visualTime=make('p','VisualTime');
 const switches=make('details','SwitchHints');
 function showSwitchHints(){
  switches.replaceChildren();switches.hidden=true;
  if(!doc)return;
  const result=doc.events.find(([,side])=>side==='result');
  const finish=manual.find(([,side])=>side==='result');
  const candidates=videoSwitchCandidates(doc.points).filter(({index})=>
   (!result||index<result[0])&&(!finish||videoSourceUs(doc,index)<finish[0]));
  if(!candidates.length)return;
  switches.hidden=false;
  switches.append(node('summary','HP表示から見つけた交代候補（'+candidates.length+'件）'),
    node('p','HPが大きく増えた場面です。表示の切り替わりや読み取り違いもあるため、映像で確認してから目視注記を付けてください。'));
  for(const {index,side} of candidates){
   const k=side==='self'?3:4;
   const b=make('button','SwitchHint'+index,who[side]+' '+battleVideoVisual.seconds(videoSourceUs(doc,index))+
     '　HP '+val(doc.points[index-1][k])+' → '+val(doc.points[index][k])+' ／ PTS '+doc.points[index][1]);
   b.type='button';b.style.cssText='max-width:100%;min-height:44px;white-space:normal';
   b.onclick=()=>{
    if(busy||b.parentElement!==switches)return;
    jump(index);
    (local.hidden?visualHost:local).scrollIntoView({block:'center'});
   };
   switches.append(b);
  }
 }
 let visual=null,visualPosition=null,manual=[],savedTimes=new Set();
 // Only this selected tournament record owns these drafts. The saved rows
 // also survive replacing the playlist, without keeping a URL or video.
 const drafts=new Map(),viewDrafts=new Map();
 let viewer,loaded=false,reading=null;
 const position=()=>sourcePosition()??videoSourceUs(doc,timeline.selectedIndex);
 let savedReview=null;
 let sceneBusy=false,sceneContext=null;
 const endOfReview=d=>d.stream?.end_us??(d.clock[3]+d.points.at(-1)[2]+1);
 function interval(d){
  return JSON.stringify([d.asset,d.clock[3],d.stream?.offset_us,endOfReview(d)]);
 }
 function rowsFor(data){
  const key=interval(data);
  if(doc&&interval(doc)===key&&visual)return visual.snapshot();
  return drafts.get(key)??(savedReview&&interval(savedReview.review)===key?savedReview.visual:[])??[];
 }
 function resetVisual(){
  visual?.destroy();visual=null;
  manual=[];savedTimes.clear();
  clearVisualTime();
 }
 function clearVisualTime(){
  if(visualPosition!==null&&doc&&timeline.selectedIndex>=0)stream.mark(doc,timeline.selectedIndex);
  visualPosition=null;
  visualTime.textContent='';
 }
 function showVisualTime(fileUs){
  visualPosition=fileUs;
  stream.mark(doc,timeline.selectedIndex,fileUs);
  const t=fileUs+(doc.stream?.offset_us||0);
  visualTime.textContent=(doc.stream&&(doc.stream.offset_us||doc.schema!=='battle_video_review_v2')?'配信 ':'動画 ')+battleVideoVisual.seconds(t)+
    ' ／ 選択中の観測 '+seconds(videoSourceUs(doc,timeline.selectedIndex))+
    (videoURL?'':'。元動画を開くとこの位置に戻ります。');
 }
 function sourcePosition(){
  return visualPosition===null?null:visualPosition+(doc.stream?.offset_us||0);
 }
 function choosePosition(fileUs){
  const i=battleVideoVisual.nearest(doc.points.map(p=>doc.clock[3]+p[2]),fileUs);
  if(fileUs===visualPosition&&i===timeline.selectedIndex)return;
  timeline.selectedIndex=i;
  showVisualTime(fileUs);
  selectObservation(i);
 }
 function goVisual(sourceUs){
  choosePosition(sourceUs-(doc.stream?.offset_us||0));
  seek();
 }
 function mountVisual(rows){
  const startUs=doc.clock[3],observationsUs=doc.points.map(p=>startUs+p[2]);
  const originUs=doc.stream?.offset_us||0;
  visual=battleVideoVisual.mount(visualHost,{
   originUs,startUs,observationsUs,endUs:endOfReview(doc),
   rows,events:doc.events,
   position(){
    if(!videoURL)return visualPosition??observationsUs[timeline.selectedIndex];
    if(!local.readyState||local.seeking)return null;
    local.pause();
    return Math.round(local.currentTime*1e6);
   },
   seek:point=>goVisual(point.streamUs),
   change(next){
    manual=next;
    if(doc.stream)drafts.set(interval(doc),next);
    showSwitchHints();refresh();
    for(let i=0;i<doc.points.length;i++)timeline.options[i].textContent=pointLabel(i);
    paint();
    // A mark between observations keeps its own time. Scrubbing alone still
    // requires the normal choice of observation before a save.
    if(videoURL&&local.readyState&&!local.seeking&&local.paused){
     const here=Math.round(local.currentTime*1e6);
     if(next.some(([t])=>t===originUs+here)){
      goVisual(originUs+here);
     }
    }
    message.textContent='目視注記は未保存です。「振り返りを保存」でこの試合に残せます。練習や相談に使うのは保存済みの注記です。';
    alignPosition();
   }
  });
 }
 const align=make('div','Align'),difference=make('p','Difference');
 const nearest=make('button','UseNearest'),keep=make('button','UseTimeline');
 align.hidden=true;align.append(difference,nearest,keep);
 for(const button of [nearest,keep]){
  button.type='button';button.style.cssText='min-height:42px;white-space:normal;max-width:100%;margin:3px 0';
 }
 const originalLabel=node('label','元動画で確認（任意・端末内だけで再生）');
 original.type='file';original.accept='video/mp4';original.style.maxWidth='100%';originalLabel.append(original);
 originalCancel.type='button';originalCancel.hidden=true;originalCancel.style.minHeight='44px';
 originalCancel.onclick=()=>{
  forgetMedia();
  playback.textContent='元動画の照合を中止しました。元動画を選び直して再試行できます。';
 };
 local.controls=true;local.playsInline=true;local.muted=true;local.hidden=true;
 local.style.cssText='width:100%;max-height:46vh;background:#101721';
 let videoURL='',mediaEpoch=0,stopTimer;
 const mediaRoundingUs=1000;
 function forgetMedia(){
  clearTimeout(stopTimer);
  ++mediaEpoch;local.pause();local.removeAttribute('src');local.load();local.hidden=true;
  if(videoURL)URL.revokeObjectURL(videoURL);
  ribbon?.update({mediaReady:false});
  videoURL='';original.value='';original.disabled=false;originalCancel.hidden=true;playback.textContent='';
  align.hidden=true;save.disabled=busy;
  paintVoiceControls();
 }
 function seek(){
  if(!videoURL||!local.readyState||!doc)return;
  clearTimeout(stopTimer);
  local.pause();
  const target=visualPosition??(doc.clock[3]+doc.points[timeline.selectedIndex][2]);
  const mediaEnd=Math.round(local.duration*1e6);
  if(target>mediaEnd+mediaRoundingUs||(doc.stream&&doc.stream.end_us>mediaEnd+mediaRoundingUs)){
   forgetMedia();playback.textContent='この時刻は再生範囲外です。';return;
  }
  const bounded=Math.min(local.duration,target/1e6);
  if(Math.abs(local.currentTime-bounded)>.000001)local.currentTime=bounded;
  playback.textContent='元のファイルと照合済み。再生位置は目安です。';
  if(visualPosition!==null)showVisualTime(visualPosition);
  if(doc.stream)playback.textContent+=ribbon&&doc.schema==='battle_video_review_v2'?' 選択区間の終わりで停止します。':' 選択区間の終わりで停止し、区間の先頭に戻ります。';
  alignPosition();
 }
 // R01 saves the stopped source time and the nearest existing observation
 // separately. The older viewer still offers explicit observation alignment.
 function alignPosition(follow=false){
  align.hidden=true;save.disabled=busy;
  if(!videoURL||!doc||!local.readyState||timeline.selectedIndex<0)return true;
  const at=timeline.selectedIndex;
  if(ribbon&&doc.schema==='battle_video_review_v2'){
   if(local.seeking){save.disabled=true;return false;}
   if(local.paused){
    const here=Math.max(doc.clock[3],Math.min(endOfReview(doc)-1,Math.round(local.currentTime*1e6)));
    const requested=visualPosition??doc.clock[3]+doc.points[at][2];
    // Keep an explicit position through a rounded media endpoint or a
    // completed seek to the same microsecond.
    const atEnd=here>=Math.round(local.duration*1e6)-1;
    if(Math.abs(here-requested)>(atEnd?mediaRoundingUs:1))choosePosition(here);
    return true;
   }
   save.disabled=true;align.hidden=false;nearest.hidden=keep.hidden=true;
   difference.textContent='保存する場面で一時停止してください。';
   return false;
  }
  if(visualPosition!==null){
   if(local.paused&&Math.abs(Math.round(local.currentTime*1e6)-visualPosition)<=1)return true;
   clearVisualTime();
  }
  const clip=Math.round(1e6*local.currentTime)-doc.clock[3];
  const delta=i=>Math.abs(doc.points[i][2]-clip);
  if(local.paused&&!local.seeking&&delta(at)<=1)return true;
  save.disabled=true;
  if(local.seeking)return false;
  align.hidden=false;nearest.hidden=keep.hidden=!local.paused;
  if(!local.paused){
   difference.textContent='保存する場面で一時停止してください。';return false;
  }
  let best=at;
  for(let i=0;i<doc.points.length;i++)if(delta(i)<delta(best))best=i;
  if(follow&&!busy&&delta(best)<=1){
   jump(best);return false;
  }
  difference.textContent='再生位置 '+seconds(videoSourceUs(doc,at)-doc.points[at][2]+clip)+
   '。保存する観測時刻を選んでください。';
  nearest.textContent=seconds(videoSourceUs(doc,best))+' の観測へ移動';
  keep.textContent='選択中の '+seconds(videoSourceUs(doc,at))+' に戻る';
  nearest.hidden=best===at;
  nearest.onclick=()=>{if(!busy)jump(best);};
  keep.onclick=()=>{if(!busy)seek();};
  return false;
 }
 // Local playback uses file time. The broadcast offset belongs only to
 // the displayed link, never to the player's seek position.
 function keepInMatch(){
  clearTimeout(stopTimer);
  if(!doc?.stream||!videoURL||!local.readyState)return;
  const first=doc.clock[3]/1e6,limit=doc.stream.end_us/1e6;
  const here=local.currentTime;
  if(here<first-0.000001||here>=limit){
   local.pause();local.currentTime=ribbon&&doc.schema==='battle_video_review_v2'&&here>=limit?Math.max(first,limit-.000001):first;return;
  }
  if(!local.paused&&!local.seeking&&local.playbackRate>0){
   stopTimer=setTimeout(keepInMatch,Math.max(10,1000*(limit-here)/local.playbackRate));
  }
 }
 local.ontimeupdate=local.onratechange=keepInMatch;
 local.onseeking=local.onplaying=()=>{keepInMatch();alignPosition();};
 local.onseeked=local.onpause=()=>{keepInMatch();alignPosition(true);};
 local.onloadedmetadata=()=>{seek();ribbon?.update({mediaReady:!!videoURL});paintVoiceControls();};
 local.onerror=()=>{
  if(!videoURL)return;
  forgetMedia();
  if(visualPosition!==null)showVisualTime(visualPosition);
  playback.textContent='この形式を再生できません。時系列を選んで目視注記を付けられます。';
 };
 original.onchange=async()=>{
  const selected=original.files?.[0];if(!selected||!doc)return;
  forgetMedia();const id=mediaEpoch,token=doc.asset;
  if(selected.size>videoRangeBytes){playback.textContent='この端末で照合できる動画は2 GiBまでです。';return;}
  original.disabled=true;originalCancel.hidden=false;
  playback.textContent=videoMatchProgress(0);
  try{
   const asset=await matchingStreamAsset(selected,token,()=>id===mediaEpoch,pct=>{
    if(id===mediaEpoch)playback.textContent=videoMatchProgress(pct);
   });
   if(id!==mediaEpoch)return;
   if(!asset){playback.textContent='解析した動画とは異なります。';return;}
   videoURL=URL.createObjectURL(selected);local.src=videoURL;local.hidden=false;
  }catch(e){
   if(id===mediaEpoch)playback.textContent=videoMatchMessage(e)||'端末で元動画を照合できません。元動画を選び直してください。';
  }finally{
   if(id===mediaEpoch){original.disabled=false;originalCancel.hidden=true;}
  }
 };
 details.append(timeLabel,summary,switches,originalLabel,originalCancel,playback,local,visualTime,visualHost,align,drill,topicLabel,advice,evidence,save,sceneControls,voicePanel);
 const stream=videoStreamPanel({make,valid:()=>!!record&&valid(),recordRef:()=>record?.ref,knownAsset:()=>savedReview?.review.asset,release:asset=>{
  drafts.clear();
  if(!doc?.stream||doc.asset!==asset)return;
  forgetMedia();
  if(!preview){stream.mark(doc,timeline.selectedIndex,visualPosition);return;}
  ++epoch;resetVisual();doc=null;ribbon?.update({doc:null,rows:null});showSwitchHints();details.hidden=true;timeline.replaceChildren();
  summary.textContent=source.textContent=advice.textContent=stream.selected.textContent='';
  teamPanel.show(null,-1,false);
  consult.show(null,-1,false);
  message.textContent='未保存の区間を閉じました。保存済みの内容は録画を開き直して確認できます。';
 },accept:acceptReview});
 async function acceptReview(data,media,active,onReady){
  if(!record||!valid()||!active())return false;
  const ref=record.ref;
  body.hidden=false;
  if(!loaded)await readReview();
  if(!loaded||busy||record?.ref!==ref||!valid()||!active())return false;
  const token=epoch;
  validateLocalBattleReview(data);
  const savedAsset=savedReview?.review.asset;
  if(media&&savedAsset&&data.asset!==savedAsset){
   const asset=await matchingStreamAsset(media,savedAsset,()=>token===epoch&&active());
   if(token!==epoch||busy||record?.ref!==ref||!valid()||!active())return false;
   if(!asset){
    message.textContent='保存した試合の録画と異なります。試合と元動画を確認してください。';
    return false;
   }
   data={...data,asset};
  }
  onReady?.(data);
  ++epoch;
  show({review:data,focus:data.windows[0]?.[1]??0,topic:'timing'});
  if(media){
   forgetMedia();videoURL=URL.createObjectURL(media);local.src=videoURL;local.hidden=false;
  }
  message.textContent='未保存です。選んだ試合と元の時刻を確認してください。';
  if(ribbon)details.scrollIntoView({block:'start'});
  return true;
 }
 summary.after(stream.selected,stream.current);
 body.append(title,node('p','手元の解析ファイルか配信の区間を選びます。動画・音声・配信URLは送信しません。技や編成は仮定です。','note'),
   stream.box,label,message,history,details);
 const importer=typeof localBattleVideo==='function'?localBattleVideo({host,make,valid,accept:acceptReview,recordRef:()=>record?.ref,knownAsset:()=>savedReview?.review.asset}):null;
 section.append(open,body);host.append(section);
 let record=null,epoch=0,version=null,doc=null,busy=false,preview=false;
 const jump=i=>{timeline.selectedIndex=i;timeline.onchange();};
 const hasSavedVisualNote=us=>savedTimes.has(us);
 const relatedRequest=async(op,args)=>{
  const token=epoch;
  // Practice remains available while an annotation is still being edited.
  if(!hasSavedVisualNote(args.visual_us))delete args.visual_us;
  try{
   const data=await call(op,{...args,ref:record.ref,version});
   return token===epoch&&valid()?data:null;
  }catch(e){
   if(token===epoch&&[401,403].includes(e.status))fail(e);
   throw e;
  }
 };
 const common={make,host:details,request:relatedRequest,go:jump,goVisual,hasSavedVisualNote};
 const teamPanel=videoTeamPanel({...common,onPlay:(...args)=>consult.use(...args)});
 const consult=videoConsultPanel({...common,rehearse:teamPanel.rehearse});
 let ribbon=null;
 if(typeof battleVideoTimeline!=='undefined'&&typeof battleReviewRows==='function'){
  const slot=make('div','R01');details.prepend(slot);
  ribbon=battleVideoTimeline.mount(slot,{media:local,onSeek:goVisual,
   onBack:()=>{local.pause();body.hidden=true;closeVoice();closeHistory();open.focus();},
   onEdit:({sourceUs,side,energy})=>{
    if(busy||viewer.edits.length>=512){message.textContent='修正履歴をこれ以上追加できません。';return false;}
    viewer.edits.push([sourceUs,side,energy]);refresh();paint();
    message.textContent='ゲージの修正は未保存です。影響する推定は再確認が必要です。';
    return true;
   },
   onBookmark:({sourceUs},add)=>{
    if(busy||(add&&viewer.marks.length>=256)){message.textContent='マークをこれ以上追加できません。';return false;}
    goVisual(sourceUs);
    viewer.marks=add?[...new Set([...viewer.marks,sourceUs])].sort((a,b)=>a-b):viewer.marks.filter(t=>t!==sourceUs);
    refresh();message.textContent='マークは未保存です。';return true;
   },
   onPractice:({sourceUs})=>{
    goVisual(sourceUs);
    if(viewer.edits.length)message.textContent='修正前の条件で試算します。';
    if(doc.team&&!preview){
     const inspect=details.querySelector('#tourVideoTeamInspect');inspect.click();inspect.scrollIntoView({block:'center'});
    }else if(doc.practice){drill.click();advice.scrollIntoView({block:'center'});}
    else return false;
    return true;
   }
  });
 }
 function refresh(){
  if(!ribbon||!doc)return;
  paintSceneControls();
  ribbon.update({doc,rows:battleReviewRows(doc,manual,viewer),sourceUs:position(),focusUs:videoSourceUs(doc,timeline.selectedIndex),
   status:doc.reconstruction?'計算条件に基づく復元結果です':doc.windows.length?'技の候補を確認できます':'映像の観測結果です。ターンは未確定です。',
   resetAtEnd:doc.schema==='battle_video_review_v1',mediaReady:!!videoURL,busy,marks:viewer.marks,canEdit:true,title:caption(record),
   canPractice:({sourceUs})=>!!((doc.team&&!preview&&videoSourceUs(doc,doc.team.start)<=sourceUs)||
     (doc.practice&&videoSourceUs(doc,doc.practice[0])===sourceUs))});
 }
 function sceneArgs(){
  if(!record||!doc||preview||!version||!valid())return null;
  const source_us=position();
  return viewer.marks.includes(source_us)&&savedReview?.viewer?.marks?.includes(source_us)?
   {ref:record.ref,version,source_us}:null;
 }
 function paintSceneControls(){
  const args=sceneArgs(),context=args&&JSON.stringify(args);
  if(context!==sceneContext){
   sceneContext=context;sceneText.hidden=true;sceneText.value=sceneStatus.textContent='';
  }
  sceneControls.hidden=!args;
  sceneCopy.disabled=sceneRevoke.disabled=sceneBusy||busy;
  voiceOpen.disabled=busy;
  paintVoiceControls();
 }
 function voiceCurrent(target){
  return !!target&&voiceTarget===target&&target.epoch===epoch&&valid()&&!body.hidden&&!preview&&
   record?.ref===target.args.ref&&version===target.args.version&&doc?.asset===target.args.asset&&
   viewer.marks.includes(target.args.source_us);
 }
 function closeVoice(){
  voiceTarget=voiceData=null;voiceBusy=voiceReadRequired=false;voicePanel.hidden=true;
  voiceStart.value=voiceEnd.value=voiceText.value=voiceStatus.textContent='';
  voiceStored.hidden=true;voiceStored.textContent='';
  voiceClipboard.value='';voiceClipboard.hidden=true;
 }
 function sameVoiceScene(a,b){
  return !!a&&!!b&&a.ref===b.ref&&a.version===b.version&&a.source_us===b.source_us;
 }
 function voiceRemovalPending(){
  return historyDeletion&&sameVoiceScene(voiceTarget?.args,historyDeletion)&&(voiceData?.revision??0)<=historyDeletion.previous;
 }
 function voiceMediaReady(){return !!videoURL&&!!local.readyState&&!local.error;}
 function paintVoiceControls(){
  if(!voiceTarget)return;
  if(!voiceCurrent(voiceTarget)){closeVoice();return;}
  const blocked=busy||voiceBusy,mediaReady=voiceMediaReady();
  const removing=voiceRemovalPending();
  const editable=!blocked&&!removing&&mediaReady&&voiceData&&!voiceReadRequired;
  for(const input of [voiceStart,voiceEnd,voiceText])input.readOnly=!editable;
  voiceMediaHint.hidden=mediaReady;
  voiceSave.disabled=!editable;
  voiceDelete.disabled=!editable||!voiceData.note;
  voiceJump.disabled=blocked||removing||!mediaReady||voiceReadRequired||voiceData?.note?.speech_start_us==null;
  voiceCopy.disabled=blocked||removing||voiceReadRequired||!voiceDraftIsConfirmed();
  voiceReload.disabled=blocked;
 }
 const inputTime=us=>us==null?'':String(us/1e6);
 function voiceDraftIsConfirmed(){
  const note=voiceData?.note;
  return !!note&&voiceText.value===note.text&&voiceStart.value===inputTime(note.speech_start_us)&&
   voiceEnd.value===inputTime(note.speech_end_us);
 }
 function fillVoice(note){
  voiceText.value=note?.text||'';
  voiceStart.value=inputTime(note?.speech_start_us);
  voiceEnd.value=inputTime(note?.speech_end_us);
 }
 for(const input of [voiceStart,voiceEnd,voiceText])input.oninput=paintVoiceControls;
 async function requestVoice(write=false,note=null){
  const target=voiceTarget;
  if(!voiceCurrent(target)||voiceBusy||busy||(write&&(voiceRemovalPending()||!voiceMediaReady()||!voiceData||voiceReadRequired)))return;
  const fromMedia=mediaEpoch;
  const draft=write&&note&&voiceData.draft_scope?
   {scope:voiceData.draft_scope,ref:target.args.ref,version:target.args.version,source_us:target.args.source_us,
    revision:voiceData.revision,text:voiceText.value,start:voiceStart.value,end:voiceEnd.value}:null;
  voiceBusy=true;voiceClipboard.hidden=true;voiceStored.hidden=true;
  voiceStatus.textContent=write?'所感を保存しています…':'所感を確認しています…';
  paintVoiceControls();
  try{
   const data=await call(write?'save-video-scene-note':'read-video-scene-note',
    write?{...target.args,previous:voiceData.revision,note}:target.args);
   if(!voiceCurrent(target))return;
   if(!Number.isSafeInteger(data.revision)||!Object.hasOwn(data,'note'))throw Error();
   if(!write&&(!/^[0-9a-f]{64}$/.test(data.draft_scope)||!Number.isSafeInteger(data.cleared_revision)||
      data.cleared_revision<0||data.cleared_revision>data.revision))throw Error();
   if(write&&fromMedia!==mediaEpoch){
    voiceReadRequired=true;
    voiceStatus.textContent='元動画が変わりました。保存した所感を確認してください。';
    return;
   }
   const retiredDraft=!write&&voiceData&&voiceData.revision<data.cleared_revision;
   const preserveDraft=!write&&!!voiceData&&!retiredDraft;
   const pending=!write&&sameVoiceScene(rejectedVoiceDraft,target.args)?rejectedVoiceDraft:null;
   const recover=pending&&pending.scope===data.draft_scope&&pending.revision>=data.cleared_revision?pending:null;
   if(pending)rejectedVoiceDraft=null;
   if(retiredDraft||write&&!note)voiceClipboard.value='';
   voiceData={...data,draft_scope:data.draft_scope??voiceData?.draft_scope};voiceReadRequired=false;
   if(recover){
    voiceText.value=recover.text;voiceStart.value=recover.start;voiceEnd.value=recover.end;
   }else if(!preserveDraft)fillVoice(data.note);
   const showStored=preserveDraft||!!recover;
   voiceStored.hidden=!showStored;
   voiceStored.textContent=!showStored?'':data.note?
    '現在保存されている所感\n'+videoVoiceTimes(data.note)+'\n'+data.note.text:'現在保存されている所感はありません。';
   voiceStatus.textContent=write?(note?'所感を保存しました。':'所感を削除しました。'):
    recover?'未保存の入力を戻しました。元動画を照合し、内容を確認してから保存してください。':
    preserveDraft?'保存された版を確認しました。入力は残しています。':
    data.note?'保存した所感を表示しています。':'発言の時刻が不明でも所感を手入力できます。';
   if(write)closeHistory();
  }catch(e){
   if(!voiceCurrent(target))return;
   if([401,403].includes(e.status)){
    if(draft&&fromMedia===mediaEpoch)rejectedVoiceDraft=draft;
    fail(e,!!rejectedVoiceDraft);return;
   }
   if(e.status===404&&sameVoiceScene(rejectedVoiceDraft,target.args))rejectedVoiceDraft=null;
   if([404,409].includes(e.status)||write&&(!e.status||e.status>=500))voiceReadRequired=true;
   voiceStatus.textContent=e.status===400?'本文と発言時刻を確認してください。':
    e.status===409?'別の画面で所感が更新されました。入力を残しました。保存した所感を確認してください。':
    e.status===404?'録画の版か場面が変わりました。保存済みの場面を開き直してください。':
    e.status===429?'操作が集中しています。入力を残しました。少し待ってから試してください。':
    '入力を残しました。保存した所感を確認してから試してください。';
  }finally{if(voiceTarget===target){voiceBusy=false;paintVoiceControls();}}
 }
 function applyHistoryDeletion(entry,data){
  if(!Number.isSafeInteger(data.revision)||data.revision<=entry.previous||data.note!==null)throw Error();
  const scene={ref:entry.saved_ref,version:entry.version,source_us:entry.source_us};
  if(sameVoiceScene(rejectedVoiceDraft,scene)&&rejectedVoiceDraft.revision<data.revision)rejectedVoiceDraft=null;
  const target=voiceTarget;
  if(!voiceCurrent(target)||!sameVoiceScene(target.args,scene)||voiceData?.revision>=data.revision)return;
  // Give the open editor a new request identity so an older save or read cannot paint over the deletion.
  voiceTarget={...target};voiceBusy=false;
  voiceData=voiceData?{...data,draft_scope:voiceData.draft_scope}:null;
  voiceReadRequired=!voiceData;fillVoice(null);
  voiceStored.hidden=true;voiceStored.textContent='';
  voiceClipboard.value='';voiceClipboard.hidden=true;
  voiceStatus.textContent='所感と訂正履歴を削除しました。';
  paintVoiceControls();
 }
 function closeHistory(){
  history.open=false;historyRequest++;historyBusy=false;historyPage=0;historyOffsets=[0];
  historyStatus.textContent='';historyList.replaceChildren();
  historyRead.disabled=false;historyPrevious.hidden=historyNext.hidden=true;
 }
 async function loadHistory(page=0,entry=null){
  if(!record||!valid()||body.hidden||!history.open||busy||voiceBusy||historyBusy||entry&&historyDeletion)return;
  const ref=record.ref,ticket=++historyRequest;
  const current=()=>ticket===historyRequest&&history.open&&!body.hidden&&valid()&&record?.ref===ref;
  historyBusy=true;historyRead.disabled=true;historyPrevious.hidden=historyNext.hidden=true;
  historyList.replaceChildren();
  historyStatus.textContent=entry?'所感と訂正履歴を削除しています…':'所感の履歴を読み込んでいます…';
  try{
   if(entry){
    const {saved_ref,version,source_us,previous}=entry;
    historyDeletion={ref:saved_ref,version,source_us,previous};
    paintVoiceControls();
    try{
     const deleted=await call('delete-video-scene-note-history',{ref,saved_ref,version,source_us,previous});
     // The deletion can complete after the history section closes. Its matching editor still needs the receipt.
     applyHistoryDeletion(entry,deleted);
    }finally{
     historyDeletion=null;paintVoiceControls();
    }
    if(!current())return;
    historyOffsets=[0];
   }
   const data=await call('list-video-scene-note-history',{ref,offset:historyOffsets[page]});
   if(!current())return;
   historyPage=page;historyOffsets.length=page+1;
   if(data.next_offset!==null)historyOffsets.push(data.next_offset);
   for(const item of data.entries){
    const latest=item.previous===item.revision;
    const row=node('article');
    const scene=battleVideoVisual.seconds(item.source_us);
    const generation=item.current_review?'現行の録画版':'旧版 '+item.version.slice(0,8);
    const title=node('h5',scene+' ｜ '+generation+' ｜ '+(latest?'最新の所感':'訂正前の所感'));
    const edited=item.edited_at_ms===null?'不明':new Date(item.edited_at_ms).toLocaleString();
    const note=node('p',item.note.text);note.style.whiteSpace='pre-wrap';
    row.append(title,node('p','所感の更新 '+item.revision+' ｜ 記録・訂正日時 '+edited),
     node('p',videoVoiceTimes(item.note)),note);
    if(latest){
     const remove=node('button','この場面の所感と訂正履歴を削除');remove.type='button';
     remove.style.cssText='max-width:100%;min-height:44px;white-space:normal';
     remove.onclick=()=>{
      if(current()&&!historyBusy&&!historyDeletion&&confirm(scene+'の所感と訂正履歴を削除しますか？'))void loadHistory(0,item);
     };
     row.append(remove);
    }
    historyList.append(row);
   }
   historyPrevious.hidden=page===0;historyNext.hidden=data.next_offset===null;
   historyStatus.textContent=entry?'所感と訂正履歴を削除しました。':data.entries.length?'':'表示できる所感はありません。';
  }catch(e){
   if(!current())return;
   if([401,403].includes(e.status)){fail(e);return;}
   historyStatus.textContent=e.status===409?'試合または所感が更新されました。一覧を読み直してください。':
    '履歴を確認できませんでした。読み直して確認してください。';
  }finally{
   if(current()){historyBusy=false;historyRead.disabled=false;}
  }
 }
 history.ontoggle=()=>{
  if(history.open)void loadHistory();
  else closeHistory();
 };
 historyRead.onclick=()=>{historyOffsets=[0];void loadHistory();};
 historyPrevious.onclick=()=>void loadHistory(historyPage-1);
 historyNext.onclick=()=>void loadHistory(historyPage+1);
 voiceOpen.onclick=()=>{
  const args=sceneArgs();
  if(!args||busy||!savedReview||interval(doc)!==interval(savedReview.review))return;
  if(voiceTarget&&voiceCurrent(voiceTarget)&&voiceTarget.args.source_us===args.source_us){
   voicePanel.scrollIntoView({block:'nearest'});return;
  }
  closeVoice();
  voiceTarget={args:{...args,asset:doc.asset},epoch};
  voicePanel.hidden=false;
  voiceTargetTime.textContent='対象場面 '+battleVideoVisual.seconds(args.source_us)+
   (doc.stream?.offset_us?'（元配信）':'（元動画）');
  voicePanel.scrollIntoView({block:'nearest'});
  void requestVoice();
 };
 voiceSave.onclick=()=>{
  if(voiceSave.disabled||!voiceCurrent(voiceTarget))return;
  const text=voiceText.value.trim();
  if(!text){voiceStatus.textContent='所感を入力してください。';return;}
  let start,end;
  try{start=videoVoiceInput(voiceStart.value);end=videoVoiceInput(voiceEnd.value);}
  catch{voiceStatus.textContent='発言の時刻は秒で入力してください。例 2.210';return;}
  const offset=doc.stream?.offset_us||0,min=doc.clock[3]+offset,max=endOfReview(doc)+offset;
  if((start!==null&&(start<min||start>=max))||(end!==null&&(end<min||end>max))||(start!==null&&end!==null&&end<=start)){
   voiceStatus.textContent='発言時刻は保存済み区間内に入力してください。終了は開始より後です。';return;
  }
  void requestVoice(true,{speech_start_us:start,speech_end_us:end,text});
 };
 voiceDelete.onclick=()=>void requestVoice(true,null);
 voiceReload.onclick=()=>void requestVoice();
 voiceClose.onclick=closeVoice;
 voiceJump.onclick=()=>{
  if(!voiceJump.disabled&&voiceCurrent(voiceTarget))goVisual(voiceData.note.speech_start_us);
 };
 voiceCopy.onclick=async()=>{
  const target=voiceTarget,note=voiceData?.note;
  if(!voiceCurrent(target)||voiceCopy.disabled)return;
  const text='本人の所感\n'+voiceTargetTime.textContent+'\n'+videoVoiceTimes(note)+'\n'+note.text;
  try{
   await navigator.clipboard.writeText(text);
   if(voiceCurrent(target))voiceStatus.textContent='時刻と確定した所感をコピーしました。';
  }catch{
   if(!voiceCurrent(target))return;
   voiceClipboard.value=text;voiceClipboard.hidden=false;voiceClipboard.focus();voiceClipboard.select();
   voiceStatus.textContent='表示された時刻と所感をコピーしてください。';
  }
 };
 async function changeScene(revoke){
  const args=sceneArgs();
  if(!args||sceneBusy||busy)return;
  const context=sceneContext,token=epoch;
  const current=()=>token===epoch&&context===sceneContext&&valid();
  sceneBusy=true;sceneText.hidden=true;sceneText.value='';
  sceneStatus.textContent=revoke?'リンクを無効にしています…':'場面を確認しています…';
  paintSceneControls();
  try{
   const data=await call(revoke?'revoke-video-scene':'issue-video-scene',args);
   if(!current())return;
   if(revoke){
    if(data.status!=='revoked')throw Error();
    sceneStatus.textContent='この場面のリンクを無効にしました。';
   }else{
    if(!/^[0-9a-f]{32}$/.test(data.id)||!Number.isSafeInteger(data.expires))throw Error();
    const url=new URL('/app/party',location.origin);
    url.hash='scene='+data.id;
    const text=(doc.stream?.offset_us?'元配信 ':'元動画 ')+battleVideoVisual.seconds(args.source_us)+'\n'+url.href;
    try{
     await navigator.clipboard.writeText(text);
     if(current())sceneStatus.textContent='時刻と場面リンクをコピーしました。期限 '+new Date(data.expires*1000).toLocaleString('ja-JP');
    }catch{
     if(!current())return;
     sceneText.value=text;sceneText.hidden=false;sceneText.focus();sceneText.select();
     sceneStatus.textContent='自動でコピーできませんでした。表示された時刻とリンクをコピーしてください。';
    }
   }
  }catch(e){
   if(current())sceneStatus.textContent=[401,403].includes(e.status)?
    '接続を確認して、保存した場面を開き直してください。':'リンクを確認できません。保存した場面を開き直してください。';
  }finally{sceneBusy=false;paintSceneControls();}
 }
 sceneCopy.onclick=()=>void changeScene(false);
 sceneRevoke.onclick=()=>void changeScene(true);
 const seconds=t=>(t/1000000).toFixed(3)+'秒';
 const names={fast_start:'通常技開始',fast_hit:'命中',fast_cancel:'取り消し',switch:'交代',shield:'盾',win:'勝ち',loss:'負け',draw:'引分',interrupt:'中断',unknown:'不明'};
 const who={self:'自分',opponent:'相手',result:'結果'};
 const val=x=>x==null?'不明':(x/10)+'%';
 const events=i=>doc.events.filter(e=>e[0]===i).map(e=>who[e[1]]+' '+names[e[2]]).join('・');
 const span=r=>!r?'不明':r[0]===r[1]?String(r[0]):r.join('〜');
 function hpDrop(i){
  const p=doc.points[i],b=doc.points[i-1];
  if(!b||b[3]==null||p[3]==null||[b,p].some(q=>['gap','excluded'].includes(q[7]))||
     p[2]-b[2]>2000000||doc.events.some(([j,who])=>who==='result'&&j<i))return null;
  if(doc.events.some(([j,who,k])=>j>=i-1&&j<=i&&who==='self'&&k==='switch'))return null;
  const from=videoSourceUs(doc,i-1),to=videoSourceUs(doc,i);
  if(manual.some(([t,who,k])=>who==='result'?t<to:who==='self'&&k==='switch'&&from<=t&&t<=to))return null;
  return (b[3]-p[3])/10;
 }
 function pointLabel(i){
  const mark=hpDrop(i)>=10?'HP低下 ':'';
  const info=events(i)||(doc.windows.some(w=>w[1]===i)?'計算区間の末尾':'');
  return seconds(doc.points[i][2])+'　'+mark+info;
 }
 function paint(){
  const i=timeline.selectedIndex,p=doc.points[i],stamp=seconds(videoSourceUs(doc,i));
  stream.mark(doc,i,visualPosition);
  const w=doc.windows.find(v=>v[1]===i)||doc.windows.find(v=>v[0]===i);
  const revised=w&&(doc.reconstruction?.spans.some(s=>s.a<w[1]&&s.b>w[0])||
   viewer.edits.some(([t])=>t>=videoSourceUs(doc,w[0])&&t<=videoSourceUs(doc,w[1])));
  const blocked=w&&(!w[2]||w.slice(3).some(r=>r[0]==='contradiction'));
  const uncertain=w&&(doc.points.slice(w[0],w[1]+1).some(x=>['gap','excluded'].includes(x[7]))||
   doc.events.some(([idx,who,kind])=>(who==='result'&&idx<=i)||(idx>=w[0]&&idx<=w[1]&&['switch','shield'].includes(kind))));
  const lines=['観測　自分HP '+val(p[3])+' ／ 相手HP '+val(p[4]),'ゲージの見た目　左 '+val(p[5])+' ／ 右 '+val(p[6])+'。相手の表示は不明。'];
  if(events(i))lines.push('映像の注記　'+events(i));
  if(p[7]!=='ok')lines.push({gap:'フレームの欠落あり',partial:'一部を読み取れません',excluded:'演出などの除外区間'}[p[7]]);
  if(revised)lines.push('復元結果と修正状況は上の時系列で確認してください。');
  else if(blocked)lines.push('矛盾あり。時刻・技・前提を見直してください。');
  else if(uncertain)lines.push('途中に欠落・交代・盾・終了の注記があります。候補の連続性は未確認です。');
  else if(w){
   lines.push('推定　'+seconds(doc.points[w[0]][2])+'〜'+seconds(doc.points[w[1]][2])+' ／ '+span(w[2])+'ターン');
   for(const [side,v] of [['自分',w[3]],['相手',w[4]]])
    lines.push(side+'の通常技命中候補 '+v[1].join('・')+'回、区間末エネルギー候補 '+span(v[2])+'（'+(v[0]==='conditional_unique'?'仮定下で1候補':'未確定')+'）');
  }else lines.push('推定　この時点に接続した計算区間はありません。');
  summary.style.whiteSpace='pre-line';summary.textContent=lines.join('\n');
  source.textContent=(doc.stream&&(doc.stream.offset_us||doc.schema!=='battle_video_review_v2')?'元配信 '+stamp+' ／ ファイル '+seconds(doc.clock[3]+p[2]):'元動画 '+stamp)+
   ' ／ クリップ '+seconds(p[2])+' ／ PTS '+p[1]+' × '+doc.clock[0]+'/'+doc.clock[1]+
   ' ／ '+(doc.method==='portrait'?'縦画面の輪郭検出':'校正した領域')+(doc.sampled?'（抜粋）':'')+
   (doc.engine?' ／ GM '+doc.engine[0].slice(0,12)+'・エンジン '+doc.engine[1].slice(0,12)+(doc.engine[2]?'（ファイル上で指定版と照合。再検証なし）':'（対戦当時の版は未照合）'):'');
  let note='';
  if(doc.practice&&doc.practice[0]===i&&['shield','hold'].includes(topic.value)){
   const [,own,foe,results,version]=doc.practice,choice=topic.value==='shield'?0:1;
   const start=s=>s[0]+'（HP '+(Math.round(1000*s[5]/s[12])/10)+'%、エネルギー '+s[6]+'、盾 '+s[7]+'枚）';
   const end=([r,t])=>t+'ターンで'+({self_ko_win:'自分の勝ち',opponent_ko_win:'相手の勝ち',simultaneous_ko:'同時ひんし',timeout:'時間切れ'})[r];
   note='ファイル記載の仮定付き1対1（この画面での再計算なし）。自分 '+start(own)+'、相手 '+start(foe)+'。双方行動可能、能力変化・交代なし。相手は盾があれば使い、技がたまれば攻撃。'+
    (choice?'自分は盾を使わず':'自分は'+results[0][2]+'ターン目の最初のゲージ技に盾を使い')+end(results[choice])+
    '。もう一方の手なら'+end(results[1-choice])+'。この条件だけの試算で、実戦の再現や敗因の断定はできません。';
   const setup=s=>s.slice(1,4).join('・')+' CP '+s[4]+' 個体値 '+s.slice(8,11).join('/')+' Lv '+s[11]/2;
   source.textContent+=' ／ 自分 '+setup(own)+' ／ 相手 '+setup(foe)+' ／ 試算版 '+version.slice(0,12)+'。技と個体値は仮定。';
  }else if(topic.value==='selection'){
   note='相手の選出は記録から'+new Set([record.lead,...record.picks].filter(x=>x!=null)).size+'枠を確認。初手と控えを分けて比較してください。映像の一場面だけでは選出が敗因とは判断できません。';
  }else if(topic.value==='timing'){
   const drop=hpDrop(i);
   note=drop>0?'前の観測から自分のHPが'+drop+'ポイント減少。直前の交代と盾の有無を確認してください。減少だけでは技や相手の意図は判定できません。':
    '前後の映像で行動の開始と命中を別々に確認してください。相手の意図は仮説です。';
  }else{
   const moves=!revised&&!blocked&&!uncertain&&w&&w.slice(3).every(v=>v[0]==='conditional_unique')&&
    i===w[1]&&p[7]!=='gap'&&p[7]!=='excluded'&&p[3]>0&&p[4]>0?w[3][3]:[];
   note=moves.length?'両者が行動可能、相手は待機、交代・能力変化なしと仮定。'+moves.map(([name,t,g,d])=>{
    const use=topic.value==='fast',range=w[3][2];
    return name+'の'+t+'ターン後、自分のエネルギー '+span(range?.map(e=>Math.min(100,e+(use?g:0))))+'、相手へのダメージ '+(use?span(d):'0')+'。';
   }).join(' '):'計算区間の末尾で双方のHPと通常技候補がある場面を選んでください。';
  }
  if(viewer.edits.length)note+=' 練習と相談の試算には手修正したゲージを反映していません。';
  advice.textContent=stamp+' ｜ '+note+' 実戦記録は変わりません。';
 }
 function show(state,persisted=null,restoreUs=null){
  preview=!persisted;
  // An explicitly emptied list must take precedence over the stored list.
  const marks=state.visual??(persisted?[]:rowsFor(state.review));
  if(doc?.asset!==state.review.asset)forgetMedia();
  resetVisual();
  doc=state.review;timeline.replaceChildren();
  const key=interval(doc);
  viewer=JSON.parse(JSON.stringify(state.viewer??(persisted?null:viewDrafts.get(key))??
   (!persisted&&savedReview&&interval(savedReview.review)===key?savedReview.viewer:null)??{marks:[],edits:[],position:null}));
  viewDrafts.set(key,viewer);
  if(restoreUs===null&&viewer.position!=null)restoreUs=viewer.position-(doc.stream?.offset_us||0);
  manual=marks;
  switches.open=false;showSwitchHints();
  if(persisted){
   savedReview=state;
   drafts.delete(interval(doc));
   savedTimes=new Set(manual.map(r=>r[0]));
  }
  for(let i=0;i<doc.points.length;i++)timeline.append(new Option(pointLabel(i),String(i)));
  drill.hidden=!doc.practice;
  timeline.selectedIndex=restoreUs===null?state.focus:
   battleVideoVisual.nearest(doc.points.map(p=>doc.clock[3]+p[2]),restoreUs);
  syncChoices();topic.value=state.topic;paint();details.hidden=false;
  mountVisual(marks);
  if(restoreUs!==null)showVisualTime(restoreUs);
  refresh();
  seek();
  teamPanel.show(doc,timeline.selectedIndex,!!persisted,persisted?.history||[],sourcePosition());
  consult.show(doc,timeline.selectedIndex,!!persisted,persisted?.consultations||[],sourcePosition());
 }
 function syncChoices(){
  const available=doc.practice?.[0]===timeline.selectedIndex;
  if(!available&&topic.options.length>4){
   if(topic.selectedIndex>=4)topic.selectedIndex=0;
   topic.options.length=4;
  }else if(available&&topic.options.length===4){
   topic.append(new Option('最初のゲージ技に盾を使う','shield'),new Option('盾を使わず最後まで戦う','hold'));
  }
 }
 drill.onclick=()=>{jump(doc.practice[0]);topic.value='shield';topic.onchange();};
 topic.onchange=()=>{syncChoices();paint();seek();message.textContent='未保存の変更があります。';};
 function selectObservation(i){
  timeline.selectedIndex=i;syncChoices();paint();
  ribbon?.update({sourceUs:position(),focusUs:videoSourceUs(doc,i)});
  teamPanel.change(i,sourcePosition());consult.use(i,null,null,false,sourcePosition());
  paintSceneControls();
 }
 timeline.onchange=()=>{
  clearVisualTime();selectObservation(timeline.selectedIndex);seek();
  message.textContent='未保存の変更があります。';
 };
 function lock(value){
  importer?.lock(value);ribbon?.update({busy:value});
  busy=value;stream.box.inert=align.inert=visualHost.inert=switches.inert=value;
  for(const el of [save,file,timeline,topic,drill])el.disabled=value;
  alignPosition();
  paintSceneControls();
 }
 async function sync(write){
  if(!record||busy||(write&&(!doc||!alignPosition())))return;
  closeVoice();closeHistory();
  const token=++epoch;lock(true);message.textContent=write?'保存中…':'読み込み中…';
  try{
   const args={ref:record.ref};
   if(write)Object.assign(args,{previous:version,review:doc,focus:timeline.selectedIndex,topic:topic.value,
                               visual:visual.snapshot()});
   if(write&&ribbon&&(doc.schema==='battle_video_review_v2'||savedReview?.review.schema==='battle_video_review_v2'||
      viewer.edits.length||viewer.marks.length||visualPosition!==null)){
    args.review={...doc,schema:'battle_video_review_v2'};
    args.viewer=structuredClone({...viewer,position:position()});
   }
   const data=await call(write?'save-video-review':'read-video-review',args);
   if(token!==epoch||!valid())return;
   if(data.errors?.length){message.textContent=data.errors[0].message;return;}
   loaded=true;version=data.version;
   if(rejectedVoiceDraft&&rejectedVoiceDraft.version!==version)rejectedVoiceDraft=null;
   if(!data.saved)savedReview=null;
   if(ribbon){
    record.video_saved=!!data.saved;
    const button=host.querySelector('[data-video-ref="'+CSS.escape(record.ref)+'"]');
    if(button)button.textContent=data.saved?'保存済みの録画分析を開く':'録画を分析する';
   }
   if(data.saved)show(data.saved,data,write?visualPosition:null);
   message.textContent=write?'振り返りを保存しました。':data.saved?'保存した振り返りを開きました。':'まだ振り返りはありません。';
  }catch(e){
   if(token!==epoch)return;
   if([401,403].includes(e.status))fail(e);
   else message.textContent=e.status===409?'記録が更新されました。選び直してください。':
     e.status===429?'操作が集中しています。少し待ってから再度お試しください。自動再送はしません。':
     '接続できません。開き直すか、再度保存してください。';
  }finally{if(token===epoch)lock(false);}
 }
 function readReview(){
  if(!reading&&!busy){
   const request=sync(false).finally(()=>{if(reading===request)reading=null;});
   reading=request;
  }
  return reading;
 }
 open.onclick=()=>{if(!body.hidden){local.pause();body.hidden=true;closeVoice();closeHistory();return;}body.hidden=false;if(!doc)readReview();};
 save.onclick=()=>sync(true);
 file.onchange=async()=>{
  const selected=file.files?.[0];file.value='';if(!selected||busy)return;
  const token=++epoch;
  try{
   // JSON exported with indented observation arrays is larger on disk.
   // The compact document and the save request keep their own limits.
   if(selected.size>2*1024*1024)throw Error();
   const data=JSON.parse(await selected.text());
   if(token!==epoch||!valid())return;
   validateLocalBattleReview(data);
   const old=doc,focus=timeline.selectedIndex,choice=topic.value,marks=visual?.snapshot();
   const nextRows=rowsFor(data);
   // reset releases an unsaved playlist preview, including its mounted editor.
   stream.reset();
   try{show({review:data,focus:data.windows[0]?.[1]??0,topic:'timing',visual:nextRows});}
   catch(e){doc=old;if(old)show({review:old,focus,topic:choice,visual:marks});throw e;}
   message.textContent='未保存です。試合と時刻を確認してください。';
  }catch{if(token===epoch)message.textContent='形式を確認してください。時刻・注記・技候補の矛盾や、区間の長さも確認してください。';}
 };
 const selectRecord=row=>{
  importer?.select(!!row);
  if(row?.ref===record?.ref){if(row){record=row;title.textContent=caption(row);}return;}
  closeVoice();closeHistory();
  if(row&&rejectedVoiceDraft?.ref!==row.ref)rejectedVoiceDraft=null;
  drafts.clear();viewDrafts.clear();loaded=false;reading=null;savedReview=null;
  ribbon?.update({doc:null,rows:null});
  epoch++;forgetMedia();resetVisual();record=row;doc=null;version=null;lock(false);
  showSwitchHints();
  teamPanel.show(null,-1,false);
  consult.show(null,-1,false);
  section.hidden=!row;body.hidden=details.hidden=true;timeline.replaceChildren();
  title.textContent=row?caption(row):'';message.textContent=summary.textContent=source.textContent=advice.textContent='';
  stream.reset();
 };
 selectRecord.reset=()=>importer?.reset();
 selectRecord.forgetVoiceDraft=()=>{rejectedVoiceDraft=null;};
 selectRecord.open=()=>{if(body.hidden)open.click();section.scrollIntoView({block:'start'});};
 return selectRecord;
}

// The link viewer does not select or modify the current tournament analysis.
function battleVideoSceneViewer(){
 const panel=node('section'),time=node('p'),observation=node('p'),status=node('p');
 const voice=node('p');voice.id='partyVideoSceneVoice';voice.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere';
 const voiceJump=node('button','発言開始へ移動');voiceJump.type='button';voiceJump.id='partyVideoSceneVoiceJump';
 voiceJump.style.minHeight='44px';
 const label=node('label','再生する元動画を選ぶ（端末内のみ）');
 const input=node('input'),player=node('video');
 panel.id='partyVideoScene';status.id='partyVideoSceneStatus';status.setAttribute('role','status');
 input.id='partyVideoSceneOriginal';input.type='file';input.accept='.mp4,video/mp4';input.style.maxWidth='100%';
 player.id='partyVideoScenePlayer';player.controls=player.muted=player.playsInline=true;
 player.style.cssText='width:100%;max-height:46vh';
 label.append(input);panel.append(time,observation,voice,voiceJump,label,status,player);
 let ticket=0,url='';
 function clearPlayer(){
  player.pause();player.hidden=true;voiceJump.hidden=true;player.removeAttribute('src');player.load();
  if(url)URL.revokeObjectURL(url);
  url='';
 }
 function reset(){
  ticket++;panel.hidden=true;voice.hidden=true;input.value='';input.disabled=false;
  time.textContent=observation.textContent=voice.textContent=status.textContent='';
  input.onchange=player.onloadedmetadata=player.onerror=voiceJump.onclick=null;
  clearPlayer();
 }
 function show(data,read,valid){
  reset();
  const unavailable='この場面のリンクは開けません。';
  const seconds=battleVideoVisual.seconds;
  const id=ticket,current=()=>id===ticket&&valid();
  panel.hidden=false;
  time.textContent=(data.broadcast?'元配信 ':'元動画 ')+seconds(data.source_us)+' ／ 保存した場面';
  const percent=value=>value===null?'不明':(value/10).toFixed(1)+'%';
  const paintNote=note=>{
   voice.hidden=!note;
   voice.textContent=note?'本人の所感\n'+videoVoiceTimes(note)+'\n'+note.text:'';
  };
  paintNote(data.voice_note);
  const [own,other]=data.observed;
  const quality={gap:'観測に間隔があります。',partial:'一部は不明です。',excluded:'対象外の観測です。'}[data.quality]||'';
  observation.textContent='近い観測 '+seconds(data.observation_us)+'　HP 自分 '+percent(own)+' ／ 相手 '+percent(other)+
   '。'+quality+'技・ターンは未確定です。';
  status.textContent='動画はこのリンクから取得できません。同じ元動画をこの端末で開いてください。';
  input.onchange=async()=>{
   const file=input.files?.[0];
   if(!file||!current())return;
   clearPlayer();input.value='';input.disabled=true;
   status.textContent=videoMatchProgress(0);
   try{
    const match=await matchingStreamAsset(file,data.asset,current,pct=>{
     if(current())status.textContent=videoMatchProgress(pct);
    });
    if(!current())return;
    if(!match){status.textContent='保存した場面の元動画と異なります。';return;}
    const confirmed=await read();
    if(!current())return;
    if(confirmed.asset!==data.asset||confirmed.file_us!==data.file_us)throw Error();
    paintNote(confirmed.voice_note);
    const speech=confirmed.voice_note?.speech_start_us;
    const speechFileUs=speech==null?null:speech-(data.source_us-data.file_us);
    player.onloadedmetadata=()=>{
     if(!current()||!url)return;
     if(!Number.isFinite(player.duration)||data.file_us/1e6>player.duration+.001){
      clearPlayer();status.textContent='その時刻を再生できません。';return;
     }
     player.currentTime=Math.min(player.duration,data.file_us/1e6);
     player.hidden=false;status.textContent='元動画と照合しました。保存した時刻から再生できます。';
     voiceJump.hidden=speechFileUs===null||speechFileUs<0||speechFileUs/1e6>player.duration;
     voiceJump.onclick=()=>{if(current()&&!voiceJump.hidden)player.currentTime=speechFileUs/1e6;};
    };
    player.onerror=()=>{
     if(current()&&url){clearPlayer();status.textContent='この端末では元動画を再生できません。';}
    };
    url=URL.createObjectURL(file);player.src=url;
   }catch(e){
    if(current())status.textContent=videoMatchMessage(e)||unavailable;
   }finally{if(current())input.disabled=false;}
  };
 }
 reset();
 return {panel,reset,show};
}
