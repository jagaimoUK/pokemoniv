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
#tactical-point-preview{border:1px solid #47645d;border-radius:12px;background:#192a30;padding:10px;margin:8px 0}
#tactical-point-preview p{margin:0 0 6px;overflow-wrap:anywhere}
#tactical-point-preview dl{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:0}
#tactical-point-preview dt{color:#cde9d9;font-size:.85rem}
#tactical-point-preview dd{margin:0;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
#tactical-point-preview meter{display:block;width:100%;height:12px}
#tactical-point{max-width:100%}
#tactical-timeline{margin:8px 0;padding:8px;border:1px solid #47645d;border-radius:12px}
#tactical-timeline p{margin:0 0 6px}
#tactical-timeline-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,116px),1fr));gap:6px}
#tactical-timeline-cards button{text-align:left;min-width:0;overflow-wrap:anywhere;padding:8px}
#tactical-timeline-cards button[aria-pressed=true]{outline:2px solid #8becb7;outline-offset:-3px}
#tactical-timeline-cards span,#tactical-timeline-cards meter{display:block;width:100%}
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
/* A thumb-operated field with a fixed top scoreboard and foreground/back sprites. */
#battle{padding:8px;background:#142d32;container-type:inline-size}#battle h2{margin:0}
.battle-top,.battle-options{display:flex;align-items:center;justify-content:space-between;gap:8px}
.battle-top{padding:0 2px 5px}
.battle-top #clock,.battle-options{font-size:.82rem}
.battle-hud{position:relative;z-index:2;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:5px}
.battle-hud .arena{min-width:0;padding:6px;background:#10232bef;border:1px solid #8ab0a88c;border-radius:9px}
.arena-heading h3{font-size:.85rem;line-height:1.22;overflow-wrap:anywhere}
#battle .arena-heading h3{margin:0 0 4px}
.arena meter{display:block;width:100%;height:12px}
#battle .arena-extra{font-size:.7rem;color:#e0efea;line-height:1.25;margin:3px 0 0}
.side-indicators{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:2px 4px;min-height:14px}
.pips{display:flex;gap:3px}
.pips i{width:9px;height:9px;border:1px solid #e5f5eccc;border-radius:50%;background:#142631}
.pips i[data-live=true]{background:#e2f4eb}
.pips.shields i{border-radius:2px 2px 4px 4px;border-color:#b8e0fa88}
.pips.shields i[data-live=true]{background:#a0d9f2;border-color:#edfbff}
.arena-stage{position:relative;isolation:isolate;border:1px solid #789b8b;border-radius:16px;overflow:hidden;padding:6px;
  background:radial-gradient(ellipse 43% 18% at 72% 54%,#9bc79da0 66%,#ced7a77b 68%,transparent 72%),
  radial-gradient(ellipse 46% 24% at 28% 89%,#83ad7dad 66%,#c4d28b67 68%,transparent 72%),
  linear-gradient(#364f75 0,#6691a0 44%,#7e9c76 46%,#364f42 100%)}
.field-plane{position:relative;isolation:isolate;min-height:185px}
@supports(min-height:1cqw){.field-plane{min-height:clamp(185px,60cqw,305px)}}
.fighter{position:absolute;z-index:1;display:grid;place-items:center;transform:translateX(-50%);pointer-events:none}
.fighter--enemy{bottom:40%;left:64%;width:clamp(68px,23%,125px)}
.fighter--own{bottom:4%;left:29%;width:clamp(91px,31%,160px)}
.fighter-body{position:relative;width:100%;color:var(--skin,#b9ebbd);transform-origin:50% 90%}
.fighter-body svg{width:100%;height:auto;display:block;filter:drop-shadow(0 5px 2px #18313088)}
.fighter-body .shape{display:none;fill:currentColor;stroke:#132a32;stroke-width:2.5}
.fighter[data-form=round] .round,.fighter[data-form=wing] .wing,
.fighter[data-form=horn] .horn,.fighter[data-form=tail] .tail{display:block}
.fighter-body .eye{fill:#102c39}.fighter-body .glint{fill:#ecf8ea;opacity:.65}
.fighter--enemy .fighter-body svg{transform:scaleX(-1)}
.fighter-caption{max-width:110%;padding:2px 6px;background:#132831eb;border-radius:8px;
  color:#f2fbef;font-size:.69rem;line-height:1.2;text-align:center;overflow-wrap:anywhere}
.fighter-cue{position:absolute;top:-4px;right:-5px;z-index:2;border-radius:50%;width:22px;height:22px;
  display:grid;place-items:center;background:#142931e8;color:#fff5c7;border:1px solid #fcdfa3;opacity:0;font-weight:800}
.fighter[data-cue-visible=true] .fighter-cue{opacity:1}
#battle-tap{min-height:44px;z-index:0;position:absolute;inset:0;width:100%;border:0;background:transparent;padding:0;
  touch-action:manipulation;box-shadow:none}#battle-tap:focus-visible{outline-offset:-4px}
#battle-tap span{position:absolute;left:50%;bottom:5px;transform:translateX(-50%);
  padding:3px 7px;border-radius:20px;background:#14282bea;white-space:nowrap;font-size:.7rem;pointer-events:none}
#battle[data-prompt=true] #battle-tap{pointer-events:none}
#wait-once[data-queued=true]{outline:2px solid #f6df9a}
#battle #prompt:empty{display:none}
#actions{display:grid;gap:5px;margin:6px 0 0}
.action-lane{min-width:0;display:flex;justify-content:center;gap:5px}
.action-lane button{min-width:0;max-width:100%;min-height:44px;flex:0 1 10rem}
#actions button[data-action^=charge_]{border-radius:40px;border-width:2px;min-height:52px;line-height:1.18;font-size:.77rem;
  background:#172f41;display:grid;gap:3px;text-align:left;padding:6px 12px}
#actions .move-readiness{display:flex;align-items:baseline;justify-content:space-between;gap:4px;font-size:.67rem;color:#d6e9ef}
#actions .move-readiness b{font-variant-numeric:tabular-nums;white-space:nowrap}
#actions .move-gauge{display:block;height:7px;overflow:hidden;background:#0a1c2a;border-radius:8px;border:1px solid #91afbe}
#actions .move-gauge i{display:block;height:100%;width:var(--readiness,0%);background:#61d8d2;transition:width 150ms ease-out}
#actions [data-full=true] .move-gauge i{background:#f5cd78}
#actions [data-full=true]:not(:disabled){border-color:#f5cd78;box-shadow:inset 0 0 0 1px #f5cd78;background:#244758}
#actions [data-reset=true] .move-gauge i{transition:none}
#battle-tap[data-queued=true] span{background:#234c59;color:#fff2be}
.hit-spark{position:absolute;z-index:2;left:64%;bottom:60%;font-size:clamp(22px,9vw,42px);font-weight:900;
  color:#ffefb4;text-shadow:0 0 8px #ef9748;pointer-events:none;opacity:0;transform:translate(-50%,50%)}
.hit-spark[data-visible=true]{opacity:1}
#hint-steps li{display:flex;align-items:center;gap:4px}
.practice-head{display:flex;gap:8px;justify-content:space-between;align-items:center}
#practice-settings{width:min(400px,calc(100% - 24px));max-height:82dvh;overflow:auto;color:inherit;background:#20363a;
  border:1px solid #91bba8;border-radius:16px;padding:14px}
#practice-settings::backdrop{background:#081713c9}
#practice-settings label{padding:5px 0}
#practice-settings input{margin-right:6px}
.hud-tempo{display:flex;gap:4px;align-items:center;margin:4px 0;height:10px}
.hud-tempo i{width:17px;height:7px;border-radius:2px;background:#203741;border:1px solid #7899ad}
.hud-tempo[data-active=true] i[data-on=true]{background:#79eddd;border-color:#a2f6e9}
#tempo-enemy[data-active=true] i[data-on=true]{background:#ffad71;border-color:#ffcfad}
.hud-tempo[data-cast=true] i[data-on=true]{border-radius:5px 1px;background:#fff2bd}
.hud-tempo[data-cast=true]{filter:drop-shadow(0 0 4px #ffd087)}
.hit-spark[data-target=own]{left:30%;bottom:25%;color:#ffbe98}
.hit-spark[data-outcome=shield]{color:#8de9ff}
@media(prefers-reduced-motion:reduce){#actions .move-gauge i{transition:none}}
#actions button[data-action^=charge_]:disabled{opacity:1;color:#bfced6;border-color:#87a0ac}
#field-switch{position:absolute;right:4px;bottom:7px;z-index:3;display:grid;gap:4px;max-width:29%;justify-items:stretch}
#field-switch button{display:grid;justify-items:center;align-content:center;gap:2px;width:100%;min-width:52px;min-height:52px;
  padding:3px 4px;border-radius:12px;background:#172e3fec;border:1px solid #a6bfd0;color:#eef7ff;font-size:.67rem;line-height:1.08;overflow-wrap:anywhere}
#field-switch button:disabled{opacity:1;background:#1a3141e8;color:#ccdde6;border-color:#668593}
#field-switch button[data-available=true]{border-color:#8de5d4}
#field-switch button[data-queued=true]{outline:2px solid #f5d882}
.switch-face{display:grid;place-items:center;width:30px;height:30px;border-radius:50%;
  background:radial-gradient(closest-side,#203d50 74%,transparent 77%),
    conic-gradient(#7de6d5 var(--switch-fill,0%),#465f70 0)}
.switch-status{font-weight:bold;font-size:.84rem;color:#e5f6f2}
#field-switch .switch-hp{font-size:.63rem}
#practice-settings [hidden],#battle .battle-info [hidden],#battle [data-info][hidden],#field-switch[hidden],#field-switch [hidden]{display:none}
#actions .move-state{font-size:.68rem;color:#ffe3a5;min-height:.75rem}
#fast-mode{font-size:.75rem;color:#c5e8df}
#actions .action-lane[data-lane=shield] button{background:#365a6f}
.battle-options{flex-wrap:wrap;justify-content:flex-start;margin-top:7px}.battle-options button{min-height:44px}
#autotap-wrap{margin-right:auto}.battle-info{margin:3px 0}.battle-info summary{min-height:44px;display:flex;align-items:center;cursor:pointer}
.battle-info label{display:flex;min-height:44px;align-items:center;gap:8px}.battle-info input{width:18px;height:18px}
#battle-hint{color:inherit;background:#20363a;border:1px solid #91bba8;border-radius:18px;
  width:min(400px,calc(100% - 24px));max-height:80dvh;padding:14px;overflow:auto}
#battle-hint::backdrop{background:#081713c9}#battle-hint h3{margin-top:0}#battle-hint button{width:100%;margin-top:8px}
.hint-state{font-size:.77rem;color:#c6e8dc;font-weight:700;margin:0 0 5px}
.hint-card{display:grid;grid-template-columns:35px minmax(0,1fr);gap:8px;align-items:center;
  border:1px solid #8fb8ac;border-radius:12px;background:#182c37;padding:9px}
.hint-icon{width:33px;height:33px;display:grid;place-items:center;border-radius:50%;color:#102b30;background:#c2ead7;font-weight:bold}
#hint-choice{font-size:1.02rem;font-weight:700;color:#e0f6eb}
#battle .hint-steps{display:flex;flex-wrap:wrap;gap:4px;list-style:none;padding:0;margin:7px 0}
.hint-steps li{border-radius:8px;background:#28484e;padding:5px 7px;font-size:.78rem;margin:0}
.hint-steps .hint-step-index{font-weight:700;color:#cce8ab;margin-right:4px}
#hint-reason{font-size:.85rem;line-height:1.42}
#battle-hint .hint-limits{font-size:.75rem;color:#cce4e0;line-height:1.35}
.scenario-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px;margin:8px 0}
.scenario-card{padding:9px;background:#142d37;border:1px solid #82b3ad;border-radius:12px}
.scenario-card h3{margin:0}.scenario-card ol{padding-left:1.45em}
.scenario-card li{margin-bottom:.3rem}.scenario-metrics{color:#c3f1df;font-weight:700}
#scenario-output p{font-size:.92rem}#scenario-review{margin-top:7px}
.scenario-option{display:grid;gap:5px;padding:8px;margin:6px 0;background:#193740;border:1px solid #729a9a;border-radius:8px;overflow-wrap:anywhere}
.scenario-option[data-picked=true]{border:2px solid #baf4c9;padding:7px}
.scenario-option h4,.scenario-option p{margin:0}
.scenario-option-axis{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:3px 8px;font-variant-numeric:tabular-nums}
.scenario-option-axis meter{grid-column:1/-1;width:100%;height:11px}
.scenario-option .option-outcome{font-weight:bold;color:#ffe6a0}
</style></head><body><main>
<nav><a href="/app/party">← パーティ作成</a></nav>
<header class="practice-head"><h1 id="practice-title">練習対戦</h1><button type="button" id="settings-open" aria-haspopup="dialog">⚙ 設定</button></header>
<dialog id="practice-settings" aria-labelledby="settings-title">
<h2 id="settings-title">対戦設定</h2>
<label for="practice-language">表示言語 / Language</label>
<select id="practice-language"><option value="ja">日本語</option><option value="en">English</option></select>
<label><input type="checkbox" id="battle-sound" checked>自分の技の音</label>
<label><input type="checkbox" id="enemy-sound">相手の技の音</label>
<fieldset class="battle-info"><legend>表示する情報</legend>
<label><input type="checkbox" data-show="hp" autocomplete="off">HPの数値</label>
<label><input type="checkbox" data-show="energy" autocomplete="off">スペシャル技のゲージ数値</label>
<label><input type="checkbox" data-show="counts" autocomplete="off">技1の回数・あと何回</label>
<label><input type="checkbox" data-show="lastmove" autocomplete="off">相手が最後に使った技</label>
</fieldset>
<button id="settings-close" type="button">閉じる</button></dialog>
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
<!--TACTICAL_GENERATED_START-->
<!--TACTICAL_CANDIDATE_START-->
</div>
<!--TACTICAL_TRIAL_START-->
</section>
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
<div class="battle-hud">
<div class="arena own">
<div class="arena-heading"><h3 id="active-own"></h3></div>
<meter id="own-hp" min="0" max="100" aria-label="自分のHP"></meter>
<div class="side-indicators"><span id="own-remaining" class="pips" role="img"></span>
<span id="own-shields" class="pips shields" role="img"></span></div>
<div id="tempo-own" class="hud-tempo" role="img" hidden></div>
<p id="own-hp-number" class="arena-extra" data-info="hp" hidden></p>
<p id="own-count" class="arena-extra" data-info="counts" hidden></p></div>
<div class="arena enemy">
<div class="arena-heading"><h3 id="active-enemy"></h3></div>
<meter id="enemy-hp" min="0" max="100" aria-label="相手の推定HP"></meter>
<div class="side-indicators"><span id="enemy-remaining" class="pips" role="img"></span>
<span id="enemy-shields" class="pips shields" role="img"></span></div>
<div id="tempo-enemy" class="hud-tempo" role="img" hidden></div>
<p id="enemy-hp-number" class="arena-extra" data-info="hp" hidden></p>
<p id="last-move" class="arena-extra" data-info="lastmove" hidden></p>
<p id="enemy-count" class="arena-extra" data-info="counts" hidden></p></div>
</div>
<div class="field-plane">
<button id="battle-tap" type="button" aria-label="対戦フィールドをタップして通常技"><span id="tap-caption">タップで技1</span></button><span id="hit-spark" class="hit-spark" aria-hidden="true">✴</span><span id="hit-own" class="hit-spark" data-target="own" aria-hidden="true">✴</span>
<div class="fighter fighter--enemy" id="fighter-enemy" data-form="round" aria-hidden="true">
<div class="fighter-body">
<svg viewBox="0 0 120 93" focusable="false">
<ellipse cx="59" cy="82" rx="39" ry="7" fill="#253c45" opacity=".5"/>
<path class="shape round" d="M19 67Q13 53 24 48L31 32Q38 20 51 28Q61 17 75 25Q91 23 92 42Q103 50 96 66Q102 78 86 79H36Q12 78 19 67Z"/>
<path class="shape wing" d="M16 70L9 23Q27 37 43 49Q43 31 58 24Q74 19 85 36L103 27L98 44L109 55L84 52Q93 64 87 76L48 80Z"/>
<path class="shape horn" d="M26 77L31 61L24 50L27 19L48 33Q65 22 79 30L97 13L93 46Q105 56 94 69L99 76L81 79L70 71L53 78Z"/>
<path class="shape tail" d="M11 71Q40 74 47 54Q39 37 58 26Q77 18 93 33L105 34L100 49L88 53Q99 72 82 79Q55 87 26 79Z"/>
<path class="glint" d="M47 58Q65 63 85 58Q77 70 59 67Z"/><ellipse class="eye" cx="75" cy="40" rx="3.5" ry="4.5"/><circle class="glint" cx="76" cy="38" r="1.25"/>
</svg></div><span class="fighter-cue"></span><span class="fighter-caption" id="fighter-enemy-name"></span></div>
<div class="fighter fighter--own" id="fighter-own" data-form="round" aria-hidden="true">
<div class="fighter-body">
<svg viewBox="0 0 120 93" focusable="false">
<ellipse cx="59" cy="82" rx="39" ry="7" fill="#253c45" opacity=".5"/>
<path class="shape round" d="M19 67Q13 53 24 48L31 32Q38 20 51 28Q61 17 75 25Q91 23 92 42Q103 50 96 66Q102 78 86 79H36Q12 78 19 67Z"/>
<path class="shape wing" d="M16 70L9 23Q27 37 43 49Q43 31 58 24Q74 19 85 36L103 27L98 44L109 55L84 52Q93 64 87 76L48 80Z"/>
<path class="shape horn" d="M26 77L31 61L24 50L27 19L48 33Q65 22 79 30L97 13L93 46Q105 56 94 69L99 76L81 79L70 71L53 78Z"/>
<path class="shape tail" d="M11 71Q40 74 47 54Q39 37 58 26Q77 18 93 33L105 34L100 49L88 53Q99 72 82 79Q55 87 26 79Z"/>
<path class="glint" d="M47 58Q65 63 85 58Q77 70 59 67Z"/><ellipse class="eye" cx="75" cy="40" rx="3.5" ry="4.5"/><circle class="glint" cx="76" cy="38" r="1.25"/>
</svg></div><span class="fighter-cue"></span><span class="fighter-caption" id="fighter-own-name"></span></div>
<div id="field-switch" class="action-lane" data-lane="switch" role="group" aria-label="交代" hidden></div>
</div></div>
<p id="prompt" role="timer" aria-label="対戦中の選択猶予"></p>
<div id="actions" aria-label="対戦操作" role="group">
<div class="action-lane" data-lane="charge" role="group" aria-label="ゲージ技" hidden></div>
<div class="action-lane" data-lane="shield" role="group" aria-label="シールド" hidden></div>
</div>
<div class="battle-options">
<label id="autotap-wrap"><input type="checkbox" id="autotap" autocomplete="off">技1を自動で打つ</label>
<span id="fast-mode">技1：手動</span>
<button id="wait-once" type="button" class="ghost">1ターン待つ</button>
<button id="audio-resume" type="button" class="ghost" hidden>音を再開</button>
<button id="hint-open" type="button" aria-haspopup="dialog">技のカウント</button>
</div>
<details class="subbox"><summary>控え・公開された相手</summary>
<div class="grid"><div><h3 id="own-heading"></h3><ul id="own-team"></ul></div>
<div><h3 id="enemy-heading"></h3><ul id="enemy-team"></ul></div></div></details>
<dialog id="battle-hint" aria-labelledby="hint-title">
<p class="hint-state">Ⅱ　対戦を一時停止中</p>
<h3 id="hint-title">この場面の技カウント</h3>
<div class="hint-card"><span id="hint-icon" class="hint-icon" aria-hidden="true"></span><p id="hint-choice"></p></div>
<ol id="hint-steps" class="hint-steps" aria-label="行動と確認の順序"></ol>
<p id="hint-reason"></p>
<p class="hint-limits">今のゲージからの目安です。相手の行動は予測せず、最善手や勝敗は計算していません。</p>
<button id="hint-close" type="button" autofocus>閉じて対戦を再開</button>
</dialog>
</section>
<p id="tactical-source" role="note" hidden></p>
<section id="end" hidden><h2>対戦結果</h2><p id="result" role="status"></p><p id="result-clock"></p>
<section id="farm-observed-card" class="subbox" hidden aria-labelledby="farm-observed-title">
<h3 id="farm-observed-title"></h3>
<p id="farm-observed-note"></p>
<ul id="farm-observed-values"></ul>
</section>
<div id="review-wrap" hidden>
  <button id="review">勝ち方・もっと楽に勝つ手を調べる</button>
  <div id="review-output" aria-live="polite"></div>
  <button id="scenario-review" type="button">相手の方針別に比較する</button>
  <p id="scenario-consent">対戦後の仮想比較です。実際の相手の編成も計算に使いますが、未公開の控えや技は表示しません。</p>
  <div id="scenario-output" aria-live="polite"></div>
</div>
<button id="tactical-answer-open" type="button" hidden aria-controls="tactical-answer" aria-expanded="false">戦術名とポイントを見る</button>
<p id="tactical-answer" hidden aria-live="polite"></p>
<div id="tactical-fork-controls" hidden>
<button id="tactical-load-points" type="button">再挑戦できる局面を見る</button>
<label id="tactical-point-label" for="tactical-point" hidden>再挑戦する局面</label>
<select id="tactical-point" aria-describedby="tactical-point-preview" hidden></select>
<div id="tactical-timeline" hidden role="group" aria-labelledby="tactical-timeline-label">
<p id="tactical-timeline-label"></p>
<div id="tactical-timeline-cards"></div>
</div>
<div id="tactical-point-preview" hidden aria-live="polite">
<p id="tactical-point-summary"></p>
<dl>
 <div><dt id="point-hp-label">HP</dt><dd><span id="point-hp"></span><meter id="point-hp-bar" min="0" max="1" value="0" aria-labelledby="point-hp-label"></meter></dd></div>
 <div><dt id="point-energy-label">ゲージ</dt><dd><span id="point-energy"></span><meter id="point-energy-bar" min="0" max="100" value="0" aria-labelledby="point-energy-label"></meter></dd></div>
 <div><dt id="point-shields-label">残りシールド</dt><dd id="point-shields"></dd></div>
 <div><dt id="point-clock-label">交代時計</dt><dd id="point-clock"></dd></div>
</dl></div>
<button id="tactical-fork" type="button" hidden>この局面から別の手を試す</button>
</div>
<div class="helper-row"><button id="rematch" hidden>同じ相手でもう一度（3体を選び直す）</button></div></section>
<div id="controls" hidden><button id="tactical-back" type="button" hidden>元の対戦結果に戻る</button><button id="refresh" hidden>状態を取得し直す</button><button id="close">対戦を終了</button></div>
<datalist id="species-list"></datalist>
</main><script>
'use strict';
const $ = id => document.getElementById(id);
let language='ja';
let tacticalAnswer=null, tacticalAnswerOpen=false;
let forkPointsRevision=null, forkOrigin=null, forkPoints=new Map();
try{if(localStorage.getItem('battle-ui-language')==='en') language='en';}catch{}
const t=(ja,en)=>language==='en'?en:ja;

const route = 'team-battle/';
let key='', catalog={}, moves={}, speciesAliases={}, current=null, loaded=false, busy=false, stale=false;
const picks = [];
let selectionDeadline=0, selectionTimer=null, selectionSeconds=90;
const TURN_MS=500, SHIELD_PROMPT_MS=5000, REPLACE_PROMPT_MS=8000;
// The native and disguise 3v3 engines both use 45000 ms and accept a swap from <= one turn.
const SWITCH_MS=45000;
$('autotap').checked=false;
let battleTimer=null, promptUntil=0, promptTimer=null, promptKind='', nextTickAt=0, queuedInput=null, pausedAt=null;
const actionButtons=new Map();
const visibleActions=['charge_0','charge_1','charge_2','shield_yes','shield_no','switch_0','switch_1','switch_2'];
for(const action of visibleActions){
  const button=document.createElement('button');
  button.type='button';
  button.dataset.action=action;
  button.hidden=true;
  if(action.startsWith('charge_')){
    const title=document.createElement('strong'),readiness=document.createElement('span');
    const energy=document.createElement('b'),remaining=document.createElement('span');
    const gauge=document.createElement('span'),state=document.createElement('span');
    state.className='move-state';
    title.className='move-title';readiness.className='move-readiness';
    energy.dataset.info='energy';energy.hidden=true;
    remaining.dataset.info='counts';remaining.hidden=true;
    energy.className='move-energy';remaining.className='move-remaining';
    gauge.className='move-gauge';gauge.setAttribute('aria-hidden','true');
    gauge.append(document.createElement('i'));readiness.append(energy,remaining);
    button.append(title,gauge,state,readiness);
  }else if(action.startsWith('switch_')){
    const face=document.createElement('span'), status=document.createElement('span');
    const title=document.createElement('strong'), hp=document.createElement('span');
    face.className='switch-face';face.setAttribute('aria-hidden','true');
    status.className='switch-status';title.className='switch-name';
    hp.className='switch-hp';hp.dataset.info='hp';hp.hidden=true;
    face.append(status);button.append(face,title,hp);
  }
  button.addEventListener('click',()=>chooseBattleAction(action));
  document.querySelector('.action-lane[data-lane="'+action.split('_')[0]+'"]').append(button);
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
function name(id){return (language==='ja'&&catalog[id]?.name_ja) || catalog[id]?.name || id;}
function move(id){return (language==='ja'&&moves[id]?.name_ja) || moves[id]?.name || id;}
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
  const generate=$('tactical-generated');
  if(generate){
    generate.hidden=!quick||mirror;
    generate.disabled=$('quick-start').disabled;
    generate.textContent=t('指定した編成でシールド練習を作る（試験）','Generate shield practice from these teams (trial)');
  }
  const generateMeta=$('tactical-meta-generated');
  if(generateMeta){
    generateMeta.hidden=!quick;
    generateMeta.disabled=busy||!validateCustomRoster(quickOwnSlots,{requireAll:true}).ok;
    generateMeta.textContent=t('相手を同梱メタから選んでシールド練習（試験）','Generate shield practice with a bundled meta opponent (trial)');
  }
  const banked=$('tactical-meta-banked');
  if(banked){
    banked.hidden=generateMeta.hidden;
    banked.disabled=generateMeta.disabled;
    banked.textContent=t('同梱メタでゲージを残す交代を練習（試験）','Practice saving a charged attack with a bundled meta opponent (trial)');
  }
  const candidateShield=$('tactical-candidate-shield');
  const candidateBanked=$('tactical-candidate-banked');
  if(candidateShield&&candidateBanked){
    for(const button of [candidateShield,candidateBanked]){
      button.hidden=!quick;
      button.disabled=!generateMeta||generateMeta.disabled;
    }
    candidateShield.textContent=t('12/3通常GLの試験データで盾を練習','Practice shielding with Dec 3 standard GL trial data');
    candidateBanked.textContent=t('12/3通常GLの試験データでゲージ温存交代','Practice saving a charge with Dec 3 standard GL trial data');
  }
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
// Animation is driven only by a new public observation, never by tap or rerender.
let lastVisual=null;
const fighterEffects=new Map();
const fighterShapes=['round','wing','horn','tail'];
function shownShape(species){
  let hash=0;
  for(const letter of species||'') hash=(Math.imul(hash,31)+letter.codePointAt(0))>>>0;
  return {shape:fighterShapes[(hash>>>2)%fighterShapes.length],hue:hash%360};
}
function fighterIdentity(side,species){
  const fighter=$('fighter-'+side);
  if(fighter.dataset.species===species) return;
  fighter.dataset.species=species;
  const look=shownShape(species);
  fighter.dataset.form=look.shape;
  fighter.style.setProperty('--skin','hsl('+look.hue+' 57% 71%)');
  $('fighter-'+side+'-name').textContent=name(species);
}
function drawPips(id,number,slots,label){
  const n=Math.max(0,Math.min(slots,number));
  const box=$(id), marker=n+'/'+slots;
  if(box.dataset.count===marker) return;
  box.dataset.count=marker;
  box.setAttribute('aria-label',label+' '+n+' / '+slots);
  box.replaceChildren(...Array.from({length:slots},(_,i)=>{
    const dot=document.createElement('i');
    dot.dataset.live=String(i<n);
    return dot;
  }));
}
function cancelFighterEffect(side){
  const effect=fighterEffects.get(side);
  if(effect){effect.animation?.cancel();clearTimeout(effect.timer);fighterEffects.delete(side);}
  $('fighter-'+side).dataset.cueVisible='false';
}
function showFighterEffect(side,kind,rev){
  cancelFighterEffect(side);
  const node=$('fighter-'+side), body=node.querySelector('.fighter-body');
  node.dataset.motionKind=kind;
  node.dataset.motionRevision=String(rev);
  node.querySelector('.fighter-cue').textContent={enter:'↻',charge:'◆',fast:'✦',hit:'!'}[kind];
  node.dataset.cueVisible='true';
  const own=side==='own', reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const at=(factor)=>'translate('+(own?factor:-factor)+'px,'+(own?-factor/2:factor/2)+'px)';
  let frames;
  if(kind==='enter') frames=[{opacity:0,transform:'scale(.6)'},{opacity:1,transform:'scale(1.03)',offset:.65},{opacity:1,transform:'none'}];
  else if(kind==='hit') frames=[{transform:'none'},{transform:at(-8),opacity:.66,offset:.3},{transform:'none',opacity:1}];
  else frames=[{transform:'none'},{transform:at(kind==='charge'?22:12),offset:.42},{transform:'none'}];
  const duration=kind==='charge'||kind==='enter'?265:190;
  const animation=!reduced&&typeof body.animate==='function'
    ?body.animate(frames,{duration,easing:'ease-out'}):null;
  const timer=setTimeout(()=>{node.dataset.cueVisible='false';fighterEffects.delete(side);},duration);
  fighterEffects.set(side,{animation,timer});
}
let battleAudio=null, pendingResume=null;
const impacts=new Map(), pendingSounds=new Map();
const audioEnabled=()=>$('battle-sound').checked||$('enemy-sound').checked;
const soundEnabled=who=>$(who==='self'?'battle-sound':'enemy-sound').checked;
function showAudioState(){
  const button=$('audio-resume');
  button.hidden=!audioEnabled()||!(window.AudioContext||window.webkitAudioContext)||
    !battleAudio||battleAudio.state==='running';
  button.textContent=t('音を再開','Resume sound');
}
function playRecentSounds(){
  if(battleAudio?.state!=='running') return;
  for(const [who,hit] of pendingSounds){
    pendingSounds.delete(who);
    if(document.hidden||pausedAt!==null||current?.status!=='battle'||
       current.battle_id!==hit.battle||performance.now()-hit.at>240||!soundEnabled(who)) continue;
    emitAttackSound(who,hit.turns,hit.charged);
  }
}
function audioStateChanged(){
  showAudioState();playRecentSounds();
}
function unlockBattleAudio({create=true,retry=false}={}){
  const Audio=window.AudioContext||window.webkitAudioContext;
  if(!audioEnabled()||!Audio||document.hidden) return;
  try{
    if(!battleAudio||battleAudio.state==='closed'){
      if(!create) return;
      battleAudio=new Audio();pendingResume=null;
      battleAudio.addEventListener('statechange',audioStateChanged);
    }
    const context=battleAudio;
    if(context.state==='running'){audioStateChanged();return;}
    showAudioState();
    if(pendingResume?.context===context&&!retry) return;
    const attempt={context};
    pendingResume=attempt;
    context.resume().catch(()=>{}).finally(()=>{
      if(pendingResume===attempt) pendingResume=null;
      if(context===battleAudio) audioStateChanged();
    });
  }catch{pendingResume=null;showAudioState();} // Audio never blocks battle.
}
function playAttack(who, turns, charged){
  if(!soundEnabled(who)||document.hidden||pausedAt!==null) return;
  if(battleAudio?.state==='running'){emitAttackSound(who,turns,charged);return;}
  // Preserve only a very recent hit during an in-flight resume, never replay a silent backlog.
  if(pendingResume?.context===battleAudio&&battleAudio)
    pendingSounds.set(who,{turns,charged,at:performance.now(),battle:current?.battle_id});
  showAudioState();
}
function emitAttackSound(who, turns, charged){
  const own=who==='self';
  try{
    const now=battleAudio.currentTime;
    const tone=battleAudio.createOscillator(), volume=battleAudio.createGain();
    tone.type=charged?'sine':'triangle';
    const length=charged?.20:.07+Math.max(1,turns)*.014;
    const pitch=(own?470:250)-(turns-1)*19;
    tone.frequency.setValueAtTime(charged?pitch*1.28:pitch,now);
    tone.frequency.exponentialRampToValueAtTime(pitch*.43,now+length*.8);
    volume.gain.setValueAtTime(.001,now);
    volume.gain.linearRampToValueAtTime(own?.1:.065,now+.008);
    volume.gain.exponentialRampToValueAtTime(.001,now+length);
    tone.connect(volume);volume.connect(battleAudio.destination);
    tone.onended=()=>{tone.disconnect();volume.disconnect();};
    tone.start(now);tone.stop(now+length+.012);
  }catch{}
}
function clearImpact(id){
  const effect=impacts.get(id);
  if(effect){clearTimeout(effect.timer);effect.animation?.cancel();impacts.delete(id);}
  $(id).dataset.visible='false';
}
function clearFastImpact(){clearImpact('hit-spark');clearImpact('hit-own');pendingSounds.clear();}
function drawAttackImpact(event,revision){
  const id=event.actor==='self'?'hit-spark':'hit-own', spark=$(id);
  clearImpact(id);
  const charged=event.kind!=='fast';
  spark.dataset.visible='true';spark.dataset.revision=String(revision);
  spark.dataset.outcome=event.shielded?'shield':'hit';
  spark.textContent=event.shielded?'⬟':charged?'✷':'✴';
  const duration=charged?330:200;
  const animation=!matchMedia('(prefers-reduced-motion: reduce)').matches&&spark.animate
    ?spark.animate([{opacity:1,transform:'translate(-50%,50%) scale(.72)'},
      {opacity:0,transform:'translate(-50%,50%) scale(1.45)'}],{duration,easing:'ease-out'}):null;
  impacts.set(id,{animation,timer:setTimeout(()=>clearImpact(id),duration)});
  const ms=moves[event.move_id]?.cooldown;
  const turns=Number.isInteger(ms/500)&&ms>=500&&ms<=2500?ms/500:1;
  playAttack(event.actor,turns,charged);
}
function drawTempo(view){
  for(const [side,who] of [['own','self'],['enemy','opponent']]){
    const node=$('tempo-'+side), pending=(view.fast_timing||[]).find(e=>e.actor===who);
    const latest=[...view.recent_events].reverse().find(e=>e.actor===who&&
      ['fast','charged','charge','charge_announced','switch','forced_switch'].includes(e.kind));
    const charged=latest&&['charged','charge','charge_announced'].includes(latest.kind)&&
      view.turn-latest.turn<=1;
    const ms=moves[latest?.move_id]?.cooldown;
    const count=pending?.turns??(charged?5:latest?.kind==='fast'&&Number.isInteger(ms/500)&&ms>=500&&ms<=2500?ms/500:0);
    const lit=pending?Math.max(1,count-pending.left)
      :latest&&(['fast','charged','charge','charge_announced'].includes(latest.kind))&&view.turn-latest.turn<=1?count:0;
    const key=[count,lit,Boolean(charged),language].join('/');
    if(node.dataset.key===key) continue;
    node.dataset.key=key;node.hidden=!count;node.dataset.active=String(lit>0);
    node.dataset.cast=String(Boolean(charged&&!pending));
    node.setAttribute('aria-label',pending?t('通常技の動作中','Fast attack in progress')
      :charged?t('スペシャル技','Charged attack'):t('通常技のテンポ','Fast attack tempo'));
    node.replaceChildren(...Array.from({length:count},(_,i)=>{
      const pip=document.createElement('i');pip.dataset.on=String(i<lit);return pip;
    }));
  }
}
function resetVisual(){
  clearFastImpact();
  if(lastVisual===null) return;
  for(const side of ['own','enemy']){
    cancelFighterEffect(side);
    const actor=$('fighter-'+side);
    delete actor.dataset.motionKind;delete actor.dataset.motionRevision;
  }
  lastVisual=null;
}
function updateFighters(view,active,seen){
  const snapshot={
    battle:current.battle_id,revision:current.revision,turn:view.turn,
    ownKey:active.combatant_id||active.species,
    enemyKey:view.opponent.active_species,ownHp:active.hp,enemyHp:seen?.hp_bucket_5pct,
    maxSeq:view.recent_events.reduce((max,e)=>Number.isInteger(e.seq)?Math.max(max,e.seq):max,-1)
  };
  const previous=lastVisual;
  fighterIdentity('own',active.species);
  fighterIdentity('enemy',view.opponent.active_species);
  if(previous?.battle===snapshot.battle&&previous.revision===snapshot.revision) return;
  lastVisual=snapshot;
  if(document.hidden||pausedAt!==null) return;
  if(!previous||previous.battle!==snapshot.battle||snapshot.turn<previous.turn){
    showFighterEffect('own','enter',snapshot.revision);
    showFighterEffect('enemy','enter',snapshot.revision);
    return;
  }
  const fresh=view.recent_events.filter(e=>Number.isInteger(e.seq)&&e.seq>previous.maxSeq);
  for(const who of ['self','opponent']){
    const impact=[...fresh].reverse().find(e=>e.actor===who&&['fast','charged','charge'].includes(e.kind));
    if(impact) drawAttackImpact(impact,snapshot.revision);
  }
  for(const [side,who,key,hp] of [['own','self','ownKey','ownHp'],['enemy','opponent','enemyKey','enemyHp']]){
    const attacks=fresh.filter(e=>e.actor===who);
    const kind=snapshot[key]!==previous[key]?'enter':attacks.some(e=>['charged','charge','charge_announced'].includes(e.kind))?'charge'
      :attacks.some(e=>e.kind==='fast')?'fast':Number.isFinite(snapshot[hp])&&snapshot[hp]<previous[hp]?'hit':'';
    if(kind) showFighterEffect(side,kind,snapshot.revision);
  }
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
  $('battle-tap').dataset.queued=String(action==='fast');
  if(action==='fast') $('tap-caption').textContent=t('技1を入力済み','Fast attack queued');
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
  area.textContent=promptKind?t('残り ','Time left ')+Math.max(0,Math.ceil((promptUntil-(pausedAt??performance.now()))/1000))+t(' 秒',' s'):'';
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
  if(document.hidden){clearFastImpact();pendingResume=null;}
  else unlockBattleAudio({create:false});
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
function chargeReadiness(active,charged){
  const gain=moves[active.fast_move]?.energyGain;
  const cost=charged.energy_cost, energy=active.energy_points;
  const missing=Math.max(0,cost-energy);
  const hits=missing===0?0:Number.isFinite(gain)&&gain>0?Math.ceil(missing/gain):null;
  return {cost,energy,hits,percent:cost>0?Math.min(100,100*energy/cost):0};
}
function updateHint(view,active){
  const legal=view.legal_actions, kind=localPrompt(view);
  let choice, reason, sequence, icon;
  if(kind==='shield'){
    icon='⬟';choice=t('シールドを選ぶ場面','Shield decision');
    sequence=[t('自分のHP ','Your HP ')+active.hp+' / '+active.max_hp,t('残りシールド ','Shields left ')+view.own.shields];
    reason=t('相手の技のダメージはこの画面では計算していません。','This view does not calculate the incoming damage.');
  }else if(kind==='replace'){
    icon='↻';choice=t('残った味方から選ぶ','Pick a teammate');
    sequence=view.own.team.filter((_,i)=>legal.includes('switch_'+i))
      .map(row=>name(row.species)+' · HP '+row.hp+' / '+row.max_hp);
    reason=t('いま交代できる味方です。','Available teammates.');
  }else{
    icon='✦';choice=move(active.fast_move)+t(' → スペシャル技',' → Charged attack');
    sequence=active.charged_moves.map((row,i)=>{
      const {hits,energy,cost}=chargeReadiness(active,row);
      const lead=hits===null?t('回数不明','Unknown count'):hits>0?t('技1 × ','Fast attacks × ')+hits
        :legal.includes('charge_'+i)?t('今押せる','Ready'):t('次に動けるとき','When free to act');
      return lead+' → '+move(row.move_id)+'（'+energy+' / '+cost+'）';
    });
    reason=t('必要な技1の命中回数を技ごとに表示します。相手が交代・攻撃したら、打つか温存するかを見直してください。','Fast attacks needed for each charged attack. Recheck when the opponent attacks or switches.');
  }
  $('hint-choice').textContent=choice;$('hint-reason').textContent=reason;
  $('hint-icon').textContent=icon;
  $('hint-steps').replaceChildren(...sequence.map(label=>{
    const item=document.createElement('li');item.textContent=label;return item;
  }));
}
// Use the user's actual activation before the asynchronous game request returns.
document.addEventListener('click',event=>{
  if(event.isTrusted&&event.target.closest('button,input,select')&&
     (current?.status==='battle'||event.target.closest('#start,#quick-start,#tactical-generated,#tactical-meta-generated,#tactical-meta-banked,#tactical-candidate-shield,#tactical-candidate-banked,#tactical-trial-start,#tactical-fast-finish,#tactical-shield-choice,#tactical-switch-catch,#tactical-banked-charge,#tactical-switch-window,#tactical-faint-replacement,#tactical-comeback,#tactical-hold-lead,#tactical-charge-timing,#tactical-random,#tactical-fork,#select-three,#rematch,#demo-reset,#demo-shield')))
    unlockBattleAudio({retry:true});
},true);
$('battle-tap').addEventListener('click',()=>{if(!$('autotap').checked) chooseBattleAction('fast');});
for(const id of ['battle-sound','enemy-sound']) $(id).addEventListener('change',()=>{
  if(!soundEnabled(id==='battle-sound'?'self':'opponent')) pendingSounds.delete(id==='battle-sound'?'self':'opponent');
  unlockBattleAudio();showAudioState();
});
$('wait-once').addEventListener('click',()=>chooseBattleAction('wait'));
$('autotap').addEventListener('change',()=>{if($('autotap').checked) unlockBattleAudio();if(current?.status==='battle') renderBattle(current.observation);});
$('hint-open').addEventListener('click',()=>{
  if(current?.status!=='battle'||current?.masked_tactical||stale||pausedAt!==null||document.hidden) return;
  pausedAt=performance.now();
  stopBattleClock();
  cancelFighterEffect('own'); cancelFighterEffect('enemy'); clearFastImpact();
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
const translation={"画面・操作の確認用 v6": "Battle controls demo v6", "合成データで動くデモです。本番・対戦計算・保存には接続しません。": "Uses mock data only. No live engine or saved data.", "最初から": "Restart demo", "シールド場面を試す": "Try a shield decision", "練習対戦": "Practice Battle", "⚙ 設定": "⚙ Settings", "対戦設定": "Battle Settings", "表示言語 / Language": "Language / 表示言語", "自分の技の音": "Your attack sounds", "相手の技の音": "Opponent attack sounds", "表示する情報": "Training overlays", "HPの数値": "HP numbers", "スペシャル技のゲージ数値": "Charged attack energy", "技1の回数・あと何回": "Fast attack counts and attacks to go", "相手が最後に使った技": "Last opponent attack", "閉じる": "Close", "技1を自動で打つ": "Auto fast attacks", "技1：手動": "Fast attacks: manual", "1ターン待つ": "Wait one turn", "技のカウント": "Move counts", "控え・公開された相手": "Bench and revealed opponents", "Ⅱ　対戦を一時停止中": "Ⅱ Battle paused", "この場面の技カウント": "Move counts for this position", "閉じて対戦を再開": "Close and resume", "今のゲージからの目安です。相手の行動は予測せず、最善手や勝敗は計算していません。": "Based on current energy. No opponent prediction or best-move calculation.", "← パーティ作成": "← Party Builder", "ログイン": "Log in", "接続キー": "Access key", "接続": "Connect", "対戦パーティの準備": "Prepare your team", "形式": "Format", "6体見せ合いから3体選出": "Bring six, pick three", "3体ですぐ対戦": "Quick 3v3", "自分の編成方法": "Your team source", "保存パーティを使う": "Use a saved party", "自由編成（6体・保存不要）": "Build an unsaved team of six", "自分": "You", "選択中の保存パーティをコピー": "Copy selected saved party", "CPUの編成モード": "Opponent lineup", "手動": "Manual", "ランダム": "Random", "苦手な相手": "Counters", "環境重視": "Meta", "ミラーマッチ": "Mirror", "CPUの指定方法": "Opponent team source", "CPUの保存パーティ": "Opponent saved party", "保存した相手をコピー": "Copy saved opponent", "CPUの固定枠（0〜6体・任意）": "Pin 0–6 opponent slots (optional)", "選出タイマー（秒）": "Selection timer (seconds)", "1〜300秒。時間切れは通知のみです。": "1–300 seconds. Expiration only shows a notice.", "見せ合いを始める": "Start team preview", "1体目が先発です。スーパーリーグで、見せ合いをせずに始まります。": "The first slot leads. Great League, with no team preview.", "相手の3体": "Opponent lineup", "同じ種族と技（ミラーマッチ）": "Same species and moves (mirror)", "指定する": "Custom lineup", "3対3を始める": "Start 3v3", "3体を選ぶ": "Pick three", "チェック順が先発・2番手・3番手になります。": "Selection order determines lead, second, and third.", "CPUの6体": "Opponent roster", "対戦開始": "Start battle", "タップで技1": "Tap to fast attack", "対戦の振り返り": "Battle review", "修正後も同じ対戦": "Rematch", "状態を取得し直す": "Refresh battle state"};
const translatedNodes=[];
{
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  let node;
  while((node=walker.nextNode())){
    if(node.parentElement.closest('script,style')) continue;
    const original=node.nodeValue, english=translation[original.trim()];
    if(typeof english==='string') translatedNodes.push([node,original,original.replace(original.trim(),english)]);
  }
}
const translatedAttributes={
  'battle-tap':['aria-label','対戦フィールドをタップして通常技','Tap the battlefield to fast attack'],
  'own-hp':['aria-label','自分のHP','Your health'],
  'enemy-hp':['aria-label','相手の推定HP','Estimated opponent health'],
  'field-switch':['aria-label','交代','Switch'],
  'prompt':['aria-label','対戦中の選択猶予','Decision time remaining'],
};
function applyLanguage(){
  document.documentElement.lang=language;
  for(const [node,ja,en] of translatedNodes) node.nodeValue=t(ja,en);
  $('scenario-review').textContent=t('相手の方針別に比較する','Compare opponent styles');
  $('scenario-consent').textContent=t('対戦後の仮想比較です。実際の相手の編成も計算に使いますが、未公開の控えや技は表示しません。','Post-match simulation. Uses the actual opponent lineup without displaying unrevealed teammates or moves.');
  for(const [id,[attribute,ja,en]] of Object.entries(translatedAttributes)) $(id).setAttribute(attribute,t(ja,en));
  for(const [lane,ja,en] of [['charge','ゲージ技','Charged attacks'],['shield','シールド','Shields']]){
    document.querySelector('[data-lane="'+lane+'"]').setAttribute('aria-label',t(ja,en));
  }
}
applyLanguage();
const settings=$('practice-settings');
let settingsPaused=false;
$('settings-open').addEventListener('click',()=>{
  if(settings.open||$('battle-hint').open) return;
  if(current?.status==='battle'&&pausedAt===null){
    pausedAt=performance.now(); settingsPaused=true;
    stopBattleClock(); clearFastImpact();drawPrompt();
  }
  settings.showModal();
});
function resumeSettingsPause(){
  if(settingsPaused){settingsPaused=false;resumeBattleFromHint();}
}
function closeSettings(){settings.close();resumeSettingsPause();}
$('settings-close').addEventListener('click',closeSettings);
settings.addEventListener('cancel',event=>{event.preventDefault();closeSettings();});
settings.addEventListener('close',()=>{if(!settings.open) resumeSettingsPause();});
$('practice-language').value=language;
$('practice-language').addEventListener('change',()=>{
  language=$('practice-language').value==='en'?'en':'ja';
  try{localStorage.setItem('battle-ui-language',language);}catch{}
  applyLanguage();
  render();
});
function renderBattle(view){
  const {own, opponent}=view;
  const active=own.team[own.active_slot];
  const kind=localPrompt(view);
  const phase=kind==='shield'?t('相手のゲージ技！シールドは？','Incoming charged attack! Shield?'):kind==='replace'?t('次に出すポケモンを選ぶ','Pick your next Pokémon'):t('対戦中','Battle in progress');
  if($('phase').textContent!==phase) $('phase').textContent=phase;
  $('battle').dataset.prompt=String(Boolean(kind));
  $('clock').textContent=t('ターン ','Turn ')+view.turn+' · '+(view.elapsed_ms/1000)+t('秒','s');
  $('own-heading').textContent=t('自分 · シールド ','You · Shields ')+own.shields;
  $('enemy-heading').textContent=t('CPU · シールド ','CPU · Shields ')+opponent.shields;
  const disguiseText=d=>d==='intact'?t(' · ばけのかわ未発動',' · Disguise intact'):d==='busted'?t(' · ばけのかわ発動済',' · Disguise busted'):'';
  $('active-own').textContent=name(active.species)+disguiseText(active.disguise);
  $('active-enemy').textContent=name(opponent.active_species)+disguiseText(opponent.active_disguise);
  $('own-hp').value=active.max_hp?100*active.hp/active.max_hp:0;
  const seen=opponent.revealed.find(row=>row.species===opponent.active_species);
  $('enemy-hp').value=(seen?.hp_bucket_5pct||0)*5;
  $('own-hp-number').textContent='HP '+active.hp+' / '+active.max_hp;
  $('enemy-hp-number').textContent=seen?t('HP 約','HP ≈')+seen.hp_bucket_5pct*5+'%':'';
  drawPips('own-remaining',own.team.filter(row=>row.hp>0).length,3,'自分の残りポケモン');
  drawPips('enemy-remaining',3-opponent.revealed.filter(row=>row.fainted).length,3,'相手の残りポケモン');
  drawPips('own-shields',own.shields,2,'自分の残りシールド');
  drawPips('enemy-shields',opponent.shields,2,'相手の残りシールド');
  updateFighters(view,active,seen);
  drawTempo(view);
  $('own-count').textContent=t('直近の通常技：','Recent fast attacks: ')+view.recent_events.filter(e=>e.actor==='self'&&e.kind==='fast'&&e.species===active.species).length+t('回','');
  $('enemy-count').textContent=t('直近に見えた通常技：','Observed fast attacks: ')+view.recent_events.filter(e=>e.actor==='opponent'&&e.kind==='fast'&&e.species===opponent.active_species).length+t('回','');
  const fastQueued=queuedInput?.action==='fast'&&queuedInput.active===activeKey(view);
  $('battle-tap').dataset.queued=String(fastQueued);
  $('tap-caption').textContent=$('autotap').checked?t('自動で技1','Auto fast attacks'):fastQueued?t('技1を入力済み','Fast attack queued'):t('タップで技1','Tap to fast attack');
  showAudioState();
  $('fast-mode').textContent=$('autotap').checked?t('技1：自動','Fast attacks: auto'):t('技1：手動','Fast attacks: manual');
  $('battle-tap').disabled=stale||Boolean(kind)||$('autotap').checked;
  $('wait-once').hidden=Boolean(kind);
  $('wait-once').disabled=stale||!view.legal_actions.includes('wait');
  $('wait-once').dataset.queued=String(queuedInput?.action==='wait');
  $('hint-open').hidden=!!current?.masked_tactical;
  $('hint-open').disabled=stale||!!current?.masked_tactical;
  if(pausedAt!==null&&!current?.masked_tactical) updateHint(view,active);
  const showHp=document.querySelector('[data-show="hp"]').checked;
  const showEnergy=document.querySelector('[data-show="energy"]').checked;
  const showCounts=document.querySelector('[data-show="counts"]').checked;
  list('own-team',own.team.map((row,i)=>(i===own.active_slot?t('場：','Active: '):'')+name(row.species)+
    (showHp?' · HP '+row.hp+'/'+row.max_hp:'')+(showEnergy?t(' · ゲージ ',' · Energy ')+row.energy_points:'')+disguiseText(row.disguise)));
  list('enemy-team',opponent.revealed.map(row=>(row.species===opponent.active_species?t('場：','Active: '):'')+
    name(row.species)+(row.fainted?t(' · ひんし',' · Fainted'):showHp?t(' · HP 約',' · HP ≈')+row.hp_bucket_5pct*5+'%':'')+disguiseText(row.disguise)));
  const latest=[...view.recent_events].reverse().find(event=>event.move_id && event.actor==='opponent');
  $('last-move').textContent=latest?t('直前：','Last: ')+move(latest.move_id):'';
  const labels={shield_yes:t('シールドを使う','Use shield'),shield_no:t('使わない','No shield')};
  for(const [i,charged] of active.charged_moves.entries()){
    const action='charge_'+i, button=actionButtons.get(action);
    if(!button) continue;
    const {energy,cost,hits,percent}=chargeReadiness(active,charged);
    const full=hits===0, ready=view.legal_actions.includes(action);
    const chargeKey=current.battle_id+':'+activeKey(view)+':'+charged.move_id;
    button.dataset.reset=String(button.dataset.gaugeKey!==chargeKey);
    button.dataset.gaugeKey=chargeKey;
    button.dataset.full=String(full);
    button.style.setProperty('--readiness',percent+'%');
    const title=move(charged.move_id);
    const state=full?(ready?t('発動可','Ready'):t('充填済み','Charged')):'';
    const remaining=!full&&hits!==null?t('技1あと'+hits+'回',hits+' fast attacks to go'):'';
    button.querySelector('.move-title').textContent=title;
    button.querySelector('.move-state').textContent=state;
    button.querySelector('.move-energy').textContent=Math.min(energy,cost)+' / '+cost;
    button.querySelector('.move-remaining').textContent=remaining;
    labels[action]=[title,state,showEnergy?t('ゲージ ','Energy ')+Math.min(energy,cost)+' / '+cost:'',showCounts?remaining:''].filter(Boolean).join('、');
    button.setAttribute('aria-label',labels[action]);
  }
  for(const [i,row] of own.team.entries()){
    if(i===own.active_slot||row.hp<=0) continue;
    const action='switch_'+i, button=actionButtons.get(action);
    const legal=view.legal_actions.includes(action);
    const remaining=kind==='replace'?0:Math.max(0,own.switch_timer_ms-TURN_MS);
    const fill=100*(1-Math.min(remaining,SWITCH_MS-TURN_MS)/(SWITCH_MS-TURN_MS));
    const state=legal&&!stale&&(!kind||!busy)?'ready':remaining>0?'cooldown':'blocked';
    button.style.setProperty('--switch-fill',fill+'%');
    button.dataset.available=String(state==='ready');
    button.dataset.switchState=state;
    button.querySelector('.switch-status').textContent={ready:'↻',cooldown:'◷',blocked:'·'}[state];
    button.querySelector('.switch-name').textContent=name(row.species);
    button.querySelector('.switch-hp').textContent='HP '+row.hp+'/'+row.max_hp;
    labels[action]=t(name(row.species)+'に交代','Switch to '+name(row.species));
    button.setAttribute('aria-label',[labels[action],
      state==='cooldown'?t('交代待ち、約'+Math.ceil(remaining/1000)+'秒','Switch cooldown, about '+Math.ceil(remaining/1000)+' seconds'):state==='blocked'?t('現在は選べません','Unavailable'):'',
      showHp?'HP '+row.hp+'/'+row.max_hp:''].filter(Boolean).join('、'));
  }
  for(const [action,button] of actionButtons){
    const isPromptAction=kind==='shield'?action.startsWith('shield_'):kind==='replace'?action.startsWith('switch_'):false;
    button.hidden=!labels[action]||(kind?!isPromptAction:action.startsWith('shield_'));
    button.disabled=stale||(kind?busy||!view.legal_actions.includes(action)
      : action!=='fast'&&!view.legal_actions.includes(action));
    if(action.startsWith('shield_')&&button.textContent!==labels[action]) button.textContent=labels[action]||'';
    button.dataset.queued=String(queuedInput?.action===action);
  }
  for(const lane of document.querySelectorAll('.action-lane')){
    lane.hidden=![...lane.children].some(button=>!button.hidden);
  }
  displayOptions();
}
function tacticalPhaseLabel(phase){
  if(phase==='shield') return t('シールド判断','Shield decision');
  if(phase==='replace') return t('ひんし後の交代','Forced switch');
  return t('通常の操作','Battle action');
}
function renderTacticalPoint(show){
  const point=show?forkPoints.get($('tactical-point').value):null;
  $('tactical-point-preview').hidden=!point;
  const timeline=$('tactical-timeline');
  const cards=$('tactical-timeline-cards');
  timeline.hidden=!point;
  cards.replaceChildren();
  if(!point) return;
  $('tactical-timeline-label').textContent=t('判断の前後：自分側の状態','Nearby decisions: your side');
  const entries=Array.from(forkPoints.values());
  const index=entries.indexOf(point);
  for(const entry of entries.slice(Math.max(0,index-1),index+2)){
    const button=document.createElement('button');
    button.type='button';
    button.dataset.decision=String(entry.decision);
    button.setAttribute('aria-pressed',String(entry===point));
    const addLine=(label,value,max)=>{
      const line=document.createElement('span');
      line.textContent=label+(typeof max==='number'?' '+value+'/'+max:'');
      button.append(line);
      if(typeof max==='number'){
        const meter=document.createElement('meter');
        meter.max=max;
        meter.value=value;
        meter.setAttribute('aria-label',label);
        button.append(meter);
      }
    };
    const own=entry.own;
    addLine(t(entry.turn+'ターン目','Turn '+entry.turn)+' · #'+(entry.decision+1)+' · '+tacticalPhaseLabel(entry.phase));
    addLine(name(own.species));
    addLine('HP',own.hp,own.max_hp);
    addLine(t('ゲージ','Energy'),own.energy_points,100);
    addLine(t('盾 ','Shields ')+own.shields+' · '+t('交代 ','Switch ')+(own.switch_timer_ms/1000).toFixed(1)+t('秒',' s'));
    button.addEventListener('click',()=>{
      $('tactical-point').value=String(entry.decision);
      renderTacticalPoint(forkPointsRevision===current?.battle_id+':'+current?.revision);
      cards.querySelector('button[aria-pressed=true]')?.focus();
    });
    cards.append(button);
  }
  const own=point.own;
  $('tactical-point-summary').textContent=name(own.species)+' · '+t(point.turn+'ターン目','Turn '+point.turn)+' · '+tacticalPhaseLabel(point.phase);
  $('point-hp').textContent=own.hp+'/'+own.max_hp;
  $('point-hp-bar').max=own.max_hp;
  $('point-hp-bar').value=own.hp;
  $('point-energy-label').textContent=t('ゲージ','Energy');
  $('point-energy').textContent=own.energy_points+'/100';
  $('point-energy-bar').value=own.energy_points;
  $('point-shields-label').textContent=t('残りシールド','Shields left');
  $('point-shields').textContent=String(own.shields);
  $('point-clock-label').textContent=t('交代時計','Switch clock');
  const clock=(own.switch_timer_ms/1000).toFixed(1)+t('秒',' s');
  const state=point.phase==='replace'?t('ひんし後の交代','Forced switch'):
    own.can_switch?t('任意交代できる','Can switch'):t('この時点では交代不可','Cannot switch at this point');
  $('point-clock').textContent=clock+' · '+state;
}
function renderFarmObserved(review){
  $('farm-observed-card').hidden=!review;
  const values=$('farm-observed-values');
  values.replaceChildren();
  if(!review) return;
  $('farm-observed-title').textContent=t('今回の操作結果（固定局面）','Played result (fixed position)');
  const observed=review.status==='observed';
  $('farm-observed-note').textContent=observed?
    t('この合成練習で実際に操作した結果です。開始前の固定シミュレーションの参考値は、対象を倒した時点の比較です。',
      'This is the synthetic practice match you played. The fixed simulation shown before play compares the branches at the target knockout.'):
    t('対戦が決着していないか、終了時の記録が揃っていません。',
      'The match did not reach a KO result, or its final record is incomplete.');
  if(!observed) return;
  const action=review.first_action;
  const slot=Number(action.at(-1));
  const first=action==='fast'?t('通常技','Fast move'):action==='wait'?t('待機','Wait'):
    action.startsWith('charge_')?t('ゲージ技 '+(slot+1),'Charged move '+(slot+1)):
    t('交代（枠 '+(slot+1)+'）','Switch (slot '+(slot+1)+')');
  const own=review.own_active;
  const target=name(review.target);
  for(const copy of [
    t('最初に選んだ手：','First choice: ')+first,
    t('終了時の場：','Active at finish: ')+name(own.species)+' · HP '+own.hp+'/'+own.max_hp+
      t(' · 残ゲージ ',' · Energy left ')+own.energy_points+'/100',
    review.target_ko_turn===null?t(target+'のKOなし','No KO against '+target):
      t(target+'をKO：'+review.target_ko_turn+'ターン目',target+' KO: turn '+review.target_ko_turn),
    t('対戦全体：'+review.turns+'ターン','Whole battle: '+review.turns+' turns'),
  ]){
    const row=document.createElement('li');
    row.textContent=copy;
    values.append(row);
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
  renderFarmObserved(current?.result?.farm_review);
  $('controls').hidden=!current;
  $('refresh').hidden=!stale;
  $('refresh').disabled=busy;
  $('close').disabled=busy;
  $('close').textContent=view?t('対戦を終了','End battle'):t('パーティ選択に戻る','Back to team setup');
  $('own').disabled=busy;
  $('own-source').disabled=busy;
  $('opponent').disabled=busy;
  $('opponent-source').disabled=busy;
  $('cpu-mode').disabled=busy;
  for(const id of ['tactical-trial-start','tactical-fast-finish','tactical-shield-choice','tactical-switch-catch','tactical-banked-charge','tactical-switch-window','tactical-faint-replacement','tactical-comeback','tactical-hold-lead','tactical-charge-timing','tactical-random']){
    const trial=$(id);
    if(trial) trial.disabled=busy;
  }
  $('timer-seconds').disabled=busy;
  $('login-form').querySelector('button').disabled=busy;
  updateSetupControls();
  if(current?.status==='select_three') renderPreview(view);
  else stopSelectionTimer();
  if(current?.status==='battle') renderBattle(view);
  else{
    resetVisual();
    if(pausedAt!==null){
      pausedAt=null;
      if($('battle-hint').open) $('battle-hint').close();
    }
  }
  scheduleBattle();
  const showAnswer=!!current?.masked_tactical && !current.tactical_replay &&
    (current.status==='terminated'||(current.status==='truncated'&&current.result?.outcome==='timeout'));
  const answerCurrent=tacticalAnswer?.battleId===current?.battle_id&&tacticalAnswer?.revision===current?.revision;
  if(!answerCurrent){tacticalAnswer=null;tacticalAnswerOpen=false;}
  const answer=showAnswer&&answerCurrent&&tacticalAnswerOpen?tacticalAnswer?.lesson?.[language]:null;
  $('tactical-answer-open').hidden=!showAnswer;
  $('tactical-answer-open').disabled=busy||stale;
  $('tactical-answer-open').setAttribute('aria-expanded',String(!!answer));
  $('tactical-answer-open').textContent=answer?t('戦術名とポイントを隠す','Hide the lesson'):t('戦術名とポイントを見る','Reveal the lesson');
  $('tactical-answer').hidden=!answer;
  $('tactical-answer').textContent=answer?answer.title+'：'+answer.note:'';
  const generated=current?.tactical_source==='synthetic_custom';
  const meta=current?.tactical_source==='synthetic_meta_snapshot'?current.tactical_meta:null;
  $('tactical-source').hidden=!generated&&!meta;
  $('tactical-source').textContent=meta?.dataset==='pinned_candidate'?t(
    '出典：PvPoke通常スーパーリーグの試験データ（'+meta.retrieved+'、版 '+meta.revision.slice(0,12)+'）。合成練習で、実戦出現率やMega版ではありません。',
    'Source: PvPoke standard Great League trial data ('+meta.retrieved+', revision '+meta.revision.slice(0,12)+'). Synthetic exercise, not observed encounter rates or the Mega edition.'):meta?t(
    '出典：同梱PvPokeスーパーリーグメタ（取得日 '+meta.retrieved+'、版 '+meta.revision.slice(0,12)+'）。合成練習で、最新環境・実戦出現率ではありません。',
    'Source: bundled PvPoke Great League snapshot (retrieved '+meta.retrieved+', revision '+meta.revision.slice(0,12)+'). Synthetic exercise, not the live meta or observed encounter rates.'):generated?t(
    '出典：指定した3対3の編成から合成した練習。実戦記録や実戦出現率ではありません。',
    'Source: synthetic exercise from the two selected teams. Not a real match or observed encounter rate.'):'';
  const canFork=!!current?.tactical_practice&&!current.tactical_replay&&(current.status==='terminated'||
    (current.status==='truncated'&&current.result?.outcome==='timeout'));
  const havePoints=canFork&&forkPointsRevision===current.battle_id+':'+current.revision;
  $('tactical-fork-controls').hidden=!canFork;
  $('tactical-load-points').textContent=t('再挑戦できる局面を見る','Show decisions to replay');
  $('tactical-load-points').disabled=busy||stale;
  for(const id of ['tactical-point-label','tactical-point','tactical-fork']) $(id).hidden=!havePoints;
  $('tactical-point-label').textContent=t('再挑戦する局面','Decision to replay');
  renderTacticalPoint(havePoints);
  $('tactical-fork').textContent=t('この局面から別の手を試す','Try another action from this decision');
  $('tactical-fork').disabled=busy||stale||!$('tactical-point').options.length;
  $('tactical-back').hidden=!current?.tactical_replay||!forkOrigin;
  $('tactical-back').disabled=busy||stale;
  $('tactical-back').textContent=t('元の対戦結果に戻る','Back to the original result');
  $('rematch').hidden=!['terminated','truncated'].includes(current?.status);
  $('rematch').disabled=busy||stale;
  $('rematch').textContent=current?.tactical_practice?t('同じ局面から再挑戦','Retry this position'):current?.mode==='quick_three'?t('同じ3体ですぐ再戦','Rematch with the same three'):t('同じ相手でもう一度（3体を選び直す）','Rematch and pick three again');
  $('review-wrap').hidden=current?.status!=='terminated';
  $('review').disabled=busy||stale||!!current?.tactical_practice;
  $('scenario-review').disabled=busy||stale;
  $('scenario-review').textContent=current?.tactical_practice?
    t('この局面の最初の手を比較する','Compare first choices from this position'):
    t('相手の方針別に比較する','Compare opponent styles');
  if(current&&!view){
    const labels={self_ko_win:t('勝利','Win'),opponent_ko_win:t('敗北','Loss'),simultaneous_ko:t('引き分け（同時KO）','Draw (double KO)'),
      timeout:'時間切れ',unsupported:'未対応の対戦条件',unavailable:'対戦エンジンに接続できません'};
    $('result').textContent=labels[current.result?.outcome || current.status]||'対戦終了';
    $('result-clock').textContent=current.result
      ? current.result.turns+'ターン · 経過 '+(current.result.elapsed_ms/1000)+'秒':'';
  }
}
function clearBattle(){
  current=null;
  forkOrigin=null;
  forkPointsRevision=null;
  forkPoints.clear();
  $('review-output').replaceChildren();
  $('scenario-output').replaceChildren();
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
$('tactical-generated')?.addEventListener('click',()=>perform(async()=>{
  if($('practice-format').value!=='quick'||$('quick-opponent').value!=='custom') return;
  const own=validateCustomRoster(quickOwnSlots,{requireAll:true});
  const opponent=validateCustomRoster(quickCpuSlots,{requireAll:true});
  if(!own.ok||!opponent.ok) throw Error(!own.ok?own.reason:opponent.reason);
  current=await api(route+'start',{
    tactical_generated:true,own_members:own.members,opponent_members:opponent.members,
  });
}));
$('tactical-meta-generated')?.addEventListener('click',()=>perform(async()=>{
  if($('practice-format').value!=='quick') return;
  const own=validateCustomRoster(quickOwnSlots,{requireAll:true});
  if(!own.ok) throw Error(own.reason);
  current=await api(route+'start',{
    tactical_generated:true,own_members:own.members,opponent_source:'pvpoke_gl_snapshot',
  });
}));
$('tactical-meta-banked')?.addEventListener('click',()=>perform(async()=>{
  if($('practice-format').value!=='quick') return;
  const own=validateCustomRoster(quickOwnSlots,{requireAll:true});
  if(!own.ok) throw Error(own.reason);
  current=await api(route+'start',{
    tactical_generated:true,own_members:own.members,opponent_source:'pvpoke_gl_snapshot',tactical_goal:'banked_charge',
  });
}));
for(const [id, extra] of [['tactical-candidate-shield',{}],['tactical-candidate-banked',{tactical_goal:'banked_charge'}]]){
  $(id)?.addEventListener('click',()=>perform(async()=>{
    if($('practice-format').value!=='quick') return;
    const own=validateCustomRoster(quickOwnSlots,{requireAll:true});
    if(!own.ok) throw Error(own.reason);
    current=await api(route+'start',{
      tactical_generated:true,own_members:own.members,opponent_source:'pvpoke_gl_candidate',...extra,
    });
  }));
}
$('tactical-trial-start')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'low-hp-lead-v1'});
}));
$('tactical-fast-finish')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'fast-finish-v1'});
}));
$('tactical-shield-choice')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'shield-choice-v1'});
}));
$('tactical-switch-catch')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'switch-catch-v1'});
}));
$('tactical-banked-charge')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'banked-charge-v1'});
}));
$('tactical-switch-window')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'switch-window-v1'});
}));
$('tactical-faint-replacement')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'faint-replacement-v1'});
}));
$('tactical-comeback')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'comeback-v1'});
}));
$('tactical-hold-lead')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'hold-lead-v1'});
}));
$('tactical-charge-timing')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'charge-timing-v1'});
}));
$('tactical-random')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'random-fixed-v1'});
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
  if(current?.status==='select_three'||current?.status==='battle'){
    $('review-output').replaceChildren();$('scenario-output').replaceChildren();
  }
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
function renderScenarioReport(report,output){
  const add=(tag,value,root=output)=>{
    const node=document.createElement(tag);node.textContent=value;root.append(node);return node;
  };
  output.replaceChildren();
  if(!Array.isArray(report.patterns)||!report.patterns.length){
    add('p',report.status==='budget_exhausted'?t('時間内に比較できませんでした。','No comparison finished in time.')
      :report.status==='no_choice'?t('この局面には別の操作がありませんでした。','There was no alternative at this point.')
      :t('実際の対戦を再現できず、比較は表示しません。','No comparison: replay could not be verified.'));
    return;
  }
  add('p',t('比較した局面：','Compared from turn ')+report.decision.turn+t('ターン目',''));
  const label={self_ko_win:t('勝利','Win'),opponent_ko_win:t('敗北','Loss'),simultaneous_ko:t('引き分け','Draw')};
  const summary=row=>[label[row.outcome],t('残HP ','HP ')+row.hp_percent+'%',t('盾 ','Shields ')+row.shields].join(' · ');
  const inputLabel=step=>step.action==='fast'?t('技1：','Fast: ')+move(step.move_id)
    :step.action.startsWith('charge_')?t('スペシャル技：','Charged: ')+move(step.move_id)
    :step.action.startsWith('switch_')?t(name(step.target)+'に交代','Switch to '+name(step.target))
    :step.action==='shield_yes'?t('盾を使う','Shield')
    :step.action==='shield_no'?t('盾を温存','Save shield'):t('待つ','Wait');
  const played=report.tactical_opening?report.decision.played:null;
  function outcomeCard(root,heading,result,picked=false){
    const card=add('section','',root);
    card.className='scenario-option';
    card.dataset.picked=String(picked);
    add('h4',heading,card);
    if(!result||!Object.hasOwn(label,result.outcome)){
      add('p',t('決着まで確認できた結果なし','No completed result'),card);
      return;
    }
    const outcome=add('p',label[result.outcome],card);
    outcome.className='option-outcome';
    const axis=add('div','',card);
    axis.className='scenario-option-axis';
    const hpLabel=t('終局の自分のHP','Your HP remaining at finish');
    add('span',hpLabel,axis);
    add('span',result.hp_percent+'%',axis);
    const hp=add('meter','',axis);
    hp.min=0;hp.max=100;hp.value=result.hp_percent;
    hp.setAttribute('aria-label',hpLabel);
    add('p',t('残りシールド：','Shields left: ')+result.shields,card);
  }
  if(played){
    add('p',t('選んだ最初の手：','Your first choice: ')+inputLabel(played));
    add('p',t('開始前の手順は固定。最初の一手だけを変え、その後は自動操作で比較します。各手の結果は1条件の試算で、勝率ではありません。',
      'The path to this position is fixed. Each trial changes only the first choice, then plays automatically. A single trial is not a win rate.'));
  }
  if(report.actual){
    if(report.tactical_opening)outcomeCard(output,t('実際にプレイした試合','Match you played'),report.actual);
    else add('p',t('実際：','Actual: ')+summary(report.actual));
  }
  const grid=add('div','');grid.className='scenario-grid';
  for(const pattern of report.patterns){
    const box=add('article','',grid);box.className='scenario-card';
    add('h3',pattern.id==='shield_conserving'?t('相手が盾を温存','Opponent saves shields'):t('今のCPU','Current CPU'),box);
    if(report.tactical_opening){
      const unavailable=(pattern.unresolved??0)+(pattern.not_completed??0)+(pattern.not_evaluated??0);
      add('p',t('決着 ','Finished ')+pattern.evaluated+' / '+pattern.attempted+t('試行 · 時間切れ ',' trials · timed out ')+(pattern.timed_out??0)
        +t(' · 未確認 ',' · not verified ')+unavailable,box);
      const rows=(pattern.first_choices||[]);
      const picked=played?rows.find(row=>row.choice.action===played.action):null;
      if(played)outcomeCard(box,t('選んだ手：','Chosen: ')+inputLabel(played),picked?.result,true);
      for(const row of rows){
        if(row!==picked)outcomeCard(box,t('別の手：','Alternative: ')+inputLabel(row.choice),row.result);
      }
      if(!rows.length&&!played)add('p',t('決着まで確認できた手なし','No completed first choices'),box);
      continue;
    }
    add('p',t('決着まで試せた候補：','Completed simulations: ')+pattern.evaluated,box);
    const best=pattern.best_tested;
    if(!best){add('p',t('結果まで確認できた手順なし','No verified result'),box);continue;}
    add('p',t('試した中で良かった手：','Best tested: ')+summary(best.result),box).className='scenario-metrics';
    if(pattern.same_policy_reference)add('p',t('最初を実戦と同じ手にした場合：','Keeping your original first action: ')+summary(pattern.same_policy_reference),box);
    const list=add('ol','',box);
    for(const step of best.timeline){
      add('li',t(step.turn+'T · ','Turn '+step.turn+' · ')+inputLabel(step),list);
    }
    if(best.total_inputs>best.shown_inputs)add('small',t('冒頭の操作だけ表示','Showing first inputs only'),box);
  }
  add('p',t('相手の方針を仮定した試算です。すべての手順を調べた最善手ではありません。','These are conditional simulations, not an exhaustive search or a guaranteed best play.'));
  if(report.status==='budget_exhausted')add('p',t('時間内に終わった試行だけ表示しています。','Showing only trials that finished in time.'));
}
$('scenario-review').addEventListener('click',()=>perform(async()=>{
  if(current?.status!=='terminated') return;
  const {battle_id,revision}=current, output=$('scenario-output');
  output.textContent=t('相手の方針ごとに試算しています…','Comparing opponent styles…');
  try{renderScenarioReport(await api(route+'scenario-review',{battle_id,revision,include_hypothetical:true}),output);}
  catch(error){output.textContent=t('比較できませんでした。','Comparison unavailable.');throw error;}
}));
$('tactical-answer-open').addEventListener('click',()=>perform(async()=>{
  if($('tactical-answer-open').hidden||!current?.masked_tactical) return;
  const {battle_id,revision}=current;
  if(tacticalAnswer?.battleId===battle_id&&tacticalAnswer.revision===revision){
    tacticalAnswerOpen=!tacticalAnswerOpen;
    return;
  }
  const lesson=await api(route+'tactical-lesson',{battle_id,revision});
  if(current?.battle_id!==battle_id||current?.revision!==revision)return;
  tacticalAnswer={battleId:battle_id,revision,lesson};
  tacticalAnswerOpen=true;
}));
$('tactical-load-points').addEventListener('click',()=>perform(async()=>{
  if($('tactical-fork-controls').hidden) return;
  const {battle_id,revision}=current;
  const {points}=await api(route+'tactical-points',{battle_id,revision});
  forkPoints=new Map(points.map(p=>[String(p.decision),p]));
  $('tactical-point').replaceChildren(...points.map(p=>new Option(
    t(p.turn+'ターン目','Turn '+p.turn)+' · '+tacticalPhaseLabel(p.phase)+' · '+(p.elapsed_ms/1000)+'s · #'+(p.decision+1),String(p.decision))));
  forkPointsRevision=battle_id+':'+revision;
  if(!points.length) message(t('再挑戦できる局面はありません。','There are no recorded decisions to replay.'));
}));
$('tactical-point').addEventListener('change',()=>renderTacticalPoint(forkPointsRevision===current?.battle_id+':'+current?.revision));
$('tactical-fork').addEventListener('click',()=>perform(async()=>{
  if($('tactical-fork').hidden||!$('tactical-point').options.length) return;
  const {battle_id,revision}=current;
  current=await api(route+'tactical-fork',{battle_id,revision,decision:Number($('tactical-point').value)});
  forkOrigin=battle_id;
  $('review-output').replaceChildren();
  $('scenario-output').replaceChildren();
}));
$('tactical-back').addEventListener('click',()=>perform(async()=>{
  if(!forkOrigin||!current?.tactical_replay) return;
  await api(route+'close',{battle_id:current.battle_id});
  const original=forkOrigin;
  forkOrigin=null;
  await syncState(original);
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
