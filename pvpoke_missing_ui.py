"""Mobile-first, owner-scoped missing Pokémon analysis page."""

HTML = r'''<!doctype html>
<html lang="ja">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>不足ポケモン分析</title>
<style>
:root{color-scheme:dark;font:16px/1.55 system-ui,sans-serif;color:#e7f4ec;background:#122126;--muted:#b5cdc2;--border:#4e7066;--surface:#203438;--inset:#172a2e;--accent:#bdebd0}
[hidden]{display:none!important}*{box-sizing:border-box}body{margin:0}main{max-width:48rem;margin:auto;padding:1rem max(12px,env(safe-area-inset-right)) 3rem max(12px,env(safe-area-inset-left))}main>*+*{margin-top:1rem}
h1,h2,h3,p{margin:0}h1{font-size:clamp(1.75rem,6vw,2.25rem)}h2{font-size:1.15rem}h3{font-size:1rem}header p,.intro,.muted,legend,small{color:var(--muted)}header p,.intro{margin-top:.4rem}
nav,.actions,.tags{display:flex;flex-wrap:wrap;gap:.55rem;align-items:center}a{color:var(--accent)}nav a{padding:.5rem .25rem;min-height:44px}
section,.panel{min-width:0;padding:clamp(.75rem,3vw,1.2rem);background:var(--surface);border:1px solid var(--border);border-radius:1rem}.stack{display:grid;gap:.75rem}.stack>*{min-width:0}
fieldset{border:0;padding:0;margin:0;min-width:0}legend{font-size:.875rem;padding:0}label{display:grid;min-width:0;gap:.2rem;font-size:.875rem;font-weight:600}
input,select,button{font:inherit;color:inherit;min-height:44px;border:1px solid #698f81;border-radius:.65rem}input,select{width:100%;min-width:0;padding:.45rem .55rem;background:var(--inset);font-size:1rem}button{background:#35594d;padding:.45rem .75rem;cursor:pointer}button:disabled{opacity:.55;cursor:default}button.primary{background:var(--accent);color:#112b23;font-weight:700;border-color:var(--accent)}button.quiet{background:var(--inset)}
:focus-visible{outline:2px solid #d4f8a9;outline-offset:3px}summary{min-height:44px;padding:.58rem 0;cursor:pointer;font-weight:650;overflow-wrap:anywhere}summary+*{margin-top:.35rem}
.grid{display:grid;gap:.55rem;grid-template-columns:repeat(2,minmax(0,1fr))}.ivs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:.55rem}.wide{grid-column:1/-1}
.edit,.role,.candidate,.match{border:1px solid var(--border);border-radius:.8rem;background:var(--inset);padding:0 .7rem}.edit[open],.role[open],.candidate[open],.match[open]{padding-bottom:.7rem}.role,.match{background:#263f40}
.tag{display:inline-block;border:1px solid #74978b;border-radius:99px;padding:.12rem .5rem;font-size:.85rem}.tag.good{color:#c9fad6}.tag.wait{color:#f7e0a7}.tag.fail{color:#ffc6c0}
.status{padding:.65rem .85rem;border-left:3px solid var(--accent);background:var(--inset);white-space:pre-wrap}.status[data-error=true]{border-color:#ffaaa2;color:#ffd5d1}
.check{display:flex;align-items:center;gap:.6rem;min-height:44px}.check input{width:1.15rem;height:1.15rem;min-height:0;flex:none}.comparisons,.inventory{padding-left:1.1rem;margin:0}.comparisons li+li,.inventory li+li{margin-top:.55rem}
.record{padding:.45rem 0}.record summary{font-size:.875rem}.break{overflow-wrap:anywhere}.results{scroll-margin-top:1rem}
.guide-banner{padding:.75rem .95rem;border:1px solid var(--accent);border-left:5px solid var(--accent);border-radius:.85rem;background:rgba(189,235,208,.09);font-size:.92rem}
.step-pill{display:inline-block;padding:.1rem .55rem;margin-right:.4rem;border-radius:99px;background:var(--accent);color:#112b23;font-weight:800;font-size:.8rem}
.guide-hint{display:inline-flex;align-items:center;gap:.3rem;padding:.25rem .6rem;margin:.35rem 0;border-radius:.6rem;background:rgba(189,235,208,.15);border-left:3px solid var(--accent);color:var(--accent);font-size:.84rem;font-weight:700}
.decision-grid{display:grid;gap:.65rem;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr))}
.decision-grid>div{min-width:0;padding:.65rem;background:var(--inset);border-radius:.65rem;overflow-wrap:anywhere}.decision-grid ul{margin:.35rem 0 0}.decision-grid li+li{margin-top:.4rem}.decision-grid button{text-align:left;max-width:100%;overflow-wrap:anywhere}
.focus-box{border:1px solid rgba(189,235,208,.45);border-radius:1rem}
@media(min-width:40rem){.moves{grid-template-columns:repeat(3,minmax(0,1fr))}.moves .wide{grid-column:auto}}
@media(max-width:24rem){.actions button{max-width:100%}.match{padding-left:.45rem;padding-right:.45rem}}
</style></head>
<body><main>
<nav aria-label="アプリ内ナビゲーション"><a href="/app">← 個体値厳選</a><a href="/app/party">パーティ作成</a></nav>
<header><h1>不足ポケモン分析</h1><p>スーパーリーグで必要な役割を決め、探したい個体と手持ちの候補を、同じ対面条件で比べます。</p></header>
<section id="login" hidden><form id="login-form" class="stack"><h2>アプリに接続</h2><label>接続キー<input id="credential" type="password" autocomplete="off" required></label><div class="actions"><button class="primary" data-action>接続する</button></div></form></section>
<p id="status" class="status" role="status" aria-live="polite">接続を確認しています。</p>
<div id="workspace" class="stack" hidden>
<div class="guide-banner" role="note"><strong>👉 全体の流れ：</strong><span class="step-pill">Step 1</span>基準個体を入力 ➜ <span class="step-pill">Step 2</span>対面相手を追加 ➜ <span class="step-pill">Step 3</span>下の「保存済みの対面結果を照合」をタップ</div>
<details id="evaluation-history-panel" class="edit"><summary>不足分析の評価履歴・推移</summary><div class="stack">
<p class="muted">保存済み評価を読み取り専用で表示します。同じ分析計画・役割条件・計算バージョンの記録だけを推移として比較します。古い結果は現在の所持状態を保証しません。</p>
<div class="actions"><button id="history-load" type="button" class="quiet" data-action>評価履歴を読み込む</button></div>
<p id="history-summary" class="muted">操作すると保存済み評価を新しい順で表示します。</p>
<ul id="history-items" class="inventory"></ul>
<div class="actions"><button id="history-more" type="button" class="quiet" data-action hidden>さらに古い履歴</button></div>
</div></details>
<details id="meta-import-panel" class="edit"><summary>保存済みメタプリセットから対面を取り込む</summary><div class="stack">
<p class="muted">メタの種族と技だけを取り込みます。相手のIV・レベルはプリセットにないため、対面計算前に手動で確認してください。既存の対面やメタを上書きしません。</p>
<div class="actions"><button id="meta-import-load" type="button" class="quiet" data-action>メタプリセット一覧を取得</button></div>
<label>メタプリセット<select id="meta-import-choice"><option value="">先に一覧を取得してください</option></select></label>
<div class="actions"><button id="meta-import-open" type="button" class="quiet" data-action>このメタのポケモンを表示</button></div>
<label>候補を絞り込む<input id="meta-import-filter" type="search" autocomplete="off" placeholder="種族名・技"></label>
<p id="meta-import-summary" class="muted">取り込む対面を個別に選択できます（最大6件）。</p>
<ul id="meta-import-items" class="inventory"></ul>
</div></details>
<form id="analysis-form" class="stack">
<section class="stack focus-box"><div><h2><span class="step-pill">Step 1</span>探したいポケモンと役割</h2><p class="intro">基準にする個体のフォルム・個体値・技を指定します（対戦時レベルはCP1500以下に自動調整）。</p><p class="guide-hint">👇 ここをタップして探したいポケモン名と個体値を入力（SL上限レベルは自動設定されます）</p></div>
<div id="reference"></div><div class="grid"><label>役割<select id="role"><option value="lead">初手</option><option value="safe_switch">引き先</option><option value="closer">締め</option><option value="coverage">苦手対面の補完</option></select></label><label>優先度<select id="priority"><option value="1">標準</option><option value="2">高い</option><option value="3">最優先</option></select></label></div></section>
<section class="stack focus-box"><div><h2><span class="step-pill">Step 2</span>確認する対面</h2><p class="intro">相手の構成と、自分が果たす条件を指定します。最大6件です。</p></div><div id="scenarios" class="stack"></div><p class="guide-hint">👇 ここをタップして確認したい相手対面を追加</p><div class="actions"><button id="add-scenario" type="button" class="quiet" data-action>対面を追加</button></div></section>
<section class="stack"><div><h2>比較する個体（任意）</h2><p class="intro">同じポケモンの別個体や、別のポケモンを最大7体追加できます。手持ちの確認は結果から行えます。</p></div><div id="alternatives" class="stack"></div><div class="actions"><button id="add-alternative" type="button" class="quiet" data-action>比較する個体を追加</button></div></section>
<p class="guide-hint">👇 入力が終わったらここをタップして照合を実行</p>
<div class="actions"><button id="evaluate" class="primary" data-action>👉 保存済みの対面結果を照合</button></div>
</form>
<section id="tactic-evidence-panel" data-sandbox="0" data-tactic-search="0" data-observed-search="0" class="results stack" hidden><h2>Sandbox戦術の根拠・保存済み戦術</h2>
<p>標準計算と指定戦術は別の結果です。実戦再現性は未検証で、所持・役割の判定は変更しません。</p>
<div id="fixed-tactic-controls" class="stack" hidden>
<h3>保存済み固定戦術の探索（読み取り専用）</h3>
<p class="muted">保存済みの固定戦術探索を最大6件まで選び、不足分析の評価結果と照合できます。</p>
<div class="actions"><button id="tactic-search-load" type="button" class="quiet" data-action hidden>保存済み固定戦術を読み込む</button><button id="tactic-evidence-read" type="button" data-action hidden>保存済み戦術を不足分析と照合</button></div>
<p id="tactic-search-summary" class="muted"></p>
<ul id="tactic-search-items" class="inventory"></ul>
<div class="actions"><button id="tactic-search-more" type="button" class="quiet" data-action hidden>さらに固定戦術を読み込む</button></div>
</div>
<div id="tactic-evidence-results" class="stack"></div>
<div id="observed-evidence-controls" class="stack" hidden>
<h3>観測履歴の共有方策（試験・参考）</h3>
<p class="muted">宣言した有限の相手候補と操作条件だけを確認します。通常の判定やランキングは変えません。</p>
<div class="actions"><button id="observed-search-load" type="button" class="quiet" data-action>保存済み観測探索を読み込む</button></div>
<p id="observed-search-summary" class="muted"></p>
<ul id="observed-search-items" class="inventory"></ul>
<div class="actions"><button id="observed-search-more" type="button" class="quiet" data-action hidden>さらに観測探索を読み込む</button></div>
<label>保存済み観測探索ID<input id="observed-search-id" type="text" maxlength="64" pattern="[0-9a-f]{64}" autocomplete="off" spellcheck="false" placeholder="Sandboxから戻ると自動入力・または一覧から選択"></label>
<p class="muted">下の個体カードから照合できます。個体・技・開始条件・相手対面が一致しなければ拒否します。</p>
</div>
<div id="sandbox-tactic-controls" class="stack" hidden>
<h3>保存済みSandbox戦術（読み取り専用一覧・Sandbox参照）</h3>
<p class="muted">Sandboxで保存した個別戦術を確認し、そのままSandbox画面で参照できます。</p>
<div class="actions"><button id="sandbox-tactic-load" type="button" class="quiet" data-action>保存済みSandbox戦術を読み込む</button></div>
<p id="sandbox-tactic-summary" class="muted"></p>
<ul id="sandbox-tactic-items" class="inventory"></ul>
</div></section>
<section id="results" class="results stack" aria-labelledby="results-heading" hidden><h2 id="results-heading" tabindex="-1">不足分析の結果</h2><p id="edited" class="muted" hidden>入力が変更されました。表示中の結果は前回の条件です。</p><div id="tournament-summary" class="stack"></div><div id="result-tree"></div></section>
<details id="inventory-panel" class="edit"><summary>手持ちポケモン一覧・ボックス確認範囲</summary>
<div class="stack">
<p class="muted">登録済みの個体一覧・変更履歴・ボックス確認範囲を閲覧および更新します。未登録・未確認の個体は「未所持」とはみなされません。</p>
<div class="grid">
<label>種族で絞り込み（任意）<input id="inventory-species" type="text" list="pokemon-list" autocomplete="off" placeholder="例：マリルリ（空欄で全種族）"></label>
<label>所持状態<select id="inventory-state"><option value="">すべて</option><option value="confirmed_owned">所持確認済み</option><option value="confirmed_absent">所持していないことを確認済み</option><option value="unknown">未確認</option></select></label>
</div>
<div class="actions"><button id="inventory-load" type="button" class="quiet" data-action>手持ち一覧を読み込む</button></div>
<p id="inventory-summary" class="muted">「手持ち一覧を読み込む」を押すと、登録済みの手持ちポケモンと確認範囲を取得します。</p>
<ul id="inventory-items" class="inventory"></ul>
<div class="actions"><button id="inventory-more" type="button" class="quiet" data-action hidden>次のページを読み込む</button></div>
<details id="scope-panel" class="match"><summary>ボックス確認範囲の記録</summary>
<div class="stack">
<p class="muted">検索式とボックス範囲を確認した事実を別記録として保存します。個体ごとの所持状態は自動変更されません。</p>
<ul id="scope-list" class="inventory"></ul>
<form id="scope-form" class="stack">
<label>確認したポケモン・フォルム<input id="scope-species" type="text" list="pokemon-list" autocomplete="off" required placeholder="例：マリルリ"></label>
<label>使用した検索式（任意）<input id="scope-search" type="text" maxlength="256" autocomplete="off" placeholder="例：0attack"></label>
<div class="grid">
<label>開始番号<input id="scope-start" type="number" min="1" max="100000" step="1" value="1" required></label>
<label>終了番号<input id="scope-end" type="number" min="1" max="100000" step="1" value="100" required></label>
</div>
<label class="check"><input id="scope-complete" type="checkbox">指定した範囲を最後まで確認した</label>
<label class="check"><input id="scope-absence" type="checkbox" disabled>確認範囲内に該当個体が不在だった（個別レコードは書き換えません）</label>
<div class="actions"><button id="scope-submit" class="quiet" data-action>確認範囲を記録</button></div>
</form>
</div></details>
</div></details>
</div>
<datalist id="pokemon-list"></datalist>
</main><script>
'use strict';
const $=id=>document.getElementById(id);
const maxAlternatives=7,maxScenarios=6;
const roles={lead:'初手',safe_switch:'引き先',closer:'締め',coverage:'苦手対面の補完'};
const priorities={1:'標準',2:'高い',3:'最優先'};
const metrics={hp:['自分の残りHP',10000],energy:['自分の残りゲージ',100],fast_damage:['通常技の総ダメージ',10000],charged_damage:['ゲージ技の総ダメージ',10000],charged_moves_resolved:['ゲージ技を撃った回数',2000],shields_forced:['相手に使わせたシールド',2],shields_remaining:['自分の残りシールド',2]};
const assessment={sufficient:['条件を満たす','good'],conditional:['開始ゲージ条件付きで達成','wait'],unavailable:['条件を満たさない','fail'],pending:['未評価の対面あり','wait']};
const gaps={covered:['所持確認済みの個体で充足','good'],gap:['比較した範囲で不足','fail'],ownership_confirmation_needed:['所持確認待ち','wait'],evidence_pending:['対戦証拠待ち','wait'],stale:['計算データ更新・再評価保留（旧結果を新結果として扱いません）','wait']};
const substitutes={sufficient:['十分に代替（この役割）','good'],conditional:['条件付き代替','wait'],unavailable:['代替不可（指定条件）','fail'],pending:['判定保留','wait']};
const outcomes={self_win:'勝ち',opponent_win:'負け',simultaneous_ko:'同時ひんし'};
const ownership={confirmed_owned:'所持確認済み',confirmed_absent:'所持していないことを確認済み',unknown:'未確認'};
const builds={exact:'個体値・CP・Lv・技が一致',unverified:'一致の判定に必要な情報が不足',different:'CP・Lv・技のいずれかが異なる'};
const PARTY_HANDOFF_KEY='pvpoke_party_handoff_v1';
function sendOwnedToParty(record,fallbackSpecies,fallbackMoves,fallbackIvs){
 const sid=String(record?.species_id||fallbackSpecies||'').trim().toLowerCase();
 if(!sid||!catalog[sid]){status('この個体の種族がカタログに見つかりません。');return;}
 const p=catalog[sid];
 const obs=record?.current_moves||{};
 const fb=fallbackMoves||{};
 const fast=(obs.fast&&(p.fastMoves||[]).includes(obs.fast))?obs.fast:(fb.fast&&(p.fastMoves||[]).includes(fb.fast))?fb.fast:(p.fastMoves?.[0]||'');
 const obsC=Array.isArray(obs.charged)?obs.charged:[];
 const fbC=Array.isArray(fb.charged)?fb.charged:[];
 const cPool=p.chargedMoves||[];
 const c1=(obsC[0]&&cPool.includes(obsC[0]))?obsC[0]:(fbC[0]&&cPool.includes(fbC[0]))?fbC[0]:(cPool[0]||'');
 const c2=(obsC[1]&&cPool.includes(obsC[1])&&obsC[1]!==c1)?obsC[1]:(fbC[1]&&cPool.includes(fbC[1])&&fbC[1]!==c1)?fbC[1]:(cPool.find(m=>m!==c1)||'');
 const ivs=record?.ivs||fallbackIvs||{};
 const row={species:sid,fast,charged1:c1,charged2:c2};
 const atk=ivs.attack??ivs.atk,def=ivs.defense??ivs.def,hp=ivs.hp;
 if(Number.isInteger(atk)&&Number.isInteger(def)&&Number.isInteger(hp)){row.atk=atk;row.def=def;row.hp=hp;}
 if(typeof record?.current_level==='number'&&record.current_level>=1&&record.current_level<=50)row.level_override=record.current_level;
 if(canMegaSpecies(sid)){
  if(Number.isInteger(record?.mega_level)&&record.mega_level>=1&&record.mega_level<=4)row.mega_level=record.mega_level;
  const rawC3=record?.charged3||obsC[2]||fb.charged3||fbC[2];
  if(rawC3&&Array.isArray(p.extraChargedMoves)&&p.extraChargedMoves.includes(rawC3)&&rawC3!==c1&&rawC3!==c2)row.charged3=rawC3;
 }
 let queue=[];
 try{const prev=JSON.parse(localStorage.getItem(PARTY_HANDOFF_KEY)||'[]');if(Array.isArray(prev))queue=prev;}catch(_){queue=[];}
 const key=r=>[r.species,r.fast,r.charged1,r.charged2,r.atk??'',r.def??'',r.hp??'',r.level_override??'',r.mega_level??'',r.charged3??''].join('|');
 if(!queue.some(x=>key(x)===key(row)))queue.push(row);
 try{localStorage.setItem(PARTY_HANDOFF_KEY,JSON.stringify(queue));}catch(_){status('ブラウザ保存領域への書き込みに失敗しました。');return;}
 status('「'+name(sid)+'」をパーティ作成へ送るキューに追加しました（合計 '+queue.length+'件）。上部の「パーティ作成」リンクから開いてください。');
}
function megaStatusBadges(record,targetLevel,megaCondition){
 const items=[];
 if(record?.mega_level!=null)items.push(['手持ち メガLv'+record.mega_level,record?.needs_mega_level?'wait':'good']);
 if(record?.needs_mega_level)items.push(['目標メガLv不足','wait']);
 if(record?.needs_evolution)items.push(['要進化','wait']);
 if(record?.needs_power_up)items.push([targetLevel!=null?'PL'+targetLevel+'まで強化が必要':'目標PLまで強化が必要','wait']);
 if(record?.mega_downscaled)items.push(['一時ダウンスケーリング可（未証明）','wait']);
 if(record?.mega_rule_unverified)items.push(['大会ルール未確認','wait']);
 const smStatus=record?.super_max_pl_hypothesis_status||megaCondition?.super_max_pl_hypothesis_status;
 if(smStatus==='unconfirmed_deferred')items.push(['スーパー MAX PL+2 仮説保留','wait']);
 return items;
}
function ranking70OrInfo(ranking){
 if(!ranking)return null;
 const normal=ranking.normal_gl_overall!=null?'通常GL '+Number(ranking.normal_gl_overall).toFixed(1)+'点':'通常GL 未掲載';
 const mega=ranking.has_mega_form
  ?(ranking.mega_gl_overall!=null?'メガGL '+Number(ranking.mega_gl_overall).toFixed(1)+'点':'メガGL 未取得（保留）')
  :'メガ形態なし';
 let label='ランキング未確定（自動除外保留）',tone='wait';
 if(ranking.reason==='all_species_mode'){label='全種モード（70点除外なし）';tone='good';}
 else if(ranking.reason==='meets_threshold_or'){
  const matched=(ranking.matched_leagues||[]).map(x=>x==='mega_gl'?'メガGL':'通常GL').join('・')||'GL';
  label='70点OR適合（'+matched+'）';tone='good';
 }else if(ranking.reason==='below_threshold'){
  label='通常GL/メガGL 70点未満（参考比較）';tone='fail';
 }
 const src=ranking.normal_gl_source_date?'（PvPoke '+ranking.normal_gl_source_date+'）':'';
 return {label,tone,detail:normal+' ／ '+mega+src};
}
function trainingGoalLines(goal){
 if(!goal)return [];
 const lines=[];
 const target=goal.target_level!=null?'目標 PL'+goal.target_level:'目標 PL未確認';
 const cur=goal.current_level!=null?'現在 PL'+goal.current_level+(goal.current_cp!=null?' / CP '+goal.current_cp:''):'現在 PL未確認';
 const flags=[goal.needs_evolution?'要進化':'',goal.downscaled?'一時ダウンスケーリング対象':''].filter(Boolean).join('・');
 lines.push('育成目標：'+target+'（'+cur+(flags?' ／ '+flags:'')+'）');
 if(goal.cost_verified===true){
  if(goal.power_ups===0){
   lines.push('強化不要（追加すな 0 / アメ 0 / アメXL 0）');
  }else{
   lines.push('必要リソース（'+goal.power_ups+'回強化）：すな '+Number(goal.stardust).toLocaleString('ja-JP')+' / アメ '+goal.candy+' / アメXL '+goal.candy_xl);
  }
 }else{
  lines.push('必要リソース：現在PL未確認のため未確定'+(goal.uses_xl_candy?'（目標PL40超のためアメXLが必要になる可能性あり）':''));
 }
 if(goal.super_max_pl_hypothesis_status==='unconfirmed_deferred'){
  lines.push(goal.super_max_pl_note||'スーパー MAX PL+2 仮説保留（仮補正なし）');
 }
 return lines;
}
let credential='',catalog=Object.create(null),moves={},cpms=[],speciesNames=new Map(),busy=false,editRevision=0,displayed=null,lastRequest=null;
let inventoryLedgerRevision=null,inventoryCursor=null,inventoryLoaded=false,inventoryFilterKey='';
let scopePrevious='',scopeEventId='';
let reference;
const alternatives=[],scenarios=[];
const tacticLinkKey='pokemoniv:tactic-evidence-link-v1';
const observedLinkKey='pokemoniv:observed-evidence-link-v1';
const sandboxTacticLoadKey='pokemoniv:sandbox-tactic-load-v1';
const fixedEvidenceTargets=new Map();
const missingFormKey='pokemoniv:missing-analysis-form-v1';
const missingTransferKey='pokemoniv:missing-reference-transfer-v1';
let historyItems=[],historyCursor=null,metaPresets=[],metaImportRows=[];
let tacticSearchItems=[],tacticSearchCursor=null;
const selectedTacticSearches=new Set();
let observedSearchItems=[],observedSearchCursor=null,sandboxTacticItems=[];

function node(tag,text,parent,cls){
 const el=document.createElement(tag);
 if(text!=null)el.textContent=text;
 if(cls)el.className=cls;
 if(parent)parent.append(el);
 return el;
}
function button(parent,text,handler,cls){
 const el=node('button',text,parent,cls);
 el.type='button';el.dataset.action='';el.disabled=busy;el.addEventListener('click',handler);
 return el;
}
function detail(parent,label,cls,open=false){
 const el=node('details',null,parent,cls);el.open=open;node('summary',label,el);return el;
}
function input(parent,label,properties,cls){
 const wrap=node('label',label,parent,cls);
 const field=node('input',null,wrap);Object.assign(field,properties);return field;
}
function select(parent,label,options,cls){
 const field=node('select',null,node('label',label,parent,cls));
 setOptions(field,options);return field;
}
function setOptions(field,options,value){
 field.replaceChildren(...options.map(([id,text])=>{const o=node('option',text);o.value=id;return o;}));
 if(options.some(([id])=>id===value))field.value=value;
}
function tag(parent,text,tone){return node('span',text,parent,'tag'+(tone?' '+tone:''));}
function announce(text,error=false){$('status').textContent=text;$('status').dataset.error=String(error);}
function setBusy(value){
 busy=value;
 document.querySelectorAll('[data-action]').forEach(el=>{el.disabled=value;});
 $('add-scenario').disabled=value||scenarios.length>=maxScenarios;
 $('add-alternative').disabled=value||alternatives.length>=maxAlternatives;
 $('results').setAttribute('aria-busy',String(value));
}
async function api(path,body){
 const headers={'Content-Type':'application/json'};
 if(credential)headers.Authorization='Bearer '+credential;
 const response=await fetch('/app-api/'+path,{method:'POST',headers,credentials:'same-origin',body:JSON.stringify(body)});
 const result=await response.json().catch(()=>null);
 if(!response.ok||!result){
  const message=result?.error?.message||result?.error||'サーバー応答を読み取れませんでした。';
  const error=new Error(message);error.status=response.status;throw error;
 }
 return result;
}
async function perform(task){
 if(busy)return;
 setBusy(true);
 try{await task();}catch(error){announce(error.message,true);}finally{setBusy(false);}
}
const normalize=value=>String(value).normalize('NFKC').trim().toLowerCase();
const name=id=>catalog[id]?.name_ja||catalog[id]?.name||id;
const nameWithId=id=>name(id)+' / '+id;
const move=id=>moves[id]?.name_ja||moves[id]?.name||id;
function resolveSpecies(value){
 const found=speciesNames.get(normalize(value));
 return found?.size===1?[...found][0]:'';
}
function speciesList(entries){
 catalog=Object.assign(Object.create(null),entries);
 speciesNames=new Map();
 const options=[];
 for(const id of Object.keys(catalog).sort((a,b)=>name(a).localeCompare(name(b),'ja'))){
  const pokemon=catalog[id];
  const option=node('option',null);option.value=nameWithId(id);options.push(option);
  for(const alias of [id,pokemon.name,pokemon.name_ja,option.value,...(pokemon.aliases||[])].filter(Boolean)){
   const key=normalize(alias);
   if(!speciesNames.has(key))speciesNames.set(key,new Set());
   speciesNames.get(key).add(id);
  }
 }
 $('pokemon-list').replaceChildren(...options);
}
const ivText=ivs=>[ivs.attack,ivs.defense,ivs.hp].join('/');
const moveText=build=>[build.moves.fast,...build.moves.charged].map(move).join('・');
const buildText=build=>name(build.species_id)+' '+ivText(build.ivs)+(build.level==null?'':' / Lv'+build.level)+(build.mega_level==null?'':' · メガLv'+build.mega_level);
const isMegaSpeciesId=sid=>Boolean(sid&&(/^(?:.*_(?:mega|primal)(?:_[xy])?)$/.test(sid)||(catalog[sid]?.tags||[]).includes('mega')));
function cpmForLevel(lvl){
 if(!Array.isArray(cpms)||!cpms.length)return null;
 const doubled=Math.round(Number(lvl)*2);
 if(!Number.isFinite(doubled)||Math.abs(Number(lvl)*2-doubled)>1e-6||doubled<2)return null;
 const idx=doubled-2;
 return idx>=0&&idx<cpms.length?Number(cpms[idx]):null;
}
function computeCpForSpecies(sid,ivsObj,lvl){
 const stats=catalog[sid]?.baseStats,cpm=cpmForLevel(lvl);
 if(!stats||cpm==null)return null;
 const atk=Number(stats.atk)+Number(ivsObj.attack);
 const def=Number(stats.def)+Number(ivsObj.defense);
 const hp=Number(stats.hp)+Number(ivsObj.hp);
 if(![atk,def,hp].every(Number.isFinite))return null;
 return Math.max(10,Math.floor((atk*Math.sqrt(def)*Math.sqrt(hp)*cpm*cpm)/10));
}
function maxLevelForCap(sid,ivsObj,cpCap=1500,maxLvl=50){
 if(!catalog[sid]?.baseStats||!Array.isArray(cpms)||!cpms.length)return null;
 const top=Math.min(Math.round(maxLvl*2),cpms.length+1);
 for(let d=top;d>=2;d--){
  const lvl=d/2;
  const cp=computeCpForSpecies(sid,ivsObj,lvl);
  if(cp!=null&&cp<=cpCap)return {level:lvl,cp};
 }
 return null;
}

function buildEditor(parent,title,{open=false,removable,initial}={}){
 const el=detail(parent,title,'edit',open);
 const body=node('div',null,el,'stack');
 const species=input(body,'ポケモン・フォルム',{type:'text',required:true,placeholder:'例：マリルリ',autocomplete:'off'});
 species.setAttribute('list','pokemon-list');
 const ivGroup=node('fieldset',null,body);node('legend','個体値',ivGroup);
 const ivFields=node('div',null,ivGroup,'ivs');
 const ivs=Object.fromEntries([['attack','攻撃'],['defense','防御'],['hp','HP']].map(([id,label])=>[id,input(ivFields,label,{type:'number',min:0,max:15,step:1,required:true})]));
 const levelRow=node('div',null,body,'grid');
 const level=input(levelRow,'対戦時のレベル（1〜50、0.5刻み／自動設定可）',{type:'number',min:1,max:50,step:.5,required:true});
 const autoLevelBtn=button(levelRow,'SL上限(CP1500以下)に自動設定',()=>{levelAuto=true;syncAutoLevel(true);},'quiet');
 const cpNote=node('p','種族と個体値を入力するとSL上限レベルを自動設定します。',body,'muted');
 const moveFields=node('div',null,body,'grid moves');
 const fast=select(moveFields,'通常技',[['','ポケモンを指定']],'wide');
 const charged=[select(moveFields,'ゲージ技1',[['','ポケモンを指定']]),select(moveFields,'ゲージ技2',[['','ポケモンを指定']])];
 for(const field of [fast,...charged])field.required=true;
 const megaRow=node('div',null,body,'grid');
 const megaLevelSelect=select(megaRow,'メガレベル（メガ個体時）',[['','既定（自動）'],['1','メガレベル 1'],['2','メガレベル 2'],['3','メガレベル 3'],['4','スーパーMAX (Lv4)']]);
 const charged3Select=select(megaRow,'3枠目ゲージ技（メガ時）',[['','なし（通常2技）']]);
 megaRow.hidden=true;
 let speciesId='';
 let levelAuto=(initial?.level==null);
 const ownedSpeciesId=initial?.owned_species_id||null;
 const ownedFormNote=node('p',null,body,'muted');
 ownedFormNote.hidden=true;
 function currentIvs(){
  const vals=Object.fromEntries(Object.entries(ivs).map(([k,f])=>[k,f.value===''?NaN:f.valueAsNumber]));
  if(Object.values(vals).some(v=>!Number.isInteger(v)||v<0||v>15))return null;
  return vals;
 }
 function updateCpDisplay(){
  const ivVals=currentIvs();
  const lvl=level.value===''?NaN:level.valueAsNumber;
  if(!speciesId||!ivVals||!Number.isFinite(lvl)){
   level.setCustomValidity('');
   cpNote.textContent=Array.isArray(cpms)&&cpms.length?'種族と個体値を入力するとSL上限(CP1500以下)を自動設定します。':'';
   cpNote.style.color='';
   return;
  }
  const cp=computeCpForSpecies(speciesId,ivVals,lvl);
  if(cp==null){cpNote.textContent='';cpNote.style.color='';level.setCustomValidity('');return;}
  if(cp>1500){
   const fit=maxLevelForCap(speciesId,ivVals,1500,50);
   cpNote.textContent='⚠ 計算CP '+cp+'（上限1500超過）'+(fit?' → 「SL上限に自動設定」で Lv'+fit.level+' (CP'+fit.cp+') に調整できます':'');
   cpNote.style.color='#ffaaa2';
   level.setCustomValidity('CP1500を超えています。SL上限レベルに調整してください。');
  }else{
   level.setCustomValidity('');
   cpNote.textContent='計算CP '+cp+'（SL 1500以下 OK'+(levelAuto?'・自動設定':'')+'）';
   cpNote.style.color='';
  }
 }
 function syncAutoLevel(force=false){
  const ivVals=currentIvs();
  if(speciesId&&ivVals&&(levelAuto||force||level.value==='')){
   const fit=maxLevelForCap(speciesId,ivVals,1500,50);
   if(fit){
    level.value=String(fit.level);
    levelAuto=true;
   }
  }
  updateCpDisplay();
 }
 function updateSpecies(preferred){
  const id=resolveSpecies(species.value);
  if(id!==speciesId||preferred){
   speciesId=id;
   const pokemon=catalog[id]||{};
   const defaults=pokemon.default_moves||{};
   const fastPool=(pokemon.fastMoves||[]).map(id=>[id,move(id)]);
   const chargePool=(pokemon.chargedMoves||[]).map(id=>[id,move(id)]);
   setOptions(fast,[['','通常技を選ぶ'],...fastPool],preferred?.fast||defaults.fast);
   setOptions(charged[0],[['','ゲージ技を選ぶ'],...chargePool],preferred?.charged[0]||defaults.charged1);
   setOptions(charged[1],[['','ゲージ技を選ぶ'],...chargePool],preferred?.charged[1]||defaults.charged2);
   const isMega=isMegaSpeciesId(id);
   megaRow.hidden=!isMega;
   const extraPool=isMega&&Array.isArray(pokemon.extraChargedMoves)?pokemon.extraChargedMoves.map(mid=>[mid,move(mid)]):[];
   charged3Select.parentElement.hidden=!extraPool.length;
   setOptions(charged3Select,[['','なし（通常2技）'],...extraPool],preferred?.charged3||'');
   if(preferred?.mega_level!=null)megaLevelSelect.value=String(preferred.mega_level);
   else if(!isMega)megaLevelSelect.value='';
  }
  species.setCustomValidity(species.value&&!id?'一覧からフォルムまで選択してください。':'');
  el.firstElementChild.textContent=title+(id?' · '+name(id):'');
  if(ownedSpeciesId&&id&&ownedSpeciesId!==id){
   ownedFormNote.hidden=false;
   ownedFormNote.textContent='所持形態：'+name(ownedSpeciesId)+' → 評価対象：'+name(id)+'（形態を区別）';
  }else{
   ownedFormNote.hidden=true;
   ownedFormNote.textContent='';
  }
  syncAutoLevel(false);
 }
 function validateMoves(){charged[1].setCustomValidity(charged[0].value&&charged[0].value===charged[1].value?'異なるゲージ技を選んでください。':'');}
 species.addEventListener('input',()=>{updateSpecies();validateMoves();});
 species.addEventListener('change',()=>{updateSpecies();validateMoves();});
 for(const field of Object.values(ivs)){
  field.addEventListener('input',()=>syncAutoLevel(false));
  field.addEventListener('change',()=>syncAutoLevel(false));
 }
 level.addEventListener('input',()=>{levelAuto=false;updateCpDisplay();});
 level.addEventListener('change',()=>{levelAuto=false;updateCpDisplay();});
 for(const field of charged)field.addEventListener('change',validateMoves);
 if(initial){
  species.value=nameWithId(initial.species_id);
  if(initial.ivs)for(const [id,field] of Object.entries(ivs))field.value=initial.ivs[id];
  if(initial.level!=null){level.value=initial.level;levelAuto=false;}
  const initCharged3=initial.charged3||(Array.isArray(initial.moves?.charged)&&initial.moves.charged[2])||null;
  updateSpecies({...initial.moves,mega_level:initial.mega_level,charged3:initCharged3});
 }
 if(removable)button(body,'この項目を削除',()=>removable(el),'quiet');
 return {el,body,species,fields:[species,...Object.values(ivs),level,fast,...charged,megaLevelSelect,charged3Select],read:()=>{
  const isMega=isMegaSpeciesId(speciesId);
  const megaVal=isMega&&megaLevelSelect.value?Number(megaLevelSelect.value):null;
  const c3Val=isMega&&charged3Select.value?charged3Select.value:null;
  return {species_id:speciesId,ivs:Object.fromEntries(Object.entries(ivs).map(([id,field])=>[id,field.valueAsNumber])),level:level.valueAsNumber,moves:{fast:fast.value,charged:charged.map(field=>field.value)},...(megaVal!=null?{mega_level:megaVal}:{}),...(c3Val?{charged3:c3Val}:{}),...(ownedSpeciesId&&ownedSpeciesId!==speciesId?{owned_species_id:ownedSpeciesId}:{})};
 }};
}
function removeEditor(list,el){list.splice(list.findIndex(item=>item.el===el),1);el.remove();markEdited();setBusy(false);}
function addAlternative(initialCandidate=null){
 if(alternatives.length>=maxAlternatives){
  announce('比較する個体は最大'+maxAlternatives+'件までです。',true);
  return;
 }
 const candidate=initialCandidate||(reference.fields.every(field=>field.validity.valid)?reference.read():null);
 if(initialCandidate){
  const targetKey=JSON.stringify(initialCandidate);
  const existing=[reference,...alternatives].some(item=>item.fields.every(field=>field.validity.valid)&&JSON.stringify(item.read())===targetKey);
  if(existing){
   announce('この個体はすでに比較候補に入っています。');
   return;
  }
 }
 const editor=buildEditor($('alternatives'),'比較個体',{open:true,initial:candidate,removable:el=>removeEditor(alternatives,el)});
 alternatives.push(editor);markEdited();setBusy(false);
 if(initialCandidate){
  announce(buildText(initialCandidate)+' を比較する個体に追加しました。「保存済みの対面結果を照合」で比較できます。');
  editor.el.scrollIntoView({block:'nearest'});
 }else editor.species.focus();
}
function addScenario(focus,initial=null){
 if(scenarios.length>=maxScenarios)return;
 const editor=buildEditor($('scenarios'),'対面の相手',{open:true,initial:initial?.opponent,
  removable:el=>removeEditor(scenarios,el)});
 const grid=node('div',null,editor.body,'grid');
 const shields=[[0,'0枚'],[1,'1枚'],[2,'2枚']];
 const selfShield=select(grid,'自分のシールド',shields);
 const opponentShield=select(grid,'相手のシールド',shields);
 selfShield.value='1';opponentShield.value='1';
 const result=select(editor.body,'必要な結果',[['win','勝ち'],['win_or_tie','勝ちか引き分け'],['minimum','勝敗を問わず数値条件で判断']]);
 const advanced=detail(editor.body,'開始ゲージ・数値条件');
 const extra=node('div',null,advanced,'grid');
 const energy=input(extra,'自分の開始ゲージ',{type:'number',min:0,max:100,step:1,value:0,required:true},'wide');
 const metric=select(extra,'最低限必要な指標',[['','指定なし'],...Object.entries(metrics).map(([id,[label]])=>[id,label])]);
 const minimum=input(extra,'最低値',{type:'number',min:0,max:10000,step:1,required:true,disabled:true});
 function validateMinimum(){
  minimum.disabled=!metric.value;
  minimum.max=metrics[metric.value]?.[1]??10000;
  metric.setCustomValidity(result.value==='minimum'&&!metric.value?'数値条件を選んでください。':'');
 }
 result.addEventListener('change',()=>{if(result.value==='minimum')advanced.open=true;validateMinimum();});
 metric.addEventListener('change',validateMinimum);
 editor.scenario=()=>{
  const requirement={};
  if(result.value==='win')requirement.outcomes=['self_win'];
  if(result.value==='win_or_tie')requirement.outcomes=['self_win','simultaneous_ko'];
  if(metric.value)requirement.minimum={[metric.value]:minimum.valueAsNumber};
  return {opponent:editor.read(),shields:[Number(selfShield.value),Number(opponentShield.value)],energy:energy.valueAsNumber,requirement};
 };
 if(initial){
  selfShield.value=String(initial.shields[0]);
  opponentShield.value=String(initial.shields[1]);
  energy.value=String(initial.energy??0);
  const r=initial.requirement||{};
  if(r.outcomes?.includes('simultaneous_ko'))result.value='win_or_tie';
  else if(!r.outcomes?.length)result.value='minimum';
  else result.value='win';
  const first=Object.entries(r.minimum||{})[0];
  if(first){metric.value=first[0];minimum.value=first[1];}
  validateMinimum();
  advanced.open=Number(energy.value)!==0||Boolean(first);
 }
 scenarios.push(editor);
 if(focus){markEdited();editor.species.focus();}
 setBusy(false);
}
function markEdited(){
 editRevision+=1;
 if(displayed){
  $('edited').hidden=false;
  $('tournament-summary').hidden=true;
 }
}

function conditionKey(condition){
 return JSON.stringify([condition.spec?.combatants?.[1]||condition.opponent,condition.shields,condition.spec?.combatants?.[0]?.initial?.energy]);
}
function conditionResult(condition){
 if(condition.state==='stale')return ['計算データ更新・再確認が必要','wait'];
 if(condition.meets===true)return ['条件達成','good'];
 if(condition.meets===false)return ['条件未達','fail'];
 return ['未計算・結果なし','wait'];
}
function heldLabel(candidate){
 if(candidate.owned_instances.some(record=>record.state==='confirmed_owned'&&record.build_match==='exact'))return '条件どおりの個体を所持確認済み';
 if(candidate.owned_instances.some(record=>record.state==='confirmed_owned'))return '同じ個体値の所持記録あり';
 if(candidate.owned_instances.some(record=>record.state==='confirmed_absent'))return '所持していない確認記録あり';
 return '所持未確認';
}
function requirementText(requirement){
 const parts=(requirement?.outcomes||[]).map(id=>outcomes[id]||id);
 const limits=Object.entries(requirement?.minimum||{}).map(([id,value])=>(metrics[id]?.[0]||id)+' '+value+'以上');
 return [parts.join('または'),...limits].filter(Boolean).join('、');
}
function battleFacts(parent,facts){
 if(!facts)return;
 const outcome=outcomes[facts.outcome]||facts.outcome;
 const own=facts.terminal?.[0];
 const other=facts.terminal?.[1];
 const damage=facts.damage?.[0];
 const stats=[['判定',outcome],['バトル評価',facts.rating],['残りHP（自分 / 相手）',own&&other?own.hp+' / '+other.hp:null],['通常技 / ゲージ技のダメージ',damage?damage.fast+' / '+damage.charged:null],['消費シールド（自分 / 相手）',facts.shields_used?.join(' / ')]];
 for(const [label,value] of stats)if(value!=null)node('p',label+'　'+value,parent);
}
function comparisonLabel(candidate,baseline){
 if(candidate.build_id===baseline.build_id)return '基準個体';
 return candidate.comparison==='same_species'?'同種の別個体':'別種の代替候補';
}
function renderMatch(parent,condition,current,result,request){
 const shieldLabel=condition.shields.join(' / ');
 const box=detail(parent,buildText(condition.opponent)+' · シールド '+shieldLabel,'match');
 const body=node('div',null,box,'stack');
 const status=node('div',null,body,'tags');tag(status,...conditionResult(condition));
 const start=condition.spec?.combatants?.[0]?.initial?.energy;
 const scenario=request.scenarios.find(row=>row.opponent.species_id===condition.opponent.species_id
  && ivText(row.opponent.ivs)===ivText(condition.opponent.ivs)
  && row.opponent.level===(condition.opponent.level??condition.spec?.combatants?.[1]?.level)
  && row.opponent.moves.fast===condition.opponent.moves.fast
  && row.opponent.moves.charged.join()===condition.opponent.moves.charged.join()
  && row.shields.join()===condition.shields.join()&&row.energy===start);
 node('p','相手の技　'+moveText(condition.opponent),body,'muted');
 if(start!=null)node('p','自分の開始ゲージ　'+start,body,'muted');
 const requirement=requirementText(condition.requirement||scenario?.requirement);
 if(requirement)node('p','必要な結果　'+requirement,body);
 if(condition.facts){
  const facts=node('div',null,body);battleFacts(facts,condition.facts);
 }else if(result.can_calculate&&condition.spec&&condition.state==='unknown'){
  const actions=node('div',null,body,'actions');
  button(actions,'この対面だけ計算',()=>simulate(condition,request),'quiet');
 }
 if(result.can_sandbox&&condition.spec){
  const actions=node('div',null,body,'actions');
  const openSandbox=observed=>{
   try{
    sessionStorage.removeItem(sandboxTacticLoadKey);
    sessionStorage.setItem('pokemoniv:sandbox-input-v1',JSON.stringify(condition.spec));
    let old=null;try{old=JSON.parse(sessionStorage.getItem(tacticLinkKey)||'null');}catch{}
    const search_ids=old?.evaluation_id===result.evaluation_id&&Array.isArray(old.search_ids)
      ?old.search_ids.filter(id=>/^[a-f0-9]{64}$/.test(id)).slice(-6):[];
    sessionStorage.setItem(tacticLinkKey,JSON.stringify({evaluation_id:result.evaluation_id,
      build_id:current.build_id,search_ids}));
    location.assign(observed?'/app/sandbox?observed=1':'/app/sandbox');
   }catch(error){announce('対戦条件を一時保存できませんでした。',true);}
  };
  button(actions,'Sandboxで対面を開く',()=>openSandbox(false),'quiet');
  if($('tactic-evidence-panel').dataset.observedSearch==='1')
   button(actions,'観測履歴で検証（試験版）',()=>openSandbox(true),'quiet');
 }
 const peers=result.candidates.filter(candidate=>candidate.build_id!==current.build_id);
 if(peers.length){
  const comparison=detail(body,'この対面の手持ち・代替候補と比較');
  const list=node('ul',null,comparison,'comparisons');
  for(const peer of peers){
   const other=peer.conditions.find(item=>conditionKey(item)===conditionKey(condition));
   const row=node('li',null,list);
   node('strong',buildText(peer),row);
   node('p',comparisonLabel(peer,result.reference)+' ／ '+(other?conditionResult(other)[0]:'同じ条件の結果なし'),row);
   node('p',heldLabel(peer),row,'muted');
  }
 }
 return box;
}
function checkbox(parent,text){
 const label=node('label',null,parent,'check');
 const check=node('input',null,label);check.type='checkbox';check.required=true;label.append(document.createTextNode(text));return check;
}
const canMegaSpecies=sid=>Boolean(sid&&(isMegaSpeciesId(sid)||(catalog[sid]?.mega_forms||[]).length||catalog[sid+'_mega']||catalog[sid+'_mega_x']||catalog[sid+'_mega_y']));
function registerInventory(parent,candidate,request){
 const box=detail(parent,'実物を確認して所持を記録');
 const form=node('form',null,box,'stack');
 const fields=node('div',null,form,'grid');
 const cp=input(fields,'現在のCP',{type:'number',min:10,max:10000,step:1,required:true});
 const level=input(fields,'現在のLv（任意）',{type:'number',min:1,max:51,step:.5});
 const canMega=canMegaSpecies(candidate.owned_species_id||candidate.species_id);
 const megaLevel=canMega?select(fields,'現在のメガレベル（任意）',[['','未記録'],['1','メガレベル 1'],['2','メガレベル 2'],['3','メガレベル 3'],['4','スーパーMAX (Lv4)']]):null;
 const currentMoves=checkbox(form,'現在の技がこの候補の技構成と一致している');currentMoves.required=false;
 checkbox(form,'ゲーム内で、このフォルムと個体値の所持を確認した');
 const submit=node('button','所持を記録する',node('div',null,form,'actions'),'quiet');submit.dataset.action='';submit.disabled=busy;
 const instanceId=crypto.randomUUID();
 let previous='',eventId;
 form.addEventListener('submit',event=>{
  event.preventDefault();
  const observation={species_id:candidate.species_id,ivs:candidate.ivs,current_cp:cp.valueAsNumber};
  if(level.value)observation.current_level=level.valueAsNumber;
  if(megaLevel&&megaLevel.value)observation.mega_level=Number(megaLevel.value);
  if(currentMoves.checked)observation.current_moves=candidate.moves;
  const encoded=JSON.stringify(observation);
  if(previous!==encoded){previous=encoded;eventId=crypto.randomUUID();}
  confirmOwnership({instance_id:instanceId,event_id:eventId,expected_revision:0,state:'confirmed_owned',observation},request,form);
 });
}
function observedMovesText(currentMoves){
 if(!currentMoves)return '未記録';
 const parts=[];
 if(currentMoves.fast)parts.push(move(currentMoves.fast));
 if(Array.isArray(currentMoves.charged)&&currentMoves.charged.length)parts.push(...currentMoves.charged.map(move));
 return parts.length?parts.join('・'):'未記録';
}
async function loadOwnershipHistory(instanceId,target){
 const data=await api('missing-analysis',{action:'ownership_history',instance_id:instanceId,limit:32});
 target.replaceChildren();
 const item=data.instance;
 if(item){
  const summary=[
   '種族 '+name(item.species_id)+' '+ivText(item.ivs),
   '状態 '+(ownership[item.state]||'未確認')+'（rev '+item.revision+'）',
   'CP '+(item.current_cp??'未記録')+' ／ Lv '+(item.current_level??'未記録'),
   '技 '+observedMovesText(item.current_moves),
  ];
  if(item.mega_level!=null)summary.push('メガLv '+item.mega_level);
  node('p',summary.join(' · '),target,'muted break');
 }
 const events=Array.isArray(data.events)?data.events:[];
 if(!events.length){
  node('p','確認履歴はまだありません。',target,'muted');
 }else{
  const list=node('ul',null,target,'inventory');
  for(const ev of events){
   const li=node('li',null,list);
   const prev=ownership[ev.previous_state]||ev.previous_state||'未確認';
   const next=ownership[ev.new_state]||ev.new_state||'未確認';
   node('p','rev '+ev.output_revision+'：'+prev+' → '+next,li);
   const meta=[];
   if(ev.confirmed_at)meta.push(ev.confirmed_at);
   if(ev.instance?.current_cp!=null)meta.push('CP '+ev.instance.current_cp);
   if(ev.instance?.current_level!=null)meta.push('Lv '+ev.instance.current_level);
   if(ev.instance?.mega_level!=null)meta.push('メガLv '+ev.instance.mega_level);
   if(meta.length)node('small',meta.join(' · '),li,'muted break');
  }
  if(data.has_more)node('p','表示は最新32件までです。',target,'muted');
 }
 announce('所持履歴を読み込みました。');
}
function renderInventory(parent,candidate,request){
 const box=node('div',null,parent,'stack');
 node('h3','手持ちの確認',box);node('p',heldLabel(candidate),box);
 for(const line of trainingGoalLines(candidate.training_goal)){
  node('p',line,box,'muted break');
 }
 if(!candidate.owned_instances.length&&candidate.mega_condition?.super_max_pl_hypothesis_status==='unconfirmed_deferred'){
  tag(node('div',null,box,'tags'),'スーパー MAX PL+2 仮説保留','wait');
 }
 if(candidate.owned_instances.length){
  const list=node('ul',null,box,'inventory');
  for(const record of candidate.owned_instances){
   const row=node('li',null,list);
   node('p',(ownership[record.state]||'未確認')+' ／ '+(builds[record.build_match]||'構成の一致は未確認'),row);
   const badges=megaStatusBadges(record,candidate.level,candidate.mega_condition);
   if(badges.length){
    const badgeRow=node('div',null,row,'tags');
    for(const [label,tone] of badges)tag(badgeRow,label,tone);
   }
   for(const line of trainingGoalLines(record.training_goal)){
    node('p',line,row,'muted break');
   }
   if(record.state==='confirmed_owned'){
    button(node('div',null,row,'actions'),'パーティ作成へ送る',()=>sendOwnedToParty(record,candidate.species_id,candidate.moves,candidate.ivs),'quiet');
   }
   const panel=detail(row,'この所持記録を更新・履歴を見る','record');
   node('small','記録ID '+record.instance_id+' · rev '+record.revision,panel,'break');
   const historyBox=node('div',null,panel,'stack');
   button(node('div',null,panel,'actions'),'履歴を表示',()=>perform(()=>loadOwnershipHistory(record.instance_id,historyBox)),'quiet');
   const updateForm=node('form',null,panel,'stack');
   const fields=node('div',null,updateForm,'grid');
   const cp=input(fields,'現在のCP',{type:'number',min:10,max:10000,step:1,required:true});
   const level=input(fields,'現在のLv（任意・空欄で維持）',{type:'number',min:1,max:51,step:.5});
   const canMega=canMegaSpecies(record.owned_species_id||candidate.species_id);
   const megaLevel=canMega?select(fields,'現在のメガレベル（任意）',[['','変更しない'],['1','メガレベル 1'],['2','メガレベル 2'],['3','メガレベル 3'],['4','スーパーMAX (Lv4)']]):null;
   if(megaLevel&&record.mega_level!=null)megaLevel.value=String(record.mega_level);
   const currentMoves=checkbox(updateForm,'現在の技がこの候補の技構成と一致している（未選択なら維持）');currentMoves.required=false;
   const pokemon=catalog[candidate.species_id]||{};
   const moveOverride=detail(updateForm,'別の技に変更する（任意・変更しない場合は未選択）','quiet');
   const moveFields=node('div',null,moveOverride,'grid');
   const fast=select(moveFields,'通常技',[['','変更しない'],...(pokemon.fastMoves||[]).map(id=>[id,move(id)])],'wide');
   const c1=select(moveFields,'ゲージ技1',[['','変更しない'],...(pokemon.chargedMoves||[]).map(id=>[id,move(id)])]);
   const c2=select(moveFields,'ゲージ技2',[['','なし／変更しない'],...(pokemon.chargedMoves||[]).map(id=>[id,move(id)])]);
   const validateMovePair=()=>c2.setCustomValidity(!currentMoves.checked&&c1.value&&c2.value&&c1.value===c2.value?'異なるゲージ技を選んでください。':'');
   c1.addEventListener('change',validateMovePair);c2.addEventListener('change',validateMovePair);
   currentMoves.addEventListener('change',()=>{
    const same=currentMoves.checked;
    fast.disabled=same;c1.disabled=same;c2.disabled=same;
    validateMovePair();
   });
   checkbox(updateForm,'ゲーム内で、この個体の所持と現在のCP・技を確認した');
   const updateBtn=node('button',record.state==='confirmed_owned'?'CP・Lv・技を更新する':'所持を再確認して記録',node('div',null,updateForm,'actions'),'quiet');
   updateBtn.dataset.action='';updateBtn.disabled=busy;
   let prevUpdate='',updateEventId='';
   updateForm.addEventListener('submit',event=>{
    event.preventDefault();
    const observation={species_id:candidate.species_id,ivs:candidate.ivs,current_cp:cp.valueAsNumber};
    if(level.value)observation.current_level=level.valueAsNumber;
    if(megaLevel&&megaLevel.value)observation.mega_level=Number(megaLevel.value);
    if(currentMoves.checked){
     observation.current_moves=candidate.moves;
    }else if(fast.value||c1.value||c2.value){
     const charged=[c1.value,c2.value].filter(Boolean);
     if(!fast.value||!charged.length){
      moveOverride.open=true;
      announce('別の技を指定する場合は通常技とゲージ技1を選んでください。',true);
      return;
     }
     observation.current_moves={fast:fast.value,charged};
    }
    const encoded=JSON.stringify([record.revision,observation]);
    if(prevUpdate!==encoded){prevUpdate=encoded;updateEventId=crypto.randomUUID();}
    confirmOwnership({instance_id:record.instance_id,event_id:updateEventId,expected_revision:record.revision,
     state:'confirmed_owned',register:false,observation},request,updateForm);
   });
   if(record.state!=='confirmed_absent'){
    const form=node('form',null,panel,'stack');
    checkbox(form,'ゲーム内で、この個体を所持していないことを確認した');
    const submit=node('button','所持していないと記録',node('div',null,form,'actions'),'quiet');submit.dataset.action='';submit.disabled=busy;
    const eventId=crypto.randomUUID();
    form.addEventListener('submit',event=>{
     event.preventDefault();confirmOwnership({instance_id:record.instance_id,event_id:eventId,expected_revision:record.revision,state:'confirmed_absent'},request,form);
    });
   }
  }
 }
 registerInventory(box,candidate,request);
}
const boundaryLabels={hp:'HP',cmp:'CMP',breakpoint:'通常技与ダメージ',bulkpoint:'通常技被ダメージ',
 charged_1:'ゲージ1与ダメージ',charged_2:'ゲージ2与ダメージ',
 incoming_charged_1:'ゲージ1被ダメージ',incoming_charged_2:'ゲージ2被ダメージ'};
function ivFloorControls(parent,legendText,names){
 const group=node('fieldset',null,parent);node('legend',legendText,group);
 const grid=node('div',null,group,'ivs');
 const fields=names.map(label=>input(grid,label,{type:'number',min:0,max:15,step:1,value:0,required:true}));
 return {fields,read:()=>{
  const values=fields.map(field=>field.value===''?0:field.valueAsNumber);
  if(values.some(n=>!Number.isInteger(n)||n<0||n>15))throw Error('個体値の下限は0〜15の整数で指定してください。');
  return values;
 }};
}
function renderOpponentBoundaries(panel,result){
 if(!result.can_calculate)return;
 const candidate=result.candidates.find(row=>row.build_id===result.reference.build_id);
 const conditions=(candidate?.conditions||[]).filter(row=>row.battle_key);
 if(!conditions.length)return;
 const area=node('div',null,panel,'stack');
 node('p','相手の攻撃・防御・HP個体値について、CMPと技ダメージの静的な境界を探します。対戦勝敗・実戦での役割は未検証です。',area,'muted');
 const selector=node('select',null,area);selector.setAttribute('aria-label','相手IV境界を調べる対面');
 for(const [i,row] of conditions.entries()){
  const choice=node('option','対面'+(i+1)+'：'+name(row.opponent.species_id),selector);
  choice.value=row.battle_key;
 }
 const oppFloors=ivFloorControls(area,'相手IVの下限（0〜15）',['相手攻撃下限','相手防御下限','相手HP下限']);
 const report=node('p',null,area,'break');
 const preview=node('p',null,area,'break');
 button(area,'相手IV境界を確認',()=>perform(async()=>{
  const iv_floors=oppFloors.read();
  const data=await api('missing-analysis',{action:'opponent_boundaries',
   evaluation_id:result.evaluation_id,build_id:candidate.build_id,battle_key:selector.value,iv_floors});
  report.textContent='静的境界のみ（勝敗未検証）：相手IV '+data.profiled_iv_count+' / '+data.raw_iv_count+
   '通りを評価 ／ 静的プロファイル '+data.distinct_static_profile_count+
   '種類 ／ '+Object.entries(data.boundary_counts).map(([kind,n])=>(boundaryLabels[kind]||kind)+n+'件').join('・');
  preview.textContent='代表例（最大32件・勝敗未検証）：'+data.representatives.map(
   row=>row.attack+'/'+row.defense+'/'+row.hp).join('、');
  announce('相手IVの静的な境界候補を表示しました。対戦勝敗は未検証です。');
 }), 'quiet');
}
function renderExploration(parent,result){
 const panel=detail(parent,'重要IVを探索');
 const body=node('div',null,panel,'stack');
 const preset=select(body,'よく使う個体値下限',[
  ['0,0,0','指定なし (0/0/0)'],
  ['1,1,1','フレンド交換 (1/1/1)'],
  ['5,5,5','大親友交換 (5/5/5)'],
  ['6,6,6','シャドウレイド (6/6/6)'],
  ['10,10,10','レイド・リサーチ・タマゴ (10/10/10)'],
  ['12,12,12','キラポケモン (12/12/12)'],
  ['custom','自由入力'],
 ]);
 const selfFloors=ivFloorControls(body,'探索する個体値の下限（0〜15）',['攻撃下限','防御下限','HP下限']);
 preset.addEventListener('change',()=>{
  if(preset.value==='custom')return;
  const parts=preset.value.split(',');
  selfFloors.fields.forEach((field,i)=>{field.value=parts[i];});
 });
 const syncPreset=()=>{
  const key=selfFloors.fields.map(field=>field.value===''?'0':field.value).join(',');
  preset.value=[...preset.options].some(opt=>opt.value===key)?key:'custom';
 };
 for(const field of selfFloors.fields)field.addEventListener('input',syncPreset);
 const info=node('p','保存済みの対戦を照合し、役割の全条件を満たす個体値を確認します。',body,'muted');
 const floorInfo=node('p',null,body,'muted');
 const rankingInfo=node('p',null,body,'muted');
 const ownershipInfo=node('p',null,body,'muted');
 const examples=node('p',null,body,'break');
 const qualifyingList=node('ul',null,body,'inventory');
 const boundaryDetail=detail(body,'静的境界と対面別の探索進捗（静的境界は勝敗未検証）','match');
 boundaryDetail.hidden=true;
 const boundaryBody=node('div',null,boundaryDetail,'stack');
 const interruption=node('p',null,body,'muted');
 const actions=node('div',null,body,'actions');
 async function read(budget){
  const iv_floors=selfFloors.read();
  const data=await api('missing-analysis',{action:'explore',evaluation_id:result.evaluation_id,build_id:result.reference.build_id,budget,iv_floors});
  info.textContent='全条件を計算済み '+data.completed_iv_count+' / '+data.eligible_iv_count+'通り ／ 達成確認済み '+data.qualifying_count+'通り ／ 全条件を検証して未達成 '+data.fully_tested_nonqualifying_iv_count+'通り ／ 全条件の検証が未完了 '+data.not_fully_tested_iv_count+'通り';
  floorInfo.textContent=Array.isArray(data.iv_floors)?'適用IV下限 '+data.iv_floors.join('/')+'（全'+(data.raw_iv_count??4096)+'通り中 '+data.eligible_iv_count+'通りが探索対象）':'';
  const rInfo=ranking70OrInfo(data.gl_mega_ranking);
  const exploreStale=data.freshness?.needs_reevaluation?'⚠ 再評価保留（'+(data.freshness.reasons||[]).join(', ')+'） ／ ':'';
  rankingInfo.textContent=exploreStale+(rInfo?'ランキング70点OR基準：'+rInfo.label+'（'+rInfo.detail+'）':'');
  const ownSum=data.ownership_summary;
  if(ownSum){
   ownershipInfo.textContent=data.qualifying_count
    ?'達成確認済みIVの所持照合：完全一致を所持確認 '+ownSum.confirmed_owned_exact_count+'件 ／ 同じIVの所持記録あり '+ownSum.confirmed_owned_count+'件 ／ 所持していない記録 '+ownSum.confirmed_absent_recorded_count+'件 ／ 所持未確認 '+ownSum.unconfirmed_count+'件（種族の所持確認 '+ownSum.species_confirmed_owned_count+'件）'
    :'この種族の所持確認済み登録 '+ownSum.species_confirmed_owned_count+'件（未記録は未所持とみなしません）';
  }else ownershipInfo.textContent='';
  examples.textContent=data.qualifying.length?'達成を確認したIV'+(data.qualifying_count>data.qualifying.length?'（一部）':'')+'　'+data.qualifying.map(ivText).join('、'):'';
  qualifyingList.replaceChildren();
  const refCandidate=result.candidates?.find(row=>row.build_id===result.reference.build_id);
  const template=data.candidate||(refCandidate?{species_id:refCandidate.species_id,moves:refCandidate.moves}:null);
  for(const item of data.qualifying||[]){
   const li=node('li',null,qualifyingList);
   const levelLabel=item.level!=null?' · Lv'+item.level:'';
   const cpLabel=item.cp!=null?' · CP '+item.cp:'';
   node('p',ivText(item)+levelLabel+cpLabel,li,'break');
   const matches=Array.isArray(item.owned_instances)?item.owned_instances:[];
   const ownLabel=heldLabel({owned_instances:matches});
   const ownTone=matches.some(r=>r.state==='confirmed_owned'&&r.build_match==='exact')?'good'
    :matches.some(r=>r.state==='confirmed_owned')?'wait'
    :matches.some(r=>r.state==='confirmed_absent')?'fail':'muted';
   const tagsWrap=node('div',null,li,'tags');
   tag(tagsWrap,ownLabel,ownTone);
   const seenBadges=new Set();
   for(const record of matches){
    for(const [label,tone] of megaStatusBadges(record,item.level,data.mega_condition)){
     if(!seenBadges.has(label)){seenBadges.add(label);tag(tagsWrap,label,tone);}
    }
   }
   for(const line of trainingGoalLines(item.training_goal)){
    node('p',line,li,'muted break');
   }
   if(template&&item.level!=null){
    const rowActions=node('div',null,li,'actions');
    button(rowActions,'比較候補へ追加',()=>{
     addAlternative({species_id:template.species_id,ivs:{attack:item.attack,defense:item.defense,hp:item.hp},level:item.level,moves:template.moves});
    },'quiet');
   }
  }
  if(data.qualifying_count>data.qualifying.length){
   node('li','表示は最大32件（所持確認済みを優先表示）です。',qualifyingList,'muted');
  }
  boundaryBody.replaceChildren();
  if(data.boundary_counts){
   node('p','全体の静的境界（HP・CMP・ダメージ変化境界／勝敗未検証）：'+Object.entries(data.boundary_counts).map(([k,n])=>(boundaryLabels[k]||k)+n+'件').join('・'),boundaryBody,'muted break');
  }
  if(Array.isArray(data.conditions)&&data.conditions.length){
   const condList=node('ul',null,boundaryBody,'comparisons');
   for(const [i,cond] of data.conditions.entries()){
    const li=node('li',null,condList);
    node('strong','対面'+(i+1)+'：'+name(cond.opponent.species_id)+' '+ivText(cond.opponent.ivs)+'（盾 '+cond.shields.join(' / ')+(cond.energy?'・開始ゲージ'+cond.energy:'')+'）',li);
    node('p','対戦進捗：計算済み '+cond.completed_count+' / '+cond.eligible_iv_count+'通り（未計算 '+cond.remaining_count+'通り）',li);
    node('p','静的境界（勝敗未検証）：'+Object.entries(cond.boundary_counts||{}).map(([k,n])=>(boundaryLabels[k]||k)+n+'件').join('・'),li,'muted break');
   }
  }
  boundaryDetail.hidden=!data.boundary_counts&&!(Array.isArray(data.conditions)&&data.conditions.length);
  interruption.textContent=data.retry_needed?'途中の対戦結果を確定できませんでした。検証済みの結果は保存されています。「追加検証」で再開できます。':'';
  announce(interruption.textContent||(budget?'新規対戦 '+data.new_battles+'件。探索の進捗を更新しました。':'保存済みの探索範囲を確認しました。'));
 }
 button(actions,'探索範囲を確認',()=>perform(()=>read(0)),'quiet');
 if(result.can_calculate){
  // Explicit opt-in budget: never silently launch a 4096-IV background job.
  const budgetSelect=node('select',null,actions);
  budgetSelect.setAttribute('aria-label','追加検証数');
  for(const count of [1,8,32]){
   const option=node('option',count+'件',budgetSelect);
   option.value=String(count);
  }
  button(actions,'追加検証',()=>perform(()=>read(Number(budgetSelect.value))),'quiet');
 }
 renderOpponentBoundaries(body,result);
}
function defaultBuildForForm(targetSid,sourceCandidate){
 const pokemon=catalog[targetSid];
 if(!pokemon)return null;
 const fastPool=pokemon.fastMoves||[],chargePool=pokemon.chargedMoves||[],def=pokemon.default_moves||{};
 const fast=fastPool.includes(def.fast)?def.fast:fastPool[0];
 const c1=chargePool.includes(def.charged1)?def.charged1:chargePool[0];
 const c2=(def.charged2&&def.charged2!==c1&&chargePool.includes(def.charged2))?def.charged2:chargePool.find(m=>m!==c1);
 if(!fast||!c1||!c2||c1===c2)return null;
 const out={species_id:targetSid,ivs:sourceCandidate.ivs,level:sourceCandidate.level??20,moves:{fast,charged:[c1,c2]}};
 if(sourceCandidate.owned_species_id&&sourceCandidate.owned_species_id!==targetSid)out.owned_species_id=sourceCandidate.owned_species_id;
 else if(sourceCandidate.species_id&&sourceCandidate.species_id!==targetSid)out.owned_species_id=sourceCandidate.species_id;
 return out;
}
// This is a view of the existing comparison, not a second calculation or a team recommendation.
function renderTournamentSummary(result,targets,isStale,revision){
 const root=$('tournament-summary');
 root.replaceChildren();root.hidden=editRevision!==revision;
 node('h3','大会前チェック',root);
 if(isStale){
  node('p','結果が古いため、手持ちや厳選の判断には使えません。現在の条件で保存済みの対面結果を照合してください。',root,'muted');
  return;
 }
 const role=roles[result.role.role_id]||result.role.role_id;
 node('p',role+' ／ 優先度 '+(priorities[result.role.priority]||result.role.priority),root,'muted');
 const next={
  covered:result.candidates.some(candidate=>candidate.status==='sufficient'&&candidate.role_ownership_confirmed===true)
   ?'まずは条件を満たす手持ちを確認':'手持ちで補うには開始ゲージの条件を確認',
  ownership_confirmation_needed:'まずは条件を満たした候補の所持・技・育成状況を確認',
  evidence_pending:'厳選の前に、未計算の重要対面を確認',
  gap:'比較した候補では不足。厳選・別候補の検討へ',
 };
 node('strong',next[result.state]||'判断に必要な対面結果を確認',root);
 const grid=node('div',null,root,'decision-grid');
 const own=node('div',null,grid);
 const close=node('div',null,grid);
 node('h3','手持ち・代替候補',own);
 node('h3','確認したい重要対面',close);
 const list=node('ul',null,own,'inventory');
 const order={ready:0,conditionalOwned:1,ownedToCheck:2,qualified:3,conditional:4};
 const candidates=result.candidates.flatMap(candidate=>{
  const exact=candidate.role_ownership_confirmed===true;
  const held=candidate.owned_instances.some(record=>record.state==='confirmed_owned');
  const type=candidate.status==='sufficient'
   ?(exact?'ready':held?'ownedToCheck':'qualified')
   :candidate.status==='conditional'?(exact?'conditionalOwned':held?'ownedToCheck':'conditional')
   :held?'ownedToCheck':null;
  return type?[{candidate,type}]:[];
 }).sort((a,b)=>order[a.type]-order[b.type]);
 const jump=({target,ancestors})=>{
  for(const panel of [...ancestors,target])panel.open=true;
  const heading=target.firstElementChild;
  heading.focus({preventScroll:true});heading.scrollIntoView({block:'start'});
 };
 for(const {candidate,type} of candidates){
  const target=targets.get(candidate.build_id);
  const row=node('li',null,list);
  button(row,buildText(candidate),()=>jump({target:target.card,ancestors:target.ancestors}),'quiet');
  const label={
   ready:'手持ちで条件達成',
   conditionalOwned:'手持ち・開始ゲージ条件付き',
   ownedToCheck:candidate.status==='unavailable'?'所持記録あり・条件未達':candidate.status==='pending'
    ?'所持記録あり・未計算の対面あり':'所持記録あり・構成や開始条件を要確認',
   qualified:'対面条件を満たす・所持未確認',
   conditional:'開始ゲージ条件付き・所持未確認',
  }[type];
  node('p',label+' ／ '+comparisonLabel(candidate,result.reference),row,'muted');
 }
 if(!candidates.length)node('p','この比較に条件達成候補・所持記録はありません。未計算なら、まだ不足とは判断できません。',own,'muted');
 const reference=result.candidates.find(candidate=>candidate.build_id===result.reference.build_id);
 const referenceTarget=targets.get(result.reference.build_id);
 // A condition is covered only by an exact, confirmed build that meets the role for all selected matchups.
 const ready=candidates.filter(entry=>entry.type==='ready');
 const baseRows=(reference?.conditions||[]).map(condition=>{
  const key=conditionKey(condition);
  const peers=ready.filter(({candidate})=>candidate.build_id!==reference.build_id
   && candidate.conditions.some(other=>conditionKey(other)===key&&other.state==='complete'&&other.meets===true));
  return {condition,peers};
 });
 const verified=baseRows.filter(({condition})=>condition.state==='complete'&&condition.meets!=null).length;
 node('p','基準個体で確認済み '+verified+' / '+baseRows.length+' 対面',close,'muted');
 const matchList=node('ul',null,close,'inventory');
 const unresolved=baseRows.filter(({condition})=>condition.state!=='complete'||condition.meets!==true);
 for(const {condition,peers} of unresolved){
  const row=node('li',null,matchList);
  const energy=condition.spec?.combatants?.[0]?.initial?.energy??0;
  const title=name(condition.opponent.species_id)+' · 盾 '+condition.shields.join('/')+(energy?' · 開始ゲージ '+energy:'');
  const target=referenceTarget.matches.get(condition);
  button(row,title,()=>jump({target,ancestors:[...referenceTarget.ancestors,referenceTarget.card]}),'quiet');
  const label=condition.state==='complete'&&condition.meets===false?'基準個体で条件未達':'基準個体では未計算・結果なし';
  node('p',label+(peers.length?' ／ 手持ちの代替あり：'+peers.map(({candidate})=>name(candidate.species_id)).join('、'):''),row,'muted');
 }
 if(baseRows.length&&!unresolved.length)node('p','基準個体は指定の全対面で条件を満たします。',close,'muted');
 node('p','指定した候補・IV・技・対面だけの判定です。未確認を未所持と見なさず、パーティ全体での入替や実戦での再現性は別に確認してください。',root,'muted');
}

function renderResult(result,request,revision){
 const tree=$('result-tree');tree.replaceChildren();
 const targets=new Map();
 fixedEvidenceTargets.clear();$('tactic-evidence-results').replaceChildren();
 const species=detail(tree,name(result.reference.species_id),'edit',true);
 const role=detail(species,roles[result.role.role_id]||result.role.role_id,'role',true);
 const cards=node('div',null,role,'stack');
 const isStale=result.evidence_state==='stale'||Boolean(result.freshness?.needs_reevaluation);
 tag(node('div',null,cards,'tags'),...(isStale?gaps.stale:(gaps[result.state]||gaps.evidence_pending)));
 if(isStale){
  const reasons=(result.freshness?.reasons||[]).filter(Boolean);
  node('p','⚠ 再評価が必要（再評価保留）：計算データ・ランキング・ルール等の更新が検出されたため、旧結果を新結果として表示しません。'+(reasons.length?'（理由: '+reasons.join(', ')+'）':''),cards,'muted break');
 }
 renderExploration(cards,result);
 const conditions=result.candidates.flatMap(item=>item.conditions);
 node('p','優先度 '+(priorities[result.role.priority]||result.role.priority)+' ／ 確認済みの対面 '+conditions.filter(item=>item.state==='complete').length+' / '+conditions.length,cards,'muted');
 const sorted=[...result.candidates].sort((a,b)=>Number(b.build_id===result.reference.build_id)-Number(a.build_id===result.reference.build_id));
 for(const candidate of sorted){
  const baseline=candidate.build_id===result.reference.build_id;
  const card=detail(cards,buildText(candidate)+' · '+comparisonLabel(candidate,result.reference),'candidate',baseline);
  const body=node('div',null,card,'stack');
  const tags=node('div',null,body,'tags');
  const badges=baseline?assessment:substitutes;
  tag(tags,...(badges[candidate.status]||badges.pending));
  if(candidate.party_substitution==='pending')tag(tags,'パーティでの入替は未評価','wait');
  const rankInfo=ranking70OrInfo(candidate.gl_mega_ranking);
  if(rankInfo)tag(tags,rankInfo.label,rankInfo.tone);
  node('p','技構成　'+moveText(candidate),body,'muted');
  if(candidate.owned_species_id&&candidate.owned_species_id!==candidate.species_id){
   node('p','所持形態：'+name(candidate.owned_species_id)+' → 評価対象：'+name(candidate.species_id)+'（形態を区別して評価）',body,'muted');
  }
  const reach=candidate.reachable_forms;
  const reachTargets=reach?[...(reach.evolutions||[]),...(reach.mega_forms||[])].filter(id=>id!==candidate.species_id&&catalog[id]):[];
  if(reachTargets.length){
   const reachBar=node('div',null,body,'actions');
   node('span','到達可能な通常進化・メガ候補：',reachBar,'muted');
   for(const targetSid of reachTargets){
    const alt=defaultBuildForForm(targetSid,candidate);
    if(alt)button(reachBar,'比較候補へ追加（'+name(targetSid)+'）',()=>addAlternative(alt),'quiet');
   }
  }
  if(rankInfo)node('p','ランキング70点OR基準：'+rankInfo.detail,body,'muted');
  if(result.can_sandbox){
   fixedEvidenceTargets.set(candidate.build_id,
    node('p','固定戦術：保存済みの根拠は上のパネルから照合できます。',body,'muted'));
  }
  if($('tactic-evidence-panel').dataset.observedSearch==='1'){
   const observed=detail(body,'観測戦術の参考結果を確認','match');
   const controls=node('div',null,observed,'stack');
   const content=node('div',null,controls,'stack');
   button(controls,'この個体の保存結果を照合',()=>perform(()=>
    compareSavedObserved(result.evaluation_id,candidate.build_id,content)),'quiet');
  }
  node('h3','対面ごとの結果',body);
  const matches=new Map(candidate.conditions.map(condition=>[condition,renderMatch(body,condition,candidate,result,request)]));
  targets.set(candidate.build_id,{card,matches,ancestors:[species,role]});
  renderInventory(body,candidate,request);
 }
 renderTournamentSummary(result,targets,isStale,revision);
 displayed={revision,evaluation_id:result.evaluation_id};$('edited').hidden=editRevision===revision;$('results').hidden=false;
}
async function evaluate(request,revision){
 const result=await api('missing-analysis',request);
 if(!result.reference||!Array.isArray(result.candidates))throw Error('分析結果を読み取れませんでした。');
 lastRequest=request;
 renderResult(result,request,revision);
 try{sessionStorage.setItem(missingFormKey,JSON.stringify(request));}catch{}
}
function simulate(condition,request){
 const revision=displayed.revision;
 perform(async()=>{
  announce('指定した1対面を計算しています。');
  const result=await api('battles/simulate',condition.spec);
  if(result.status!=='complete')throw Error(result.error?.message||'対面の結果を確定できませんでした。');
  await evaluate(request,revision);announce('対面を計算し、保存済みの結果を照合しました。');
 });
}
function confirmOwnership(change,request,form,{reloadLedger=false}={}){
 const revision=displayed?.revision??editRevision;
 perform(async()=>{
  announce('所持の確認を記録しています。');
  await api('missing-analysis',{action:'ownership',...change});
  if(form)form.hidden=true;
  let refreshFailed=false;
  if(request){
   try{await evaluate(request,revision);}catch{refreshFailed=true;}
  }
  if(reloadLedger||inventoryLoaded){
   try{await loadInventory(false);}catch{refreshFailed=true;}
  }
  announce(refreshFailed?'所持の確認は記録しました。画面の更新に失敗しました。もう一度読み込んでください。':'所持の確認を記録しました。',refreshFailed);
 });
}
function linkedTactics(){
 try{
  const link=JSON.parse(sessionStorage.getItem(tacticLinkKey)||'null');
  if(/^[a-f0-9]{64}$/.test(link?.evaluation_id)&&Array.isArray(link.search_ids)&&
     link.search_ids.length>=1&&link.search_ids.length<=6&&
     link.search_ids.every(id=>typeof id==='string'&&/^[a-f0-9]{64}$/.test(id)))return link;
 }catch{}
 return null;
}
async function compareSavedTactics(){
 const selected=[...selectedTacticSearches].filter(id=>/^[a-f0-9]{64}$/.test(id)).slice(0,6);
 const link=linkedTactics();
 let evaluationId,searchIds;
 if(selected.length){
  if(!displayed?.evaluation_id)throw Error('先に「保存済みの対面結果を照合」を実行してください。');
  evaluationId=displayed.evaluation_id;
  searchIds=selected;
 }else{
  if(!link)throw Error('保存済みの戦術探索を選択するか、Sandboxから探索結果を引き継いでください。');
  if(!displayed||displayed.evaluation_id!==link.evaluation_id)
   throw Error('比較条件が変更されています。不足分析をもう一度照合してください。');
  evaluationId=link.evaluation_id;
  searchIds=link.search_ids;
 }
 const data=await api('missing-analysis',{action:'tactic_evidence',
  evaluation_id:evaluationId,search_ids:searchIds});
 if(data.schema!=='missing-tactic-evidence-v1'||!Array.isArray(data.builds))
  throw Error('戦術証拠の形式が異なります。');
 const root=$('tactic-evidence-results');root.replaceChildren();
 node('p','標準状態：'+(gaps[data.standard_state]?.[0]||'不明')+
  ' ／ 新規対戦 '+data.new_battles+'件',root,'muted');
 node('p','理論上の戦術であり、観測情報に基づく実戦再現性は未検証です。',root,'muted');
 node('p','以下は保存済み戦術だけの参考順です。既存の推薦順・所持判定・不足判定は変更しません。',root,'muted');
 for(const build of [...data.builds].sort((a,b)=>
  (a.advisory?.evidence_order??999)-(b.advisory?.evidence_order??999))){
  const target=fixedEvidenceTargets.get(build.build_id);
  if(target&&build.advisory){
   target.textContent='固定戦術（参考）：宣言した'+build.advisory.required_conditions+
    '条件中 '+build.advisory.theoretical_supported_conditions+
    '条件で理論上の成立例を保存。観測情報に基づく実戦再現性は未検証。';
  }
  if(!build.conditions.length)continue;
  const advisory=build.advisory;
  const group=detail(root,(advisory?'参考'+advisory.evidence_order+'位 · ':'')+
   '候補 '+build.build_id.slice(0,12)+'…','candidate');
  node('p',build.theoretical_all_conditions?'全指定対面に理論上の勝ち筋があります。実戦の充足は未確認です。':
   '全指定対面での役割充足は証明できていません。',group);
  if(advisory){
   node('p','指定条件 '+advisory.required_conditions+'件 ／ 実際に確認 '+advisory.tested_conditions+
    '件 ／ 固定戦術で条件達成 '+advisory.theoretical_supported_conditions+'件 ／ 不利シールドで達成 '+
    advisory.unfavorable_shield_conditions+'件',group,'muted');
   if(advisory.only_observed_complete_build)
    node('p','今回選んだ個体・保存済み戦術の範囲では、全条件を満たした候補はこの個体だけです。未探索個体との比較ではありません。',group,'muted');
   node('p','代替の実用性：未検証（相手の判断・非公開情報への依存は排除できていません）',group,'muted');
  }
  for(const condition of build.conditions){
   const box=detail(group,'重要対面：検証 '+condition.tested_scripts+'／条件達成 '+condition.matching_scripts,'match');
   node('p','標準計算：'+(condition.standard.meets===true?'条件達成':condition.standard.meets===false?'条件未達':'証拠不足'),box);
   for(const group of condition.response_sensitivity||[]){
    const label='自分の固定行動「'+group.strategy+'」：保存済みシナリオ '+
      group.tested_scenarios+'件 ／ 条件達成 '+group.matching_scenarios+
      '件 ／ 未達 '+group.nonmatching_scenarios+
      '件 ／ 判定保留 '+group.unverified_scenarios+'件。';
    node('p',label+(group.observed_disagreement?'相手側の条件で結果が変わっています。':
      '結果が変わらないと証明したものではありません。')+
      ' 相手の全行動は未網羅、実戦再現性も未検証です。',box,'muted');
   }
   if(condition.response_sensitivity_truncated)node('p','固定行動別の概要は一部のみ表示しています。',box,'muted');
   for(const path of condition.paths){
    node('p',path.strategy+' ／ 相手の反応 '+path.opponent_response+' ／ '+
      (path.meets===true?'戦術で条件達成':path.meets===false?'条件未達':'未実行・未確定')+
      ' ／ 実戦再現性は未検証',box,'muted');
    const assumptions=Array.isArray(path.information_assumptions)?path.information_assumptions:[];
    const labels={
     fixed_timed_self_actions:'自分の行動を事前に固定',
     prespecified_opponent_actions:'相手の未来の行動を仮定',
     unrevealed_opponent_charged_move_assumed:'未公開の相手ゲージ技を仮定',
     assumed_opponent_shield_choice:'相手のシールド判断を仮定',
     own_shield_before_opponent_move_reveal:'相手の技が分かる前にシールド判断'
    };
    if(assumptions.length)node('p','情報の前提：'+assumptions.map(
     code=>labels[code]||'未分類の前提').join('・')+
     '。実戦で選べる行動とは限りません。',box,'muted');
   }
   if(condition.truncated)node('p','表示は8件まで。件数は全件を集計しています。',box,'muted');
  }
 }
 announce('標準対戦・保有状態を変更せず、保存済み戦術を照合しました。');
}
function tacticSearchSummary(){
 return '表示 '+tacticSearchItems.length+'件'+(tacticSearchCursor?'（続きあり）':'')+
  ' ／ 選択中 '+selectedTacticSearches.size+' / 6件';
}
function renderTacticSearches(){
 const list=$('tactic-search-items');list.replaceChildren();
 if(!tacticSearchItems.length)node('li','保存済みの固定戦術探索はまだありません。',list,'muted');
 for(const item of tacticSearchItems){
  const row=node('li',null,list);
  const checkLabel=node('label',null,row,'check');
  const box=node('input',null,checkLabel);box.type='checkbox';
  box.checked=selectedTacticSearches.has(item.search_id);
  node('span','照合対象に選ぶ · '+buildText(item.self)+' vs '+buildText(item.opponent),checkLabel,'break');
  box.addEventListener('change',()=>{
   if(box.checked){
    if(selectedTacticSearches.size>=6){
     box.checked=false;announce('照合できる固定戦術は最大6件までです。',true);return;
    }
    selectedTacticSearches.add(item.search_id);
   }else selectedTacticSearches.delete(item.search_id);
   $('tactic-search-summary').textContent=tacticSearchSummary();
  });
  node('p','盾 '+item.shields.join(' / ')+' · 開始ゲージ '+item.energy+' · 完了 '+
   item.complete_scripts+' / 予定 '+item.planned_scripts+'（試行 '+item.attempted_scripts+'）',row,'muted break');
  const flags=node('div',null,row,'tags');
  tag(flags,item.version_current?'現在の計算データと一致':'計算データ更新あり',item.version_current?'good':'wait');
  node('small','探索ID '+item.search_id.slice(0,12)+'…',row,'muted break');
 }
 $('tactic-search-summary').textContent=tacticSearchSummary();
 $('tactic-search-more').hidden=!tacticSearchCursor;
 $('tactic-evidence-read').hidden=!linkedTactics()&&!tacticSearchItems.length;
}
async function loadTacticSearches(append){
 const request={action:'tactic_search_list',limit:24};
 if(append&&tacticSearchCursor)request.after_id=tacticSearchCursor;
 const result=await api('missing-analysis',request);
 if(!Array.isArray(result.items))throw Error('固定戦術一覧の応答が不正です。');
 tacticSearchItems=append?tacticSearchItems.concat(result.items):result.items;
 tacticSearchCursor=result.has_more?result.next_after:null;
 if(!append&&!selectedTacticSearches.size){
  for(const id of linkedTactics()?.search_ids||[]){
   if(tacticSearchItems.some(item=>item.search_id===id)&&selectedTacticSearches.size<6)
    selectedTacticSearches.add(id);
  }
 }
 renderTacticSearches();
 announce('保存済みの固定戦術探索を読み込みました。');
}
function renderObservedSearches(){
 const list=$('observed-search-items');list.replaceChildren();
 if(!observedSearchItems.length)node('li','保存済みの観測探索はまだありません。',list,'muted');
 for(const item of observedSearchItems){
  const row=node('li',null,list);
  const first=item.worlds?.[0];
  const headline=first?(buildText(first.self)+' vs '+name(first.opponent.species_id)+
   '（候補 '+item.world_count+'件'+(item.worlds_truncated?'・一部表示':'')+'）'):('候補 '+item.world_count+'件');
  node('p',headline,row,'break');
  const roleIds=(item.roles||[]).map(r=>typeof r==='string'?r:r?.id).filter(Boolean).join('・')||'なし';
  node('p','再生 '+item.work+'回 · '+item.scenario_count+'シナリオ · 役割 '+roleIds+
   (item.paused?' · 一時停止中':''),row,'muted break');
  const flags=node('div',null,row,'tags');
  tag(flags,item.version_current?'現在の計算データと一致':'計算データ更新あり',item.version_current?'good':'wait');
  node('small','観測探索ID '+item.search_id.slice(0,12)+'…',row,'muted break');
  button(node('div',null,row,'actions'),'この観測IDを選択',()=>{
   $('observed-search-id').value=item.search_id;
   announce('観測探索ID '+item.search_id.slice(0,12)+'… を選択しました。下の個体カードから照合できます。');
  },'quiet');
 }
 $('observed-search-summary').textContent='表示 '+observedSearchItems.length+'件'+(observedSearchCursor?'（続きあり）':'')+'。';
 $('observed-search-more').hidden=!observedSearchCursor;
}
async function loadObservedSearches(append){
 const request={action:'observed_search_list',limit:24};
 if(append&&observedSearchCursor)request.after_id=observedSearchCursor;
 const result=await api('missing-analysis',request);
 if(!Array.isArray(result.items))throw Error('観測探索一覧の応答が不正です。');
 observedSearchItems=append?observedSearchItems.concat(result.items):result.items;
 observedSearchCursor=result.has_more?result.next_after:null;
 renderObservedSearches();
 announce('保存済みの観測探索を読み込みました。');
}
function renderSandboxTactics(){
 const list=$('sandbox-tactic-items');list.replaceChildren();
 if(!sandboxTacticItems.length)node('li','保存済みのSandbox戦術はまだありません。',list,'muted');
 for(const item of sandboxTacticItems){
  const row=node('li',null,list);
  const when=new Date(item.saved_at*1000);
  const date=Number.isNaN(when.getTime())?'日時不明':when.toLocaleString('ja-JP');
  node('p',item.name+'（版 '+item.revision+' · '+date+'）',row,'break');
  node('p',buildText(item.self)+' vs '+buildText(item.opponent)+' · 盾 '+item.shields.join(' / ')+
   ' · 開始ゲージ '+item.energy+' · 指定行動 '+item.action_count+'件',row,'muted break');
  const flags=node('div',null,row,'tags');
  tag(flags,item.version_current?'現在の計算データと一致':'計算データ更新あり',item.version_current?'good':'wait');
  button(node('div',null,row,'actions'),'Sandboxで参照を開く',()=>{
   try{
    sessionStorage.removeItem('pokemoniv:sandbox-input-v1');
    sessionStorage.setItem(sandboxTacticLoadKey,JSON.stringify({tactic_id:item.tactic_id,revision:item.revision}));
    location.assign('/app/sandbox');
   }catch{announce('Sandboxへの参照引き継ぎを保存できませんでした。',true);}
  },'quiet');
 }
 $('sandbox-tactic-summary').textContent='表示 '+sandboxTacticItems.length+'件（各戦術の最新版・最大40件）。';
}
async function loadSandboxTactics(){
 const result=await api('missing-analysis',{action:'sandbox_tactic_list'});
 if(!Array.isArray(result.items))throw Error('Sandbox戦術一覧の応答が不正です。');
 sandboxTacticItems=result.items;
 renderSandboxTactics();
 announce('保存済みのSandbox戦術を読み込みました。');
}
async function compareSavedObserved(evaluationId,buildId,parent){
 if(!displayed||displayed.evaluation_id!==evaluationId)
  throw Error('対面条件が変わっています。不足分析をもう一度照合してください。');
 const id=$('observed-search-id').value.trim();
 if(!/^[a-f0-9]{64}$/.test(id))throw Error('保存済みの観測探索IDを確認してください。');
 const result=await api('missing-analysis',{action:'observed_evidence',
  evaluation_id:evaluationId,search_ids:[id]});
 if(result.schema!=='missing-observed-evidence-v1'||result.new_battles!==0||
    result.standard_assessment_unchanged!==true||
    result.information_fairness!=='not_established'||
    result.live_reproducibility!=='not_verified'||
    result.practical_role_covered!==false)
  throw Error('保存済みの観測証拠を検証できませんでした。');
 const links=result.links.filter(link=>link.build_id===buildId);
 if(!links.length)throw Error('この個体と一致する観測戦術が保存されていません。');
 parent.replaceChildren();
 for(const link of links){
  tag(node('div',null,parent,'tags'),'有限シナリオの参考結果','wait');
  node('p','一致する相手候補 '+link.matching_worlds+'件 ／ 分析外の追加候補 '+
   link.additional_worlds+'件 ／ 宣言シナリオ '+link.scenario_count+'件 ／ 検証再生 '+link.work+'回',parent,'muted');
  node('p','情報の公平性・実戦再現性は未検証。相手の全行動を網羅した結果ではありません。',parent,'muted');
  if(link.policy_scope_truncated||link.stop_reason==='policy_limit'||link.stop_reason==='work_limit')
   node('p','探索の上限に達しました。未探索の勝ち筋の不存在は証明できません。',parent,'muted');
  if(link.observed_status==='pending')
   node('p','探索は途中です。未確認の条件は不明のままです。',parent,'muted');
  for(const condition of link.conditions){
   const box=detail(parent,'対面 '+condition.opponent.species_id+' · 盾 '+
    condition.shields.join(' / '),'match');
   node('p','通常計算：'+(condition.standard_meets===true?'条件達成':
    condition.standard_meets===false?'条件未達':'未計算・証拠不足'),box);
   node('p',condition.aligned_role_ids.length?
    '同じ役割条件で比べられる観測役割：'+condition.aligned_role_ids.join('、'):
    '通常評価と観測役割の条件が異なります。直接の勝敗比較は保留です。',box,'muted');
   for(const [i,summary] of (condition.policy_scenarios||[]).entries()){
    const values=summary.outcomes||{};
    node('p','方策 '+(i+1)+'：この対面の有限条件 '+summary.scenario_count+
     '件 · 勝ち '+(values.self_ko_win||0)+' / 負け '+(values.opponent_ko_win||0)+
     ' / 同時KO '+(values.simultaneous_ko||0)+' / 時間切れ '+(values.timeout||0)+
     ' / 不明 '+(values.unknown||0),box,'muted');
    for(const role of summary.aligned_roles||[]){
     node('p','条件 '+role.id+'：'+(role.meets===true?'宣言したこの対面の範囲で成立':
      role.meets===false?'未達のケースあり':'未確認が残る')+
      ' · 成立 '+role.passed+' / 未達 '+role.failed+' / 不明 '+role.unknown,box,'muted');
     if(condition.standard_meets===false&&role.meets===true)
      node('p','通常計算で未達の対面に、観測方策による理論上の改善可能性があります。実戦再現性は未検証です。',box,'muted');
    }
   }
  }
  for(const [index,policy] of link.policies.slice(0,8).entries()){
   const box=detail(parent,'共有方策 '+(index+1)+' · '+
    (policy.role===true?'宣言範囲で成立':policy.role===false?'条件未達':'未確定'),'match');
   node('p','検証 '+policy.tested+'件 ／ 未達 '+policy.failed+'件 ／ 不明 '+policy.unknown+'件',box,'muted');
   for(const role of policy.roles){
    const floor=role.resource_floor;
    node('p','役割 '+role.id+'：'+(role.meets===true?'有限範囲で成立':
     role.meets===false?'条件未達':'判定保留')+
     ' ／ 成立 '+role.passed+'・未達 '+role.failed+'・不明 '+role.unknown+
     (floor?' ／ 最低残量HP '+floor.hp+'・盾 '+floor.shields+'・ゲージ '+floor.energy:''),box);
   }
  }
  if(link.evaluation_count>link.policies.length)node('p','表示している方策は一部です。',parent,'muted');
  node('p','通常ランキング・保有判定・博士送り候補は変更されません。',parent,'muted');
 }
 announce('保存済み観測戦術を新規対戦計算なしで照合しました。');
}
function renderHistory(){
 const list=$('history-items');list.replaceChildren();
 if(!historyItems.length)node('li','保存済みの評価はまだありません。',list,'muted');
 for(const [i,item] of historyItems.entries()){
  const row=node('li',null,list);
  const when=new Date(item.created_at*1000);
  const date=Number.isNaN(when.getTime())?'日時不明':when.toLocaleString('ja-JP');
  node('p',date+' · '+(roles[item.role_id]||item.role_id)+' · rev '+item.role_revision,row,'break');
  const flags=node('div',null,row,'tags');
  tag(flags,...(gaps[item.state]||gaps.evidence_pending));
  if(!item.versions_current)tag(flags,'現在の計算データとは異なる','wait');
  node('small','更新#'+item.ledger_revision+' · 評価ID '+item.evaluation_id.slice(0,12),row,'muted break');
  const previous=historyItems.slice(i+1).find(older=>older.comparison_key===item.comparison_key);
  if(previous){
   const before=(gaps[previous.state]||gaps.evidence_pending)[0];
   const after=(gaps[item.state]||gaps.evidence_pending)[0];
   const trend=previous.state===item.state?'判定の変化なし'
    :previous.created_at===item.created_at?'同時刻の別スナップショットあり（前後順は確定できません）'
    :before+' → '+after;
   node('p','同条件の前回記録から：'+trend,row,'muted');
  }else node('small','同条件の前回記録はこの表示範囲にありません。',row,'muted');
 }
 $('history-summary').textContent='表示 '+historyItems.length+'件'+(historyCursor?'（続きあり）':'')+'。保存済みスナップショットを表示中。';
 $('history-more').hidden=!historyCursor;
}
async function loadHistory(append){
 const request={action:'evaluation_history',limit:24};
 if(append&&historyCursor){
  request.after_created_at=historyCursor.created_at;
  request.after_id=historyCursor.evaluation_id;
 }
 const result=await api('missing-analysis',request);
 if(!Array.isArray(result.items))throw Error('履歴一覧の応答が不正です。');
 historyItems=append?historyItems.concat(result.items):result.items;
 historyCursor=result.has_more?result.next_after:null;
 renderHistory();
 announce('保存済みの評価履歴を読み込みました。');
}
async function loadMetaPresetChoices(){
 const result=await api('meta-presets',{});
 if(!Array.isArray(result.items))throw Error('メタプリセット一覧を取得できませんでした。');
 metaPresets=result.items.filter(p=>p&&typeof p.id==='string'&&p.available!==false&&typeof p.sha256==='string');
 const choices=metaPresets.map(p=>[p.id,p.name+'（'+p.rows+'構成）']);
 setOptions($('meta-import-choice'),[['','プリセットを選択'],...choices],result.default_id);
 metaImportRows=[];renderMetaImportRows();
 announce('メタプリセット一覧を取得しました。');
}
function parseMetaImport(csv){
 if(typeof csv!=='string'||csv.length>100000)throw Error('プリセットのサイズが大きすぎます。');
 const unique=new Set(),rows=[];
 for(const line of csv.split(/\r?\n/)){
  if(!line.trim())continue;
  const parts=line.split(',').map(v=>v.trim());
  if(parts.length!==4)continue;
  const sid=parts[0].toLowerCase().replace(/-shadow$/,'_shadow');
  const pokemon=catalog[sid];
  if(!pokemon)continue;
  const [fast,c1,c2]=parts.slice(1);
  if(!pokemon.fastMoves?.includes(fast)||!pokemon.chargedMoves?.includes(c1)||
     !pokemon.chargedMoves?.includes(c2)||c1===c2)continue;
  const key=[sid,fast,c1,c2].join(',');
  if(unique.has(key))continue;
  unique.add(key);
  rows.push({species_id:sid,moves:{fast,charged:[c1,c2]}});
  if(rows.length>=500)break;
 }
 return rows;
}
function renderMetaImportRows(){
 const list=$('meta-import-items');list.replaceChildren();
 const query=normalize($('meta-import-filter').value);
 const found=metaImportRows.filter(r=>normalize(name(r.species_id)+' '+r.species_id+' '+
  [r.moves.fast,...r.moves.charged].map(move).join(' ')).includes(query));
 for(const r of found.slice(0,40)){
  const li=node('li',null,list);
  node('p',name(r.species_id)+' · '+[r.moves.fast,...r.moves.charged].map(move).join(' / '),li,'break');
  button(li,'この相手を対面に追加',()=>{
   if(scenarios.length>=maxScenarios){announce('対面は最大6件までです。',true);return;}
   if(scenarios.some(e=>e.read().species_id===r.species_id&&
      JSON.stringify(e.read().moves)===JSON.stringify(r.moves))){
    announce('同じ種族・技の対面はすでに入力されています。');return;
   }
   addScenario(true,{opponent:r,shields:[1,1],energy:0,requirement:{outcomes:['self_win']}});
   announce('種族と技を対面に追加しました。個体値とレベルを必ず指定してください。');
  },'quiet');
 }
 $('meta-import-summary').textContent='使用可能な技構成 '+metaImportRows.length+'件 ／ 絞り込み '+found.length+
   '件（最大40件表示）。各相手のIV・レベルは空欄のままです。';
 if(metaImportRows.length&&!found.length)node('li','該当するポケモンはありません。',list,'muted');
}
async function loadMetaPresetRows(){
 const id=$('meta-import-choice').value;
 const selected=metaPresets.find(p=>p.id===id);
 if(!selected)throw Error('メタプリセットを選択してください。');
 const data=await api('meta-preset-export',{id:selected.id,expected_sha256:selected.sha256});
 if(data.id!==id||data.sha256!==selected.sha256)throw Error('メタが更新されました。一覧を再取得してください。');
 metaImportRows=parseMetaImport(data.csv);
 renderMetaImportRows();
 announce('メタの技構成を確認しました。取り込む相手を選んでください。');
}
function readReferenceTransfer(){
 let value=null;
 try{
  const raw=sessionStorage.getItem(missingTransferKey);
  sessionStorage.removeItem(missingTransferKey);
  if(!raw||raw.length>2048)return null;
  value=JSON.parse(raw);
  if(value?.schema!=='missing-reference-transfer-v1'||!catalog[value.species_id])return null;
  const moveset=value.moves,pokemon=catalog[value.species_id];
  if(!moveset||!pokemon.fastMoves?.includes(moveset.fast)||
     !Array.isArray(moveset.charged)||moveset.charged.length!==2||
     moveset.charged[0]===moveset.charged[1]||
     !moveset.charged.every(m=>pokemon.chargedMoves?.includes(m)))return null;
  if(value.ivs&&(!['attack','defense','hp'].every(k=>Number.isInteger(value.ivs[k])&&value.ivs[k]>=0&&value.ivs[k]<=15)))return null;
  const out={species_id:value.species_id,moves:moveset,...(value.ivs?{ivs:value.ivs}:{})};
  if(typeof value.owned_species_id==='string'&&catalog[value.owned_species_id])out.owned_species_id=value.owned_species_id;
  if(Number.isInteger(value.mega_level)&&value.mega_level>=1&&value.mega_level<=4)out.mega_level=value.mega_level;
  if(typeof value.charged3==='string'&&Array.isArray(pokemon.extraChargedMoves)&&pokemon.extraChargedMoves.includes(value.charged3))out.charged3=value.charged3;
  return out;
 }catch{return null;}
}
async function connect(manual){
 if(manual)credential=$('credential').value.trim();
 announce('ポケモンと技の一覧を読み込んでいます。');
 try{
  const data=await api('catalog',{});
  if(!data.ready||!data.species)throw Error(data.error||'ポケモンの一覧を準備中です。');
  cpms=Array.isArray(data.cpms)?data.cpms:[];
  moves=data.moves||{};speciesList(data.species);
  $('credential').value='';$('login').hidden=true;$('workspace').hidden=false;
  let savedForm=null;
  try{
   const raw=sessionStorage.getItem(missingFormKey);
   if(raw&&raw.length<=32768){
    const candidate=JSON.parse(raw);
    if(candidate?.action==='evaluate'&&Array.isArray(candidate.candidates)&&
       candidate.candidates.length>=1&&candidate.candidates.length<=8&&
       Array.isArray(candidate.scenarios)&&candidate.scenarios.length>=1&&
       candidate.scenarios.length<=6)savedForm=candidate;
   }
  }catch{}
  const importedReference=readReferenceTransfer();
  if(importedReference)savedForm=null;
  reference=buildEditor($('reference'),'基準個体',{open:true,
   initial:importedReference||savedForm?.candidates[0]});
  if(savedForm){
   for(const condition of savedForm.scenarios)addScenario(false,condition);
   for(const [index,candidate] of savedForm.candidates.slice(1).entries()){
    const editor=buildEditor($('alternatives'),'比較個体',{initial:candidate,
     removable:el=>removeEditor(alternatives,el)});
    alternatives.push(editor);
   }
   if(roles[savedForm.role?.role_id])$('role').value=savedForm.role.role_id;
   if(priorities[savedForm.role?.priority])$('priority').value=String(savedForm.role.priority);
  }else addScenario(false);
   const linked=linkedTactics();
   const panel=$('tactic-evidence-panel');
   const canSandbox=panel.dataset.sandbox==='1';
   const canFixed=panel.dataset.tacticSearch==='1';
   const observed=panel.dataset.observedSearch==='1';
   panel.hidden=!linked&&!canSandbox&&!canFixed&&!observed;
   $('fixed-tactic-controls').hidden=!linked&&!canFixed;
   $('tactic-search-load').hidden=!canFixed;
   $('tactic-evidence-read').hidden=!linked&&!tacticSearchItems.length;
   $('observed-evidence-controls').hidden=!observed;
   $('sandbox-tactic-controls').hidden=!canSandbox;
   if(observed){
    try{
     const link=JSON.parse(sessionStorage.getItem(observedLinkKey)||'null');
     if(/^[a-f0-9]{64}$/.test(link?.search_id))$('observed-search-id').value=link.search_id;
    }catch{}
   }
  announce(importedReference?'通常厳選から種族・技・入力済みIVを引き継ぎました。対戦レベルと対面条件を確認してください。':
   savedForm?'前回の比較条件を復元しました。保存済み結果を照合してください。':
   '基準個体と対面を入力してください。');
 }catch(error){
  credential='';$('login').hidden=false;
  if(error.status===401)announce(manual?'接続キーを確認してください。':'接続キーを入力してください。',manual);
  else announce(error.message,true);
 }
}
$('login-form').addEventListener('submit',event=>{event.preventDefault();perform(()=>connect(true));});
$('analysis-form').addEventListener('input',markEdited);
$('analysis-form').addEventListener('invalid',event=>{
 for(let el=event.target.parentElement;el;el=el.parentElement)if(el.tagName==='DETAILS')el.open=true;
},true);
$('analysis-form').addEventListener('submit',event=>{
 event.preventDefault();
 if(!scenarios.length){announce('確認する対面を1件以上追加してください。',true);$('add-scenario').focus();return;}
 const candidates=[reference,...alternatives].map(item=>item.read());
 if(new Set(candidates.map(item=>JSON.stringify(item))).size!==candidates.length){announce('同じ個体が複数あります。比較する個体の個体値・レベル・技を確認してください。',true);return;}
 const scenarioList=scenarios.map(item=>item.scenario());
 for(const [label,entry] of [...candidates.map((c,i)=>[i===0?'基準個体':'比較個体'+i,c]),...scenarioList.map((s,i)=>['対面'+(i+1)+'の相手',s.opponent])]){
  const cp=computeCpForSpecies(entry.species_id,entry.ivs,entry.level);
  if(cp!=null&&cp>1500){
   const fit=maxLevelForCap(entry.species_id,entry.ivs,1500,50);
   announce(label+'（'+name(entry.species_id)+'）のCPが '+cp+' でスーパーリーグ上限（1500）を超えています。'+(fit?'「SL上限(CP1500以下)に自動設定」を押すか Lv'+fit.level+' 以下に調整してください。':'レベルを調整してください。'),true);
   return;
  }
 }
 const request={action:'evaluate',candidates,scenarios:scenarioList,role:{role_id:$('role').value,revision:1,priority:Number($('priority').value)}};
 const revision=editRevision;
 perform(async()=>{
  announce('保存済みの結果を照合しています。');await evaluate(request,revision);
  announce('保存済みの結果を照合しました。');$('results-heading').focus();
 });
});
function renderScopeRecords(scopes,truncated){
 const list=$('scope-list');list.replaceChildren();
 if(!scopes.length){
  node('li','保存済みのボックス確認範囲はまだありません。',list,'muted');
  return;
 }
 for(const item of scopes){
  const li=node('li',null,list);
  const tags=node('div',null,li,'tags');
  tag(tags,item.current?'最新':'古い記録（再確認が必要）',item.current?'good':'wait');
  if(item.absence_confirmed)tag(tags,'範囲内に不在を確認','muted');
  else if(item.complete)tag(tags,'範囲確認完了','good');
  else tag(tags,'確認途中','wait');
  const range=Array.isArray(item.scope?.box_range)?item.scope.box_range.join('〜'):'';
  node('p',name(item.scope?.species_id)+' · ボックス '+range+(item.scope?.search?' · 検索「'+item.scope.search+'」':''),li,'break');
  node('small','更新#'+item.ledger_revision+(item.confirmed_at?' · '+item.confirmed_at:''),li,'muted break');
 }
 if(truncated)node('li','表示は最新32件までです。',list,'muted');
}
function renderLedgerItem(parent,item){
 const row=node('li',null,parent);
 const tags=node('div',null,row,'tags');
 tag(tags,ownership[item.state]||'未確認',item.state==='confirmed_owned'?'good':item.state==='confirmed_absent'?'fail':'wait');
 node('p',name(item.species_id)+' '+ivText(item.ivs)+' · CP '+(item.current_cp??'未記録')+' / Lv '+(item.current_level??'未記録'),row,'break');
 node('small','技 '+observedMovesText(item.current_moves)+(item.mega_level!=null?' · メガLv'+item.mega_level:'')+' · rev '+item.revision+(item.confirmed_at?' · '+item.confirmed_at:''),row,'muted break');
 if(item.state==='confirmed_owned'){
  button(node('div',null,row,'actions'),'パーティ作成へ送る',()=>sendOwnedToParty(item),'quiet');
 }
 const panel=detail(row,'履歴・所持状態の更新','record');
 node('small','記録ID '+item.instance_id,panel,'break');
 const historyBox=node('div',null,panel,'stack');
 button(node('div',null,panel,'actions'),'履歴を表示',()=>perform(()=>loadOwnershipHistory(item.instance_id,historyBox)),'quiet');
 const updateForm=node('form',null,panel,'stack');
 const fields=node('div',null,updateForm,'grid');
 const cp=input(fields,'現在のCP',{type:'number',min:10,max:10000,step:1,required:true});
 if(item.current_cp!=null)cp.value=String(item.current_cp);
 const level=input(fields,'現在のLv（任意）',{type:'number',min:1,max:51,step:.5});
 if(item.current_level!=null)level.value=String(item.current_level);
 const canMega=canMegaSpecies(item.species_id);
 const megaLevel=canMega?select(fields,'現在のメガレベル（任意）',[['','変更しない／未記録'],['1','メガレベル 1'],['2','メガレベル 2'],['3','メガレベル 3'],['4','スーパーMAX (Lv4)']]):null;
 if(megaLevel&&item.mega_level!=null)megaLevel.value=String(item.mega_level);
 const pokemon=catalog[item.species_id]||{};
 const fast=select(fields,'通常技（任意）',[['','変更しない'],...(pokemon.fastMoves||[]).map(id=>[id,move(id)])],'wide');
 const c1=select(fields,'ゲージ技1（任意）',[['','変更しない'],...(pokemon.chargedMoves||[]).map(id=>[id,move(id)])]);
 const c2=select(fields,'ゲージ技2（任意）',[['','なし／変更しない'],...(pokemon.chargedMoves||[]).map(id=>[id,move(id)])]);
 const hasOption=(field,value)=>Boolean(value&&[...field.options].some(option=>option.value===value));
 if(hasOption(fast,item.current_moves?.fast))fast.value=item.current_moves.fast;
 if(hasOption(c1,item.current_moves?.charged?.[0]))c1.value=item.current_moves.charged[0];
 if(hasOption(c2,item.current_moves?.charged?.[1]))c2.value=item.current_moves.charged[1];
 const validateMovePair=()=>c2.setCustomValidity(c1.value&&c2.value&&c1.value===c2.value?'異なるゲージ技を選んでください。':'');
 c1.addEventListener('change',validateMovePair);c2.addEventListener('change',validateMovePair);
 checkbox(updateForm,'ゲーム内で、この個体の所持と現在のCP・技を確認した');
 const updateBtn=node('button',item.state==='confirmed_owned'?'CP・Lv・技を更新する':'所持を再確認して記録',node('div',null,updateForm,'actions'),'quiet');
 updateBtn.dataset.action='';updateBtn.disabled=busy;
 let prevPayload='',updateEventId='';
 updateForm.addEventListener('submit',event=>{
  event.preventDefault();
  const observation={species_id:item.species_id,ivs:item.ivs,current_cp:cp.valueAsNumber};
  if(level.value)observation.current_level=level.valueAsNumber;
  if(megaLevel&&megaLevel.value)observation.mega_level=Number(megaLevel.value);
  const charged=[c1.value,c2.value].filter(Boolean);
  if(fast.value||charged.length){
   observation.current_moves={fast:fast.value||item.current_moves?.fast||null,charged:charged.length?charged:item.current_moves?.charged||null};
  }else if(item.current_moves){
   observation.current_moves=item.current_moves;
  }
  const encoded=JSON.stringify([item.revision,observation]);
  if(prevPayload!==encoded){prevPayload=encoded;updateEventId=crypto.randomUUID();}
  confirmOwnership({instance_id:item.instance_id,event_id:updateEventId,expected_revision:item.revision,
   state:'confirmed_owned',register:false,observation},lastRequest,updateForm,{reloadLedger:true});
 });
 if(item.state!=='confirmed_absent'){
  const absentForm=node('form',null,panel,'stack');
  checkbox(absentForm,'ゲーム内で、この個体を所持していないことを確認した');
  const absentBtn=node('button','所持していないと記録',node('div',null,absentForm,'actions'),'quiet');
  absentBtn.dataset.action='';absentBtn.disabled=busy;
  const absentEventId=crypto.randomUUID();
  absentForm.addEventListener('submit',event=>{
   event.preventDefault();
   confirmOwnership({instance_id:item.instance_id,event_id:absentEventId,expected_revision:item.revision,
    state:'confirmed_absent'},lastRequest,absentForm,{reloadLedger:true});
  });
 }
 return row;
}
async function loadInventory(append){
 const speciesInput=$('inventory-species').value.trim();
 const species=speciesInput?resolveSpecies(speciesInput):'';
 if(speciesInput&&!species)throw Error('絞り込みの種族は一覧からフォルムまで選択してください。');
 const state=$('inventory-state').value;
 const filterKey=JSON.stringify({species,state});
 if(append&&filterKey!==inventoryFilterKey){
  await loadInventory(false);
  announce('絞り込み条件が変更されたため、先頭から読み込み直しました。');
  return;
 }
 const payload={action:'ownership_list',limit:64,include_scopes:!append};
 if(species)payload.species_id=species;
 if(state)payload.state=state;
 if(append&&inventoryCursor)payload.after=inventoryCursor;
 const data=await api('missing-analysis',payload);
 if(append&&inventoryLedgerRevision!=null&&data.ledger_revision!==inventoryLedgerRevision){
  await loadInventory(false);
  announce('手持ち記録が更新されたため、先頭から最新の状態を読み込み直しました。');
  return;
 }
 inventoryFilterKey=filterKey;
 inventoryLedgerRevision=data.ledger_revision;
 inventoryCursor=data.has_more?data.next_after:null;
 inventoryLoaded=true;
 const list=$('inventory-items');
 if(!append)list.replaceChildren();
 else list.querySelectorAll(':scope > li.inventory-note').forEach(el=>el.remove());
 const items=Array.isArray(data.items)?data.items:[];
 if(!items.length){
  if(data.has_more){
   node('li','この範囲には該当個体はありません（続きあり）。「次のページを読み込む」で残りの記録を確認できます。',list,'muted inventory-note');
  }else if(!list.querySelector(':scope > li[data-inventory-item="1"]')){
   node('li','条件に一致する登録個体はありません。未登録の個体は「未所持」とはみなされません。',list,'muted inventory-note');
  }
 }else{
  for(const item of items){
   const li=renderLedgerItem(list,item);
   li.dataset.inventoryItem='1';
  }
 }
 $('inventory-more').hidden=!data.has_more||!inventoryCursor;
 $('inventory-summary').textContent='更新番号 '+data.ledger_revision+' ／ 表示 '+list.querySelectorAll(':scope > li[data-inventory-item="1"]').length+'件'+(data.has_more?'（続きあり）':'');
 if(!append&&Array.isArray(data.scopes))renderScopeRecords(data.scopes,Boolean(data.scopes_truncated));
 announce(!items.length&&data.has_more?'この範囲には該当個体がありませんでした。続きを読み込めます。':'手持ち一覧を読み込みました。');
}
async function submitScope(){
 if(inventoryLedgerRevision==null)throw Error('先に「手持ち一覧を読み込む」を押して最新の手持ち記録を確認してください。');
 const species=resolveSpecies($('scope-species').value);
 if(!species)throw Error('確認したポケモンは一覧からフォルムまで選択してください。');
 const first=$('scope-start').valueAsNumber,last=$('scope-end').valueAsNumber;
 if(!Number.isInteger(first)||!Number.isInteger(last)||first<1||last>100000||first>last)
  throw Error('ボックス範囲の開始番号と終了番号を確認してください。');
 const complete=$('scope-complete').checked;
 const absence_confirmed=complete&&$('scope-absence').checked;
 const search=$('scope-search').value;
 const payload={expected_ledger_revision:inventoryLedgerRevision,species_id:species,
  search,box_range:[first,last],complete,absence_confirmed};
 const encoded=JSON.stringify(payload);
 if(scopePrevious!==encoded){scopePrevious=encoded;scopeEventId=crypto.randomUUID();}
 await api('missing-analysis',{action:'ownership_scope',event_id:scopeEventId,...payload});
 await loadInventory(false);
 announce('ボックス確認範囲を記録しました。個別レコードの所持状態は変更していません。');
}
$('history-load').addEventListener('click',()=>perform(()=>loadHistory(false)));
$('history-more').addEventListener('click',()=>perform(()=>loadHistory(true)));
$('meta-import-load').addEventListener('click',()=>perform(loadMetaPresetChoices));
$('meta-import-open').addEventListener('click',()=>perform(loadMetaPresetRows));
$('meta-import-filter').addEventListener('input',renderMetaImportRows);
$('tactic-search-load').addEventListener('click',()=>perform(()=>loadTacticSearches(false)));
$('tactic-search-more').addEventListener('click',()=>perform(()=>loadTacticSearches(true)));
$('tactic-evidence-read').addEventListener('click',()=>perform(compareSavedTactics));
$('observed-search-load').addEventListener('click',()=>perform(()=>loadObservedSearches(false)));
$('observed-search-more').addEventListener('click',()=>perform(()=>loadObservedSearches(true)));
$('sandbox-tactic-load').addEventListener('click',()=>perform(loadSandboxTactics));
$('add-scenario').addEventListener('click',()=>addScenario(true));
$('add-alternative').addEventListener('click',()=>addAlternative());
$('inventory-load').addEventListener('click',()=>perform(()=>loadInventory(false)));
$('inventory-more').addEventListener('click',()=>perform(()=>loadInventory(true)));
const invalidateInventoryCursor=()=>{inventoryCursor=null;$('inventory-more').hidden=true;};
$('inventory-species').addEventListener('input',invalidateInventoryCursor);
$('inventory-state').addEventListener('change',invalidateInventoryCursor);
$('scope-complete').addEventListener('change',()=>{
 const done=$('scope-complete').checked;
 $('scope-absence').disabled=!done;
 if(!done)$('scope-absence').checked=false;
});
$('scope-form').addEventListener('submit',event=>{event.preventDefault();perform(submitScope);});
perform(()=>connect(false));
</script></body></html>'''
