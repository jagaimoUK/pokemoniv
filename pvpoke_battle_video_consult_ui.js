// Keep typed questions on the device. Only an enumerated topic and the
// owner-scoped references can be sent, never free text, a URL or media.
const videoQuestions={
  review:'この試合の分かれ目は？', selection:'6体からの選出を変えると？',
  timing:'直前に別の手を打てた？', switch:'交代できた？',shield:'盾を残せた？',
  energy:'通常技とエネルギーは？',intent:'相手の狙いは？',practice:'次に何を練習する？'
};
function videoQuestion(input) {
  const patterns=[
    ['intent',/意図|狙い|読み|心理|なぜ相手/],['selection',/選出|編成|先発|初手|6体|パーティ/],
    ['shield',/盾|シールド/],['switch',/交代|引き先|引く/],['energy',/ゲージ|エネルギー|通常技|技1|ため|貯め/],
    ['practice',/練習|次回|再戦/],['timing',/直前|他の手|別の手|タイミング|行動/],
    ['review',/敗因|負け|原因|分かれ目|重要|振り返り|負けた/]
  ];
  return patterns.find(([,pattern])=>pattern.test(input.normalize('NFKC')))?.[0];
}

function videoConsultPanel({make,host,request,go,goVisual,rehearse,hasSavedVisualNote}) {
  const panel=make('div','Consult'), basis=make('p','ConsultBasis');
  const status=make('p','ConsultStatus'), findings=make('div','ConsultFindings');
  const response=make('div','ConsultResponse'), history=make('div','ConsultHistory');
  status.setAttribute('role','status');
  const btn=(id,text,fn)=>{
    const b=make('button','Consult'+id,text);b.type='button';b.onclick=fn;
    b.style.cssText='max-width:100%;white-space:normal;overflow-wrap:anywhere;min-height:42px;margin:2px 0';
    return b;
  };
  const start=btn('Start','この局面を分析',()=>fetchReport(false));
  const save=btn('Save','相談を保存',()=>fetchReport(true));
  const ask=btn('Ask','詳しく聞く',()=>answer());
  const pick=make('select','ConsultQuestion'), typed=make('input','ConsultInput');
  for(const [value,text] of Object.entries(videoQuestions)) pick.append(new Option(text,value));
  typed.type='text';typed.maxLength=120;typed.autocomplete='off';typed.placeholder='例　盾を残せた？';
  pick.onchange=()=>{typed.value='';};
  typed.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();answer();}};
  const label=node('label','質問を選ぶ'), words=node('label','または短い質問を入力');
  label.append(pick);words.append(typed);
  for(const el of [pick,typed])el.style.cssText='width:100%;max-width:100%;min-width:0';
  const follow=node('div');
  follow.append(label,words,node('p','入力は端末で質問の種類に変換します。原文は送信・保存しません。','note'),
    ask,response,save);
  panel.style.cssText='border-top:1px solid #a3b9c8;margin-top:16px;overflow-wrap:anywhere';
  panel.append(node('h4','敗因と次の練習を相談'),basis,
    node('p','映像の注記・HP変化と、対戦エンジンの試算で整理します。外部AIは使いません。','note'),
    start,status,findings,follow,history);
  host.append(panel);

  let doc,ready,focus,candidate,exercise,report,entries,topics,lineup,anchor,token=0,pending=false;
  const seconds=battleVideoVisual.seconds;
  const stamp=i=>seconds(videoSourceUs(doc,i));
  const outcome=r=>({win:'勝ち',loss:'負け',draw:'引分',unknown:'不明',interrupt:'中断'})[r]||'不明';
  const eventName=k=>({switch:'交代',fast_start:'通常技開始',fast_hit:'命中',fast_cancel:'通常技中止',shield:'盾'})[k];
  const player=a=>a==='self'?'自分':'相手';
  const result=line=>videoTrialResult(line[1])+(line[2]===null?'':'・合計'+line[2]+'ターン');
  const fullLines=lines=>lines.filter(([,r])=>['self_ko_win','opponent_ko_win','simultaneous_ko'].includes(r));
  function lock(active) {
    pending=active;
    for(const el of panel.querySelectorAll('button,input,select'))el.disabled=active||!ready;
  }
  function use(i,id=null,saved=null,unsaved=false,sourceUs=null) {
    anchor=sourceUs;
    ++token;focus=i;candidate=id;exercise=saved;report=null;topics=[];lineup=null;
    pick.value='review';typed.value='';response.replaceChildren();findings.replaceChildren();
    follow.hidden=true;start.hidden=false;
    status.textContent=ready?'':'この試合に振り返りを保存すると分析できます。';
    const sourceLabel=hasSavedVisualNote(anchor)?'目視注記':'選択時刻';
    basis.textContent=doc?(anchor===null?'':sourceLabel+' '+seconds(anchor)+' ／ 観測 ')+stamp(i)+' ／ '+(saved?'保存した3対3の練習を参照':
      id?'選んだ3対3の候補を参照'+(unsaved?'。未保存の手は比較に含めません。':''):
      '映像の観測と記録のみ。3対3の候補を選ぶと手を比較できます。'):'';
    drawHistory();lock(false);
  }
  function show(review,i,saved,rows=[],sourceUs=null) {
    doc=review;ready=saved;entries=rows;panel.hidden=!doc;
    use(i,null,null,false,sourceUs);
  }
  function drawHistory() {
    history.replaceChildren();
    if(!doc||!entries.length)return;
    const list=node('details');
    list.append(node('summary','保存した相談（'+entries.length+'件）'));
    for(const [i,row] of entries.entries()){
      const label=(row.report.visual_us==null?stamp(row.focus):'注記 '+seconds(row.report.visual_us))+
        '　'+videoQuestions[row.questions.at(-1)];
      list.append(btn('History'+i,label,()=>{
        if(row.report.visual_us==null)go(row.focus);
        else goVisual(row.report.visual_us);
        use(row.focus,row.report.candidate,row.report.exercise,false,row.report.visual_us);
        lineup=row.lineup??null;
        render(row.report,row.questions,true);
        status.textContent='保存時の相談を開きました。再計算はしていません。';
        panel.scrollIntoView({block:'start'});
      }));
    }
    history.append(list);
  }
  const block=(title,lines)=>{
    const article=node('div');article.append(node('strong',title));
    for(const text of lines)article.append(node('p',text));
    return article;
  };
  function recorded(point) {
    const hp=v=>v===null?'不明':(v/10)+'%';
    const details=['自分HP '+hp(point.hp[0]),'相手HP '+hp(point.hp[1])];
    if(point.quality==='gap'||point.quality==='excluded')details.push('欠落・除外あり');
    for(const [side,kind] of point.labels)
      details.push(side==='result'?'注記の結果 '+outcome(kind):player(side)+' '+eventName(kind));
    for(const [side,amount,i] of point.drops||[])
      details.push(stamp(i)+'から'+(side?'相手':'自分')+'HPが'+amount/10+'ポイント低下');
    return details.join(' ／ ');
  }
  function evidence() {
    const list=node('details');
    list.append(node('summary','重要場面と元の時刻（'+report.evidence.length+'件）'));
    if(report.visual?.length){
      list.append(node('h5','相談時の目視注記（最大10件）'));
      for(const [i,[t,side,kind]] of report.visual.entries()){
        const label=side==='result'?outcome(kind):player(side)+'の'+eventName(kind);
        list.append(btn('Visual'+i,seconds(t)+' '+label,()=>{
          goVisual(t);
          document.getElementById('tourVideoVisualTime').scrollIntoView({block:'center'});
        }));
      }
      list.append(node('h5','解析した観測'));
    }
    for(const p of report.evidence){
      const row=node('div');
      row.append(btn('Scene'+p.focus,seconds(p.source_us)+'を確認',()=>{
        go(p.focus);
        document.getElementById('tourVideoFocus').scrollIntoView({block:'center'});
      }),node('p',recorded(p)),node('small','クリップ '+seconds(p.clip_us)+' ／ PTS '+p.pts+' × '+report.clock.join('/')));
      list.append(row);
    }
    return list;
  }
  function splitPoint(calc) {
    const previous=calc.previous;
    if(!previous)return '直前の行動を照合できる局面がありません。';
    const base=previous.lines.find(line=>line[0]===previous.pair[0]);
    const win=fullLines(previous.lines).find(line=>line[1]==='self_ko_win');
    const opponent=previous.before.phase==='shield'?'ゲージ技への盾の判断で、':
      previous.before.phase==='replace'?'ひんし後の交代で、':'相手が'+videoAction(previous.pair[1])+'、';
    const intro=stamp(previous.point)+'時点、'+opponent+'自分が'+
      videoAction(base[0],previous.before)+'と仮定。そこからの試算は'+result(base)+'。';
    if(base[1]==='opponent_ko_win'&&win)
      return intro+'相手の同時の手を固定すると、'+videoAction(win[0],previous.before)+'では'+result(win)+'。この一手が見直し候補です。';
    if(!fullLines([base]).length)return intro+'結果が確定せず、敗因を比較できません。';
    return intro+'この判断だけを敗因とは絞れません。';
  }
  function selection(calc,detail) {
    const s=calc.selection;
    if(!s||s.status!=='ok')return block('選出（6体から3体）',[
      s?.status==='invalid_team'?'選出外のCP・技・個体値を照合できません。':'6体の条件か3対3の候補が不足し、選出比較はできません。']);
    const names=order=>order.map(i=>s.pool[i]).join('・');
    const base=s.lines.find(([o])=>o.join()==='0,1,2');
    const other=fullLines(s.lines).find(([o,r])=>r==='self_ko_win' && o.some(i=>i>=3));
    const text=['仮定した選出 '+names(base[0])+'（先頭が先発）で'+result(base)+'。'];
    if(base[1]==='opponent_ko_win'&&other)text.push('入れ替え例 '+names(other[0])+'では'+result(other)+'。選出と先発を練習で比べられます。');
    else text.push('選出が敗因かは未確定です。');
    text.push('相手 '+s.opponent.join('・')+'を固定。双方全快、エネルギー0・盾2枚の開幕から20組×先発3通り。実戦の勝率ではありません。');
    const box=block('選出（6体から3体）',text);
    if(detail){
      const select=make('select','ConsultLineup'),output=make('p','ConsultLineupResult');
      select.style.cssText='width:100%;max-width:100%;min-width:0';
      const label=node('label','この組み合わせの試算を確認');
      label.append(select);
      for(const [i,line] of s.lines.entries())select.append(new Option(names(line[0]),String(i)));
      select.selectedIndex=lineup??0;
      const update=()=>{const line=s.lines[select.selectedIndex];output.textContent=names(line[0])+'　'+result(line);};
      select.onchange=()=>{lineup=select.selectedIndex;save.hidden=false;update();status.textContent='比較する選出を変更しました。';};
      update();box.append(label,output);
    }
    return box;
  }
  function reviewSummary() {
    const c=report.calculation,p=report.evidence.find(p=>p.focus===report.focus);
    const at=report.visual_us??p.source_us;
    const lastDrop=report.evidence.findLast(q=>q.source_us<at&&q.drops?.some(row=>row[0]===0));
    const title=report.result==='loss'?'敗因の候補':'試合の振り返り';
    const lines=[stamp(report.focus)+' ｜ 記録の結果　'+outcome(report.result),'観測・注記　'+recorded(p)];
    const finish=report.visual?.find(([,side])=>side==='result');
    if(finish)lines.push('目視した結果　'+seconds(finish[0])+' '+outcome(finish[2])+
      (report.result&&finish[2]!==report.result?'。大会記録と異なります。':''));
    const lastAction=report.visual?.findLast(([t,side])=>t<=at&&side!=='result');
    if(lastAction)lines.push('直近の目視注記　'+seconds(lastAction[0])+' '+player(lastAction[1])+'の'+eventName(lastAction[2])+
      '。試算の行動は解析ファイルの仮定を使います。');
    if(lastDrop)lines.push(seconds(lastDrop.source_us)+'に自分のHPが低下。映像で命中・交代と照らし合わせてください。');
    if(c.status!=='ok')lines.push(c.status==='choose_candidate'?
      '計算なし。3対3の候補を選んでから分析できます。':'計算なし。編成と行動が足りないため、映像から原因を特定できません。');
    findings.append(block(title,lines),evidence());
    if(c.status==='ok'){
      const body=[splitPoint(c),'比較する一手の後は双方CPU、乱数固定の試算です。'];
      if(c.trial)body.push('保存した練習　'+c.trial.actions.map(a=>videoAction(a)).join(' → ')+'　'+
        videoTrialResult(c.trial.outcome)+'（合計'+c.trial.turns+'ターン）');
      findings.append(block('試合中の判断（仮定）',body));
    }
    findings.append(selection(c,false));
    const key=node('details');key.append(node('summary','計算の識別情報'),
      node('p','相談 '+report.calculation_id.slice(0,12)+' ／ 計算版 '+(report.engine?.slice(0,12)||'なし')+' ／ 比較版 '+report.analysis.slice(0,12)));
    findings.append(key);
  }
  function detail(topic) {
    const c=report.calculation, title=videoQuestions[topic];
    if(topic==='selection')return selection(c,true);
    if(topic==='intent'){
      const at=report.visual_us??videoSourceUs(doc,report.focus);
      const seen=[...report.evidence.flatMap(p=>p.labels.map(([a,k])=>[p.source_us,a,k,'解析'])),
        ...(report.visual||[]).map(r=>[...r,'目視'])]
        .filter(([t,a,k])=>t<=at&&a==='opponent'&&['switch','shield'].includes(k))
        .sort((a,b)=>a[0]-b[0]).at(-1);
      return block(title,[seen?seen[3]+'注記　'+seconds(seen[0])+'の相手の'+eventName(seen[2])+'が手掛かりです。'+
        (seen[2]==='shield'?'次の技まで場に残す狙いだった可能性があります。':'対面を変えたかった可能性があります。')+
        ' 直後の行動・残りHPでも確かめてください。':'相手の交代・盾を裏付ける注記がこの場面にありません。',
        '相手の意図は仮説です。CPUの行動から本人の意図は判断できません。']);
    }
    if(c.status!=='ok')return block(title,['計算できません。注記やHPの変化を見直し、編成を含むファイルで局面を照合してください。']);
    const state=c.state, active=state.own[state.active];
    if(topic==='energy')return block(title,[
      active.species+'のエネルギーは仮定上 '+active.energy+'。相手の数値は不明です。ゲージの見た目から換算していません。',
      ...state.queued.map(q=>player(q.actor)+'の通常技は残り'+q.left+'ターン。命中はまだ未確定です。')]);
    const priorChoice=topic==='shield'?'shield_':topic==='switch'?'switch_':null;
    const previous=topic==='timing'||topic==='review'||
      (priorChoice&&c.previous?.pair[0].startsWith(priorChoice));
    const from=previous?c.previous?.before:state;
    let rows=previous?c.previous?.lines||[]:c.lines;
    let text=[];
    if(previous)text.push(splitPoint(c));
    if(topic==='shield'){
      rows=rows.filter(([a])=>a.startsWith('shield_'));
      text.push((previous?'直前の判断前の盾は':'残りの盾は')+from.shields+'枚。'+(rows.length?'':'この時点で盾の選択はできません。'));
    }
    if(topic==='switch'){
      rows=rows.filter(([a])=>a.startsWith('switch_'));
      text.push((previous?'判断前の交代待ち ':'交代まで ')+from.switch_ms/1000+'秒。'+(rows.length?'':'この時点で交代は選べません。'));
    }
    if(topic==='practice')text.push('同じ局面で1手だけ変えて比較します。保存済みの記録と練習結果は別々に残ります。');
    const card=block(title,text);
    for(const line of rows){
      const a=line[0],summary=videoAction(a,from)+'　'+result(line);
      card.append(node('p',summary));
      if(!previous&&line[1]!=='unsupported')card.append(btn('Try'+topic+a,'この手で練習',()=>rehearse(report.focus,report.candidate,a,report.visual_us)));
    }
    if(previous&&c.previous)card.append(btn('Prior','直前の時刻へ戻る',()=>go(c.previous.point)));
    return card;
  }
  function render(data,questions,saved=false){
    report=data;topics=questions.slice();
    follow.hidden=false;start.hidden=true;save.hidden=saved;
    findings.replaceChildren();reviewSummary();
    response.replaceChildren();
    for(const q of [...topics].reverse())if(q!=='review')response.append(detail(q));
    pick.value=topics.at(-1)==='review'?'timing':topics.at(-1);
    lock(false);
  }
  function answer(){
    if(!report||pending)return;
    const q=typed.value.trim()?videoQuestion(typed.value):pick.value;
    if(!q){status.textContent='この質問は分類できません。質問一覧から選んでください。';return;}
    typed.value='';
    render(report,[...topics.filter(t=>t!==q),q]);
    status.textContent='同じ試算で相談中。'+videoQuestions[q];
    (q==='review'?findings:response).scrollIntoView({block:'start'});
  }
  async function fetchReport(write){
    if(pending||!ready||!doc)return;
    const id=++token;
    lock(true);status.textContent=write?'同じ計算結果か確認して保存中…':'元の時刻と行動を比較中…';
    const questions=write?topics:['review'];
    try{
      const args={focus,candidate,exercise,questions,lineup,confirm:write?report.calculation_id:null};
      if(anchor!==null)args.visual_us=anchor;
      const result=await request('video-consult',args);
      if(id!==token||!result)return;
      if(result.status!=='ok'){
        const why={busy:'他の計算中です。',timeout:'計算が時間内に終わりませんでした。',version:'対戦データかエンジン版が異なります。',
          stale:'この練習を再現できません。',record_conflict:'登録した相手と前提が異なります。'};
        status.textContent=why[result.status]||result.errors?.[0]?.message||'計算できません。条件を確認して再試行してください。';
        return;
      }
      render(result.report,questions,write);
      if(result.consultations){entries=result.consultations;drawHistory();}
      status.textContent=write?'相談を保存しました。':'試合の結果と仮定を分けて表示しています。';
    }catch(e){
      if(id===token)status.textContent=e.status===409?'試合か計算結果が変わりました。再度開いてください。':
        e.status===429?'操作が集中しています。少し待ってから再度お試しください。自動再送はしません。':
        '通信できません。保存結果を開き直して確認してください。';
    }finally{if(id===token)lock(false);}
  }
  show(null,-1,false);
  return {show,use};
}
