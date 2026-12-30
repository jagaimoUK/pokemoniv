// Private post-game hypotheses stay outside the anonymous report.
function roleSpecies(value){
 return typeof value==='string'?value.trim().toLowerCase().replace(/_shadow-shadow$/,'_shadow'):'';
}
function roleRosterIssue(list,side,catalog){
 const ids=Array.from(list,roleSpecies);
 if(ids.length!==6||ids.some(s=>!s))return side+'の6枠に不足があります。6体を指定してください。';
 const clauses=ids.map(s=>String(catalog[s]?.dex||s.replaceAll('_shadow','')));
 return new Set(clauses).size===6?'':side+'の6枠に同じ種族が重複しています。';
}
function roleObservations(match){
 const lead=roleSpecies(match.lead);
 const selected=[...new Set([lead,...match.selected.map(roleSpecies)].filter(Boolean))];
 return {lead,selected};
}
function roleCoverage(info){
 const main=info.primary_counts,extra=info.sensitivity_counts,control=info.control_counts;
 return '主条件の完走 '+main.completed+'/'+main.requested+'枠（うち方針のみ変更 '+control.completed+'/'+control.requested+'枠）、計算打切り '+main.cut+'枠。'+
  'CP別候補の感度確認は完走 '+extra.completed+'/'+extra.requested+'枠、計算打切り '+extra.cut+'枠。主比較から除外。'+
  (info.duplicate_cells?'表示 '+info.cells+'枠のうち同じ試行を参照する重複 '+info.duplicate_cells+'枠。':'')+
  (info.primary_skipped||info.sensitivity_skipped?'試行上限で除外した条件は主条件 '+info.primary_skipped+'件、CP別候補 '+info.sensitivity_skipped+'件。':'');
}
function roleComparisonNotice(rows){
 if(rows.slice(1).some(row=>row.kind!=='control'&&row.paired.common))return '';
 return '選出・役割案と基準の共通完走なし。代替案と役割変更の優劣は未評価です。'+
  (rows.some(row=>row.kind==='control'&&row.paired.common)?'方針のみ変更した比較は別に表示します。':'');
}
function roleAlternativeNotice(choices){
 return choices.some(row=>row.paired.common)?
  '基準と個別に比較できる案はありますが、全候補に共通する完走条件がないため順位は未評価です。':
  '基準との共通完走なし。代替との優劣は未評価。';
}
function primaryRolePairs(base,row,primary){
 return base.cells.slice(0,primary).flatMap((cell,j)=>
  cell.status==='completed'&&row.cells[j]?.status==='completed'?[j]:[]);
}
function closestRoleAlternative(base,choices,primary){
 // A ranking needs one denominator for all candidates. Individual details
 // can still show their own (possibly larger) pairwise intersections.
 const comparable=choices.filter(row=>row.paired.common>0);
 if(!comparable.length)return null;
 const common=primaryRolePairs(base,base,primary).filter(j=>
  comparable.every(row=>row.cells[j].status==='completed'));
 if(!common.length)return null;
 const distance=row=>common.filter(j=>row.cells[j].outcome!==base.cells[j].outcome).length;
 comparable.sort((a,b)=>distance(a)-distance(b)||b.paired.common-a.paired.common);
 return {best:comparable[0],common,changed:distance(comparable[0]),count:comparable.length};
}

function primaryRoleEvidence(rows,primary,index){
 // To isolate one decision rule, turn just that rule off on the same trio.
 const base=rows[0];
 if(index===0){
  const j=primaryRolePairs(base,base,primary).find(k=>base.cells[k].role_trace?.opening_end);
  return j==null?null:{j,opening:base.cells[j].role_trace.opening_end};
 }
 const control=rows.find(row=>row.kind==='control'&&row.mode===(index===1?'reserve':'pivot'));
 if(!control)return null;
 const paired=primaryRolePairs(base,control,primary);
 const j=paired.find(k=>control.cells[k].role_trace?.divergence);
 if(j==null)return {paired:paired.length};
 return {j,paired:paired.length,change:control.cells[j].role_trace.divergence,
  standard:control.cells[j],chosen:base.cells[j]};
}

function tournamentRoleInputs(group){
 const project=r=>r&&Object.fromEntries(SELECT_PRACTICE_FIELDS.filter(k=>r[k]!=null||k==='charged2')
  .map(k=>[k,r[k]??'']));
 return {own:getMon().map(project),ruleset:'cp1500-lv50-v1',
  enemy:group.slots.map(r=>({species:roleSpecies(r.species),fast:r.fast||'',
   charged1:r.charged1||'',charged2:r.charged2||'',cp:r.cp}))};
}

function mountTournamentRoles(host,{match,group,line,current,cpRule,proof,save,onResult,reviewRef,onPlan}){
 const roles=['先発','交代役','フィニッシャー'], enemy=Array.isArray(group.slots)?group.slots:[];
 const {lead,selected}=roleObservations(match);
 const label=s=>s?partyDisplay(s):'不明';
 const names=ids=>ids.map(label).join('・')||'不明';
 const note=line?.materials.find(m=>m.kind==='roles');
 const section=(title,parent)=>{
  const box=node('details');box.append(node('summary',title));parent.append(box);return box;
 };
 const button=(caption,cls)=>{
  const b=node('button',caption,cls);b.type='button';return b;
 };
 const select=(parent,caption,options,value)=>{
  const field=node('label',caption),input=node('select');
  for(const [id,text] of options)input.append(new Option(text,id));
  if(value!=null)input.value=String(value);
  field.append(input);parent.append(field);return input;
 };
 host.open=false;
 host.replaceChildren(node('summary','選出理由 ｜ 6体からの3体と役割を比較'));
 host.ontoggle=()=>{
  if(!host.open||host.children.length>1||!current())return;
  if(note?.unreadable){
   host.append(node('p','この試合の役割メモを読み取れません。元のメモを保護するため、編集を停止しました。'));
   return;
  }
  const own=getMon(), mine=own.map(m=>roleSpecies(m?.species)), theirs=Array.from(enemy,m=>roleSpecies(m?.species));
  const snapshot=partyBattleState();
  const unchanged=JSON.stringify(mine)===JSON.stringify(note?.own)&&
   note.plan.every(s=>(note.side==='enemy'?theirs:mine).includes(s));
  const facts=node('div');
  facts.append(node('p','観測 ｜ 相手の選出 '+names(selected)+'（控え順不同）'),
   node('p','登録された先発 '+label(lead)+' ／ PGTM表示順 '+names(line?.display_order||[])));
  const obs=section('実際の登場順と本人申告を記録',facts);
  obs.append(node('p','動画で確認した相手の登場順です。強制交代や再登場から役割は推定しません。'));
  const choices=[['','不明'],...theirs.map(s=>[s,label(s)])];
  const events=node('div'),add=button('登場を追加');
  obs.append(events,add);
  const addEntry=([id,type]=[])=>{
   const row=node('div'),first=!events.children.length;
   select(row,first?'動画の先発':'次の登場',choices,id);
   if(!first)select(row,'交代の種類',[['unknown','不明'],['switch','任意交代'],['forced','強制交代']],type);
   if(!first){
    const remove=button('この登場を削除');
    remove.onclick=()=>{clearRepair();row.remove();add.disabled=false;describe();};
    row.append(remove);
   }
   events.append(row);add.disabled=events.children.length>=12;
  };
  const known=id=>id===null||theirs.includes(id);
  const malformedVideo=note?.video!==undefined&&(!Array.isArray(note.video)||note.video.length>12||
   note.video.some((e,i)=>!Array.isArray(e)||e.length!==2||!known(e[0])||
    (i===0?e[1]!=='lead':!['forced','switch','unknown'].includes(e[1]))));
  const malformedReport=note?.reported!==undefined&&(!Array.isArray(note.reported)||
   note.reported.length!==3||!note.reported.every(known));
  (!malformedVideo&&note?.video?.length?note.video:[[]]).forEach(addEntry);
  add.onclick=()=>{clearRepair();addEntry();describe();};
  obs.append(node('p','相手本人の申告（兼務可）。動画と異なる場合も両方を残します。'));
  const reported=roles.map((role,i)=>select(obs,role,choices,malformedReport?null:note?.reported?.[i]));
  const readVideo=()=>[...events.children].map(row=>[...row.querySelectorAll('select')].map(s=>s.value))
    .map(([s,t='lead'])=>[s,t]);
  const readReported=()=>reported.map(s=>s.value||null);
  const observed=node('p');facts.append(observed);
  function describe(){
   const video=readVideo().map(([s,t])=>label(s)+({lead:'',forced:'（強制）',switch:'（任意）',unknown:'（種別不明）'}[t]));
   observed.textContent='動画の登場順 '+video.join(' → ')+' ／ 本人申告 '+readReported().map((s,i)=>roles[i]+' '+label(s)).join('、')+'。申告のない意図は不明です。';
  }
  obs.onchange=describe;describe();
  const edit=node('div'),panel=node('div'),msg=node('p'),out=node('div');
  msg.setAttribute('role','status');
  host.append(facts,node('h4','試合後の仮説'),edit,msg,out);
  if(note){
   const remove=button('この試合の役割案・動画の登場順・申告・メモを削除','role-delete');
   remove.onclick=async()=>{if(current())await save(null);};
   facts.append(remove);
  }
  const issue=roleRosterIssue(mine,'自分',catalog)||roleRosterIssue(theirs,'相手',catalog);
  if(issue){msg.textContent=issue;return;}
  if(selected.length>3||selected.some(s=>!theirs.includes(s))){
   msg.textContent='相手の選出記録がこの6体と一致しません。試合の記録を確認してください。';return;
  }
  if(cpRule()!=='cp1500-lv50'||own.some(r=>r.mega_level!=null||r.charged3)){
   msg.textContent='自分の6体と通常GLの設定を確認してください。大会・メガ条件は対象外です。';return;
  }
  const side=select(edit,'比較する側',[['own','自分の6体'],['enemy','相手の6体（自分が操作）']],note?.side);
  const recorded=(match.own||match.unordered)?.map(row=>mine.indexOf(roleSpecies(row.species)));
  const reuse=recorded?.length===3&&!recorded.includes(-1)&&new Set(recorded).size===3;
  side.className='role-side';
  const direction=node('p');direction.className='role-direction';
  const ownDirection=reuse&&!match.own?'自分の選出3体を使用。先発と役割は仮定です。':
   reuse?'自分の記録にある3体を使えます。控えの役割は仮説です。':
   '自分の選出は未記録または現在の6体と一致しません。比較する3体と役割は仮置きです。';
  edit.append(direction,panel);
  const swap=button('交代役とフィニッシャーを交換','role-swap');
  const run=button('この3体と選外を比較','role-run');
  const memo=node('textarea');memo.placeholder='振り返り・次に試すこと';memo.maxLength=240;memo.value=note?.notes||'';
  const persist=button('この試合に仮説と振り返りを保存','role-save');
  edit.append(swap,run);
  if(!selectionPracticeTarget()){
   run.disabled=true;
   edit.append(node('p','この環境では対戦計算と練習を利用できません。仮説と振り返りは保存できます。'));
  }
  const review=section('仮説と振り返りを残す',host);review.className='role-review';
  review.append(node('p','動画・申告・役割案とメモを保存します。技・個体は再表示時の編成で再計算します。'),memo);
  let repair;
  function clearRepair(){
   if(repair){repair.checked=false;persist.disabled=true;}
  }
  if(malformedVideo||malformedReport){
   const preview=(key,title)=>{
    const value=note.repair_preview?.[key]??note[key];
    const safe=value===null?'null':theirs.includes(value)?value:'非表示（登録外の値）';
    review.append(node('p',title+'の元の値　'+safe,'role-original'));
   };
   if(malformedVideo)preview('video','登場順');
   if(malformedReport)preview('reported','申告');
   repair=node('input',null,'role-repair');
   const label=node('label','上記の欄を今回の入力で置き換える（空欄なら未確認）。元の値は非公開で保持します。');
   repair.type='checkbox';clearRepair();
   repair.onchange=()=>{persist.disabled=!repair.checked;};
   // These sections are replaced when the same host switches matches.
   const invalidate=e=>{if(e.target!==repair)clearRepair();};
   for(const section of [facts,edit,review]){
    section.addEventListener('input',invalidate);
    section.addEventListener('change',invalidate);
   }
   label.prepend(repair);review.append(label);
  }
  review.append(persist);
  if(note&&!unchanged)msg.textContent='保存時と自分の6体が異なるため役割案は仮置きです。';
  const roster=()=>side.value==='own'?mine:theirs;
  let inputs,version=0;
  function reset(){
   clearRepair();
   onResult?.(null);
   version++;out.replaceChildren();msg.textContent='';
  }
  function fields(plan){
   const options=roster().map((s,i)=>[i,label(s)]);
   panel.replaceChildren();
   inputs=roles.map((r,i)=>select(panel,r,options,plan?.[i]??i));
  }
  function showSide(){
   const saved=unchanged&&note.side===side.value;
   const reverse=side.value==='enemy';
   const picked=[...new Set([...selected,...theirs])].slice(0,3).map(s=>theirs.indexOf(s));
   fields(saved?note.plan.map(s=>roster().indexOf(s)):reverse?picked:reuse?recorded:null);
   if(!reverse){direction.textContent=ownDirection;return;}
   const source=saved?'相手の保存済み役割案を初期値に使用。':
    selected.length===3?'相手の選出を初期値に使用。':
    selected.length?'相手の判明した'+selected.length+'体を初期値に使用。残りは仮定です。':'相手の選出は未記録のため仮置きです。';
   direction.textContent=source+'自分側の選出は仮定です。'+
    (saved?'保存した役割は仮説です。':lead?'登録先発を使用。控えの役割は仮定です。':'先発と役割は仮定です。実際の登場順は不明です。');
  }
  const base=()=>inputs.map(s=>Number(s.value));
  showSide();
  onPlan?.(side.value,base());
  side.onchange=()=>{reset();showSide();};
  panel.onchange=reset;
  swap.onclick=()=>{reset();const [a,b,c]=base();fields([a,c,b]);};
  function rosterCurrent(){
   if(!current())return false;
   if(snapshot===partyBattleState())return true;
   reset();msg.textContent='自分の編成が変わりました。試合を開き直してください。';return false;
  }
  persist.onclick=async()=>{
   const video=readVideo();
   if(new Set(base()).size!==3){
    msg.textContent='比較する3体を重複なく指定してください。';return;
   }
   if(!rosterCurrent()||(repair&&!repair.checked))return;
   clearRepair();
   await save({...(repair?{repair:true}:{}),side:side.value,plan:base().map(i=>roster()[i]),own:mine,
    video:video.some(([s])=>s)?video.map(([s,t])=>[s||null,t]):[],reported:readReported(),notes:memo.value});
  };
  run.onclick=async()=>{
   if(!rosterCurrent())return;
   reset();
   if(new Set(base()).size!==3){msg.textContent='比較する3体を重複なく指定してください。';return;}
   const id=version,stamp=partyBattleState();
   const still=()=>id===version&&current()&&host.isConnected&&stamp===partyBattleState();
   run.disabled=true;msg.textContent='通常GLで相性と3対3を比較中…';
   try{
    if(!await proof())throw Error('記録を再確認できません。');
    if(!still())return;
    const plan={side:side.value,base:base()};
    const reply=await api('team-battle/selection-roles',{...tournamentRoleInputs(group),
     review_ref:reviewRef,...plan,
     // Use the same authenticated browser session as the destination page.
     observed:side.value==='own'?selected.map(s=>theirs.indexOf(s)):[],
     lead:side.value==='own'&&lead?theirs.indexOf(lead):null},reviewRef?key:'');
    if(!still())return;
    const {rows,info,cases}=reply;
    onResult?.(reply,plan);
    msg.textContent='計算 ｜ 理論120案中、比較可能 '+info.legal+'案。'+(reply.reason==='trial_limit'?'試行上限内に共通条件が収まらず、動的比較は未計算。':reply.reason==='time_budget'?'相性計算を打切り。動的比較は未計算。':reply.reason==='matrix'?'対面の計算が不足しています。動的比較は未評価。':reply.missing?'選んだ3体または対戦相手の技・種族制限を確認してください。':
     '静的 '+info.static+'案 → 動的標本 '+info.sample+'案（'+info.sampled_trios+'組）。主条件で1件以上完走 '+info.tested+'案・'+info.trios+'/'+info.legal_trios+'組。標本外 '+(info.legal-info.sample)+'案、標本内で完走なし '+(info.sample-info.tested)+'案。');
    if(reply.missing)return;
    const ours=roster(),theirsNow=side.value==='own'?theirs:mine;
    const team=(plan,list=ours)=>names(plan.map(i=>list[i]));
    const caseName=j=>{
     const q=cases[j],picked=q.map(i=>theirsNow[i]);
     const n=side.value==='own'?selected.length:0;
     const matches=n&&selected.every(s=>picked.includes(s));
     const origin=!matches?'仮定の3体':(n===3?'記録の3体':'判明'+n+'体＋仮定'+(3-n)+'体')+
      (picked[0]===lead?'・登録先発':lead?'・登録と異なる先発':'・先発仮定');
     return team(q,theirsNow)+'（'+origin+(j>=info.primary?'・別のCP一致候補':'')+'）';
    };
    out.append(node('p','基準 ｜ '+roles.map((r,i)=>r+' '+label(ours[base()[i]])).join(' ／ ')),
     node('p','仮説 ｜ 先発で対面を作り、HPが半分以下なら交代役を優先。フィニッシャーに最後の盾を残す方針です。'));
    if(reply.profile){
     const {matches,counts}=reply.profile;
     const preview=section('先発と控えの相性・構築の仮説',out);
     preview.className='role-profile';
     preview.append(node('p','試算 ｜ 比較中の3体と相手6体の対面。両者の盾が0枚・1枚・2枚の順に、有利／不利な相手の数を示します。評価500は中立で両方から除きます。'));
     counts.forEach((values,i)=>preview.append(node('p',roles[i]+' '+label(ours[base()[i]])+' ｜ '+
      values.map(([good,bad],n)=>n+'枚 '+good+'／'+bad).join(' ・ '))));
     preview.append(node('p','6体から計算した代表案と先発・控え2体が一致した構築 ｜ '+(matches.join('・')||'なし')),
      node('p','ABBは共通の対策役を誘う控え2体、XABは補完し合う控え2体と安定した先発の仮説です。同点を含む別案や意図は判定できません。ACCは対策する2体の想定が必要なため未判定です。'),
      node('p','試合後の仮定です。下の3対3で先発や控えの役割を入れ替え、共通の条件で変化を確認できます。実戦の集計や手動の仮説は変更しません。'));
    }else if(reply.profile===null)out.append(node('p','6体分の対面がそろわないため、構築の仮説は未判定です。'));
    const stats=section('完走数・時間切れとCP別候補を見る',out);
    stats.className='role-stats';
    stats.append(
     node('p','重複を除いた完走 '+info.completed+'/'+info.requested+'試行・対戦時間切れ '+info.timeouts+'・計算打切り '+info.cut+'・その他未計算 '+(info.other_uncomputed-info.cut)+'。実戦の勝率や本人の意図は示しません。'));
    stats.append(node('p',roleCoverage(info)));
    if(side.value==='own'&&selected.length)out.append(node('p',(lead&&selected.length===1?'先発のみ判明':'判明した相手'+selected.length+'体'+(lead?'と登録先発':'（先発不明）'))+'。記録に合う主条件 '+info.consistent+'/'+info.primary+'件。残りは別の仮定です。'));
    const notice=roleComparisonNotice(rows);
    if(notice)out.append(node('p',notice));
    if(info.practice_ttl)out.append(node('p','練習は同じログインで比較後'+info.practice_ttl/60+'分以内に開始してください。サーバー再起動や条件変更で失効した場合は再比較してください。'));
    else if(info.completed)out.append(node('p','練習条件の一時保存枠が満杯です。時間をおいて再比較してください。'));
    out.append(node('h4','計算から分かる選出の理由'),
     node('p','ほかの2体を固定し、選外の1体に替えたときの違いを比較します。実戦の勝率や相手の意図は分かりません。'));
    const settings=section('計算条件と未評価を見る',out);
    out.append(stats);
    settings.append(node('p','通常GL、全快・ゲージ0・盾2枚・交代可能から。相手は標準CPU。同じ乱数条件で試合後の情報を使用。先発のHPが半分以下で交代可能なら交代役を優先します。終盤役が生存中は最後の盾と投入を温存します。対戦相手の控えは登録枠順で固定し、先頭を優先する標準CPUの影響が残ります。'),
     node('p','相手 '+info.opposing+'案中 '+info.primary+'案。結果を受理した実行 '+info.executed+'試行、上限 '+info.limit+'試行、48件ずつ、計算予算12秒。キャッシュ再利用 '+info.reused+'件、所要 '+info.elapsed_ms+'ms。データ '+info.data+' ／ エンジン '+info.engine+' ／ '+info.version));
    for(const [key,list] of [['own',mine],['enemy',theirs]])settings.append(node('p',(key==='own'?'自分':'相手')+'の個体条件（仮定） ｜ '+info[key].map((v,i)=>label(list[i])+' '+(v.excluded?'技不足・対象外':v.sampled?'CP一致 '+v.matches+'件から'+v.sampled+'件'+(v.variant_excluded?'（別候補は対象外）':''):v.default?(v.cp_known?'CP一致なし・':'')+'標準個体':'入力個体')).join('、')));
    settings.append(node('p','同じ3体の全6通りと1体だけ替える案を先に残し、相性上位・盾なしの終盤・先発の補完・下位からも異なる3体を抽出します。同点なら終盤・補完の相性も使います。標本外に勝てる案が残る可能性があります。'));
    const reason={timeout:'対戦時間切れ',decision_budget:'判断数上限',time_budget:'計算打切り',worker_timeout:'計算打切り',unsupported:'対象外'};
    const outcome=c=>c.status==='completed'?PAIR_OUTCOMES[c.outcome]:reason[c.reason]||'未計算';
    const pairs=row=>primaryRolePairs(rows[0],row,info.primary);
    const count=p=>p.wins+'勝'+p.losses+'敗'+p.draws+'分';
    const score=row=>row.paired;
    const resources=s=>s?'盾'+s.shields+'・交代まで'+s.switch_clock_ms/1000+'秒 ／ '+s.slots.map(p=>label(p.species)+' HP'+p.hp+'・ゲージ'+p.energy).join('、'):'未確認';
    const action=a=>({shield_yes:'盾を使う',shield_no:'盾を残す',fast:'通常技',wait:'待つ'}[a]||(/^charge_/.test(a)?'ゲージ技'+(Number(a.at(-1))+1):label(a)+'へ交代'));
    function explainRole(parent,i){
     const data=primaryRoleEvidence(rows,info.primary,i);
     if(!data||data.j==null){
      parent.append(node('p',i===0?'先発の交代・KO時点を確認できません。':
       data?.paired?'この役割だけを外しても行動が分かれず、効果は未検証です。':'この役割だけを外した案と共通完走がなく、効果は未検証です。'));
      return;
     }
     const {j,opening,change,standard,chosen}=data;
     if(opening){
      const lead=opening.slots[0];
      parent.append(node('p','対 '+label(theirsNow[cases[j][0]])+' 先発の例。最初の自分の交代またはKO時に、先発の残りHP '+lead.hp+'/'+lead.max_hp+'、ゲージ '+lead.energy+'、自分の盾 '+opening.shields+'枚。'));
     }else{
      const when=change.phase==='replace'?'強制交代時':'同じ局面';
      parent.append(node('p',change.turn+'ターンの'+when+'で、この役割を外すと「'+action(change.chosen)+'」、指定すると「'+action(change.other)+'」。結果は '+outcome(standard)+' → '+outcome(chosen)+'。'));
      const evidence=section('行動が変わった条件と残りのHP・盾',parent);
      evidence.append(node('p','対 '+caseName(j)),node('p','分岐前 ｜ '+resources(change.before)),
       node('p','役割を外した終局 ｜ '+resources(standard.role_trace.final)),
       node('p','役割を指定した終局 ｜ '+resources(chosen.role_trace?.final)));
     }
    }
    function practice(parent,cell,short=false){
     if(!cell.practice)return;
     const create=(caption,intent,cls)=>{
      const launch=selectionPracticeLaunchPayload(host,caption,{inputsStillMatch:still,onError:text=>{msg.textContent=text;}},
       cell.practice,still,{ref:null,confirm:async()=>{
        if(!await proof())throw Error('記録が変わりました。再集計してください。');
       }},intent);
      if(launch){launch.className=cls;parent.append(launch);}
     };
     create(short?'この別案で最初から練習':'この仮定条件で最初から練習',null,'role-practice');
     if(document.querySelector('nav a[data-b05-selection="1"]'))
      create(short?'この別案で交代判断を練習':'この編成で交代判断を練習','switch-opening','role-switch-practice');
    }
    function show(row,parent,title){
     const p=score(row),valid=pairs(row);
     const flips=valid.filter(j=>row.cells[j].outcome==='self_ko_win'&&rows[0].cells[j].outcome==='opponent_ko_win');
     const box=section(title+' ｜ '+team(row.plan)+'（共通完走 '+p.common+'件）',parent);
     box.append(node('p',p.common?'基準 '+count(p.before)+' → この案 '+count(p.after)+'。基準の勝ち→負け '+p.lost+'件・負け→勝ち '+p.rescued+'件。':'共通完走なし。優劣は未評価。'),
      node('p','静的な相性の下限 '+rows[0].static+' → '+row.static+'（控えの役割は未評価）。逆転条件 '+(p.common?flips.map(caseName).join('、')||'確認できず':'未評価')));
     const sensitivity=row.sensitivity;
     if(sensitivity.total)box.append(node('p','CP別候補のみ（主比較外） ｜ '+(sensitivity.common?
      '共通完走 '+sensitivity.common+'件、基準 '+count(sensitivity.before)+' → この案 '+count(sensitivity.after):'共通完走なし。未評価。')));
     row.cells.forEach((cell,j)=>{
      const ref=rows[0].cells[j],trace=cell.role_trace;
      const detail=section('対 '+caseName(j)+' ｜ '+outcome(ref)+' → '+outcome(cell),box);
      if(['swap','control'].includes(row.kind)){
       const d=trace?.divergence;
       detail.append(node('p',d?'同じ局面で初めて分かれた行動 ｜ '+d.turn+'ターン、基準の'+action(d.other)+' → '+action(d.chosen)+'。直前 '+resources(d.before)+' ／ 直後 '+resources(d.after):
         trace?.changes?'ここまでの行動差なし。役割変更の効果は未評価。':'行動差は未計算。'));
      }
      detail.append(node('p','最初の自分の交代またはどちらかのKO時 ｜ '+resources(trace?.opening_end)));
      if(trace?.count){
       detail.append(node('p','標準CPUとの行動差 '+trace.count+'回（先頭6回まで）'));
       for(const change of trace.changes)detail.append(node('p',change.turn+'ターン '+(change.phase==='replace'?'強制交代 ':'')+action(change.standard)+' → '+action(change.chosen)+'。直前 '+resources(change.before)+' ／ 直後 '+resources(change.after)));
      }else detail.append(node('p',row.mode==='standard'?'標準方針':'役割による行動変更を確認できず。効果未検証。'));
      detail.append(node('p','終局 ｜ '+resources(trace?.final)));
      practice(detail,cell);
     });
    }
    const groups=[['swap','同じ3体で交代役とフィニッシャーを交換'],['lead','同じ3体で先発を変更'],['replace','選外と1体だけ差し替え'],['control','同じ3体で方針のみ変更'],['extra','ほかの勝ち筋を探索']];
    const modes={standard:'標準CPU',pivot:'交代役のみ',reserve:'温存のみ',static:'静的上位',closing:'盾なし終盤',cover:'先発の補完',probe:'静的下位の検証'};
    out.append(node('p','表示は先発・交代役・フィニッシャーの順です。対戦中の登場順は固定しません。'));
    show(rows[0],out,'基準の検証・練習');
    for(const [kind,title] of groups){
     const groupRows=rows.filter(r=>kind==='extra'?!!modes[r.kind]:r.kind===kind);
     const area=section(title,out);area.className='role-'+kind;
     if(kind==='swap'){
      const row=groupRows[0],n=row?pairs(row).filter(j=>row.cells[j].role_trace?.divergence).length:0;
      out.insertBefore(node('p','控えの役割を交換 ｜ '+(n?'行動が分かれた条件 '+n+'件。共通完走 '+row.paired.common+'件、勝ち→負け '+row.paired.lost+'件、負け→勝ち '+row.paired.rescued+'件。':row?.paired.common?'共通完走で行動差を確認できず、効果は未評価。':'基準との共通完走なし。効果は未評価。')),settings);
     }
     if(kind==='replace'){
      area.append(node('p','基準と比較できる全候補が共通で完走した主条件だけで、結果の違いが最少の案を選びます。同数なら基準との共通完走数を優先します。'));
      for(const [i,r] of roles.entries()){
       const choices=groupRows.filter(row=>row.plan[i]!==base()[i]);
       const ranked=closestRoleAlternative(rows[0],choices,info.primary);
       const summary=node('div',null,'role-reason');
       summary.append(node('strong',r+' ｜ '+label(ours[base()[i]])));
       explainRole(summary,i);
       if(ranked){
        const {best,common,changed,count}=ranked;
        const other=label(ours[best.plan[i]]);
        const kept=common.filter(j=>rows[0].cells[j].outcome==='self_ko_win'&&best.cells[j].outcome==='opponent_ko_win');
        const gained=common.filter(j=>rows[0].cells[j].outcome==='opponent_ko_win'&&best.cells[j].outcome==='self_ko_win');
        const reason=kept.length||gained.length?
         '基準だけが勝つ条件 '+kept.length+'件、別案だけが勝つ条件 '+gained.length+'件。':
         changed?'同時KOを含む違いがあります。':'結果は同じで、この個体を選ぶ決め手は確認できません。';
        summary.append(node('p','評価済み候補内で最も近い代替は'+other+'。全案共通完走 '+common.length+'件。'+reason));
        const j=gained[0]??kept[0]??common.find(k=>best.cells[k].outcome!==rows[0].cells[k].outcome)??common[0];
        const playable=best.cells[j].practice&&selectionPracticeTarget();
        const detail=section(other+'に替えた別案を確認'+(playable?'・練習':''),summary);
        detail.className='role-example';
        detail.append(node('p','別案 ｜ '+team(best.plan)),
         node('p','対 '+caseName(j)+' ｜ 基準 '+outcome(rows[0].cells[j])+' → 別案 '+outcome(best.cells[j])),
         node('p','比較可能 '+count+'/'+choices.length+'案。最初からの対戦は同じ個体・技と乱数条件を使用。交代判断は同じ編成で相手が交代した直後の仮想練習です。'));
        if(kept.length)detail.append(node('p','基準だけが勝つ相手 ｜ '+kept.map(caseName).join('、')));
        if(gained.length)detail.append(node('p','別案だけが勝つ相手 ｜ '+gained.map(caseName).join('、')));
        practice(detail,best.cells[j],true);
       }else summary.append(node('p',roleAlternativeNotice(choices)));
       out.insertBefore(summary,settings);
      }
     }
     for(const row of groupRows)show(row,area,kind==='replace'?roles[row.plan.findIndex((v,i)=>v!==base()[i])]+'を変更':modes[row.mode]||modes[row.kind]||'役割案');
    }
   }catch(e){if(still())msg.textContent=reviewRef&&e.status===429?'試合は保存済みです。利用上限のため今回の比較は未計算です。時間をおいて再比較してください。':e.status===401||e.status===403?'ログインを確認してから再比較してください。':e.status===422?'通常GLの技・種族の重複を確認してください。':'未計算。記録・編成と接続を確認してください。自動再送はしません。';}
   finally{run.disabled=false;}
  };
 };
}
