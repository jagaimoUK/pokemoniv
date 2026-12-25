// Explicit, hypothetical selections only. No changes to the practice answer or the tournament record.
// Regional and other alternate art IDs from PokeAPI pokemon.csv, blob a425fe0f.
const LINE_FORMS={
 "aegislash_blade": 10026,
 "arcanine_hisuian": 10230,
 "articuno_galarian": 10169,
 "avalugg_hisuian": 10243,
 "basculegion_female": 10248,
 "braviary_hisuian": 10240,
 "calyrex_ice_rider": 10193,
 "castform_rainy": 10014,
 "castform_snowy": 10015,
 "castform_sunny": 10013,
 "corsola_galarian": 10173,
 "cramorant_gorging": 10183,
 "cramorant_gulping": 10182,
 "darmanitan_galarian_standard": 10177,
 "darmanitan_galarian_zen": 10178,
 "darmanitan_zen": 10017,
 "darumaka_galarian": 10176,
 "decidueye_hisuian": 10244,
 "deoxys_attack": 10001,
 "deoxys_defense": 10002,
 "deoxys_speed": 10003,
 "dialga_origin": 10245,
 "diglett_alolan": 10105,
 "dugtrio_alolan": 10106,
 "eiscue_noice": 10185,
 "electrode_hisuian": 10232,
 "enamorus_therian": 10249,
 "eternatus_eternamax": 10190,
 "exeggutor_alolan": 10114,
 "farfetchd_galarian": 10166,
 "geodude_alolan": 10109,
 "giratina_origin": 10007,
 "golem_alolan": 10111,
 "goodra_hisuian": 10242,
 "gourgeist_large": 10031,
 "gourgeist_small": 10030,
 "gourgeist_super": 10032,
 "graveler_alolan": 10110,
 "grimer_alolan": 10112,
 "groudon_primal": 10078,
 "growlithe_hisuian": 10229,
 "hoopa_unbound": 10086,
 "indeedee_female": 10186,
 "keldeo_resolute": 10024,
 "kyogre_primal": 10077,
 "kyurem_black": 10022,
 "kyurem_white": 10023,
 "landorus_therian": 10021,
 "lilligant_hisuian": 10237,
 "linoone_galarian": 10175,
 "lycanroc_dusk": 10152,
 "lycanroc_midnight": 10126,
 "marowak_alolan": 10115,
 "maushold_family_of_three": 10257,
 "meloetta_pirouette": 10018,
 "meowstic_female": 10025,
 "meowth_alolan": 10107,
 "meowth_galarian": 10161,
 "mimikyu_busted": 10143,
 "moltres_galarian": 10171,
 "morpeko_hangry": 10187,
 "mr_mime_galarian": 10168,
 "muk_alolan": 10113,
 "necrozma_ultra": 10157,
 "ninetales_alolan": 10104,
 "oinkologne_female": 10254,
 "oricorio_pau": 10124,
 "oricorio_pom_pom": 10123,
 "oricorio_sensu": 10125,
 "palafin_hero": 10256,
 "palkia_origin": 10246,
 "persian_alolan": 10108,
 "pikachu_libre": 10084,
 "pikachu_pop_star": 10082,
 "pikachu_rock_star": 10080,
 "ponyta_galarian": 10162,
 "pumpkaboo_large": 10028,
 "pumpkaboo_small": 10027,
 "pumpkaboo_super": 10029,
 "qwilfish_hisuian": 10234,
 "raichu_alolan": 10100,
 "rapidash_galarian": 10163,
 "raticate_alolan": 10092,
 "rattata_alolan": 10091,
 "rotom_fan": 10011,
 "rotom_frost": 10010,
 "rotom_heat": 10008,
 "rotom_mow": 10012,
 "rotom_wash": 10009,
 "samurott_hisuian": 10236,
 "sandshrew_alolan": 10101,
 "sandslash_alolan": 10102,
 "shaymin_sky": 10006,
 "sliggoo_hisuian": 10241,
 "slowbro_galarian": 10165,
 "slowking_galarian": 10172,
 "slowpoke_galarian": 10164,
 "sneasel_hisuian": 10235,
 "stunfisk_galarian": 10180,
 "tatsugiri_droopy": 10258,
 "tatsugiri_stretchy": 10259,
 "thundurus_therian": 10020,
 "tornadus_therian": 10019,
 "toxtricity_low_key": 10184,
 "typhlosion_hisuian": 10233,
 "urshifu_rapid_strike": 10191,
 "voltorb_hisuian": 10231,
 "vulpix_alolan": 10103,
 "weezing_galarian": 10167,
 "wishiwashi_school": 10127,
 "wooper_paldean": 10253,
 "wormadam_sandy": 10004,
 "wormadam_trash": 10005,
 "yamask_galarian": 10179,
 "zapdos_galarian": 10170,
 "zigzagoon_galarian": 10174,
 "zoroark_hisuian": 10239,
 "zorua_hisuian": 10238,
 "zygarde_10": 10181,
 "zygarde_complete": 10120
};
function lineArtId(id){
 const plain=id.replace(/_shadow-shadow$/,'_shadow').replace(/_shadow$/,'');
 return LINE_FORMS[plain]||catalog[id]?.dex||catalog[plain]?.dex;
}
let winningSession=null;
function closeWinningLines(){
 if(!winningSession)return;
 clearInterval(winningSession.timer);
 winningSession=null;
 const box=$('winningLines');box.replaceChildren();box.hidden=true;
 aiSpectatorController?.dispose();$('aiSpectator').hidden=true;$('aiSpectator').replaceChildren();
}
function winningButton(text,click){
 const b=node('button',text);b.type='button';b.onclick=click;return b;
}
function lineName(id){
 return partyDisplay(id).replace('(ガラル)','(G)').replace('(シャドウ)','(S)').replace(/^シャドウ/,'S ');
}
function winningPortrait(id){
 const img=node('img');img.alt='';img.width=62;img.height=62;
 img.dataset.portrait=id;
 const src=winningSession?.pictures[id];
 if(src)img.src=src;else img.hidden=true;
 return img;
}
function openWinningLines({source=null,opponents=null,members=null,current=()=>true,picked=[]}={}){
 if(activeJob||startPending)return;
 const box=$('winningLines');
 const revision=inputRevision;
 function request(){
  const mine=members??getMon();validatePartyAnalysisMembers(mine);
  const theirs=source?aiSpectatorRegisteredRows(source,registeredSelectionOpponents(source)):opponents??partyRosterRows('enemy');
  return aiSpectatorRequest(mine,theirs,partyRulePayload());
 }
 let initial;
 try{initial=request()}catch(e){status(e.message);return}
 closeWinningLines();
 aiSpectatorController?.dispose();$('aiSpectator').hidden=true;$('aiSpectator').replaceChildren();
 const stamp=JSON.stringify(initial),sides=[initial.members,initial.opponents],slots=[picked.slice(),[]];
 const session={pictures:{},sequence:0};
 winningSession=session;
 const valid=()=>{
  try{return winningSession===session&&revision===inputRevision&&current()&&stamp===JSON.stringify(request())}
  catch(_){return false}
 };
 session.timer=setInterval(()=>{if(!valid()&&winningSession===session)closeWinningLines()},750);
 box.hidden=false;box.oninput=box.onchange=e=>e.stopPropagation();
 const picks=node('div'),result=node('div'),help=node('p','先発から順に選んでください。選んだポケモンをもう一度押すと外せます。');
 const start=winningButton('この選出で勝ち筋を比べる',async()=>{
  if(activeJob||startPending||!valid()||slots.some(s=>s.length!==3))return;
  resetResult();const sequence=session.sequence;
  start.disabled=true;
  const fixed=slots.map(s=>[s[0],...s.slice(1).sort((a,b)=>a-b)]);
  await wrap('spectator',false,false,null,opponents,source,null,false,{
   fixedSlots:fixed,spectatorMembers:members,selectionUnchanged:()=>sequence===session.sequence&&valid()});
  if(winningSession===session)start.disabled=slots.some(s=>s.length!==3);
 });
 function resetResult(){
  session.sequence++;
  result.replaceChildren();
  aiSpectatorController?.dispose();$('aiSpectator').hidden=true;$('aiSpectator').replaceChildren();
 }
 const reset=winningButton('選択を解除',()=>{slots.forEach(a=>a.length=0);resetResult();draw()});
 function draw(){
  picks.replaceChildren();
  sides.forEach((side,i)=>{
   const selected=slots[i],grid=node('div',null,'line-grid');
   picks.append(node('h4',(i?'相手の想定':'自分の選出')+'　'+selected.length+'/3'),grid);
   for(const [j,card] of side.entries()){
    const pos=selected.indexOf(j);
    const btn=winningButton('',()=>{
     if(!valid()){closeWinningLines();return}
     if(pos>=0)selected.splice(pos,1);else if(selected.length<3)selected.push(j);
     resetResult();draw();
    });
    btn.setAttribute('aria-pressed',String(pos>=0));
    btn.disabled=pos<0&&selected.length===3;
    btn.append(node('small',pos<0?'未選択':pos===0?'先発':'後続'),winningPortrait(card.species),
     node('strong',lineName(card.species)));
    if(card.cp)btn.append(node('small','CP '+card.cp));
    btn.append(node('small',[card.fast,card.charged1,card.charged2].filter(Boolean).map(m=>partyMoveLabel(m)).join('・')));
    grid.append(btn);
   }
  });
  start.disabled=slots.some(s=>s.length!==3);
 }
 session.result=result;
 box.replaceChildren(node('h3','勝ち筋を比べる'),help,picks,reset,start,result);
 draw();
 box.scrollIntoView({block:'start'});
 // Fetch only from our authenticated local catalogue. No calls to third-party image hosts.
 const species=sides.flat().map(c=>c.species);
 const ids=[...new Set(species.map(lineArtId).filter(Number.isInteger))];
 if(!ids.length)return;
 api('party/portraits',{ids}).then(({pictures})=>{
  if(winningSession!==session||!pictures)return;
  session.pictures=Object.fromEntries(species.map(id=>[id,pictures[lineArtId(id)]]));
  for(const img of box.querySelectorAll('img[data-portrait]')){
   const src=session.pictures[img.dataset.portrait];if(src){img.src=src;img.hidden=false}
  }
 }).catch(()=>{}); // The name remains usable if the local illustration is unavailable.
}

const LINE_INTENTS={standard:'標準',hold:'ゲージ技を遅らせる',save_shield:'最初の盾を温存',stay:'居座る',catch:'交代で受ける',sacrifice:'低HPで盾や交代を残す',farm:'起点を作る'};
function lineScore(c){
 return c.wins+'勝 '+c.losses+'敗 '+c.draws+'分'+(c.unresolved?'・未決着 '+c.unresolved:'')+
  '（'+c.tested+'/'+c.expected+'通り、異なる手順 '+c.unique+'）';
}
function lineAction(action,actor,side){
 const row=side.find(v=>v.species===actor);
 if(action.startsWith('switch_'))return partyDisplay(side[Number(action.slice(7))].species)+'へ交代';
 if(action.startsWith('charge_'))return partyMoveLabel(row['charged'+(Number(action.slice(7))+1)]);
 return ({shield_yes:'盾を使う',shield_no:'盾を残す',wait:'待つ',fast:partyMoveLabel(row.fast)})[action]||action;
}
function winningOutcome(outcome){
 return ({self_ko_win:'WIN',opponent_ko_win:'LOSE',simultaneous_ko:'DRAW'})[outcome]||AI_SPECTATOR_OUTCOMES[outcome];
}
function validateWinningLines(r,request){
 const teams=validateAiSpectatorResult(r);
 for(const [i,side] of [request.members,request.opponents].entries()){
  const ids=request.fixed_slots[i].map(slot=>side[slot].species.replace(/_shadow-shadow$/,'_shadow'));
  if(ids.some((id,j)=>id!==teams[i][j]||id!==r.selection[i?'opponent':'own'][j].species))
   throw Error('固定した選出と計算結果が一致しません。');
 }
 if(r.practice){
  const p=aiSpectatorPractice(r,teams);
  if(!p||[p.own_members,p.opponent_members].some((side,i)=>side.some((row,j)=>{
   const actual=r.selection[i?'opponent':'own'][j];
   return row.level_override!==actual.level||['fast','charged1','charged2','atk','def','hp'].some(k=>row[k]!==actual[k]);
  })))throw Error('練習に渡す個体と対戦結果が一致しません。');
 }
 const data=r.comparison;
 if(!data||!Array.isArray(data.branches)||data.branches.length>4||!Array.isArray(data.profile)||!data.profile.length)
  throw Error('勝ち筋の比較を確認できません。');
 for(const row of [data.total,...data.profile,...data.probes.map(p=>p.counts)]){
  const fields=['wins','losses','draws','unresolved','unique','tested','expected'];
  if(fields.some(k=>!Number.isInteger(row[k])||row[k]<0)||row.unique>row.tested||row.tested>row.expected||
    row.wins+row.losses+row.draws+row.unresolved!==row.tested)throw Error('比較件数が一致しません。');
 }
 if(data.total.tested!==data.profile.reduce((n,p)=>n+p.tested,0))throw Error('方針ごとの件数を確認できません。');
 for(const alt of data.branches){
  const ids=validateAiSpectatorResult({...r,outcome:alt.outcome,frames:alt.frames}),c=alt.change;
  if(JSON.stringify(ids)!==JSON.stringify(teams)||!Number.isInteger(c.step)||c.step<1||!alt.frames[c.step]||
     c.turn!==alt.frames[c.step-1].turn||!teams[c.side]?.includes(c.actor)||
     !c.legal.includes(c.action)||!c.legal.includes(c.before)||![0,1].includes(c.side))
   throw Error('分岐した対戦の条件を確認できません。');
 }
}
function showWinningLines(r,handoff){
 validateWinningLines(r,handoff.request);
 const root=winningSession.result,data=r.comparison,records=[{kind:'standard',intent:'standard',frames:r.frames,outcome:r.outcome},...data.branches];
 const labels={standard:'標準',alternative:'別の勝ち筋',counter:'相手の反撃',answer:'見て応じる',recounter:'相手の再反撃'};
 const nav=node('div',null,'line-tabs'),panel=node('div'),details=node('details');
 details.append(node('summary','方針ごとの成績と個体条件'),node('p','自分の方針ごとに、相手も同じ7方針を試します。条件が合うときだけ1回、標準の手を変えます。'));
 for(const p of data.profile)details.append(node('p',LINE_INTENTS[p.intent]+'　'+lineScore(p)));
 details.append(node('p','全体で異なる手順は'+data.total.unique+'件。各方針の勝ち数には同じ手順を含みます。'));
 for(const [i,side] of [r.selection.own,r.selection.opponent].entries()){
  details.append(node('h4',i?'相手':'自分'));
  for(const p of side)details.append(node('p',partyDisplay(p.species)+'　CP'+p.cp+'　'+p.atk+'/'+p.def+'/'+p.hp+'　PL'+p.level+
    (p.cp_candidate_count?'（CP一致 '+p.cp_candidate_count+'候補のうち代表1件）':p.iv_assumption==='default'?'（既定の個体値）':'')));
 }
 details.append(node('p','盾各2枚、全快、ゲージ0。乱数 '+r.seed+'。比較 '+(data.elapsed_ms/1000).toFixed(2)+'秒。'));
 root.replaceChildren(node('h3','勝ち筋を比べる'),node('p','同じ6体での試算です。CPだけが分かる場合は代表個体1件を使い、全候補は試しません。実戦勝率や最善手の保証はありません。'),nav,panel,details);
 function draw(index){
  if(!handoff.inputsStillMatch())return;
  const trial=records[index],split=trial.change;
  const frame=trial.frames.at(-1);
  Array.from(nav.children).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===index)));
  panel.replaceChildren();
  const outcome=node('h3',winningOutcome(trial.outcome)+'　自分から見た結果');
  outcome.setAttribute('role','status');panel.append(outcome);
  for(const [i,s] of frame.state.sides.entries()){
   const grid=node('div',null,'line-grid');
   panel.append(node('h4',(i?'相手':'自分')+'　残り'+s.team.filter(m=>m.hp>0).length+'体'),grid);
   for(const [j,m] of s.team.entries()){
    const item=node('div',null,'line-card');
    item.append(winningPortrait(m.species),node('strong',lineName(m.species)),node('small',j?'後続':'先発'));
    if(m.hp===0){item.classList.add('line-down');item.append(node('b','ダウン'))}
    else for(const [label,v,max] of [['HP',m.hp,m.max_hp],['ゲージ',m.energy_points,100]]){
     const meter=node('progress');meter.max=max;meter.value=v;meter.setAttribute('aria-label',(i?'相手':'自分')+'の'+partyDisplay(m.species)+' '+label);
     item.append(node('small',label+' '+v+'/'+max),meter);
    }
    grid.append(item);
   }
  }
  if(split){
   const team=r.selection[split.side?'opponent':'own'];
   const name=a=>lineAction(a,split.actor,team);
   panel.append(node('p','T'+split.turn+'　'+(split.side?'相手':'自分')+'の'+partyDisplay(split.actor)+'が「'+name(split.before)+'」から「'+name(split.action)+'」に変更。'));
   const info=node('details');
   info.append(node('summary','この時点で選べた手'),node('p','対面 '+partyDisplay(split.target)+' ／ HP '+split.hp+'・ゲージ '+split.energy+'・盾 '+split.shields+'枚'),node('p',split.legal.map(name).join('、')));
   panel.append(info);
  }
  const profile=data.profile.find(p=>p.intent===trial.intent);
  if(!split||trial.kind==='alternative'&&trial.intent!=='standard')
   panel.append(node('p','自分は「'+LINE_INTENTS[profile.intent]+'」で固定。相手の方針を変えると '+lineScore(profile)));
  // A standard win can have both a failed alternative search and a counter.
  const counterParent=records.some(b=>b.kind==='alternative')?'alternative':'standard';
  const parents={alternative:'standard',counter:counterParent,answer:'counter',recounter:'answer'};
  for(const {kind,counts} of data.probes){
   if(parents[kind]!==trial.kind)continue;
   const mine=kind==='answer'||kind==='alternative';
   panel.append(node('p',(mine?'自分':'相手')+'が一手を変えた場合（自分の成績）　'+lineScore(counts)));
   if(records.some(b=>b.kind===kind))continue;
   if((mine?counts.wins:counts.losses)>0){
    panel.append(node('p',labels[kind]+'は見つかりましたが、再生できません。'));
   }else if(!counts.expected){
    panel.append(node('p',(mine?'自分':'相手')+'が変更できる手はありませんでした。'));
   }else if(counts.tested===counts.expected&&!counts.unresolved){
    panel.append(node('p',mine?'試した範囲に別の勝ち筋はありません。':'試した範囲で逆転は見つかりませんでした。'));
   }
  }
  if(data.limited)panel.append(node('p','計算や出力の上限により、一部の手を検証・再生できない場合があります。'));
  const replay={...r,frames:trial.frames,outcome:trial.outcome};
  const controls=node('div',null,'tools');
  controls.append(winningButton(split?'変更直前から見る':'最初から見る',()=>{
   if(!handoff.inputsStillMatch())return;
   aiSpectatorController?.seek(split?split.step-1:0);
   $('aiSpectator').scrollIntoView({block:'start'});
  }));
  const teams=frame.state.sides.map(s=>s.team.map(m=>m.species));
  const training=aiSpectatorPractice(r,teams);
  if(training){
   const practice=selectionPracticeLaunchPayload(controls,'この3体で最初から練習',handoff,training,()=>panel.contains(controls));
   if(practice)controls.append(practice);
  }
  panel.append(controls);
  showAiSpectator(replay,{...handoff,fixed:true,at:split?split.step-1:0});
 }
 records.forEach((trial,i)=>nav.append(winningButton((i+1)+'　'+labels[trial.kind],()=>draw(i))));
 draw(0);root.scrollIntoView({block:'start'});
}
