// Clipboard only. Never pass this projection to the provider or persist it as a report.
function consultationTrials({info,cases=[],rows=[],reason},side){
 const {version,engine,data,seed,primary,requested,completed,timeouts,cut,other_uncomputed,
        primary_skipped,sensitivity_skipped,own,enemy}=info;
 return {side,ruleset:'cp1500-lv50-v1',version,engine,data,seed,primary,requested,completed,
  timeouts,cut,other_uncomputed,primary_skipped,sensitivity_skipped,own,enemy,
  conditions:'試算。全快・盾各2。枠は0始まり。planは操作側の先発、交代役、終盤役。casesは対戦側の先発と控え。swapは同じ3体で役割交換、replaceは選外と交換。standardは標準、pivotは交代、reserveは盾温存、bothは両方。先頭primary列が主条件、残りは別のCP候補。defaultは既定値で実個体不明。時間切れは勝敗外。',
  uncomputed:rows.length?undefined:reason||'missing_inputs',cases,
  rows:rows.map(({plan,mode,kind,cells,paired})=>({plan,mode,kind,common:paired?.common,
   cells:cells.map(({status,outcome,reason,turns})=>({status,outcome,reason,turns}))}))};
}

function tournamentConsultation({report,timeline,groups},games,chosen,comparison,notes,cp){
 const out={schema:'tournament-consult-v1'};
 if(!chosen.size)return null;
 const stale=()=>{throw Object.assign(Error(),{status:409});};
 const rows=report.observations.matches.map(m=>{
  const ref=timeline.find(x=>x.match_id===m.id)?.ref;
  const item=games.find(g=>g.ref===ref);
  if(!item||!ref)stale();
  return {m,item,source:item.observation?.own_pgtm};
 });
 if(rows.length!==games.length||new Set(rows.map(x=>x.item.ref)).size!==games.length)stale();
 const member=({species,fast,charged1,charged2,cp})=>({species,fast,charged1,charged2,cp});
 if(chosen.has('teams')){
  out.currentOwn=report.own;
  out.opponents=report.opponents.map(({id,slots})=>({
   id,slots:(groups?.find(g=>g.id===id)?.slots??slots).map(member)
  }));
  out.registeredOwn=rows.map(({m,source})=>({id:m.id,slots:source?.slots.map(member)??null}));
 }
 const appearances=(m,item)=>{
  const video=item.roles?.video;
  if(video===undefined)return [];
  const team=groups?.find(g=>g.id===m.roster)?.slots.map(x=>x.species)??m.selected;
  if(!Array.isArray(video)||video.length>12||video.some((e,i)=>!Array.isArray(e)||e.length!==2||
     (e[0]!==null&&!team.includes(e[0]))||(i===0?e[1]!=='lead':!['forced','switch','unknown'].includes(e[1]))))return null;
  return video;
 };
 const observations={};
 if(chosen.has('games'))observations.matches=rows.map(({m,item,source})=>({
  id:m.id,series:m.series,game:m.game,roster:m.roster,outcome:m.outcome,
  enemy:m.selected,enemyLead:m.lead,enemyAppearances:appearances(m,item),
  own:item.own?.map(x=>x.species).sort()??
   (source?.picks.length?source.picks.map(i=>source.slots[i].species).sort():null),
  ownLead:item.own?.[0]?.species??null,
  ownSource:item.own?'manual':source?.picks.length?'unordered':null
 }));
 if(chosen.has('summary'))observations.sample=report.observations.sample;
 if(Object.keys(observations).length)out.observations=observations;
 if(chosen.has('cp'))out.matchups=cp?.copy_report?.analysis?.static??{uncomputed:'no_current_matchups'};
 if(chosen.has('simulation'))out.trials=rows.map(({m,item})=>({
  id:m.id,roster:m.roster,...(comparison(item.ref)??{uncomputed:'no_current_comparison'})
 }));
 if(chosen.has('notes'))out.notes=rows.flatMap(({m,item})=>{
  const note=notes.get(item.ref)?.trim();
  return note?[{id:m.id,note}]:[];
 });
 return out;
}

// Discards share the worker's compute slot, even across dialog remounts.
// Serialize only these requests. A failed discard must not poison later runs.
let pendingReviewDiscard;
function discardReviewTicket(ticket){
 const pending=Promise.resolve(pendingReviewDiscard).catch(()=>{}).then(()=>
  api('team-battle/selection-roles',{discard_review:ticket},''));
 pendingReviewDiscard=pending;
 const clear=()=>{if(pendingReviewDiscard===pending)pendingReviewDiscard=null;};
 pending.then(clear,clear);
}

function mountTournamentMatchReview(host, options) {
 const el = (tag, text, cls) => node(tag, text, cls);
 const button = (text, act, id) => {
  const b = el('button', text);
  b.type = 'button';
  if (id) b.id = id;
  b.onclick = act;
  return b;
 };
 const card = (...children) => {
  const box = el('section', null, 'trv-card');
  box.append(...children);
  return box;
 };
 const announce = el('p');
 announce.setAttribute('role', 'status');
 // Keep the adopted tournament surface local to this dialog.
 const theme=el('style',`
 dialog.tour-match-review{
  background:linear-gradient(#394538 0px,#434f3f 80px,#4e5a48 160px,#5b6654 240px,#697260 320px,#777e6c 400px) local;
  color:#596057;accent-color:#3e5140
 }
 dialog.tour-match-review .trv-header{background:transparent;color:#ebe7d6}
 dialog.tour-match-review .trv-header h3{font:600 24px "Yu Mincho","Hiragino Mincho ProN",serif;letter-spacing:.12em}
 dialog.tour-match-review .trv-meta{color:#ebe7d6}
 dialog.tour-match-review .trv-score{font-size:26px;font-variant-numeric:tabular-nums}
 dialog.tour-match-review .trv-card,dialog.tour-match-review>[role=status]:not(:empty){
  background:#dbd9c8;color:#303c30;border:1px solid #b3b7a0;border-radius:6px;padding:12px
 }
 dialog.tour-match-review .trv-card h4{color:#475245}
 dialog.tour-match-review button{background:#c9cebb;color:#3e5140;border:1px solid #9da38c;border-radius:5px}
 dialog.tour-match-review .trv-match,dialog.tour-match-review .trv-own>span,
 dialog.tour-match-review .trv-hypothesis,dialog.tour-match-review :is(select,textarea,input){
  background:#ebe8da;color:#303c30;border-color:#b3b7a0
 }
 dialog.tour-match-review .trv-match[aria-pressed=true]{background:#ebe8da;border:2px solid #3e5140}
 dialog.tour-match-review .trv-three span:first-child{border-color:#9da38c}
 dialog.tour-match-review .trv-result{background:#ebe8da;color:#475245}
 dialog.tour-match-review .trv-result.win{color:#315e3e}
 dialog.tour-match-review .trv-result.loss{color:#95463c}
 dialog.tour-match-review .trv-footer{background:#777e6c}
 dialog.tour-match-review #tourReviewCopy{width:100%;padding-inline:4px}
 dialog.tour-match-review .trv-recorded-own{display:block;margin-top:8px;border-top:1px solid #b3b7a0;padding-top:6px}
 dialog.tour-match-review .trv-footer>button,dialog.tour-match-review #tourReviewCopy,
 dialog.tour-match-review #tourReviewCompareRoles,dialog.tour-match-review .tour-roles .role-run{
  background:#3e5140;color:#ebe7d6
 }
 dialog.tour-match-review img{filter:saturate(.8) contrast(.91) sepia(.12)}
 `);
 let packet, selected, page = 'review', sameSeries = false, generation = 0;
 let report, paid, cp, context, checked = false, busy = false, saved = false, turns = [];
 let calculationOpen = false, dynamicPanel, dynamicCounts;
 // No trial data in the tab. A fresh registry check and worker lookup are
 // required even in the dialog that ran the comparison.
 const slot=g=>'tournament-review:'+g.review_slot;
 const receipt=g=>{
  try{
   if(!g.review_slot)return null;
   const p=JSON.parse(sessionStorage.getItem(slot(g)));
   if(p?.expires>Date.now()&&p.ticket&&Array.isArray(p.base))return p;
   sessionStorage.removeItem(slot(g));
  }catch{}
  return null;
 };
 const receiptPlan=(g,{side,base,ticket})=>{
  const o=g.observation;
  return {side,base,ticket,observed:side==='enemy'?[]:
   o.observed_picks||[o.lead,...o.bench].filter(i=>i!=null),lead:side==='enemy'?null:o.lead};
 };
 const forget=g=>{
  const p=receipt(g);
  try{sessionStorage.removeItem(slot(g));}catch{}
  // Local removal is synchronous. A failed or late revocation can neither
  // restore this ticket nor evict the next comparison.
  if(p)discardReviewTicket(p.ticket);
 };
 let suspendedRoles,openChatGpt=false;
 const current = () => host.isConnected && options.current();
 const reset = () => {
  suspendedRoles=null;
  generation++;
  report = paid = cp = dynamicPanel = dynamicCounts = undefined;
  checked = busy = saved = calculationOpen = false;
  turns = [];
  context = contextKey();
  announce.textContent = '';
 };
 const contextKey = () => JSON.stringify([options.own(),options.builds(),options.rule(),partyBattleState()]);
 const updateContext = () => {
  if (context === contextKey()) return;
  packet?.matches.forEach(forget);
  reset();
  announce.textContent = 'パーティまたはルールが変わりました。';
  render();
 };
 const species = i => packet.slots[i]?.species;
 const display = value => value ? partyDisplay(value) : '不明';
 const games = () => sameSeries ? packet.matches : [selected];
 const matchName = item => item.game ? item.game + '戦目' : 'セット未確定の試合';
 const result = item => ({win:'勝ち',loss:'負け',draw:'引分'})[item.observation?.outcome] ||
  (item.observation ? '結果不明' : '未照合');
 const badge = item => el('span', result(item), 'trv-result '+(item.observation?.outcome||''));
 const setContext = () => [selected.event_name,selected.played_on||selected.event_date,selected.round_label,
  selected.set_number ? 'セット '+selected.set_number : null,packet.name].filter(Boolean).join(' ｜ ');
 const read = ref => options.request('read-match-review',{ref});
 const show = (next, focus) => {
  if(next==='consult')suspendedRoles=host.querySelector('#tourReviewRoles');
  openChatGpt=next==='consult'&&focus==='[data-consultation="issue"]';
  page = next;
  render(next==='review'?suspendedRoles:null);
  if(next==='review')suspendedRoles=null;
  host.scrollTop = 0;
  (host.querySelector(focus||'h3'))?.focus();
 };
 const dismiss = () => {
  generation++;
  options.close();
 };
 const observations = item => {
  const observed = item.observation;
  if (!observed) return el('p','この試合を照合できませんでした。');
  const unordered = observed.observed_picks;
  const slots = unordered || [observed.lead, ...observed.bench];
  const grid = el('div',null,'trv-three');
  slots.forEach((slot,i) => {
   const tile = el('span');
   tile.append(el('small', unordered ? '順序不明' : i ? '控え' : '先発'));
   if(species(slot))thinkingCardTone(tile,species(slot));
   tile.append(el('strong',display(species(slot))));
   grid.append(tile);
  });
  return grid;
 };
 const ownLine = ({own,observation}=selected) => {
  const captured=observation?.own_pgtm;
  const names=rows=>rows.map(x=>display(x.species)).join('・');
  if(own)return '自分の選出　先発 '+display(own[0].species)+' ／ 控え（順不同） '+names(own.slice(1));
  if(!captured?.picks.length)return '自分の選出　未記録';
  return '自分の選出　先発不明（順不同） '+names(captured.picks.map(i=>captured.slots[i]));
 };
 const calculationLine = () => '静的 '+(cp?.evidence?.rows?.some(r=>r.conditions?.length) ? 'CP対面あり' : '未実行')+' ／ 動的 '+(dynamicCounts?dynamicCounts.completed+'案完走・'+dynamicCounts.uncomputed+'案未計算':'未実行');
 const facts = () => {
  const o = selected.observation;
  const facts = [o ? (o.lead == null ? '相手の先発は不明です。' : display(species(o.lead))+'が相手の先発です。') :
   'この試合で照合できる対戦記録がありません。'];
  if (sameSeries) {
   const complete = games().filter(x=>x.observation?.lead!=null && x.observation.bench.every(i=>i!=null));
   const known = complete.map(x=>x.observation);
   const common = known[0] && [known[0].lead,...known[0].bench].filter(i=>known.every(g=>[g.lead,...g.bench].includes(i)));
   facts.push('先発と控えが判明した試合 '+known.length+'/'+games().length+'。');
   if (known.length>1) facts.push(common.length ? '判明した試合の共通メンバーは'+common.map(i=>display(species(i))).join('・')+'です。' : '判明した試合に共通のメンバーはいません。');
   const same = (a,b) => a.lead===b.lead && a.bench.every(i=>b.bench.includes(i));
   for (let i=0;i<complete.length;i++) for (let j=i+1;j<complete.length;j++) {
    if (same(known[i],known[j])) facts.push(matchName(complete[i])+'と'+matchName(complete[j])+'は先発と控え2体が同じです。');
   }
  }
  return facts;
 };
 const failure = e => {
  if ([401,403].includes(e.status)) return '記録の接続を確認できません。再接続後に開き直してください。';
  if (e.status===409) return '試合が更新されています。入力は残しました。一覧を再読込して確認してください。';
  if (e.status===429) return '利用上限に達しました。記録と取得済みデータは利用できます。';
  if (e.status===422 || e.status===400) return 'この入力または試合条件は処理できません。';
  return '通信結果を確認できません。記録と取得済みデータは利用できます。';
 };
 const transact = async (action, apply) => {
  if (!current() || busy) return;
  const stamp = generation;
  const valid = () => current() && stamp===generation && context===contextKey();
  busy = true;
  for (const b of host.querySelectorAll('button[data-review-mutation]')) b.disabled = true;
  try {
   const value = await action(valid);
   if (valid()) await apply(value);
  } catch (e) {
   if (valid()) announce.textContent = failure(e);
  } finally {
   if (valid()) {
    busy = false;
    for (const b of host.querySelectorAll('button[data-review-mutation]')) b.disabled = b.id==='tourReviewVertex'&&!checked;
   }
  }
 };
 const actionButton = (text, action, id) => {
  const b = button(text, action, id);
  b.dataset.reviewMutation = '1';
  b.disabled = busy;
  return b;
 };
 const plan = () => ({refs:games().map(x=>x.ref).sort(), own:options.own()});
 const prepare = async () => report || options.request('prepare-record-analysis',plan());
 const cpFields = () => ({own_builds:options.builds(),ruleset:options.rule()});
 const calc = () => {
  const details = el('details',null,'trv-card');
  details.id = 'tourReviewCalculations';
  details.open = calculationOpen;
  details.ontoggle = () => {calculationOpen = details.open;};
  details.append(el('summary','計算の根拠'),el('p',calculationLine(),'trv-calc-status'),
   el('p','登録CPに一致する候補から、通常GL・PL50までの1対1を計算します。'));
  const unavailable = options.rule()!=='cp1500-lv50' || !options.builds().some(Boolean);
  if (unavailable) details.append(el('p','通常GLと、自分の技・個体値・PLが入力済みの枠が必要です。'));
  else details.append(actionButton('CPに合う個体で対面を計算',()=>transact(async valid=>{
   const p=plan(), payload=await prepare();
   if(!valid()) return null;
   const value=await options.request('prepare-cp-matchup-evidence',{...p,digest:payload.digest,...cpFields()});
   return {payload,value};
  },({payload,value})=>{
   report=payload;cp=value;checked=false;busy=false;
   announce.textContent='対面計算を確認しました。';
   render(host.querySelector('#tourReviewRoles'));
  }),'tourReviewCalculate'));
  if (cp) {
   const list = el('ul');
   for (const row of cp.evidence.rows) {
    const mine=report.report.own[row.own_slot]?.species;
    const theirs=report.report.opponents.find(r=>r.id===row.roster)?.slots[row.opponent_slot]?.species;
    const reasons={unsupported_form:'この形態の対面計算は未対応',missing_cp:'CP未記録',missing_moves:'技未記録',no_cp_match:'一致候補なし',missing_own_build:'自分の個体条件が未入力'};
    const lines=row.conditions?.map(c=>'盾'+c.own_shields+'枚 '+c.above_500+'/'+c.equal_500+'/'+c.below_500)||[];
    const mixed=row.conditions?.some(c=>c.above_500 && c.below_500);
    const item=el('li',display(mine)+' 対 '+display(theirs)+'　');
    if(lines.length)item.append(row.sampled_count+'/'+row.candidate_count+'候補（評価500より上／同値／下） '+lines.join('、')+(mixed?'。個体によって変わります。':''));
    else tournamentCpPreview(item,row,cp.local_candidates,reasons[row.reason]||'条件外または計算不足');
    list.append(item);
   }
   details.append(list);
  }
  if(dynamicPanel) details.append(dynamicPanel);
  else details.append(actionButton('3対3で別の選出を比較',()=>transact(async()=>{
   const match=selected;
   return options.request('prepare-record-analysis',{refs:[match.ref],own:options.own()});
  },prepared=>{
   const matchRef=selected.ref, stamp=generation;
   const match=prepared.groups?.[0]?.matches?.[0];
   dynamicPanel=el('div',null,'trv-card');
   details.append(dynamicPanel);
   mountTournamentWinningLine(dynamicPanel,{
    group:prepared.groups?.[0],match,snapshotDigest:prepared.digest,timelineEntry:prepared.timeline?.[0],
    isCurrent:()=>current()&&generation===stamp&&selected.ref===matchRef&&context===contextKey(),
    verifyEvidence:async()=>{
     const replay=await options.request('prepare-record-analysis',{refs:[matchRef],own:options.own()});
     return replay.digest===prepared.digest;
    },
    onComparison:counts=>{
     if(current()&&generation===stamp){
      dynamicCounts=counts;
      for(const label of host.querySelectorAll('.trv-calc-status')) label.textContent=calculationLine();
     }
    }
   });
   const entry=details.querySelector('#tourReviewDynamic');
   entry.remove();
  }),'tourReviewDynamic'));
  return details;
 };
 const openCalc = () => {
  calculationOpen=true;
  const details=host.querySelector('#tourReviewCalculations');
  if (details) {details.open=true;details.scrollIntoView({block:'nearest'});details.querySelector('summary').focus();}
 };
 const edit = () => {
  const o=selected.observation;
  const makeSlot=(label,choices,value) => {
   const field=el('label',label);
   const select=el('select');
   select.append(new Option('不明',''));
   choices.forEach((x,i)=>{if(x)select.append(new Option(display(x.species),String(i)));});
   select.value=value==null?'':String(value);
   field.append(select);
   return {field,select};
  };
  const roles=['先発','控え1','控え2'];
  const enemy=roles.map((role,i)=>makeSlot('相手 '+role,packet.slots,[o.lead,...o.bench][i]));
  const ownRoster=options.own();
  const existing=selected.own;
  const self=roles.map((role,i)=>makeSlot('自分 '+role,ownRoster,existing &&
   ownRoster.findIndex(row=>row&&['species','fast','charged1','charged2'].every(k=>row[k]===existing[i][k]))));
  const resultField=el('label','試合結果');
  const outcome=el('select');
  for (const [value,label] of [['','不明'],['win','勝ち'],['loss','負け'],['draw','引分']]) outcome.append(new Option(label,value));
  outcome.value=o.outcome||'';
  resultField.append(outcome);
  const choices = el('fieldset');
  const ownAction=el('select');
  const imported=o.own_pgtm?.picks.length;
  ownAction.append(new Option(existing||imported?'記録済みの選出を保持':'未記録のまま','keep'),new Option('現在の6体から先発と控えを記録','edit'));
  if(existing) ownAction.append(new Option(imported?'手入力を解除して取込時の選出に戻す':'未記録に訂正','clear'));
  const ownLabel=el('label','自分の選出');
  ownLabel.append(ownAction);
  const picks=el('div');
  picks.hidden=true;
  picks.append(...self.map(x=>x.field));
  ownAction.onchange=()=>{picks.hidden=ownAction.value!=='edit';};
  choices.append(el('legend',matchName(selected)+'の対戦記録'),resultField);
  if (!o.observed_picks) choices.append(...enemy.map(x=>x.field));
  else choices.append(el('p','取り込んだ順序不明の選出を保持します。'));
  choices.append(ownLabel,picks);
  const value=x=>x.select.value===''?null:Number(x.select.value);
  const save=actionButton('訂正を保存',()=>{
   const picks=self.map(value);
   if(ownAction.value==='edit' && (picks.includes(null)||new Set(picks).size!==3)){
    announce.textContent='自分の異なる3体を選んでください。';return;
   }
   const previous=selected.ref;
   const target=selected;
   void transact(async valid=>{
    const reply=await options.request('correct-match-review',{ref:previous,lead:value(enemy[0]),bench:enemy.slice(1).map(value),
     outcome:outcome.value||null,own:ownAction.value==='keep'?existing:ownAction.value==='clear'?null:picks.map(i=>ownRoster[i])});
    if(!valid())return null;
    if(reply.ref!==previous){
     forget(target);options.consultationInvalidated?.(previous);
    }
    const updated=await read(reply.ref);
    return {updated,ref:reply.ref};
   },({updated,ref})=>{
    packet=updated;selected=packet.matches.find(x=>x.ref===ref);
    options.corrected(previous,selected,packet);
    reset();show('review');
    announce.textContent='試合の訂正を保存しました。';
   });
  },'tourReviewCorrect');
  return card(choices,save,button('編集を閉じる',()=>show('review')));
 };
 const compare = topic => {
  if(busy)return;
  if (topic==='series') {
   sameSeries=packet.matches.length>1;
   reset();
   turns.push([packet.matches.length+'試合の共通点は？',facts().join(' ')]);
  } else if (topic==='check') {
   turns.push(['仮説を確かめるには？','相手の出した3体と自分の選出を記録し、同じ条件で別の先発を比較します。交代時刻や意図の記録がなければ実戦では確認できません。']);
  } else {
   const input=host.querySelector('#tourReviewQuestion');
   const text=input.value.trim();
   if(!text)return;
   const answer=/先発|控え|選出|結果/.test(text)?facts().join(' '):
    /計算|根拠|検証|交代/.test(text)?'計算の根拠や交代判断の練習を開いて、仮定と記録を確認できます。':'この質問には端末内で回答できません。下の候補から論点を選べます。';
   turns.push([text,answer]);
  }
  render();
  host.querySelector('#tourReviewTurns')?.scrollIntoView({block:'nearest'});
 };
 const save = () => transact(()=>options.request('save-match-reflection',{ref:selected.ref,refs:plan().refs,...(paid?.historyId?{analysis_id:paid.historyId}:{})}),()=>{
  saved=true;
  announce.textContent='対戦記録の振り返りを保存しました。';
  for(const b of host.querySelectorAll('.trv-save')) b.textContent='振り返りに保存済み';
 });
 const practicePanel = () => {
  const practice=card(el('h4','次の練習'),
   button('この相手で6→3を練習',()=>options.practice(packet,selected,false,announce),'tourReviewPractice'),
   button('交代判断を練習',()=>options.practice(packet,selected,true,announce),'tourReviewSwitch'),
   el('p','記録のない途中局面は復元できません。交代の実戦頻度は不明です。'));
  if(selected.practice?.battle_id&&options.practiceLinks){
   const link=el('a','紐づけた練習局面を開く');
   link.href='/app/team-battle#'+new URLSearchParams({'saved-practice-positions':'',position:selected.practice.battle_id});
   practice.append(el('p','保存したアプリ内練習'),link);
  }
  return practice;
 };
 const rolePanel = () => {
  const target=selected, observation=target.observation;
  const panel=el('details',null,'tour-roles trv-card');
  panel.id='tourReviewRoles';
  const active=()=>current()&&panel.isConnected&&selected===target&&context===contextKey();
  const match={lead:species(observation.lead),
   selected:(observation.observed_picks||[observation.lead,...observation.bench]).map(species).filter(Boolean),
   own:target.own,unordered:observation.own_pgtm?.picks.map(i=>observation.own_pgtm.slots[i])};
  const line={display_order:(observation.display_order||[]).map(species),
   materials:target.roles?[{...target.roles,kind:'roles'}]:[]};
  mountTournamentRoles(panel,{match,group:packet,line,current:active,cpRule:options.rule,reviewRef:target.ref,
   onPlan:(side,base)=>{
    const p=receipt(target);
    if(p&&(p.side!==side||JSON.stringify(p.base)!==JSON.stringify(base)))forget(target);
   },
   onResult:(reply,plan)=>{
    if(!active())return;
    if(!reply?.review_ticket){forget(target);return;}
    try{
     sessionStorage.setItem(slot(target),JSON.stringify({...plan,ticket:reply.review_ticket,expires:Date.now()+600000}));
     const stamp=contextKey(),group=packet;
     options.consultationRoleSource?.(target.ref,()=>{
      const proof=receipt(target);
      return proof&&contextKey()===stamp?{...tournamentRoleInputs(group),shields:[2,2],plan:receiptPlan(target,proof)}:null;
     });
    }catch{announce.textContent='比較の照合情報を保持できません。試算を除いてコピーできます。';}
   },
   proof:async()=>{
    while(pendingReviewDiscard){
     await pendingReviewDiscard;
     if(!active())return false;
    }
    return active();
   },
   save:material=>transact(async valid=>{
    const prior=target.ref;
    const data=await options.request('link-record-material',{refs:[prior],kind:'roles',material});
    if(!data.refs?.[0]||data.errors?.length)throw Error();
    if(!valid())return;
    if(data.refs[0]!==prior){forget(target);options.consultationInvalidated?.(prior);}
    options.rolesSaved(prior,data);
    return {fresh:await read(data.refs[0]),ref:data.refs[0]};
   },updated=>{
    packet=updated.fresh;
    selected=packet.matches.find(x=>x.ref===updated.ref);
    reset();
    render();
    const box=host.querySelector('#tourReviewRoles');
    box.open=true;
    box.scrollIntoView({block:'start'});
    announce.textContent=material?'選出の仮説とメモを保存しました。':'この試合の選出の仮説とメモを削除しました。';
   })
  });
  const link=panel.querySelector('summary');
  link.id='tourReviewCompareRoles';
  link.textContent=matchName(target)+'の選出理由と3役を比べる'+(target.roles?'（メモあり）':'');
  return panel;
 };
 const render = (existingRoles=null) => {
  if (!selected) return;
  const reviewing=page==='review', consulting=page==='consult';
  const title=el('h3',reviewing?'大会の振り返り':consulting?'詳しいAI相談':matchName(selected)+'を編集');
  title.tabIndex=-1;
  const close=button(reviewing?'一覧に戻る':'振り返りに戻る',reviewing?dismiss:()=>show('review','#tourReviewConsult'));
  const header=el('header',null,'trv-header');
  const nav=el('div',null,'trv-header-nav');
  nav.append(close);
  header.append(nav,title,el('p',setContext(),'trv-meta'));
  const editButton=label=>button(label,()=>show('edit'),'tourReviewEdit');
  const canEdit=selected.observation&&packet.series;
  host.replaceChildren(theme,header,announce);
  if(page==='edit'){host.append(edit());return;}
  if(reviewing){
   const results=packet.matches.map(x=>x.observation?.outcome);
   const w=results.filter(x=>x==='win').length, l=results.filter(x=>x==='loss').length;
   const final=[w,l].includes(2)&&w+l<=3&&packet.matches.every((x,i)=>x.game===i+1)&&results.every(x=>['win','loss'].includes(x));
   if(packet.series) header.append(el('strong',w+' – '+l+(final?(w>l?'　WIN':'　LOSS'):'　確認済みの勝敗'),'trv-score'));
   const own=options.own().filter(Boolean);
   const roster=el('div',null,'trv-own');
   for(const m of own){
     const badge=el('span',display(m.species));thinkingCardTone(badge,m.species);roster.append(badge);
   }
   const registered=selected.observation?.own_pgtm?.slots;
   const currentParty=el('p',own.length?'分析に使用中 '+own.length+'/6':'分析用の編成は未設定です。');
   if(registered){
    const active=el('details');
    active.append(el('summary','現在の分析用パーティ'),currentParty,roster);
    host.append(card(el('h4','自分の登録6体'),el('p',registered.map(m=>display(m.species)).join('・')),active));
   }else host.append(card(el('h4','自分のパーティ'),currentParty,roster));
   const details=el('details');
   details.append(el('summary','相手の登録6体を見る'),el('p',packet.slots.map(x=>display(x.species)).join('・')));
   const rows=card(el('h4','相手の選出'),details);
   for(const row of packet.matches){
    const choose=()=>{
     selected=row;sameSeries=false;reset();render();
     host.querySelector('[aria-pressed="true"].trv-match')?.focus({preventScroll:true});
    };
    const entry=button('',choose);
    entry.className='trv-match';
    entry.setAttribute('aria-pressed',String(row===selected));
    entry.append(el('strong',matchName(row)+(row===selected?' ✓':'')),badge(row),observations(row));
    if(row.own||row.observation?.own_pgtm?.picks.length)
     entry.append(el('span',ownLine(row),'trv-recorded-own'));
    entry.onkeydown=e=>{
     if(!['ArrowUp','ArrowDown'].includes(e.key))return;
     const entries=[...rows.querySelectorAll('.trv-match')];
     const next=entries[entries.indexOf(entry)+(e.key==='ArrowUp'?-1:1)];
     if(next){e.preventDefault();next.click();}
    };
    rows.append(entry);
   }
   const complete=packet.matches.filter(x=>x.observation?.lead!=null&&x.observation.bench.every(i=>i!=null));
   for(let i=0;i<complete.length;i++)for(let j=i+1;j<complete.length;j++){
    const a=complete[i],b=complete[j];
    if(a.observation.lead===b.observation.lead&&a.observation.bench.every(x=>b.observation.bench.includes(x)))
     rows.append(el('p',matchName(a)+'と'+matchName(b)+'は同じ先発・控え'));
   }
   host.append(rows);
  }
  const summary=card(el('h4',matchName(selected)+(reviewing?'の振り返り':'')),badge(selected));
  if(consulting)summary.append(observations(selected));
  summary.append(el('p',ownLine()),el('p',calculationLine(),'trv-calc-status'));
  const captured=selected.observation?.own_pgtm;
  if(captured){
   const source=el('details');
   source.append(el('summary','自分の登録6体とPGTMの表示順'),
    el('p',captured.slots.map(m=>display(m.species)+(m.cp?' CP'+m.cp:'')).join('・')),
    el('p','表示順（先発は未確認） '+(captured.display_order.map(i=>display(captured.slots[i].species)).join('・')||'不明')));
   summary.append(source);
  }
  if(canEdit)summary.append(editButton(reviewing?'試合を編集':'対戦記録'));
  summary.append(button('計算の根拠を見る',openCalc));
  host.append(summary,calc());
  if(reviewing){
   if(selected.observation)host.append(existingRoles||rolePanel());
   host.append(practicePanel());
   const footer=el('footer',null,'trv-footer');
   footer.append(button('ChatGPTに相談・回答を見る',()=>show('consult','[data-consultation="issue"]'),'tourReviewChatGpt'),
    button(matchName(selected)+'を詳しくAIに相談',()=>show('consult'),'tourReviewConsult'));
   host.append(footer);
   return;
  }
  const sections=card(el('h4','対戦記録から'),...facts().map(x=>el('p',x)));
  const labels={lead_pressure:'先発への圧力',shield_draw:'シールド消費',switch_timing:'交代のタイミング',limited_evidence:'根拠不足'};
  const hypotheses=el('div',null,'trv-hypothesis');
  hypotheses.append(el('h4','未検証の仮説'));
  const findings=paid?.analysis?.hypotheses||[];
  if(!findings.length)hypotheses.append(el('p','相手の意図や交代の理由は対戦記録だけでは確かめられません。'));
  else {
   const evidence=Object.fromEntries((report?.timeline||[]).map(t=>[t.match_id,packet.matches.find(x=>x.ref===t.ref)]));
   const caption=id=>evidence[id]?matchName(evidence[id]):id==='C004'?'CP対面の計算':'根拠不明';
   for(const h of findings)hypotheses.append(el('p',(labels[h.kind]||'確認できない仮説')+'。根拠 '+h.evidence.map(caption).join('、')+
    (h.counterexamples.length?'。反例 '+h.counterexamples.map(caption).join('、'):'')));
  }
  const saveButton=actionButton(saved||selected.saved?.current?'振り返りに保存済み':'振り返りに残す',save,'tourReviewSave');
  saveButton.className='trv-save';
  const bookmark=actionButton(saved||selected.saved?.current?'振り返りに保存済み':'振り返りに残す',save);
  bookmark.className='trv-save';
  nav.append(bookmark);
  sections.append(hypotheses,saveButton);
  if(selected.saved) {
   const snapshot=el('details');
   snapshot.append(el('summary','保存時点の対戦記録'));
   for(const item of selected.saved.matches) {
    const g=item.observation;
    const ids=g?.observed_picks||[g?.lead,...(g?.bench||[])];
    snapshot.append(el('p',matchName(item)+'　'+result(item)+'　'+ids.map(i=>display(selected.saved.species[i])).join('・')));
   }
   const preserved=selected.saved.result;
   if(preserved?.analysis){
    for(const h of preserved.analysis.hypotheses||[]){
     const caption=id=>preserved.match_numbers[id]?preserved.match_numbers[id]+'戦目':id;
     snapshot.append(el('p','保存時の仮説　'+(labels[h.kind]||'根拠不足')+'。根拠 '+h.evidence.map(caption).join('、')));
    }
   }
   sections.append(snapshot);
  }
  host.append(sections);
  host.append(practicePanel());
  const methods=card(el('h4','分析する範囲　'+games().length+'試合'));
  const consent=el('input');consent.type='checkbox';consent.checked=checked;consent.id='tourReviewConsent';
  const label=el('label','選んだ'+games().length+'試合の匿名データ'+(cp?.token?'とCP対面の計算':'')+'をVertexに送ることに同意');
  label.prepend(consent);
  const output=el('textarea');output.readOnly=true;output.hidden=true;output.setAttribute('aria-label','選んだ相談内容');
  const group=el('section'),heading=el('h4','外部AIに相談する項目');
  group.style.cssText='background:#ebe8da;color:#596057;border-left:3px solid #a4ad96;padding:10px';
  heading.style.cssText='color:#475245;border-bottom:1px solid #b3b7a0;padding-bottom:6px';
  group.append(heading);
  const picks=new Map(),notes=new Map();
  const hasTrials=games().some(receipt);
  for(const [key,caption] of [['teams','登録編成・CPと計算に使う自分の編成'],['games','試合ごとの選出・確認した登場順・勝敗'],
   ['summary','観測集計'],['cp','CP対面の計算'],['simulation','3役の試算と条件'+(hasTrials?'':'（直近の比較を照合）')],
   ['notes','本人メモ']]){
   const field=el('label',caption),box=el('input');
   field.style.cssText='display:flex;align-items:center;gap:8px;min-height:44px';
   box.type='checkbox';box.checked=false;box.autocomplete='off';box.id='tourCopy-'+key;
   field.prepend(box);picks.set(key,box);group.append(field);
  }
  group.append(el('p','同じ接続・試合・編成で直近10分の比較を照合します。条件が異なる場合や期限切れは未計算のままコピーします。'));
  const redact=value=>{
   for(const word of [packet.name,...games().flatMap(g=>[g.event_name,g.round_label])]){
    if(word)value=value.replaceAll(word,'[非表示]');
   }
   return value.replace(/https?:\/\/\S+|\S+@\S+|[a-z0-9_-]{16,}/gi,'[非表示]');
  };
  const preview=el('div');preview.hidden=true;
  preview.append(el('p','メモに残っている名前や連絡先を除いてください。ここでの編集は原文に影響しません。'));
  for(const item of games())if(item.roles?.notes){
   const edit=el('textarea'),caption=el('label',matchName(item)+'のメモ');
   edit.value=redact(item.roles.notes);edit.maxLength=240;
   notes.set(item.ref,edit);caption.append(edit);preview.append(caption);
  }
  group.append(preview);
  picks.get('notes').disabled=!notes.size;
  const chosen=()=>new Set([...picks].filter(([,v])=>v.checked).map(([k])=>k));
  let revision=0;
  group.oninput=()=>{
   revision++;output.hidden=true;output.value='';
   preview.hidden=!picks.get('notes').checked;
  };
  const copy=actionButton('相談データをコピー（保存なし）',()=>{
   if(!chosen().size){announce.textContent='相談する項目を選んでください。';return;}
   const stamp=revision;
   return transact(async valid=>{
    let value;
    try{value=await options.request('prepare-record-analysis',plan());}
    catch(e){
     if(e.status!==429)throw e;
     if(valid()&&output.isConnected)announce.textContent='大会記録の操作が集中しています。選択は残しました。時間をおいてもう一度コピーしてください。';
     return null;
    }
    const restored=new Map();
    const pending=games().map(g=>({g,p:receipt(g)})).filter(x=>x.p);
    if(valid()&&stamp===revision&&chosen().has('simulation')&&pending.length&&
       options.rule()==='cp1500-lv50'&&getMon().every(r=>r?.species&&!r.charged3&&r.mega_level==null)){
     const plans=pending.map(({g,p})=>receiptPlan(g,p));
     try{
      const result=await api('team-battle/selection-roles',{...tournamentRoleInputs(packet),
       review_refs:pending.map(x=>x.g.ref),plans,shields:[2,2]},key);
      pending.forEach(({g,p},i)=>{
       const trial=result.reviews[i];
       if(trial&&receipt(g)?.ticket===p.ticket)restored.set(g.ref,consultationTrials(trial,trial.side));
      });
     }catch(e){
      if(e.status===429){
       if(valid()&&output.isConnected)announce.textContent='試合は保存済みです。試算の照合が混み合っているためコピーしていません。選択は残しました。時間をおいてもう一度コピーしてください。';
       return null;
      }
      if([401,403,409].includes(e.status))throw e;
      for(const {g} of pending)restored.set(g.ref,{uncomputed:'comparison_lookup_failed'});
     }
    }
    return {value,restored};
   },async result=>{
    if(!result||!output.isConnected||stamp!==revision)return;
    const {value,restored}=result;
    if(cp&&value.digest!==report?.digest)throw Object.assign(Error(),{status:409});
    const edited=new Map([...notes].map(([ref,x])=>[ref,redact(x.value)]));
    const payload=tournamentConsultation(value,games(),chosen(),ref=>restored.get(ref),edited,cp);
    const data=JSON.stringify(payload);
    try{
     await navigator.clipboard.writeText(data);
     if(output.isConnected)announce.textContent='相談内容をコピーしました。'+
      (payload.trials?.some(t=>t.uncomputed)?'照合できない試算は未計算と記載しました。':'')+'使いたいAIに貼り付けてください。';
    }catch{
     if(output.isConnected&&stamp===revision){output.hidden=false;output.value=data;output.focus();output.select();}
    }
   });
  },'tourReviewCopy');
  group.append(copy,output);
  const run=actionButton('VertexでAI分析（アプリ内）',()=>{
   if(!checked || busy) return;
   checked=false;consent.checked=false;
   void transact(async valid=>{
    const p=plan(), payload=await prepare();
    if(!valid()) return null;
    if(!payload.vertex_eligible)throw Object.assign(Error(),{status:422});
    const request_id=crypto.randomUUID().replaceAll('-','');
    const analysis=await options.request('run-record-vertex-review',{...p,digest:payload.digest,request_id,consent:true,
     ...(cp?.token?{cp_evidence_token:cp.token,...cpFields()}: {})});
    return {payload,analysis,request_id};
   },({payload,analysis,request_id})=>{
    report=payload;
    if(!analysis.analysis){announce.textContent='Vertexの結果を確認できません。APIなしの出力を利用できます。';return;}
    paid={...analysis,historyId:analysis.history_saved?request_id:null};
    busy=false;render();
    announce.textContent=analysis.history_saved?'Vertex分析完了。分析履歴に保存済みです。':'Vertex分析完了。分析履歴の保存は未確認です。';
   });
  },'tourReviewVertex');
  run.disabled=!checked||busy;
  consent.addEventListener('change',()=>{checked=consent.checked;run.disabled=!checked||busy;});
  const chatGpt=mountTournamentConsultation(methods,{
   plan, history:()=>({ref:selected.ref}), current,
   request:options.request, practice:options.consultationPractice, drafts:options.consultationDrafts,
   receipts:items=>{
    const receipts={};
    if(items.includes('cp')&&cp?.token&&context===contextKey())
     receipts.cp_receipt={token:cp.token,...cpFields()};
    if(items.includes('roles')&&context===contextKey()&&options.rule()==='cp1500-lv50'&&
       getMon().every(r=>r?.species&&!r.charged3&&r.mega_level==null)){
     const pending=games().map(g=>({g,p:receipt(g)})).filter(x=>x.p);
     if(pending.length)receipts.role_receipt={...tournamentRoleInputs(packet),shields:[2,2],
      review_refs:pending.map(({g})=>g.ref),plans:pending.map(({g,p})=>receiptPlan(g,p))};
    }
    return receipts;
   },
  });
  if(openChatGpt){chatGpt.details.open=true;openChatGpt=false;}
  methods.append(group,el('h4','アプリ内で分析'),label,run);
  if(sameSeries)methods.append(button('この試合だけに戻す',()=>{sameSeries=false;reset();render();}));
  host.append(methods);
  const log=el('section');log.id='tourReviewTurns';
  for(const [q,a] of turns)log.append(card(el('strong',q),el('p',a)));
  const question=el('input');
  question.id='tourReviewQuestion';question.placeholder='この試合について質問する';question.maxLength=300;
  question.setAttribute('aria-label','この試合について質問する');
  const footer=el('form',null,'trv-footer trv-question');
  const submit=el('button','確認');submit.type='submit';
  footer.append(question,submit);
  footer.onsubmit=e=>{e.preventDefault();compare('custom');};
  host.append(log,card(button(packet.matches.length+'試合の共通点は？',()=>compare('series'),'tourReviewSeries'),
   button('仮説を確かめるには？',()=>compare('check')),el('p','質問文は端末内で扱います。')),footer);
 };
 host.append(theme,announce);
 announce.textContent='対戦記録を読み込んでいます。';
 read(options.ref).then(value=>{
  if(!current())return;
  packet=value;selected=packet.matches.find(x=>x.ref===options.ref);
  if(!selected)throw Object.assign(Error(),{status:409});
  reset();show('review');
  if(options.compareRoles){
   const panel=host.querySelector('#tourReviewRoles');
   if(panel){
    panel.open=true;
    panel.querySelector('summary').focus();
    panel.scrollIntoView({block:'start'});
   }
  }
 }).catch(error=>{
  if(current()) {announce.textContent=failure(error);host.append(button('一覧に戻る',dismiss));}
 });
 return updateContext;
}
