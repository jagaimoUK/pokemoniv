/* Approved three-screen component; no live transport or automatic mount. */
function mountDracovizImport(root, actions={}) {
 if(!root||root.dataset.dracovizMounted)return;
 root.dataset.dracovizMounted='1';root.classList.add('dv-import');
 const d=root.ownerDocument,mk=(tag,txt,cls)=>{const e=d.createElement(tag);if(txt!==undefined)e.textContent=txt;if(cls)e.className=cls;return e;};
 const button=(txt,fn,disabled=false,cls='')=>{const b=mk('button',txt,cls);b.type='button';b.disabled=disabled;if(fn)b.addEventListener('click',fn);return b;};
 const title=txt=>mk('h2',txt), small=txt=>mk('p',txt,'dv-muted'), card=()=>mk('div',undefined,'dv-card'),can=n=>typeof actions[n]==='function';
 const alive=()=>root.isConnected&&(!can('isCurrent')||actions.isCurrent()===true);
 let epoch=0,view=null,saved=false,own=null,urlDraft='',busy=false,status,panel;
 function go(heading,sub,back,backLabel='大会分析へ戻る'){++epoch;busy=false;root.replaceChildren();if(back)root.append(button('‹ '+backLabel,back,false,'dv-back'));
   const h=title(heading);h.tabIndex=-1;root.append(h,small(sub));status=mk('p','','dv-status');status.setAttribute('role','status');panel=mk('div',undefined,'dv-panel');root.append(status,panel);root.scrollIntoView({block:'start'});h.focus({preventScroll:true});return panel;}
 function say(message){status.textContent=message;if(message)status.scrollIntoView({block:'nearest'});}
 async function run(fn,done,fail){if(!alive())return;if(busy){say('処理中です。');return;}busy=true;const at=epoch;panel.setAttribute('aria-busy','true');try{const x=await fn();if(at===epoch&&alive())await done(x);}catch{if(at===epoch&&alive())fail?.();}finally{if(at===epoch){busy=false;panel.removeAttribute('aria-busy');}}}
 function url(raw){try{const u=new URL(raw.trim());const m=/^\/en\/tournament\/([0-9a-f]{12})\/?$/.exec(u.pathname);return u.origin==='https://www.dracoviz.gg'&&!u.username&&!u.password&&m?u.origin+'/en/tournament/'+m[1]:null;}catch{return null;}}
 const integer=(n,min,max)=>Number.isSafeInteger(n)&&n>=min&&n<=max,token=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
 function validView(x,isSaved){const r=x?.raw,p=x?.participants;return r?.provider==='dracoviz'&&/^[a-f0-9]{12}$/.test(r.nativeTournamentId||'')&&typeof r.title==='string'&&Array.isArray(p)&&integer(r.declaredPlayers,0,2048)&&p.length===r.declaredPlayers&&p.every((v,i)=>v?.snapshotParticipantIndex===i&&typeof v.name==='string'&&Array.isArray(v.slots)&&(v.slots.length===0||v.slots.length===6)&&v.slots.every(s=>typeof s?.species==='string'&&(s.cp===null||integer(s.cp,0,99999))&&Array.isArray(s.marks)&&s.marks.every(m=>typeof m==='string')&&Array.isArray(s.moves)&&s.moves.length===3&&s.moves.every(m=>m&&typeof m.raw==='string'&&(m.label===null||typeof m.label==='string')))&&(!isSaved||(token(v.participantToken)&&token(v.reviewedRosterToken))))&&(isSaved?integer(x.snapshot_id,1,Number.MAX_SAFE_INTEGER):typeof x.candidate_ref==='string'&&x.candidate_ref.length>0&&x.candidate_ref.length<=256);}
 const complete=()=>view.participants.filter(p=>p.slots.length===6);
 function reviewedOwn(x){return integer(x?.own_participant_index,0,x.participants.length-1)&&x.participants[x.own_participant_index].slots.length===6?x.own_participant_index:null;}
 function review(x,isSaved){if(!validView(x,isSaved)){say('取得した内容を確認できませんでした。保存は行いません。');return;}
   own=isSaved&&view?.snapshot_id===x.snapshot_id?own:(isSaved?reviewedOwn(x):null);view=x;saved=isSaved;
   const p=go('大会の内容を確認','Dracoviz ｜ '+(x.raw.bracketCoverage==='visible_rows'?'公開セット結果あり':'登録編成から分析'),home,'大会一覧へ');
   const eventTitle=title(x.raw.title);eventTitle.classList.add('dv-event-title');p.append(eventTitle,small('取得元：公開ページ'+(x.imported_at?' ｜ '+String(x.imported_at).slice(0,10):'')));
   const teams=complete(),all=teams.flatMap(t=>t.slots),stats=card();stats.classList.add('dv-stats');
   for(const[n,label]of[[x.raw.declaredPlayers,'参加者'],[teams.length,'公開編成'],[all.length,'ポケモン']]){const b=mk('div');b.append(mk('strong',String(n)),small(label));stats.append(b);}
   const missing=small('未表示'+(x.raw.declaredPlayers-teams.length)+'編成');missing.classList.add('dv-span-all');stats.append(missing);p.append(stats,title('取得できた情報'));
   const coverage=card();const cpKnown=all.filter(s=>s.cp!=null).length,moveKnown=all.every(s=>s.moves[0].label&&s.moves[1].label&&(s.moves[2].label||s.moves[2].raw==='None')),visibleSets=x.raw.bracketCoverage==='visible_rows';
   const coverageRow=(label,badge,good)=>{const row=mk('div',undefined,'dv-coverage-row');row.append(mk('strong',label),mk('span',badge,good?'dv-ok':'dv-warn'));return row;};
   coverage.append(coverageRow('編成・CP・技・形態',teams.length===0?'未取得':cpKnown===all.length&&moveKnown?'取得済':'一部取得',teams.length>0&&cpKnown===all.length&&moveKnown),small('公開編成 '+teams.length+'件・CP '+cpKnown+'/'+all.length+'枠。不明はそのまま。'),coverageRow('試合結果・選出',visibleSets?'一部取得':'未取得',false),small(visibleSets?'公開セット結果のみ。選出・ゲーム順は未取得。':x.raw.bracketCoverage==='explicit_no_bracket'?'登録専用大会です。選出・結果は未取得。':'試合結果・選出は未取得。'));
   const invalid=all.filter(s=>s.cp!=null&&s.cp<10).length;if(invalid)coverage.append(small('CP10未満の'+invalid+'枠は原本を保持・計算対象外。'));
   p.append(coverage,title('自分の登録編成'));
   const select=mk('select');select.setAttribute('aria-label','登録済みの名前から選ぶ');select.append(new d.defaultView.Option('登録済みの名前から選ぶ',''));const names=new Map();for(const q of teams)names.set(q.name,(names.get(q.name)||0)+1);
   for(const q of teams)select.append(new d.defaultView.Option(q.name+(names.get(q.name)>1?'（参加者'+(q.snapshotParticipantIndex+1)+'）':''),String(q.snapshotParticipantIndex)));
   if(own!==null)select.value=String(own);select.addEventListener('change',()=>{own=select.value===''?null:Number(select.value);});
   p.append(select,small(isSaved?'変更はこの画面内のみ。指定なしでも進めます。':'本人を選ぶか、指定せずに進めます。'));
   const save=button(isSaved?'この大会を開く':'大会データを保存',()=>{if(isSaved){browse();return;}if(busy)return;save.disabled=true;const requestedOwn=own;run(()=>actions.saveEvent({candidate_ref:x.candidate_ref,own_participant_index:requestedOwn}),receipt=>{if(!validView(receipt,true)||receipt.raw.nativeTournamentId!==x.raw.nativeTournamentId){say('保存結果を確認できません。保存済み一覧を開いて確認してください。');return;}view=receipt;saved=true;own=reviewedOwn(receipt);if(requestedOwn!==null&&own!==requestedOwn){say('本人の登録編成の保存を確認できません。保存済み一覧から選び直してください。');return;}browse();},()=>say('保存を確認できませんでした。再登録せず、保存済み一覧を開いて確認してください。'));},!isSaved&&!can('saveEvent'),'dv-primary');
   p.append(save,small(isSaved?'保存済みの版を使用します。':(can('saveEvent')?'同じ取得版の再登録を防ぎます。':'保存の接続は準備中です。')));
 }
 function home(){view=null;saved=false;own=null;const p=go('大会を取り込む','大会のデータを保存して分析・練習へ',can('close')?actions.close:null);p.append(title('取込元を選ぶ'));
   const tabs=mk('div',undefined,'dv-tabs');tabs.append(button('PGTM',()=>{++epoch;actions.openPgtm();},!can('openPgtm')),button('Dracoviz',null,false,'dv-primary'));p.append(tabs,title('保存済みの大会'));const list=mk('div');p.append(list,title('新しい公開大会'));
   const input=mk('input');input.type='url';input.maxLength=300;input.autocomplete='off';input.value=urlDraft;input.placeholder='Dracovizの大会URL';input.setAttribute('aria-label','Dracovizの大会URL');input.addEventListener('input',()=>{urlDraft=input.value;});p.append(input);
   p.append(button('大会の内容を確認',()=>{const norm=url(input.value);if(!norm){input.setAttribute('aria-invalid','true');say('Dracoviz公式の大会URLを確認してください。');return;}input.removeAttribute('aria-invalid');run(()=>actions.previewPublic(norm),x=>review(x,false),()=>say('大会を取得できませんでした。入力は残っています。'));},!can('previewPublic'),'dv-primary'));
   if(!can('previewPublic'))p.append(small('公開大会のアプリ内取得は準備中です。'));
   const auto=card();auto.classList.add('dv-secondary');auto.append(mk('strong','参加大会を自動で選ぶ'),small('初回だけログインする導線は検証中'),mk('strong','公開大会はログイン不要'),small('参加大会一覧の自動取得は未確認。'));p.append(auto,small('保存済み大会はURL入力不要'));
   if(!can('listSaved')){list.append(small('保存済み大会の接続は準備中です。'));return;}
   const at=epoch,seen=new Set();let loading=false;
   const showListError=()=>list.append(small('保存済み大会を読み込めませんでした。'));
   async function listPage(before=null){if(loading||at!==epoch||!alive())return;loading=true;list.querySelector('.dv-more-saved')?.remove();
     try{const args={page_size:8};if(before!==null)args.before_snapshot_id=before;const result=await actions.listSaved(args);
       if(at!==epoch||!alive())return;
       const rows=result?.entries,next=result?.next_before;
       if(!Array.isArray(rows)||rows.length>8||(next!==null&&(!integer(next,1,Number.MAX_SAFE_INTEGER)||before!==null&&next>=before))){showListError();return;}
       if(!rows.length&&!seen.size)list.append(small('保存済み大会はありません。'));
       for(const r of rows){if(!integer(r?.snapshot_id,1,Number.MAX_SAFE_INTEGER)||typeof r.title!=='string'||seen.has(r.snapshot_id))continue;
         seen.add(r.snapshot_id);const b=button(r.title,()=>run(()=>actions.readSaved(r.snapshot_id),x=>{if(x?.snapshot_id!==r.snapshot_id){say('保存版が一致しません。');return;}review(x,true);},()=>say('保存済み大会を表示できませんでした。')),!can('readSaved'),'dv-card dv-saved');b.append(mk('span','›','dv-chevron'));b.append(small(String(r.declaredPlayers??'不明')+'人 ｜ 公開編成'+String(r.completeRosters??'不明')+'チーム'));
         if(r.imported_at){const date=new Date(r.imported_at);if(!Number.isNaN(date.getTime()))b.append(small('取得 '+new Intl.DateTimeFormat('ja-JP',{timeZone:'Asia/Tokyo',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).format(date)));}list.append(b);}
       if(next!==null&&rows.length)list.append(button('保存済み大会をさらに表示',()=>listPage(next),false,'dv-more-saved'));
     }catch{if(at===epoch&&alive())showListError();}finally{loading=false;}
   }
   listPage();
 }
 function browse(){if(!saved||!view)return;const x=view,p=go(x.raw.title,x.raw.declaredPlayers+'人 ｜ 公開編成'+complete().length+'チーム',()=>review(x,true),'取得内容へ');
   const banner=card();banner.append(mk('strong','登録編成からの分析'),small(x.raw.bracketCoverage==='visible_rows'?'公開セット結果あり。ゲーム順・選出は未取得。':'試合の選出・結果は未取得。'));p.append(banner);
   const environment=card();environment.hidden=true;const envBtn=button('環境統計を見る',()=>{environment.hidden=!environment.hidden;envBtn.setAttribute('aria-expanded',String(!environment.hidden));},false,'dv-primary');envBtn.setAttribute('aria-expanded','false');p.append(envBtn,environment);
   const counts=new Map(),teams=complete();for(const team of teams)for(const s of new Set(team.slots.map(v=>v.species)))counts.set(s,(counts.get(s)||0)+1);
   environment.append(mk('strong','公開登録編成の採用頻度'),small('分母：公開'+teams.length+'編成。実選出率・勝率ではありません。'));
   const rows=[...counts].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0])),ul=mk('ul',undefined,'dv-freq');for(const[species,n]of rows){const li=mk('li'),label=mk('div',undefined,'dv-frequency-label');label.append(mk('span',species),mk('strong',n+'/'+teams.length));const bar=mk('progress');bar.max=teams.length||1;bar.value=n;bar.setAttribute('aria-label',species+' '+n+'/'+teams.length+'編成');li.append(label,bar);ul.append(li);}environment.append(ul);
   p.append(title('出場者から相手を選ぶ'));const query=mk('input');query.type='search';query.placeholder='名前・ポケモンで検索';query.setAttribute('aria-label','名前・ポケモンで検索');const list=mk('div');p.append(query,list);
   let limit=30;
   function render(){list.replaceChildren();const q=query.value.normalize('NFKC').toLowerCase().trim();let n=0,matched=0;
     for(const player of x.participants){if(own===player.snapshotParticipantIndex)continue;if(q&&!([player.name,...player.slots.map(s=>s.species)].some(v=>v.normalize('NFKC').toLowerCase().includes(q))))continue;
       matched++;if(n>=limit)continue;const c=card();const head=mk('h3',undefined,'dv-opponent-heading');head.append(mk('span',player.name),mk('span',' ｜ '+player.slots.length+'体','dv-opponent-count'));c.append(head);if(!player.slots.length){c.append(small('公開編成なし'));list.append(c);n++;continue;}
       const chips=mk('div',undefined,'dv-chips');for(const s of player.slots){const chip=mk('span',undefined,'dv-chip'),dot=mk('i',undefined,'dv-dot');dot.setAttribute('aria-hidden','true');chip.append(dot,mk('span',s.species));chips.append(chip);}const details=mk('details');details.append(mk('summary','CP・技を確認'));for(const s of player.slots)details.append(small(s.species+' ｜ CP '+(s.cp??'不明')+(s.marks?.length?' ｜ '+s.marks.join(' / '):'')+' ｜ '+s.moves.map(m=>m.label??(m.raw==='None'?'技なし':'不明')).join(' / ')));
       const noCalc=player.slots.some(s=>s.cp!=null&&s.cp<10);const row=mk('div',undefined,'dv-card-actions');row.append(details,button('分析する ›',()=>inspect(player),!can('previewRoster')||noCalc));c.append(chips,row);if(noCalc)c.append(small('CP10未満の登録が含まれるため計算対象外。'));else if(!can('previewRoster'))c.append(small('分析につなぐ接続は準備中です。'));list.append(c);n++;
     }if(!n)list.append(small('該当する出場者がいません。'));if(matched>n)list.append(button('さらに表示（'+(matched-n)+'人）',()=>{limit+=30;render();}));
   }
   query.addEventListener('input',()=>{++epoch;busy=false;panel.removeAttribute('aria-busy');limit=30;panel.querySelector('.dv-preview-result')?.remove();render();});render();const next=card();next.classList.add('dv-secondary');next.append(mk('strong','次は相手の分析画面へ'),small('分析結果から6→3練習へ（接続準備中）'),small('計算できない個体は理由を表示します。'));p.append(next);
 }
 function inspect(player){if(busy||!alive())return;panel.querySelector('.dv-preview-result')?.remove();const sid=view.snapshot_id,i=player.snapshotParticipantIndex,native=view.raw.nativeTournamentId;
   const request={operation:'preview-dracoviz-reviewed-roster',snapshot_id:sid,participant_index:i,participant_token:player.participantToken,reviewed_roster_token:player.reviewedRosterToken};
   run(()=>actions.previewRoster(request),r=>{if(r?.status!=='catalog_validated_not_calculated'){say('計算用に確認できません：'+String(r?.status||'不明'));return;}
     if(r.provider!=='dracoviz'||r.nativeTournamentId!==native||r.snapshot_id!==sid||r.participant_index!==i||r.source_index!==(player.rosterSourceIndex??i)||!Array.isArray(r.slots)||r.slots.length!==6){say('確認結果が保存版と一致しません。');return;}
     const c=card();c.append(mk('strong',player.name+'の計算用6体を確認'),small('技・CPの確認済み入力です。まだ対戦計算は実行していません。'));
     const details=mk('details');details.append(mk('summary','計算用の技・CP'));for(const s of r.slots)details.append(small(s.species+' ｜ CP '+(s.cp??'不明')+' ｜ '+[s.fast,s.charged1,s.charged2].map(x=>x??'なし／不明').join(' / ')));c.append(details);
     c.append(button('この版を分析に使う',()=>run(()=>actions.useRoster(request),accepted=>{if(accepted!==true)say('分析画面の接続を確認できませんでした。');},()=>say('分析画面の接続を確認できませんでした。')),!can('useRoster'),'dv-primary'));
     if(!can('useRoster'))c.append(small('既存分析への連携は準備中です。'));panel.querySelector('.dv-preview-result')?.remove();c.classList.add('dv-preview-result');panel.prepend(c);c.scrollIntoView({block:'start'});
   },()=>say('確認できませんでした。取得版を開き直してください。'));
 }
 home();return {close(){++epoch;if(can('abortAll'))actions.abortAll();view=null;root.replaceChildren();delete root.dataset.dracovizMounted;}};
}
if(typeof module!=='undefined')module.exports={mountDracovizImport};
