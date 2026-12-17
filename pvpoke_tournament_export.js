/* Browser-only report constructor; shared pure serializer for later server use. */
(function(root) {
'use strict';
const REGISTERED_SCHEMA='pokemoniv-tournament-analysis-v2';
const SCHEMA='pokemoniv-tournament-analysis-v1', MAX_MATCHES=64, MAX_HISTORY_CHARS=12000;
const SPECIES=/^[a-z0-9_][a-z0-9_-]{0,99}$/;
const RULES=new Set(['cp1500-lv50','great_mega','mega_edition']);
const PUBLIC_PRESETS=new Set(['great','championshipseries','megagreat','fantasy','halloweenmega','laic2027',
 'spectral','trail','fable','gymbreakers'].map(x=>'pvpoke:'+x));
const OUTCOMES=new Set(['self_ko_win','opponent_ko_win','simultaneous_ko']);
const REASONS=new Set(['no_legal_alternate','native_timeout','time_budget','decision_budget','unsupported_rules']);
const PROMPT='観測（Mの試合ID）、既存計算（Cの計算ID）、あなたの仮説を分けてください。先発・選出・同時採用は各分母と不明数を示し、頻度とこちらへの脅威を別々に述べてください。控えの順、未観測の枠、勝率は推測で埋めないでください。仮説ごとに反例と必要な追加計算条件を提案し、存在しないID・数値を引用しないでください。対策は大会前の練習用です。';
const id=(prefix,n)=>prefix+String(n).padStart(prefix==='S'?2:3,'0');
const inRange=(v,a,b)=>typeof v==='number'&&Number.isFinite(v)&&a<=v&&v<=b;
const int=(v,a,b)=>Number.isInteger(v)&&inRange(v,a,b);
const legal=(v,catalog)=>typeof v==='string'&&SPECIES.test(v)&&Object.hasOwn(catalog,v);
const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const token=/^\d{1,2}$/;
function orderedDistinct(a){return [...new Set(a)].sort();}
function normalizedBack(a){return a.slice().sort((x,y)=>x===y?0:x===null?1:y===null?-1:x.localeCompare(y,'en'));}
function fail(row){throw Error(row+'行目を確認してください：セット番号,試合番号,先発,控え,控え。不明には ? を指定します。');}
function parseTournamentHistory(text, catalog, resolve=x=>x) {
 if(typeof text!=='string'||text.length>MAX_HISTORY_CHARS)throw Error('履歴が長すぎます。64試合以内に分けてください。');
 const lines=text.split(/\r?\n/).map((line,i)=>[line.trim(),i+1]).filter(([line])=>line);
 if(lines.length>MAX_MATCHES)throw Error('一度に出力できる履歴は64試合までです。');
 const seen=new Set(),seriesIds=new Map();
 return lines.map(([line, index],n)=>{
  const fields=line.split(',').map(x=>x.trim());
  if(fields.length!==5||fields.some(x=>!x||x.length>100))fail(index);
  const num=(raw,hi)=>{if(raw==='?')return null;if(!token.test(raw)||!int(Number(raw),1,hi))fail(index);return Number(raw);};
  const rawSeries=num(fields[0],64),game=num(fields[1],3);
  if(game!==null&&rawSeries===null)fail(index);
  const turnKey=rawSeries+'/'+game;
  if(game!==null){if(seen.has(turnKey))fail(index);seen.add(turnKey);}
  const picks=fields.slice(2).map(raw=>{
   if(raw==='?')return null;
   let sid;try{sid=resolve(raw);}catch{fail(index);}
   if(!legal(sid,catalog))fail(index);
   return sid;
  });
  const known=picks.filter(x=>x!==null);
  if(new Set(known).size!==known.length)fail(index);
  if(rawSeries!==null&&!seriesIds.has(rawSeries))seriesIds.set(rawSeries,id('S',seriesIds.size+1));
  return {id:id('M',n+1),series:rawSeries===null?null:seriesIds.get(rawSeries),game,
          lead:picks[0],bench:normalizedBack(picks.slice(1))};
 });
}
function roster(rows,catalog){
 if(!Array.isArray(rows)||rows.length>6)throw Error('パーティの入力を確認してください。');
 return Array.from({length:6},(_,i)=>{
  const v=rows[i]?.species??null;
  if(v!==null&&!legal(v,catalog))throw Error('パーティに未確認の種・フォルムがあります。');
  return v;
 });
}
const picks=m=>[m.lead,...m.bench].filter(x=>x!==null);
function summarize(matches, opponent){
 const sample={matches:matches.length, lead_known:matches.filter(m=>m.lead!==null).length,
               trio_known:matches.filter(m=>picks(m).length===3).length};
 sample.lead_unknown=sample.matches-sample.lead_known;
 sample.trio_unknown=sample.matches-sample.trio_known;
 const complete=matches.filter(m=>picks(m).length===3);
 const species=orderedDistinct([...opponent.filter(Boolean),...matches.flatMap(picks)]);
 const frequencies=species.map(s=>({species:s, lead:{observed:matches.filter(m=>m.lead===s).length,known:sample.lead_known},
  selected:{observed:complete.filter(m=>picks(m).includes(s)).length,known:sample.trio_known},
  seen_in_partial:matches.filter(m=>picks(m).length<3&&picks(m).includes(s)).length}));
 const co=new Map();
 for(const m of matches){
  const p=picks(m).sort();
  for(let i=0;i<p.length;i++)for(let j=i+1;j<p.length;j++){
   const pair=p[i]+'/'+p[j];let counts=co.get(pair);
   if(!counts){counts={species:[p[i],p[j]], observed:0, known:sample.trio_known, seen_in_partial:0};co.set(pair,counts);}
   if(p.length===3)counts.observed++;else counts.seen_in_partial++;
  }
 }
 const previous=new Map(matches.filter(m=>m.series&&m.game).map(m=>[m.series+'/'+m.game,m]));
 const bo3_changes=matches.flatMap(m=>{
  const p=previous.get(m.series+'/'+(m.game-1));
  if(!m.game||!p)return [];
  return [{previous:p.id,current:m.id,lead_changed:(m.lead===null||p.lead===null)?null:m.lead!==p.lead,
           trio_changed:(picks(m).length!==3||picks(p).length!==3)?null:!equal(picks(p).sort(),picks(m).sort())}];
 });
 return {matches,sample,frequencies,co_picks:[...co.values()].sort((a,b)=>a.species.join('/').localeCompare(b.species.join('/'),'en')),bo3_changes};
}
function rules(value){
 let kind=value?.ruleset;
 if(!RULES.has(kind))kind=null;
 const me=value?.mega_rules;
 if(me?.max_megas_in_three!=null)
  return {kind:'custom_party_rule',max_megas_in_three:int(me.max_megas_in_three,0,3)?me.max_megas_in_three:null,
          max_megas_in_six:int(me.max_megas_in_six,1,6)?me.max_megas_in_six:null};
 return {kind,max_megas_in_three:kind==='cp1500-lv50'?0:kind?1:null,max_megas_in_six:kind==='cp1500-lv50'?0:null};
}
function projectStatic(value, own, opponent, catalog) {
 const r=value?.review, labels=value?.labels;
 if(r?.kind!=='static_relative_comparison'||r.backline_order_scored!==false||!labels
    ||own.includes(null)||opponent.includes(null)||!Array.isArray(r.opponent_patterns)||r.opponent_patterns.length>120
    ||!Array.isArray(r.alternatives)||r.alternatives.length>5)return null;
 const trio=(keys,known)=>{
  if(!Array.isArray(keys)||keys.length!==3)return null;
  const a=keys.map(k=>Object.hasOwn(labels,k)?labels[k]:null);
  return new Set(a).size===3&&a.every(x=>legal(x,catalog)&&known.includes(x))?[a[0],...normalizedBack(a.slice(1))]:null;
 };
 const floor=v=>inRange(v,-1,1)?v:null;
 const choose=x=>{
  const selection=trio(x?.selection,own);
  return selection?{selection,relative_floor:x.complete===true?floor(x.relative_floor):null}:null;
 };
 const selected=choose(r.selected);
 if(!selected)return null;
 const alternatives=r.alternatives.map(choose);
 if(alternatives.some(x=>x===null))return null;
 const rows=new Map();
 for(const item of r.opponent_patterns){
  const selection=trio(item?.selection,opponent);
  if(!selection)return null;
  const pattern={selection,relative_floor:floor(item.own_relative_floor),
    lead_rating_2_2:int(item.own_lead_rating_2_2,0,1000)?item.own_lead_rating_2_2:null};
  const k=selection.join('/');
  if(rows.has(k)&&!equal(rows.get(k),pattern))return null;
  rows.set(k,pattern);
 }
 return {id:'C001',method:'static_relative_not_probability',backline_order_scored:false,selected,alternatives,
    opponent_patterns:[...rows.values()].sort((a,b)=>a.selection.join('/').localeCompare(b.selection.join('/'),'en'))};
}
function projectDynamic(value,catalog, own,opponent) {
 if(value?.comparison!=='same_prefix_one_opponent_move'||value.mode!=='second-opponent-charge-once-v1'
   ||value.contrast!=='selected'||value.ruleset_id!=='cp1500-lv50-v1')return null;
 if(value.status==='uncomputed')return {id:'C002',method:'one_opponent_charge_same_prefix',status:'uncomputed',
   reason:REASONS.has(value.reason)?value.reason:null};
 const f=value.fork,a=value.original,b=value.variant;
 if(value.status!=='verified_comparison'||!f||!a||!b||!legal(f.active_opponent,catalog)||!opponent.includes(f.active_opponent)
   ||!legal(f.before?.species,catalog)||!own.includes(f.before.species)||!int(f.turn,0,5000)
   ||!int(f.before.hp,0,10000)||!int(f.decisions_before,0,5000)||a.resolved_move===b.resolved_move)return null;
 const charge=catalog[f.active_opponent]?.chargedMoves||[];
 const branches=[a,b].map(row=>typeof row.resolved_move==='string'&&/^[A-Z0-9_]{1,100}$/.test(row.resolved_move)
    &&charge.includes(row.resolved_move)&&OUTCOMES.has(row.outcome)&&row.own_after?.species===f.before.species
    &&int(row.own_after.hp,0,f.before.hp)?{move:row.resolved_move,own_hp_after:row.own_after.hp,outcome:row.outcome}:null);
 if(branches.includes(null))return null;
 return {id:'C002',method:'one_opponent_charge_same_prefix',status:'verified_comparison',turn:f.turn,
   same_prefix_decisions:f.decisions_before,opponent:f.active_opponent,own:f.before.species,own_hp_before:f.before.hp,
   original:branches[0],variant:branches[1]};
}
function buildTournamentExport(input, catalog, resolve) {
 const own=roster(input.own,catalog),opponent=roster(input.opponent,catalog);
 const matches=parseTournamentHistory(input.history,catalog,resolve);
 const registered=Array.isArray(input.outcomes);
 if(registered){
  if(input.outcomes.length!==matches.length||input.outcomes.some(x=>![null,'win','loss','draw'].includes(x)))
   throw Error('登録済みの試合の勝敗を確認してください。');
  matches.forEach((match,i)=>{match.outcome=input.outcomes[i];});
 }
 if(matches.length&&input.historyPermitted!==true)throw Error('許諾済みの記録だけ入力したことを確認してください。');
 // Private preset names, hashes, IDs and arbitrary tournament labels are not exported.
 const publicMeta=PUBLIC_PRESETS.has(input.metaId)?input.metaId:null;
 const output={schema:registered?REGISTERED_SCHEMA:SCHEMA,scope:{rules:rules(input.rules),meta:{kind:publicMeta?'public_preset':input.metaId?'configured':'unknown',
   public_preset:publicMeta},source:'manual_pre_tournament_review'},
   rosters:{own,opponent},
   observations:summarize(matches,opponent),
   analysis:{static:projectStatic(input.staticReview,own,opponent,catalog),
     dynamic:projectDynamic(input.dynamicReview,catalog,own,opponent)}};
 if(registered)output.opponent_moves=opponent.map((sid,i)=>{
  const row=input.opponent[i]??{}, entry=catalog[sid]??{};
  const moves={};
  for(const field of ['fast','charged1','charged2']){
   const value=row[field]??null, allowed=entry[field==='fast'?'fastMoves':'chargedMoves']??[];
   if(value!==null&&!allowed.includes(value))throw Error((i+1)+'枠目の技を確認してください。');
   moves[field]=value;
  }
  if(moves.charged1!==null&&moves.charged1===moves.charged2)throw Error((i+1)+'枠目のゲージ技が重複しています。');
  return moves;
 });
 return output;
}
function formatTournamentExport(report) {
 const {scope,rosters,observations:o,analysis:a}=report,rows=[['kind','id','subject','metric','value','denominator','status']];
 const add=(...args)=>rows.push(args);
 const metric=(kind,subject,key,v)=>add(kind,null,subject,key,v,null,v===null?'unknown':'known');
 metric('scope',null,'rules',scope.rules.kind);
 metric('scope',null,'max_megas_in_three',scope.rules.max_megas_in_three);
 metric('scope',null,'max_megas_in_six',scope.rules.max_megas_in_six);
 metric('scope',null,'meta',scope.meta.public_preset??scope.meta.kind);
 for(const [side,list] of Object.entries(rosters))
  list.forEach((s,i)=>metric('roster',side,'slot_'+(i+1),s));
 if(report.opponent_moves)report.opponent_moves.forEach((moves,i)=>{
  for(const [key,value] of Object.entries(moves))metric('roster_move','opponent','slot_'+(i+1)+'_'+key,value);
 });
 for(const [key,v] of Object.entries(o.sample))metric('sample',null,key,v);
 for(const m of o.matches){
  const put=(metric,v)=>add('match',m.id,null,metric,v,null,v===null?'unknown':'observed');
  put('series',m.series);put('game',m.game);put('lead',m.lead);if(Object.hasOwn(m,'outcome'))put('outcome_own_view',m.outcome);m.bench.forEach(x=>put('bench_unordered',x));
 }
 for(const f of o.frequencies){
  for(const stat of ['lead','selected'])add('frequency',null,f.species,stat,f[stat].observed,f[stat].known,f[stat].known?'observed':'unknown_rate');
  metric('frequency',f.species,'seen_in_partial',f.seen_in_partial);
 }
 for(const p of o.co_picks){
  add('co_pick',null,p.species.join('/'),'both',p.observed,p.known,p.known?'observed':'unknown_rate');
  metric('co_pick',p.species.join('/'),'seen_in_partial',p.seen_in_partial);
 }
 for(const c of o.bo3_changes){
  for(const k of ['lead_changed','trio_changed'])add('bo3',c.current,c.previous,k,c[k],null,c[k]===null?'unknown':'observed');
 }
 const calc=(ref,subject,key,v)=>add('calculation',ref,subject,key,v,null,v===null?'uncomputed':'computed');
 if(!a.static)calc('C001',null,'static_review',null);
 else{
  for(const x of [a.static.selected,...a.static.alternatives])
   calc(a.static.id,x.selection.join('/'),'our_relative_floor',x.relative_floor);
  for(const p of a.static.opponent_patterns){
   calc(a.static.id,p.selection.join('/'),'opponent_relative_floor',p.relative_floor);
   calc(a.static.id,p.selection.join('/'),'lead_rating_2_2',p.lead_rating_2_2);
  }
 }
 if(!a.dynamic||a.dynamic.status!=='verified_comparison'){
  calc('C002',null,'dynamic_review',null);
  if(a.dynamic?.reason)add('calculation','C002',null,'reason',a.dynamic.reason,null,'uncomputed');
 }else{
  for(const key of ['turn','same_prefix_decisions','own_hp_before','opponent','own'])calc(a.dynamic.id,null,key,a.dynamic[key]);
  for(const branch of ['original','variant'])for(const [key,v] of Object.entries(a.dynamic[branch]))calc(a.dynamic.id,branch,key,v);
 }
 const csv=rows.map(row=>row.map(v=>v===null?'':('"'+String(v).replace(/"/g,'""')+'"')).join(',')).join('\n')+'\n';
 const json=JSON.stringify(report,null,2);
 return {json,csv,prompt:PROMPT,combined:PROMPT+'\n\n[JSON]\n'+json+'\n\n[CSV]\n'+csv};
}
const api=Object.freeze({SCHEMA,REGISTERED_SCHEMA,parseTournamentHistory,buildTournamentExport,formatTournamentExport});
if(typeof module==='object'&&module.exports)module.exports=api;else root.TournamentExport=api;
})(globalThis);
