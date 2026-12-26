// Import only the selected game into the existing review. Media, URL, file
// name, other segments and the typed viewing link stay in the browser.
function validateVideoPlaylist(value) {
  const check=ok=>{if(!ok)throw Error('playlist');};
  check(value&&['battle_video_playlist_v1','battle_video_playlist_us_v1'].includes(value.schema)&&
    Object.keys(value).sort().join()==='reviews,schema,segments'&&
    Array.isArray(value.segments)&&value.segments.length>0&&value.segments.length<=100&&
    Array.isArray(value.reviews)&&value.reviews.length<=100);
  const scale=value.schema==='battle_video_playlist_us_v1'?1:1000;
  let cursor=null,match=0,clock=null;
  for(const row of value.segments){
    check(Array.isArray(row)&&row.length===3);
    const [kind,a,b]=row;
    check(['match','non_battle','unknown'].includes(kind)&&Number.isInteger(a)&&
      Number.isInteger(b)&&a>=0&&a<b&&b*scale<=864e8&&(cursor===null||a===cursor));
    cursor=b;
    if(kind!=='match')continue;
    const doc=value.reviews[match++];
    validateLocalBattleReview(doc);
    check(doc.stream&&doc.stream.offset_us+doc.clock[3]===a*scale&&doc.stream.offset_us+doc.stream.end_us===b*scale);
    const timing=[doc.asset,...doc.clock.slice(0,3),doc.stream.offset_us,doc.stream.boundary].join();
    check(clock===null||clock===timing);
    clock=timing;
  }
  check(match===value.reviews.length);
  return value.segments.map(([kind,a,b])=>[kind,a*scale,b*scale]);
}

function videoStreamReview(measured,start,end,offset,boundary,v2=false) {
  const selected=measured.frames.filter(([t])=>t>=start&&t<end);
  if(!selected.length)throw Error('empty');
  const count=selected.length;
  if(count>4096)throw Error('too_long');
  const points=selected.map(([time,own,foe,gap,index,pts,left=null,right=null])=>{
    const quality=gap?'gap':[own,foe,left,right].includes(null)?'partial':'ok';
    return [index,pts,time-start,own,foe,left,right,quality];
  });
  const doc={schema:v2||count>260?'battle_video_review_v2':'battle_video_review_v1',asset:measured.asset,method:'portrait',sampled:true,
    points,clock:[1,measured.denom,0,start],events:[],windows:[],engine:null,
    stream:{schema:'battle_video_stream_position_v1',boundary,offset_us:offset,end_us:end}};
  validateLocalBattleReview(doc);
  return doc;
}

function videoStreamPanel({make,accept,valid,release,knownAsset,recordRef}) {
  const box=make('details','Stream'), status=make('p','StreamStatus'),list=make('div','StreamList');
  const url=make('input','Url'),second=make('input','StreamSecond'),link=make('a','StreamLink','この時刻を動画で開く');
  const file=make('input','StreamFile'),permission=make('input','StreamPermission');
  const offset=make('input','StreamOffset'),position=make('input','StreamPosition');
  const start=make('input','StreamFrom'),end=make('input','StreamTo');
  const selected=make('p','StreamSelected'),current=make('a','StreamCurrent','配信のこの場面を開く');
  const manual=make('details','StreamManual');
  const preview=make('video','StreamPreview');
  preview.controls=preview.muted=preview.playsInline=true;
  preview.hidden=true;preview.style.cssText='width:100%;max-height:46vh';
  const field=(name,el)=>{
    const label=node('label',name);
    label.style.cssText='display:block;margin:7px 0';
    el.style.cssText='display:block;max-width:100%;width:100%;min-width:0';
    label.append(el);return label;
  };
  const button=(id,title,fn)=>{
    const b=make('button','Stream'+id,title);b.type='button';b.onclick=fn;
    b.style.cssText='max-width:100%;white-space:normal;min-height:42px;margin:4px 0';return b;
  };
  const stamp=t=>{
    const sec=Math.floor(t/1e6),fraction=t%1e6;
    const two=v=>String(v).padStart(2,'0');
    return two(Math.floor(sec/3600))+':'+two(Math.floor(sec%3600/60))+':'+two(sec%60)+
      (fraction?'.'+String(fraction).padStart(6,'0').replace(/^(\d{3}\d*?)0+$/,'$1'):'');
  };
  for(const a of [link,current]){
    a.hidden=true;a.target='_blank';a.rel='noopener noreferrer';a.referrerPolicy='no-referrer';
  }
  url.type='url';url.autocomplete='off';url.placeholder='https://www.youtube.com/…';url.maxLength=2048;
  permission.type='checkbox';
  const approval=node('label');
  approval.append(permission,document.createTextNode(' この配信と手元のファイルを照合し、端末での解析許諾を確認しました'));
  file.type='file';file.accept='.mp4,video/mp4,.json,application/json';
  for(const el of [offset,second,position,start,end]){
    el.type='number';el.min='0';el.max='86400';el.step='0.001';
  }
  second.step='0.000001';
  second.value=offset.value='0';position.value='50';position.max='100';
  const settings=node('details');
  settings.append(node('summary','MP4が配信の途中から始まる場合・画面の位置'),
    field('ファイル先頭の配信時刻（秒）',offset),
    field('縦画面の横位置（左0・中央50・右100）',position),
    node('p','高さ全体を使う縦9対20の範囲を調べます。解析済みJSONはファイル内の時刻を使います。','note'));
  const inspect=button('Scan','端末内で試合を探す',()=>scan());
  const cancel=button('Cancel','解析を中止',()=>{
    const action=rangeMatching?'元動画の照合':'解析';
    if(rangePending){nonce++;pending=rangePending=false;drawLink();}
    else clear();
    rangeMatching=false;
    status.textContent=action+'を中止しました。';
  });
  const openRange=button('Range','この区間を振り返る',()=>manualRange());
  const capture=node('div');
  for(const [id,label,input] of [['SetStart','再生位置を開始にする',start],['SetEnd','再生位置を終了にする',end]]){
    capture.append(button(id,label,()=>{
      if(preview.readyState)input.value=(Math.floor(preview.currentTime*1000)/1000).toFixed(3);
    }));
  }
  manual.append(node('summary','手元のMP4で区間を指定'),preview,capture,field('ファイル内の開始秒',start),field('終了秒',end),openRange);
  status.setAttribute('role','status');
  box.append(node('summary','YouTube配信を振り返る'),field('配信のURL',url),field('見たい時刻（配信の秒数）',second),link,
    node('p','URLだけなら時刻リンクを使えます。動画の取得や外部への送信は行いません。','note'),
    approval,field('許諾済みMP4 または手元で作った playlist.json',file),settings,inspect,cancel,status,list,manual);
  let nonce=0,pending=false,measured=null,media=null,chosen=null,selectedUrl='',shift=0,shownUs=null;
  let previewUrl='',rangePending=false,rangeMatching=false;
  preview.onloadedmetadata=()=>{
    if(previewUrl&&Number.isFinite(preview.duration)&&!end.value)end.value=(Math.floor(Math.min(120,preview.duration)*1000)/1000).toFixed(3);
  };
  function closePreview(){
    if(previewUrl){
      preview.pause();preview.removeAttribute('src');preview.load();URL.revokeObjectURL(previewUrl);previewUrl='';
    }
    preview.hidden=capture.hidden=true;
  }
  function route(el,source,t){
    el.hidden=true;el.removeAttribute('href');
    if(!source||!Number.isFinite(t)||t<0||t>86400)return;
    el.href=source+'&t='+Math.floor(t)+'s';el.hidden=false;
  }
  function drawLink(){
    const source=videoStreamUrl(url.value);
    route(link,source,second.valueAsNumber);
    file.disabled=pending||!source||!permission.checked;
    inspect.disabled=file.disabled||!file.files?.[0];
    offset.disabled=position.disabled=pending;
    cancel.hidden=!pending;
    openRange.disabled=pending;
    inspect.textContent=file.files?.[0]?.size>videoAutoBytes&&!/\.json$/i.test(file.files[0].name)?
      '端末内で区間を選ぶ':'端末内で試合を探す';
    if(!pending&&!source)status.textContent=url.value?'YouTubeの配信URLを確認してください。':'URLを入力すると時刻リンクを作れます。';
    else if(!pending&&!permission.checked)status.textContent='許諾を確認できない場合は時刻リンクをご利用ください。';
    else if(!pending&&!file.files?.length)status.textContent='元のMP4か、解析した試合一覧を選んでください。';
  }
  function clear(){
    const activeAsset=chosen;
    nonce++;pending=rangePending=rangeMatching=false;measured=null;media=null;chosen=null;selectedUrl='';closePreview();
    list.replaceChildren();manual.hidden=true;manual.open=false;start.value=end.value='';
    status.textContent='';route(current,null,0);drawLink();
    if(activeAsset)release(activeAsset);
  }
  function reset(){
    shownUs=null;
    url.value=file.value='';permission.checked=false;second.value=offset.value='0';position.value='50';
    box.open=settings.open=false;selected.textContent='';clear();
  }
  url.oninput=()=>{permission.checked=false;file.value='';clear();};
  second.oninput=drawLink;
  permission.onchange=()=>{if(!permission.checked)file.value='';clear();};
  file.onchange=offset.oninput=position.oninput=clear;
  function mark(doc,index,fileUs=null){
    selected.textContent='';
    route(current,null,0);
    if(!doc?.stream||(!doc.stream.offset_us&&!url.value&&doc.schema==='battle_video_review_v2')){shownUs=null;return;}
    const s=doc.stream,t=fileUs===null?videoSourceUs(doc,index):s.offset_us+fileUs;
    // Restore the exact source time even before a URL is supplied. Repainting
    // the same scene must not overwrite a manually entered viewing position.
    if(t!==shownUs){
      shownUs=t;second.value=String(t/1e6);
      route(link,videoStreamUrl(url.value),t/1e6);
    }
    selected.textContent='元配信 '+stamp(t)+' ／ 試合内 '+stamp(t-s.offset_us-doc.clock[3])+
      '（'+(s.boundary==='auto'?'自動検出の候補':'手動区間')+'）。';
    if(chosen===doc.asset&&selectedUrl===videoStreamUrl(url.value))route(current,selectedUrl,t/1e6);
    else selected.textContent+='配信URLは保存していません。上の「YouTube配信を振り返る」にURLを入れると秒単位のリンクを作れます。';
  }
  async function open(doc,source){
    if(!valid()||pending||!permission.checked||!source||source!==videoStreamUrl(url.value))return;
    const ticket=nonce;
    const active=()=>ticket===nonce&&valid()&&permission.checked&&source===videoStreamUrl(url.value);
    try{
      if(!await accept(doc,media,active,data=>{
        chosen=data.asset;selectedUrl=source;shownUs=null;
      })||!active())return;
    }catch(e){
      if(active())status.textContent=videoMatchMessage(e)||'この区間を開けません。試合と元動画を確認してください。';
      return;
    }
    closePreview();
    status.textContent='選択した区間を開きました。試合と時刻を確認してから保存してください。';
    selected.scrollIntoView({block:'center'});
  }
  async function manualRange(){
    if(pending)return;
    const from=start.valueAsNumber,to=end.valueAsNumber;
    if(media?.size>videoAutoBytes){
      if(![start,end].every(el=>el.validity.valid&&Number.isFinite(el.valueAsNumber))){
        status.textContent='ファイル内の開始秒と終了秒を確認してください。';return;
      }
      const source=videoStreamUrl(url.value),ticket=++nonce,ref=recordRef();
      const active=()=>ticket===nonce&&valid()&&recordRef()===ref&&permission.checked&&source===videoStreamUrl(url.value);
      const a=Math.round(from*1e6),b=Math.round(to*1e6);
      if(shift+b>864e8){status.textContent='配信の時刻を確認してください。';return;}
      preview.pause();pending=rangePending=true;drawLink();
      cancel.textContent='解析を中止';
      status.textContent='選んだ区間を端末内で確認中…';
      try{
        const result=await measureLocalRange(media,a,b,position.valueAsNumber,active,(pct,phase)=>{
          if(!active())return;
          rangeMatching=phase==='match';
          cancel.textContent=rangeMatching?'照合を中止':'解析を中止';
          status.textContent=rangeMatching?videoMatchProgress(pct):'選んだ区間を解析中　'+pct+'%';
        },knownAsset?.());
        if(!active())return;
        const doc=videoStreamReview(result,a,b,shift,'manual',true);
        pending=rangePending=false;drawLink();
        await open(doc,source);
      }catch(e){if(active())status.textContent=videoRangeMessage(e);}
      finally{if(ticket===nonce){pending=rangePending=rangeMatching=false;drawLink();}}
      return;
    }
    if(!measured||!start.validity.valid||!end.validity.valid||!(from>=0&&from<to&&to*1e6<=measured.end)){
      status.textContent='ファイル内の開始秒と終了秒を確認してください。';return;
    }
    try{
      open(videoStreamReview(measured,Math.round(from*1e6),Math.round(to*1e6),shift,'manual'),videoStreamUrl(url.value));
    }catch{status.textContent='この範囲のフレームがありません。区間を広げてください。';}
  }
  async function scan(){
    const input=file.files?.[0],source=videoStreamUrl(url.value);
    if(!valid()||!input||!source||!permission.checked||pending)return;
    clear();const ticket=nonce;
    const active=()=>ticket===nonce&&valid()&&permission.checked&&source===videoStreamUrl(url.value);
    pending=true;drawLink();cancel.textContent='解析を中止';status.textContent='端末内で確認中…';
    try{
      let games=[],ranges=[];
      if(/\.json$/i.test(input.name)){
        if(input.size>3000000)throw Error('playlist');
        const data=JSON.parse(await input.text());
        if(!active())return;
        ranges=validateVideoPlaylist(data);
        games=data.reviews;
      }else{
        if(!offset.validity.valid||!Number.isFinite(offset.valueAsNumber)||!position.validity.valid)throw Error('layout');
        shift=Math.round(offset.valueAsNumber*1e6);
        if(input.size>videoAutoBytes){
          if(input.size>videoRangeBytes)throw Error('range_file');
          media=input;previewUrl=URL.createObjectURL(input);preview.src=previewUrl;
          preview.hidden=capture.hidden=manual.hidden=false;manual.open=true;start.value='0';
          status.textContent='録画を再生し、試合の開始・終了を選んでください。1回に5分まで解析できます。';
          return;
        }
        const data=await measureLocalStream(input,position.valueAsNumber,active,pct=>{
          if(active())status.textContent='MP4を端末内で解析中　'+pct+'%';
        },knownAsset?.());
        if(!active())return;
        if(shift+data.end>864e8)throw Error('layout');
        const result=detectVideoSegments(data.frames,0,data.end);
        for(const [kind,a,b] of result){
          ranges.push([kind,a+shift,b+shift]);
          if(kind==='match')games.push(videoStreamReview(data,a,b,shift,'auto'));
        }
        measured=data;media=input;manual.hidden=false;
      }
      let match=0;
      for(const [kind,a,b] of ranges){
        const text=stamp(a)+' 〜 '+stamp(b);
        if(kind==='match'){
          const game=games[match++];
          list.append(button('Game'+match,'第'+match+'試合候補　'+text,()=>open(game,source)));
        }else list.append(node('p',(kind==='non_battle'?'対戦外の候補':'判定不能')+'　'+text,'note'));
      }
      status.textContent=match?'試合候補 '+match+'件。元配信の時刻です。記録と同じ試合を1つ選んでください。':
        '試合を自動判定できません。時刻リンクか手動区間を使用してください。';
    }catch(e){
      if(!active())return;
      const messages={too_long:'試合ごとに区間を短くしてください。',range_file:'区間解析に使える録画は2 GiBまでです。',decoder:'端末がこのデコーダーに対応していません。',
        layout:'配信の時刻か画面位置を確認してください。',clock:'元の時刻を照合できません。',playlist:'試合一覧と各区間の形式を確認してください。'};
      status.textContent=(messages[e.message]||'このファイルを解析できません。')+' 時刻リンクか、手元のFFmpegで作った試合一覧を使えます。';
    }finally{if(ticket===nonce){pending=false;drawLink();}}
  }
  reset();
  function bookmark(note){
    // Never replace a pending local review, grant consent, or start a fetch.
    if(!note?.video_id||url.value||pending||!valid())return;
    const source=videoStreamUrl('https://www.youtube.com/watch?v='+note.video_id);
    if(!source)return;
    url.value=source;second.value=String(note.seconds);box.open=true;drawLink();
  }
  return {box,selected,current,mark,reset,bookmark};
}
