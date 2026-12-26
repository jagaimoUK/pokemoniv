// Retrospective only. Keep the saved-record picker in charge of credentials and revisions.
function tournamentBo3(options){
 const changes={same:'同じ3体・同じ先発',lead:'同じ3体・先発変更',same_set:'同じ3体・先発不明',swap1:'1体入替',swap2:'2体入替',swap3:'3体入替',unknown:'変化不明',return:'G1の3体に復帰'};
 const tags={ABB:'ABB',XAB:'XAB',ACC:'ACC',stable:'安定先発',back:'強い後続',lure:'誘導',counter_lure:'逆誘導',counter_lead:'先発対策',adapt:'前戦への対応'};
 const regions={unknown:'地域不明',domestic:'国内',overseas:'海外'};
 const reasons={partial:'一部だけ選択',mixed_event:'大会が不一致',draw:'G1引分',g1_missing:'G1の勝敗不明',
  after_sweep:'2連勝後にG3あり',unresolved_g2:'G2未決でG3あり',invalid:'記録の不整合',duplicate_time:'同一動画・同一時刻',region:'地域の対象外',date:'期間外',undated:'日付不明'};
 const button=(text,action,cls)=>{
  const b=node('button',text,cls);b.type='button';b.onclick=()=>action(b);return b;
 };
 const details=(title,cls)=>{const d=node('details',null,cls);d.append(node('summary',title));return d;};
 const field=(host,title,input)=>{const label=node('label',title);label.append(input);host.append(label);return input;};
 const choice=(host,title,items)=>{
  const select=field(host,title,node('select'));
  for(const [value,label] of Object.entries(items))select.append(new Option(label,value));
  return select;
 };
 const percent=n=>(n*100).toFixed(1)+'%';
 const stat=(title,x)=>{
  const p=node('p',title+'　'+(x.n?x.k+'/'+x.n+'（'+percent(x.rate)+'）':'— '+(x.r?'確認できた件数なし':'対象なし')));
  if(x.n){
   const bar=node('span');bar.setAttribute('aria-hidden','true');
   Object.assign(bar.style,{display:'block',margin:'5px 0',height:'6px',background:'currentColor',
    opacity:'.75',width:percent(x.high-x.low),marginLeft:percent(x.low)});
   p.append(bar,node('small','参考95%区間 '+percent(x.low)+'〜'+percent(x.high)));
  }
  if(x.draws)p.append(node('br'),node('small','引分・2勝未達の確定分 '+x.draws+'件を分母から除外'));
  if(x.u)p.append(node('br'),node('small','対象 '+x.r+'・不明 '+x.u+'件を含めた範囲 '+percent(x.worst)+'〜'+percent(x.best)));
  for(const [key,label] of [['by_event','大会'],['by_opponent','相手']]){
   const span=x[key];if(!span)continue;
   p.append(node('br'),node('small',label+span.groups+(key==='by_event'?'件から1大会':'人から1人')+'ずつ除いた割合 '+percent(span.low)+'〜'+percent(span.high)));
  }
  return p;
 };
 const panel=node('section');panel.id='tourBo3Report';panel.tabIndex=-1;
 panel.style.overflowWrap='anywhere';
 const run=button('BO3の選出変化を見る',()=>options.run());run.id='tourBo3';
 const scope=node('div',null,'tour-controls');
 const region=choice(scope,'大会の地域',{'':'すべて',...regions});
 const dates=details('期間を絞る');
 const start=field(dates,'開始日',node('input')),end=field(dates,'終了日',node('input'));
 start.type=end.type='date';
 dates.append(node('p','対戦日がなければ大会の開催日を使います。どちらも不明なセットは期間指定時に除きます。','note'));
 scope.append(dates,run);
 const clear=()=>{panel.replaceChildren();panel.hidden=true;};
 region.onchange=start.oninput=end.oninput=clear;clear();
 function edit(host,g){
  const note=g.note||{};
  const form=details('YouTubeの時刻・地域・戦術を記録','bo3-edit');
  host.append(form);
  form.ontoggle=()=>{
   if(!form.open||form.children.length>1)return;
   form.append(node('p','URLから動画IDだけを保存します。開始秒は別に指定してください。動画は取得しません。'));
   const url=field(form,'YouTube URL（任意）',node('input'));
   url.type='url';url.autocomplete='off';url.value=note.video_id?'https://www.youtube.com/watch?v='+note.video_id:'';
   const time=field(form,'開始秒',node('input'));time.type='number';time.min='0';time.max='86399';time.value=note.seconds??'';
   const place=choice(form,'大会の地域（セット共通）',regions);place.value=note.region||'unknown';
   form.append(node('p','戦術は振り返りの仮説です。複数選べます。'));
   const read={};
   for(const [key,label] of [['own','自分'],['enemy','相手']]){
    const section=details(label+'の戦術');form.append(section);
    section.append(node('p','確認できた項目だけ選びます。未確認の項目はその割合に含めません。'));
    const inputs=Object.entries(tags).map(([tag,title])=>{
     const input=choice(section,title,{'':'未確認',yes:'該当',no:'非該当'});
     input.dataset.tag=tag;
     const value=note[key]?.[tag];
     input.value=value==null?'':value?'yes':'no';
     return input;
    });
    read[key]=()=>{
     const checked=inputs.filter(x=>x.value);
     return checked.length?Object.fromEntries(checked.map(x=>[x.dataset.tag,x.value==='yes'])):null;
    };
   }
   const error=node('p');error.setAttribute('role','status');
   url.oninput=time.oninput=()=>{error.textContent='';};
   form.append(error,button('この試合に保存',()=>{
    const canonical=videoStreamUrl(url.value),seconds=time.valueAsNumber;
    if((url.value.trim()&&!canonical)||(canonical&&(!Number.isInteger(seconds)||seconds<0||seconds>=86400))||
       (!canonical&&time.value!=='')){
     error.textContent='YouTubeの動画URLと開始秒（0〜86399）を両方入力してください。';return;
    }
    options.run({ref:g.ref,material:{basis:g.basis,note:{video_id:canonical?new URL(canonical).searchParams.get('v'):null,
     seconds:canonical?seconds:null,region:place.value,own:read.own(),enemy:read.enemy()}}});
   },'bo3-save'));
   if(g.note)form.append(button('この試合の時刻・地域・戦術を解除',()=>options.run({ref:g.ref,material:null})));
  };
 }
 function card(s){
  const noWinner=s.final==='draw';
  const score=noWinner?'2勝なし':s.g2.result==='draw'?(s.final?'2勝・1分':'G2引分'):s.final?(s.g3?s.final===s.g1?'2–1':'1–2':'2–0'):s.g3?'1–1 → 未確定':'未確定';
  const final=noWinner?'勝者未決':s.final?'セット勝者 '+(s.final==='own'?'自分':'相手'):'セット未確定';
  const d=details(options.caption(s.games[0].ref)+' ｜ '+regions[s.region]+' ｜ G1勝者 '+(s.g1==='own'?'自分':'相手')+' '+score+' ｜ '+final,'bo3-set');
  d.ontoggle=()=>{
   if(!d.open||d.children.length>1)return;
   for(const g of s.games){
    const box=node('article');
    box.append(node('strong','G'+g.game+' ｜ '+({win:'自分の勝ち',loss:'相手の勝ち',draw:'引分'}[g.outcome]||'勝敗不明')),
     node('p',(g.source==='pgtm'?'PGTM・表示順は不使用':'大会記録')+(g.corrected?'・訂正あり':''),'note'));
    for(const key of ['own','enemy']){
     const team=g[key],rest=team.picks.filter(x=>x!==team.lead).map(options.display);
     const label=key==='own'?'自分':'相手',view=key===s.g1?'winner':'loser';
     const t=s['g'+g.game]?.[view];
     box.append(node('strong',label+(t?' ｜ '+changes[t.change]+(t.restored?'・復帰':''):'')),
      node('p','先発 '+(team.lead?options.display(team.lead):'不明')+' ／ '+(team.lead?'控え':'確認した選出')+'（順不同） '+(rest.join('・')||'不明')+(team.picks.length<3?'（情報不足）':'')));
     if(g.note?.[key]){
      for(const state of [true,false]){
       const names=Object.keys(tags).filter(k=>g.note[key][k]===state).map(k=>tags[k]);
       if(names.length)box.append(node('p',(state?'仮説　':'非該当　')+names.join('・')));
      }
     }
    }
    if(g.note?.video_id){
     const a=node('a','YouTubeで見る（'+g.note.seconds+'秒から）');
     a.href='https://www.youtube.com/watch?v='+g.note.video_id+'&t='+g.note.seconds+'s';
     a.target='_blank';a.rel='noopener noreferrer';box.append(a);
    }
    if(g.stale)box.append(node('p','試合の訂正後は戦術を再確認してください。訂正前の仮説は集計から外しました。'));
    edit(box,g);
    const controls=node('div',null,'tour-controls');
    controls.append(button('記録を確認・訂正',b=>options.review(g.ref,b),'bo3-review'),
     button('先発と控えの役割を試算',b=>options.review(g.ref,b,true),'bo3-roles'),
     button('録画を確認',()=>options.video(g.ref,g.note),'bo3-video'),
     button('選出を練習',b=>options.practice(g.ref,b),'bo3-practice'));
    box.append(controls);d.append(box);
   }
  };
  return d;
 }
 function render(data,saved){
  clear();panel.hidden=false;
  panel.append(node('h4',(saved?'保存しました。':'')+'BO3の選出変化 ｜ '+data.sets.length+'セット'),
   node('p',region.selectedOptions[0].text+(start.value||end.value?' ｜ '+start.value+'〜'+end.value:'')+'・相手 '+data.opponents+'人・大会 '+data.events+'件（未設定 '+data.no_event+'セット）'));
  if(data.sets.some(s=>s.games.some(g=>g.stale)))panel.append(node('p','訂正後に戦術の再確認が必要な試合があります。戦術別の集計から外しました。'));
  const skip=Object.entries(data.excluded).map(([k,n])=>reasons[k]+' '+n+'セット');
  if(data.unassigned)skip.push('セット未確定 '+data.unassigned+'試合');
  if(skip.length)panel.append(node('p','集計から除外　'+skip.join(' ／ ')));
  if(data.conflicts.length){
   const fix=details('同じ動画時刻の記録を確認・訂正');
   for(const s of data.conflicts)fix.append(card(s));panel.append(fix);
  }
  if(!data.sets.length){panel.append(node('p','G1の勝敗が分かるセットを、試合を省かずに選んでください。'));return;}
  const caveats=details('集計方法と読み方');
  caveats.append(node('p','記録上の勝ち数または該当数 K ／ 確認できた数 N。対象 R のうち不明 U＝R−N は分母から除き、全件を含む最小〜最大も示します。引分は欠測と区別し、勝敗の割合から除きます。G2が引分でも3戦で2勝すればセット勝ちに含め、1勝1敗からのG3には含めません。選出頻度の分母は条件ごとに異なります。一部しか見えなくても、その条件に当てはまらないと分かれば分母に含めます。割合の合計は100%にならない場合があります。'),
   node('p','棒は独立を仮定したWilsonの95%区間です。双方は同一セットで、同じ選手や大会の繰り返しもあり、区間は参考値です。各分母に複数の大会や相手がある場合は、1大会・1人ずつ除いたときの割合の幅も示します。大会が未設定なら大会別の幅は出しません。相手の強さ・地域・時期・ルール・配信や記録の偏りは未調整です。'),
   node('p','選択した記録での探索的な比較です。多数の区分を比べると偶然の差も出ます。最善手や因果、実戦全体の勝率は判断できません。後の大会・別選手での検証は別に必要です。別登録の重複は元の記録で確認してください。地域は同じセットで一致した指定を使い、指定なし・矛盾は不明です。'));
  panel.append(node('p','同じセットを両側から見た記録です。試算は含みません。勝率の差は参考値です。','note'),caveats);
  for(const stage of ['g2','g3']){
   const group=data[stage],second=stage==='g2',total=group.winner.overall.count;
   const block=details((second?'1勝後のG2':'1勝1敗からのG3')+' ｜ '+total+'セット','bo3-'+stage);
   block.open=second;panel.append(block);
   if(!total)continue;
   const missing=data.sets.filter(s=>s[stage]&&!s.games.some(g=>g.game===(second?2:3))).length;
   block.append(node('p',(second?'G1からG2':'G2からG3')+'への変化 ｜ 試合記録なし '+missing+'件・引分 '+group.draws+'件'));
   const examples=(host,subset)=>{
    const list=details('勝ち例・負け例と未確定の記録（'+subset.length+'）','bo3-examples');
    list.ontoggle=()=>{
     if(!list.open||list.children.length>1)return;
     for(const [title,win] of [['G1勝者が勝利',true],['G1敗者が勝利',false],['引分','draw'],['未確定',null]]){
      const cases=subset.filter(s=>(s[stage].result==='draw'?'draw':s[stage].result?s[stage].result===s.g1:null)===win);
      list.append(node('p',stage.toUpperCase()+' ｜ '+title+' '+cases.length+'件'));
      for(const s of cases)list.append(card(s));
     }
    };
    host.append(list);
   };
   for(const view of ['winner','loser']){
    const record=group[view],label=view==='winner'?'G1勝者':'G1敗者';
    const title=second?(view==='winner'?'2–0の勝ち切り':'1–1への追いつき'):'G3勝利';
    const scores=(host,row)=>{
     host.append(stat(title,row.win));
     if(second)host.append(stat('最終セット勝利',row.final));
    };
    const section=node('article');block.append(section);section.append(node('strong',label));
    scores(section,record.overall);
    const show=(host,text,row,match)=>{
     if(!row.count){
      if(row.frequency?.r)host.append(stat(text+'　0件',row.frequency));
      else host.append(node('p',text+'　0件'));
      return;
     }
     const entry=details(text+' ｜ '+row.count+'件・'+title+' '+(row.win.n?row.win.k+'/'+row.win.n:row.win.draws===row.count?'引分':'未確定'),'bo3-row');
     if(row.frequency)entry.append(stat('選出頻度',row.frequency));
     scores(entry,row);examples(entry,data.sets.filter(s=>s[stage]&&match(s[stage][view])));host.append(entry);
    };
    const breakdown=details(label+'の選出別');section.append(breakdown);
    for(const [k,row] of Object.entries(record.rows))
     show(breakdown,changes[k],row,t=>k==='return'?t.restored:t.change===k);
    breakdown.append(node('p','頻度はその条件に該当するか判断できたセットでの割合です。先発不明は独立の区分にしています。'+
     (second?'':'復帰はG2で入れ替えてG1の3体に戻した内数です。'),'note'));
    const leads=details(label+'の先発別（入替数を問わず）');section.append(leads);
    leads.append(node('p','先発が片方でも不明なら、同じ先発があり得ないときだけ変更に含めます。ポケモン名は補いません。','note'));
    for(const [k,row] of Object.entries(record.leads))
     show(leads,{kept:'先発維持',changed:'先発変更',unknown:'先発不明'}[k],row,t=>t.lead===k);
    const labels=details(label+'の構築・戦術別（仮説）');section.append(labels);
    labels.append(node('p','手動の仮説ごとに該当と非該当を比較します。未確認は除きます。複数の仮説が重なるため、件数は合算できません。試算は集計に入りません。'));
    for(const [k,row] of Object.entries(record.labels)){
     const f=row.frequency;
     const group=details(tags[k]+' ｜ 該当 '+f.k+'件・非該当 '+(f.n-f.k)+'件・未確認 '+f.u+'件','bo3-tag');
     labels.append(group);
     if(!f.n){group.append(node('p','確認済みの記録がありません。'));continue;}
     show(group,'該当',row,t=>t.tags?.[k]===true);
     show(group,'非該当',row.negative,t=>t.tags?.[k]===false);
    }
   }
   const pairs=details('双方の組み合わせ ｜ G1勝者 × G1敗者','bo3-pairs');block.append(pairs);
   pairs.append(node('p','観測できた組み合わせをすべて表示します。他の組み合わせは確認できた例が0件です。片側だけで条件から外れる場合も、その条件の分母に含めます。'));
   for(const pair of group.pairs){
    const d=details(pair.changes.map(k=>changes[k]).join(' × ')+' ｜ '+pair.winner.count+'件');
    if(pair.winner.frequency)d.append(stat('組み合わせの頻度',pair.winner.frequency));
    for(const view of ['winner','loser']){
     d.append(stat((view==='winner'?'G1勝者':'G1敗者')+'の'+stage.toUpperCase()+'勝利',pair[view].win));
     if(second)d.append(stat((view==='winner'?'G1勝者':'G1敗者')+'のセット勝利',pair[view].final));
    }
    examples(d,data.sets.filter(s=>s[stage]&&['winner','loser'].every((v,i)=>s[stage][v].change===pair.changes[i])));
    pairs.append(d);
   }
   examples(block,data.sets.filter(s=>s[stage]));
  }
 }
 return {scope,run,panel,region,start,end,clear,render};
}
