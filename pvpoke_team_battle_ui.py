"""Mobile web client for saved-party and free-roster practice battles."""

HTML = r'''<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>練習対戦</title><style>
:root{font:16px system-ui,sans-serif;color-scheme:dark;background:#122126;color:#e2f1e9}
*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0}main{max-width:700px;margin:auto;padding:16px}
a{color:#bbebd4}h1{font-size:1.6rem;margin:12px 0}h2{font-size:1.15rem;margin:0 0 12px}
h3,p,ul{margin:8px 0}h3{font-size:1rem}p,li{overflow-wrap:anywhere}
section{margin:12px 0;padding:14px;border:1px solid #47645d;border-radius:16px;background:#203138}
label{display:block}select,input[type=password],input[type=number],input[type=search]{display:block;width:100%;margin:5px 0 12px}
button,select,input[type=password],input[type=number],input[type=search]{min-height:44px;border:1px solid #76a797;border-radius:10px;padding:8px 10px;font:inherit;color:inherit;background:#12252b;max-width:100%}
button{background:#385c50;cursor:pointer;overflow-wrap:anywhere}button:disabled{opacity:.48;cursor:default}
button.ghost{background:#183037;padding:6px 10px;min-height:40px;font-size:.9rem}
:focus-visible{outline:2px solid #baf4c9;outline-offset:2px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.pick{min-height:44px;display:flex;gap:7px;align-items:center;padding:4px 0}
.preview-grid{gap:6px}.preview-grid>*{min-width:0}
.preview-grid ul{list-style:none;padding:0;margin:0}
.roster-card{border-top:1px solid #47645d;margin:0;padding:8px 0;overflow-wrap:anywhere}
.roster-card small{display:block;color:#cde9d9;font-size:.82rem}
.roster-card .roster-fixed{color:#baf4c9;font-weight:bold}
.roster-name{font-weight:bold}.pick-order{color:#baf4c9;white-space:nowrap}
.builder-list{display:flex;flex-direction:column;gap:10px;margin:8px 0 12px}
.builder-slot{border:1px solid #47645d;border-radius:12px;padding:10px;background:#18292f}
.slot-head{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px}
.slot-head strong{font-size:.95rem}
.slot-resolved{display:block;color:#baf4c9;font-size:.82rem;min-height:1.2em;margin:-6px 0 8px}
.slot-resolved.warn{color:#f8b8b8}
.move-grid{display:grid;grid-template-columns:1fr;gap:4px}
.helper-row{display:flex;gap:8px;flex-wrap:wrap;margin:4px 0 10px}
details.subbox{border:1px solid #47645d;border-radius:12px;padding:10px;margin:10px 0 14px;background:#192a30}
details.subbox summary{cursor:pointer;font-weight:bold;min-height:36px;display:flex;align-items:center;justify-content:space-between;gap:8px}
#roster-notice{border:1px solid #9c8a4a;border-radius:10px;padding:8px 10px;background:#2f2b18;color:#f5e6a8;margin:8px 0}
#selection-time{font-variant-numeric:tabular-nums}
.pick input{width:20px;height:20px;flex:none;margin:2px}fieldset{min-width:0;border:0;padding:0;margin:8px 0}
ul{padding-inline-start:20px}li{margin:4px 0}
#status{min-height:1.5em;color:#cde9d9}#controls{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
#actions{margin:10px 0}.arena{background:#15292d;padding:10px;border-radius:12px}
#battle p,#battle h3{margin:5px 0}.arena meter{width:100%;height:16px;display:block}
#prompt{min-height:1.2em;color:#ffe6a0}#actions button{min-height:49px;touch-action:manipulation}
#actions button[data-queued=true]{outline:2px solid #f6df9a}
#actions [data-action^=switch_]{font-size:.9rem}
#autotap-wrap{display:flex;align-items:center;gap:7px;min-height:40px}
#battle[data-prompt=true] #phase{color:#ffe6a0}#result{font-weight:bold;font-size:1.25rem}
/* The playing field is one tap surface, with separate controls above it. */
#battle{padding:10px;background:#193234}#battle h2{margin:0}
.battle-top,.arena-heading,.battle-options{display:flex;align-items:center;justify-content:space-between;gap:8px}
.battle-top #clock,.arena-heading small,.battle-options{font-size:.82rem}
.arena-stage{position:relative;isolation:isolate;min-height:236px;display:flex;flex-direction:column;justify-content:space-between;
  gap:36px;padding:10px;border:1px solid #79a18c;border-radius:18px;overflow:hidden;
  background:radial-gradient(ellipse at 73% 43%,#96c0ad 0 12%,transparent 13%),radial-gradient(ellipse at 28% 67%,#b2c9a2 0 17%,transparent 18%),
  linear-gradient(#4d8184 0 42%,#77966d 42% 100%)}
.arena-stage .arena{position:relative;z-index:1;width:min(86%,330px);padding:7px 9px;background:#14282bf5;pointer-events:none}
.arena-stage .enemy{align-self:flex-end}
.arena-stage .arena h3{font-size:.98rem;line-height:1.2}
.arena-stage meter{height:13px}.arena-stage #own-energy{height:9px}
.arena-heading small{white-space:nowrap;color:#d1ebe4}.arena-extra{font-size:.8rem;color:#d5eadb}
#battle-tap{min-height:44px;z-index:0;position:absolute;inset:0;width:100%;border:0;background:transparent;padding:0;
  touch-action:manipulation;box-shadow:none}#battle-tap:focus-visible{outline-offset:-4px}
#battle-tap span{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);padding:5px 9px;border-radius:20px;
  background:#14282be8;white-space:nowrap;font-size:.8rem}
#battle[data-prompt=true] #battle-tap{pointer-events:none}#wait-once[data-queued=true]{outline:2px solid #f6df9a}
#battle #prompt:empty{display:none}#actions button[data-action^=charge_]{border-radius:22px;background:linear-gradient(90deg,#236f65 var(--readiness,0%),#213d44 var(--readiness,0%))}
#actions button[data-action^=switch_]{background:#203f48}
#actions:has([data-action^=charge_]:not([hidden])){grid-template-columns:repeat(6,minmax(0,1fr))}
#actions:has([data-action^=charge_]:not([hidden])) button{grid-column:span 3}
#actions:has([data-action=charge_2]:not([hidden])) [data-action^=charge_]{grid-column:span 2}
.battle-options{flex-wrap:wrap;justify-content:flex-start}.battle-options button{min-height:44px}
#autotap-wrap{margin-right:auto}.battle-info{margin:3px 0}.battle-info summary{min-height:44px;display:flex;align-items:center;cursor:pointer}
.battle-info label{display:flex;min-height:44px;align-items:center;gap:8px}.battle-info input{width:18px;height:18px}
#battle-hint{color:inherit;background:#20363a;border:1px solid #91bba8;border-radius:18px;
  width:min(400px,calc(100% - 24px));max-height:80dvh;padding:16px;overflow:auto}
#battle-hint::backdrop{background:#081713ab}#battle-hint h3{margin-top:0}#battle-hint button{width:100%}
#hint-choice{font-size:1.16rem;font-weight:700;color:#d0f9dc}
</style></head><body><main>
<nav><a href="/app/party">← パーティ作成</a></nav>
<h1>練習対戦</h1>
<p id="status" role="status" aria-live="polite"></p>
<p id="disguise-model" hidden>ばけのかわの計算には仮仕様を使用します。</p>
<section id="login" hidden><h2>ログイン</h2>
<form id="login-form"><label for="key">接続キー</label><input id="key" type="password" required>
<button>接続</button></form></section>
<section id="setup" hidden><h2>対戦パーティの準備</h2>
<label for="practice-format">形式</label>
<select id="practice-format"><option value="preview">6体見せ合いから3体選出</option><option value="quick">3体ですぐ対戦</option></select>
<div id="six-setup">
<label for="own-source">自分の編成方法</label>
<select id="own-source">
<option value="saved">保存パーティを使う</option>
<option value="custom">自由編成（6体・保存不要）</option></select>
<div id="own-saved-wrap">
<label for="own">自分</label><select id="own"></select>
</div>
<div id="own-custom-wrap" hidden>
<div class="helper-row"><button id="copy-own-saved" class="ghost" type="button">選択中の保存パーティをコピー</button></div>
<div id="own-custom-slots" class="builder-list"></div>
</div>
<label for="cpu-mode">CPUの編成モード</label>
<select id="cpu-mode" aria-describedby="cpu-description">
<option value="manual">手動</option><option value="random">ランダム</option>
<option value="counter">苦手な相手</option><option value="meta">環境重視</option>
<option value="mirror">ミラーマッチ</option></select>
<p id="cpu-description"></p>
<div id="manual-opponent">
<label for="opponent-source">CPUの指定方法</label>
<select id="opponent-source">
<option value="saved">保存パーティを使う</option>
<option value="custom">自由編成（6体・保存不要）</option></select>
<div id="cpu-saved-wrap">
<label for="opponent">CPUの保存パーティ</label><select id="opponent"></select>
</div>
<div id="cpu-custom-wrap" hidden>
<div class="helper-row"><button id="copy-cpu-saved" class="ghost" type="button">保存した相手をコピー</button></div>
<div id="cpu-custom-slots" class="builder-list"></div>
</div>
</div>
<details id="cpu-fixed-wrap" class="subbox" hidden>
<summary><span>CPUの固定枠（0〜6体・任意）</span><small id="cpu-fixed-summary">固定 0 体 · 自動補完 6 体</small></summary>
<p>指定したポケモン・形態・技構成は変更せず、未指定の枠だけを相互補完と強さを評価して自動補完します。</p>
<div id="cpu-fixed-slots" class="builder-list"></div>
</details>
<label for="timer-seconds">選出タイマー（秒）</label>
<input id="timer-seconds" type="number" min="1" max="300" value="90" required aria-describedby="timer-info">
<p id="timer-info">1〜300秒。時間切れは通知のみです。</p>
<button id="start">見せ合いを始める</button></div>
<div id="three-setup" hidden>
<p>1体目が先発です。スーパーリーグで、見せ合いをせずに始まります。</p>
<div id="quick-own-slots" class="builder-list"></div>
<label for="quick-opponent">相手の3体</label>
<select id="quick-opponent"><option value="mirror">同じ種族と技（ミラーマッチ）</option><option value="custom">指定する</option></select>
<div id="quick-cpu-slots" class="builder-list" hidden></div>
<button id="quick-start">3対3を始める</button>
</div></section>
<section id="preview" hidden><h2>3体を選ぶ</h2>
<p>チェック順が先発・2番手・3番手になります。</p>
<p id="roster-notice" role="note" hidden></p>
<p id="selection-time" role="timer" aria-label="選出の残り時間"></p>
<p id="selection-expired" role="status" aria-live="polite"></p>
<div class="grid preview-grid">
<fieldset><legend id="selection-count">自分 0 / 3</legend><ul id="picks"></ul></fieldset>
<div><h3>CPUの6体</h3><ul id="preview-enemy"></ul></div>
</div>
<button id="select-three">対戦開始</button></section>
<section id="battle" hidden>
<div class="battle-top"><h2 id="phase" aria-live="polite"></h2><p id="clock"></p></div>
<div class="arena-stage">
<button id="battle-tap" type="button" aria-label="対戦フィールドをタップして通常技"><span id="tap-caption">自動で通常技</span></button>
<div class="arena enemy">
<div class="arena-heading"><h3 id="active-enemy"></h3><small id="enemy-remaining"></small></div>
<meter id="enemy-hp" min="0" max="100" aria-label="相手の推定HP"></meter>
<p id="last-move" class="arena-extra" data-info="lastmove"></p>
<p id="enemy-count" class="arena-extra" data-info="counts" hidden></p>
</div>
<div class="arena own">
<div class="arena-heading"><h3 id="active-own"></h3><small id="own-remaining"></small></div>
<meter id="own-hp" min="0" max="100" aria-label="自分のHP"></meter>
<div data-info="energy"><p id="energy" class="arena-extra"></p><meter id="own-energy" min="0" max="100" aria-label="自分のゲージ"></meter></div>
<p id="own-count" class="arena-extra" data-info="counts" hidden></p>
<p id="switch-clock" class="arena-extra" data-info="switch"></p>
</div></div>
<p id="prompt" role="timer" aria-label="対戦中の選択猶予"></p>
<div id="actions" class="grid" aria-label="対戦操作"></div>
<div class="battle-options">
<label id="autotap-wrap"><input type="checkbox" id="autotap" checked>通常技を自動で打つ</label>
<button id="wait-once" type="button" class="ghost">1ターン待つ</button>
<button id="hint-open" type="button" aria-haspopup="dialog">おすすめ</button>
</div>
<details class="battle-info"><summary>表示する情報</summary>
<label><input type="checkbox" data-show="energy" checked>自分のHP・ゲージ数値</label>
<label><input type="checkbox" data-show="counts">通常技の回数（直近ログ）</label>
<label><input type="checkbox" data-show="needs">ゲージ技まであと何回（目安）</label>
<label><input type="checkbox" data-show="lastmove" checked>相手が最後に使った技</label>
<label><input type="checkbox" data-show="switch" checked>交代の残り時間</label>
</details>
<details class="subbox"><summary>控え・公開された相手</summary>
<div class="grid"><div><h3 id="own-heading"></h3><ul id="own-team"></ul></div>
<div><h3 id="enemy-heading"></h3><ul id="enemy-team"></ul></div></div></details>
<dialog id="battle-hint" aria-labelledby="hint-title">
<h3 id="hint-title">おすすめ · 対戦を一時停止中</h3>
<p id="hint-choice"></p><p id="hint-reason"></p>
<p class="arena-extra">いま画面に見えている情報からの目安です。相手の未公開の技・控えは使いません。</p>
<button id="hint-close" type="button" autofocus>閉じて対戦を再開</button>
</dialog>
</section>
<section id="end" hidden><h2>対戦結果</h2><p id="result" role="status"></p><p id="result-clock"></p>
<div id="review-wrap" hidden>
  <button id="review">勝ち方・もっと楽に勝つ手を調べる</button>
  <div id="review-output" aria-live="polite"></div>
</div>
<div class="helper-row"><button id="rematch" hidden>同じ相手でもう一度（3体を選び直す）</button></div></section>
<div id="controls" hidden><button id="refresh" hidden>状態を取得し直す</button><button id="close">対戦を終了</button></div>
<datalist id="species-list"></datalist>
</main><script>
'use strict';
const $ = id => document.getElementById(id);
const route = 'team-battle/';
let key='', catalog={}, moves={}, speciesAliases={}, current=null, loaded=false, busy=false, stale=false;
const picks = [];
let selectionDeadline=0, selectionTimer=null, selectionSeconds=90;
const TURN_MS=500, SHIELD_PROMPT_MS=5000, REPLACE_PROMPT_MS=8000;
let battleTimer=null, promptUntil=0, promptTimer=null, promptKind='', nextTickAt=0, queuedInput=null, pausedAt=null;
const actionButtons=new Map();
const visibleActions=['charge_0','charge_1','charge_2','shield_yes','shield_no','switch_0','switch_1','switch_2'];
for(const action of visibleActions){
  const button=document.createElement('button');
  button.type='button';
  button.dataset.action=action;
  button.hidden=true;
  button.addEventListener('click',()=>chooseBattleAction(action));
  $('actions').append(button);
  actionButtons.set(action,button);
}
const emptySlots = (length=6) => Array.from({length},()=>({species:'',fast:'',charged1:'',charged2:''}));
const ownSlots = emptySlots();
const cpuSlots = emptySlots();
const fixedSlots = emptySlots();
const quickOwnSlots=emptySlots(3), quickCpuSlots=emptySlots(3);
let confirmedCpuFixed = new Set();
const cpuDescriptions={
  manual:'保存済みまたは自由編成の相手6体を使い、CPUが3体を抽選します。',
  random:'相互補完と強さを評価した複数の完成パーティ候補から6体と3体を抽選します。',
  counter:'自分の公開6体と環境メタの両方に対して補完が効く6体と3体を編成します。',
  meta:'通常スーパーリーグ環境に対して相互補完と柔軟性を評価して編成します。',
  mirror:'自分と同じ種族・技の6体を標準個体値で編成します。'
};

function message(text){$('status').textContent=text;}
function name(id){return catalog[id]?.name_ja || catalog[id]?.name || id;}
function move(id){return moves[id]?.name_ja || moves[id]?.name || id;}
function isLegalSpecies(sid, entry){
  if(!entry) return false;
  if((entry.tags||[]).includes('mega')) return false;
  if(sid.startsWith('minior')) return false;
  return true;
}
function clauseOf(sid){
  const entry=catalog[sid];
  if(!entry) return sid;
  return String(entry.dex || sid.replace(/_shadow$/,''));
}
function normQuery(text){
  return String(text||'').normalize('NFKC').trim().replace(/\s+/g,' ').toLowerCase();
}
function buildSpeciesCatalogIndex(){
  speciesAliases={};
  const dl=$('species-list');
  dl.replaceChildren();
  const entries=Object.entries(catalog).filter(([sid,e])=>isLegalSpecies(sid,e))
    .sort((a,b)=>name(a[0]).localeCompare(name(b[0]),'ja'));
  for(const [sid,entry] of entries){
    const opt=document.createElement('option');
    opt.value=sid;
    opt.label=entry.name_ja ? entry.name_ja+' ('+sid+')' : (entry.name||sid);
    dl.append(opt);
    for(const rawAlias of [sid, entry.name_ja, entry.name, ...(entry.aliases||[])]){
      const k=normQuery(rawAlias);
      if(k) (speciesAliases[k]??=[]).push(sid);
    }
  }
}
function resolveSpecies(raw){
  const q=normQuery(raw);
  if(!q) return '';
  if(catalog[q] && isLegalSpecies(q,catalog[q])) return q;
  const paren=q.match(/\(([a-z0-9_]+)\)$/);
  if(paren && catalog[paren[1]] && isLegalSpecies(paren[1],catalog[paren[1]])) return paren[1];
  const exact=speciesAliases[q];
  if(exact?.length===1) return exact[0];
  if(exact?.length>1) return exact[0];
  return '';
}
function defaultMovesFor(sid){
  const entry=catalog[sid];
  if(!entry) return {fast:'',charged1:'',charged2:''};
  const fp=entry.fastMoves||[], cp=entry.chargedMoves||[];
  const dm=entry.default_moves||{};
  const fast=fp.includes(dm.fast)?dm.fast:(fp[0]||'');
  const c1=cp.includes(dm.charged1)?dm.charged1:(cp[0]||'');
  let c2=cp.includes(dm.charged2)&&dm.charged2!==c1?dm.charged2:(cp.find(m=>m!==c1)||'');
  return {fast,charged1:c1,charged2:c2};
}
function fillMoveSelect(sel, pool, chosen){
  sel.replaceChildren(...pool.map(m=>new Option(move(m),m)));
  if(chosen && pool.includes(chosen)) sel.value=chosen;
  else if(pool.length) sel.value=pool[0];
}
function syncSlotCard(card, slotObj, allowEmpty){
  const input=card.querySelector('.slot-species');
  const info=card.querySelector('.slot-resolved');
  const fSel=card.querySelector('.slot-fast');
  const c1Sel=card.querySelector('.slot-c1');
  const c2Sel=card.querySelector('.slot-c2');
  const raw=input.value.trim();
  const sid=resolveSpecies(raw);
  if(!raw){
    slotObj.species='';slotObj.fast='';slotObj.charged1='';slotObj.charged2='';
    info.textContent=allowEmpty?'未指定（自動補完）':'ポケモンを指定してください';
    info.className='slot-resolved'+(allowEmpty?'':' warn');
    for(const sel of [fSel,c1Sel,c2Sel]){sel.replaceChildren();sel.disabled=true;}
    return;
  }
  if(!sid){
    slotObj.species='';
    info.textContent='一致するポケモンが見つかりません';
    info.className='slot-resolved warn';
    for(const sel of [fSel,c1Sel,c2Sel]){sel.replaceChildren();sel.disabled=true;}
    return;
  }
  const changed=slotObj.species!==sid;
  slotObj.species=sid;
  const entry=catalog[sid];
  const defs=defaultMovesFor(sid);
  if(changed){
    slotObj.fast=defs.fast;
    slotObj.charged1=defs.charged1;
    slotObj.charged2=defs.charged2;
  }
  info.textContent=name(sid)+' ('+sid+')';
  info.className='slot-resolved';
  fSel.disabled=busy;c1Sel.disabled=busy;c2Sel.disabled=busy;
  fillMoveSelect(fSel, entry.fastMoves||[], slotObj.fast);
  fillMoveSelect(c1Sel, entry.chargedMoves||[], slotObj.charged1);
  fillMoveSelect(c2Sel, entry.chargedMoves||[], slotObj.charged2);
  slotObj.fast=fSel.value;
  slotObj.charged1=c1Sel.value;
  slotObj.charged2=c2Sel.value;
}
function buildSlotEditor(containerId, slots, {allowEmpty, labelPrefix}){
  const root=$(containerId);
  root.replaceChildren(...slots.map((slotObj,i)=>{
    const card=document.createElement('div');
    card.className='builder-slot';
    const head=document.createElement('div');
    head.className='slot-head';
    const title=document.createElement('strong');
    title.textContent=labelPrefix+' '+(i+1)+'体目';
    const clearBtn=document.createElement('button');
    clearBtn.type='button';
    clearBtn.className='ghost slot-clear';
    clearBtn.textContent='クリア';
    head.append(title,clearBtn);

    const spInput=document.createElement('input');
    spInput.type='search';
    spInput.className='slot-species';
    spInput.setAttribute('list','species-list');
    spInput.setAttribute('aria-label',labelPrefix+(i+1)+'体目のポケモン');
    spInput.placeholder='例：マリルリ / azumarill';

    const resolved=document.createElement('small');
    resolved.className='slot-resolved';

    const moveGrid=document.createElement('div');
    moveGrid.className='move-grid';
    const mkSel=(lbl,cls)=>{
      const w=document.createElement('label');
      w.textContent=lbl;
      const s=document.createElement('select');
      s.className=cls;
      w.append(s);
      return {w,s};
    };
    const fastW=mkSel('通常技','slot-fast');
    const c1W=mkSel('ゲージ技1','slot-c1');
    const c2W=mkSel('ゲージ技2','slot-c2');
    moveGrid.append(fastW.w,c1W.w,c2W.w);

    const refresh=()=>{
      syncSlotCard(card,slotObj,allowEmpty);
      updateSetupControls();
    };
    spInput.addEventListener('change',refresh);
    spInput.addEventListener('input',()=>{
      if(!spInput.value.trim() || resolveSpecies(spInput.value)) refresh();
    });
    clearBtn.addEventListener('click',()=>{
      spInput.value='';
      refresh();
    });
    fastW.s.addEventListener('change',()=>{slotObj.fast=fastW.s.value;updateSetupControls();});
    c1W.s.addEventListener('change',()=>{
      slotObj.charged1=c1W.s.value;
      if(slotObj.charged2===slotObj.charged1){
        const pool=catalog[slotObj.species]?.chargedMoves||[];
        const alt=pool.find(m=>m!==slotObj.charged1);
        if(alt){slotObj.charged2=alt;c2W.s.value=alt;}
      }
      updateSetupControls();
    });
    c2W.s.addEventListener('change',()=>{slotObj.charged2=c2W.s.value;updateSetupControls();});

    card.append(head,spInput,resolved,moveGrid);
    syncSlotCard(card,slotObj,allowEmpty);
    return card;
  }));
}
function applyRowsToEditor(containerId, slots, rows, allowEmpty){
  const cards=[...$(containerId).querySelectorAll('.builder-slot')];
  for(let i=0;i<6;i++){
    const src=rows[i]||{};
    const sid=String(src.species||'').trim().toLowerCase();
    slots[i].species=sid;
    slots[i].fast=src.fast||'';
    slots[i].charged1=src.charged1||'';
    slots[i].charged2=src.charged2||'';
    const card=cards[i];
    if(card){
      card.querySelector('.slot-species').value=sid;
      syncSlotCard(card,slots[i],allowEmpty);
    }
  }
  updateSetupControls();
}
function validateCustomRoster(slots, {requireAll}){
  const filled=[], seenClauses=new Set();
  for(let i=0;i<slots.length;i++){
    const s=slots[i];
    if(!s.species){
      if(requireAll) return {ok:false, reason:slots.length+'体すべて指定してください'};
      continue;
    }
    const c=clauseOf(s.species);
    if(seenClauses.has(c)) return {ok:false, reason:'同じ種族（図鑑番号）は重複指定できません'};
    seenClauses.add(c);
    if(!s.fast || !s.charged1 || !s.charged2 || s.charged1===s.charged2){
      return {ok:false, reason:(i+1)+'体目の技構成を確認してください'};
    }
    filled.push({species:s.species, fast:s.fast, charged1:s.charged1, charged2:s.charged2});
  }
  if(requireAll && filled.length!==slots.length) return {ok:false, reason:slots.length+'体すべて指定してください'};
  return {ok:true, members:filled};
}
function updateSetupControls(){
  const quick=$('practice-format').value==='quick';
  const mirror=$('quick-opponent').value==='mirror';
  $('six-setup').hidden=quick;
  $('three-setup').hidden=!quick;
  $('quick-cpu-slots').hidden=mirror;
  $('quick-start').disabled=busy||!validateCustomRoster(quickOwnSlots,{requireAll:true}).ok||
    (!mirror&&!validateCustomRoster(quickCpuSlots,{requireAll:true}).ok);
  $('practice-format').disabled=busy;
  $('quick-opponent').disabled=busy;
  const ownSrc=$('own-source').value;
  const oppSrc=$('opponent-source').value;
  const mode=$('cpu-mode').value;
  $('own-saved-wrap').hidden=ownSrc!=='saved';
  $('own-custom-wrap').hidden=ownSrc!=='custom';
  $('cpu-saved-wrap').hidden=oppSrc!=='saved';
  $('cpu-custom-wrap').hidden=oppSrc!=='custom';
  $('manual-opponent').hidden=mode!=='manual';
  $('cpu-fixed-wrap').hidden=!['random','counter','meta'].includes(mode);
  $('cpu-description').textContent=cpuDescriptions[mode];
  const fixedCount=fixedSlots.filter(s=>Boolean(s.species)).length;
  $('cpu-fixed-summary').textContent='固定 '+fixedCount+' 体 · 自動補完 '+(6-fixedCount)+' 体';

  let ready=true;
  if(ownSrc==='saved' && !$('own').value) ready=false;
  if(ownSrc==='custom' && !validateCustomRoster(ownSlots,{requireAll:true}).ok) ready=false;
  if(mode==='manual' && oppSrc==='custom' && !validateCustomRoster(cpuSlots,{requireAll:true}).ok) ready=false;
  if(['random','counter','meta'].includes(mode) && !validateCustomRoster(fixedSlots,{requireAll:false}).ok) ready=false;
  $('start').disabled=busy||!ready;
  $('copy-own-saved').disabled=busy||!$('own').value;
  $('copy-cpu-saved').disabled=busy||(!$('opponent').value && !$('own').value);

  for(const sel of document.querySelectorAll('.builder-list select')){
    const card=sel.closest('.builder-slot');
    const hasSp=Boolean(card && resolveSpecies(card.querySelector('.slot-species').value));
    sel.disabled=busy||!hasSp;
  }
  for(const inp of document.querySelectorAll('.slot-species, .slot-clear')) inp.disabled=busy;
}

function list(id, values){
  $(id).replaceChildren(...values.map(value=>{
    const row=document.createElement('li');
    row.textContent=value;
    return row;
  }));
}
async function api(path, payload={}){
  const headers={'Content-Type':'application/json'};
  if(key) headers.Authorization='Bearer '+key;
  const response=await fetch('/app-api/'+path,{method:'POST',headers,credentials:'same-origin',
    body:JSON.stringify(payload)});
  const data=await response.json().catch(()=>null);
  if(!response.ok || !data){
    const error=Error(data?.error || (response.status===401 ? '接続キーを入力してください。' : '通信に失敗しました。'));
    error.status=response.status;
    throw error;
  }
  return data;
}
function selectionAction(){
  return picks.join(',')+'|'+picks[0];
}
function selectionControls(){
  $('selection-count').textContent='自分 '+picks.length+' / 3';
  for(const [slot,box] of [...$('picks').querySelectorAll('input')].entries()){
    const position=picks.indexOf(slot)+1;
    box.disabled=busy||stale||(!box.checked&&picks.length===3);
    box.closest('label').querySelector('.pick-order').textContent=['','1 先発','2番手','3番手'][position];
  }
  $('select-three').disabled=busy||stale||picks.length!==3||
    !current.observation.legal_actions.includes(selectionAction());
}
function rosterDetails(species, moveIds){
  const details=document.createElement('span');
  const title=document.createElement('span');
  title.className='roster-name';
  title.textContent=name(species);
  details.append(title);
  if(moveIds.length){
    const fast=document.createElement('small'), charged=document.createElement('small');
    fast.textContent='通常技 '+move(moveIds[0]);
    charged.textContent='ゲージ技 '+moveIds.slice(1).map(move).join(' / ');
    details.append(fast,charged);
  }
  return details;
}
function renderPreview(view){
  $('roster-notice').hidden=!current?.roster_notice;
  $('roster-notice').textContent=current?.roster_notice||'';
  $('preview-enemy').replaceChildren(...view.opponent_public_six.map(row=>{
    const card=document.createElement('li');
    card.className='roster-card';
    const details=rosterDetails(row.species,row.known_moves);
    if(confirmedCpuFixed.has(row.species)){
      const mark=document.createElement('small');
      mark.className='roster-fixed';
      mark.textContent='指定した固定枠';
      details.prepend(mark);
    }
    card.append(details);
    return card;
  }));
  $('picks').replaceChildren(...view.own_six.map((row,slot)=>{
    const card=document.createElement('li'), label=document.createElement('label');
    card.className='roster-card';
    label.className='pick';
    const box=document.createElement('input'), order=document.createElement('small');
    order.className='pick-order';
    box.type='checkbox';
    box.checked=picks.includes(slot);
    box.addEventListener('change',()=>{
      if(box.checked) picks.push(slot);
      else picks.splice(picks.indexOf(slot),1);
      selectionControls();
    });
    const details=rosterDetails(row.species,[row.fast,row.charged1,row.charged2]);
    details.prepend(order);
    label.append(box,details);
    card.append(label);
    return card;
  }));
  selectionControls();
}
function showSelectionTime(){
  const seconds=Math.max(0,Math.ceil((selectionDeadline-Date.now())/1000));
  $('selection-time').textContent='残り '+seconds+' 秒';
  if(seconds===0){
    $('selection-expired').textContent='選出時間を過ぎました。引き続き選出できます。';
    stopSelectionTimer();
  }
}
function resetSelectionTimer(){
  stopSelectionTimer();
  $('selection-expired').textContent='';
  selectionDeadline=Date.now()+selectionSeconds*1000;
  selectionTimer=setInterval(showSelectionTime,250);
  showSelectionTime();
}
function stopSelectionTimer(){
  clearInterval(selectionTimer);
  selectionTimer=null;
}
function activeKey(view){
  return view?.own?.team?.[view.own.active_slot]?.combatant_id || view?.own?.team?.[view.own.active_slot]?.species;
}
function localPrompt(view){
  if(view?.phase==='shield'&&view.legal_actions.includes('shield_no')) return 'shield';
  if(view?.phase==='replace'&&view.legal_actions.some(action=>action.startsWith('switch_'))) return 'replace';
  return '';
}
function chooseBattleAction(action){
  const view=current?.observation;
  if(current?.status!=='battle'||stale||document.hidden||pausedAt!==null) return;
  if(localPrompt(view)){
    if(!busy&&view.legal_actions.includes(action)) step(action,true);
    return;
  }
  if(view.phase!=='turn'||!(view.legal_actions.includes(action)||action==='fast')) return;
  if(action==='fast'&&queuedInput&&queuedInput.action!=='fast'&&queuedInput.active===activeKey(view)) return;
  queuedInput={action,active:activeKey(view)};
  for(const [id,button] of actionButtons) button.dataset.queued=String(id===action);
  $('wait-once').dataset.queued=String(action==='wait');
}
function stopBattleClock({reset=false}={}){
  clearTimeout(battleTimer);battleTimer=null;
  clearInterval(promptTimer);promptTimer=null;
  if(reset){promptUntil=0;promptKind='';nextTickAt=0;queuedInput=null;}
}
function drawPrompt(){
  const area=$('prompt');
  area.textContent=promptKind?'残り '+Math.max(0,Math.ceil((promptUntil-(pausedAt??performance.now()))/1000))+' 秒':'';
}
function scheduleBattle(){
  stopBattleClock();
  if(current?.status!=='battle'||stale||document.hidden){
    stopBattleClock({reset:true});
    drawPrompt();return;
  }
  if(pausedAt!==null){drawPrompt();return;}
  if(busy) return;
  const view=current.observation, legal=view.legal_actions, kind=localPrompt(view);
  const now=performance.now();
  if(kind){
    queuedInput=null;
    if(promptKind!==kind||!promptUntil) promptUntil=now+(kind==='shield'?SHIELD_PROMPT_MS:REPLACE_PROMPT_MS);
    promptKind=kind;
    nextTickAt=0;
    drawPrompt();
    promptTimer=setInterval(drawPrompt,250);
    battleTimer=setTimeout(()=>{
      const fallback=kind==='shield'?'shield_no':legal.find(action=>action.startsWith('switch_'));
      if(fallback) step(fallback,true);
    },Math.max(0,promptUntil-now));
    return;
  }
  promptKind='';promptUntil=0;drawPrompt();
  // Wait for the next 500 ms turn without ever batching catch-up requests.
  // One request in flight preserves the authoritative revision under lag.
  if(nextTickAt<now) nextTickAt=now+TURN_MS;
  battleTimer=setTimeout(()=>{
    if(busy||stale||document.hidden||pausedAt!==null||current?.observation!==view) return;
    const requested=queuedInput?.active===activeKey(view)?queuedInput.action:null;
    const action=legal.includes(requested)?requested
      : view.phase==='turn'&&$('autotap').checked&&legal.includes('fast')?'fast'
      : legal.includes('wait')?'wait':null;
    // A fast tap during its cooldown is retained for the next legal window.
    if(action===requested||requested!=='fast') queuedInput=null;
    if(action) step(action,true);
  },Math.max(0,nextTickAt-now));
}
document.addEventListener('visibilitychange',()=>{
  stopBattleClock({reset:pausedAt===null});
  scheduleBattle();
});
function displayOptions(){
  for(const box of document.querySelectorAll('[data-show]'))
    for(const field of document.querySelectorAll('[data-info="'+box.dataset.show+'"]')) field.hidden=!box.checked;
}
for(const box of document.querySelectorAll('[data-show]')) box.addEventListener('change',()=>{
  if(current?.status==='battle') renderBattle(current.observation);
});
function updateHint(view,active){
  const legal=view.legal_actions, kind=localPrompt(view);
  const charge=active.charged_moves.find((_,i)=>legal.includes('charge_'+i));
  let choice, reason;
  if(kind==='shield'){
    if(legal.includes('shield_yes')&&active.hp*3<=active.max_hp){
      choice='シールドで場を守る候補';
      reason='自分のHPが3分の1以下です。今のポケモンを残したいなら盾が候補です。ダメージや生き残りは確定していません。';
    }else{
      choice='受けるか、シールドを使うか';
      reason='相手の技で倒されそうなら盾を検討。今のポケモンを残さなくてもよければ、後続に盾を温存する手もあります。';
    }
  }else if(kind==='replace'){
    const options=view.own.team.filter((_,i)=>legal.includes('switch_'+i));
    choice='次に出せるポケモン';
    reason=options.map(row=>name(row.species)+'（HP '+row.hp+'/'+row.max_hp+'）').join('、')+'。役割と相性を見て選びます。';
  }else if(charge){
    choice=move(charge.move_id)+'を今使う候補';
    reason='ゲージ '+active.energy_points+'／必要 '+charge.energy_cost+'。相手の盾や交代次第では温存する手もあります。';
  }else if(legal.includes('fast')){
    choice=move(active.fast_move)+'でゲージをためる';
    reason='いま押せるゲージ技はありません。交代可能なら、控えとの相性も見て判断できます。';
  }else{
    choice='次の操作可能なタイミングまで待つ';
    reason='技の硬直中など、いま行動できないタイミングがあります。';
  }
  $('hint-choice').textContent=choice;
  $('hint-reason').textContent=reason;
}
$('battle-tap').addEventListener('click',()=>{if(!$('autotap').checked) chooseBattleAction('fast');});
$('wait-once').addEventListener('click',()=>chooseBattleAction('wait'));
$('autotap').addEventListener('change',()=>{if(current?.status==='battle') renderBattle(current.observation);});
$('hint-open').addEventListener('click',()=>{
  if(current?.status!=='battle'||stale||pausedAt!==null||document.hidden) return;
  pausedAt=performance.now();
  stopBattleClock();
  drawPrompt();
  const view=current.observation;
  updateHint(view,view.own.team[view.own.active_slot]);
  $('battle-hint').showModal();
});
function resumeBattleFromHint(){
  if(pausedAt===null) return;
  const duration=performance.now()-pausedAt;
  pausedAt=null;
  if(promptUntil) promptUntil+=duration;
  if(nextTickAt) nextTickAt+=duration;
  render();
}
function closeBattleHint(){
  $('battle-hint').close();
  resumeBattleFromHint();
}
$('hint-close').addEventListener('click',closeBattleHint);
$('battle-hint').addEventListener('cancel',event=>{event.preventDefault();closeBattleHint();});
$('battle-hint').addEventListener('close',()=>{if(!$('battle-hint').open) resumeBattleFromHint();});
function renderBattle(view){
  const {own, opponent}=view;
  const active=own.team[own.active_slot];
  const kind=localPrompt(view);
  const phase=kind==='shield'?'相手のゲージ技！シールドは？':kind==='replace'?'次に出すポケモンを選ぶ':'対戦中';
  if($('phase').textContent!==phase) $('phase').textContent=phase;
  $('battle').dataset.prompt=String(Boolean(kind));
  $('clock').textContent='ターン '+view.turn+' · 経過 '+(view.elapsed_ms/1000)+'秒';
  $('own-heading').textContent='自分 · シールド '+own.shields;
  $('enemy-heading').textContent='CPU · シールド '+opponent.shields;
  const disguiseText=d=>d==='intact'?' · ばけのかわ未発動':d==='busted'?' · ばけのかわ発動済':'';
  $('active-own').textContent=name(active.species)+' · 盾 '+own.shields+disguiseText(active.disguise);
  $('active-enemy').textContent=name(opponent.active_species)+' · 盾 '+opponent.shields+disguiseText(opponent.active_disguise);
  $('own-hp').value=active.max_hp?100*active.hp/active.max_hp:0;
  const seen=opponent.revealed.find(row=>row.species===opponent.active_species);
  $('enemy-hp').value=(seen?.hp_bucket_5pct||0)*5;
  $('own-energy').value=active.energy_points;
  $('own-remaining').textContent='残り '+own.team.filter(row=>row.hp>0).length+'体';
  $('enemy-remaining').textContent='残り '+Math.max(0,3-opponent.revealed.filter(row=>row.fainted).length)+'体';
  $('own-count').textContent='直近の通常技：'+view.recent_events.filter(e=>e.actor==='self'&&e.kind==='fast'&&e.species===active.species).length+'回';
  $('enemy-count').textContent='直近に見えた通常技：'+view.recent_events.filter(e=>e.actor==='opponent'&&e.kind==='fast'&&e.species===opponent.active_species).length+'回';
  $('tap-caption').textContent=$('autotap').checked?'自動で通常技':'フィールドをタップ';
  $('battle-tap').disabled=stale||Boolean(kind)||$('autotap').checked;
  $('wait-once').hidden=Boolean(kind);
  $('wait-once').disabled=stale||!view.legal_actions.includes('wait');
  $('wait-once').dataset.queued=String(queuedInput?.action==='wait');
  $('hint-open').disabled=stale;
  if(pausedAt!==null) updateHint(view,active);
  displayOptions();
  $('energy').textContent='HP '+active.hp+'/'+active.max_hp+' · ゲージ '+active.energy_points;
  $('switch-clock').textContent=own.switch_timer_ms>500?'交代まで 約'+Math.ceil(own.switch_timer_ms/1000)+'秒':'交代可能';
  list('own-team',own.team.map((row,i)=>(i===own.active_slot?'場：':'')+name(row.species)+
    ' · HP '+row.hp+'/'+row.max_hp+' · ゲージ '+row.energy_points+disguiseText(row.disguise)));
  list('enemy-team',opponent.revealed.map(row=>(row.species===opponent.active_species?'場：':'')+
    name(row.species)+' · '+(row.fainted?'ひんし':'HP 約'+row.hp_bucket_5pct*5+'%')+disguiseText(row.disguise)));
  const latest=[...view.recent_events].reverse().find(event=>event.move_id && event.actor==='opponent');
  $('last-move').textContent=latest?'直前：'+move(latest.move_id):'';
  const labels={shield_yes:'シールドを使う',shield_no:'使わない'};
  const showNeeds=document.querySelector('[data-show="needs"]').checked;
  for(const [i,charged] of active.charged_moves.entries()){
    const gain=moves[active.fast_move]?.energyGain;
    const left=Math.max(0,charged.energy_cost-active.energy_points);
    const estimate=Number.isFinite(gain)&&gain>0?' · あと約'+Math.ceil(left/gain)+'回':' · 回数不明';
    labels['charge_'+i]=move(charged.move_id)+' · '+charged.energy_cost+(showNeeds?estimate:'');
    actionButtons.get('charge_'+i)?.style.setProperty('--readiness',
      (charged.energy_cost>0?Math.min(100,100*active.energy_points/charged.energy_cost):0)+'%');
  }
  for(const [i,row] of own.team.entries()) if(i!==own.active_slot&&row.hp>0) labels['switch_'+i]=name(row.species)+'に交代';
  for(const [action,button] of actionButtons){
    const isPromptAction=kind==='shield'?action.startsWith('shield_'):kind==='replace'?action.startsWith('switch_'):false;
    button.hidden=!labels[action]||(kind?!isPromptAction:action.startsWith('shield_'));
    button.disabled=stale||(kind?busy||!view.legal_actions.includes(action)
      : action!=='fast'&&!view.legal_actions.includes(action));
    if(button.textContent!==labels[action]) button.textContent=labels[action]||'';
    button.dataset.queued=String(queuedInput?.action===action);
  }
}
function render(){
  const view=current?.observation;
  $('disguise-model').hidden=current?.disguise_model!=='provisional-v1';
  $('login').hidden=loaded;
  $('setup').hidden=!loaded||!!current;
  $('preview').hidden=current?.status!=='select_three';
  $('battle').hidden=current?.status!=='battle';
  $('end').hidden=!current||!!view;
  $('controls').hidden=!current;
  $('refresh').hidden=!stale;
  $('refresh').disabled=busy;
  $('close').disabled=busy;
  $('close').textContent=view?'対戦を終了':'パーティ選択に戻る';
  $('own').disabled=busy;
  $('own-source').disabled=busy;
  $('opponent').disabled=busy;
  $('opponent-source').disabled=busy;
  $('cpu-mode').disabled=busy;
  $('timer-seconds').disabled=busy;
  $('login-form').querySelector('button').disabled=busy;
  updateSetupControls();
  if(current?.status==='select_three') renderPreview(view);
  else stopSelectionTimer();
  if(current?.status==='battle') renderBattle(view);
  else if(pausedAt!==null){
    pausedAt=null;
    if($('battle-hint').open) $('battle-hint').close();
  }
  scheduleBattle();
  $('rematch').hidden=!['terminated','truncated'].includes(current?.status);
  $('rematch').disabled=busy||stale;
  $('rematch').textContent=current?.mode==='quick_three'?'同じ3体ですぐ再戦':'同じ相手でもう一度（3体を選び直す）';
  $('review-wrap').hidden=current?.status!=='terminated';
  $('review').disabled=busy||stale;
  if(current&&!view){
    const labels={self_ko_win:'勝利',opponent_ko_win:'敗北',simultaneous_ko:'引き分け（同時KO）',
      timeout:'時間切れ',unsupported:'未対応の対戦条件',unavailable:'対戦エンジンに接続できません'};
    $('result').textContent=labels[current.result?.outcome || current.status]||'対戦終了';
    $('result-clock').textContent=current.result
      ? current.result.turns+'ターン · 経過 '+(current.result.elapsed_ms/1000)+'秒':'';
  }
}
function clearBattle(){
  current=null;
  $('review-output').replaceChildren();
  confirmedCpuFixed=new Set();
  stale=false;
  picks.length=0;
  stopSelectionTimer();
}
async function perform(task,{quiet=false}={}){
  if(busy) return;
  busy=true;
  render();
  if(!quiet) message('');
  try{await task();}
  catch(error){message(error.message);}
  finally{busy=false;render();}
}
async function loadParties(){
  const {items}=await api('party/list');
  const options=()=>items.map(party=>new Option(party.name,party.id));
  $('own').replaceChildren(new Option('選択してください',''),...options());
  $('opponent').replaceChildren(new Option('自分のパーティに保存した相手',''),...options());
  loaded=true;
  if(!items.length){
    $('own-source').value='custom';
    message('保存パーティがありません。「自由編成（6体）」でそのまま対戦できます。');
  }
  const data=await api('catalog').catch(()=>null);
  catalog=data?.species||{};
  moves=data?.moves||{};
  buildSpeciesCatalogIndex();
  buildSlotEditor('own-custom-slots', ownSlots, {allowEmpty:false, labelPrefix:'自分'});
  buildSlotEditor('cpu-custom-slots', cpuSlots, {allowEmpty:false, labelPrefix:'CPU'});
  buildSlotEditor('cpu-fixed-slots', fixedSlots, {allowEmpty:true, labelPrefix:'CPU固定'});
  buildSlotEditor('quick-own-slots',quickOwnSlots,{allowEmpty:false,labelPrefix:'自分'});
  buildSlotEditor('quick-cpu-slots',quickCpuSlots,{allowEmpty:false,labelPrefix:'CPU'});
}
async function syncState(battle_id){
  stale=true;
  try{
    current=await api(route+'state',{battle_id});
    stale=false;
  }catch(error){
    if(error.status===404){
      clearBattle();
      message('対戦セッションが見つかりません。パーティ選択からやり直してください。');
      return;
    }
    throw Error('状態を取得できませんでした。「状態を取得し直す」を押してください。');
  }
}
function step(action,paced=false){
  if(paced){
    if(busy||stale||document.hidden||pausedAt!==null||current?.status!=='battle') return;
    nextTickAt=performance.now()+TURN_MS;
    if(localPrompt(current.observation)) {promptKind='';promptUntil=0;}
  }
  perform(async()=>{
    const {battle_id,revision}=current;
    try{current=await api(route+'step',{battle_id,revision,action});}
    catch(error){
      queuedInput=null;
      if(error.status!==409 && error.status && error.status<500) {
        if(error.status===404) clearBattle();
        else if(paced) stale=true;
        throw error;
      }
      await syncState(battle_id);
      if(current?.observation) message('対戦状態を更新しました。現在の操作を選んでください。');
    }
  },{quiet:paced});
}
$('login-form').addEventListener('submit',event=>{
  event.preventDefault();
  if(busy) return;
  key=$('key').value.trim();
  $('key').value='';
  perform(loadParties);
});
$('own').addEventListener('change',updateSetupControls);
$('own-source').addEventListener('change',updateSetupControls);
$('opponent').addEventListener('change',updateSetupControls);
$('opponent-source').addEventListener('change',updateSetupControls);
$('cpu-mode').addEventListener('change',updateSetupControls);
$('copy-own-saved').addEventListener('click',()=>perform(async()=>{
  const id=$('own').value;
  if(!id) return;
  const p=await api('party/get',{id});
  applyRowsToEditor('own-custom-slots', ownSlots, p.members||[], false);
}));
$('copy-cpu-saved').addEventListener('click',()=>perform(async()=>{
  const oppId=$('opponent').value, ownId=$('own').value;
  const p=await api('party/get',{id:oppId||ownId});
  const rows=oppId ? (p.members||[]) : (p.opponents||[]);
  applyRowsToEditor('cpu-custom-slots', cpuSlots, rows, false);
}));
updateSetupControls();
$('practice-format').addEventListener('change',updateSetupControls);
$('quick-opponent').addEventListener('change',updateSetupControls);
$('quick-start').addEventListener('click',()=>perform(async()=>{
  const own=validateCustomRoster(quickOwnSlots,{requireAll:true});
  if(!own.ok) throw Error(own.reason);
  const payload={quick_three:true,own_members:own.members};
  if($('quick-opponent').value==='custom'){
    const opponent=validateCustomRoster(quickCpuSlots,{requireAll:true});
    if(!opponent.ok) throw Error(opponent.reason);
    payload.opponent_members=opponent.members;
  }
  current=await api(route+'start',payload);
}));
$('start').addEventListener('click',()=>{
  const timer=$('timer-seconds');
  if(!timer.reportValidity()) return;
  const seconds=timer.valueAsNumber;
  perform(async()=>{
    const mode=$('cpu-mode').value;
    const payload={cpu_mode:mode};
    if($('own-source').value==='saved'){
      payload.party_id=$('own').value;
    }else{
      const check=validateCustomRoster(ownSlots,{requireAll:true});
      if(!check.ok) throw Error(check.reason);
      payload.own_members=check.members;
    }
    if(mode==='manual'){
      if($('opponent-source').value==='saved'){
        if($('opponent').value) payload.opponent_party_id=$('opponent').value;
      }else{
        const check=validateCustomRoster(cpuSlots,{requireAll:true});
        if(!check.ok) throw Error(check.reason);
        payload.opponent_members=check.members;
      }
    }else if(['random','counter','meta'].includes(mode)){
      const check=validateCustomRoster(fixedSlots,{requireAll:false});
      if(!check.ok) throw Error(check.reason);
      if(check.members.length) payload.cpu_fixed=check.members;
    }
    current=await api(route+'start',payload);
    confirmedCpuFixed=new Set((payload.cpu_fixed||[]).map(row=>row.species));
    selectionSeconds=seconds;
    resetSelectionTimer();
  });
});
$('select-three').addEventListener('click',()=>step(selectionAction()));
$('rematch').addEventListener('click',()=>perform(async()=>{
  const {battle_id,revision}=current;
  try{current=await api(route+'rematch',{battle_id,revision});}
  catch(error){if(error.status!==409) throw error;await syncState(battle_id);}
  if(current?.status==='select_three'){
    picks.length=0;resetSelectionTimer();
  }
  if(current?.status==='select_three'||current?.status==='battle') $('review-output').replaceChildren();
}));
$('review').addEventListener('click',()=>perform(async()=>{
  const {battle_id,revision}=current, output=$('review-output');
  output.textContent='対戦を再現して、別の行動を試しています…';
  let report;
  try{report=await api(route+'review',{battle_id,revision});}
  catch(error){output.textContent='試算できませんでした。';throw error;}
  output.replaceChildren();
  const paragraph=text=>{
    const row=document.createElement('p');row.textContent=text;output.append(row);
  };
  if(report.status!=='complete'){
    paragraph('同じ対戦を再現できなかったため、改善案は表示しません。');return;
  }
  const result=report.recommendation;
  if(!result) paragraph('試した '+report.tested+' 通りでは、より良い結果を確認できませんでした。');
  else{
    const advice={
      charge_now:()=>move(result.move_id)+'をこのカウントで打つ',
      charge_later:()=> '通常技をもう1回使ってから'+move(result.move_id)+'を打つ',
      other_charge:()=> '代わりに'+move(result.move_id)+'を打つ',
      shield:()=> result.use_shield?'シールドを使う':'シールドを使わずに受ける',
      switch:()=>name(result.target)+'に交代する',
    };
    paragraph(result.turn+'ターン目 · '+name(result.species)+'（場に出てから通常技 '+result.fast_count+' 回命中）: '+advice[result.type]());
    const labels={self_ko_win:'勝利',opponent_ko_win:'敗北',simultaneous_ko:'引き分け'};
    const summary=row=>labels[row.outcome]+'・チーム残HP '+row.hp_percent+'%・残り盾 '+row.shields+'枚・'+row.turns+'ターン';
    paragraph('実際：'+summary(report.actual));
    paragraph('別の手を選ぶと：'+summary(result.result));
  }
  paragraph('同じCPUと乱数で、その一手だけを変えて試算しました。その後はどちらも同じ自動操作です。対人戦での最適解ではありません。');
}));
$('refresh').addEventListener('click',()=>perform(()=>syncState(current.battle_id)));
$('close').addEventListener('click',()=>perform(async()=>{
  const {battle_id}=current;
  try{await api(route+'close',{battle_id});}
  catch(error){
    if(error.status===409){await syncState(battle_id);return;}
    if(error.status!==404) throw error;
  }
  clearBattle();
}));
perform(loadParties);
</script></body></html>'''
