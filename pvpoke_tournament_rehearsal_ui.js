function setupTournamentRehearsal(){
 const anchor=$('tournamentRegistry');
 if(!anchor||typeof anchor.before!=='function')return;
 const panel=node('section'),title=node('h3','大会のおすすめ練習'),button=node('button','大会一覧を読む');
 const label=node('label','大会：'),event=node('select'),status=node('p'),cards=node('div');
 button.id='selectionTournamentSources';
 panel.setAttribute('aria-label','大会のおすすめ練習');status.setAttribute('role','status');
 button.type='button';event.disabled=true;label.append(event);
 panel.append(title,button,label,status,cards);if($('tourStepPractice'))$('tourStepPractice').append(panel);else anchor.before(panel);
 let revision=0,launchRevision=0;
 const endpoint=(operation,args={})=>api('tournament-analysis',{operation,...args});
 const blank=()=>new Option('選択してください','');
 const message=(error,fallback)=>[401,403].includes(error?.status)?
  '大会記録の認証を確認できません。普段の接続キーで厳選アプリに入り直してから、もう一度お試しください。':
  error?.status===429?'操作が集中しました。少し待ってからお試しください。':fallback;
 const names=(rows)=>rows.map(s=>s?partyDisplay(s):'不明').join('・');
 const sample=s=>'勝ち '+s.wins+'・負け '+s.losses+'・引分 '+s.draws+'（結果判明 '+s.result_known+'/'+s.games+' 試合）';
 button.addEventListener('click',async()=>{
  const version=++revision;button.disabled=true;event.disabled=true;event.replaceChildren(blank());
  cards.replaceChildren();status.textContent='記録を読み込み中…';
  try{
   const r=await endpoint('rehearsal-events');
   if(version!==revision)return;
   const byId=new Map((r.events||[]).map(row=>[row.event_id,row]));
   let unnamed=0;
   for(const id of r.event_ids){
    const row=byId.get(id);
    const title=row?.name?[row.name,row.date].filter(Boolean).join('｜'):'旧大会 '+(++unnamed)+'（大会名未記録）';
    event.append(new Option(title,id));
   }
   event.disabled=r.event_ids.length===0;
   status.textContent=r.event_ids.length?(r.has_more?'先頭100件です。大会を選んでください。':'大会を選んでください。'):
    '大会ID付きで登録した試合がありません。';
  }catch(e){if(version===revision)status.textContent=message(e,'大会を読み込めませんでした。');}
  finally{button.disabled=false;}
 });
 event.addEventListener('change',async()=>{
  const version=++revision,id=event.value;cards.replaceChildren();
  if(!id){status.textContent='大会を選んでください。';return;}
  status.textContent='登録済みの観測を集計中…';
  const current=()=>version===revision&&event.value===id&&panel.isConnected;
  try{
   const r=await endpoint('rehearsal-read',{event_id:id});
   if(!current()||r.event_id!==id)return;
   status.textContent=sample(r.sample)+'。セット・試合番号が未確定の '+r.unassigned_rows+
    ' 行と、照合できなかった '+r.unverified+' 件は集計外です。';
   for(const [i,row] of r.tasks.entries()){
    const card=node('article'),headline=node('h4','課題 '+(i+1)+'：敗戦を記録した相手を練習');
    card.append(headline,node('p',sample(row.sample)),node('p','相手の登録6体：'+names(row.opponent_members.map(s=>s.species))),
     node('p',row.opponent_lead?'観測された先発：'+names([row.opponent_lead])+'。控え：'+names(row.opponent_bench_unordered)+'（順番不明）':
      '先発・控えの順番は不明です。'),
     node('p','改善選出：未計算。試合を再現した結果ではありません。'));
    if(row.selection_practice_ready){
     const act=node('button','この相手で選出を練習');act.type='button';
     act.onclick=async()=>{
      if(!current()||act.disabled)return;
      const attempt=++launchRevision;
      const launchCurrent=()=>current()&&attempt===launchRevision;
      act.disabled=true;
      try{
       if(!await launchTournamentRehearsalRoster(row,launchCurrent)&&launchCurrent())
        status.textContent='選出練習を開けませんでした。ほかの計算が終わってから試してください。';
      }catch(e){if(launchCurrent())status.textContent=message(e,e?.message||'選出練習を開けませんでした。');}
      finally{if(current())act.disabled=false;}
     };
     card.append(act);
    }else card.append(node('p','選出練習に必要な技構成が未確定です。'));
    cards.append(card);
   }
   if(!r.tasks.length)cards.append(node('p','登録済みで確認できた課題はありません。'));
  }catch(e){if(current())status.textContent=message(e,'大会の記録を集計できませんでした。');}
 });
}
setupTournamentRehearsal();
