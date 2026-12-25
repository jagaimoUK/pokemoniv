// The imported setup is a set of hypotheses. Every branch is replayed by the
// owner-scoped server from a saved review, never from client-supplied results.
function validateVideoTeam(doc, {check,int,tuple,hash}) {
  const spec=doc.team;
  const exact=['engine','gm','reserves','schema','shields','start','steps','teams'];
  check(spec && Object.keys(spec).length===exact.length && exact.every(k=>Object.hasOwn(spec,k)));
  check(spec.schema==='battle_video_team_v1' && hash(spec.engine) && hash(spec.gm));
  check(tuple(spec.teams,2) && spec.teams.every(team=>tuple(team,3)));
  check(tuple(spec.shields,2) && spec.shields.every(v=>int(v,2)));
  check(Array.isArray(spec.reserves) && [0,3].includes(spec.reserves.length));
  for(const entries of [[...spec.teams[0],...spec.reserves],spec.teams[1]]) {
    for(const row of entries) {
      check(tuple(row,12) && typeof row[0]==='string' && /^[a-z][a-z0-9_]{0,55}$/.test(row[0]));
      check(row.slice(1,4).every(x=>typeof x==='string' && /^[A-Z0-9_]{1,60}$/.test(x)));
      check(new Set(row.slice(1,4)).size===3 && row.slice(4,7).every(v=>int(v,15)));
      check(int(row[7],100,2) && int(row[8],1500,10) && (row[9]===null||int(row[9],1000,1)));
      check(int(row[10],100) && tuple(row[11],2) && row[11].every(v=>int(v,4,-4)));
    }
    check(new Set(entries.map(r=>r[0])).size===entries.length);
  }
  check(spec.reserves.every(r=>r[9]===null && r[10]===0 && r[11].every(x=>x===0)));
  let last=spec.start;
  check(int(last,doc.points.length-1) && Array.isArray(spec.steps) && spec.steps.length>0);
  const action=x=>['wait','fast','charge_0','charge_1','switch_0','switch_1','switch_2','shield_yes','shield_no'].includes(x);
  for(const step of spec.steps) {
    check(tuple(step,3) && int(step[0],doc.points.length-1,last+1));
    last=step[0];
    for(const a of step.slice(1)) {
      check(a===null || action(a) || (Array.isArray(a) && a.length>0 && a.every(action) && new Set(a).size===a.length));
    }
  }
  for(const [i,side] of ['self','opponent'].entries())
    check(spec.shields[i]+doc.events.filter(([j,who,k])=>j<=spec.start&&who===side&&k==='shield').length<=2);
}

function videoTrialResult(code) {
  return ({self_ko_win:'自分の勝ち',opponent_ko_win:'相手の勝ち',simultaneous_ko:'同時ひんし',
    timeout:'時間切れ',unsupported:'計算対象外'})[code] || '途中';
}

function videoAction(action, state) {
  const active=state?.own[state.active];
  if(action.startsWith('switch_')) return '交代 → '+(state?.own[Number(action.at(-1))].species || (Number(action.at(-1))+1)+'枠目');
  if(action.startsWith('charge_')) return 'ゲージ技 '+(active?.charged[Number(action.at(-1))] || (Number(action.at(-1))+1));
  if(action==='fast') return '通常技'+(active?' '+active.fast:'');
  return ({wait:'待機',shield_yes:'盾を使う',shield_no:'盾を使わない'})[action] || '不明';
}

function videoTeamPanel({make,host,request,go,goVisual,onPlay,hasSavedVisualNote}) {
  const panel=make('div','Team');
  const status=make('p','TeamStatus');
  status.setAttribute('role','status');
  const select=make('select','TeamPoint'), options=make('div','TeamOptions');
  const board=make('div','TeamBoard'), history=make('div','TeamHistory');
  const actions=make('div','TeamActions');
  const label=node('label','元動画の局面');
  select.style.cssText='display:block;width:100%;min-width:0;max-width:100%';
  label.append(select);
  const button=(id,title,fn)=>{
    const e=make('button','Team'+id,title);
    e.type='button';
    e.style.cssText='max-width:100%;white-space:normal;overflow-wrap:anywhere;margin:2px 3px 4px 0;min-height:40px';
    e.onclick=fn;
    return e;
  };
  const anchorInfo=make('p','TeamAnchor');
  const inspect=button('Inspect','この局面を照合',()=>run(null,[],false,false));
  const hint=make('p','TeamHint','3対3の練習には、双方の編成と時刻を含む解析ファイルが必要です。時系列はこのまま確認できます。');
  hint.className='note';
  panel.style.cssText='margin-top:14px;padding:10px 0;border-top:1px solid #a3b9c8;overflow-wrap:anywhere';
  panel.append(node('h4','3対3で別の手を試す'),label,anchorInfo,inspect,status,options,board,actions,history);
  host.append(hint,panel);
  let epoch=0, review=null, focus=-1, entries=[], ready=false, pending=false, anchor=null;
  let observation=-1, source=null;
  const time=i=>(videoSourceUs(review,i)/1e6).toFixed(3)+'秒';
  function lock(busy) {
    pending=busy;
    for(const e of panel.querySelectorAll('button,select')) e.disabled=busy||!ready;
  }
  function clear() {
    epoch++;
    for(const el of [board,actions,options]) el.replaceChildren();
    status.textContent='';
    lock(false);
  }
  function change(i,sourceUs=null) {
    if(!review?.team) return;
    clear();
    observation=i;source=sourceUs;
    const indices=[review.team.start,...review.team.steps.map(s=>s[0])];
    const prior=indices.filter(n=>sourceUs===null?n<=i:videoSourceUs(review,n)<=sourceUs).at(-1);
    focus=prior??indices[0];
    anchor=prior===undefined?null:sourceUs;
    const label=hasSavedVisualNote(sourceUs)?'目視注記':'選択時刻';
    anchorInfo.textContent=sourceUs===null?'':anchor===null?
      label+'以前に練習できる局面がありません。練習の開始は'+time(focus)+'です。':
      label+' '+battleVideoVisual.seconds(anchor)+' ／ 試算の開始 '+time(focus)+'。この時刻までの最後の手順を照合します。';
    anchorInfo.hidden=sourceUs===null;
    select.value=String(focus);
    if(!ready) status.textContent='振り返りを保存すると、この試合の局面から練習できます。';
    else if(i!==focus&&sourceUs===null) status.textContent='近くの局面を表示中。選ぶと映像の時刻も移動します。';
    drawHistory();
  }
  select.onchange=()=>go(Number(select.value));
  function drawHistory() {
    history.replaceChildren();
    if(!entries.length) return;
    history.append(node('h5','保存した3対3の練習'));
    const rows=entries.filter(r=>r.focus===focus);
    const list=entries.length>6?rows:entries;
    if(entries.length>6)history.append(node('p','この局面の練習 '+rows.length+'件。別の局面は上の時刻から選べます。'));
    let i=0;
    for(const item of list) {
      const text=(item.visual_us==null?'':'注記 '+battleVideoVisual.seconds(item.visual_us)+' ／ 試算 ')+
        time(item.focus)+'　'+videoAction(item.actions[0],item.start)+' ／ '+
        item.turns+'ターン・'+videoTrialResult(item.outcome);
      const restore=()=>{
        if(item.visual_us!=null)goVisual(item.visual_us);
        else go(item.focus);
        run(item.candidate,item.actions,item.finish,false,item.id);
      };
      const row=button('History'+(++i),text,restore);
      row.title='前の条件で再計算';
      history.append(row);
    }
  }
  function summary(option) {
    const labels=['自分','相手'];
    const card=node('article');
    card.style.cssText='padding:8px 0;border-bottom:1px solid #a3b9c8';
    card.append(node('strong',option.turn+'ターン目・'+
      ({turn:'行動前',replace:'交代先の選択',shield:'盾の判断',done:'終了'})[option.phase]));
    if(option.first_cmp)card.append(node('p','同時発動時に'+(option.first_cmp==='self'?'自分':'相手')+'が先に発動したと仮定'));
    for(const [i,side] of option.sides.entries()) {
      const [species,hp,max,energy]=side.team[side.active];
      const line=labels[i]+'　'+species+'　HP '+(Math.round(1000*hp/max)/10)+'%、エネルギー '+energy+'、盾 '+side.shields+
        '枚、交代まで '+side.switch_ms/1000+'秒';
      card.append(node('p',line));
    }
    const more=node('details');
    more.append(node('summary','仮定した行動・控え・計算条件'));
    for(const [i,pair] of option.actions.entries()) {
      const [at,turn,,elapsed]=option.trace[i+1];
      more.append(node('p',time(at)+'（PTS '+review.points[at][1]+'）まで　自分 '+videoAction(pair[0])+' ／ 相手 '+videoAction(pair[1])+
        ' → '+turn+'ターン目、計算上 '+elapsed/1000+'秒'));
    }
    for(const [i,side] of option.sides.entries()) {
      for(const [slot,[name,hp,max,energy,delay,atk,def]] of side.team.entries()) {
        const row=review.team.teams[i][slot];
        more.append(node('p',labels[i]+' '+name+'　HP '+(Math.round(1000*hp/max)/10)+'%、エネルギー '+energy+
          '、待ち '+delay/1000+'秒、攻防 '+atk+'/'+def+'。'+row.slice(1,4).join('・')+
          '、個体値 '+row.slice(4,7).join('/')+'、Lv '+row[7]/2+'、CP '+row[8]));
      }
    }
    more.append(node('p','開始時は発動中の技・交代待ちなし、時計0秒と仮定。途中の局面は先頭から再計算します。'));
    more.append(node('p','元PTS '+review.points[focus][1]+'、GM '+review.team.gm.slice(0,12)+'、計算版 '+review.team.engine.slice(0,12)));
    card.append(more);
    return card;
  }
  function choices(list) {
    // Until a candidate is selected the consultation describes the observation.
    onPlay(observation,null,null,false,source);
    options.replaceChildren();
    board.replaceChildren();
    actions.replaceChildren();
    const visible=review.points[focus].slice(3,5);
    status.textContent=time(focus)+'　仮定に合う候補 '+list.length+'件。編成・数値・相手の行動は試算上の仮定です。'+
      (visible.includes(null)?'読み取れないHPは照合できません。':'双方のHPを±3ポイントで照合しました。')+
      '映像のゲージはエネルギーに換算していません。';
    for(const [i,opt] of list.entries()) {
      const card=summary(opt);
      if(opt.phase!=='done') card.append(button('Start'+i,'候補 '+(i+1)+' から再戦',()=>{
        // This view was just calculated for this owner's candidate. The
        // server still replays and validates every action, consult and save.
        play({state:opt.initial},opt.id,[],false);
        onPlay(focus,opt.id,null,false,anchor);
      }));
      options.append(card);
    }
  }
  function play(data,candidate,path,finish) {
    options.replaceChildren();
    board.replaceChildren();
    actions.replaceChildren();
    const state=data.state;
    status.textContent=(data.saved_id?'練習を保存しました。':'')+time(focus)+'からの試算。相手は公開情報で判断するCPUです。';
    if(path.length) {
      board.append(node('p','自分の手　'+path.map(a=>videoAction(a)).join(' → ')));
      const step=data.steps.at(-1);
      for(const [turn,who,kind,name,shielded] of step.events) {
        if(!['charged','fast','switch','faint'].includes(kind)) continue;
        board.append(node('p',turn+'ターン目　'+(who==='self'?'自分':'相手')+' '+
          ({switch:'交代',faint:'ひんし',fast:'通常技命中',charged:'ゲージ技'})[kind]+' '+name+(shielded?'（盾）':'')));
      }
    }
    if(data.outcome) {
      board.append(node('strong','試算結果　'+videoTrialResult(data.outcome)+' ／ 合計'+data.turns+'ターン'));
    } else if(state) {
      const own=state.own[state.active];
      board.append(node('strong',state.turn+'ターン目　'+({turn:'次の行動',shield:'盾の判断',replace:'交代先'})[state.phase]));
      board.append(node('p','自分 '+own.species+'　HP '+(Math.round(1000*own.hp/own.max_hp)/10)+'%、エネルギー '+own.energy+
        '、盾 '+state.shields+'枚、交代まで '+state.switch_ms/1000+'秒'));
      board.append(node('p','相手 '+state.opponent+'　HP 約'+state.opponent_hp_bucket*5+'%、盾 '+state.opponent_shields+'枚'));
      for(const q of state.queued) board.append(node('p',(q.actor==='self'?'自分':'相手')+'の通常技が進行中　残り'+q.left+'ターン'));
      for(const a of state.legal) {
        actions.append(button('Move'+a,videoAction(a,state),()=>run(candidate,[...path,a],false,false)));
      }
      if(path.length) actions.append(button('Finish','残りをCPUで計算',()=>run(candidate,path,true,false)));
    }
    if(path.length) {
      actions.append(button('Reset','同じ局面に戻る',()=>run(candidate,[],false,false)));
      if(!data.saved_id) actions.append(button('Save','この練習を保存',()=>run(candidate,path,finish,true)));
    }
  }
  async function run(candidate,path,finish,save,restored=null) {
    if(!ready||pending) return;
    const token=++epoch;
    lock(true);
    status.textContent='行動と時刻を照合中…';
    try {
      const args={focus,candidate,actions:path,finish,save};
      if(save&&anchor!==null)args.visual_us=anchor;
      const data=await request('video-team',args);
      if(token!==epoch||!data) return;
      if(data.status!=='ok') {
        const why={
          missing_team:'3対3の編成を含む解析ファイルが必要です。',record_conflict:'試合の相手の先発・控え・登録CP・技と仮定した編成を確認してください。',
          version:'対戦データか計算版が異なります。解析時と同じ版で開いてください。',
          origin_unknown:'開始前の技・交代待ちが不明です。試合の最初の行動より前から解析してください。',
          gap:'映像が欠けています。直前の局面を選んでください。',finished:'この位置での試合は終了しています。',
          illegal:'この局面では選べない行動です。',hp_conflict:'HPと計算が一致しません。',
          event_conflict:'映像の注記と計算が矛盾しています。',window_conflict:'通常技の候補と3対3の計算が矛盾しています。',
          clock_conflict:'映像の経過時間とターンが合いません。',conflict:'全ての観測と両立する候補がありません。',
          too_many:'候補が多いため未確定です。直前の局面や別の行動を選べます。',
          invalid_team:'技やCP・個体値と編成を確認してください。',unsupported:'特殊な状態のため計算できません。',
          random_unknown:'確率で変わる結果を絞れません。',stale:'選んだ候補を再現できません。再度照合してください。',
          timeout:'計算が時間内に終わりませんでした。',busy:'他の計算中です。少し後で試してください。'
        };
        status.textContent=(Number.isInteger(data.at)?time(data.at)+'　':'')+
          (data.errors?.[0]?.message||why[data.status]||'現在計算できません。');
        return;
      }
      if(data.history) { entries=data.history; drawHistory(); }
      if(data.options) choices(data.options);
      else {
        play(data,candidate,path,finish);
        onPlay(focus,candidate,data.saved_id||restored,!!path.length,anchor);
      }
    } catch(e) {
      if(token===epoch) status.textContent=e.status===409?'記録が更新されました。選び直してください。':
        e.status===429?'試算が続いたため、少し待ってから再開できます。':'接続を確認してもう一度お試しください。';
    } finally {
      if(token===epoch) lock(false);
    }
  }
  function show(doc,i,saved,rows=[],sourceUs=null) {
    ready=saved;
    entries=rows;
    review=doc;
    anchor=null;anchorInfo.textContent='';
    clear();
    history.replaceChildren();
    select.replaceChildren();
    panel.hidden=!doc?.team;
    hint.hidden=!doc||!panel.hidden;
    if(panel.hidden) return;
    const spec=review.team;
    for(const [n,id] of [spec.start,...spec.steps.map(s=>s[0])].entries()) {
      select.append(new Option(time(id)+(n?'　'+n+'手順後':'　開始'),String(id)));
    }
    change(i,sourceUs);
  }
  show(null,-1,false);
  function rehearse(point,id,action,sourceUs=null) {
    if(sourceUs===null)go(point);
    else goVisual(sourceUs);
    run(id,[action],false,false);
    panel.scrollIntoView({block:'start'});
  }
  return {show,change,rehearse};
}
