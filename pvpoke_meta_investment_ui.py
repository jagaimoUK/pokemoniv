"""Authenticated web view for current-meta investment evidence."""

HTML = r'''<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>確保・育成必要度｜厳選アプリ</title>
<style>
:root{color-scheme:dark;--bg:#101720;--panel:#192536;--line:#3b4c61;--ink:#edf4fc;--muted:#b2c3d6;--accent:#b3e8cd}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,sans-serif}
main,nav{width:min(100% - 28px,880px);margin:auto}nav{display:flex;gap:20px;padding:14px 0}
a{color:#aed8ff;text-underline-offset:3px}h1{font-size:clamp(1.48rem,4vw,2.1rem);margin:10px 0 14px}
h2{font-size:1.23rem;margin:0 0 12px}h3{font-size:1.05rem;margin:0}
.panel,.candidate,.result{border:1px solid var(--line);border-radius:14px;padding:14px;margin:0 0 12px;background:var(--panel)}
.candidate,.result{background:#141f2c}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:10px}
label{display:flex;flex-direction:column;gap:4px;font-size:.9rem;font-weight:580}
input,select,button,textarea{font:inherit;color:inherit;border:1px solid #61778f;border-radius:9px;background:#101a26;min-width:0;min-height:44px;padding:8px}
input,select,textarea{width:100%}button{cursor:pointer}button:disabled{opacity:.6;cursor:default}
button.primary{background:#a4dfc1;color:#10251e;border-color:#a4dfc1;font-weight:750}
button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible,a:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
fieldset{min-width:0;border:0;margin:0;padding:0}details{margin-top:10px}summary{cursor:pointer;padding:7px 0;color:#d2e8fc}
.muted,small{color:var(--muted)}.muted{font-size:.86rem;margin:.4rem 0}.actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:12px}
.row{display:flex;align-items:baseline;justify-content:space-between;gap:12px;flex-wrap:wrap}.score{color:var(--accent);font-weight:750;font-size:1.4rem;white-space:nowrap}
.result p,#provenance{overflow-wrap:anywhere}
.build{padding:8px 0}.build .grid{margin-top:6px}.error{color:#ffb8b4}
progress{width:min(100%,340px);accent-color:#a4dfc1}.scroll{overflow:auto;margin-top:8px}
table{width:100%;border-collapse:collapse;font-size:.86rem;text-align:left;white-space:nowrap}th,td{padding:7px;border-bottom:1px solid var(--line)}
dl{display:grid;grid-template-columns:minmax(9rem,1fr) 1fr;gap:5px 12px;margin:8px 0}dt,dd{margin:0}dd{font-variant-numeric:tabular-nums}
main{padding-bottom:24px}[hidden]{display:none!important}
</style></head><body>
<nav aria-label="アプリ内ナビゲーション"><a href="/app">個体値厳選</a><a href="/app/party">パーティ作成</a></nav>
<main>
<h1>確保・育成必要度</h1>
<form id="login" class="panel" hidden><label>接続キー<input id="key" type="password" autocomplete="current-password"></label><button class="primary" type="submit">接続</button></form>
<p id="notice" role="status"></p>
<section id="workspace" hidden>
<form id="request" class="panel">
<h2>評価条件</h2>
<fieldset id="conditions">
<div class="grid">
<label>リーグ<select id="league"><option value="great_mega">メガスーパーリーグ</option><option value="great">スーパーリーグ</option></select></label>
<label>メタプリセット<select id="meta"></select></label>
</div>
<p id="metaHint" class="muted"></p>
<div id="targets"></div>
<button id="add" type="button">評価候補を追加</button>
<details><summary>実測使用率を入力する</summary>
<label>使用率データ（JSON）<textarea id="usage" rows="5" spellcheck="false" placeholder='{"league":"great_mega","source":"https://example.org/meta","from":"2026-12-01","to":"2026-12-04","opponent_slots":100,"counts":{"sableye_mega":12}}'></textarea></label>
<p class="muted">同じリーグ・期間の相手枠総数と、対象の全フォルムについて確認済みの出現件数を指定します。空欄では相手フォルムを等重みとします。</p>
</details>
</fieldset>
<div class="actions"><button id="run" class="primary" type="submit">必要度を計算</button><button id="cancel" type="button" hidden>計算を中止</button></div>
<div id="progressRow" hidden><progress id="progress" max="100" value="0"></progress><span id="progressText" class="muted"></span></div>
</form>
<section id="results" class="panel" aria-labelledby="resultTitle" hidden>
<h2 id="resultTitle" tabindex="-1">種族・フォルム別の結果</h2>
<p id="stale" class="error" hidden>表示中の結果は前の入力条件です。必要度を再計算してください。</p>
<div id="provenance"></div><div id="items"></div>
</section>
<datalist id="speciesOptions"></datalist>
</section></main>
<script>
'use strict';
const $=id=>document.getElementById(id);
const kinds={mega:'メガシンカ',new_species:'新規ポケモン',new_form:'新フォルム',new_move:'新技',move_adjustment:'技性能調整'};
const leagueNames={great:'スーパーリーグ',great_mega:'メガスーパーリーグ'};
const official={great:'pvpoke:great',great_mega:'pvpoke:megagreat'};
let key='', catalog={}, moves={}, presets=[], limits={}, active=null, inputChanged=false;
const aliases=new Map();

function el(tag,text,parent){
  const element=document.createElement(tag);
  if(text!==undefined)element.textContent=text;
  if(parent)parent.append(element);
  return element;
}
function note(text,error=false){$('notice').textContent=text;$('notice').classList.toggle('error',error);}
function markStale(){inputChanged=true;if(!$('results').hidden)$('stale').hidden=false;}
function option(select,value,label){const item=el('option',label,select);item.value=value;}
function pokemon(sid){return catalog[sid]?.name_ja||catalog[sid]?.name||sid||'不明';}
function move(id){return moves[id]?.name_ja||moves[id]?.name||id;}
function valueOf(input){return aliases.get(input.value.trim().toLowerCase())||input.value.trim();}
function percent(value,digits=1){return Number.isFinite(value)?value.toFixed(digits)+'%':'—';}
function signed(value,suffix){return Number.isFinite(value)?(value>0?'+':'')+value.toFixed(1)+suffix:'—';}

async function api(action,body={}){
  const headers={'Content-Type':'application/json'};
  if(key)headers.Authorization='Bearer '+key;
  const response=await fetch('/app-api/meta-investment/'+action,{
    method:'POST',credentials:'same-origin',headers,body:JSON.stringify(body)
  });
  const data=await response.json().catch(()=>({}));
  if(!response.ok){const error=Error(data.error||'サーバーから応答がありません');error.status=response.status;throw error;}
  return data;
}

function setOptions(select,ids,preferred,emptyLabel){
  const old=preferred||select.value;
  select.replaceChildren();
  if(emptyLabel)option(select,'',emptyLabel);
  for(const id of ids)option(select,id,move(id));
  if(ids.includes(old))select.value=old;
}
function buildEditor(title,parent,{optional=false}={}){
  const root=el('div',undefined,parent);root.className='build';
  const label=el('label',title,root);
  const species=el('input',undefined,label);species.setAttribute('list','speciesOptions');species.autocomplete='off';
  species.placeholder=optional?'任意':'ポケモン名またはID';
  const details=el('details',undefined,root);el('summary','技を指定',details);
  const grid=el('div',undefined,details);grid.className='grid';
  const selects={};
  for(const [name,labelText] of Object.entries({fast:'通常技',charged1:'ゲージ技1',charged2:'ゲージ技2',charged3:'メガ追加技'})){
    const label=el('label',labelText,grid);selects[name]=el('select',undefined,label);
  }
  let last='';
  function sync(){
    const sid=valueOf(species),row=catalog[sid];
    if(sid===last)return;
    last=sid;
    for(const select of Object.values(selects))select.replaceChildren();
    const defaults=row?.default_moves||{};
    setOptions(selects.fast,row?.fastMoves||[],defaults.fast||row?.defaultMoves?.[0]);
    setOptions(selects.charged1,row?.chargedMoves||[],defaults.charged1||row?.defaultMoves?.[1]);
    const single=row?.chargedMoves?.length===1;
    setOptions(selects.charged2,single?[]:row?.chargedMoves||[],
      defaults.charged2||row?.defaultMoves?.[2]||row?.chargedMoves?.[1],single?'なし':null);
    const extras=row?.extraChargedMoves||[];
    setOptions(selects.charged3,extras,'','なし');
    selects.charged3.parentElement.hidden=!extras.length;
  }
  species.addEventListener('change',sync);
  return {root,species,details,selects,sync,read(){
    sync();
    const sid=valueOf(species);
    if(!sid)return null;
    const build={species:sid};
    for(const [name,select] of Object.entries(selects))if(select.value)build[name]=select.value;
    return build;
  }};
}

const cards=new Map();
function addCard(){
  if(cards.size>=limits.targets)return;
  const card=el('section',undefined,$('targets'));card.className='candidate';
  const header=el('div',undefined,card);header.className='row';el('h3','評価候補',header);
  const remove=el('button','取り除く',header);remove.type='button';remove.onclick=()=>{
    card.remove();cards.delete(card);$('add').disabled=false;markStale();
    if(!cards.size)addCard();
  };
  const category=el('label','変更種別',card);
  const kind=el('select',undefined,category);
  for(const [id,name] of Object.entries(kinds))option(kind,id,name);
  kind.value=$('league').value==='great_mega'?'mega':'new_species';
  const candidate=buildEditor('評価する種族・フォルム',card);
  const base=buildEditor('基準候補',card);
  const prior=el('label','性能を比較する技',card);
  const priorMove=el('select',undefined,prior);
  const comparison=el('details',undefined,card);el('summary','代替候補を追加（任意）',comparison);
  el('p','評価する構成と同じ役割を担う候補を追加できます。',comparison).className='muted';
  const alts=[buildEditor('代替候補1',comparison,{optional:true}),
              buildEditor('代替候補2',comparison,{optional:true})];
  function sync(){
    candidate.sync();
    const sid=valueOf(candidate.species);
    const mega=kind.value==='mega', newMove=kind.value==='new_move', adjusted=kind.value==='move_adjustment';
    base.root.hidden=adjusted;
    base.species.disabled=mega||newMove;
    if(mega)base.species.value=catalog[sid]?.base_species||'';
    if(newMove)base.species.value=sid;
    base.sync();
    if(newMove)base.details.open=true;
    prior.hidden=!adjusted;
    if(adjusted){
      const selected=candidate.read();
      setOptions(priorMove,['fast','charged1','charged2','charged3'].map(k=>selected?.[k]).filter(Boolean),
        priorMove.value,'技を選択');
    }
  }
  kind.addEventListener('change',sync);
  candidate.root.addEventListener('change',sync);
  sync();
  cards.set(card,()=>{
    const target=candidate.read();
    if(!target||!catalog[target.species])throw Error('評価するポケモンを候補一覧から選択してください。');
    return {...target,kind:kind.value,baseline:base.root.hidden?null:base.read(),
      adjusted_move:prior.hidden?null:priorMove.value,alternatives:alts.map(build=>build.read()).filter(Boolean)};
  });
  $('add').disabled=cards.size>=limits.targets;
}

function updatePresets(previous){
  const league=$('league').value;
  const choices=presets.filter(p=>p.available!==false&&p.cp===1500
    &&(p.league?p.league===league:p.source!=='pvpoke'||p.id===official[league]));
  $('meta').replaceChildren();
  for(const preset of choices)option($('meta'),preset.id,preset.name+' · '+preset.rows+'構成');
  if(choices.some(p=>p.id===previous))$('meta').value=previous;
  else if(choices.some(p=>p.league===league&&p.current))$('meta').value=choices.find(p=>p.league===league&&p.current).id;
  else if(choices.some(p=>p.id===official[league]))$('meta').value=official[league];
  updateMetaHint();
}
function selectedPreset(){return presets.find(p=>p.id===$('meta').value);}
function updateMetaHint(){
  const p=selectedPreset();
  $('metaHint').textContent=p?(p.updated_at?'更新 '+p.updated_at+'。':'更新日不明。')+
    (p.rows>limits.opponents?'掲載順の先頭'+limits.opponents+'構成を使用します。':'')+
    (p.source==='custom'||p.source==='legacy'?'選んだリーグに対応する自分のメタを指定してください。':''):'対応するメタがありません。';
}
async function load(initial){
  const prior=selectedPreset();
  const data=await api('catalog');
  catalog=data.species;moves=data.moves;presets=data.meta;limits=data.limits;
  if(initial){
    aliases.clear();
    $('speciesOptions').replaceChildren();
    for(const id of Object.keys(catalog).sort((a,b)=>pokemon(a).localeCompare(pokemon(b),'ja'))){
      const text=pokemon(id)+' ('+id+')';
      aliases.set(text.toLowerCase(),id);
      const row=el('option',undefined,$('speciesOptions'));row.value=text;
    }
    addCard();
  }
  updatePresets(prior?.id);
  if(prior&&selectedPreset()?.sha256!==prior.sha256)markStale();
}

function dataLink(parent,source,label){
  try {
    const url=new URL(source);
    if(url.protocol!=='https:'||url.username||url.password)return;
    const link=el('a',label,parent);link.href=url.href;link.target='_blank';link.rel='noopener noreferrer';
  } catch(_){}
}
function buildLabel(label){
  if(!label)return '不明';
  return pokemon(label.species)+' · '+[...label.moves,label.charged3].filter(Boolean).map(move).join('/')+
    ' · IV '+label.ivs.join('/')+' · PL '+label.level+' · CP '+label.cp+
    (label.mega_level?' · メガLv'+label.mega_level:'')+(label.revision?' · '+label.revision:'');
}
function pairList(details,entries){
  const list=el('dl',undefined,details);
  for(const [label,value] of entries){el('dt',label,list);el('dd',value,list);}
}
function draw(result){
  $('items').replaceChildren();
  $('provenance').replaceChildren();
  const {meta,weighting}=result;
  el('p',leagueNames[result.league]+' · '+meta.name+' · '+weighting.label,$('provenance'));
  const dateLabel=meta.updated_at?(meta.updated_at.includes('T')?new Date(meta.updated_at).toLocaleString('ja-JP'):meta.updated_at):'不明';
  const provenance=el('p','メタ更新 '+dateLabel+' · '+meta.freshness+' · '+
    meta.rows_used+'/'+meta.rows_total+'構成（'+meta.selection+'） · 計算 '+new Date(result.calculated_at).toLocaleString('ja-JP')+' · ',
    $('provenance'));provenance.className='muted';
  dataLink(provenance,meta.source_url,'メタ出典');
  if(meta.rules_source){provenance.append(' · ');dataLink(provenance,meta.rules_source,'リーグ条件');}
  if(weighting.source){
    const usage=el('p',weighting.from+'〜'+weighting.to+' · '+weighting.opponent_slots+
      '相手枠 · 対象範囲 '+percent(100*weighting.represented_share)+' · ',$('provenance'));
    usage.className='muted';dataLink(usage,weighting.source,'使用率出典');
  }
  const version=el('p','メタ '+meta.sha256.slice(0,12)+' · ゲームデータ '+(result.game_data_version?.slice(0,12)||'不明')+
    ' · エンジン '+result.calculation_version.slice(0,12)+
    ' · '+result.version,$('provenance'));version.className='muted';
  const personalLabels=new Map();
  const items=result.items.map((item,index)=>({item,index}))
    .sort((a,b)=>(b.item.need_percent??-1)-(a.item.need_percent??-1));
  for(const {item,index} of items){
    const card=el('article',undefined,$('items'));card.className='result';
    const header=el('div',undefined,card);header.className='row';
    el('h3',pokemon(item.species)+' · '+kinds[item.kind],header);
    const value=el('span',item.status==='evaluated'?'一般 '+percent(item.need_percent):'算出不可',header);
    value.className=item.status==='evaluated'?'score':'error';
    if(item.status!=='evaluated'){el('p',item.reason,card);continue;}
    const personal=el('p','個人必要度を確認中',card);personal.className='muted';
    personalLabels.set(index,personal);
    const details=el('details',undefined,card);el('summary','内訳・比較条件・対面を見る',details);
    pairList(details,[
      ['メタ対応（50点）',item.points.coverage.toFixed(1)+'点'],
      ['代替しにくさ（30点）',item.points.unique.toFixed(1)+'点'],
      ['純改善（20点）',item.points.improvement.toFixed(1)+'点'],
      ['対面勝率（基準 → 評価）',percent(100*item.baseline_win_rate)+' → '+percent(100*item.weighted_win_rate)],
      ['対面勝率差',signed(100*item.win_rate_delta,'ポイント')],
      ['平均Rating差',signed(item.rating_delta,'')],
      ['基準の不利から勝ちへ',item.unfavorable_improvement===null?'該当なし':percent(100*item.unfavorable_improvement)],
    ]);
    el('p','評価対象　'+buildLabel(result.labels[item.build.id]),details);
    if(item.comparison_reason)el('p',item.comparison_reason,details).className='muted';
    for(const id of item.comparisons){
      el('p',(id===item.baseline?'基準候補　':'代替候補　')+buildLabel(result.labels[id]),details);
    }
    if(item.adjustment){
      const {before,after,move:moveId,previous_version}=item.adjustment;
      const changed=Object.keys({...before,...after}).filter(k=>JSON.stringify(before[k])!==JSON.stringify(after[k]));
      el('p',move(moveId)+' の旧版 '+previous_version.slice(0,12),details);
      pairList(details,changed.map(k=>[({power:'威力',energy:'消費エネルギー',energyGain:'獲得エネルギー',cooldown:'技時間（ms）'})[k]||k,
        (JSON.stringify(before[k])??'—')+' → '+(JSON.stringify(after[k])??'—')]));
    }
    const tableBox=el('div',undefined,details);tableBox.className='scroll';
    const table=el('table',undefined,tableBox),heads=el('tr',undefined,el('thead',undefined,table));
    for(const name of ['相手','シールド','重み','評価対象',...item.comparisons.map(id=>id===item.baseline?'基準':pokemon(result.labels[id]?.species))])el('th',name,heads).scope='col';
    const body=el('tbody',undefined,table);
    const matchups=[...item.matchups].sort((a,b)=>Math.abs(b.rating-b.comparison_ratings[item.baseline])-Math.abs(a.rating-a.comparison_ratings[item.baseline]));
    for(const row of matchups){
      const line=el('tr',undefined,body);
      for(const value of [buildLabel(result.labels[row.opponent]),row.shields.join('対'),percent(100*row.weight,2),
        row.rating,...item.comparisons.map(id=>row.comparison_ratings[id])])el('td',String(value),line);
    }
    const build=item.build;
    const ref=new URLSearchParams({investment_species:build.species,investment_meta:meta.id,
      investment_meta_sha:meta.sha256,
      investment_league:result.league,investment_fast:build.fast,investment_charged1:build.charged1,
      investment_charged2:build.charged2,investment_charged3:build.charged3||''});
    const link=el('a','この構成を個体値厳選で開く',details);link.href='/app?'+ref;
  }
  $('results').hidden=false;$('stale').hidden=!inputChanged;$('resultTitle').focus();
  return personalLabels;
}

async function refreshPersonal(id,labels){
  if(!labels.size)return;
  try{
    const data=await api('personal',{job_id:id});
    for(const item of data.items){
      const text='個人　確保 '+percent(item.acquire_percent)+' / 育成 '+percent(item.train_percent)+' · '+item.reason;
      const target=labels.get(item.index);
      if(target)target.textContent=text;
      labels.delete(item.index);
    }
  } catch(_){}
  for(const tag of labels.values())tag.textContent='個人必要度は手持ちの確認待ちです。';
}
function setBusy(busy){
  $('conditions').disabled=busy;$('run').disabled=busy;$('cancel').hidden=!busy;
  $('cancel').disabled=!active;$('progressRow').hidden=!busy;
}
$('request').onsubmit=async event=>{
  event.preventDefault();
  setBusy(true);$('progress').value=0;$('progressText').textContent='メタを確認中';note('');
  try{
    await load(false);
    const meta=selectedPreset();
    if(!meta)throw Error('メタプリセットを選択してください。');
    const request={league:$('league').value,meta_preset_id:meta.id,meta_sha256:meta.sha256,
      targets:[...cards.values()].map(read=>read())};
    if($('usage').value.trim()){
      try{request.observed_usage=JSON.parse($('usage').value);}catch(_){throw Error('使用率データのJSON形式を確認してください。');}
    }
    inputChanged=false;
    const {job_id}=await api('start',request);active=job_id;$('cancel').disabled=false;
    while(active===job_id){
      const response=await api('status',{job_id});
      $('progress').value=response.progress||0;
      $('progressText').textContent=(response.message||'計算中')+
        (response.eta_seconds>0?' · 残り約'+response.eta_seconds+'秒':'');
      if(response.status==='done'){
        const labels=draw(response.result);
        void refreshPersonal(job_id,labels);note('計算が完了しました。');break;
      }
      if(response.status==='cancelled'){note('計算を中止しました。');break;}
      if(response.status==='error')throw Error(response.message);
      await new Promise(resolve=>setTimeout(resolve,750));
    }
  }catch(error){note(error.message,true);}
  finally{active=null;setBusy(false);}
};
$('cancel').onclick=async()=>{
  if(!active)return;
  $('cancel').disabled=true;
  try{await api('cancel',{job_id:active});$('progressText').textContent='中止を処理中';}
  catch(error){note(error.message,true);$('cancel').disabled=false;}
};
$('add').onclick=()=>{addCard();markStale();};
$('league').onchange=()=>updatePresets();
$('meta').onchange=updateMetaHint;
$('conditions').addEventListener('change',markStale);
async function connect(){
  try{
    await load(true);
    $('login').hidden=true;$('workspace').hidden=false;$('key').value='';note('');
  }catch(error){$('login').hidden=false;if(error.status!==401)note(error.message,true);}
}
$('login').onsubmit=event=>{event.preventDefault();key=$('key').value.trim();void connect();};
void connect();
</script></body></html>'''
