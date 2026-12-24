"""Browser-only entry point. Root credentials are never persisted in the browser.
An optional HttpOnly app-only cookie supports remembered browser sessions.
"""
HTML = r'''<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>個体値厳選</title><style>
:root{font-family:system-ui,-apple-system,sans-serif;color:#e8eef9;background:#101723;color-scheme:dark}*{box-sizing:border-box}body{margin:0}html{scroll-behavior:smooth;scroll-padding-top:16px}
.quick-nav{position:fixed;right:12px;top:44vh;z-index:30;display:flex;flex-direction:column;gap:6px;align-items:center}
.quick-nav a{display:flex;align-items:center;justify-content:center;min-height:48px;min-width:54px;padding:8px 7px;border:1px solid #76b1dc;border-radius:12px;background:#1d4768;color:#fff;font-size:12px;font-weight:650;text-decoration:none;box-shadow:0 4px 14px #0008}
.quick-nav a:focus-visible{outline:3px solid #90ddbc;outline-offset:3px}
@media(max-width:560px){.quick-nav{right:6px;top:58vh;bottom:auto}.quick-nav a{min-height:48px;min-width:48px;padding:9px 5px;font-size:11px}}
main{max-width:820px;margin:auto;padding:28px 16px 64px}h1{font-size:30px;margin:4px 0 8px}h2{font-size:20px;margin:0 0 12px}p{line-height:1.65;color:#afc0d6}.eyebrow{color:#90ddbc;font-size:12px;letter-spacing:.15em}.card{background:#1a2637;border:1px solid #33465d;border-radius:16px;padding:20px;margin-top:18px}label{display:block;font-size:14px;margin:14px 0 6px}input,select,textarea,button{font:inherit;border-radius:9px}input,select,textarea{width:100%;padding:12px;border:1px solid #49627d;background:#101c2b;color:#ecf3ff}input[type=checkbox]{width:auto;margin:0 8px 0 0;accent-color:#90ddbc}.checkline{display:flex;align-items:center;gap:3px;cursor:pointer}textarea{min-height:142px;line-height:1.7}button{min-height:48px;padding:12px 18px;border:1px solid #76b1dc;background:#266b9b;color:white;cursor:pointer}button:disabled{opacity:.5;cursor:wait}.row{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.actions{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}.secondary{background:transparent;border-color:#597086}.note{font-size:13px}.status{background:#21374a;border-radius:10px;padding:14px;white-space:pre-wrap;line-height:1.7}.error{background:#5a303a}.badge{color:#96e8c4;font-size:13px}.recommendation{border-top:1px solid #3c5068;padding-top:18px;margin-top:18px}.search{display:block;background:#0d1726;padding:12px;border-radius:8px;overflow-wrap:anywhere;font-size:14px;color:#b1e5ff}summary{cursor:pointer;color:#a4cdff}details{margin-top:14px}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:360px;overflow:auto;font-size:12px}[hidden]{display:none!important}@media(max-width:560px){.row{grid-template-columns:1fr}.card{padding:16px}main{padding-top:22px}.actions button{flex:1}}
.quota-note{display:flex;flex-wrap:wrap;align-items:center;gap:5px 9px}
.quota-score{display:inline-block;padding:3px 9px;border:1px dashed #8294af;border-radius:8px;
 color:#e8eef9;background:#202e41;font-weight:700;font-variant-numeric:tabular-nums}
.quota-score[data-band]:not([data-band=unknown]){border-style:solid;background:linear-gradient(110deg,var(--quota-tint),#202e41)}
.quota-score[data-band=under70]{--quota-tint:#3c3341;border-color:#a297a9}
.quota-score[data-band="70"]{--quota-tint:#214254;border-color:#6da7c7}
.quota-score[data-band="80"]{--quota-tint:#245044;border-color:#80bba9}
.quota-score[data-band="90"]{--quota-tint:#4b3f68;border-color:#b69bda}
.quota-score[data-band="95"]{--quota-tint:#5b451c;border-color:#d0ab64}
.mimikyu-details,.mimikyu-details button{min-width:0;max-width:100%;overflow-wrap:anywhere}
.low-score-list{display:grid;gap:12px;margin-top:14px}.low-score-item{padding:12px;border-radius:16px;background:#202f3d;border:1px solid #41594f}.low-score-item code{white-space:pre-wrap;overflow-wrap:anywhere;color:#d1ebd8;display:block;margin:8px 0}.low-score-item button{border-radius:999px;background:#536e61;border-color:#749783}.low-score-tools{display:grid;grid-template-columns:2fr 1fr;gap:10px}@media(max-width:560px){.low-score-tools{grid-template-columns:1fr}}

.meta-presets{margin-bottom:18px}.meta-current{display:flex;align-items:center;flex-wrap:wrap;gap:6px 9px;padding:0 0 10px}.meta-caption{font-size:12px;color:#afc0d6}.meta-current-name{font-size:16px;font-weight:650;line-height:1.5;margin:0;color:#ecf3ff;overflow-wrap:anywhere}.meta-count{font-size:12px;color:#afc0d6;white-space:nowrap}.meta-badges{display:inline-flex;align-items:center;flex-wrap:wrap;gap:5px}.meta-tag{display:inline-flex;align-items:center;font-size:11px;font-weight:600;line-height:1.5;padding:2px 7px;border-radius:999px;background:#263d3a;color:#b9e6cf;white-space:nowrap}.meta-star{color:#e8cc85;background:#3c372b}
.meta-toolbar,.meta-quick,.meta-settings{display:flex;align-items:center;flex-wrap:wrap;gap:8px}.meta-toolbar button,.meta-settings button{flex:0 1 auto;min-height:44px;padding:9px 12px;font-size:13px;border-radius:12px;max-width:100%}.meta-toolbar{margin-bottom:8px}.meta-settings{margin-top:12px}.meta-settings button[aria-pressed=true],.meta-settings .is-set{border-color:#83bba5;background:#233d35;color:#caeedb}.meta-presets button:focus-visible{outline:3px solid #b9e6cf;outline-offset:3px}.meta-presets button:not(:disabled):active{filter:brightness(1.18)}
.meta-chooser{margin-top:10px;padding:14px;border:1px solid #41586b;border-radius:16px;background:#142130}.meta-hint{font-size:12px;line-height:1.5;margin:0 0 9px;color:#afc0d6}.meta-quick{align-items:flex-start}.meta-chip{display:inline-flex;align-items:center;justify-content:flex-start;gap:7px;flex:0 1 auto;max-width:100%;min-height:44px;padding:9px 11px;border:1px solid #526979;border-radius:13px;background:#1b2d3d;color:#e8eef9;text-align:left;font-size:13px;line-height:1.5}.meta-chip[aria-pressed=true]{border-color:#91cbb0;background:#29483c;color:#e4f8eb}.meta-chip-mark{flex:none;width:15px;color:#b1c5d4;text-align:center}.meta-chip[aria-pressed=true] .meta-chip-mark{color:#c5f2d8}.meta-chip-name{min-width:0;overflow-wrap:anywhere}.meta-chip .meta-tag{font-size:10px;padding:1px 6px;flex:none}.meta-all-row{display:flex;align-items:center;gap:8px}.meta-all-row select{min-width:0;flex:1;font-size:13px}.meta-all-row button{flex:none;width:44px;min-height:44px;padding:8px;border-radius:12px;font-size:21px}.meta-help{margin:8px 0;font-size:12px}.meta-help summary{color:#afc0d6}.meta-presets .note:empty{display:none}.meta-presets .note{line-height:1.6}
/*SHARED_META_EDITOR_CSS_START*/
.meta-editor-shell{margin-top:10px;padding:12px;border:1px solid #486252;border-radius:16px;background:#12202c}
.meta-editor-layout{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;align-items:start}
.meta-editor-sidebar{min-width:0}
.meta-editor-nav{margin:0;border:1px solid #41586b;border-radius:12px;background:#162635;padding:6px 10px}
.meta-editor-nav summary{font-size:13px;font-weight:650;color:#b9e6cf;min-height:38px;display:flex;align-items:center;padding:4px 0}
.meta-editor-nav-body{display:grid;gap:10px;padding:6px 0 4px}
.meta-nav-group{display:grid;gap:6px}
.meta-nav-title{font-size:11px;font-weight:700;color:#9bb6cd;letter-spacing:.03em}
.meta-nav-links,.meta-nav-ranges{display:flex;flex-wrap:wrap;gap:6px}
.meta-nav-btn,.meta-range-btn{min-height:36px;padding:6px 10px;font-size:12px;border-radius:10px;flex:0 1 auto}
.meta-range-btn[aria-current=true]{border-color:#90ddbc;background:#234438;color:#e4f8eb}
.meta-editor-main{min-width:0;display:grid;gap:10px}
.meta-editor-panel{padding:10px;border:1px solid #354c60;border-radius:12px;background:#162634;min-width:0}
.meta-editor-panel label:first-child{margin-top:0}
.meta-jump-grid{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:8px;align-items:end}
.meta-jump-bar{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;align-items:center}
.meta-jump-bar button{min-height:44px;padding:8px 12px;font-size:13px}
.meta-search-results{display:flex;flex-direction:column;gap:5px;margin-top:6px;max-height:220px;overflow:auto;padding:4px;border:1px solid #456075;border-radius:10px;background:#0f1b26}
.meta-search-results button{min-height:42px;padding:8px 10px;text-align:left;font-size:13px;border-radius:9px;background:#1c3142;border-color:#53738b;color:#eef6ff;width:100%}
.meta-search-results button:hover,.meta-search-results button:focus-visible{background:#25465d;border-color:#90ddbc}
.meta-lang-bar{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center;margin-top:10px;padding-top:8px;border-top:1px solid #2d4254}
.meta-lang-group{display:inline-flex;align-items:center;gap:5px;flex-wrap:wrap}
.meta-lang-label{font-size:12px;font-weight:700;color:#afc0d6;margin-right:2px}
.meta-lang-btn{min-height:36px;padding:5px 10px;font-size:12px;border-radius:999px;flex:0 0 auto}
.meta-lang-btn[aria-pressed=true]{border-color:#90ddbc;background:#234438;color:#e6faef;font-weight:700}
.meta-save-actions{margin-top:10px;gap:8px}
.meta-save-actions button{min-height:44px;padding:9px 12px;font-size:13px;border-radius:11px}
.meta-editor-list-head{display:grid;gap:4px}
.meta-edit-row{border:1px solid #486252;border-radius:14px;padding:8px 10px;margin:8px 0;background:#192e2b;min-width:0}
.meta-edit-row.is-invalid{border-color:#d87a8a}
.meta-edit-row.is-jumped{box-shadow:0 0 0 2px #90ddbc}
.meta-edit-head{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;align-items:center}
.meta-edit-toggle{display:flex;align-items:center;gap:8px;min-width:0;width:100%;min-height:44px;padding:6px 8px;border:0;border-radius:10px;background:transparent;color:#edf7f2;text-align:left;font-size:15px;font-weight:650}
.meta-edit-toggle:hover,.meta-edit-toggle:focus-visible{background:rgba(144,221,188,.1)}
.meta-edit-num{flex:none;font-size:12px;color:#9cc7b4;font-variant-numeric:tabular-nums;min-width:26px}
.meta-edit-name{min-width:0;flex:1;overflow-wrap:anywhere}
.meta-edit-warn{flex:none;font-size:11px;padding:1px 6px;border-radius:999px;background:#6b2c3a;color:#ffd2da}
.meta-edit-chev{flex:none;font-size:13px;color:#9cc7b4}
.meta-edit-remove{flex:none;width:42px;min-width:42px;min-height:42px;padding:4px;border-radius:50%;font-size:16px}
.meta-edit-body{margin-top:8px;padding-top:8px;border-top:1px solid #355249;display:grid;gap:8px}
.meta-edit-fields{display:grid;grid-template-columns:minmax(0,1fr);gap:8px}
.meta-move-slot{display:grid;gap:4px;min-width:0}
.meta-move-slot-label{font-size:12px;color:#afc8be;font-weight:600}
.meta-move-control{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px;align-items:center}
.meta-move-trigger{min-height:44px;padding:8px 10px;border-radius:10px;border:1px solid #597c72;background:#12252b;color:#eef8f4;text-align:left;font-size:14px;display:flex;align-items:center;justify-content:space-between;gap:6px;min-width:0;width:100%}
.meta-move-trigger.is-empty{border-color:#d87a8a;color:#ffb8c2}
.meta-move-trigger-text{min-width:0;overflow-wrap:anywhere}
.meta-move-clear{min-height:44px;padding:6px 10px;font-size:12px;border-radius:10px;flex:none;white-space:nowrap}
.meta-move-picker{padding:8px;border:1px solid #5a8376;border-radius:11px;background:#0f1e24;display:grid;gap:6px}
.meta-move-picker-bar{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:6px;align-items:center}
.meta-move-picker-bar input{min-height:40px;padding:7px 9px;font-size:13px}
.meta-move-picker-bar button{min-height:40px;padding:6px 9px;font-size:12px;border-radius:9px}
.meta-move-options{display:flex;flex-wrap:wrap;gap:6px;max-height:200px;overflow:auto}
.meta-move-option{min-height:40px;padding:7px 10px;font-size:13px;border-radius:10px;border:1px solid #4d6f67;background:#1a3238;color:#eaf6f0;text-align:left;flex:0 1 auto;max-width:100%;overflow-wrap:anywhere}
.meta-move-option[aria-pressed=true]{border-color:#90ddbc;background:#265043;color:#fff;font-weight:700}
.meta-move-option:disabled{opacity:.45;cursor:not-allowed}
.meta-edit-error{color:#ffb6b6;font-size:12px;margin:2px 0 0}
@media(min-width:1024px){
.meta-editor-layout{grid-template-columns:230px minmax(0,1fr);gap:14px}
.meta-editor-sidebar{position:sticky;top:12px}
.meta-edit-fields{grid-template-columns:repeat(3,minmax(0,1fr))}
}
@media(max-width:560px){
.meta-editor-shell{padding:10px}
.meta-editor-panel{padding:9px}
.meta-jump-grid{grid-template-columns:minmax(0,1fr)}
.meta-move-picker-bar{grid-template-columns:minmax(0,1fr) auto}
.meta-move-picker-bar input{grid-column:1/-1}
.meta-save-actions button{flex:1 1 120px}
}
/*SHARED_META_EDITOR_CSS_END*/
.page-heading{display:flex;align-items:flex-start;justify-content:space-between;gap:12px}.page-heading h1{font-size:clamp(22px,5vw,30px)}.settings-button{flex:none;min-width:72px}.selection-settings{position:fixed;inset:6vh 12px;z-index:60;max-width:720px;width:calc(100% - 24px);color:inherit;margin:auto;overflow:auto;box-shadow:0 0 0 100vmax #0009}.selection-settings .actions{position:sticky;bottom:0;background:#1a2637;padding:10px 0}.species-mode-row{display:flex;justify-content:space-between;align-items:center;gap:12px;padding:12px 0;border-top:1px solid #33465d}.species-mode-name{flex:1;min-width:0;min-height:44px;padding:6px 0;background:transparent;color:#a4cdff;text-align:left;overflow-wrap:anywhere}.species-mode-name::before{content:"";display:inline-block;margin:0 8px 1px 3px;width:6px;height:6px;border:solid currentColor;border-width:0 2px 2px 0;transform:rotate(-45deg)}.species-mode-name[aria-expanded="true"]::before{transform:rotate(45deg)}.species-mode-row input{width:24px;height:24px;flex:none}.species-mode-state{font-size:13px;color:#afc0d6;flex:none}
.species-movesets{padding:0 0 12px 12px;border-left:2px solid #41586b}
.species-moveset-row{display:flex;gap:8px;align-items:center;justify-content:space-between;margin:8px 0}
.species-moveset-row label{margin:0;overflow-wrap:anywhere}.species-moveset-row button{flex:none;padding:8px 10px}
.species-moveset-add{width:100%;text-align:left;margin-top:8px}.species-moveset-form .row{align-items:end}
.species-moveset-form .form-buttons{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.guide-banner{padding:12px 14px;margin:0 0 14px;border:1px solid #83bba5;border-left:5px solid #96debf;border-radius:14px;background:rgba(150,222,191,.1);font-size:14px;line-height:1.6}
.step-pill{display:inline-block;padding:1px 8px;margin-right:5px;border-radius:999px;background:#96debf;color:#0e221b;font-weight:800;font-size:12px}
.guide-hint{display:inline-flex;align-items:center;gap:4px;padding:4px 8px;margin:4px 0;border-radius:8px;background:rgba(150,222,191,.15);border-left:3px solid #96debf;color:#96debf;font-size:13px;font-weight:700}
.reach-highlight{padding:10px 12px;margin-top:8px;border:1px dashed #83bba5;border-radius:12px;background:rgba(150,222,191,.08)}
.mega-supermax-comparison{margin-top:12px;padding:12px;border:1px solid #3c546b;border-radius:12px;background:#142232;font-size:13px}
.mega-supermax-comparison summary{font-weight:600;color:#90ddbc}
.mega-cmp-table{width:100%;margin-top:10px;border-collapse:collapse;font-size:12px;text-align:right}
.mega-cmp-table th,.mega-cmp-table td{padding:6px 8px;border-bottom:1px solid #283a4e}
.mega-cmp-table th{background:#1d2c3e;color:#b2cbe4;font-weight:600}
.mega-cmp-table th:first-child,.mega-cmp-table td:first-child{text-align:left}
.mega-cmp-table tr.supermax-row{background:rgba(144,221,188,.07)}
.mega-cmp-table .ratio-val{color:#90ddbc;font-weight:600}
.calc-dock{position:fixed;right:14px;bottom:14px;z-index:45;width:min(340px,calc(100vw - 24px));padding:12px 14px;border:1px solid #76b1dc;border-radius:16px;background:rgba(16,28,43,.96);box-shadow:0 8px 24px rgba(0,0,0,.55);backdrop-filter:blur(6px)}
.calc-dock.done{border-color:#90ddbc}.calc-dock.error{border-color:#e28da3;background:rgba(62,28,38,.96)}
.calc-dock-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px}
.calc-dock-title{display:flex;align-items:center;gap:8px;font-weight:700;font-size:14px;min-width:0}
.calc-dock-spin{width:14px;height:14px;border:2px solid rgba(144,221,188,.3);border-top-color:#90ddbc;border-radius:50%;flex:none;animation:calcSpin .8s linear infinite}
.calc-dock.done .calc-dock-spin,.calc-dock.error .calc-dock-spin{display:none}
@keyframes calcSpin{to{transform:rotate(360deg)}}
.calc-dock-meta{font-size:12px;color:#b2cbe4;font-variant-numeric:tabular-nums;margin:4px 0 6px}
.calc-dock-msg{font-size:13px;color:#e8eef9;line-height:1.45;overflow-wrap:anywhere}
.calc-dock-bar{height:7px;border-radius:999px;background:#0b1320;overflow:hidden;margin:6px 0}
.calc-dock-fill{height:100%;width:0%;background:linear-gradient(90deg,#3d8ec9,#90ddbc);transition:width .35s ease}
.calc-dock-bar.indeterminate .calc-dock-fill{width:38%;animation:calcIndet 1.2s ease-in-out infinite}
@keyframes calcIndet{0%{transform:translateX(-110%)}100%{transform:translateX(280%)}}
.calc-dock-actions{display:flex;gap:6px;flex:none}
.calc-dock-actions button{min-height:32px;padding:4px 10px;font-size:12px;border-radius:10px}
@media(max-width:760px){.calc-dock{left:8px;right:8px;width:auto;bottom:10px}main{padding-bottom:130px}}
</style></head><body data-sandbox="0"><nav class="quick-nav" aria-label="ページ内の移動"><a href="/app/party" aria-label="パーティ作成">6/3<br>構築</a><!--MISSING_ANALYSIS_NAV--><a href="#pageTop" aria-label="ページ上部に戻る">↑<br>上へ</a></nav><main id="pageTop">
<header><div class="eyebrow">PVP IV SELECTION</div><div class="page-heading"><h1>役割から選ぶ、個体値厳選</h1><button id="selectionSettingsOpen" class="secondary settings-button" type="button" aria-controls="selectionSettings" aria-expanded="false" hidden>⚙ 設定</button></div><p>対戦計算からおすすめ・理由・検索式まで。アプリの自動推薦と、これまでのGPT評価を使い分けられます。</p></header>
<section class="card" id="login"><h2>アプリに接続</h2><p class="note">初回だけ接続キー、または有効なアクセストークンを入力してください。APIキー自体は端末へ保存しません。</p><label for="credential">接続キー</label><input id="credential" type="password" autocomplete="off"><label class="checkline" for="remember"><input id="remember" type="checkbox" checked>このブラウザのログインを30日間維持する</label><p class="note">共有端末ではチェックを外してください。短期アクセストークンは元の期限まで有効です。ログアウトでこのブラウザのセッションを失効できます。</p><div class="actions"><button id="connect">接続する</button></div></section>
<p class="note"><a href="/app/migration" style="color:#a4cdff">ブラウザ保存データのバックアップ・復元</a></p>
<div id="message" class="status" role="status" aria-live="polite" hidden></div><div id="errorLogActions" class="actions" hidden><button id="copyErrorLog" class="secondary" type="button">エラーログをコピー</button><button id="cancelPausedBatch" class="secondary" type="button" hidden>一時停止中の計算を中止</button></div><textarea id="errorLogFallback" readonly spellcheck="false" hidden></textarea>
<dialog id="selectionSettings" class="card selection-settings" role="dialog" aria-modal="true" aria-labelledby="selectionSettingsTitle" hidden>
<h2 id="selectionSettingsTitle">ポケモンごとの厳選設定</h2><p class="note">未設定は通常厳選（6条件）です。トグルをONにしたポケモンだけ詳細厳選（24条件）にします。ポケモン名をタップすると、計算に使う技構成を確認・追加できます。厳選モードと技構成は姿・シャドウごとに、このブラウザへ保存します。</p>
<label for="selectionModeFilter">日本語・英語で検索</label><input id="selectionModeFilter" type="search" autocomplete="off" placeholder="例：サニーゴ / Corsola">
<p id="selectionModeStatus" class="note" aria-live="polite"></p><div id="selectionModeRows"></div><button id="selectionModeMore" class="secondary" type="button" hidden>さらに50件を表示</button>
<details id="rankingQuotaSettings"><summary>PvPokeスコアで新規の確保枠を調整</summary>
<label><input id="rankingQuotaEnabled" type="checkbox"> スコア別の確保枠を使う</label>
<p class="note">通常GL・メガGLの該当する形態の点数で判定します。未取得は従来の最大4体。保存済み個体や保護タグは変更しません。</p>
<label for="rankingQuotaBands">最低スコアと上限（各行を「95:4」の形式で入力）</label>
<textarea id="rankingQuotaBands" rows="5" spellcheck="false"></textarea>
<label for="rankingQuotaOverrides">ポケモン別の上書き（例 quagsire_shadow:2。空欄可）</label>
<textarea id="rankingQuotaOverrides" rows="3" spellcheck="false"></textarea>
<button id="rankingQuotaSave" type="button">確保枠の設定を保存</button>
<span id="rankingQuotaStatus" role="status"></span>
</details>
<fieldset><legend>ニックネームの追加情報</legend>
<label class="checkline"><input id="nicknameIncludeGrade" type="checkbox">評価を付ける</label>
<label class="checkline"><input id="nicknameIncludeOpponent" type="checkbox">有利相手も付ける</label>
<p class="note">両方OFFなら、種族の略号と個体値だけの短い名前になります。設定はこのブラウザに保存し、GO内の既存名は変更しません。</p></fieldset>
<fieldset><legend>計算完了通知</legend>
<button id="batchNotifyEnable" type="button">このブラウザで通知を受け取る</button>
<button id="batchNotifyDisable" class="secondary" type="button" hidden>通知を停止</button>
<p id="batchNotifyStatus" class="note" role="status"></p>
<p class="note">設定した後にWebで手動開始する新しい厳選計算が対象です。読み取りアプリからの自動計算や旧方式は対象外です。ブラウザが完了を確認したときだけ通知し、閉じた状態へのプッシュ通知には対応しません。通知音は端末の設定に従います。</p></fieldset>
<div class="actions"><button id="selectionSettingsClose" type="button">閉じる</button></div></dialog>
<div id="workspace" hidden>
<div class="actions"><button id="savedSelectionOpen" type="button" class="secondary" aria-controls="savedSelectionPanel" aria-expanded="false" hidden>重要個体・厳選履歴</button></div>
<section class="card" id="savedSelectionPanel" hidden></section>
<div class="guide-banner" role="note"><strong>👉 全体の流れ：</strong><span class="step-pill">Step 1</span>下の「ポケモン名・個体値」を入力 ➜ <span class="step-pill">Step 2</span>「計算して推薦を表示」をタップ</div>
<section class="card" id="lowScorePanel" hidden>
<h2>非厳選判定の内訳（診断）</h2>
<p class="note">読み取りアプリの「⋯ → 非厳選を取得・コピー」から直接検索式を生成・コピーします。この画面は除外理由の確認専用で、検索式の手動転送は不要です。候補は博士送りの保証ではありません。</p>
<div class="low-score-tools"><div><label for="lowMode">判定基準</label><select id="lowMode"><option value="practical">推奨：総合＋実戦5役割すべて70未満</option><option value="overall">総合スコアだけ70未満</option><option value="battle">総合＋先発・終盤・交代すべて70未満</option><option value="strict">全7項目すべて70未満</option></select></div>
<div><label for="lowThreshold">スコア未満</label><input id="lowThreshold" type="number" value="70" min="1" max="100" step="0.1"></div></div>
<label class="checkline" for="lowExcludeFavorites"><input id="lowExcludeFavorites" type="checkbox">診断用：お気に入り除外（任意）</label>
<label class="checkline" for="lowAllSpecies"><input id="lowAllSpecies" type="checkbox">全種モード（70点除外なし）</label>
<div class="actions"><button id="lowSearchRun">判定理由を確認</button></div>
<p class="note">Pokémon GOの「Show Evolutionary Line」はOFF推奨。ランキング未掲載の個体は低スコアと断定できません。進化先が低スコアでも、元の個体が未評価なら別の要確認候補です。</p>
<p id="lowScoreSummary" class="note" aria-live="polite">データの判定内容を確認できます。</p>
<p id="lowExclusionSummary" class="note"></p>
<details id="lowEvolutionProtected" hidden><summary>進化先を考慮して保護した個体</summary><div id="lowEvolutionNames" class="note" style="white-space:pre-wrap"></div></details>
<details id="lowManual" hidden><summary>姿・検索名などで安全に検索できない個体</summary><div id="lowManualNames" class="note" style="white-space:pre-wrap"></div></details>
<details id="lowUnrankedReview" hidden><summary>ランキング未掲載の要確認候補（ゴチム等）</summary><div id="lowUnrankedNames" class="note" style="white-space:pre-wrap"></div></details>
</section>
<section class="card"><h2>まとめて貼り付け</h2><p class="guide-hint">👇 複数個体をまとめて取り込む場合はここに貼り付け</p><p class="note">ポケモン・技・個体値をまとめて取り込めます。読み取りCP付きの「0,11,12 CP717 | ヌオー」にも対応します。日本語の種名、技省略、複数の進化先を含む「個体値リスト」「個体値厳選」、CSVに対応します。</p><label for="importText">コマンドまたはCSV</label><textarea id="importText" spellcheck="false" placeholder="quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE&#10;0,11,12&#10;3,13,8&#10;2,15,13"></textarea><label><input id="importAllSpecies" type="checkbox"> 全種モード（ランキングで絞り込まない）</label><div class="actions"><button id="importInput" class="secondary">貼り付けた内容を取り込む</button></div><p class="note">取り込み後、選択中のメタと種族ごとの設定で計算を開始します。</p></section>
<p id="queueExclusionNote" class="note" hidden></p>
<section class="card" id="queuePanel" hidden><h2>連続計算するポケモン</h2><pre id="queuePreview"></pre><div id="queueSpecies"></div><div class="actions"><button id="queueRemove" class="secondary" type="button" disabled>選択対象を除外</button><button id="queueUndo" class="secondary" type="button" hidden>除外を元に戻す</button></div><p id="queueNotice" class="note" role="status"></p><button id="singleForm" class="secondary">単一種のフォームに戻す</button></section>
<section class="card" id="comparisonSettings" tabindex="-1"><h2>2. 比較と推薦の設定</h2>
<div class="meta-presets"><div class="meta-current"><span class="meta-caption">使用中</span><p id="selectedMeta" class="meta-current-name" aria-live="polite">メタプリセットを読み込み中です。</p><span id="metaCurrentCount" class="meta-count"></span><span id="metaCurrentBadges" class="meta-badges"></span></div>
<div class="meta-toolbar"><button id="metaChoose" class="secondary" aria-expanded="false" aria-controls="metaChooser">プリセットを選ぶ</button><button id="metaDownload" class="secondary" type="button">CSVをダウンロード</button><button id="metaCompact" class="secondary" type="button">自動追加を見直す</button><button id="metaExport" class="secondary" disabled>PvPoke用にコピー</button></div>
<p id="metaExportStatus" class="note" aria-live="polite"></p><div id="metaExportParts" class="actions" hidden></div>
<div id="metaExportFallback" hidden><label for="metaExportText">PvPoke貼り付け用（手動コピー）</label><textarea id="metaExportText" readonly spellcheck="false"></textarea></div>
<details class="meta-help"><summary>PvPokeへの貼り付け方</summary><p class="note">PvPokeのBattle → Multi／Matrixで、対戦相手一覧のImport/Exportへ貼り付けてImportを押します。リーグはCP1500にしてください。100件超は分割して確認します。編集後は下の「カスタムメタを追加」へ直接貼り付けるか、TXT・CSVで読み込めます。レベル・個体値付きの8列も種と技だけを保存します。</p></details>
<button id="metaEdit" class="secondary" type="button">選択中のメタの内容を編集</button>
<section id="metaEditor" class="meta-chooser meta-editor-shell" hidden aria-label="メタのポケモンと技を編集"></section>
<div id="metaChooser" class="meta-chooser" hidden>
<p class="meta-hint">よく使うプリセット</p><div id="metaQuick" class="meta-quick" role="group" aria-label="よく使うメタ"></div>
<label for="metaAll">すべてのメタプリセット</label><div class="meta-all-row"><select id="metaAll"></select><button id="metaReload" class="secondary" aria-label="一覧を再取得" title="一覧を再取得">↻</button></div>
<div class="meta-settings"><button id="metaFavorite" class="secondary" aria-pressed="false">☆ お気に入り</button><button id="metaDefault" class="secondary">デフォルトにする</button></div>
<p id="metaPresetNote" class="note"></p>
</div><p class="note">カップ別の対戦相手一覧を切り替えます。CP1500対応。出場できるポケモンかどうかはカップのルールも確認してください。</p></div><p class="note">計算条件は右上の「設定」でポケモンごとに指定できます。未設定は通常厳選です。</p><select id="batchMode" hidden aria-hidden="true"><option value="simple">簡易：Default × 6条件</option><option value="detailed">詳細：4つの相手IV × 6条件</option></select>
<select id="evaluation" hidden aria-hidden="true"><option value="app">アプリで自動推薦</option></select>
<label for="battleRuleset">大会ルール（メガCP調整）</label><select id="battleRuleset"><option value="cp1500-lv50">通常スーパーリーグ（CP1500厳守・調整なし）</option><option value="great_mega">メガスーパーリーグ（対戦時CP一時ダウンスケーリング有効）</option></select><p id="battleRulesetNote" class="note">メガシンカ個体がCP1500を超える場合、メガスーパーリーグでは対戦時のみCP1500以下に一時調整（ダウンスケーリング）して計算・参加できます。</p>
<label for="focus">重要な相手（英語名・1行1つ、省略可）</label><textarea id="focus" style="min-height:80px" placeholder="Corviknight&#10;Feraligatr"></textarea><p class="note">名前が一致する技構成をすべて重視します。省略時は独自の役割を全対面から探します。</p>
<details  id="moveSettings"><summary id="moveSettingsSummary">技の設定</summary>
<label class="checkline" for="autoMoves"><input id="autoMoves" type="checkbox"> 有力な技構成も自動で比較</label>
<label for="moveStrategy">自動比較の範囲</label><select id="moveStrategy"><option value="smart">推奨：有力で役割の違う構成に絞る（自動選択は最大6構成）</option><option value="all">全組み合わせを比較（時間がかかります）</option></select>
<p class="note">推奨では威力・エネルギー効率から有力候補を選び、タイプ・発動の速さ・能力変化の違いを優先します。登録した構成と入力で指定した構成は省きません。選外の構成の勝敗は未計算です。</p>
<label for="moveThreshold">残す平均Ratingの下限（500付近の目安）</label><input id="moveThreshold" type="number" min="0" max="1000" value="450" step="1">
<p class="note">全構成が下限未満でも最高平均の構成は表示します。自動比較OFFでは、右上の「設定」で計算対象にした構成をすべて使います。計算対象の登録がない場合は、今回の入力で指定した技を使います。個体ごとのコピー名には採用技の略号を付けます。</p>
<div class="row" id="inputMoves"><div><label for="fast">通常技</label><select id="fast"></select></div><div><label for="charged1">ゲージ技1</label><select id="charged1"></select></div><div><label for="charged2">ゲージ技2</label><select id="charged2"></select></div></div>
<div class="row" id="megaMoveSettings" hidden><div><label for="megaLevel">メガレベル（1〜4）</label><select id="megaLevel"><option value="1">Lv1（基本）</option><option value="2">Lv2（高）</option><option value="3" selected>Lv3（MAX）</option><option value="4">Lv4（スーパーMAX・PL+2仮説保留）</option></select></div><div id="charged3Wrap" hidden><label for="charged3">追加ゲージ技（3つ目）</label><select id="charged3"></select></div><div id="superMaxHypothesisWrap" hidden><label for="superMaxHypothesis">スーパーMAX PL+2試算（未確定参考）</label><select id="superMaxHypothesis"><option value="none" selected>仮説補正なし（上限PL50・既定）</option><option value="hypothesis_1_pl52">参考：仮説1（通常+2＝PL52上限）</option><option value="hypothesis_2_pl53">参考：仮説2（相棒+1＋+2＝PL53上限）</option></select></div></div>
<div class="actions"><button id="saveDefaultMoveset" type="button" class="secondary">この技をデフォルト登録（パーティと共有）</button></div><p id="saveDefaultMovesetNote" class="note" aria-live="polite"></p>
<p id="movePlanSummary" class="note" aria-live="polite"></p>
</details>
<details><summary>自動推薦の基準を調整</summary><label for="lead">勝ち方向で採用するRating差（既定20）</label><input id="lead" type="number" min="1" max="1000" step="1" value="20"><p class="note">500の境界を越える役割は差にかかわらず確認します。負けたままのRating差は自動推薦にしません。</p></details>
<label class="checkline" id="includeSavedLabel" for="includeSaved" hidden><input type="checkbox" id="includeSaved"> 同じ種族・フォルムの保存候補も比較</label>
<label class="checkline" for="forceRecalculate"><input type="checkbox" id="forceRecalculate"> 対戦キャッシュを使わず全件再計算</label><p class="note">同じ対戦条件では過去の対戦結果を再利用します。ゲームデータ・計算コードの更新時は自動で再計算します。</p>
<p class="guide-hint">👇 Step 2: ここをタップして推薦を計算</p>
<div class="actions"><button id="run">計算して推薦を表示</button><button id="cancelRun" class="secondary" type="button" hidden>計算を中止</button><button id="resume" class="secondary" hidden>前の計算を再開</button><button id="disconnect" class="secondary">接続を解除</button></div><p class="note">CP1500以下・最大Lv50。自分0/相手1、自分0/相手2、自分1/相手2も比較します。</p></section>
<section class="card" id="purifyPreviewPanel" tabindex="-1" hidden>
<h2>リトレーン後の参考厳選（通常GL）</h2>
<p class="note">トレーナーLv25以上・相棒CPブーストなしとして試算します。計算用の個体値だけ各+2（上限15）。元のシャドウ、CP、個体値、履歴、タグは一切変更しません。</p>
<p class="note">有効な現在メタの先頭から最大24技構成で比較します。通常の全メタ厳選ではありません。選んだ進化先に対応しない元個体は未計算です。</p>
<p id="purifyPreviewStatus" role="status"></p>
<label for="purifyPreviewTarget">試算する姿（進化先）</label><select id="purifyPreviewTarget"></select>
<label for="purifyPreviewFast">ノーマルアタック</label><select id="purifyPreviewFast"></select>
<label for="purifyPreviewCharge1">スペシャルアタック1</label><select id="purifyPreviewCharge1"></select>
<label for="purifyPreviewCharge2">スペシャルアタック2</label><select id="purifyPreviewCharge2"></select>
<div class="actions"><button id="purifyPreviewRun" type="button">この条件で試算（1回）</button><button id="purifyPreviewClose" type="button" class="secondary">試算を閉じる</button></div>
<div id="purifyPreviewResult"></div>
</section>
<section class="card" id="results" tabindex="-1" hidden></section>
<details class="card" id="metaManager">
<summary>カスタムメタを追加</summary>
<p class="note">貼り付けたメタやTXT・CSVを名前付きで最大50件保存できます。追加・置換は選択中のカスタムメタへ保存します。公式プリセットは別名で保存してください。自動追加は手動構成にない対応が増える場合だけ、各種1構成・全体8構成までです。先頭8種・相手32種・追加候補各6構成の標本で判定し、全技の対応保証はしません。普段使うメタは選択欄からデフォルトに指定してください。</p>
<p class="note" id="metaStatus">現在のメタを確認しています。</p>
<label for="metaSaveMode">保存方法</label><select id="metaSaveMode"><option value="create">別のプリセットとして保存</option><option value="append">選択中の手動構成へ追加</option><option value="replace">選択中のメタを全置換</option></select><label for="metaName">保存するプリセット名</label><input id="metaName" maxlength="60" placeholder="普段使うメタ">
<label for="metaText">メタを貼り付け</label><textarea id="metaText" spellcheck="false" aria-describedby="metaInputHelp" placeholder="quagsire,MUD_SHOT,AQUA_TAIL,STONE_EDGE"></textarea>
<div class="meta-toolbar"><button id="metaTextPreview" class="secondary" type="button">貼り付けた内容を確認</button></div>
<details><summary>ファイルから読み込む（TXT／CSV）</summary><label for="metaFile">メタ一覧（最大80KB）</label><input id="metaFile" type="file" accept=".txt,.csv,text/plain,text/csv"></details>
<p class="note" id="metaInputHelp">species,fast,charged1,charged2 の4列、または level,atk,def,hp を加えた8列を貼り付けできます。保存するのは種と技だけです。入力のレベル・個体値は使わず、計算時は選択した対戦相手の個体値条件を使います。同じ種と技構成はまとめ、最大500技構成まで。保存方法と対象メタを選び、「内容を確認」→保存の順に操作してください。追加では同種の別技も保持し、全置換では入力にない構成を除きます。</p>
<div id="metaPreview" class="status" hidden></div>
<div class="actions"><button id="metaApply" class="secondary" disabled>別のプリセットとして保存</button><button id="metaCancel" class="secondary" type="button">選択を取り消す</button></div>
<p id="metaNotice" class="note" aria-live="polite"></p>
</details>
<section class="card"><h2>1. ポケモンと個体値</h2><p class="guide-hint">👇 Step 1: ここをタップしてポケモン名・個体値を入力</p><label for="preset">登録プリセット（任意）</label><select id="preset"></select><p class="note" id="presetHint"></p><label for="allSpecies">全ポケモンから選ぶ</label><select id="allSpecies"></select><label for="species">ポケモン名・英語ID（直接入力）</label><input id="species" list="speciesList" value="quagsire" autocomplete="off"><datalist id="speciesList"></datalist>
<div class="actions" role="group" aria-label="登録区分を一括変更"><button id="bulkNormal" class="secondary">すべて通常に変更</button><button id="bulkShadow" class="secondary">すべてシャドウに変更</button><button id="bulkPurified" class="secondary">すべてリトレーンに変更</button><button id="bulkStatusUndo" class="secondary" hidden>区分変更を元に戻す</button></div><p class="note" id="bulkStatusNote">対象：フォーム、または取り込み済みの全種類。区分だけを修正し、個体値・CPは変えません。リトレーン済みの個体値・CPを入力してください。変更後に再計算します。</p>
<label for="ivs">攻撃,防御,HP（1行1体・最大4,096通り）</label><textarea id="ivs" spellcheck="false" placeholder="0,11,12&#10;3,13,8&#10;2,15,13"></textarea><div class="actions"><button id="transferMissing" class="secondary" type="button" hidden>この個体を不足分析へ引き継ぐ</button><div id="reachableEvolutionLinks" class="actions reach-highlight" hidden></div></div></section>
</div></main><aside id="calcDock" class="calc-dock" role="status" aria-live="polite" hidden><div class="calc-dock-head"><div class="calc-dock-title"><span class="calc-dock-spin" aria-hidden="true"></span><span id="calcDockTitle">計算中</span></div><div class="calc-dock-actions"><button id="calcDockCopyError" type="button" class="secondary" hidden>ログをコピー</button><button id="calcDockJump" type="button" class="secondary" hidden>結果へ</button><button id="calcDockCancel" type="button" class="secondary" hidden>中止</button><button id="calcDockClose" type="button" class="secondary" hidden>閉じる</button></div></div><div id="calcDockBar" class="calc-dock-bar indeterminate"><div id="calcDockFill" class="calc-dock-fill"></div></div><div id="calcDockMeta" class="calc-dock-meta"></div><div id="calcDockMsg" class="calc-dock-msg"></div></aside><script>
'use strict';
const el=id=>document.getElementById(id);let calculating=false,stopRequested=false,stopPromise=null,stopError=null;
let importedSingle=null;let credential='',catalog={},cpms=[],presets=[],active=false,runRef=null,lastResult=null,importedJobs=null,batchState=null,metaPending=null,metaWorking=false;let metaState=null,selectedMetaId=null,metaExportWorking=false;let moveCatalog={},readerImportPending=false,readerImportInFlight=false,readerInputText=null,activeSelectionContext=null;
let lastErrorLog='';
function buildErrorLog({messageText='',detail='',apiPath='',status=null}={}){
 const lines=[];
 if(detail)lines.push(String(detail).trim());
 if(!detail||!detail.includes('時刻:'))lines.push('時刻: '+new Date().toISOString());
 if(apiPath)lines.push('API: /app-api/'+apiPath+(status!=null?' (HTTP '+status+')':''));
 else if(status!=null)lines.push('HTTP: '+status);
 if(typeof navigator!=='undefined'&&navigator.onLine===false)lines.push('通信: offline');
 if(!detail&&batchState?.jobs?.length){
  const idx=Math.min(Math.max(0,batchState.index||0),batchState.jobs.length-1),job=batchState.jobs[idx];
  lines.push('位置: '+(idx+1)+' / '+batchState.jobs.length);
  if(job?.candidate){lines.push('対象: '+(job.name||job.candidate.species)+' ('+job.candidate.species+')');}
 }
 if(messageText&&(!detail||!detail.includes(messageText)))lines.push('メッセージ: '+String(messageText).trim());
 return lines.filter(Boolean).join('\n');
}
function syncCancelControls(){
 const paused=serverStatus?.state==='paused';
 const canCancel=(active&&calculating)||paused;
 if(el('cancelRun')){el('cancelRun').hidden=!canCancel;el('cancelRun').disabled=!canCancel||stopRequested;}
 const canClearPaused=!active&&(paused||(!!batchState&&!batchState.server_id));
 if(el('cancelPausedBatch')){el('cancelPausedBatch').hidden=!canClearPaused;el('cancelPausedBatch').disabled=false;}
 if(el('errorLogActions'))el('errorLogActions').hidden=!lastErrorLog&&!canClearPaused;
}
function pausedReasonText(status,fallback){
 const base=status?.error||fallback;
 if(status?.error_detail&&String(status.error_detail).includes('計算版が途中で変わりました')){
  return base+'\n（更新により計算版が変わったため再開できません。「一時停止中の計算を中止」を押すと新しい計算を開始できます）';
 }
 return base;
}
function showErrorLog(logText){
 lastErrorLog=String(logText||'').trim();
 if(el('copyErrorLog')){el('copyErrorLog').hidden=!lastErrorLog;el('copyErrorLog').textContent='エラーログをコピー';}
 if(el('errorLogFallback')){el('errorLogFallback').hidden=true;el('errorLogFallback').value='';}
 if(el('calcDockCopyError'))el('calcDockCopyError').hidden=!lastErrorLog;
 syncCancelControls();
}
function clearErrorLog(){
 lastErrorLog='';
 if(el('copyErrorLog'))el('copyErrorLog').hidden=true;
 if(el('errorLogFallback')){el('errorLogFallback').hidden=true;el('errorLogFallback').value='';}
 if(el('calcDockCopyError'))el('calcDockCopyError').hidden=true;
 syncCancelControls();
}
async function copyErrorLogText(button){
 if(!lastErrorLog)return;
 try{await navigator.clipboard.writeText(lastErrorLog);if(button)button.textContent='コピーしました';}
 catch{
  if(el('errorLogFallback')){el('errorLogFallback').hidden=false;el('errorLogFallback').value=lastErrorLog;el('errorLogFallback').focus?.();el('errorLogFallback').select?.();}
  if(button)button.textContent='下の欄からコピー';
 }
}
if(el('copyErrorLog'))el('copyErrorLog').onclick=()=>copyErrorLogText(el('copyErrorLog'));
if(el('calcDockCopyError'))el('calcDockCopyError').onclick=()=>copyErrorLogText(el('calcDockCopyError'));
function message(s,error=false){const x=el('message');x.hidden=false;x.textContent=s;x.className='status'+(error?' error':'');if(!error)clearErrorLog();}
let appDockState={running:false,startedAt:0,progress:null,serverEta:null,serverAt:0,timer:null};
function fmtDockDur(sec){const s=Math.max(0,Math.round(sec));const m=Math.floor(s/60),r=s%60;return m>0?(m+'分'+String(r).padStart(2,'0')+'秒'):(r+'秒');}
function renderAppDockMeta(){
 const metaEl=el('calcDockMeta');if(!metaEl||!appDockState.running)return;
 const elapsed=(Date.now()-appDockState.startedAt)/1000;
 const parts=[];
 if(appDockState.progress!=null)parts.push(Math.round(appDockState.progress)+'%');
 parts.push('経過 '+fmtDockDur(elapsed));
 let eta=null;
 if(appDockState.serverEta!=null){
  const drift=(Date.now()-appDockState.serverAt)/1000;
  eta=Math.max(1,Math.round(appDockState.serverEta-drift));
 }else if(appDockState.progress!=null&&appDockState.progress>=5&&appDockState.progress<100&&elapsed>=1.5){
  eta=Math.max(1,Math.round(elapsed*(100-appDockState.progress)/appDockState.progress));
 }
 parts.push(eta!=null?'残り 約'+fmtDockDur(eta):'残り時間計算中…');
 metaEl.textContent=parts.join(' ・ ');
}
function appDockStart(title,msg,canCancel=true){
 const d=el('calcDock');if(!d)return;
 clearErrorLog();
 if(appDockState.timer&&typeof clearInterval==='function')clearInterval(appDockState.timer);
 appDockState={running:true,startedAt:Date.now(),progress:null,serverEta:null,serverAt:0,timer:null};
 d.hidden=false;d.className='calc-dock';
 if(el('calcDockTitle'))el('calcDockTitle').textContent=title||'計算中';
 if(el('calcDockMsg'))el('calcDockMsg').textContent=msg||'計算を準備しています…';
 if(el('calcDockBar'))el('calcDockBar').className='calc-dock-bar indeterminate';
 if(el('calcDockFill')?.style)el('calcDockFill').style.width='38%';
 if(el('calcDockCancel')){el('calcDockCancel').hidden=!canCancel;el('calcDockCancel').disabled=false;}
 if(el('calcDockJump'))el('calcDockJump').hidden=true;
 if(el('calcDockClose'))el('calcDockClose').hidden=true;
 renderAppDockMeta();
 if(typeof setInterval==='function')appDockState.timer=setInterval(renderAppDockMeta,1000);
}
function appDockUpdate({progress=null,etaSeconds=null,message:msg=null}={}){
 const d=el('calcDock');if(!d||!appDockState.running)return;
 if(typeof progress==='number'&&Number.isFinite(progress)){
  appDockState.progress=Math.max(0,Math.min(100,progress));
  if(el('calcDockBar'))el('calcDockBar').className='calc-dock-bar';
  if(el('calcDockFill')?.style)el('calcDockFill').style.width=appDockState.progress+'%';
 }
 if(typeof etaSeconds==='number'&&Number.isFinite(etaSeconds)&&etaSeconds>0){
  appDockState.serverEta=etaSeconds;appDockState.serverAt=Date.now();
 }
 if(msg!=null&&el('calcDockMsg'))el('calcDockMsg').textContent=msg;
 renderAppDockMeta();
}
function appDockFinish(ok,title,msg,hasResults=false){
 const d=el('calcDock');
 if(appDockState.timer&&typeof clearInterval==='function'){clearInterval(appDockState.timer);appDockState.timer=null;}
 const elapsed=appDockState.startedAt?((Date.now()-appDockState.startedAt)/1000):0;
 appDockState.running=false;
 if(!d)return;
 d.hidden=false;d.className='calc-dock '+(ok?'done':'error');
 if(el('calcDockTitle'))el('calcDockTitle').textContent=title||(ok?'計算完了':'計算を終了しました');
 if(el('calcDockMsg'))el('calcDockMsg').textContent=msg||'';
 if(el('calcDockBar'))el('calcDockBar').className='calc-dock-bar';
 if(el('calcDockFill')?.style)el('calcDockFill').style.width=ok?'100%':'0%';
 if(el('calcDockMeta'))el('calcDockMeta').textContent=elapsed>=0.1?('所要時間 '+fmtDockDur(elapsed)):'';
 if(el('calcDockCancel'))el('calcDockCancel').hidden=true;
 if(el('calcDockCopyError'))el('calcDockCopyError').hidden=ok||!lastErrorLog;
 if(el('calcDockJump'))el('calcDockJump').hidden=!hasResults;
 if(el('calcDockClose'))el('calcDockClose').hidden=false;
}
if(el('calcDockClose'))el('calcDockClose').onclick=()=>{const d=el('calcDock');if(d)d.hidden=true;};
if(el('calcDockJump'))el('calcDockJump').onclick=()=>{el('results')?.scrollIntoView?.({block:'start'});};
if(el('calcDockCancel'))el('calcDockCancel').onclick=()=>{el('calcDockCancel').disabled=true;el('cancelRun')?.onclick?.();};
const SELECTION_MODE_STORAGE='pvpoke-app-selection-modes-v1';
function readSelectionModes(){
 try{const raw=localStorage.getItem(SELECTION_MODE_STORAGE);if(!raw||raw.length>200000)return Object.create(null);
  const value=JSON.parse(raw),out=Object.create(null);if(!value||typeof value!=='object'||Array.isArray(value))return out;
  for(const [id,mode] of Object.entries(value))if(/^[a-z0-9_]+$/.test(id)&&!['__proto__','constructor','prototype'].includes(id)&&mode==='detailed')out[id]='detailed';return out;
 }catch{return Object.create(null);}
}
let selectionModes=readSelectionModes(),selectionModeLimit=50;
function speciesSelectionMode(id){return selectionModes[id]==='detailed'?'detailed':'simple';}
function selectionModeLabel(id){return speciesSelectionMode(id)==='detailed'?'詳細厳選':'通常厳選';}
function freezeSelectionModes(jobs){return jobs.map(job=>({...job,batch_mode:speciesSelectionMode(job.candidate.species)}));}
const pendingModeSync=new Map();
let modeSyncInFlight=false;
function batchOriginKey(job){
 return JSON.stringify([job?.candidate?.species||'',job?.ivs||'',job?.source_sections||[],job?.source_records||[],job?.pokemon_status??null]);
}
function applyLocalBatchModeUpdate(id,targetMode){
 if(!batchState?.jobs?.length)return {updated:0,requeued:0,dropped:0};
 const cutoff=batchState.index+(active?1:0);
 const prefix=batchState.jobs.slice(0,cutoff);
 let pending=batchState.jobs.slice(cutoff);
 const all=batchState.jobs.map((j,i)=>[i,j]).filter(([,j])=>j?.candidate?.species===id);
 if(!all.length)return {updated:0,requeued:0,dropped:0};
 const byOrigin=new Map();
 for(const [i,j] of all){
  const key=batchOriginKey(j);
  if(!byOrigin.has(key))byOrigin.set(key,[]);
  byOrigin.get(key).push([i,j]);
 }
 let updated=0,requeued=0,dropped=0;
 let nextGroup=Math.max(-1,...batchState.jobs.map(j=>Number.isInteger(j.moveset_group)?j.moveset_group:-1))+1;
 for(const items of byOrigin.values()){
  const groups=new Map(),order=[];
  for(const [i,j] of items){
   const g=j.moveset_group!==undefined?String(j.moveset_group):'__pos_'+i;
   if(!groups.has(g)){groups.set(g,[]);order.push(g);}
   groups.get(g).push([i,j]);
  }
  const latest=groups.get(order[order.length-1]);
  const started=latest.filter(([i])=>i<cutoff),unstarted=latest.filter(([i])=>i>=cutoff);
  if(!started.length){
   const earlier=order.slice(0,-1).reverse().map(k=>groups.get(k)).find(g=>g.every(([i])=>i<cutoff)&&g.every(([,j])=>!j.aborted_group));
   if(earlier&&(earlier[0][1].batch_mode||batchState.batch_mode||'simple')===targetMode){
    const dropSet=new Set(unstarted.map(([,j])=>j));
    pending=pending.filter(j=>!dropSet.has(j));
    dropped+=dropSet.size;
   }else{
    for(const [,j] of unstarted)if((j.batch_mode||batchState.batch_mode||'simple')!==targetMode){j.batch_mode=targetMode;updated++;}
   }
   continue;
  }
  const startedMode=started[0][1].batch_mode||batchState.batch_mode||'simple';
  if(startedMode===targetMode){
   for(const [,j] of unstarted)if((j.batch_mode||batchState.batch_mode||'simple')!==targetMode){j.batch_mode=targetMode;updated++;}
   continue;
  }
  if(unstarted.length){
   for(const [,j] of started)j.aborted_group=true;
   const dropSet=new Set(unstarted.map(([,j])=>j));
   pending=pending.filter(j=>!dropSet.has(j));
  }
  const newGid=latest[0][1].moveset_group!==undefined?nextGroup++:undefined;
  const seenMoves=new Set();
  for(const [,orig] of latest){
   const mk=movesetKey(orig.candidate);
   if(seenMoves.has(mk))continue;
   seenMoves.add(mk);
   const cloned={...orig,candidate:{...orig.candidate},batch_mode:targetMode};
   delete cloned.aborted_group;delete cloned.superseded;
   if(newGid!==undefined)cloned.moveset_group=newGid;
   pending.push(cloned);requeued++;
  }
 }
 batchState.jobs=[...prefix,...pending];
 return {updated,requeued,dropped};
}
async function flushBatchModeSync(){
 if(modeSyncInFlight||!pendingModeSync.size||!batchState?.server_id||!serverBatches)return;
 modeSyncInFlight=true;
 try{
  while(pendingModeSync.size&&batchState?.server_id){
   const payload={};
   for(const [sid,mode] of pendingModeSync){payload[sid]=mode;pendingModeSync.delete(sid);}
   const status=await api('batch-edit',{batch_id:batchState.server_id,species_modes:payload});
   applyServerStatus(status);
   el('selectionModeStatus').textContent='実行中のキューへ設定を反映しました（未着手は更新、着手済みは追加計算します）。';
   if(el('queueNotice'))el('queueNotice').textContent='厳選モードの変更をキューへ反映しました。';
   if(!active&&status.state==='running'&&el('resume')?.onclick)Promise.resolve().then(()=>el('resume').onclick());
  }
 }catch(e){
  el('selectionModeStatus').textContent='実行中キューへの反映に失敗しました：'+e.message;
 }finally{modeSyncInFlight=false;}
}
function syncBatchSelectionMode(id){
 if(!batchState?.jobs?.length)return;
 const targetMode=speciesSelectionMode(id);
 if(batchState.server_id&&serverBatches){
  pendingModeSync.set(id,targetMode);
  flushBatchModeSync();
  return;
 }
 const diff=applyLocalBatchModeUpdate(id,targetMode);
 if(diff.updated||diff.requeued||diff.dropped){
  cacheBatch();
  const groups=batchState.jobs.every(j=>j.moveset_group!==undefined)?batchState.jobs.filter((j,i,a)=>a.findIndex(x=>x.moveset_group===j.moveset_group)===i):batchState.jobs;
  setImportedJobs(groups);
  refreshQueuePreview();
  renderQueueActions();
  el('selectionModeStatus').textContent=diff.requeued?'着手済みのため、新しい条件の再計算を追加しました。':'未着手の計算対象に設定を反映しました。';
 }
}
function setSpeciesSelectionMode(id,detailed){
 if(!Object.hasOwn(catalog,id))return false;
 if(detailed)selectionModes[id]='detailed';else delete selectionModes[id];
 let saved=true;try{localStorage.setItem(SELECTION_MODE_STORAGE,JSON.stringify(selectionModes));}catch{saved=false;}
 el('selectionModeStatus').textContent=saved?'設定を保存しました。次の計算から適用します。':'保存できませんでした。現在の画面では使えますが、再読込すると失われます。';
 refreshQueuePreview();
 syncBatchSelectionMode(id);
 return saved;
}
function queuePreviewText(jobs){
 return jobs.map((job,i)=>{
  const sid=job.candidate.species,registered=enabledMovesets(sid),auto=el('autoMoves').checked;
  const planned=job.moveset_group===undefined?[]:(batchState?.jobs||[]).filter(row=>row.moveset_group===job.moveset_group).map(row=>row.candidate);
  const profiles=planned.length?planned:auto?[job.candidate,...registered]:(registered.length?registered:[job.candidate]);
  const labels=[...new Set(profiles.map(planned.length?moveLabel:configuredMoveLabel))];
  const basis=job.selection_basis?(' ｜ '+job.selection_basis):'';
  const heading=(i+1)+'. '+job.name+'：'+job.candidate_count+'個体 ｜ '+selectionModeLabel(sid)+basis;
  const source=planned.length?'計算に使う技':auto?'指定技（自動比較の候補を追加）':registered.length?'登録技':'入力の技';
  const origins=[...new Set((job.source_records||[]).map(r=>r.species).filter(s=>s&&s!==sid))];
  const originLine=origins.length?['   読み取り元：'+origins.map(s=>catalog[s]?.name_ja||catalog[s]?.name||s).join('、')+'（個体値のみ引き継ぎ）']:[];
  return [heading,...originLine,'   '+source+'：'+labels.join(' ｜ '),...(job.warnings||[])].join('\n');
 }).join('\n\n');
}
let serverBatches=false,serverStatus=null,queueEditing=false;
const queueSelected=new Set();
const durableBatchKey='pvpoke-app-server-batch';
function editableQueueJobs(){
 if(serverStatus&&batchState?.server_id){
  return batchState.jobs.slice(serverStatus.index+(serverStatus.started?1:0));
 }
 return importedJobs||[];
}
function refreshQueuePreview(){
 const preview=importedJobs||[];
 if(preview.length)el('queuePreview').textContent=queuePreviewText(preview);
}
function renderQueueActions(){
 const root=el('queueSpecies');
 if(!root)return;
 const jobs=editableQueueJobs();
 const groups=new Map();
 for(const job of jobs){
  const sid=job.candidate.species;
  const item=groups.get(sid)||{name:job.name,count:0};
  item.count++;
  groups.set(sid,item);
 }
 for(const sid of queueSelected)if(!groups.has(sid))queueSelected.delete(sid);
 root.replaceChildren();
 for(const [sid,item] of groups){
  const label=node('label','',root);
  const check=node('input','',label);
  check.type='checkbox';check.checked=queueSelected.has(sid);
  check.disabled=queueEditing||!serverStatus||serverStatus.cancel_requested;
  check.onchange=()=>{
   if(check.checked)queueSelected.add(sid);else queueSelected.delete(sid);
   el('queueRemove').disabled=!queueSelected.size;
  };
  node('span',' '+item.name+'（未着手 '+item.count+'構成）',label);
 }
 el('queuePanel').hidden=!importedJobs&&!groups.size&&!serverStatus?.can_undo;
 el('queueRemove').disabled=queueEditing||!serverStatus||!queueSelected.size;
 el('queueUndo').hidden=!serverStatus?.can_undo||serverStatus.cancel_requested||serverStatus.state==='cancelled';
 el('queueUndo').disabled=queueEditing;
}
function settingsSpeciesName(id){
 const pokemon=catalog[id],name=pokemon.name_ja||pokemon.name||id;
 return id==='oinkologne'&&catalog.oinkologne_female&&!catalog.oinkologne_male?name+'（'+(pokemon.name_ja?'オス':'Male')+'）':name;
}
function renderSelectionModes(){
 const normalize=value=>String(value||'').normalize('NFKC').toLowerCase().trim();
 const query=normalize(el('selectionModeFilter').value);
 const ids=Object.keys(catalog).filter(id=>[id,settingsSpeciesName(id),catalog[id].name,...(catalog[id].aliases||[])].some(v=>normalize(v).includes(query)))
  .sort((a,b)=>settingsSpeciesName(a).localeCompare(settingsSpeciesName(b),'ja'));
 const rows=el('selectionModeRows');rows.replaceChildren();
 if(!ids.length)node('p','一致するポケモンはありません。',rows,'note');
 for(const id of ids.slice(0,selectionModeLimit)){
  const item=node('div','',rows),row=node('div','',item,'species-mode-row');
  const name=settingsSpeciesName(id),title=node('button',name,row,'species-mode-name');
  title.type='button';title.setAttribute?.('aria-expanded','false');title.setAttribute?.('aria-controls','species-movesets-'+id);
  const state=node('span',selectionModeLabel(id),row,'species-mode-state'),toggle=document.createElement('input');
  toggle.type='checkbox';toggle.id='species-mode-'+id;toggle.checked=speciesSelectionMode(id)==='detailed';
  toggle.setAttribute?.('role','switch');toggle.setAttribute?.('aria-label',name+'の詳細厳選');
  toggle.onchange=()=>{setSpeciesSelectionMode(id,toggle.checked);state.textContent=selectionModeLabel(id);};row.append(toggle);
  const panel=node('div','',item,'species-movesets');panel.id='species-movesets-'+id;panel.hidden=true;
  title.onclick=()=>{
   panel.hidden=!panel.hidden;
   title.setAttribute?.('aria-expanded',String(!panel.hidden));
   if(!panel.hidden)renderSpeciesMovesets(id,panel);
   else panel.replaceChildren();
  };
 }
 el('selectionModeMore').hidden=ids.length<=selectionModeLimit;
}
const rankingQuotaStorageName='pokemoniv-ranking-quota-v1';
const defaultRankingQuotaBands=[[95,4],[90,3],[80,2],[70,1],[0,0]];
function readRankingQuota(){
 try {return JSON.parse(localStorage.getItem(rankingQuotaStorageName)||'null');} catch {return null;}
}
function showRankingQuotaSettings(){
 const settings=readRankingQuota();
 el('rankingQuotaEnabled').checked=settings?.enabled===true;
 el('rankingQuotaBands').value=(settings?.bands||defaultRankingQuotaBands).map(([a,b])=>a+':'+b).join('\n');
 el('rankingQuotaOverrides').value=Object.entries(settings?.overrides||{}).map(([a,b])=>a+':'+b).join('\n');
 el('rankingQuotaStatus').textContent='';
}
function parseRankingQuotaSettings(){
 const lines=value=>value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
 const bands=lines(el('rankingQuotaBands').value).map(line=>{
  const match=line.match(/^(\d+(?:\.\d+)?)\s*:\s*(\d+)$/);
  if(!match)throw Error('確保枠は「95:4」のように入力してください。');
  return [Number(match[1]),Number(match[2])];
 });
 if(!bands.length||bands.length>12||bands.at(-1)[0]!==0||
    bands.some(([score,n],i)=>score>100||n>20||(i>0&&(bands[i-1][0]<=score||bands[i-1][1]<n))))
  throw Error('最低スコアは100〜0の降順、確保数は0〜20、最下段は0点で入力してください。');
 const overrides=Object.create(null);
 for(const line of lines(el('rankingQuotaOverrides').value)){
  const match=line.match(/^([a-z0-9_]{1,80})\s*:\s*(\d+)$/);
  if(!match||!Object.hasOwn(catalog,match[1])||Number(match[2])>20||Object.hasOwn(overrides,match[1]))
   throw Error('上書きは重複のないポケモンIDと0〜20の組み合わせにしてください。');
  overrides[match[1]]=Number(match[2]);
 }
 if(Object.keys(overrides).length>500)throw Error('個別設定は500件までです。');
 return {enabled:el('rankingQuotaEnabled').checked,bands,overrides};
}
if(el('rankingQuotaSave'))el('rankingQuotaSave').onclick=()=>{
 try{
  localStorage.setItem(rankingQuotaStorageName,JSON.stringify(parseRankingQuotaSettings()));
  el('rankingQuotaStatus').textContent='保存済み。次の厳選で使います。';
 }catch(e){el('rankingQuotaStatus').textContent=e.message;}
};
el('selectionSettingsOpen').onclick=()=>{if(el('rankingQuotaEnabled'))showRankingQuotaSettings();updateBatchNotifySettings();el('selectionSettings').hidden=false;el('selectionSettings').showModal?.();el('selectionSettingsOpen').setAttribute?.('aria-expanded','true');selectionModeLimit=50;renderSelectionModes();el('selectionModeFilter').focus?.();};
el('selectionSettingsClose').onclick=()=>{el('selectionSettings').close?.();el('selectionSettings').hidden=true;el('selectionSettingsOpen').setAttribute?.('aria-expanded','false');el('selectionSettingsOpen').focus?.();};
el('selectionSettings').oncancel=()=>{el('selectionSettings').hidden=true;el('selectionSettingsOpen').setAttribute?.('aria-expanded','false');};
el('selectionModeFilter').oninput=()=>{selectionModeLimit=50;renderSelectionModes();};
el('selectionModeMore').onclick=()=>{selectionModeLimit+=50;renderSelectionModes();};
function calculationRequestId(){return 'web-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)+'-'+Math.random().toString(36).slice(2);}
const retryableReads=new Set(['catalog','result','meta-presets','meta-preset-export','meta-status','meta-preview','low-score','import']);
async function api(path,data={}){
 const payload=path==='run'?{...data,request_id:data.request_id||calculationRequestId()}:data;
 const safe=retryableReads.has(path)||(['run','batch-start'].includes(path)&&!!payload.request_id);
 for(let attempt=0;;attempt++){
  const headers={'Content-Type':'application/json'};if(credential)headers.Authorization='Bearer '+credential;
  const controller=typeof AbortController!=='undefined'?new AbortController():null;
  const timer=controller?setTimeout(()=>controller.abort(),45000):null;
  try{
   const r=await fetch('/app-api/'+path,{method:'POST',credentials:'same-origin',headers,body:JSON.stringify(payload),...(controller?{signal:controller.signal}:{})});
   if(r.status===401){const e=Error('ログインの有効期限が切れました。接続キーで再接続してください。');e.status=401;e.apiPath=path;throw e;}
   let out;try{out=await r.json();}catch{const e=Error('応答の途中で通信が切れました');e.transient=true;e.status=r.status;e.apiPath=path;throw e;}
   if(!r.ok){const e=Error(out.error||'通信エラー');e.status=r.status;e.apiPath=path;e.transient=[408,429,500,502,503,504].includes(r.status);throw e;}
   return out;
  }catch(e){
   // Fetch/timeout may have no HTTP response; include only the internal route.
   if(e && typeof e==='object' && !e.apiPath && /^[a-z0-9-]+$/.test(path)) e.apiPath=path;
   const temporary=e.transient||e.name==='TypeError'||e.name==='AbortError'||/failed to fetch|network|fetch failed/i.test(e.message);
   if(!safe||!temporary||attempt>=(path==='batch-start'?1:5))throw e;
   if(calculating)message('通信を再接続しています（'+(attempt+1)+' / 5）。完了済みの結果と実行中の計算は保持しています。');
   await new Promise(resolve=>typeof setTimeout==='function'?setTimeout(resolve,Math.min(5000,750*2**attempt)):resolve());
  }finally{if(timer!==null)clearTimeout(timer);}
 }
}
// Keep the legacy cleanup tool accessible by explicit URL only.
// The ordinary IV selection screen no longer advertises low-score cleanup.
function updateLowScorePanelVisibility(){
 el('lowScorePanel').hidden=new URLSearchParams(location.search||'').get('tool')!=='low-score';
}
let lowScoreResults=null;
async function loadLowScores(){
 const button=el('lowSearchRun');button.disabled=true;button.textContent='確認中…';
 try{
  const allSpecies=el('lowAllSpecies')?.checked===true;
  const result=await api('low-score',{mode:el('lowMode').value,threshold:Number(el('lowThreshold').value),exclude_favorites:el('lowExcludeFavorites').checked,all_species_mode:allSpecies});
  lowScoreResults=result;
  el('lowScoreSummary').textContent=(result.all_species_mode?'【全種モード：70点除外なし】 ':'')+'保存データ '+result.source_date+' / 評価済みの対象 '+result.selected_count+'件 / 検索可能 '+result.searchable_count+'件（内部検索式 '+result.queries.length+'個） / 未掲載・要確認 '+(result.unranked_review_count||0)+'種類。';
  const why=result.exclusion_reasons||{};
  el('lowExclusionSummary').textContent='対象から保護・除外した理由：他の実戦役割で70点以上 '+(why.specialist_preserved||0)+'件 / メガGL 70点OR・未取得保護 '+(why.mega_gl_preserved||0)+'件（'+((result.mega_gl_ranking_status==='verified')?'メガGL取得済':'メガGL未取得')+'） / 進化先が高スコア・未評価 '+(why.evolution_protected||0)+'件 / 姿・英語名の検索が不確実 '+(why.form_or_name_unsearchable||0)+'件 / 未掲載で低評価を確認できない '+(why.unranked_not_verified||0)+'種類 / 未掲載で進化先に高評価あり '+(why.unranked_strong_evolution||0)+'種類 / 未掲載で姿・名前を区別できない '+(why.unranked_uncertain_form_or_name||0)+'種類。未掲載候補は低スコア確定ではありません。';
  el('lowEvolutionProtected').hidden=!result.evolution_protected_count;
  el('lowEvolutionNames').textContent=(result.evolution_protected||[]).map(x=>x.name+' → '+x.evolves_to.join('、')+'：'+x.reason).join('\n');
  el('lowManual').hidden=!result.manual_review_count;
  el('lowManualNames').textContent=(result.manual_review||[]).map(x=>x.name+'（総合'+x.overall+'）：'+x.reason).join('\n');
  el('lowUnrankedReview').hidden=!(result.unranked_review_count>0);
  el('lowUnrankedNames').textContent=(result.unranked_review||[]).map(x=>x.name+'（No.'+x.dex+'）→ '+x.evolves_to.join('、')+'：'+x.reason).join('\n');
 }catch(e){el('lowScoreSummary').textContent='判定理由を取得できませんでした：'+e.message;}
 finally{button.disabled=false;button.textContent='判定理由を確認';}
}
el('lowSearchRun').onclick=()=>loadLowScores();
el('lowExcludeFavorites').onchange=()=>loadLowScores();
if(el('lowAllSpecies'))el('lowAllSpecies').onchange=()=>loadLowScores();
function option(select,values,selected,label=v=>v){select.replaceChildren();for(const v of values){const o=document.createElement('option');o.value=v;o.textContent=label(v);select.append(o);}if(values.includes(selected))select.value=selected;}
function fillMoveFields(sid,row,[fast,charged1,charged2],label){
 const p=catalog[sid]||{},charges=p.chargedMoves||[];
 option(fast,p.fastMoves||[],row.fast,label);
 option(charged1,charges,row.charged1,label);
 option(charged2,charges,row.charged2,label);
 if(charged1.value===charged2.value){
  const alternative=charges.find(move=>move!==charged1.value);
  if(alternative)charged2.value=alternative;
 }
}
function isMegaSpeciesId(sid){const p=catalog[sid]||{};return /_(mega|primal)(?:_[xy])?$/.test(sid)||(p.tags||[]).includes('mega');}
const extraChargedLabel='追加ゲージ技（3つ目）';
function extraChargedName(id){
 const move=moveCatalog[id];
 if(id.endsWith('_PLUS')){
  const ja=move?.name_ja||moveCatalog[id.slice(0,-5)]?.name_ja;
  if(ja)return /[+＋]$/.test(ja)?ja:ja+'＋';
 }
 return move?.name_ja||move?.name||id;
}
function extraChargedMoves({species,charged1,charged2}){
 const extra=catalog[species]?.extraChargedMoves;
 return isMegaSpeciesId(species)&&Array.isArray(extra)?extra.filter(id=>id!==charged1&&id!==charged2):[];
}
function defaultExtraChargedMove(candidate){
 const extra=extraChargedMoves(candidate),preferred=catalog[candidate.species]?.default_moves?.charged3;
 return extra.includes(preferred)?preferred:extra.length===1?extra[0]:'';
}
function fillExtraChargedMove(select,candidate){
 const extra=extraChargedMoves(candidate),selected=candidate.charged3??defaultExtraChargedMove(candidate);
 option(select,['',...extra],extra.includes(selected)?selected:'',id=>id?extraChargedName(id):'なし');
}
function updateExtraChargedMoveSummary(){
 const summary=el('moveSettingsSummary'),select=el('charged3');
 if(!summary)return;
 const move=select?.value;
 summary.textContent=el('charged3Wrap')?.hidden||importedJobs?'技の設定':
  '技の設定｜'+extraChargedLabel+'：'+(move?extraChargedName(move):'なし');
}
function defaultMegaLevel(sid){
 const entry=catalog[sid]||{};
 return entry.default_mega_level??((entry.tags||[]).includes('supermega')?4:3);
}
function isShadowSpeciesId(sid){return /_shadow$/.test(String(sid||''));}
function parseIvsText(text){
 const parts=String(text||'').split(/[,\s/]+/).map(x=>x.trim()).filter(Boolean);
 if(parts.length!==3)return null;
 const nums=parts.map(Number);
 if(!nums.every(n=>Number.isInteger(n)&&n>=0&&n<=15))return null;
 return {attack:nums[0],defense:nums[1],hp:nums[2]};
}
function cpmForLevel(lvl){
 if(!Array.isArray(cpms)||!cpms.length)return null;
 const doubled=Math.round(Number(lvl)*2);
 if(!Number.isFinite(doubled)||Math.abs(Number(lvl)*2-doubled)>1e-6||doubled<2)return null;
 const idx=doubled-2;
 return idx>=0&&idx<cpms.length?Number(cpms[idx]):null;
}
function computeCpForSpecies(sid,ivsObj,lvl){
 const stats=catalog[sid]?.baseStats,cpm=cpmForLevel(lvl);
 if(!stats||cpm==null||!ivsObj)return null;
 const atk=Number(stats.atk)+Number(ivsObj.attack);
 const def=Number(stats.def)+Number(ivsObj.defense);
 const hp=Number(stats.hp)+Number(ivsObj.hp);
 if(![atk,def,hp].every(Number.isFinite))return null;
 return Math.max(10,Math.floor((atk*Math.sqrt(def)*Math.sqrt(hp)*(cpm**2))/10));
}
function maxLevelForCap(sid,ivsObj,cpCap=1500,maxLvl=50){
 if(!catalog[sid]?.baseStats||!Array.isArray(cpms)||!cpms.length||!ivsObj)return null;
 const top=Math.min(Math.round(maxLvl*2),cpms.length+1);
 for(let d=top;d>=2;d--){
  const lvl=d/2;
  const cp=computeCpForSpecies(sid,ivsObj,lvl);
  if(cp!=null&&cp<=cpCap)return {level:lvl,cp};
 }
 return null;
}
function computeMegaSuperMaxComparison(sid,ivsStr){
 const ivsObj=parseIvsText(ivsStr);
 if(!ivsObj||!catalog[sid]?.baseStats||!Array.isArray(cpms)||!cpms.length)return null;
 const halfRuns=[[200,1,0,4],[400,1,0,4],[600,1,0,4],[800,1,0,4],[1000,1,0,4],[1300,2,0,4],[1600,2,0,4],[1900,2,0,4],[2200,2,0,4],[2500,2,0,4],[3000,3,0,4],[3500,3,0,4],[4000,3,0,2],[4000,4,0,2],[4500,4,0,4],[5000,4,0,4],[6000,6,0,4],[7000,8,0,4],[8000,10,0,4],[9000,12,0,4],[10000,15,0,2],[10000,0,10,2],[11000,0,10,2],[11000,0,12,2],[12000,0,12,2],[12000,0,15,2],[13000,0,15,2],[13000,0,17,2],[14000,0,17,2],[14000,0,20,2],[15000,0,20,2]];
 const halfCosts=[];for(const [d,c,x,n] of halfRuns)for(let k=0;k<n;k++)halfCosts.push([d,c,x]);
 const costBetween=(cur,tgt)=>{const c2=Math.round(cur*2),t2=Math.min(100,Math.round(tgt*2));let stardust=0,candy=0,candy_xl=0;for(let h=c2;h<t2;h++){const r=halfCosts[h-2];if(r){stardust+=r[0];candy+=r[1];candy_xl+=r[2];}}return {paid_target_level:t2/2,stardust,candy,candy_xl};};
 const perfectIvs={attack:15,defense:15,hp:15};
 const cap=maxLevelForCap(sid,ivsObj,1500,50);
 const cp50=computeCpForSpecies(sid,ivsObj,50.0);
 const cp51=computeCpForSpecies(sid,ivsObj,51.0);
 const cp52=computeCpForSpecies(sid,ivsObj,52.0);
 const maxCp50=computeCpForSpecies(sid,perfectIvs,50.0);
 const maxCp51=computeCpForSpecies(sid,perfectIvs,51.0);
 const maxCp52=computeCpForSpecies(sid,perfectIvs,52.0);
 const ratio50=cp50!=null&&maxCp50?((cp50/maxCp50)*100).toFixed(1):null;
 const ratio51=cp51!=null&&maxCp51?((cp51/maxCp51)*100).toFixed(1):null;
 const ratio52=cp52!=null&&maxCp52?((cp52/maxCp52)*100).toFixed(1):null;
 const maxBase=costBetween(40,50);
 let capCost=null;
 if(cap){
  const refStart=cap.level>40?40:1;
  const base=costBetween(refStart,cap.level);
  const h1=costBetween(refStart,Math.max(1,cap.level-2));
  const h2=costBetween(refStart,Math.max(1,cap.level-3));
  capCost={
   refStart,
   base,
   h1:{...h1,xlDiff:h1.candy_xl-base.candy_xl,dustDiff:h1.stardust-base.stardust,candyDiff:h1.candy-base.candy},
   h2:{...h2,xlDiff:h2.candy_xl-base.candy_xl,dustDiff:h2.stardust-base.stardust,candyDiff:h2.candy-base.candy}
  };
 }
 return {sid,ivs:ivsStr,cap,cp50,cp51,cp52,maxCp50,maxCp51,maxCp52,ratio50,ratio51,ratio52,costComparison:{maxBase,cap:capCost}};
}
function discoverReachableForms(sid){
 const p=catalog[sid];
 if(!sid||!p)return {owned_species_id:sid,evolutions:[],mega_forms:[]};
 const isMega=isMegaSpeciesId(sid), isShadow=isShadowSpeciesId(sid);
 const reverseParents=new Map();
 for(const [candId,row] of Object.entries(catalog)){
  const parent=row?.family?.parent;
  if(typeof parent==='string'){
   if(!reverseParents.has(parent))reverseParents.set(parent,[]);
   reverseParents.get(parent).push(candId);
  }
 }
 const visited=new Set([sid]), queue=isMega?[]:[sid], evolutions=[];
 while(queue.length){
  const cur=queue.shift();
  const row=catalog[cur];
  const children=[...(Array.isArray(row?.family?.evolutions)?row.family.evolutions:[]), ...(reverseParents.get(cur)||[])];
  for(const child of children){
   if(typeof child!=='string'||visited.has(child)||!catalog[child]||isMegaSpeciesId(child)||isShadowSpeciesId(child)!==isShadow)continue;
   visited.add(child);evolutions.push(child);queue.push(child);
  }
 }
 const mega_forms=[];
 if(!isShadow&&!isMega){
  const eligibleBases=new Set([sid,...evolutions]);
  for(const candId of Object.keys(catalog).sort()){
   if(!isMegaSpeciesId(candId))continue;
   const base=candId.replace(/_(mega|primal)(?:_[xy])?$/,'');
   if(eligibleBases.has(base))mega_forms.push(candId);
  }
 }
 return {owned_species_id:sid,evolutions,mega_forms};
}
function defaultMovesForSpecies(sid,preferred){
 const p=catalog[sid]||{};
 const fastPool=Array.isArray(p.fastMoves)?p.fastMoves:[];
 const chargePool=Array.isArray(p.chargedMoves)?p.chargedMoves:[];
 const def=p.default_moves||{};
 const fast=preferred&&fastPool.includes(preferred.fast)?preferred.fast:(fastPool.includes(def.fast)?def.fast:fastPool[0]);
 const c1=preferred&&chargePool.includes(preferred.charged1)?preferred.charged1:(chargePool.includes(def.charged1)?def.charged1:chargePool[0]);
 let c2=preferred&&preferred.charged2!==c1&&chargePool.includes(preferred.charged2)?preferred.charged2:(def.charged2&&def.charged2!==c1&&chargePool.includes(def.charged2)?def.charged2:chargePool.find(m=>m!==c1));
 return (fast&&c1&&c2&&c1!==c2)?{fast,charged:[c1,c2]}:null;
}
function readSingleTransferIvs(){
 const lines=el('ivs').value.trim().split(/\r?\n/).filter(Boolean);
 if(lines.length!==1)return null;
 const matched=lines[0].trim().match(/^(\d{1,2})\s*[,/]\s*(\d{1,2})\s*[,/]\s*(\d{1,2})$/);
 if(!matched)return null;
 const values=matched.slice(1).map(Number);
 return values.every(v=>v>=0&&v<=15)?{attack:values[0],defense:values[1],hp:values[2]}:null;
}
function transferToMissingAnalysis(targetSid,ownedSid=null,preferredMoves=null){
 const current=currentCandidate();
 const moveset=targetSid===current.species&&current.fast&&current.charged1&&current.charged2&&current.charged1!==current.charged2
  ?{fast:current.fast,charged:[current.charged1,current.charged2]}
  :defaultMovesForSpecies(targetSid,preferredMoves);
 if(!catalog[targetSid]||!moveset){message('不足分析へ送る種族と技を正しく指定してください。',true);return false;}
 const transfer={schema:'missing-reference-transfer-v1',species_id:targetSid,moves:moveset};
 if(ownedSid&&ownedSid!==targetSid)transfer.owned_species_id=ownedSid;
 if(isMegaSpeciesId(targetSid)){
  transfer.mega_level=(targetSid===current.species&&current.mega_level)?current.mega_level:defaultMegaLevel(targetSid);
  if(targetSid===current.species&&current.charged3)transfer.charged3=current.charged3;
 }
 const ivs=readSingleTransferIvs();
 if(ivs)transfer.ivs=ivs;
 try{
  sessionStorage.setItem('pokemoniv:missing-reference-transfer-v1',JSON.stringify(transfer));
  location.assign('/app/missing');
  return true;
 }catch{message('対面条件の一時保存に失敗しました。',true);return false;}
}
function renderReachableEvolutionLinks(sid,container=el('reachableEvolutionLinks'),ownedSid=sid){
 if(!container)return;
 container.replaceChildren();
 const canMissing=!!document.querySelector?.('.quick-nav a[href="/app/missing"]');
 const reachable=discoverReachableForms(ownedSid);
 const targets=[...reachable.evolutions,...reachable.mega_forms];
 if(!canMissing||!targets.length){container.hidden=true;return;}
 container.hidden=false;
 const ownedName=catalog[ownedSid]?.name_ja||catalog[ownedSid]?.name||ownedSid;
 node('span','到達可能な進化先・メガ候補（所持形態: '+ownedName+' と区別）：',container,'note');
 for(const target of targets){
  const tName=catalog[target]?.name_ja||catalog[target]?.name||target;
  const b=node('button','不足分析で '+tName+' を評価',container,'secondary');
  b.type='button';
  b.onclick=()=>transferToMissingAnalysis(target,ownedSid);
 }
}
function moves(row={},sid=el('species').value){
 const p=catalog[sid]||{};
 const hasExplicit=Boolean(row&&row.fast&&row.charged1&&row.charged2);
 const shared=!hasExplicit?((typeof enabledMovesets==='function'?enabledMovesets(sid)[0]:null)||p.default_moves||null):null;
 const effectiveRow=shared?{...shared,...row}:(row||{});
 fillMoveFields(sid,effectiveRow,['fast','charged1','charged2'].map(el));
 const isMega=isMegaSpeciesId(sid);
 const megaBox=el('megaMoveSettings'),megaSel=el('megaLevel'),c3Wrap=el('charged3Wrap'),c3Sel=el('charged3');
 const smWrap=el('superMaxHypothesisWrap'),smSel=el('superMaxHypothesis');
 if(megaBox&&megaSel){
  megaBox.hidden=!isMega;
  if(isMega)megaSel.value=String(effectiveRow.mega_level??defaultMegaLevel(sid));
 }
 if(smWrap&&smSel){
  smWrap.hidden=!(isMega&&megaSel?.value==='4');
  if(!isMega||megaSel?.value!=='4')smSel.value='none';
 }
 if(c3Wrap&&c3Sel){
  c3Wrap.hidden=!(isMega&&p.extraChargedMoves?.length);
  fillExtraChargedMove(c3Sel,{species:sid,charged1:el('charged1').value,charged2:el('charged2').value,charged3:effectiveRow.charged3});
  updateExtraChargedMoveSummary();
 }
 if(typeof renderReachableEvolutionLinks==='function')renderReachableEvolutionLinks(sid);
}
function presetKey(p){return p.key||[p.species,p.fast,p.charged1,p.charged2].join('|');}
let currentLevelOverride=null;
function currentCandidate(){
 const out={species:el('species').value.trim(),fast:el('fast').value,charged1:el('charged1').value,charged2:el('charged2').value};
 const megaBox=el('megaMoveSettings'),megaSel=el('megaLevel'),c3Wrap=el('charged3Wrap'),c3Sel=el('charged3');
 if(megaBox&&!megaBox.hidden&&megaSel?.value)out.mega_level=Number(megaSel.value);
 if(c3Wrap&&!c3Wrap.hidden&&c3Sel)out.charged3=c3Sel.value;
 const lvl=(typeof currentLevelOverride!=='undefined'&&currentLevelOverride!=null)?currentLevelOverride:((typeof importedSingle!=='undefined'&&importedSingle?.candidate?.species===out.species)?importedSingle?.candidate?.level_override:null);
 if(typeof lvl==='number'&&Number.isFinite(lvl))out.level_override=lvl;
 return out;
}
const transferMissing=el('transferMissing');
transferMissing.hidden=!document.querySelector?.('.quick-nav a[href="/app/missing"]');
transferMissing.onclick=()=>{
 const current=currentCandidate();
 transferToMissingAnalysis(current.species,null,current);
};
function setCandidate(p){inputPokemonStatus=null;currentLevelOverride=(typeof p?.level_override==='number'&&Number.isFinite(p.level_override))?p.level_override:null;el('species').value=p.species;el('allSpecies').value=p.species;moves(p);const found=presets.find(x=>['species','fast','charged1','charged2'].every(k=>x[k]===p[k]));el('preset').value=found?presetKey(found):'';}
function setPreset(){const p=presets.find(x=>presetKey(x)===el('preset').value);if(p)setCandidate(p);}
function resolveTypedSpecies(){const raw=el('species').value.normalize('NFKC').trim().toLowerCase();if(['gourgeist','pumpkaboo','パンプジン','バケッチャ'].includes(raw)){message('このポケモンはサイズごとに能力が異なります。こだましゅ/XS、ちゅうだましゅ/通常、おおだましゅ/XL、ギガだましゅ/XXLを指定してください。',true);return;}const found=Object.entries(catalog).filter(([sid,p])=>[sid,p.name,p.name_ja,...(p.aliases||[])].some(x=>x&&String(x).normalize('NFKC').trim().toLowerCase()===raw));if(found.length===1)el('species').value=found[0][0];else if(found.length>1)message('複数のフォルムが一致しました。サイズやフォルムを指定してください。',true);}

function setBusy(value){active=value;for(const id of ['bulkNormal','bulkShadow','bulkPurified','bulkStatusUndo'])el(id).disabled=value;for(const id of ['run','resume','disconnect','importInput','singleForm','includeSaved','forceRecalculate','autoMoves','moveStrategy','moveThreshold','fast','charged1','charged2'])el(id).disabled=value;for(const id of ['preset','allSpecies','species','ivs'])el(id).disabled=value||!!importedJobs;el('metaFile').disabled=value;el('metaApply').disabled=value||!metaPending||metaWorking;el('run').textContent=value?'計算を確認中…':'計算して結果を表示';syncCancelControls();if(!el('selectionSettings').hidden)renderSelectionModes();syncMetaControls();if(!value&&readerImportPending&&!readerImportInFlight&&!batchState)Promise.resolve().then(autoImportReader);}
function node(tag,text,parent,cls=''){const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;parent.append(n);return n;}
async function copy(text,button){try{await navigator.clipboard.writeText(text);button.textContent='コピーしました';}catch{const root=el('message');message('コピーできませんでした。下の欄から選択してコピーしてください。',true);const area=node('textarea',text,root);area.value=text;area.readOnly=true;area.focus();area.select();}}
// Result labels are resolved against the active catalog, including form names.
let nameEntries=[],displayedResults=[],opponentLabels=new Map(),nicknameBindings=[];
function prepareLabels(){opponentLabels.clear();nameEntries=Object.entries(catalog).map(([sid,p])=>({sid,...p})).sort((a,b)=>(b.name||'').length-(a.name||'').length);}
function opponentLabel(value){const text=String(value||'');if(opponentLabels.has(text))return opponentLabels.get(text);const found=nameEntries.find(p=>p.name&&(text===p.name||text.startsWith(p.name+' ')));const label=found?{name:found.name_ja||found.name,code:found.nickname_code||null,sid:found.sid,detail:text.slice(found.name.length)}:{name:text,code:null,detail:''};opponentLabels.set(text,label);return label;}
function shieldCode(shield){return {s0:'00',s1:'11',s2:'22',i0y1:'01',i0y2:'02',i1y2:'12'}[shield]||'';}
function conditionLabel(e){const code=shieldCode(e.shield);const mode={default:'標準IV',rank1:'SCP1位IV',attack:'攻撃重視IV',defense:'防御重視IV'}[e.mode]||e.mode;return mode+'・'+(code?'自分シールド'+code[0]+' / 相手'+code[1]:e.shield);}
function outcome(e){return e.rating>500?'勝ち':e.rating===500?'引き分け':'負け';}
function evidenceText(e){const label=opponentLabel(e.opponent);return label.name+label.detail+'｜'+conditionLabel(e)+'｜'+outcome(e)+'・Rating '+e.rating+'（他候補の最高 '+(e.next_best??'比較なし')+'）';}
function matchupNames(row,win){return [...new Set((row.evidence||[]).filter(e=>win?e.rating>500:e.rating===500).map(e=>opponentLabel(e.opponent).name))];}
function primaryEvidence(row){return (row.evidence||[]).find(e=>e.rating>500)||(row.evidence||[])[0];}
function summaryEvidence(row){
 const seen=new Set(),summary=[];
 // Evidence is already ordered by focus, uniqueness and shield relevance.
 for(const e of row.evidence||[]){
  if(e.rating<500)continue;
  const name=opponentLabel(e.opponent).name;
  if(seen.has(name))continue;
  seen.add(name);summary.push(e);
  if(summary.length===3)break;
 }
 return summary;
}
// Check assembled nicknames as well as individual codes; reject unknown patterns.
const blockedNickname=/(anal|ass|bitch|cunt|dick|fuck|nazi|porn|sex|shit|slut)/i;
function validNickname(t){return t.length<=12&&/^[A-Za-z0-9><=]+$/.test(t)&&!blockedNickname.test(t.replace(/[^A-Za-z]/g,''));}
function codeChoices(sid,width){
 const name=String(sid||'').split('_')[0].replace(/[^A-Za-z]/g,'');
 const seed=String(catalog[sid]?.nickname_code||'').replace(/[^A-Za-z0-9]/g,'')||name;
 if(!seed||width<1)return [];
 const opts=[seed.slice(0,width),name.slice(0,width),
  seed[0]+seed.slice(1).slice(-Math.max(0,width-1)),
  name[0]+name.slice(1).slice(-Math.max(0,width-1)),
  seed[0]+seed.slice(2,2+width-1),name[0]+name.slice(2,2+width-1)];
 return [...new Set(opts.filter(x=>x.length>=Math.min(2,width)&&x.length<=width&&/^[A-Za-z0-9]+$/.test(x)))];
}
function nicknameMembers(result,row,ivs){
 const members=[{result,row,sid:result.candidate.species}];
 const sections=result.source_sections||[];
 if(!sections.length)return members;
 for(const other of displayedResults){
  if(other===result||other.candidate?.species===result.candidate.species||
   (isGourgeist(result.candidate.species)&&isGourgeist(other.candidate?.species))||
   !(other.source_sections||[]).some(x=>sections.includes(x)))continue;
  const match=(other.selection?.recommendations||[]).find(r=>
   r.ivs===ivs||(r.equivalent_candidates||[]).some(x=>x.ivs===ivs));
  if(match)members.push({result:other,row:match,sid:other.candidate.species});
 }
 members.sort((a,b)=>displayedResults.indexOf(a.result)-displayedResults.indexOf(b.result));
 return members;
}
function nicknameGrade(row){
 const grade=String(row.grade||'')[0];
 return grade==='S'||grade==='A'?grade:'';
}
function nicknameSpecies(sid){return catalog[sid]?.name_ja||catalog[sid]?.name||sid;}
const NICKNAME_SETTINGS_KEY='pvpoke-app-nickname-v1';
function readNicknameSettings(){
 try{
  const parsed=JSON.parse(localStorage.getItem(NICKNAME_SETTINGS_KEY)||'{}');
  return {grade:parsed?.grade===true,opponent:parsed?.opponent===true};
 }catch{return {grade:false,opponent:false};}
}
let nicknameSettings=readNicknameSettings();
function setNicknameSettings(settings){
 nicknameSettings={grade:settings.grade===true,opponent:settings.opponent===true};
 try{localStorage.setItem(NICKNAME_SETTINGS_KEY,JSON.stringify(nicknameSettings));}catch{}
 refreshNicknames();
 if(el('allCopyActions'))updateAllCopy();
}
for(const [id,key] of [['nicknameIncludeGrade','grade'],['nicknameIncludeOpponent','opponent']]){
 const input=el(id);input.checked=nicknameSettings[key];
 input.onchange=()=>setNicknameSettings({...nicknameSettings,[key]:input.checked});
}
function nicknameFor(result,row,ivs=row.ivs,ownedSpecies=null,settings=nicknameSettings){
 if(!/^(?:[0-9]|1[0-5])\/(?:[0-9]|1[0-5])\/(?:[0-9]|1[0-5])$/.test(ivs||''))return null;
 const members=nicknameMembers(result,row,ivs);
 const sources=[...new Set(members.flatMap(m=>(m.result.source_records||[])
  .filter(r=>r.ivs===ivs&&r.species).map(r=>r.species)))];
 const sid=ownedSpecies||(sources.length===1?sources[0]:null)||
  members.map(m=>m.sid).sort()[0];
 const ivCode=ivs.split('/').map(value=>Number(value).toString(16).toUpperCase()).join('');
 const grade=settings.grade?members.map(m=>nicknameGrade(m.row)).sort().at(-1)||'':'';
 const wins=settings.opponent?members.flatMap(m=>(m.row.evidence||[])
  .filter(e=>Number.isFinite(e.rating)&&e.rating>500&&opponentLabel(e.opponent).sid))
  .sort((a,b)=>b.rating-a.rating||String(a.opponent).localeCompare(String(b.opponent))):[];
 for(const code of [...codeChoices(sid,4),...codeChoices(sid,3),'IV']){
  const base=code+ivCode;
  if(!validNickname(base))continue;
  const prefix=grade&&validNickname(grade+base)?grade:'';
  const best=wins[0], opponent=best?opponentLabel(best.opponent):null;
  const text=prefix+base;
  const capacity=12-text.length-1;
  const suffix=opponent&&capacity>0?codeChoices(opponent.sid,Math.min(3,capacity))
   .map(name=>'>'+name).find(part=>validNickname(text+part))||'':'';
  return {text:text+suffix,description:nicknameSpecies(sid)+' / 個体値 '+ivs+
   (prefix?' / 評価 '+prefix:'')+(suffix?' / 有利相手 '+opponent.name+'（Rating '+best.rating+'）':'')};
 }
 return null;
}
// Source records describe the physical Pokemon before powering up/evolving.
// Repair old saved selection results too, without changing the source CP or IV.
// New server-generated searches already use &alola / &galar / &hisui / &paldea.
function normalizedRegionalSearch(search){
 if(typeof search!=='string')return search;
 const terms={alolan:'alola',galarian:'galar',hisuian:'hisui',paldean:'paldea'};
 search=search.replace(/^Nidoran\s*(?:\(\s*(Female|Male)\s*\)|([♀♂])|(?:_|\s+)(Female|Male))(?=&|$)/i,(_,a,b,c)=>'Nidoran&'+(['female','♀'].includes((a||b||c).toLowerCase())?'female':'male'));
 return search.replace(/^(?:669|flab(?:é|e\u0301|e)b(?:é|e\u0301|e))(?=&|$)/i,'Flabébé').replace(/^(.+?)\s*\(\s*(Alolan|Galarian|Hisuian|Paldean)\s*\)(?:\s*\(\s*Shadow\s*\))?(?=&|$)/i,
  (_match,base,adjective)=>base.trim()+'&'+terms[adjective.toLowerCase()]);
}
function statusSearch(search,status){
 if(!status)return normalizedRegionalSearch(search);
 const parts=normalizedRegionalSearch(search).split('&').filter(x=>!['shadow','!shadow','purified','!purified'].includes(x.toLowerCase()));
 if(status==='shadow')parts.push('shadow');
 else if(status==='purified')parts.push('purified');
 else parts.push('!shadow','!purified');
 return parts.join('&');
}
function xxlProtectedSearch(search){
 if(!search||typeof search!=='string')return search;
 // Ordinary XXL individuals must remain in exact-IV search results.
 const parts=search.split('&');
 // Pumpkin average form genuinely needs size exclusions; ordinary individuals do not.
 if(/^(Pumpkaboo|Gourgeist)$/i.test(parts[0])&&['!xxs','!xs','!xl'].every(x=>parts.includes(x)))return search;
 return parts.filter(term=>term.trim().toLowerCase()!=='!xxl').join('&');
}
// A persisted result may predate observed-CP screening. Recheck it against
// the owned form; an ideal simulated level cannot prove an evolution is legal.
function observedTargetMax(record,sid){
 if(record.species===sid)return Number(record.cp);
 if(Number.isInteger(record.target_cp_max))return record.target_cp_max;
 const iv=parseIvsText(record.ivs);
 if(!iv||!catalog[record.species]?.baseStats||!catalog[sid]?.baseStats||!cpms.length)return null;
 let lo=2,hi=Math.min(102,cpms.length+1);
 while(lo<=hi){
  const mid=(lo+hi)>>1;
  if(computeCpForSpecies(record.species,iv,mid/2)<=record.cp)lo=mid+1;
  else hi=mid-1;
 }
 return hi>=2&&computeCpForSpecies(record.species,iv,hi/2)===record.cp?computeCpForSpecies(sid,iv,hi/2):null;
}
function heldForCp(record,sid,rules){
 if(!sid)return false;
 if(!cpms.length&&!Number.isInteger(record.target_cp_max)&&!catalog[sid]?.baseStats)return !!record.cp_review;
 const cp=observedTargetMax(record,sid);
 return !Number.isFinite(cp)||(cp>(rules?.cp_cap??1500)&&!(isMegaSpeciesId(sid)&&rules?.allow_cp_downscaling===true));
}
function cpReviewRequired(result){
 return (result.source_records||[]).some(r=>heldForCp(r,result.candidate?.species,result.rules));
}
function cpEligibleJobs(jobs,rules){
 const held=new Set();
 const scope=r=>String(r.search_string||r.species).split('&')[0].toLowerCase()+':'+r.cp;
 const filtered=jobs.flatMap(job=>{
  const records=job.source_records||[],sid=job.candidate.species;
  if(!records.length)return [job];
  const active=job.reader_mega&&rules.cup_id==='all'?{...rules,allow_cp_downscaling:true}:rules;
  const keep=records.filter(r=>{
   if(!heldForCp(r,sid,active))return true;
   held.add(scope(r));return false;
  });
  if(keep.length===records.length)return [job];
  const missing=new Set(records.map(r=>r.ivs));
  for(const r of keep)missing.delete(r.ivs);
  const lines=job.ivs.split(/\r?\n/).filter(line=>!missing.has(line.replaceAll(',','/')));
  if(!lines.length)return [];
  return [{...job,ivs:lines.join('\n'),candidate_count:lines.length,source_records:keep}];
 });
 if(!filtered.length)throw Error('現在のCP・進化後CPが上限を超えるか確認できないため計算対象がありません。');
 if(!held.size)return filtered;
 return filtered.map(j=>({...j,source_records:(j.source_records||[]).map(r=>held.has(scope(r))?{...r,cp_review:true}:r)}));
}
function individualSearches(result,iv){
 if(result.saved_selection?.added_ivs.includes(iv.ivs))return [];
 const matches=(result.source_records||[]).filter(r=>r.ivs===iv.ivs);
 // A size-group slot represents one owned Pokémon when the reader supplies CP.
 const scope=r=>JSON.stringify([r.species,r.pokemon_status||result.pokemon_status||null]);
 const quotaKey=r=>JSON.stringify([r.species,r.pokemon_status||result.pokemon_status||null,r.cp,r.ivs]);
 const eligible=matches.filter(r=>!heldForCp(r,result.candidate?.species,result.rules)
  &&(!result.ranking_quota_shared?.[scope(r)]||result.ranking_quota_shared[scope(r)].keys.includes(quotaKey(r))));
 if(matches.length&&!eligible.length)return [];
 const quota=result.selection?.ranking_quota;
 // Identical evaluated IVs are interchangeable for the same recommendation.
 // Keep one observation, not every CP record that happens to share this IV.
 const records=(result.gourgeist_group||quota&&quota.source!=='unavailable')?eligible.slice(0,1):eligible;
 return records.length?records.map(r=>({search:xxlProtectedSearch(statusSearch(r.search_string,r.pokemon_status||result.pokemon_status)),cp:r.cp,species:r.species})):[{search:xxlProtectedSearch(statusSearch(iv.search_string,result.pokemon_status))}];
}
function quotaExportRows(result,row){
 const q=result.selection?.ranking_quota;
 return q&&q.source!=='unavailable'?[row]:[row,...(row.equivalent_candidates||[])];
}
function uniqueQuotaExports(items){
 const targets=new Map(), duplicates=new Set();
 for(const item of items){
  const key=item.search;
  if(!targets.has(key))targets.set(key,item);
  else if(targets.get(key).nickname!==item.nickname)duplicates.add(key);
 }
 if(duplicates.size)throw Error('同じ検索条件で別の個体名が必要な候補があります。個別の結果から確認してください。');
 return [...targets.values()];
}
function recommendationItems(result){
 return (result.selection?.recommendations||[]).flatMap(row=>
  quotaExportRows(result,row).flatMap(iv=>{
   if(result.saved_selection?.added_ivs.includes(iv.ivs))return [];
   // Use the same owned/CP/shared-quota checks as an individual search.
   const sources=individualSearches(result,iv);
   if(!sources.length)return [];
   if(!iv.search_string)throw Error('検索式を確認できない個体があります。結果を再取得してください。');
   return sources.map(source=>{
    if(typeof source.search!=='string'||!source.search.trim()||/[\r\n]/.test(source.search))
     throw Error('検索式が欠けています。再度取り込んでください。');
    const nick=nicknameFor(result,row,iv.ivs,source.species);
    if(typeof nick?.text!=='string'||!nick.text.trim()||/[\r\n]/.test(nick.text))
     throw Error('ニックネームの生成に必要な個体値を確認できません。結果を再取得してください。');
    const item={
     search:source.search,nickname:nick.text,ivs:iv.ivs,
     cp:source.cp||null,species:source.species||result.candidate.species,
     target_species:result.candidate.species,
     target_name:catalog[result.candidate.species]?.name_ja||result.display_name||catalog[result.candidate.species]?.name||result.candidate.species
    };
    const isMega=!!(result.candidate?.species?.endsWith('_mega')||result.candidate?.mega_level||row.mega_level);
    if(isMega){
     item.mega_level=row.mega_level||result.candidate?.mega_level||3;
     if(result.candidate?.charged3||row.charged3)item.charged3=result.candidate?.charged3||row.charged3;
     item.super_max_pl_hypothesis_status='unconfirmed_deferred';
     if(row.needs_evolution!==undefined)item.needs_evolution=row.needs_evolution;
     if(row.needs_power_up!==undefined)item.needs_power_up=row.needs_power_up;
    }
    return item;
   });
  }));
}
function bulkRecommendationItems(results){
 const items=results.flatMap(recommendationItems);
 return results.some(r=>r.selection?.ranking_quota)?uniqueQuotaExports(items):items;
}
function requireRecommendationItems(results){
 const items=bulkRecommendationItems(results);
 if(!items.length)throw Error('共有する推薦個体がありません。');
 return items;
}
function overlayExport(results){
 return JSON.stringify({format:'pokemoniv-overlay-v2',items:requireRecommendationItems(results)});
}
async function copyOverlay(results,button){try{await copy(overlayExport(results),button);}catch(e){message(e.message,true);}}
function recommendationExport(result){
 return recommendationItems(result).map(({search,nickname})=>search+'\n'+nickname).join('\n');
}
function recommendationExportText(results){
 return requireRecommendationItems(results).map(({search,nickname})=>search+'\n'+nickname).join('\n');
}
async function copyRecommendations(results,button){try{await copy(recommendationExportText(results),button);}catch(e){message(e.message,true);}}
// Chrome on Android can open an installed reader directly from the user's click.
// Keep the Sharesheet path for other browsers and payloads that are too long for an Intent URL.
function launchAndroidOverlay(text){
 if(!/Android/i.test(navigator.userAgent||'')||!/Chrome|EdgA/i.test(navigator.userAgent||''))return false;
 if(typeof window==='undefined'||typeof window.location?.assign!=='function'||typeof TextEncoder==='undefined'||typeof btoa!=='function')return false;
 const bytes=new TextEncoder().encode(text);
 if(bytes.length>26000)return false;
 let binary='';
 for(let i=0;i<bytes.length;i+=4096)binary+=String.fromCharCode(...bytes.subarray(i,i+4096));
 const payload=btoa(binary).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
 const url='intent://import?payload='+payload+
  '#Intent;scheme=pokemonivreader;package=com.example.pokemonivreader;end';
 window.location.assign(url);
 return true;
}
async function shareRecommendations(results,button){
 let text;
 try{text=overlayExport(results);}catch(e){message(e.message,true);return;}
 try{if(launchAndroidOverlay(text))return;}catch(e){/* use the standard Sharesheet */}
 if(typeof navigator.share!=='function'){
  await copy(text,button);
  message('このブラウザは直接共有に対応していません。コピーした内容をAndroidの「厳選コピーリスト」で貼り付けてください。');
  return;
 }
 try{
  await navigator.share({title:'厳選コピーリスト',text});
  message('Androidの共有先で「厳選コピーリスト」を選ぶと、自動保存してオーバーレイを表示します。');
 }catch(e){
  if(e?.name==='AbortError')return;
  message('Androidへの共有を開始できませんでした。既存の「すべてコピー」ボタンから取り込めます。',true);
 }
}
function renderSearch(row,parent,result){if(result?.saved_selection?.added_ivs.includes(row.ivs)){node('p','保存候補（今回の操作・共有の対象外）',parent,'note');return;}if(!row.search_string)return;for(const source of individualSearches(result||{},row)){node('label',source.cp?'検索式（読み取り時CP'+source.cp+'）':'検索式',parent);node('code',source.search,parent,'search');const b=node('button','検索式をコピー',parent);b.onclick=()=>copy(source.search,b);}}
function refreshNicknames(){
 for(const item of nicknameBindings){
  const nick=nicknameFor(item.result,item.row,item.ivs);
  item.label.textContent=nick?'ニックネーム（'+nick.text.length+'/12文字）':'ニックネーム（自動生成不可）';
  item.code.textContent=nick?nick.text:'';
  item.button.disabled=!nick;
  item.button.textContent='ニックネームをコピー';
  item.note.textContent=nick?nick.description:'代替ニックネームの生成に必要な個体値を確認できません。結果を再取得してください。';
 }
}
function renderNickname(result,row,parent,ivs=row.ivs){
 const label=node('label','',parent),code=node('code','',parent,'search');
 const button=node('button','ニックネームをコピー',parent);
 const explanation=node('details','',parent);node('summary','ニックネームの意味',explanation);
 const note=node('p','',explanation,'note');
 nicknameBindings.push({result,row,ivs,label,code,button,note});
 button.onclick=()=>{const nick=nicknameFor(result,row,ivs);if(nick)copy(nick.text,button);};
}
function hasBulkExportableRecommendations(results){
 try{return bulkRecommendationItems(results).length>0;}catch{return false;}
}
function hasExportableRecommendations(result){
 return hasBulkExportableRecommendations([result]);
}
function updateAllCopy(){
 const available=displayedResults.filter(hasExportableRecommendations);
 const ordinary=available.filter(r=>!r.gourgeist_group).length;
 el('allCopyActions').hidden=ordinary+Number(ordinary<available.length)<2||
  !hasBulkExportableRecommendations(displayedResults);
}
function renderCopyActions(parent,results,all=false){
 const actions=node('div','',parent,'actions');
 const copyPairs=node('button',all?'全種類の検索式とニックネームをコピー':'検索式とニックネームをすべてコピー',actions);
 copyPairs.onclick=()=>copyRecommendations(results,copyPairs);
 const overlayCopy=node('button','オーバーレイ用にコピー',actions,'secondary');
 overlayCopy.onclick=()=>copyOverlay(results,overlayCopy);
 const share=node('button','Androidへ送る',actions,'secondary');
 share.onclick=()=>shareRecommendations(results,share);
 return actions;
}

function savedSelectionsEnabled(){
 return Boolean(document.querySelector?.('.quick-nav a[href="/app/missing"]'));
}
function isOrdinarySelectionForm(species){
 // Mega and Primal forms now link to their pre-Mega inventory individuals via the Mega foundation.
 return Boolean(species);
}
function savedBuildText(row,showNickname=true){
 return row.ivs+'｜'+(row.role==='important'?'重要個体':'代替候補')+
  (row.grade?'｜評価 '+row.grade:'')+(showNickname&&row.nickname?'｜'+row.nickname:'');
}
function freshnessNoticeText(saved){
 const stale=saved?.freshness?.needs_reevaluation||saved?.needs_reevaluation;
 if(!stale)return '';
 const reasons=(saved?.freshness?.reasons||saved?.freshness_reasons||[]).filter(Boolean);
 return '⚠ 再評価が必要（再評価保留）：旧版結果を保持中（旧結果を新結果として扱いません'+(reasons.length?'／'+reasons.join(', '):'')+'）';
}
async function showSavedHistory(parent,instance){
 parent.replaceChildren();
 const rows=node('div','',parent), more=node('button','以前の評価を表示',parent,'secondary');
 let before;
 async function loadPage(){
  more.disabled=true;
  try{
   const data=await api('missing-analysis',{action:'selection_history',instance_id:instance,before});
   if(!data.items.length&&!before)node('p','この個体の評価履歴はありません。',rows);
   for(const item of data.items){
    const row=item.evaluation, name=catalog[item.species_id]?.name_ja||item.species_id;
    const notice=freshnessNoticeText(item);
    node('p',item.saved_at.slice(0,10)+'｜'+name+'｜'+savedBuildText(row)+'｜育成目標 '+(row.goal||'未設定'),rows);
    if(notice)node('p',notice,rows,'note');
    const ownedSid=row.owned_species_id||item.owned_species_id;
    if(ownedSid&&ownedSid!==item.species_id)node('p','所持形態 '+(catalog[ownedSid]?.name_ja||ownedSid)+' → 評価対象 '+name+'（形態を区別）',rows,'note');
    node('p',row.moves.join(' / '),rows,'note');
    for(const evidence of row.evidence)node('p',evidence,rows,'note');
   }
   before=data.next_before;more.hidden=before===null;
  }catch(e){message(e.message,true);}
  finally{more.disabled=false;}
 }
 more.onclick=loadPage;
 await loadPage();
}

function renderIndividualSync(root,instance){
 const panel=node('details','',root);
 node('summary','確認済み個体をAndroidと同期',panel);
 const load=node('button','登録個体を読み込む',panel), status=node('p','',panel,'note');
 const editor=node('div','',panel);
 let current=null, pending=null;
 const held=new Map();
 const fields={nickname:'希望ニックネーム',memo:'個体の育成メモ'};
 function showEditor(){
  editor.replaceChildren();
  const id=current.individual.instance_id,sid=current.individual.species_id;
  const ivs=current.individual.ivs;
  node('p',(catalog[sid]?.name_ja||sid)+' '+[ivs.attack,ivs.defense,ivs.hp].join('/')+
   (current.individual.current_cp?' CP '+current.individual.current_cp:'')+' ｜ '+id,editor);
  const values={};
  for(const [field,label] of Object.entries(fields)){
   const titled=node('label',label,editor);
   const input=node(field==='memo'?'textarea':'input','',titled);
   input.maxLength=field==='memo'?400:12;
   input.value=pending?.changes[field]?.value??current.fields[field].value;
   input.disabled=Boolean(pending)||held.has(field);
   values[field]=input;
   if(held.has(field)){
    const resolution=node('div','',editor);
    node('p',label+'｜未適用の入力 '+held.get(field),resolution,'note');
    function resolve(useDraft){
     if(pending)return;
     input.value=useDraft?held.get(field):current.fields[field].value;
     held.delete(field);
     input.disabled=false;
     resolution.remove();
     load.disabled=held.size>0;
    }
    node('button','この項目はWebの値を使う',resolution,'secondary').onclick=()=>resolve(false);
    node('button','この項目は未適用の入力を使う',resolution,'secondary').onclick=()=>resolve(true);
   }
  }
  const save=node('button','個体の項目を保存',editor);
  save.onclick=async()=>{
   if(!pending){
    const changes={};
    for(const [field,input] of Object.entries(values)){
     if(!held.has(field)&&input.value!==current.fields[field].value)changes[field]={revision:current.fields[field].revision,value:input.value};
    }
    if(!Object.keys(changes).length)return;
    pending={action:'individual_patch',instance_id:id,request_id:calculationRequestId(),changes};
   }
   save.disabled=true;load.disabled=true;
   for(const input of Object.values(values))input.disabled=true;
   try{
    const result=await api('individual-sync',pending);
    const conflicts=Object.keys(result.outcomes).filter(field=>result.outcomes[field]==='conflict');
    for(const field of conflicts)held.set(field,pending.changes[field].value);
    pending=null;current=result;
    showEditor();
    status.textContent=held.size
     ? '競合を保留しました。Webの最新値と入力を見比べてください。'
     : '保存しました。';
   }catch(e){
    status.textContent='応答を確認できません。同じ保存を再試行してください。';
    save.disabled=false;
   }finally{load.disabled=Boolean(pending)||held.size>0;}
  };
  const issue=node('button','この個体のAndroid接続コードを発行',editor,'secondary');
  const codeArea=node('div','',editor);
  issue.onclick=async()=>{
   issue.disabled=true;
   try{
    const result=await api('individual-sync',{action:'issue',instance_id:id});
    codeArea.replaceChildren();
    const label=node('label','30日有効の接続コード。Androidの個体同期画面に貼り付けます。',codeArea);
    const code=node('input','',label);code.readOnly=true;code.value=result.connection;
   }catch(e){status.textContent=e.message;}
   finally{issue.disabled=false;}
  };
 }
 load.onclick=async()=>{
  const id=instance.value.trim();
  if(!id||pending||held.size)return;
  load.disabled=true;editor.replaceChildren();status.textContent='';
  try{
   current=await api('individual-sync',{action:'individual_get',instance_id:id});
   showEditor();
  }catch(e){status.textContent=e.message;}
  finally{load.disabled=false;}
 };
 const connections=node('details','',panel);
 node('summary','Android接続を管理',connections);
 const refresh=node('button','有効な接続を表示',connections,'secondary'), list=node('div','',connections);
 refresh.onclick=async()=>{
  refresh.disabled=true;
  try{
   const data=await api('individual-sync',{action:'connections'});
   list.replaceChildren();
   if(!data.items.length)node('p','有効な接続はありません。',list);
   for(const item of data.items){
    const row=node('div','',list);
    node('p','発行 '+new Date(item.created*1000).toLocaleString()+' ｜ '+item.id.slice(0,12),row);
    const revoke=node('button','この接続を解除',row,'secondary');
    revoke.onclick=async()=>{
     revoke.disabled=true;
     try{
      await api('individual-sync',{action:'revoke',id:item.id});
      row.remove();
     }catch(e){status.textContent=e.message;revoke.disabled=false;}
    };
   }
  }catch(e){status.textContent=e.message;}
  finally{refresh.disabled=false;}
 };
}

function savedSelectionReport(saved,name){
 const heading='保存した厳選結果（記録用・GO操作には使えません）';
 const lines=[heading,name+'｜'+saved.saved_at+'｜保存版 '+saved.revision];
 if(saved.owned_species_id&&saved.owned_species_id!==saved.species_id){
  const id=saved.owned_species_id;
  lines.push('所持形態：'+(catalog[id]?.name_ja||id));
 }
 const notice=freshnessNoticeText(saved);if(notice)lines.push(notice);
 for(const row of saved.candidates){
  lines.push('',savedBuildText(row,false),
   '技：'+row.moves.join(' / '));
  if(row.nickname)lines.push('保存した名前：'+row.nickname);
  if(row.goal)lines.push('育成目標：'+row.goal);
  for(const evidence of row.evidence)lines.push(evidence);
 }
 if(!saved.candidates.length)lines.push('保存候補なし');
 return lines.join('\n');
}

function openSavedSelections(){
 const root=el('savedSelectionPanel');
 if(!savedSelectionsEnabled())return;
 const open=el('savedSelectionOpen');
 root.hidden=!root.hidden;
 open.setAttribute('aria-expanded',String(!root.hidden));
 if(root.hidden||root.childElementCount)return;
 node('h2','保存済みの重要個体・厳選履歴',root);
 node('label','種族・フォルム',root).htmlFor='savedSelectionSpecies';
 const species=node('select','',root);species.id='savedSelectionSpecies';
 for(const sid of Object.keys(catalog).sort()){
  if(!isOrdinarySelectionForm(sid))continue;
  const option=node('option',(catalog[sid].name_ja||catalog[sid].name||sid)+' ('+sid+')',species);
  option.value=sid;
 }
 if(lastResult?.candidate?.species)species.value=lastResult.candidate.species;
 const actions=node('div','',root,'actions');
 const latest=node('button','最新結果を表示',actions);
 const older=node('button','保存した版を一覧で見る',actions,'secondary');
 const versions=node('div','',root),output=node('div','',root);
 let context=0, detailRequest=0;
 species.onchange=()=>{context++;detailRequest++;versions.replaceChildren();output.replaceChildren();};
 async function showSnapshot(revision,button){
  const sid=species.value, run=++detailRequest;
  button.disabled=true;output.replaceChildren();
  try{
   const payload={action:'selection_latest',species_id:sid};
   if(revision!==undefined)payload.revision=revision;
   const data=await api('missing-analysis',payload);
   if(run!==detailRequest||!output.isConnected)return;
   const saved=data.snapshot;
   if(!saved){node('p','保存済みの結果はありません。',output);return;}
   const name=catalog[saved.species_id]?.name_ja||saved.species_id;
   node('p',name+'｜'+saved.saved_at.slice(0,10)+'｜保存版 '+saved.revision,output);
   const notice=freshnessNoticeText(saved);
   if(notice)node('p',notice,output,'note');
   if(saved.owned_species_id&&saved.owned_species_id!==saved.species_id){
    node('p','所持形態 '+(catalog[saved.owned_species_id]?.name_ja||saved.owned_species_id)+' → 評価対象 '+name+'（形態を区別）',output,'note');
   }
   const reach=saved.reachable_forms;
   if(reach&&(reach.evolutions?.length||reach.mega_forms?.length)){
    node('p','到達可能形態：'+[...(reach.evolutions||[]),...(reach.mega_forms||[])].map(x=>catalog[x]?.name_ja||x).join('、'),output,'note');
   }
   if(saved.protected_candidates?.length)node('p','以前の保存版から保護：'+saved.protected_candidates.length+'件（今回の推薦とは別）',output,'note');
   if(!saved.candidates.length)node('p','この結果の保存候補は0件です。',output);
   const recopy=node('button','この保存結果をメモとしてコピー',output,'secondary');
   recopy.onclick=()=>copy(savedSelectionReport(saved,name),recopy);
   node('p','保存時点の記録です。検索式やAndroidの自動操作には使いません。',output,'note');
   for(const row of saved.candidates){
    node('p',savedBuildText(row,false)+'｜'+row.moves.join(' / '),output);
    if(row.nickname)node('p','保存した名前：'+row.nickname,output,'note');
    if(row.instance_id)node('p','登録個体ID '+row.instance_id+'｜育成目標 '+(row.goal||'未設定'),output,'note');
    for(const evidence of row.evidence)node('p',evidence,output,'note');
   }
  }catch(e){if(run===detailRequest&&output.isConnected)message(e.message,true);}
  finally{button.disabled=false;}
 }
 latest.onclick=()=>showSnapshot(undefined,latest);
 older.onclick=()=>{
  const sid=species.value, run=++context;
  versions.replaceChildren();
  const rows=node('div','',versions,'actions');
  const more=node('button','さらに古い版を表示',versions,'secondary');
  let before;
  more.onclick=async()=>{
   more.disabled=true;
   try{
    const data=await api('missing-analysis',{action:'selection_versions',species_id:sid,before});
    if(run!==context||!versions.isConnected)return;
    if(!data.items.length&&before===undefined)node('p','保存済みの結果はありません。',rows);
    for(const item of data.items){
     const button=node('button',item.saved_at.slice(0,10)+'｜保存版 '+item.revision,rows,'secondary');
     button.onclick=()=>showSnapshot(item.revision,button);
    }
    before=data.next_before;more.hidden=before===null;
   }catch(e){if(run===context&&versions.isConnected)message(e.message,true);}
   finally{more.disabled=false;}
  };
  return more.onclick();
 };
 node('label','過去評価を調べる登録個体ID',root).htmlFor='savedSelectionInstance';
 const instance=node('input','',root);instance.id='savedSelectionInstance';instance.maxLength=100;
 const history=node('button','個体別の履歴を表示',root), records=node('div','',root);
 history.onclick=async()=>{
  if(!instance.value.trim())return;
  history.disabled=true;
  try{await showSavedHistory(records,instance.value.trim());}
  finally{history.disabled=false;}
 };
 renderIndividualSync(root,instance);
}
function renderSaveSelection(result,parent){
 const species=result.candidate.species;
 if(!savedSelectionsEnabled()||result.complete!==true||!isOrdinarySelectionForm(species))return;
 const quota=result.selection?.ranking_quota;
 if(quota&&!result.selection.recommendations.length)return;
 const details=node('details','',parent);
 node('summary','この厳選結果を保存',details);
 if(quota)node('p','既存保存個体は今回の確保枠と別に保護します。タグは変更しません。',details,'note');
 node('p','個体別履歴に追加する場合は、不足分析の手持ちポケモン一覧で確認した登録個体IDを指定してください。IDが未入力の候補は、種族・フォルム別の結果にだけ保存します。',details,'note');
 const inventory=node('a','不足分析の手持ちポケモン一覧',details);inventory.href='/app/missing';
 const builds=new Map();
 for(const row of result.selection.recommendations){
  const chosen=row.chosen_moves||result.candidate;
  const moves=[chosen.fast,chosen.charged1,chosen.charged2];
  const evidence=summaryEvidence(row).map(item=>evidenceText(item).slice(0,240));
  const grade=nicknameGrade(row);
  builds.set(row.ivs,{ivs:row.ivs,role:'important',moves,evidence,grade,nicknameRow:row});
  for(const item of (quota&&quota.source!=='unavailable'?[]:row.equivalent_candidates||[])){
   if(!builds.has(item.ivs))builds.set(item.ivs,{ivs:item.ivs,role:'alternative',moves,evidence,grade,nicknameRow:row});
  }
 }
 const savedLinks=new Map();
 for(const link of result.saved_selection?.links||[]){
  if(!savedLinks.has(link.ivs))savedLinks.set(link.ivs,[]);
  savedLinks.get(link.ivs).push(link);
 }
 const fields=[...builds.values()].flatMap(row=>(savedLinks.get(row.ivs)||[null]).map(link=>{
  const group=node('div','',details);
  const idLabel=node('label',savedBuildText(row)+'の登録個体ID（任意）',group);
  const id=node('input','',idLabel);id.maxLength=100;
  const goalLabel=node('label','育成目標（任意）',group);
  const goal=node('input','',goalLabel);goal.maxLength=400;
  if(link){id.value=link.instance_id;goal.value=link.goal;}
  return {row,id,goal,link};
 }));
 const save=node('button','最新結果として保存',details);
 const partyHint=node('p','',details,'note');
 partyHint.hidden=true;partyHint.setAttribute?.('aria-live','polite');
 let hintGeneration=0;
 // This notice belongs to the saved version, not to edited, unsaved candidates.
 for(const {id,goal} of fields)for(const field of [id,goal])field.oninput=()=>{
  ++hintGeneration;partyHint.hidden=true;
 };
 function checkPartyHint(revision,generation){
  if(!Number.isSafeInteger(revision)||revision<1)return;
  api('missing-analysis',{action:'selection_party_hint',species_id:species,revision}).then(value=>{
   if(!details.isConnected||generation!==hintGeneration||value?.status!=='overlap_only'||
      value.revision!==revision||!Number.isSafeInteger(value.affected_count)||value.affected_count<1||
      !Number.isSafeInteger(value.confirmed_candidates)||value.confirmed_candidates<1)return;
   partyHint.replaceChildren();
   node('span','同じ形態を採用している保存パーティ '+value.affected_count+'件に、比較できる確認済みの個体が'+value.confirmed_candidates+'体あります。改善・採用は未確定です。 ',partyHint);
   const link=node('a','パーティで比較する',partyHint);link.href='/app/party';
   partyHint.hidden=false;
  }).catch(()=>{});
 }

 let previous='',requestId='';
 save.onclick=async()=>{
  const hintRequest=++hintGeneration;partyHint.hidden=true;
  save.disabled=true;
  try{
   const candidates=fields.map(({row,id,goal,link})=>{
    const {nicknameRow,...saved}=row;
    const instance_id=id.value.trim()||null;
    // Keep the saved suggestion only when an explicit confirmed individual ID
    // still matches. Equal IVs alone are never evidence of a previously named Pokemon.
    const keepName=instance_id&&link?.instance_id===instance_id&&link.nickname&&link.nickname_options;
    const nickname=keepName?{text:link.nickname}:nicknameFor(result,nicknameRow,row.ivs);
    return {...saved,...(nickname?{nickname:nickname.text,nickname_options:{...(keepName?link.nickname_options:nicknameSettings)}}:{}),
     instance_id,goal:goal.value.trim()};
   });
   const fingerprint=JSON.stringify(candidates);
   if(fingerprint!==previous){
    requestId=Array.from(crypto.getRandomValues(new Uint8Array(16)),part=>part.toString(16).padStart(2,'0')).join('');
    previous=fingerprint;
   }
   const savePayload={action:'selection_save',species_id:species,request_id:requestId,
    meta_sha256:result.meta_sha256??null,calculation_version:result.calculation_version??null,
    policy_version:result.selection.policy?.version||'',candidates};
   if(quota)savePayload.preserve_existing=true;
   if(activeSelectionContext?.ranking_source_date)savePayload.ranking_source_date=activeSelectionContext.ranking_source_date;
   if(activeSelectionContext?.rules_digest)savePayload.rules_digest=activeSelectionContext.rules_digest;
   const disguiseModel=result.disguise_model||result.selection?.disguise_model||((['mimikyu','mimikyu_busted'].includes(String(species).toLowerCase())||result.selection?.provisional_disguise_opponent===true)?activeSelectionContext?.disguise_model:null);
   if(disguiseModel)savePayload.disguise_model=disguiseModel;
   const data=await api('missing-analysis',savePayload);
   candidates.forEach((candidate,i)=>{fields[i].link=candidate.instance_id?candidate:null;});
   message('重要個体の結果を保存しました（保存版 '+data.revision+'）。');
   if(candidates.some(candidate=>candidate.instance_id))checkPartyHint(data.revision,hintRequest);
  }catch(e){message(e.message,true);}
  finally{save.disabled=false;}
 };
}

function rankingScoreBand(score){
 // Display only. Quota settings and manual count overrides are independent.
 if(!Number.isFinite(score)||score<0||score>100)return 'unknown';
 return score>=95?'95':score>=90?'90':score>=80?'80':score>=70?'70':'under70';
}
function renderRankingQuotaNote(quota,parent){
 const line=node('p','',parent,'note quota-note');
 const band=quota.source==='unavailable'?'unknown':rankingScoreBand(quota.score);
 const score=node('span',band==='unknown'?'PvPokeスコア未取得':'PvPoke '+quota.score+'点',line,'quota-score');
 score.dataset.band=band;
 node('span',quota.source==='unavailable'?'従来の最大4体':
  (quota.source==='override'?'ポケモン別設定：':'')+'新規確保の上限 '+quota.limit+'体',line);
}

function resetResults(){
 const root=el('results');
 root.replaceChildren();displayedResults=[];nicknameBindings=[];
 const actions=renderCopyActions(root,displayedResults,true);actions.id='allCopyActions';actions.hidden=true;
}
function render(result,append=false){
 lastResult=result;const root=el('results');
 if(!append)resetResults();
 displayedResults.push(result);if(!append)updateAllCopy();root.hidden=false;
 const panel=node('div','',root),sid=result.candidate.species;
 node('h2',result.display_name||catalog[sid]?.name_ja||result.selection?.english_name||sid,panel);
 if(result.saved_selection){
  const staleTag=result.saved_selection.needs_reevaluation?'（⚠ 再評価が必要・旧基準の保存版を参照）':'';
  node('p','保存版 '+result.saved_selection.revision+staleTag+' を照合し、今回の候補に '+result.saved_selection.added_ivs.length+' 件の個体値を追加しました。',panel,'note');
 }
 const resultFreshness=freshnessNoticeText(result);
 if(resultFreshness)node('p',resultFreshness,panel,'note');
 const reachWrap=node('div','',panel,'actions');
 renderReachableEvolutionLinks(sid,reachWrap,result.owned_species_id||sid);
 if(result.result_cache?.reused)node('p','過去の対戦結果を再利用しました。推薦は今回の条件で確認しています。',panel,'note');
 else if(result.matchup_cache?.hits>0&&result.matchup_cache.bypassed===0&&!result.moveset_comparison)
  node('p','対面を '+result.matchup_cache.hits+' 件再利用、'+result.matchup_cache.computed+' 件を計算しました。',panel,'note');
 if(result.meta_preset)node('p','対戦メタ：'+result.meta_preset.name+' / SHA256 '+result.meta_sha256.slice(0,12)+'…',panel,'note');
 node('p',moveLabel(result.candidate),panel,'note');const selection=result.selection;
 if(!selection){node('h2','GPT評価用の比較情報',panel);node('p','今回の比較情報をコピーしてGPTに評価を依頼できます。',panel);const b=node('button','比較情報をコピー',panel);b.onclick=()=>copy('以下のPvPoke実測比較を、個体値厳選の基準で評価してください。おすすめ個体と英語検索式を示してください。\n'+JSON.stringify(result),b);return;}
 if(result.moveset_comparison)renderMovesetComparison(result,panel);
 node('h2','おすすめ個体',panel);
 const quota=selection.ranking_quota;
 if(quota)renderRankingQuotaNote(quota,panel);
 for(const {species,limit} of Object.values(result.ranking_quota_shared||{}))
  node('p',(catalog[species]?.name_ja||species)+'：計算済みの進化先・リーグで確保枠を共有（最大 '+limit+'体）',panel,'note');
 node('p','検索式ではXXLの実際の身長を比較できないため、通常の検索式からXXLを除外します。XXLは手動で比較し、最大の個体を残してください。サイズがフォルムそのものを表す場合は例外です。',panel,'note');
 if(selection.input_notices)selection.input_notices.forEach(n=>node('p',n,panel,'note'));
 if(selection.minior_experimental)node('p','メテノの戦術比較（試験版）：流星で即撃ち／コアまで温存／状況判断を同じ条件で比較。表示Ratingは各対面で最良の戦術を選んだ上限値です。実機のCP・レベル調整が未検証のため、この結果だけで個体を博士に送らないでください。',panel,'note');
 if(result.disguise_model||selection.disguise_model||['mimikyu','mimikyu_busted'].includes(String(result.candidate?.species||'').toLowerCase()))node('p','ミミッキュの「ばけのかわ」は仮仕様（provisional-v1）で計算しています。発動時の1 HP減少や防御補正は実機未確定のため、この結果だけで整理候補（博士送り）にしないでください。',panel,'note');
 else if(selection.provisional_disguise_opponent)node('p','仮仕様のミミッキュとの対面を含むため、この結果は自動整理の対象外です。',panel,'note');
 if(result.rules?.super_max_mode==='hypothesis_1_pl52')node('p','※未確定参考計算（仮説1：スーパーMAX PL+2＝上限PL52で試算中。ゲーム内確定仕様ではありません）',panel,'note');
 else if(result.rules?.super_max_mode==='hypothesis_2_pl53')node('p','※未確定参考計算（仮説2：相棒ブースト＋PL+2＝上限PL53で試算中。ゲーム内確定仕様ではありません）',panel,'note');
 else if(result.mega_condition?.super_max_pl_hypothesis_status==='unconfirmed_deferred')node('p','スーパー MAX PL+2 仮説保留（公式仕様・実機検証が未確定のため、仮説値では計算していません）',panel,'note');
 node('p',(result.moveset_comparison?'技ごとの推薦を統合しています。同じ個体値は1回だけ表示し、その個体の採用技を名前に略します。':'')+'Sは総合本命、Aはその本命にない実戦上の役割を補う個体です。1構成では通常最大4体に絞ります。S/Aは入力候補内の暫定評価で、実際の勝敗を保証するものではありません。',panel,'note');
 if(selection.policy?.version&&selection.policy.version!=='box-first-v3'){
  node('p','保存済みの結果は以前の推薦基準です。最新のS本命・少数厳選を使うには、同じ入力を再計算してください。',panel,'note');
 }
 if(hasExportableRecommendations(result)){
  renderCopyActions(panel,[result]);
  const copies=quota&&quota.source!=='unavailable'
   ?'今回の確保対象だけコピーします。同等の代替個体は個別に確認できます。'
   :'同じ性能の代替個体も含めてコピーします。';
  node('p','検索式→改行→ニックネームの順で、'+copies+'Androidへの送信は共有先で「厳選コピーリスト」を選んでください。Android Chromeではインストール済みの読み取りアプリを直接開きます。その他は共有メニューを使います。個体値の見出しを引き継ぐ場合は「Androidへ送る」か「オーバーレイ用にコピー」を使ってください。',panel,'note');
 }
 if(selection.excluded&&(!Array.isArray(selection.excluded)||selection.excluded.length))node('p','計算対象から除外された対面があります：'+JSON.stringify(selection.excluded),panel);
 const searchCounts=new Map();for(const r of selection.recommendations)for(const item of [r,...(r.equivalent_candidates||[])]){for(const source of individualSearches(result,item)){const v=searchCounts.get(source.search)||new Set();v.add(item.ivs);searchCounts.set(source.search,v);}}if([...searchCounts.values()].some(x=>x.size>1))node('p','注意：同じ検索式に異なる個体値が含まれます。検索式は範囲指定なので、名前を付ける前に各個体の攻撃・防御・HPを確認してください。',panel,'note');
 if(selection.unmatched_focus.length)node('p','一致しなかった重要相手：'+selection.unmatched_focus.map(x=>opponentLabel(x).name).join('、'),panel);
 if(!selection.recommendations.length)node('p','自動推薦の根拠が十分な個体はありません。下の保留個体を確認してください。',panel);
 for(const row of selection.recommendations)renderRecommendation(row,panel,result);
 renderSaveSelection(result,panel);
 if(selection.covered_candidates?.length){const d=node('details','',panel);node('summary','役割が重複する個体（'+selection.covered_candidates.length+'）',d);for(const row of selection.covered_candidates){node('p',row.ivs+' → '+row.covered_by+'で全条件をカバー',d);if(row.equivalent_candidates?.length)node('p','同じ性能：'+row.equivalent_candidates.map(x=>x.ivs).join(', '),d);}}
 if(selection.additional_candidates?.length){const d=node('details','',panel);node('summary','参考：今回は保存を見送る候補（'+selection.additional_candidates.length+'）',d);node('p','細かな勝敗差も計算していますが、ボックス整理を優先して一括コピーには含めません。',d,'note');for(const row of selection.additional_candidates){node('p',row.ivs+'：'+row.reason+(row.new_viable_conditions?'（追加の互角以上 '+row.new_viable_conditions+'条件）':''),d);if(row.equivalent_candidates?.length)node('p','同じ性能：'+row.equivalent_candidates.map(x=>x.ivs).join(', '),d);}}
 if(selection.review_candidates.length){const d=node('details','',panel);node('summary','保留：'+selection.review_candidates.length+'個体',d);for(const row of selection.review_candidates){node('p',row.ivs+'：'+row.reason,d);if(row.equivalent_candidates.length)node('p','同じ性能：'+row.equivalent_candidates.map(x=>x.ivs).join(', '),d);}}
 const rejected=Object.entries(selection.dominated_by);if(rejected.length){const d=node('details','',panel);node('summary','全条件で他候補以下の個体（'+rejected.length+'）',d);for(const [iv,rivals] of rejected)node('p',iv+' → '+rivals.join(', '),d);}
 refreshNicknames();
}
function currentBattleRules(){
 const val=el('battleRuleset')?.value||'cp1500-lv50';
 const base=val==='great_mega'?{league:'great',cp_cap:1500,max_level:50,cup_id:'great_mega',allow_cp_downscaling:true}:{league:'great',cp_cap:1500,max_level:50,cup_id:'all',allow_cp_downscaling:false};
 const megaBox=el('megaMoveSettings'),megaSel=el('megaLevel'),smSel=el('superMaxHypothesis');
 if(megaBox&&!megaBox.hidden&&megaSel?.value==='4'&&(smSel?.value==='hypothesis_1_pl52'||smSel?.value==='hypothesis_2_pl53')){
  return {...base,max_level:smSel.value==='hypothesis_1_pl52'?52:53,super_max_mode:smSel.value};
 }
 return base;
}
function computeMegaDownscaleStatus(row,result){
 const sid=result?.candidate?.species;
 const isMega=!!(sid&&(/_(mega|primal)(?:_[xy])?$/.test(sid)||(catalog[sid]?.tags||[]).includes('mega')));
 if(!isMega&&!row?.mega_downscaled)return null;
 const rules=result?.rules||currentBattleRules();
 const cpCap=Number(rules.cp_cap)||1500;
 const maxLvl=Number(rules.max_level)||50;
 const allowDownscale=rules.allow_cp_downscaling===true;
 const ivs=parseIvsText(row?.ivs);
 const matches=(result?.source_records||[]).filter(r=>r.ivs===row?.ivs);
 const sourceCps=matches.map(r=>Number(r.cp)).filter(Number.isFinite);
 const maxSourceCp=sourceCps.length?Math.max(...sourceCps):null;
 const targetCps=matches.map(r=>observedTargetMax(r,sid)).filter(Number.isFinite);
 const exceedsSource=targetCps.length?targetCps.some(cp=>cp>cpCap):maxSourceCp!==null&&maxSourceCp>cpCap;
 const level50Cp=(ivs&&catalog[sid]?.baseStats&&cpms.length)?computeCpForSpecies(sid,ivs,50):null;
 const exceedsCap=exceedsSource||!!row?.mega_downscaled||(level50Cp!==null&&level50Cp>cpCap&&maxSourceCp!==null&&maxSourceCp>cpCap);
 if(!exceedsSource&&!row?.mega_downscaled){
  // Also check if owned source_record at its current CP would exceed cap upon mega evolution
  if(!targetCps.length&&maxSourceCp!==null&&ivs&&catalog[sid]?.baseStats&&cpms.length){
   const capAt=maxLevelForCap(sid,ivs,cpCap,maxLvl);
   const baseSid=sid.replace(/_(mega|primal)(?:_[xy])?$/,'');
   if(capAt&&catalog[baseSid]?.baseStats){
    const baseEqCp=computeCpForSpecies(baseSid,ivs,capAt.level);
    if(maxSourceCp>baseEqCp){
     if(allowDownscale)return {status:'downscaled_eligible',sourceCp:maxSourceCp,battleCp:capAt.cp,battleLevel:capAt.level};
     return {status:'exceeds_cap_ineligible',sourceCp:maxSourceCp,capCp:cpCap};
    }
   }
  }
  return null;
 }
 if(allowDownscale){
  const capAt=(ivs&&catalog[sid]?.baseStats&&cpms.length)?maxLevelForCap(sid,ivs,cpCap,maxLvl):null;
  return {status:'downscaled_eligible',sourceCp:maxSourceCp,battleCp:capAt?.cp||row?.cp||cpCap,battleLevel:capAt?.level||row?.level||null};
 }
 return {status:'exceeds_cap_ineligible',sourceCp:maxSourceCp,capCp:cpCap};
}
function megaStatusNotes(row,result){
 const notes=[];
 if(row.needs_evolution)notes.push('要進化');
 if(row.needs_power_up)notes.push(row.level!=null?'PL'+row.level+'まで強化が必要':'目標PLまで強化が必要');
 const ds=(result?.rules&&typeof computeMegaDownscaleStatus==='function')?computeMegaDownscaleStatus(row,result):null;
 if(ds?.status==='downscaled_eligible'){
  const src=ds.sourceCp!=null?'実CP'+ds.sourceCp+' → ':'';
  const lvl=ds.battleLevel!=null?' / PL'+ds.battleLevel:'';
  notes.push('対戦時CP一時ダウンスケーリング適用（参加可：'+src+'対戦CP'+ds.battleCp+lvl+'）');
 }else if(ds?.status==='exceeds_cap_ineligible'){
  const src=ds.sourceCp!=null?'（実CP'+ds.sourceCp+'）':'';
  notes.push('CP上限超過：無補正ルールでは参加不可'+src);
 }else if(row.mega_downscaled){
  notes.push('一時ダウンスケーリング可（未証明）');
 }
 const sm=row.mega_condition?.super_max_pl_hypothesis_status||result?.mega_condition?.super_max_pl_hypothesis_status;
 if(sm==='unconfirmed_deferred')notes.push('スーパー MAX PL+2 仮説保留');
 return notes;
}
function renderRecommendation(row,panel,result){
  const card=node('article','',panel,'recommendation');node('h2',row.rank+'位｜'+row.ivs+'｜'+row.grade,card);node('div',row.role,card,'badge');
  const ds=computeMegaDownscaleStatus(row,result);
  if(ds?.status==='downscaled_eligible')node('div','一時ダウンスケーリング適用（参加可）',card,'badge');
  else if(ds?.status==='exceeds_cap_ineligible')node('div','CP上限超過（無補正不可）',card,'badge');
  const megaNotes=megaStatusNotes(row,result);
  if(megaNotes.length)node('p',megaNotes.join(' ／ '),card,'note');
  if(result.gourgeist_group)node('p',result.display_name||catalog[result.candidate.species]?.name_ja||result.candidate.species,card,'note');
  if(row.gourgeist_gains?.length){
   const list=node('ul','',card,'matchup-summary');
   for(const g of row.gourgeist_gains)node('li',opponentLabel(g.opponent).name+'：'+g.outcome+'（'+conditionLabel(g)+'）',list);
  }
  if(row.chosen_moves)node('p','採用技：'+moveLabel(row.chosen_moves)+' / 平均Rating '+row.moveset_mean.toFixed(1),card,'note');
  if(row.minior_strategy){
   const m=row.minior_strategy,parts=[];
   if(m.hold_win_flip_count)parts.push('コアまでゲージ温存で新たに勝ち '+m.hold_win_flip_count+'条件');
   if(m.adaptive_win_flip_count)parts.push('状況判断で新たに勝ち '+m.adaptive_win_flip_count+'条件');
   if(parts.length){
    node('p',parts.join(' ／ ')+'（戦術選択の試験的評価）',card,'note');
    if(m.hold_win_flip_examples?.length){
     const details=node('details','',card);
     node('summary','ゲージ温存で逆転する対面（例）',details);
     for(const e of m.hold_win_flip_examples)node('p',opponentLabel(e.opponent).name+'・'+e.shield+'：即撃ち '+e.instant+' → 温存 '+e.hold,details,'note');
    }
   }
  }
  // Prefer the actual WIN/DRAW differences from a similar higher-ranked IV.
  // Sharing a displayed opponent or even Rating 511 is not a distinct role.
  const comparison=Boolean(row.comparison_peer),seenNames=new Set(),summary=[];
  for(const e of comparison?(row.comparison_differences||[]):summaryEvidence(row)){
   const name=opponentLabel(e.opponent).name;
   if(seenNames.has(name))continue;
   seenNames.add(name);summary.push(e);
   if(summary.length===3)break;
  }
  if(comparison)node('p','最も似た上位個体 '+row.comparison_peer+' と勝敗が異なる条件（最大3件）',card,'note');
  if(summary.length){const list=node('ul','',card,'matchup-summary');
   for(const e of summary){
    const relative=comparison?'［'+row.comparison_peer+'：'+outcome({rating:e.peer_rating})+'］':'';
    node('li',opponentLabel(e.opponent).name+'：'+outcome(e)+'（'+conditionLabel(e)+'）'+relative,list);
   }
  }
  if(comparison&&!summary.length)node('p','比較根拠を表示できません。結果の再計算をお願いします。',card,'note');
  renderSearch(row,card,result);
  renderNickname(result,row,card);
  if(row.equivalent_candidates.length){const d=node('details','',card);node('summary','全条件で同じ性能の代替個体',d);for(const e of row.equivalent_candidates){node('p',e.ivs,d);renderSearch(e,d,result);renderNickname(result,row,d,e.ivs);}}
  if(row.evidence.length||row.tradeoff){
   const details=node('details','',card);node('summary','推薦根拠をすべて見る（'+row.evidence_count+'条件）',details);node('pre',row.evidence.map(evidenceText).join('\n'),details);
   if(row.tradeoff){const e=row.tradeoff;node('p','苦手になる対面：'+opponentLabel(e.opponent).name+'・'+conditionLabel(e)+' は '+outcome(e)+'（Rating '+e.rating+' / '+e.best_iv+' は '+e.best_rating+'）。',details,'note');}
  }
  renderMegaSuperMaxComparison(row,card,result);
  renderMimikyuDetails(row,card,result);
}
function renderMimikyuDetails(row,parent,result){
 const sid=String(row?.chosen_moves?.species||result?.candidate?.species||'').toLowerCase();
 const hasDisguise=sid==='mimikyu'||sid==='mimikyu_busted'||Boolean(row.sandbox_matchups?.length||row.tactical_aptitudes||row.disguise_comparison||row.tactical_eval||result?.disguise_model||result?.selection?.disguise_model);
 if(!hasDisguise)return;
 const wrap=node('details','',parent,'mimikyu-details');
 node('summary','ばけのかわ・戦術詳細（仮仕様／未探索状態・Sandbox検証）',wrap);
 const model=result?.disguise_model||result?.selection?.disguise_model||'provisional-v1';
 const stale=Boolean(result?.saved_selection?.needs_reevaluation||result?.freshness?.needs_reevaluation||result?.pool_diff?.needs_reevaluation);
 const unexplored=Boolean(result?.selection?.unexplored||result?.iv_search?.state==='partial'||result?.tactic_search?.state==='partial'||result?.observed_search?.status==='stopped');
 node('p','状態：'+model+(stale?' ／ ⚠ 再評価が必要（旧版）':'')+(unexplored?' ／ 一部未探索（自動整理対象外）':' ／ 自動整理候補から保護'),wrap,'note');
 if(row.tactical_aptitudes?.label_names_ja?.length){
  node('p','重要個体の適性分類：'+row.tactical_aptitudes.label_names_ja.join('・'),wrap,'note');
  const reasons=Object.values(row.tactical_aptitudes.reasons||{});
  if(reasons.length)node('p','適性理由：'+reasons.join(' ／ '),wrap,'note');
 }
 if(row.disguise_comparison){
  const dc=row.disguise_comparison;
  node('p','発動前後比較：未発動='+dc.intact_rating+' / 発動済='+dc.busted_rating+(dc.boundary_notes?'（'+dc.boundary_notes+'）':''),wrap,'note');
 }else{
  node('p','発動前後の評価：初期シールド別（1-1/0-0/2-2）および防御-1後の被弾境界を比較します。',wrap,'note');
 }
 if(row.tactical_eval?.by_tactic){
  const list=node('ul','',wrap,'matchup-summary');
  for(const [tid,t] of Object.entries(row.tactical_eval.by_tactic)){
   node('li',(t.label||tid)+'：Rating '+t.rating+'（残シールド '+((t.terminal?.[0]?.shields)??'-')+'）',list);
  }
 }
 if(row.party_role){
  node('p','パーティ内役割：'+row.party_role,wrap,'note');
 }
 if(row.ownership_substitution){
  node('p','保有個体代替性：'+row.ownership_substitution,wrap,'note');
 }
 if(document.body.dataset.sandbox!=='1')return;
 const matchups=(row.sandbox_matchups||[]).filter(({spec})=>{
  const {attack,defense,hp}=spec.combatants[0].ivs;
  return [attack,defense,hp].join('/')===row.ivs;
 });
 if(!matchups.length){
  node('p','Sandboxに引き継げる対戦条件がこの結果に保存されていません。',wrap,'note');
  return;
 }
 const actions=node('div','',wrap,'actions sandbox-matchups');
 for(const matchup of matchups){
  const label=opponentLabel(matchup.opponent).name+'（'+conditionLabel(matchup)+'）';
  const button=node('button','Sandboxで検証：'+label,actions,'secondary');
  button.type='button';
  button.onclick=()=>{
   sessionStorage.setItem('pokemoniv:sandbox-input-v1',JSON.stringify(matchup.spec));
   location.assign('/app/sandbox');
  };
 }
}
function renderMegaSuperMaxComparison(row,parent,result){
 const sid=result?.candidate?.species;
 if(!isMegaSpeciesId(sid))return;
 const cmp=computeMegaSuperMaxComparison(sid,row.ivs);
 if(!cmp)return;
 const wrap=node('details','',parent,'mega-supermax-comparison');
 node('summary','育成目標・スーパーMAX（PL+2）比較（通常PL50/51 vs メガPL+2）',wrap);
 if(cmp.cap){
  node('p','対戦目標上限（GL CP1500以下）：PL '+cmp.cap.level+' / CP '+cmp.cap.cp,wrap,'note');
 }
 const table=node('table','',wrap,'mega-cmp-table');
 const thead=node('thead','',table);
 const hRow=node('tr','',thead);
 node('th','形態・条件',hRow);
 node('th','目標PL',hRow);
 node('th','CP',hRow);
 node('th','最大CP(100%)',hRow);
 node('th','CP達成率',hRow);
 node('th','アメXL(PL40→)',hRow);
 node('th','すな(PL40→)',hRow);
 const tbody=node('tbody','',table);
 const pIvs=parseIvsText(row.ivs),maxIvs={attack:15,defense:15,hp:15};
 const cp53=computeCpForSpecies(sid,pIvs,53.0),maxCp53=computeCpForSpecies(sid,maxIvs,53.0);
 const maxBase=cmp.costComparison?.maxBase||{candy_xl:296,stardust:250000};
 const rows=[
  {label:'通常 MAX（PL50）',pl:'50.0',cp:cmp.cp50,max:cmp.maxCp50,ratio:cmp.ratio50,xl:String(maxBase.candy_xl),dust:maxBase.stardust.toLocaleString(),cls:''},
  {label:'相棒ブースト（PL51）',pl:'51.0',cp:cmp.cp51,max:cmp.maxCp51,ratio:cmp.ratio51,xl:maxBase.candy_xl+' (±0)',dust:maxBase.stardust.toLocaleString()+' (±0)',cls:''},
  {label:'スーパーMAX 仮説1（PL50+2=52）',pl:'52.0',cp:cmp.cp52,max:cmp.maxCp52,ratio:cmp.ratio52,xl:maxBase.candy_xl+' (±0・参考)',dust:maxBase.stardust.toLocaleString()+' (±0・参考)',cls:'supermax-row'},
  {label:'スーパーMAX 仮説2（PL51+2=53）',pl:'53.0',cp:cp53,max:maxCp53,ratio:cp53!=null&&maxCp53?((cp53/maxCp53)*100).toFixed(1):null,xl:maxBase.candy_xl+' (±0・参考)',dust:maxBase.stardust.toLocaleString()+' (±0・参考)',cls:'supermax-row'}
 ];
 for(const r of rows){
  const tr=node('tr','',tbody,r.cls);
  node('td',r.label,tr);
  node('td',r.pl,tr);
  node('td',r.cp!=null?String(r.cp):'-',tr);
  node('td',r.max!=null?String(r.max):'-',tr);
  const tdRatio=node('td',r.ratio!=null?r.ratio+'%':'-',tr);
  if(r.ratio!=null)tdRatio.className='ratio-val';
  node('td',r.xl,tr);
  node('td',r.dust,tr);
 }
 const capCost=cmp.costComparison?.cap;
 if(cmp.cap&&capCost){
  const fmtDiff=v=>v===0?'±0':(v>0?'+'+v:String(v));
  const capTbl=node('table','',wrap,'mega-cost-table');
  const ch=node('tr','',node('thead','',capTbl));
  node('th','GL目標PL '+cmp.cap.level+' 到達コスト（PL'+capCost.refStart+'→）',ch);
  node('th','実強化PL',ch);
  node('th','アメXL (差)',ch);
  node('th','すな (差)',ch);
  const cb=node('tbody','',capTbl);
  const capRows=[
   {label:'通常強化（補正なし）',pl:capCost.base.paid_target_level,xl:capCost.base.candy_xl+' (基準)',dust:capCost.base.stardust.toLocaleString()+' (基準)',cls:''},
   {label:'仮説1（PL+2ブースト想定）',pl:capCost.h1.paid_target_level,xl:capCost.h1.candy_xl+' ('+fmtDiff(capCost.h1.xlDiff)+')',dust:capCost.h1.stardust.toLocaleString()+' ('+fmtDiff(capCost.h1.dustDiff)+')',cls:'supermax-row'},
   {label:'仮説2（相棒+1＋PL+2想定）',pl:capCost.h2.paid_target_level,xl:capCost.h2.candy_xl+' ('+fmtDiff(capCost.h2.xlDiff)+')',dust:capCost.h2.stardust.toLocaleString()+' ('+fmtDiff(capCost.h2.dustDiff)+')',cls:'supermax-row'}
  ];
  for(const cr of capRows){
   const tr=node('tr','',cb,cr.cls);
   node('td',cr.label,tr);
   node('td',String(cr.pl),tr);
   node('td',cr.xl,tr);
   node('td',cr.dust,tr);
  }
 }
 node('p','※スーパーMAX（PL+2）の補正仕様は未確定のため、仮説1（通常MAXから+2＝PL52）と仮説2（相棒ブーストから+2＝PL53）のCP・アメXL・すなの試算値を未確定参考値として表示しています。ゲーム内確定仕様ではありません。',wrap,'note');
}
function metaNotice(text,error=false){el('metaNotice').textContent=text;el('metaNotice').style.color=error?'#ffb6b6':'';}
function resetMetaUpload(){metaPending=null;el('metaApply').disabled=true;el('metaPreview').hidden=true;el('metaPreview').textContent='';el('metaFile').value='';el('metaText').value='';}
/*SHARED_META_EDITOR_JS_START*/
const META_EDITOR_LANG_STORAGE='pvpoke-meta-editor-lang-v1';
function readMetaEditorLangPrefs(){
 const def={species:'ja',move:'ja'};
 try{
  if(typeof localStorage==='undefined')return def;
  const raw=localStorage.getItem(META_EDITOR_LANG_STORAGE);
  if(!raw)return def;
  const parsed=JSON.parse(raw);
  return {
   species:parsed?.species==='en'?'en':'ja',
   move:parsed?.move==='en'?'en':'ja',
  };
 }catch{return def;}
}
function writeMetaEditorLangPrefs(prefs){
 try{
  if(typeof localStorage!=='undefined'){
   localStorage.setItem(META_EDITOR_LANG_STORAGE,JSON.stringify({
    species:prefs.species==='en'?'en':'ja',
    move:prefs.move==='en'?'en':'ja',
   }));
  }
 }catch{}
}
function metaEditorNormKey(value){
 return String(value||'').normalize('NFKC').trim().toLowerCase()
  .replace(/[ぁ-ゖ]/g,c=>String.fromCharCode(c.charCodeAt(0)+0x60))
  .replace(/[\s（）()]/g,'');
}
function metaEditorFormatSpecies(sid,lang,cat){
 const p=cat?.[sid];
 if(!p)return sid||'未選択';
 if(lang==='en')return p.name||sid;
 let ja=p.name_ja||p.name||sid;
 const parts=String(sid||'').split('_');
 if(parts.includes('shadow')&&!ja.includes('シャドウ'))ja='シャドウ'+ja;
 const isMega=(Array.isArray(p.tags)&&p.tags.includes('mega'))||/(?:_|-)(?:mega(?:_[xy])?|primal)$/.test(String(sid||'').toLowerCase());
 if(isMega&&!ja.includes('メガ')&&!ja.includes('ゲンシ'))ja=(String(sid||'').includes('primal')?'ゲンシ':'メガ')+ja;
 return ja;
}
function metaEditorFormatMove(moveId,lang,moves){
 if(!moveId)return '';
 const m=moves?.[moveId];
 if(lang==='en')return m?.name||moveId;
 return m?.name_ja||m?.name||moveId;
}
function metaEditorSearchSpecies(query,cat){
 const q=metaEditorNormKey(query);
 if(!q)return [];
 const out=[];
 for(const [sid,p] of Object.entries(cat||{})){
  if(!p||!Array.isArray(p.fastMoves)||!p.fastMoves.length)continue;
  const terms=[sid,p.name,p.name_ja,...(p.aliases||[])].filter(Boolean).map(metaEditorNormKey);
  let score=0;
  if(terms.includes(q))score=3;
  else if(terms.some(t=>t.startsWith(q)))score=2;
  else if(terms.some(t=>t.includes(q)))score=1;
  if(score>0)out.push({sid,p,score});
 }
 out.sort((a,b)=>b.score-a.score||a.sid.localeCompare(b.sid));
 return out.slice(0,20);
}
function metaEditorDefaultMoves(sid,cat){
 const p=cat?.[sid];
 if(!p)return {fast:'',charged1:'',charged2:''};
 const fasts=Array.isArray(p.fastMoves)?p.fastMoves:[];
 const chargeds=Array.isArray(p.chargedMoves)?p.chargedMoves:[];
 const d=p.default_moves;
 if(d&&fasts.includes(d.fast)&&chargeds.includes(d.charged1)&&chargeds.includes(d.charged2)&&d.charged1!==d.charged2){
  return {fast:d.fast,charged1:d.charged1,charged2:d.charged2};
 }
 const c1=chargeds[0]||'';
 const c2=chargeds.find(m=>m!==c1)||'';
 return {fast:fasts[0]||'',charged1:c1,charged2:c2};
}
function metaEditorValidRow(row,cat){
 const p=cat?.[row?.species];
 if(!p)return false;
 const fasts=Array.isArray(p.fastMoves)?p.fastMoves:[];
 const chargeds=Array.isArray(p.chargedMoves)?p.chargedMoves:[];
 return fasts.includes(row.fast)&&chargeds.includes(row.charged1)&&(
  new Set(chargeds).size===1 ? !row.charged2 : chargeds.includes(row.charged2)&&row.charged1!==row.charged2
 );
}
function createSharedMetaEditor(opts){
 const P=opts.idPrefix||'metaEditor';
 const byId=id=>document.getElementById(id);
 function mk(tag,text,parent,cls){
  const n=document.createElement(tag);
  if(text!=null&&text!=='')n.textContent=text;
  if(cls)n.className=cls;
  if(parent)parent.append(n);
  return n;
 }
 let draft=null,limit=50,nextUid=1,jumpedUid=null;
 const expandedUids=new Set();
 let openPicker=null; // {uid, slot, filter}
 let langPrefs=readMetaEditorLangPrefs();
 let mounted=false;
 const refs={};

 function ensureMount(){
  const root=opts.getRoot();
  if(!root)return false;
  if(mounted&&refs.rows)return true;
  root.replaceChildren();
  const layout=mk('div','',root,'meta-editor-layout');
  const sidebar=mk('aside','',layout,'meta-editor-sidebar');
  const nav=mk('details','',sidebar,'meta-editor-nav');nav.id=P+'Nav';
  if(typeof window!=='undefined'&&typeof window.matchMedia==='function'&&window.matchMedia('(min-width: 1024px)').matches){
   nav.open=true;
  }
  mk('summary','ナビ・50件以降ジャンプ・表示言語',nav);
  const navBody=mk('div','',nav,'meta-editor-nav-body');

  const navSecGroup=mk('div','',navBody,'meta-nav-group');
  mk('span','セクション移動',navSecGroup,'meta-nav-title');
  const navLinks=mk('div','',navSecGroup,'meta-nav-links');
  for(const [label,key] of [['検索・追加','addSection'],['ジャンプ','jumpSection'],['保存・言語','saveSection'],['一覧先頭','listSection']]){
   const b=mk('button',label,navLinks,'secondary meta-nav-btn');b.type='button';
   b.onclick=()=>{refs[key]?.scrollIntoView?.({block:'start'});};
  }

  const navRangeGroup=mk('div','',navBody,'meta-nav-group');
  mk('span','50件ごとジャンプ',navRangeGroup,'meta-nav-title');
  const navRanges=mk('div','',navRangeGroup,'meta-nav-ranges');navRanges.id=P+'Ranges';

  const main=mk('div','',layout,'meta-editor-main');

  // 1. Top Search & Quick-Add
  const addSection=mk('div','',main,'meta-editor-panel');addSection.id=P+'AddSection';
  const addLbl=mk('label','ポケモンを検索して先頭に追加',addSection);addLbl.setAttribute?.('for',P+'AddSearch');
  const addSearch=mk('input','',addSection);addSearch.id=P+'AddSearch';addSearch.type='search';addSearch.setAttribute?.('autocomplete','off');addSearch.setAttribute?.('placeholder','例：ピクシー / Clefable（選ぶと先頭に追加）');
  const addResults=mk('div','',addSection,'meta-search-results');addResults.id=P+'AddResults';addResults.setAttribute?.('role','listbox');addResults.hidden=true;

  // 2. Jump (including 50+)
  const jumpSection=mk('div','',main,'meta-editor-panel');jumpSection.id=P+'JumpSection';
  const jumpGrid=mk('div','',jumpSection,'meta-jump-grid');
  const jumpCol1=mk('div','',jumpGrid);
  const jumpLbl=mk('label','番号・名前でジャンプ（50件以降も可）',jumpCol1);jumpLbl.setAttribute?.('for',P+'JumpInput');
  const jumpBar=mk('div','',jumpCol1,'meta-jump-bar');
  const jumpInput=mk('input','',jumpBar);jumpInput.id=P+'JumpInput';jumpInput.type='search';jumpInput.setAttribute?.('autocomplete','off');jumpInput.setAttribute?.('placeholder','例：55 / ピクシー / Clefable');
  const jumpGo=mk('button','移動',jumpBar,'secondary');jumpGo.id=P+'JumpGo';jumpGo.type='button';
  const jumpResults=mk('div','',jumpCol1,'meta-search-results');jumpResults.id=P+'JumpResults';jumpResults.hidden=true;

  const jumpCol2=mk('div','',jumpGrid);
  const rangeLbl=mk('label','範囲ジャンプ',jumpCol2);rangeLbl.setAttribute?.('for',P+'JumpRange');
  const jumpRange=mk('select','',jumpCol2);jumpRange.id=P+'JumpRange';

  // 3. Preset Name, Language, Overwrite & Save As
  const saveSection=mk('div','',main,'meta-editor-panel');saveSection.id=P+'SaveSection';
  const copyName=mk('div','',saveSection);copyName.id=P+'CopyName';
  const nameLbl=mk('label','プリセット名',copyName);nameLbl.setAttribute?.('for',P+'Name');
  const nameInput=mk('input','',copyName);nameInput.id=P+'Name';nameInput.setAttribute?.('maxlength','60');nameInput.setAttribute?.('placeholder','プリセット名を入力');

  const langBar=mk('div','',saveSection,'meta-lang-bar');langBar.setAttribute?.('role','group');langBar.setAttribute?.('aria-label','種族と技の表示言語');
  const spGroup=mk('div','',langBar,'meta-lang-group');
  mk('span','種族表示',spGroup,'meta-lang-label');
  const langSpJa=mk('button','日本語',spGroup,'secondary meta-lang-btn');langSpJa.id=P+'LangSpeciesJa';langSpJa.type='button';
  const langSpEn=mk('button','English',spGroup,'secondary meta-lang-btn');langSpEn.id=P+'LangSpeciesEn';langSpEn.type='button';

  const mvGroup=mk('div','',langBar,'meta-lang-group');
  mk('span','技表示',mvGroup,'meta-lang-label');
  const langMvJa=mk('button','日本語',mvGroup,'secondary meta-lang-btn');langMvJa.id=P+'LangMoveJa';langMvJa.type='button';
  const langMvEn=mk('button','English',mvGroup,'secondary meta-lang-btn');langMvEn.id=P+'LangMoveEn';langMvEn.type='button';

  const saveActions=mk('div','',saveSection,'actions meta-save-actions');
  const saveBtn=mk('button','上書き保存',saveActions);saveBtn.id=P+'Save';saveBtn.type='button';
  const saveAsBtn=mk('button','別名保存',saveActions,'secondary');saveAsBtn.id=P+'SaveAs';saveAsBtn.type='button';
  const undoBtn=mk('button','削除を戻す',saveActions,'secondary');undoBtn.id=P+'Undo';undoBtn.type='button';undoBtn.disabled=true;
  const cancelBtn=mk('button','破棄して閉じる',saveActions,'secondary');cancelBtn.id=P+'Cancel';cancelBtn.type='button';
  const statusEl=mk('p','',saveSection,'note');statusEl.id=P+'Status';statusEl.setAttribute?.('role','status');statusEl.setAttribute?.('aria-live','polite');

  // 4. Filter, Count & Card List
  const listSection=mk('div','',main,'meta-editor-list-head');listSection.id=P+'ListSection';
  const filterLbl=mk('label','一覧内を絞り込む',listSection);filterLbl.setAttribute?.('for',P+'Filter');
  const filterInput=mk('input','',listSection);filterInput.id=P+'Filter';filterInput.type='search';filterInput.setAttribute?.('autocomplete','off');filterInput.setAttribute?.('placeholder','種族名・技名で絞り込み');
  const countEl=mk('p','',listSection,'note');countEl.id=P+'Count';
  const rowsEl=mk('div','',main);rowsEl.id=P+'Rows';
  const moreBtn=mk('button','さらに50件を表示',main,'secondary');moreBtn.id=P+'More';moreBtn.type='button';moreBtn.hidden=true;

  Object.assign(refs,{
   root,nav,navRanges,addSection,jumpSection,saveSection,listSection,
   addSearch,addResults,jumpInput,jumpGo,jumpResults,jumpRange,
   copyName,nameInput,langSpJa,langSpEn,langMvJa,langMvEn,
   saveBtn,saveAsBtn,undoBtn,cancelBtn,statusEl,filterInput,countEl,rows:rowsEl,moreBtn,
  });

  function setLang(kind,val){
   langPrefs={...langPrefs,[kind]:val==='en'?'en':'ja'};
   writeMetaEditorLangPrefs(langPrefs);
   syncLangButtons();
   renderAddSuggestions();
   renderJumpSuggestions();
   render();
  }
  langSpJa.onclick=()=>setLang('species','ja');
  langSpEn.onclick=()=>setLang('species','en');
  langMvJa.onclick=()=>setLang('move','ja');
  langMvEn.onclick=()=>setLang('move','en');

  addSearch.oninput=()=>renderAddSuggestions();
  addSearch.onfocus=()=>{if(addSearch.value.trim())renderAddSuggestions();};
  jumpInput.oninput=()=>renderJumpSuggestions();
  jumpGo.onclick=()=>executeJump();
  jumpRange.onchange=()=>{
   const start=Number(jumpRange.value);
   if(Number.isInteger(start)&&start>=0)jumpToIndex(start);
  };
  filterInput.oninput=()=>{limit=50;render();};
  moreBtn.onclick=()=>{limit+=50;render();};
  saveBtn.onclick=()=>save('update');
  saveAsBtn.onclick=()=>save('create');
  undoBtn.onclick=()=>{
   if(!draft?.undo||opts.isBlocked())return;
   draft.rows.splice(draft.undo.index,0,draft.undo.row);
   draft.undo=null;draft.dirty=true;
   render();syncControls();
  };
  cancelBtn.onclick=()=>close();

  mounted=true;
  syncLangButtons();
  return true;
 }

 function syncLangButtons(){
  if(!refs.langSpJa)return;
  refs.langSpJa.setAttribute?.('aria-pressed',String(langPrefs.species==='ja'));
  refs.langSpEn.setAttribute?.('aria-pressed',String(langPrefs.species==='en'));
  refs.langMvJa.setAttribute?.('aria-pressed',String(langPrefs.move==='ja'));
  refs.langMvEn.setAttribute?.('aria-pressed',String(langPrefs.move==='en'));
 }

 function setStatus(text){
  if(refs.statusEl)refs.statusEl.textContent=text;
 }

 function canOverwrite(){
  return Boolean(draft&&['custom','legacy'].includes(draft.target?.source));
 }

 function syncControls(){
  const blocked=opts.isBlocked();
  const openBtn=opts.getOpenButton?.();
  if(openBtn)openBtn.disabled=blocked||!opts.getSelectedMeta()||!!draft;
  if(!refs.saveBtn)return;
  const editable=canOverwrite();
  refs.saveBtn.disabled=blocked||!draft||!editable;
  refs.saveBtn.title=editable?'選択中のプリセットを上書き保存':'公式プリセットは上書き不可。別名保存を使用してください';
  refs.saveBtn.className=editable?'':'secondary';
  refs.saveAsBtn.disabled=blocked||!draft;
  refs.saveAsBtn.className=editable?'secondary':'';
  refs.cancelBtn.disabled=opts.isWorking?.()||false;
  refs.undoBtn.disabled=blocked||!draft?.undo;
  if(refs.addSearch)refs.addSearch.disabled=blocked||!draft||draft.rows.length>=500;
 }

 function addSpeciesToTop(sid){
  if(!draft||opts.isBlocked())return false;
  if(draft.rows.length>=500){setStatus('メタ一覧は最大500構成までです。');return false;}
  const cat=opts.getCatalog();
  if(!cat?.[sid])return false;
  const def=metaEditorDefaultMoves(sid,cat);
  const newRow={_uid:nextUid++,species:sid,fast:def.fast,charged1:def.charged1,charged2:def.charged2,invalid:{}};
  draft.rows.unshift(newRow);
  draft.dirty=true;
  jumpedUid=newRow._uid;
  if(refs.filterInput)refs.filterInput.value='';
  if(refs.addSearch)refs.addSearch.value='';
  if(refs.addResults){refs.addResults.replaceChildren();refs.addResults.hidden=true;}
  setStatus(metaEditorFormatSpecies(sid,langPrefs.species,cat)+' を先頭に追加しました（標準技を設定）。カードをタップすると技を展開できます。');
  render();
  syncControls();
  return true;
 }

 function renderAddSuggestions(){
  if(!refs.addSearch||!refs.addResults)return;
  const q=refs.addSearch.value;
  const matches=metaEditorSearchSpecies(q,opts.getCatalog());
  refs.addResults.replaceChildren();
  if(!matches.length){refs.addResults.hidden=true;return;}
  const cat=opts.getCatalog();
  for(const m of matches){
   const b=mk('button',metaEditorFormatSpecies(m.sid,langPrefs.species,cat),refs.addResults);
   b.type='button';b.setAttribute?.('role','option');b.dataset&&(b.dataset.species=m.sid);
   b.onclick=()=>addSpeciesToTop(m.sid);
  }
  refs.addResults.hidden=false;
 }

 function jumpToIndex(index){
  if(!draft||index<0||index>=draft.rows.length)return false;
  if(refs.filterInput&&refs.filterInput.value){refs.filterInput.value='';}
  if(index>=limit)limit=Math.min(draft.rows.length,Math.max(limit,index+25));
  const row=draft.rows[index];
  jumpedUid=row._uid;
  if(refs.jumpResults){refs.jumpResults.replaceChildren();refs.jumpResults.hidden=true;}
  render();
  const card=refs.rows?.children?.find?.(c=>Number(c?.dataset?.metaIndex)===index)||refs.rows?.querySelector?.('[data-meta-index="'+index+'"]');
  card?.scrollIntoView?.({block:'center'});
  const toggle=card?.querySelector?.('.meta-edit-toggle');
  toggle?.focus?.();
  setStatus((index+1)+'件目（'+metaEditorFormatSpecies(row.species,langPrefs.species,opts.getCatalog())+'）へ移動しました。');
  return true;
 }

 function findJumpMatches(query){
  if(!draft)return [];
  const raw=String(query||'').trim();
  if(!raw)return [];
  const cat=opts.getCatalog();
  const numMatch=raw.match(/^#?(\d+)$/);
  if(numMatch){
   const idx=Number(numMatch[1])-1;
   if(idx>=0&&idx<draft.rows.length)return [{index:idx,row:draft.rows[idx]}];
   return [];
  }
  const q=metaEditorNormKey(raw);
  const out=[];
  for(let i=0;i<draft.rows.length;i++){
   const r=draft.rows[i],p=cat?.[r.species]||{};
   const terms=[r.species,p.name,p.name_ja,...(p.aliases||[]),metaEditorFormatSpecies(r.species,'ja',cat),metaEditorFormatSpecies(r.species,'en',cat)].filter(Boolean).map(metaEditorNormKey);
   if(terms.some(t=>t.includes(q)))out.push({index:i,row:r});
   if(out.length>=15)break;
  }
  return out;
 }

 function renderJumpSuggestions(){
  if(!refs.jumpInput||!refs.jumpResults||!draft)return;
  const matches=findJumpMatches(refs.jumpInput.value);
  refs.jumpResults.replaceChildren();
  if(!matches.length){refs.jumpResults.hidden=true;return;}
  const cat=opts.getCatalog();
  for(const m of matches){
   const b=mk('button','#'+(m.index+1)+' '+metaEditorFormatSpecies(m.row.species,langPrefs.species,cat),refs.jumpResults);
   b.type='button';
   b.onclick=()=>{refs.jumpInput.value='';jumpToIndex(m.index);};
  }
  refs.jumpResults.hidden=false;
 }

 function executeJump(){
  if(!draft||!refs.jumpInput)return;
  const matches=findJumpMatches(refs.jumpInput.value);
  if(!matches.length){setStatus('一致する番号・ポケモンが一覧に見つかりません（1〜'+draft.rows.length+'件）。');return;}
  refs.jumpInput.value='';
  jumpToIndex(matches[0].index);
 }

 function renderRangeNavigation(){
  if(!draft||!refs.jumpRange||!refs.navRanges)return;
  const total=draft.rows.length;
  refs.jumpRange.replaceChildren();
  refs.navRanges.replaceChildren();
  const placeholder=document.createElement('option');placeholder.value='';placeholder.textContent='範囲を選ぶ（全'+total+'件）';
  refs.jumpRange.append(placeholder);
  for(let start=0;start<total;start+=50){
   const end=Math.min(start+50,total);
   const text=(start+1)+'〜'+end+'件';
   const opt=document.createElement('option');opt.value=String(start);opt.textContent=text;
   refs.jumpRange.append(opt);
   const btn=mk('button',text,refs.navRanges,'secondary meta-range-btn');
   btn.type='button';btn.dataset&&(btn.dataset.rangeStart=String(start));
   btn.onclick=()=>jumpToIndex(start);
  }
 }

 function renderMovePicker(slotWrap,row,slotKey,poolIds){
  const moves=opts.getMoves();
  const otherCharged=slotKey==='charged1'?row.charged2:(slotKey==='charged2'?row.charged1:'');
  const picker=mk('div','',slotWrap,'meta-move-picker');
  const bar=mk('div','',picker,'meta-move-picker-bar');
  const qInput=mk('input','',bar);qInput.type='search';qInput.setAttribute?.('autocomplete','off');
  qInput.setAttribute?.('placeholder','技を絞り込み（日/英）');
  qInput.value=openPicker?.filter||'';
  const clearIn=mk('button','クリア',bar,'secondary');clearIn.type='button';
  clearIn.onclick=()=>{
   if(opts.isBlocked())return;
   row[slotKey]='';row.invalid[slotKey]=true;draft.dirty=true;
   openPicker={uid:row._uid,slot:slotKey,filter:''};
   render();
  };
  const closeIn=mk('button','閉じる',bar,'secondary');closeIn.type='button';
  closeIn.onclick=()=>{openPicker=null;render();};
  const list=mk('div','',picker,'meta-move-options');

  function drawOptions(filterText){
   list.replaceChildren();
   const q=metaEditorNormKey(filterText);
   const filtered=poolIds.filter(id=>{
    if(!q)return true;
    const m=moves?.[id]||{};
    return [id,m.name,m.name_ja].filter(Boolean).map(metaEditorNormKey).some(t=>t.includes(q));
   });
   if(!filtered.length){mk('p','一致する技候補がありません',list,'note');return;}
   for(const id of filtered){
    const chosen=row[slotKey]===id;
    const dup=Boolean(otherCharged&&otherCharged===id);
    const label=metaEditorFormatMove(id,langPrefs.move,moves)+(dup?' (使用中)':'');
    const b=mk('button',label,list,'meta-move-option');
    b.type='button';b.disabled=dup||opts.isBlocked();
    b.setAttribute?.('aria-pressed',String(chosen));
    b.dataset&&(b.dataset.moveId=id);
    b.onclick=()=>{
     if(opts.isBlocked()||dup)return;
     row[slotKey]=id;
     delete row.invalid[slotKey];
     draft.dirty=true;
     openPicker=null;
     render();
    };
   }
  }
  qInput.oninput=()=>{if(openPicker)openPicker.filter=qInput.value;drawOptions(qInput.value);};
  drawOptions(qInput.value);
 }

 function render(){
  if(!draft||!ensureMount())return;
  syncLangButtons();
  renderRangeNavigation();
  const cat=opts.getCatalog(),moves=opts.getMoves();
  const root=refs.rows;root.replaceChildren();
  const filter=metaEditorNormKey(refs.filterInput?.value||'');
  const filtered=draft.rows.map((row,index)=>({row,index})).filter(({row})=>{
   if(!filter)return true;
   const p=cat?.[row.species]||{};
   const terms=[
    row.species,p.name,p.name_ja,...(p.aliases||[]),
    metaEditorFormatSpecies(row.species,'ja',cat),metaEditorFormatSpecies(row.species,'en',cat),
    row.fast,row.charged1,row.charged2,
    ...[row.fast,row.charged1,row.charged2].flatMap(id=>[moves?.[id]?.name,moves?.[id]?.name_ja]),
   ].filter(Boolean).map(metaEditorNormKey);
   return terms.some(t=>t.includes(filter));
  });
  const shown=filtered.slice(0,limit);
  refs.countEl.textContent=draft.rows.length+'構成 / 表示 '+shown.length+'件'+(filter?'（絞り込み '+filtered.length+'件）':'')+(draft.dirty?'・未保存':'');

  for(const {row,index} of shown){
   const valid=metaEditorValidRow(row,cat);
   const expanded=expandedUids.has(row._uid);
   const speciesText=metaEditorFormatSpecies(row.species,langPrefs.species,cat);
   const rowCls='meta-edit-row'+(!valid?' is-invalid':'')+(jumpedUid===row._uid?' is-jumped':'');
   const card=mk('div','',root,rowCls);
   if(card.dataset){card.dataset.metaIndex=String(index);card.dataset.metaUid=String(row._uid);}

   // Collapsed header: ONLY index + single-language Pokémon name (+ expand/delete)
   const head=mk('div','',card,'meta-edit-head');
   const toggle=mk('button','',head,'meta-edit-toggle');
   toggle.type='button';toggle.setAttribute?.('aria-expanded',String(expanded));
   mk('span','#'+(index+1),toggle,'meta-edit-num');
   mk('span',speciesText,toggle,'meta-edit-name');
   if(!valid)mk('span','要確認',toggle,'meta-edit-warn');
   mk('span',expanded?'▾':'▸',toggle,'meta-edit-chev');
   toggle.onclick=()=>{
    if(expandedUids.has(row._uid)){
     expandedUids.delete(row._uid);
     if(openPicker?.uid===row._uid)openPicker=null;
    }else{
     expandedUids.add(row._uid);
    }
    render();
   };

   const remove=mk('button','×',head,'secondary meta-edit-remove');
   remove.type='button';remove.setAttribute?.('aria-label',speciesText+'の構成を削除');
   remove.disabled=opts.isBlocked();
   remove.onclick=()=>{
    if(opts.isBlocked())return;
    draft.undo={index,row};
    draft.rows.splice(index,1);
    expandedUids.delete(row._uid);
    if(openPicker?.uid===row._uid)openPicker=null;
    draft.dirty=true;
    render();syncControls();
   };

   // Expanded body: one-tap move triggers + one-tap clear + candidate picker
   if(expanded){
    const body=mk('div','',card,'meta-edit-body');
    const clone=mk('button','構成を複製',body,'secondary meta-edit-clone');
    clone.type='button';
    clone.setAttribute?.('aria-label',speciesText+'の構成を複製');
    clone.disabled=opts.isBlocked()||draft.rows.length>=500;
    clone.onclick=()=>{
     if(opts.isBlocked()||draft.rows.length>=500)return;
     const copy={...row,_uid:nextUid++,invalid:{...row.invalid},_copied:true};
     draft.rows.unshift(copy);
     draft.dirty=true;
     expandedUids.delete(row._uid);
     expandedUids.add(copy._uid);
     jumpedUid=copy._uid;
     openPicker=null;
     if(refs.filterInput)refs.filterInput.value='';
     render();
     const card=refs.rows.querySelector?.('[data-meta-index="0"]');
     card?.scrollIntoView?.({block:'nearest'});
     card?.querySelector?.('.meta-edit-toggle')?.focus?.();
     setStatus(speciesText+'の構成を先頭に複製しました。両方を残すには、複製したカードの技を1つ以上変えてください。');
    };
    const fields=mk('div','',body,'meta-edit-fields');
    const p=cat?.[row.species]||{};
    for(const [slotKey,slotLabel,poolKey] of [['fast','通常技','fastMoves'],['charged1','ゲージ技1','chargedMoves'],['charged2','ゲージ技2','chargedMoves']]){
     const poolIds=Array.isArray(p[poolKey])?p[poolKey]:[];
     const slotWrap=mk('div','',fields,'meta-move-slot');
     mk('span',slotLabel,slotWrap,'meta-move-slot-label');
     if(slotKey==='charged2'&&new Set(poolIds).size===1){
      mk('span','なし（覚えるゲージ技は1種類）',slotWrap,'meta-move-trigger-text');
      continue;
     }
     const ctrl=mk('div','',slotWrap,'meta-move-control');
     const currentVal=row[slotKey]||'';
     const moveText=currentVal?metaEditorFormatMove(currentVal,langPrefs.move,moves):'未選択';
     const isOpen=openPicker?.uid===row._uid&&openPicker?.slot===slotKey;
     const trigger=mk('button','',ctrl,'meta-move-trigger'+(!currentVal?' is-empty':''));
     trigger.type='button';trigger.disabled=opts.isBlocked();
     trigger.setAttribute?.('aria-expanded',String(isOpen));
     trigger.setAttribute?.('aria-label',speciesText+' '+slotLabel);
     if(trigger.dataset){trigger.dataset.moveSlot=slotKey;trigger.dataset.moveId=currentVal;}
     mk('span',moveText,trigger,'meta-move-trigger-text');
     mk('span',isOpen?'▴':'▾',trigger);
     trigger.onclick=()=>{
      if(opts.isBlocked())return;
      openPicker=isOpen?null:{uid:row._uid,slot:slotKey,filter:''};
      render();
     };

     const clearBtn=mk('button','クリア',ctrl,'secondary meta-move-clear');
     clearBtn.type='button';clearBtn.disabled=opts.isBlocked();
     clearBtn.setAttribute?.('aria-label',speciesText+' '+slotLabel+'をクリア');
     if(clearBtn.dataset)clearBtn.dataset.moveClear=slotKey;
     clearBtn.onclick=()=>{
      if(opts.isBlocked())return;
      row[slotKey]='';
      row.invalid[slotKey]=true;
      draft.dirty=true;
      openPicker={uid:row._uid,slot:slotKey,filter:''};
      render();
     };
     if(isOpen)renderMovePicker(slotWrap,row,slotKey,poolIds);
    }
    if(!valid){
     mk('p','通常技とゲージ技を候補から選択してください（覚えるゲージ技が2種類以上なら、異なる2つを選択）。',body,'meta-edit-error');
    }
   }
  }
  refs.moreBtn.hidden=filtered.length<=limit;
  syncControls();
 }

 async function open(){
  const selected=opts.getSelectedMeta();
  const state=opts.getMetaState();
  if(opts.isBlocked()||!selected||draft)return;
  ensureMount();
  const target={...selected},revision=state?.revision??0;
  opts.setWorking(true);
  try{
   const data=await opts.apiCall('meta-preset-export',{id:target.id,expected_sha256:target.sha256});
   const latestSelected=opts.getSelectedMeta();
   if(latestSelected?.id!==target.id||latestSelected?.sha256!==target.sha256)throw Error('メタが変わりました。もう一度開いてください。');
   if(data.id!==target.id||data.sha256!==target.sha256)throw Error('取得したメタが一致しません');
   const rows=String(data.csv||'').trim().split(/\r?\n/).filter(Boolean).map(line=>{
    const fields=line.split(',').map(x=>x.trim());
    if(fields.length!==4)throw Error('メタの列を読み取れません');
    return {_uid:nextUid++,species:fields[0].replace(/-shadow$/,''),fast:fields[1],charged1:fields[2],charged2:fields[3],invalid:{}};
   });
   if(!rows.length||rows.length>500)throw Error('編集対象は1〜500構成です');
   draft={target,revision,rows,dirty:false,undo:null};
   limit=50;jumpedUid=null;expandedUids.clear();openPicker=null;
   langPrefs=readMetaEditorLangPrefs();
   const editable=['custom','legacy'].includes(target.source);
   refs.nameInput.value=editable?target.name:(target.name.slice(0,54)+'（編集）');
   if(refs.filterInput)refs.filterInput.value='';
   if(refs.addSearch)refs.addSearch.value='';
   if(refs.addResults){refs.addResults.replaceChildren();refs.addResults.hidden=true;}
   if(refs.jumpInput)refs.jumpInput.value='';
   if(refs.jumpResults){refs.jumpResults.replaceChildren();refs.jumpResults.hidden=true;}
   refs.root.hidden=false;
   opts.onStateChange?.(draft);
   render();
   setStatus(editable?'上書き保存または別名保存ができます。カードをタップして技を編集してください。':'公式プリセットは別名保存で編集できます。カードをタップして技を編集してください。');
  }catch(e){opts.onNotice?.(e.message,true);}
  finally{opts.setWorking(false);syncControls();if(draft)render();}
 }

 async function save(explicitMode){
  if(opts.isBlocked()||!draft)return;
  const mode=explicitMode||(canOverwrite()?'update':'create');
  if(mode==='update'&&!canOverwrite()){
   setStatus('公式プリセットは上書きできません。「別名保存」で新しい名前を付けて保存してください。');
   return;
  }
  const cat=opts.getCatalog();
  if(!draft.rows.length||draft.rows.some(r=>!metaEditorValidRow(r,cat))){
   setStatus('各行のポケモンと技を確認してください。ゲージ技が2種類以上ある場合は異なる2つ、1種類だけの場合は1つを指定してください。');
   render();
   return;
  }
  const rowKey=r=>[r.species,r.fast,r.charged1,r.charged2].join(',');
  const rowCounts=new Map;
  for(const row of draft.rows){
   const key=rowKey(row);
   rowCounts.set(key,(rowCounts.get(key)||0)+1);
  }
  if(draft.rows.some(row=>row._copied&&rowCounts.get(rowKey(row))>1)){
   setStatus('複製した構成が既存の構成と同じです。両方を残すには技を1つ以上変えてください。');
   return;
  }
  const presetName=(refs.nameInput?.value||'').trim();
  if(mode==='create'&&!presetName){
   setStatus('別名保存するプリセット名を入力してください。');
   return;
  }
  const currentDraft=draft;
  const content=currentDraft.rows.map(r=>[r.species,r.fast,r.charged1,r.charged2].join(',')).join('\n')+'\n';
  opts.setWorking(true);syncControls();render();
  try{
   const preview=await opts.apiCall('meta-preview',{csv:content});
   const saved=await opts.apiCall('meta-preset-save',{
    action:mode==='update'?'update':'create',
    id:currentDraft.target.id,
    revision:currentDraft.revision,
    expected_previous_sha256:currentDraft.target.sha256,
    expected_sha256:preview.sha256,
    csv:content,
    name:presetName,
    exact_rows:true,
   });
   draft=null;expandedUids.clear();openPicker=null;jumpedUid=null;
   refs.root.hidden=true;
   opts.onStateChange?.(null);
   await opts.onSaved?.(saved,preview,mode);
  }catch(e){
   setStatus('保存できませんでした。編集内容は残っています：'+e.message);
  }finally{
   opts.setWorking(false);syncControls();if(draft)render();
  }
 }

 function close(){
  if(opts.isWorking?.())return;
  draft=null;expandedUids.clear();openPicker=null;jumpedUid=null;
  if(refs.root)refs.root.hidden=true;
  opts.onStateChange?.(null);
  syncControls();
 }

 return {
  open,save,close,render,syncControls,addSpeciesToTop,jumpToIndex,
  getDraft:()=>draft,
  getLangPrefs:()=>({...langPrefs}),
  setLangPrefs:(next)=>{langPrefs={species:next?.species==='en'?'en':'ja',move:next?.move==='en'?'en':'ja'};writeMetaEditorLangPrefs(langPrefs);syncLangButtons();render();},
 };
}
/*SHARED_META_EDITOR_JS_END*/
let metaDraft=null;
function metaEditorBlocked(){return active||metaWorking||!!batchState||!!runRef;}
function metaInputKey(value){return metaEditorNormKey(value);}
function metaResolveSpecies(value){const key=metaInputKey(value);const matches=Object.entries(catalog).filter(([sid,p])=>[sid,p.name,p.name_ja,...(p.aliases||[]),metaEditorFormatSpecies(sid,'ja',catalog),metaEditorFormatSpecies(sid,'en',catalog)].some(v=>v&&metaInputKey(v)===key));return matches.length===1?matches[0][0]:null;}
function metaResolveMove(value,ids){const key=metaInputKey(value);const matches=ids.filter(id=>[id,moveCatalog[id]?.name,moveCatalog[id]?.name_ja].some(v=>v&&metaInputKey(v)===key));return matches.length===1?matches[0]:null;}
const selectionMetaEditor=createSharedMetaEditor({
 idPrefix:'metaEditor',
 getRoot:()=>el('metaEditor'),
 getOpenButton:()=>el('metaEdit'),
 getCatalog:()=>catalog,
 getMoves:()=>moveCatalog,
 getSelectedMeta:()=>chosenMeta(),
 getMetaState:()=>metaState,
 isBlocked:()=>metaEditorBlocked(),
 isWorking:()=>metaWorking,
 setWorking:v=>{metaWorking=v;syncMetaControls();},
 apiCall:(path,body)=>api(path,body),
 onStateChange:d=>{metaDraft=d;syncMetaControls();},
 onNotice:(msg,err)=>metaNotice(msg,err),
 onSaved:(saved,preview)=>{
  metaState=saved;selectedMetaId=saved.saved_id;metaDraft=null;clearMetaExport();renderMetaChoices();
  metaNotice('保存しました。'+preview.rows+'構成を計算対象にします。削除した構成は自動補完しません。');
 },
});
function syncMetaEditor(){selectionMetaEditor.syncControls();}
async function openMetaEditor(){return selectionMetaEditor.open();}
function renderMetaEditor(){return selectionMetaEditor.render();}
async function saveMetaEditor(mode){return selectionMetaEditor.save(mode);}
el('metaEdit').onclick=openMetaEditor;

function chosenMeta(){return metaState?.items.find(p=>p.id===selectedMetaId);}
function syncMetaControls(){
 el('metaDefault').disabled=!!chosenMeta()?.default||active||metaWorking||!!batchState||!!runRef;
 el('metaDownload').disabled=metaExportWorking||!chosenMeta();
 el('metaCompact').disabled=active||metaWorking||!!batchState||!!runRef||!['custom','legacy'].includes(chosenMeta()?.source);
 el('metaExport').disabled=metaExportWorking||!chosenMeta()||chosenMeta().available===false;
 const blocked=active||metaWorking||!!batchState||!!runRef||!!metaDraft;
 el('metaFavorite').disabled=blocked;el('metaDefault').disabled=el('metaDefault').disabled||!!metaDraft;
 for(const id of ['metaSaveMode','metaChoose','metaAll','metaFavorite','metaName','metaFile','metaText','metaTextPreview','metaApply'])el(id).disabled=blocked;
 for(const button of el('metaQuick').children)button.disabled=blocked;
 el('metaReload').disabled=active||metaWorking||!!metaDraft;
 el('metaApply').disabled=blocked||!metaPending||!metaState;
 el('run').disabled=active||metaWorking||!metaState||!!metaDraft;syncMetaEditor();
}
function renderMetaChoices(){
 if(!metaState)return;
 const current=chosenMeta();
 el('selectedMeta').textContent=current?current.name:'メタプリセットを選択してください';
 el('metaCurrentCount').textContent=current?current.rows+'構成':'';
 el('metaCurrentBadges').replaceChildren();
 if(current?.default)node('span','デフォルト',el('metaCurrentBadges'),'meta-tag');
 if(current?.favorite)node('span','★ お気に入り',el('metaCurrentBadges'),'meta-tag meta-star');
 el('metaStatus').textContent='公式プリセット取得日：'+metaState.retrieved+' / カスタム '+metaState.items.filter(p=>p.source==='custom').length+'件';
 el('metaFavorite').textContent=current?.favorite?'★ お気に入り':'☆ お気に入り';
 el('metaFavorite').setAttribute?.('aria-pressed',String(!!current?.favorite));
 el('metaFavorite').setAttribute?.('aria-label',current?.favorite?'お気に入りから外す':'お気に入りに追加');
 el('metaDefault').textContent=current?.default?'✓ デフォルト':'デフォルトにする';
 el('metaDefault').className='secondary'+(current?.default?' is-set':'');
 el('metaPresetNote').textContent=current?.note||'デフォルトは次回接続時の初期値です。今回だけ選び替えてもデフォルトは変わりません。';
 const ordered=metaState.items.filter(p=>p.available!==false).slice().sort((a,b)=>Number(b.default)-Number(a.default)||Number(b.favorite)-Number(a.favorite));
 el('metaQuick').replaceChildren();
 for(const p of ordered.slice(0,4)){
  const button=document.createElement('button');button.type='button';button.className='meta-chip';button.title=p.name;
  const mark=node('span',p.id===selectedMetaId?'✓':'○',button,'meta-chip-mark');mark.setAttribute?.('aria-hidden','true');
  node('span',p.name,button,'meta-chip-name');
  if(p.default)node('span','既定',button,'meta-tag');
  if(p.favorite)node('span','★',button,'meta-tag meta-star');
  button.setAttribute?.('aria-label',p.name+(p.default?'、デフォルト':'')+(p.favorite?'、お気に入り':''));
  button.setAttribute?.('aria-pressed',String(p.id===selectedMetaId));button.onclick=()=>chooseMeta(p.id);el('metaQuick').append(button);
 }
 el('metaAll').replaceChildren();
 for(const p of [...ordered,...metaState.items.filter(p=>p.available===false)]){
  const option=document.createElement('option');option.value=p.id;option.textContent=(p.default?'既定 · ':p.favorite?'★ ':'')+p.name+' / '+p.rows+'構成'+(p.available===false?'（利用不可：'+p.unavailable_reason+'）':'');option.disabled=p.available===false;el('metaAll').append(option);
 }
 el('metaAll').value=selectedMetaId||'';syncMetaControls();
}
function chooseMeta(id){
 if(active||metaWorking||batchState||runRef||metaDraft)return;
 const p=metaState?.items.find(x=>x.id===id);
 if(!p||p.available===false)return;
 selectedMetaId=id;clearMetaExport();renderMetaChoices();el('metaChooser').hidden=true;el('metaChoose').setAttribute?.('aria-expanded','false');
}
async function refreshMetaStatus(initial=false){
 try{
  const previous=chosenMeta();const next=await api('meta-presets');
  metaState=next;
  if(initial||!next.items.some(p=>p.id===selectedMetaId))selectedMetaId=next.default_id;
  if(batchState?.meta_preset_id)selectedMetaId=batchState.meta_preset_id;
  if(previous?.id!==selectedMetaId||previous?.sha256!==chosenMeta()?.sha256)clearMetaExport();
  renderMetaChoices();
 }catch(e){el('selectedMeta').textContent='メタ一覧を取得できません：'+e.message;throw e;}
}
el('metaChoose').onclick=()=>{if(active||metaWorking||batchState||runRef)return;el('metaChooser').hidden=!el('metaChooser').hidden;el('metaChoose').setAttribute?.('aria-expanded',String(!el('metaChooser').hidden));};
el('metaAll').onchange=()=>chooseMeta(el('metaAll').value);
el('metaReload').onclick=async()=>{try{await refreshMetaStatus();metaNotice('一覧を再取得しました。');}catch(e){metaNotice(e.message,true);}};
async function saveMetaPreference(action){
 if(active||metaWorking||batchState||runRef||!chosenMeta()||(action==='default'&&chosenMeta().default))return;
 metaWorking=true;syncMetaControls();
 try{metaState=await api('meta-preset-save',{action,id:selectedMetaId,favorite:!chosenMeta().favorite,revision:metaState.revision});renderMetaChoices();metaNotice('設定を保存しました。');}
 catch(e){metaNotice(e.message,true);}
 finally{metaWorking=false;syncMetaControls();}
}
el('metaFavorite').onclick=()=>saveMetaPreference('favorite');
el('metaDefault').onclick=()=>saveMetaPreference('default');
function clearMetaExport(){
 el('metaExport').textContent='PvPoke用にコピー';el('metaExportStatus').textContent='';
 el('metaExportParts').replaceChildren();el('metaExportParts').hidden=true;
 el('metaExportFallback').hidden=true;el('metaExportText').value='';
}
async function copyMetaPart(csv,button,label){
 el('metaExportFallback').hidden=true;el('metaExportText').value='';
 try{await navigator.clipboard.writeText(csv);button.textContent='コピーしました';el('metaExportStatus').textContent=label+'をコピーしました。PvPokeのImport/Exportに貼り付けてください。';}
 catch{button.textContent='手動コピー欄を表示中';el('metaExportFallback').hidden=false;const area=el('metaExportText');area.value=csv;area.focus?.();area.select?.();el('metaExportStatus').textContent='自動コピーできませんでした。下の欄を選択してコピーしてください。';}
}
el('metaExport').onclick=async()=>{
 if(metaExportWorking||!chosenMeta()||chosenMeta().available===false)return;
 const selected={...chosenMeta()};clearMetaExport();metaExportWorking=true;syncMetaControls();
 el('metaExportStatus').textContent='PvPoke用のデータを準備しています。';
 try{
  const data=await api('meta-preset-export',{id:selected.id,expected_sha256:selected.sha256});
  if(selectedMetaId!==selected.id||chosenMeta()?.sha256!==selected.sha256)return;
  if(data.id!==selected.id||data.sha256!==selected.sha256)throw Error('コピー内容が選択中のメタと一致しません。再取得してください。');
  if(!Array.isArray(data.parts)||!data.parts.length||data.parts.some(p=>typeof p.csv!=='string'||!p.csv.trim()))throw Error('コピー用データが不完全です。一覧を再取得してください。');
  if(data.parts.length===1){await copyMetaPart(data.parts[0].csv,el('metaExport'),data.name+'（'+data.rows+'件）');}
  else{
   el('metaExportStatus').textContent=data.name+'は'+data.rows+'件です。PvPokeの取り込み上限に合わせ、'+data.parts.length+'組に分けています。各組を別のグループとして確認してください。';
   el('metaExportParts').hidden=false;
   data.parts.forEach((part,i)=>{
    const button=document.createElement('button');button.type='button';button.className='secondary';button.textContent=(i+1)+' / '+data.parts.length+'（'+part.start+'〜'+part.end+'件）をコピー';
    button.onclick=()=>{if(chosenMeta()?.id!==selected.id||chosenMeta()?.sha256!==selected.sha256){el('metaExportStatus').textContent='メタが変わりました。もう一度PvPoke用にコピーしてください。';return;}return copyMetaPart(part.csv,button,data.name+' '+(i+1)+' / '+data.parts.length+'組目');};el('metaExportParts').append(button);
   });
  }
 }catch(e){if(selectedMetaId===selected.id)el('metaExportStatus').textContent='コピーできませんでした：'+e.message;}
 finally{metaExportWorking=false;syncMetaControls();}
};
el('metaDownload').onclick=async()=>{
 if(metaExportWorking||!chosenMeta())return;
 const selected={...chosenMeta()};metaExportWorking=true;syncMetaControls();
 try{
  const d=await api('meta-preset-export',{id:selected.id,expected_sha256:selected.sha256});
  if(chosenMeta()?.id!==selected.id||chosenMeta()?.sha256!==selected.sha256)return;
  if(d.id!==selected.id||d.sha256!==selected.sha256||typeof d.csv!=='string')throw Error('取得したメタが一致しません');
  const url=URL.createObjectURL(new Blob(['\ufeff'+d.csv+'\n'],{type:'text/csv;charset=utf-8'}));
  const a=document.createElement('a');a.href=url;a.download=selected.name.replace(/[\\/:*?"<>|]/g,'_')+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  el('metaExportStatus').textContent=d.rows+'構成をCSVでダウンロードしました。';
 }catch(e){el('metaExportStatus').textContent=e.message;}
 finally{metaExportWorking=false;syncMetaControls();}
};
el('metaCompact').onclick=async()=>{
 if(active||metaWorking||batchState||runRef||!chosenMeta())return;
 const selected={...chosenMeta()};metaWorking=true;syncMetaControls();
 try{
  metaState=await api('meta-preset-save',{action:'compact',id:selected.id,expected_previous_sha256:selected.sha256,revision:metaState.revision});
  clearMetaExport();resetMetaUpload();renderMetaChoices();metaNotice('保存されていた手動構成に戻し、必要な追加だけ再判定します。由来不明の構成は保持します。');
 }catch(e){metaNotice(e.message,true);}finally{metaWorking=false;syncMetaControls();}
};
el('metaSaveMode').onchange=()=>{resetMetaUploadPreviewOnly();el('metaApply').textContent={create:'別のプリセットとして保存',append:'選択中へ追加して上書き',replace:'選択中を全置換して保存'}[el('metaSaveMode').value];};
async function previewMetaInput(file=null){
 if(active||metaWorking||batchState||runRef){metaNotice('計算中はメタを更新できません。',true);return;}
 resetMetaUploadPreviewOnly();metaWorking=true;syncMetaControls();metaNotice('メタの内容と技を確認中です。');
 try{
  let content=file?await file.text():el('metaText').value;
  if(file&&el('metaFile').files?.[0]!==file)return;
  if(file){el('metaText').value=content;content=el('metaText').value;} // Textareas normalize CRLF/CR to LF.
  if(!content.trim())throw Error('メタの内容を貼り付けてください。');
  const mode=el('metaSaveMode').value||'create',target={...chosenMeta()};
  if(mode!=='create'&&!['custom','legacy'].includes(target.source))throw Error('公式プリセットは別名で保存してください。');
  let prepared=content;
  if(mode==='append'){
   const previous=await api('meta-preset-export',{id:target.id,expected_sha256:target.sha256});
   if(previous.id!==target.id||previous.sha256!==target.sha256)throw Error('追加先のメタが一致しません');
   prepared=(previous.manual_csv||previous.csv)+'\n'+content;
  }
  const preview=await api('meta-preview',{csv:prepared});
  if((el('metaSaveMode').value||'create')!==mode||chosenMeta()?.id!==target.id||chosenMeta()?.sha256!==target.sha256)return;
  if(el('metaText').value!==content||(file&&el('metaFile').files?.[0]!==file))return;
  metaPending={content,prepared,preview,mode,target};
  if(file&&!el('metaName').value.trim())el('metaName').value=file.name.replace(/\.(txt|csv)$/i,'').slice(0,60);
  const lines=['入力 '+(preview.input_rows??preview.rows)+'行 → 保存 '+preview.rows+'技構成',mode==='create'?'既存のメタは上書きしません。別名で保存します。':target.name+(mode==='append'?'の手動構成へ追加します。自動追加分は再判定します。':'を入力内容で全置換します。')];
  if(preview.duplicate_count){
   lines.push('重複 '+preview.duplicate_count+'行を統合しました。');
   if(preview.duplicate_lines?.length)lines.push('重複した行：'+preview.duplicate_lines.join(', ')+(preview.duplicate_count>preview.duplicate_lines.length?' ほか':''));
  }
  if(preview.custom_stats_count){
   lines.push('レベル・個体値付き '+preview.custom_stats_count+'行：種と技だけを保存します。入力のレベル・個体値は保存・計算に使いません。計算時は選択した対戦相手の個体値条件を使います。');
   if(preview.custom_stats_lines?.length)lines.push('対象行：'+preview.custom_stats_lines.join(', ')+(preview.custom_stats_count>preview.custom_stats_lines.length?' ほか':''));
  }
  el('metaPreview').textContent=lines.join('\n');el('metaPreview').hidden=false;
  metaNotice('内容・保存方法・対象メタを確認して保存してください。');
 }catch(e){metaPending=null;metaNotice(e.message+'（元のメタは変更されていません）',true);}
 finally{metaWorking=false;syncMetaControls();}
}
el('metaTextPreview').onclick=()=>previewMetaInput();
el('metaText').oninput=()=>{resetMetaUploadPreviewOnly();el('metaFile').value='';metaNotice('内容を変更しました。「貼り付けた内容を確認」を押してください。');};
el('metaFile').onchange=async()=>{
 if(active||metaWorking||batchState||runRef)return;
 const selected=el('metaFile').files?.[0];resetMetaUploadPreviewOnly();
 if(!selected){metaNotice('');return;}
 if(!/\.(txt|csv)$/i.test(selected.name)){metaNotice('TXTまたはCSVファイルを選んでください。',true);return;}
 if(!selected.size||selected.size>80000){metaNotice('ファイルは空でない80KB以下のものを選んでください。',true);return;}
 await previewMetaInput(selected);
};
function resetMetaUploadPreviewOnly(){metaPending=null;el('metaApply').disabled=true;el('metaPreview').hidden=true;el('metaPreview').textContent='';}
el('metaCancel').onclick=()=>{if(metaWorking)return;resetMetaUpload();metaNotice('メタの更新を取り消しました。現在のメタをそのまま使用します。');};
el('metaApply').onclick=async()=>{
 if(active||metaWorking||batchState||runRef||!metaPending||!metaState)return;
 if(el('metaText').value!==metaPending.content){resetMetaUploadPreviewOnly();metaNotice('内容が確認後に変わりました。もう一度確認してください。',true);return;}
 if(metaPending.mode==='create'&&!el('metaName').value.trim()){metaNotice('プリセット名を入力してください。',true);return;}
 const {content,prepared,preview,mode,target}=metaPending;
 if(mode!==(el('metaSaveMode').value||'create')||chosenMeta()?.id!==target.id||chosenMeta()?.sha256!==target.sha256){resetMetaUploadPreviewOnly();metaNotice('保存先が変わりました。もう一度確認してください。',true);return;}
 metaWorking=true;syncMetaControls();el('metaCancel').disabled=true;
 try{
  const saved=await api('meta-preset-save',{action:mode==='create'?'create':'update',id:target.id,expected_previous_sha256:target.sha256,name:el('metaName').value.trim(),csv:prepared,expected_sha256:preview.sha256,revision:metaState.revision});
  metaState=saved;selectedMetaId=saved.saved_id;clearMetaExport();resetMetaUpload();el('metaName').value='';renderMetaChoices();
  metaNotice('保存完了：'+preview.rows+'技構成'+(preview.duplicate_count?'（重複'+preview.duplicate_count+'行を統合）':'')+'。今回の計算に選択しました。普段使う場合はデフォルトに指定してください。');
 }catch(e){metaNotice(e.message+'（既存のメタは維持されます。一覧を再取得して確認してください）',true);}
 finally{metaWorking=false;el('metaCancel').disabled=false;syncMetaControls();}
};
let inputPokemonStatus=null,bulkStatusUndo=null;
function statusLabel(status){return {normal:'通常',shadow:'シャドウ',purified:'リトレーン'}[status];}
function variantSpecies(sid,status){
 const base=sid.replace(/_shadow$/, '');
 const target=status==='shadow'?base+'_shadow':base;
 if(status==='purified'&&!catalog[base+'_shadow'])throw Error((catalog[sid]?.name_ja||sid)+'：リトレーン可能なシャドウのデータがありません。全体の変更を中止しました。');
 if(!catalog[target])throw Error((catalog[sid]?.name_ja||sid)+'：'+statusLabel(status)+'のデータがありません。全体の変更を中止しました。');
 return target;
}
function statusJob(job,status){
 const target=variantSpecies(job.candidate.species,status),p=catalog[target];
 let candidate={...job.candidate,species:target};
 const valid=c=>p.fastMoves.includes(c.fast)&&p.chargedMoves.includes(c.charged1)&&p.chargedMoves.includes(c.charged2)&&c.charged1!==c.charged2;
 let warnings=[...(job.warnings||[])];
 if(!valid(candidate)){
  const fallback=p.default_moves||presets.find(x=>x.species===target);
  if(!fallback||!valid(fallback))throw Error((p.name_ja||target)+'：変更先の技構成を確認できません。全体の変更を中止しました。');
  candidate={...candidate,fast:fallback.fast,charged1:fallback.charged1,charged2:fallback.charged2};
  warnings.push('区分変更に伴い技を変更：'+[candidate.fast,candidate.charged1,candidate.charged2].join(' / '));
 }
 const records=(job.source_records||[]).map(r=>({...r,species:variantSpecies(r.species,status),pokemon_status:status,search_string:statusSearch(r.search_string,status)}));
 return {...job,candidate,name:(p.name_ja||p.name||target)+'［'+statusLabel(status)+'］',pokemon_status:status,source_records:records,warnings};
}
function applyBulkStatus(status){
 if(active)return;
 try{
  if(batchState||runRef)throw Error('再開待ちの計算があります。再開して完了してから区分を変更してください。');
  const current=currentCandidate();
  const keep=importedSingle?.candidate.species===current.species&&importedSingle.ivs.trim()===el('ivs').value.trim();
  const jobs=importedJobs||[{...(keep?importedSingle:{}),candidate:current,ivs:el('ivs').value,candidate_count:el('ivs').value.split('\n').filter(x=>x.trim()).length,warnings:keep?importedSingle.warnings:[],source_records:keep?importedSingle.source_records:[]}];
  const next=jobs.map(job=>statusJob(job,status));
  bulkStatusUndo={jobs:JSON.parse(JSON.stringify(jobs)),status:inputPokemonStatus};
  setCandidate(next[0].candidate);el('ivs').value=next[0].ivs;setImportedJobs(next);inputPokemonStatus=status;
  el('bulkStatusUndo').hidden=false;el('results').hidden=true;
  el('bulkStatusNote').textContent=next.length+'種類を'+statusLabel(status)+'に変更しました。個体値・CPはそのままです。変更後に再計算してください。';
  message(el('bulkStatusNote').textContent+next.flatMap(j=>j.warnings).filter(x=>x.startsWith('区分変更')).map(x=>'\n'+x).join(''));
 }catch(e){message(e.message,true);}
}
el('bulkNormal').onclick=()=>applyBulkStatus('normal');
el('bulkShadow').onclick=()=>applyBulkStatus('shadow');
el('bulkPurified').onclick=()=>applyBulkStatus('purified');
el('bulkStatusUndo').onclick=()=>{
 if(active||!bulkStatusUndo)return;
 if(batchState||runRef){message('再開待ちの計算を完了してから元に戻してください。',true);return;}
 const old=bulkStatusUndo;
 setCandidate(old.jobs[0].candidate);el('ivs').value=old.jobs[0].ivs;setImportedJobs(old.jobs);inputPokemonStatus=old.status;
 bulkStatusUndo=null;el('bulkStatusUndo').hidden=true;el('results').hidden=true;el('bulkStatusNote').textContent='直前の区分変更を元に戻しました。';message(el('bulkStatusNote').textContent);
};

function cacheBatch(){try{sessionStorage.setItem('pvpoke-app-batch',JSON.stringify(batchState));}catch{message('再開情報を保存できませんでした。計算が終わるまで画面を開いておいてください。',true);}}
function setImportedJobs(jobs){
 importedSingle=jobs?.length===1?jobs[0]:null;importedJobs=jobs&&jobs.length>1?jobs:null;
 el('queuePanel').hidden=!importedJobs;
 for(const id of ['preset','allSpecies','species','ivs'])el(id).disabled=!!importedJobs;
 el('inputMoves').hidden=!!importedJobs;
 const sid=el('species').value;
 if(el('charged3Wrap'))el('charged3Wrap').hidden=!!importedJobs||!(isMegaSpeciesId(sid)&&catalog[sid]?.extraChargedMoves?.length);
 updateExtraChargedMoveSummary();refreshQueuePreview();
}
async function stopActiveRun(){
 if(!runRef)return;
 if(!stopPromise){
  const ref=runRef;
  stopPromise=(async()=>{
   const response=await api('cancel',{run_ref:ref});
   if(response.state!=='cancelling')return response;
   // Wait for the process group to exit before allowing a new calculation.
   for(let attempt=0;attempt<5;attempt++){
    const status=await api('result',{run_ref:ref,wait_seconds:2});
    if(status.state!=='cancelling'&&status.state!=='running')return status;
   }
   throw Error('サーバーの計算停止を確認できません。後で状態を確認してください。');
  })();
 }
 try{return await stopPromise;}catch(e){stopError=e;throw e;}
}
async function honorStop(){
 if(!stopRequested)return;
 await stopActiveRun();
 throw Error('計算を中止しました');
}
async function finish(result){
 while(result.state==='running'){
  await honorStop();
  const batchSuffix=batchState?' '+(batchState.index+1)+' / '+batchState.jobs.length+'構成':'';
  message('全対面を計算中です。'+batchSuffix);
  const totalJobs=batchState?.jobs?.length||1;
  const doneJobs=batchState?batchState.index:0;
  const subFrac=typeof result.progress==='number'&&Number.isFinite(result.progress)?Math.max(0,Math.min(0.99,result.progress/100)):0;
  let pct=null;
  if(totalJobs>1||subFrac>0)pct=Math.min(99,Math.round(((doneJobs+subFrac)/totalJobs)*100));
  let etaSec=null;
  if(totalJobs===1&&typeof result.eta_seconds==='number'&&result.eta_seconds>0){
   etaSec=result.eta_seconds;
  }else if(totalJobs>1&&(doneJobs+subFrac)>0.05&&appDockState.startedAt){
   const elapsedSec=(Date.now()-appDockState.startedAt)/1000;
   if(elapsedSec>=1.5)etaSec=Math.max(1,Math.round(elapsedSec*(totalJobs-(doneJobs+subFrac))/(doneJobs+subFrac)));
  }else if(typeof result.eta_seconds==='number'&&result.eta_seconds>0){
   etaSec=result.eta_seconds;
  }
  const jobLabel=batchState?.jobs?.[batchState.index]?batchState.jobs[batchState.index].name+'（'+(batchState.index+1)+' / '+totalJobs+'構成）':'全対面を計算中';
  const detailMsg=result.message?jobLabel+'：'+result.message:jobLabel;
  appDockUpdate({progress:pct,etaSeconds:etaSec,message:detailMsg});
  result=await api('result',{run_ref:runRef,wait_seconds:2});
 }
 await honorStop();
 if(result.state!=='done'||!result.complete)throw Error(result.message||'計算が完了していません。');
 return result;
}
const MOVESET_STORAGE='pvpoke-app-movesets-v1';
let savedMovesets=readSavedMovesets();
function readSavedMovesets(){try{const data=JSON.parse(localStorage.getItem(MOVESET_STORAGE)||'{}');return data&&typeof data==='object'&&!Array.isArray(data)?data:{};}catch{return {};}}
function baseMovesetKey(c){return [c.species,c.fast,...[c.charged1,c.charged2].sort()].join('|');}
function movesetKey(c){return baseMovesetKey(c)+'|'+(c.charged3??defaultExtraChargedMove(c));}
function validMoveset(c){const p=catalog[c?.species];return !!p&&p.fastMoves.includes(c.fast)&&c.charged1!==c.charged2&&[c.charged1,c.charged2].every(x=>p.chargedMoves.includes(x))&&(!c.charged3||extraChargedMoves(c).includes(c.charged3));}
function registeredMovesets(sid){return Array.isArray(savedMovesets[sid])?savedMovesets[sid].filter(c=>c&&c.species===sid):[];}
function enabledMovesets(sid){return registeredMovesets(sid).filter(c=>c.enabled!==false);}
// Browser-owned enabled movesets must reach the server-side IV importer.
function importRegisteredMovesets(){
 return Object.fromEntries(Object.keys(savedMovesets)
  .map(sid=>[sid,enabledMovesets(sid)])
  .filter(([,rows])=>rows.length));
}
function saveSpeciesMovesets(sid,rows,status){
 const next={...savedMovesets,[sid]:rows};
 try{localStorage.setItem(MOVESET_STORAGE,JSON.stringify(next));}
 catch{status.textContent='このブラウザへ保存できませんでした。設定は変更されていません。';return false;}
 savedMovesets=next;refreshQueuePreview();return true;
}
function registerMoveset(candidate,status){
 if(!validMoveset(candidate)){status.textContent='通常技と、異なるゲージ技2個を選んでください。';return false;}
 const sid=candidate.species,rows=registeredMovesets(sid),index=rows.findIndex(c=>movesetKey(c)===movesetKey(candidate));
 if(index<0)rows.push({...candidate,enabled:true});
 else{
  rows[index]={...rows[index],enabled:true};
  if(candidate.charged3!==undefined)rows[index].charged3=candidate.charged3;
 }
 return saveSpeciesMovesets(sid,rows,status);
}
function renderSpeciesMovesets(sid,panel,notice=''){
 panel.replaceChildren();
 const status=node('p',notice,panel,'note');status.setAttribute?.('role','status');
 const rows=registeredMovesets(sid);
 node('p',rows.length?'チェックした技構成を次の厳選に使います。':'登録した技構成はありません。',panel,'note');
 for(const candidate of rows){
  const row=node('div','',panel,'species-moveset-row'),label=node('label','',row,'checkline');
  const check=document.createElement('input');check.type='checkbox';check.checked=candidate.enabled!==false;check.disabled=active;label.append(check);
  node('span',configuredMoveLabel(candidate),label);
  check.onchange=()=>{
   if(active){check.checked=candidate.enabled!==false;return;}
   const current=registeredMovesets(sid),enabled=check.checked;
   const updated=current.map(c=>movesetKey(c)===movesetKey(candidate)?{...c,enabled}:c);
   if(saveSpeciesMovesets(sid,updated,status))status.textContent=enabled?'次の計算で使う構成にしました。':'登録構成から計算対象を外しました。';
   else check.checked=current.find(c=>movesetKey(c)===movesetKey(candidate))?.enabled!==false;
  };
  const remove=node('button','削除',row,'secondary');remove.type='button';remove.disabled=active;
  remove.setAttribute?.('aria-label',configuredMoveLabel(candidate)+'を削除');
  remove.onclick=()=>{
   if(!active&&saveSpeciesMovesets(sid,registeredMovesets(sid).filter(c=>movesetKey(c)!==movesetKey(candidate)),status)){
    renderSpeciesMovesets(sid,panel,'技構成を削除しました。').focus?.();
   }
  };
  if(!validMoveset(candidate))node('p','現在の技一覧にない組み合わせです。削除して登録し直してください。',panel,'note');
 }
 const add=node('button','＋ 技構成を追加',panel,'secondary species-moveset-add');add.type='button';add.disabled=active;
 add.onclick=()=>{
  if(active)return;
  add.hidden=true;
  const form=node('div','',panel,'species-moveset-form'),fields=node('div','',form,'row');
  const selects=['通常技','ゲージ技1','ゲージ技2'].map((name,index)=>{
   const field=node('div','',fields),label=node('label',name,field),select=node('select','',field);
   select.id='species-move-'+sid+'-'+index;label.htmlFor=select.id;return select;
  });
  fillMoveFields(sid,catalog[sid].default_moves||{},selects,id=>moveCatalog[id]?.name||id);
  let extraSelect;
  if(isMegaSpeciesId(sid)&&catalog[sid].extraChargedMoves?.length){
   const field=node('div','',fields),label=node('label',extraChargedLabel,field);
   extraSelect=node('select','',field);extraSelect.id='species-move-'+sid+'-3';label.htmlFor=extraSelect.id;
   const fillExtra=charged3=>fillExtraChargedMove(extraSelect,{species:sid,charged1:selects[1].value,charged2:selects[2].value,charged3});
   fillExtra();
   selects[1].onchange=selects[2].onchange=()=>fillExtra(extraSelect.value);
  }
  const actions=node('div','',form,'form-buttons');
  const save=node('button','登録',actions),cancel=node('button','キャンセル',actions,'secondary');
  save.type=cancel.type='button';
  save.onclick=()=>{
   const [fast,charged1,charged2]=selects.map(select=>select.value);
   const candidate={species:sid,fast,charged1,charged2};
   if(extraSelect)candidate.charged3=extraSelect.value;
   if(!active&&registerMoveset(candidate,status)){
    renderSpeciesMovesets(sid,panel,'技構成を登録しました。次の計算から適用します。').focus?.();
   }
  };
  cancel.onclick=()=>{form.remove();add.hidden=false;add.focus?.();};
  selects[0].focus?.();
 };
 return add;
}
el('autoMoves').onchange=refreshQueuePreview;
if(el('saveDefaultMoveset'))el('saveDefaultMoveset').onclick=()=>{
 const note=el('saveDefaultMovesetNote');
 const cand=currentCandidate();
 if(!validMoveset(cand)){if(note)note.textContent='通常技と、異なるゲージ技2個を選んでください。';return;}
 const sid=cand.species,entry={species:sid,fast:cand.fast,charged1:cand.charged1,charged2:cand.charged2,enabled:true};
 if(cand.mega_level!=null)entry.mega_level=cand.mega_level;
 if(cand.charged3!==undefined)entry.charged3=cand.charged3;
 const rest=registeredMovesets(sid).filter(c=>movesetKey(c)!==movesetKey(entry));
 if(saveSpeciesMovesets(sid,[entry,...rest],note)){
  if(note)note.textContent=(catalog[sid]?.name_ja||catalog[sid]?.name||sid)+'の技構成をデフォルト登録し、パーティ機能と共有しました。';
 }
};
function allMoveProfiles(sid){
 const p=catalog[sid],fast=[...new Set(p?.fastMoves||[])].sort(),charged=[...new Set(p?.chargedMoves||[])].sort(),profiles=[];
 for(const f of fast)for(let i=0;i<charged.length;i++)for(let j=i+1;j<charged.length;j++)profiles.push({species:sid,fast:f,charged1:charged[i],charged2:charged[j]});return profiles;
}
function moveEffect(m){return JSON.stringify([m.buffs||[],m.buffTarget||'',m.buffApplyChance??0]);}
function hasMoveStats(id,fast=false){const m=moveCatalog[id];return !!m&&typeof m.type==='string'&&Number.isFinite(m.power)&&m.power>=0&&(fast?Number.isFinite(m.energyGain)&&m.energyGain>=0&&Number.isFinite(m.cooldown)&&m.cooldown>0:Number.isFinite(m.energy)&&m.energy>0);}
// A cheap heuristic, not simulated wins. Preserve effects and type coverage;
// timing/energy differences are useful even when raw DPE is lower.
function shortlistMovesets(sid,profiles){
 const p=catalog[sid],ids=[...new Set(profiles.flatMap(c=>[c.fast,c.charged1,c.charged2]))];
 if(ids.some(id=>!hasMoveStats(id,p.fastMoves.includes(id))))return {profiles:[],incomplete:true};
 const stab=m=>(p.types||[]).includes(m.type)?1.2:1,turns=m=>Math.max(1,m.cooldown/500);
 const fastScore=id=>{const m=moveCatalog[id];return (m.power*stab(m)+1.4*m.energyGain)/turns(m);};
 const chargeScore=id=>{const m=moveCatalog[id];const effects=m.buffs||[],chance=Number(m.buffApplyChance)||0;const direction=m.buffTarget==='opponent'?-1:1;return Math.max(.01,m.power*stab(m)/m.energy+20/m.energy+effects.reduce((s,x)=>s+Number(x),0)*direction*chance*.35);};
 const fastMax=Math.max(...p.fastMoves.map(fastScore),.01),chargeMax=Math.max(...p.chargedMoves.map(chargeScore),.01);
 const dominated=(id,fast)=>{const a=moveCatalog[id];return (fast?p.fastMoves:p.chargedMoves).some(other=>{if(id===other)return false;const b=moveCatalog[other];if(a.type!==b.type||moveEffect(a)!==moveEffect(b))return false;if(fast){const ad=a.power/turns(a),ae=a.energyGain/turns(a),bd=b.power/turns(b),be=b.energyGain/turns(b);return a.cooldown===b.cooldown&&bd>=ad&&be>=ae&&(bd>ad||be>ae);}return b.energy<=a.energy&&b.power>=a.power&&(b.energy<a.energy||b.power>a.power);});};
 const role=c=>{const f=moveCatalog[c.fast];return new Set(['F:'+f.type+':'+Math.round(f.energyGain/turns(f))+':'+Math.round(f.power/turns(f))+':'+f.cooldown+':'+moveEffect(f),...[c.charged1,c.charged2].map(id=>{const m=moveCatalog[id];return 'C:'+m.type+':'+Math.floor(m.energy/15)+':'+moveEffect(m);})]);};
 let ranked=profiles.filter(c=>!dominated(c.fast,true)&&![c.charged1,c.charged2].some(id=>dominated(id,false))).map(c=>{
  const charges=[chargeScore(c.charged1),chargeScore(c.charged2)].sort((a,b)=>b-a);
  return {candidate:c,roles:role(c),score:fastScore(c.fast)/fastMax+1.2*charges[0]/chargeMax+.8*charges[1]/chargeMax+(moveCatalog[c.charged1].type!==moveCatalog[c.charged2].type?.15:0)};
 }).sort((a,b)=>b.score-a.score||movesetKey(a.candidate).localeCompare(movesetKey(b.candidate)));
 const best=ranked[0]?.score||0;ranked=ranked.filter(x=>x.score>=best*.85);const selected=[];
 while(ranked.length&&selected.length<6){
  const similarity=(a,b)=>{const intersection=[...a].filter(x=>b.has(x)).length;return intersection/(a.size+b.size-intersection);};
  ranked=ranked.filter(x=>!selected.some(y=>similarity(x.roles,y.roles)===1));if(!ranked.length)break;
  ranked.sort((a,b)=>{const value=x=>x.score/best+.35*(selected.length?1-Math.max(...selected.map(y=>similarity(x.roles,y.roles))):0);return value(b)-value(a)||movesetKey(a.candidate).localeCompare(movesetKey(b.candidate));});
  selected.push(ranked.shift());
 }
 return {profiles:selected.map(x=>x.candidate),incomplete:false};
}
// Freeze the selected profiles, IVs and source CPs before one sequential worker.
function planMovesets(jobs,mode='smart'){
 if(!['smart','all','manual'].includes(mode))throw Error('技の比較範囲が不正です');
 const groups=new Map(),planned=[];
 for(const job of jobs){const key=JSON.stringify([job.candidate.species,job.ivs,job.source_sections||[],job.source_records||[],job.pokemon_status||null]);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(job);}
 for(const members of groups.values()){
  const job=members[0],sid=job.candidate.species,group=planned.length,pool=allMoveProfiles(sid),registered=enabledMovesets(sid);
  if(registered.some(c=>!validMoveset(c)))throw Error(job.name+'：現在の技一覧にない登録構成があります。削除して登録し直してください。');
  const explicit=members.map(j=>j.candidate);if((mode!=='manual'||!registered.length)&&explicit.some(c=>!validMoveset(c)))throw Error(job.name+'の技を確認してください。');
  let picked,incomplete=false;
  if(mode==='all')picked=pool;
  else if(mode==='manual')picked=registered.length?registered:explicit;
  else{const shortlist=shortlistMovesets(sid,pool);picked=shortlist.profiles;incomplete=shortlist.incomplete;const standard=catalog[sid]?.default_moves;if(standard&&validMoveset({species:sid,...standard}))picked=[{species:sid,...standard},...picked].slice(0,6);}
  const configurations=mode==='manual'?picked:[...explicit,...registered,...picked.map(c=>{
   const extra=c.charged3??job.candidate.charged3;
   return extra===''||extraChargedMoves(c).includes(extra)?{...c,charged3:extra}:c;
  })];
  const unique=new Map();
  const isMega=isMegaSpeciesId(sid);
  const savedLevels=new Map(registered.filter(c=>c.mega_level!=null).map(c=>[movesetKey(c),c.mega_level]));
  for(const c of configurations){
   const candidate={species:sid,fast:c.fast,charged1:c.charged1,charged2:c.charged2};
   const lvl=c.level_override??job.candidate?.level_override;
   if(typeof lvl==='number'&&Number.isFinite(lvl))candidate.level_override=lvl;
   if(isMega){
    const level=c.mega_level??savedLevels.get(movesetKey(c))??job.candidate.mega_level;
    candidate.mega_level=level==null?defaultMegaLevel(sid):Number(level);
   }
   const extra=c.charged3??defaultExtraChargedMove(candidate);
   if(extra)candidate.charged3=extra;
   const key=movesetKey({...candidate,charged3:extra});
   if(!unique.has(key))unique.set(key,candidate);
  }
  if(!unique.size)throw Error(job.name+'の技一覧が不足しています。技の設定で直接指定してください。');
  const selectedPairs=new Set([...unique.values()].map(baseMovesetKey)).size;
  const omitted=Math.max(0,pool.length-selectedPairs);
  const planning={mode,total:unique.size+omitted,selected:unique.size,omitted,incomplete};
  for(const candidate of unique.values())planned.push({...job,candidate,moveset_group:group,moveset_plan:planning});
 }
 return planned;
}
function moveLabel(c){
 const label=id=>moveCatalog[id]?.name||id;
 const moves=[c.fast,c.charged1,c.charged2].map(label);
 if(c.charged3||extraChargedMoves(c).length)moves.push(extraChargedLabel+'：'+(c.charged3?extraChargedName(c.charged3):'なし'));
 return moves.join(' / ');
}
function configuredMoveLabel(c){return moveLabel({...c,charged3:c.charged3??defaultExtraChargedMove(c)});}
const moveAliasCache=new Map();
function moveAliases(c){
 const p=catalog[c.species]||{},ids=[...new Set([...(p.fastMoves||[]),...(p.chargedMoves||[]),c.fast,c.charged1,c.charged2])].sort();
 const cacheKey=ids.join('|');if(moveAliasCache.has(cacheKey))return moveAliasCache.get(cacheKey);
 const preferred={SCRATCH:'Sc',THUNDER_PUNCH:'TP',ICE_PUNCH:'IP',SWIFT:'Sw',HIGH_HORSEPOWER:'HH'};
 const codes={},used=new Set();
 // Reserve recognizable codes before assigning alternatives, case-insensitively.
 for(const id of ids.filter(x=>preferred[x])){codes[id]=preferred[id];used.add(preferred[id].toLowerCase());}
 for(const id of ids.filter(x=>!preferred[x])){
  const words=id.split('_'),suggested=words.length>1?words[0][0]+words[1][0]:id.slice(0,2);
  let code=/^[A-Za-z0-9]{2}$/.test(suggested)&&!used.has(suggested.toLowerCase())?suggested:null;
  for(let n=0;!code&&n<1296;n++){
   const fallback=n.toString(36).padStart(2,'0').toUpperCase();
   if(!used.has(fallback.toLowerCase()))code=fallback;
  }
  if(!code)throw Error('技の略号を作成できません');codes[id]=code;used.add(code.toLowerCase());
 }
 moveAliasCache.set(cacheKey,codes);return codes;
}
function movesetNickname(primary,members){
 // One physical IV shared by evolutions keeps the first target's adopted build.
 const c=primary.row.chosen_moves;
 const ids=[c.fast,c.charged1,c.charged2];
 if(ids.some(id=>typeof id!=='string'||!id)||!Number.isFinite(primary.row.moveset_mean))return null;
 const aliases=moveAliases(c),suffix=ids.map(id=>aliases[id]).join('');
 const grade=nicknameGrade(primary.row);
 for(const width of [4,3,2])for(const code of codeChoices(primary.sid,width)){
  const text=grade+code+suffix;
  if(validNickname(text))return {text,description:(grade?grade+'＝候補評価 / ':'')+code+'＝'+nicknameSpecies(primary.sid)+' / '+ids.map(id=>aliases[id]+'＝'+(moveCatalog[id]?.name||id)).join(' / ')+' / 個体別平均Rating '+primary.row.moveset_mean.toFixed(1)+(members.length>1?' / 共通個体：'+members.map(m=>catalog[m.sid]?.name_ja||m.sid).join('、')+'（技略号は最初の進化先）':'')};
 }
 return null;
}
function combineMovesets(results,threshold){
 const summaries=results.map(r=>r.selection?.moveset_summary),first=summaries[0];
 if(results.some(r=>r.meta_sha256!==results[0].meta_sha256||r.calculation_version!==results[0].calculation_version||r.batch_mode!==results[0].batch_mode||r.candidate.species!==results[0].candidate.species)||!first||summaries.some(s=>!s||s.version!==1||s.axis_sha256!==first.axis_sha256||s.available_wins.length!==first.available_wins.length||!Number.isFinite(s.mean_rating)))throw Error('技の比較条件が一致しません。同じメタ・条件で再計算してください。');
 const counts=Array.from(first.available_wins,(_,i)=>summaries.reduce((n,s)=>n+Number(s.available_wins[i]==='1'),0));
 const best=Math.max(...summaries.map(s=>s.mean_rating));
 const profiles=results.map((r,i)=>({candidate:r.candidate,mean_rating:summaries[i].mean_rating,
  unique_win_count:counts.filter((n,k)=>n===1&&summaries[i].available_wins[k]==='1').length,
  retained:summaries[i].mean_rating>=threshold||summaries[i].mean_rating===best||counts.some((n,k)=>n===1&&summaries[i].available_wins[k]==='1')}));
 const chosen=new Map();
 results.forEach((result,i)=>{
  if(!profiles[i].retained)return;
  for(const row of result.selection.recommendations)for(const item of [row,...(row.equivalent_candidates||[])]){
   const mean=summaries[i].iv_mean_ratings[item.ivs];
   if(!Number.isFinite(mean))throw Error('個体別Ratingが不足しています。再計算してください。');
   const previous=chosen.get(item.ivs);
   if(previous&&previous.moveset_mean>=mean)continue;
   // Equivalence is specific to one profile. Never reuse it across configurations.
   const sizeRow=result.selection.size_comparison?.rows?.[item.ivs];
   chosen.set(item.ivs,{...row,ivs:item.ivs,...(sizeRow?{size_row:sizeRow}:{}),search_string:item.search_string,equivalent_candidates:[],chosen_moves:result.candidate,moveset_mean:mean,comparison_peer:null,comparison_differences:[],comparison_difference_count:0});
  }
 });
 const rows=[...chosen.values()].sort((a,b)=>Number(String(b.grade).startsWith('S'))-Number(String(a.grade).startsWith('S'))||b.moveset_mean-a.moveset_mean||a.ivs.localeCompare(b.ivs));
 const bestIndex=summaries.findIndex(s=>s.mean_rating===best),base=results[bestIndex];
 const limits=results.map(r=>r.selection.ranking_quota);
 if(limits.some(Boolean)){
  // Never combine recommendations from different ranking versions or policies.
  if(limits.some(q=>JSON.stringify(q)!==JSON.stringify(limits[0])))throw Error('厳選件数の条件が異なります。最初から再計算してください。');
  if(limits[0].source!=='unavailable'){
   const selected=new Set(),covered=new Set(),sortOrder=new Map(rows.map((row,i)=>[row,i]));
   const evidence=row=>new Set((row.evidence||[]).filter(e=>e.rating>=500).map(e=>JSON.stringify([e.opponent,e.mode,e.shield])));
   const byRow=new Map(rows.map(row=>[row,evidence(row)]));
   while(selected.size<limits[0].limit&&selected.size<rows.length){
    const next=rows.filter(row=>!selected.has(row)).sort((a,b)=>
     (selected.size?([...byRow.get(b)].filter(x=>!covered.has(x)).length-[...byRow.get(a)].filter(x=>!covered.has(x)).length):0)||
     sortOrder.get(a)-sortOrder.get(b))[0];
    selected.add(next);for(const key of byRow.get(next))covered.add(key);
   }
   rows.splice(0,rows.length,...selected);
  }
 }
 rows.forEach((r,i)=>r.rank=i+1);
 const candidateIvs=base.selection.candidate_ivs||Object.keys(first.iv_mean_ratings);
 const retainedIvs=new Set(rows.map(row=>row.ivs));
 const additional=candidateIvs.filter(iv=>!retainedIvs.has(iv)).map(ivs=>({ivs,reason:'今回の新規確保候補には選ばれませんでした。',equivalent_candidates:[]}));
 return {...base,moveset_comparison:{threshold,profiles},selection:{...base.selection,
  recommendations:rows,review_candidates:[],additional_candidates:additional,covered_candidates:[],dominated_by:{},
  total_ratings_checked:summaries.reduce((n,s)=>n+s.rating_count,0)}};
}
function renderMovesetComparison(result,parent){
 const info=result.moveset_comparison,kept=info.profiles.filter(p=>p.retained);
 const plan=result.moveset_plan;if(plan)node('p',(plan.mode==='smart'?'有力構成に絞って比較':plan.mode==='manual'?'登録・指定構成を比較':'全組み合わせを比較')+'：'+plan.selected+' / '+plan.total+'構成'+(plan.omitted?'。選外の勝敗は未計算です。':'')+(plan.incomplete?' 技性能データが不足し、自動候補の追加を省略しました。':''),parent,'note');
 node('p',info.profiles.length+'構成を実測 / 採用 '+kept.length+'構成 / 平均Ratingの目安 '+info.threshold+'以上',parent,'note');
 const d=node('details','',parent);node('summary','技構成の比較を見る',d);
 for(const p of info.profiles)node('p',(p.retained?'採用｜':'参考｜')+moveLabel(p.candidate)+'｜平均 '+p.mean_rating.toFixed(1)+(p.unique_win_count?'｜この構成だけで勝てる対面条件 '+p.unique_win_count:'') ,d,'note');
}
const GOURGEIST_LIMIT=8;
function isGourgeist(sid){return /^gourgeist_(small|average|large|super)$/.test(sid);}
function gourgeistKey(result,ivs){return JSON.stringify([result.candidate.species,result.pokemon_status||null,ivs]);}
function curateGourgeist(group){
 const first=group[0],axis=first?.selection.size_comparison;
 const focus=axis?.focus||'';
 const comparable=Boolean(axis?.axis&&focus.length&&focus.length%6===0&&group.every(r=>
  r.selection.size_comparison?.axis===axis.axis&&r.selection.size_comparison.focus===focus&&
  r.meta_sha256===first.meta_sha256&&r.calculation_version===first.calculation_version));
 const options=[];
 for(const result of group){
  const selection=result.selection;
  const local=new Map(selection.recommendations.map(row=>[row.ivs,row]));
  // Older resumable batches have comparison rows only for local recommendations.
  const metrics=selection.size_comparison?.rows||{};
  const ivs=comparable?Object.keys(metrics):[...local.keys()];
  for(const iv of ivs){
   const prior=local.get(iv),data=metrics[iv],search=data?.search_string||prior?.search_string;
   if(!search||(comparable&&data?.outcomes?.length!==focus.length))continue;
   const mean=data?.mean??prior?.moveset_mean??selection.moveset_summary?.iv_mean_ratings?.[iv]??0;
   const wins=comparable?[...data.outcomes].reduce((n,v,i)=>n+(v==='2'?(i<focus.length/3?2:1):0),0):
    (prior?.win_conditions??0)/(selection.mode_count||1);
   options.push({result,iv,prior,data,search,mean,wins,key:gourgeistKey(result,iv)});
  }
 }
 const covered=new Uint8Array(comparable?focus.length:0);
 const keys=new Set(),selected=[];
 function gain(item){
  let priority=0,wins=0,draws=0;
  for(let i=0;i<covered.length;i++){
   const value=Number(item.data.outcomes[i]);
   if(value<=covered[i])continue;
   if(focus[i]==='1')priority+=value-covered[i];
   if(value===2)wins++;else draws++;
  }
  return {priority,wins,draws};
 }
 while(selected.length<(comparable?GOURGEIST_LIMIT:4)){
  let best=null,bestGain=null,bestScore=null;
  for(const item of options){
   if(keys.has(item.key))continue;
   const added=selected.length&&comparable?gain(item):{priority:0,wins:0,draws:0};
   if(selected.length&&comparable&&!added.priority&&!added.wins&&(!added.draws||selected.length>=4))continue;
   const score=[added.priority,added.wins,added.draws,item.wins,item.mean];
   if(bestScore){
    const different=score.findIndex((value,i)=>value!==bestScore[i]);
    if(different===-1||score[different]<bestScore[different])continue;
   }
   best=item;bestGain=added;bestScore=score;
  }
  if(!best)break;
  keys.add(best.key);
  const rank=selected.length+1;
  const opponents=axis?.opponents||[];
  const improvements=[];
  if(rank>1&&comparable&&opponents.length&&opponents.length*6===covered.length){
   for(let i=0;i<covered.length;i++)if(Number(best.data.outcomes[i])>covered[i])improvements.push(i);
  }
  const gains=improvements.sort((a,b)=>Number(focus[b])-Number(focus[a])||
   Number(best.data.outcomes[b])-Number(best.data.outcomes[a])).slice(0,3).map(i=>({
    opponent:opponents[i%opponents.length],mode:'default',
    shield:['s0','s1','s2','i0y1','i0y2','i1y2'][Math.floor(i/opponents.length)],
    outcome:best.data.outcomes[i]==='2'?'勝ち':'引き分け',
   }));
  const evidence=best.prior?.evidence||[];
  const row={...best.prior,ivs:best.iv,search_string:best.search,rank,grade:rank===1?'Sランク':'Aランク',
   role:rank===1?'全サイズの総合本命':comparable?'追加の勝ち '+bestGain.wins+'条件・引き分け '+bestGain.draws+'条件':'全サイズから選んだ保存候補',
   equivalent_candidates:[],chosen_moves:best.result.candidate,moveset_mean:best.mean,gourgeist_gains:gains,
   comparison_peer:null,comparison_differences:[],comparison_difference_count:0,evidence,
   evidence_count:evidence.length,tradeoff:null};
  selected.push({result:best.result,row});
  if(comparable)for(let i=0;i<covered.length;i++)covered[i]=Math.max(covered[i],Number(best.data.outcomes[i]));
 }
 return {selected,keys,comparable};
}
function renderGourgeist(group,pending,root){
 const panel=node('section','',root);
 node('h2','パンプジン｜全サイズまとめ',panel);
 if(pending){
  node('p','全サイズ・技構成の計算を待っています。完了後にまとめて保存候補を表示します。',panel,'note');
  return;
 }
 const {selected,keys,comparable}=curateGourgeist(group);
 node('p',selected.length+'体を保存候補に選びました。計算したサイズ・技構成を共通条件で比較し、最大'+GOURGEIST_LIMIT+'体に絞ります。',panel,'note');
 if(!comparable||group.some(r=>!r.selection.size_comparison?.opponents))
  node('p','比較用の候補データが揃っていない保存済み結果です。全候補を比較するには再計算してください。',panel,'note');
 const keep=selected.map(({result,row})=>({...result,gourgeist_group:true,selection:{...result.selection,recommendations:[row]}}));
 displayedResults.push(...keep);
 const exportable=keep.filter(hasExportableRecommendations);
 if(hasBulkExportableRecommendations(exportable)){
  renderCopyActions(panel,exportable);
  if(exportable.some(r=>!individualSearches(r,r.selection.recommendations[0])[0]?.cp))
   node('p','読み取り時のCPがない検索式は、GO上で複数の個体に一致することがあります。',panel,'note');
 }
 if(!keep.length)node('p','保存候補に該当する個体はありません。',panel,'note');
 for(const result of keep)renderRecommendation(result.selection.recommendations[0],panel,result);
 for(const source of group.filter((result,index)=>group.findIndex(r=>r.candidate.species===result.candidate.species)===index)){
  const recommendations=keep.filter(r=>r.candidate.species===source.candidate.species).flatMap(r=>r.selection.recommendations);
  if(!savedSelectionsEnabled()||source.complete!==true)continue;
  const form=node('div','',panel);
  node('p',source.display_name||catalog[source.candidate.species]?.name_ja||source.candidate.species,form);
  renderSaveSelection({...source,selection:{...source.selection,recommendations}},form);
 }
 const remaining=new Map();
 for(const result of group){
  const s=result.selection,sid=result.candidate.species;
  for(const iv of s.candidate_ivs||[...s.recommendations,...(s.additional_candidates||[]),...(s.review_candidates||[])].flatMap(row=>[row.ivs,...(row.equivalent_candidates||[]).map(e=>e.ivs)])){
   const key=gourgeistKey(result,iv);
   if(!keys.has(key))remaining.set(key,{iv,label:result.display_name||catalog[sid]?.name_ja||sid});
  }
 }
 if(remaining.size){
  const details=node('details','',panel);
  node('summary','参考：保存候補外の個体（'+remaining.size+'）',details);
  const bySize=new Map();
  for(const {iv,label} of remaining.values()){
   if(!bySize.has(label))bySize.set(label,[]);
   bySize.get(label).push(iv);
  }
  for(const [label,ivs] of bySize)node('p',label+'：'+ivs.join('、'),details,'note');
 }
}
function applySharedRankingQuota(results,pending=false){
 // Wait for all targets: a late Mega result can change the owned form's cap.
 if(pending||!results.some(r=>r.selection?.ranking_quota))return results;
 const pools=new Map();
 for(const result of results){
  const q=result.selection?.ranking_quota;
  for(const record of result.source_records||[]){
   if(!record.species||record.cp_review||!Number.isInteger(record.cp)||!record.ivs)continue;
   const status=record.pokemon_status||result.pokemon_status||null;
   const poolId=JSON.stringify([record.species,status]);
   if(!pools.has(poolId))pools.set(poolId,{results:new Map(),candidates:new Map(),species:record.species});
   const pool=pools.get(poolId);
   pool.results.set(result,q);
   const row=(result.selection?.recommendations||[]).find(r=>r.ivs===record.ivs);
   if(!row||result.saved_selection?.added_ivs.includes(record.ivs))continue;
   const key=JSON.stringify([record.species,status,record.cp,record.ivs]);
   if(!pool.candidates.has(key))pool.candidates.set(key,{wins:new Set(),quality:0,ranked:0,overall:0});
   const candidate=pool.candidates.get(key);
   candidate.quality=Math.max(candidate.quality,Number(String(row.grade).startsWith('S')));
   candidate.ranked=Math.max(candidate.ranked,q?.score??0);
   candidate.overall=Math.max(candidate.overall,row.win_conditions||0);
   for(const e of row.evidence||[])if(e.rating>=500)
    candidate.wins.add(JSON.stringify([result.candidate.species,q?.league,e.opponent,e.mode,e.shield]));
  }
 }
 const byResult=new Map();
 for(const [scope,pool] of pools){
  const quotas=[...pool.results.values()];
  if(quotas.length<2||quotas.some(q=>!q||q.source==='unavailable'))continue;
  const limit=Math.max(...quotas.map(q=>q.limit));
  const picked=[],covered=new Set(),pending=new Map(pool.candidates);
  while(pending.size&&picked.length<limit){
   const gain=c=>[...c.wins].filter(w=>!covered.has(w)).length;
   const [id,candidate]=[...pending].sort(([ka,a],[kb,b])=>
    (picked.length?gain(b)-gain(a):0)||b.quality-a.quality||b.ranked-a.ranked||b.overall-a.overall||ka.localeCompare(kb))[0];
   pending.delete(id);picked.push(id);for(const key of candidate.wins)covered.add(key);
  }
  for(const result of pool.results.keys()){
   if(!byResult.has(result))byResult.set(result,Object.create(null));
   byResult.get(result)[scope]={species:pool.species,keys:picked,limit};
  }
 }
 return results.map(result=>{
  const scopes=byResult.get(result);
  if(!scopes)return result;
  const records=result.source_records||[];
  const filtered={...result,ranking_quota_shared:scopes};
  const recommendations=result.selection.recommendations.filter(r=>
   !records.some(record=>record.ivs===r.ivs)||individualSearches(filtered,r).length||
   result.saved_selection?.added_ivs.includes(r.ivs));
  return {...filtered,selection:{...result.selection,recommendations}};
 });
}
function renderSelectionResults(results,pending=false,quotaPending=false){
 if(!results.length&&!pending&&!quotaPending)return;
 resetResults();const root=el('results');
 if(quotaPending){
  node('p','対象の進化先とリーグの計算が終わってから、まとめて確保枠と検索式を表示します。',root,'note');
  root.hidden=false;return;
 }
 const checked=results.filter(r=>!cpReviewRequired(r));
 if(checked.length!==results.length)node('p','進化後CPの上限超過または未確認の個体を含む旧結果は保留しました。元の入力から再計算してください。',root,'note');
 results=applySharedRankingQuota(checked,pending);
 const group=results.filter(r=>isGourgeist(r.candidate?.species)&&r.selection&&
  (!r.selection.ranking_quota||r.selection.ranking_quota.source==='unavailable'));
 for(const result of results)if(!group.includes(result))render(result,true);
 if(group.length||pending)renderGourgeist(group,pending,root);
 root.hidden=false;updateAllCopy();refreshNicknames();
}
function latestBatchCompletedResults(state){
 const raw=state.results||[],jobs=state.jobs||[];
 if(state.compare_moves??state.auto_moves){
  const byOrigin=new Map(),order=[];
  for(const group of [...new Set(jobs.map(j=>j.moveset_group))]){
   const gJobs=jobs.filter(j=>j.moveset_group===group),gRes=raw.filter(r=>r.moveset_group===group);
   if(!gJobs.length)continue;
   const planned=gJobs[0].moveset_plan?.selected;
   const incompleteSuperseded=gJobs.some(j=>j.superseded||j.aborted_group)&&(planned?gJobs.length<planned:gRes.length<gJobs.length);
   if(incompleteSuperseded)continue;
   let item=null;
   if(gJobs.some(j=>isGourgeist(j.candidate.species)))item={list:gRes,okey:'gourgeist:'+group};
   else if(gRes.length&&gRes.length===gJobs.length)item={list:[combineMovesets(gRes,state.move_threshold)],okey:batchOriginKey(gJobs[0])};
   if(item){if(!byOrigin.has(item.okey))order.push(item.okey);byOrigin.set(item.okey,item.list);}
  }
  return order.flatMap(k=>byOrigin.get(k));
 }
 const byOrigin=new Map(),order=[];
 jobs.forEach((job,i)=>{
  const res=raw[i];
  if(!res||job.aborted_group)return;
  const key=job.candidate?.species&&!isGourgeist(job.candidate.species)?batchOriginKey(job):'idx:'+i;
  if(!byOrigin.has(key))order.push(key);
  byOrigin.set(key,res);
 });
 return order.length?order.map(k=>byOrigin.get(k)):raw;
}
function renderBatchResults(){
 const state=batchState;
 const completed=latestBatchCompletedResults(state);
 const pending=state.jobs.slice(state.index).some(job=>isGourgeist(job.candidate.species));
 const quotaPending=(Boolean(state.policy?.ranking_quota)||completed.some(r=>r.selection?.ranking_quota))
  &&state.index<state.jobs.length;
 renderSelectionResults(completed,pending,quotaPending);
}

function rememberServerBatch(id){
 try{localStorage.setItem(durableBatchKey,id);}catch{}
}
function applyServerStatus(status){
 if(!batchState||status.batch_id!==batchState.server_id)return;
 if(serverStatus&&(status.plan_version<serverStatus.plan_version||status.index<serverStatus.index))return;
 if(status.plan){
  Object.assign(batchState,status.plan);
  const groups=[...new Map(status.plan.jobs.map(j=>[j.moveset_group,j])).values()];
  setImportedJobs(groups);
 }
 serverStatus=status;
 batchState.index=status.index;
 renderQueueActions();
 syncCancelControls();
}
async function readServerStatus(includePlan=false){
 const bid=batchState.server_id;
 let status=await api('batch-status',{batch_id:bid,include_plan:includePlan});
 if(!status.plan&&serverStatus?.plan_version!==status.plan_version){
  status=await api('batch-status',{batch_id:bid,include_plan:true});
 }
 applyServerStatus(status);
 while(batchState.results.length<status.index){
  const response=await api('batch-status',{batch_id:bid,result_index:batchState.results.length});
  if(!response.result)throw Error('保存済みの結果を取得できません。再開ボタンから確認してください。');
  batchState.results.push(response.result);
 }
 return status;
}
async function readerAutomationRequestId(){
 if(!readerAutomation)return null;
 const bytes=new TextEncoder().encode(readerAutomation.nonce);
 const hash=await crypto.subtle.digest('SHA-256',bytes);
 return 'reader-'+Array.from(new Uint8Array(hash),byte=>byte.toString(16).padStart(2,'0')).join('');
}
const batchNotifyPref='iv-selection-notify-enabled-v2';
const batchNotifyPending='iv-selection-notify-intents-v3';
const batchNotifyRevision='iv-selection-notify-revision-v3';
const batchNotifyExpiry=24*60*60*1000;
const batchNotifyCap=16;
function readBatchNotificationIntents(){
 try{
  const stored=JSON.parse(localStorage.getItem(batchNotifyPending)||'[]');
  const now=Date.now();
  return Array.isArray(stored)?stored.filter(x=>x&&typeof x.requestId==='string'&&typeof x.token==='string'&&Number.isFinite(x.at)&&x.at<=now&&now-x.at<batchNotifyExpiry).slice(0,batchNotifyCap):[];
 }catch{return [];}
}
function storeBatchNotificationIntents(entries){
 if(entries.length)localStorage.setItem(batchNotifyPending,JSON.stringify(entries));
 else localStorage.removeItem(batchNotifyPending);
}
const batchNotifyScope='/app/selection-notification/';
let batchNotifyEpoch=0,batchNotifyEnabling=false;
function batchNotifySupported(){
 return globalThis.isSecureContext===true&&typeof Notification!=='undefined'&&globalThis.navigator?.serviceWorker&&globalThis.navigator?.locks;
}
function clearBatchNotifications(){
 ++batchNotifyEpoch;batchNotifyEnabling=false;
 try{localStorage.setItem(batchNotifyRevision,calculationRequestId());localStorage.removeItem(batchNotifyPref);localStorage.removeItem(batchNotifyPending);}catch{}
}
function batchNotifyToken(){
 try{
  if(!batchNotifySupported())return null;
  if(Notification.permission!=='granted'){
   if(localStorage.getItem(batchNotifyPref)||localStorage.getItem(batchNotifyPending))clearBatchNotifications();
   return null;
  }
  return localStorage.getItem(batchNotifyPref);
 }catch{return null;}
}
function updateBatchNotifySettings(){
 const enable=el('batchNotifyEnable'), disable=el('batchNotifyDisable'), status=el('batchNotifyStatus');
 if(!enable||!disable||!status)return;
 const supported=batchNotifySupported(), enabled=!!batchNotifyToken(), denied=supported&&Notification.permission==='denied';
 enable.hidden=enabled||batchNotifyEnabling;
 enable.disabled=!supported||denied;
 disable.hidden=!(enabled||batchNotifyEnabling);
 status.textContent=!supported?'このブラウザは完了通知に対応していません。':denied?'通知が拒否されています。ブラウザのサイト設定で変更できます。':batchNotifyEnabling?'通知を設定しています。':enabled?'完了通知は有効です。':'完了通知はオフです。';
}
function waitForBatchNotificationWorker(registration){
 const ready=()=>registration.active&&(!registration.active.state||registration.active.state==='activated');
 if(ready())return Promise.resolve();
 return new Promise((resolve,reject)=>{
  let worker=null;
  const finish=(error)=>{
   clearTimeout(timer);registration.removeEventListener('updatefound',observe);
   worker?.removeEventListener('statechange',observe);
   if(error)reject(error);else resolve();
  };
  const observe=()=>{
   if(ready()){finish();return;}
   const next=registration.installing||registration.waiting||registration.active||null;
   if(next!==worker){
    worker?.removeEventListener('statechange',observe);
    worker=next;worker?.addEventListener('statechange',observe);
   }
  };
  const timer=setTimeout(()=>finish(Error()),5000);
  registration.addEventListener('updatefound',observe);
  observe();
 });
}
async function enableBatchNotifications(){
 if(!batchNotifySupported()||batchNotifyEnabling)return;
 const epoch=++batchNotifyEpoch;
 batchNotifyEnabling=true;updateBatchNotifySettings();
 let failed=false;
 try{
  const revision=localStorage.getItem(batchNotifyRevision);
  if(await Notification.requestPermission()!=='granted'||epoch!==batchNotifyEpoch)return;
  const registration=await navigator.serviceWorker.register(batchNotifyScope+'worker.js',{scope:batchNotifyScope});
  if(epoch!==batchNotifyEpoch||revision!==localStorage.getItem(batchNotifyRevision)||Notification.permission!=='granted')return;
  if(typeof registration.showNotification!=='function')throw Error();
  await waitForBatchNotificationWorker(registration);
  await navigator.locks.request(batchNotifyPending,()=>{
   if(epoch!==batchNotifyEpoch||revision!==localStorage.getItem(batchNotifyRevision)||Notification.permission!=='granted'||batchNotifyToken())return;
   localStorage.removeItem(batchNotifyPending);
   localStorage.setItem(batchNotifyPref,calculationRequestId());
  });
 }catch{failed=true;}
 finally{
  if(epoch===batchNotifyEpoch){
   batchNotifyEnabling=false;updateBatchNotifySettings();
   if(failed)el('batchNotifyStatus').textContent='通知を設定できませんでした。計算は引き続き利用できます。';
  }
 }
}
function disableBatchNotifications(){clearBatchNotifications();updateBatchNotifySettings();}
if(el('batchNotifyEnable'))el('batchNotifyEnable').onclick=enableBatchNotifications;
if(el('batchNotifyDisable'))el('batchNotifyDisable').onclick=disableBatchNotifications;
document.addEventListener?.('visibilitychange',updateBatchNotifySettings);
globalThis.window?.addEventListener?.('storage',event=>{
 if(event.key===batchNotifyRevision||event.key===null){++batchNotifyEpoch;batchNotifyEnabling=false;updateBatchNotifySettings();}
});
globalThis.navigator?.permissions?.query?.({name:'notifications'}).then(permission=>{
 permission.addEventListener('change',()=>{if(permission.state!=='granted')clearBatchNotifications();updateBatchNotifySettings();});
 updateBatchNotifySettings();
}).catch(()=>{});
async function armBatchNotification(requestId){
 const token=batchNotifyToken();
 if(!token||!/^web-[a-z0-9-]{12,76}$/.test(requestId))return;
 try{
  await navigator.locks.request(batchNotifyPending,()=>{
   if(batchNotifyToken()!==token)return;
   const intents=readBatchNotificationIntents().filter(x=>x.token===token);
   if(intents.length<batchNotifyCap&&!intents.some(x=>x.requestId===requestId))intents.push({requestId,token,at:Date.now()});
   storeBatchNotificationIntents(intents);
  });
 }catch{}
}
async function removeBatchNotification(requestId,token=batchNotifyToken()){
 if(!token||!requestId)return;
 try{
  await navigator.locks.request(batchNotifyPending,()=>{
   if(batchNotifyToken()!==token)return;
   storeBatchNotificationIntents(readBatchNotificationIntents().filter(x=>x.requestId!==requestId||x.token!==token));
  });
 }catch{}
}
async function maybeNotifyBatchDone(requestId,id){
 const token=batchNotifyToken();
 if(!token||!/^web-[a-z0-9-]{12,76}$/.test(requestId)||!/^[a-f0-9]{32}$/.test(id))return;
 const claim=calculationRequestId();
 try{
  const registration=await navigator.serviceWorker.getRegistration(batchNotifyScope);
  const claimed=await navigator.locks.request(batchNotifyPending,()=>{
   if(!registration?.active||typeof registration.showNotification!=='function'||batchNotifyToken()!==token)return false;
   const entries=readBatchNotificationIntents();
   const entry=entries.find(x=>x.requestId===requestId&&x.token===token&&!x.claim);
   if(!entry)return false;
   entry.claim=claim;
   storeBatchNotificationIntents(entries);
   return true;
  });
  if(!claimed)return;
  let shown=false;
  try{
   // The OS can delay display indefinitely. Never hold the shared lock here:
   // the next manual calculation must still be able to arm its own notification.
   if(batchNotifyToken()!==token)return;
   await registration.showNotification('個体値の計算が完了しました',{body:'厳選アプリで結果を確認できます。',tag:'iv-selection-complete-'+claim});
   shown=true;
  }finally{
   await navigator.locks.request(batchNotifyPending,()=>{
    if(batchNotifyToken()!==token)return;
    const entries=readBatchNotificationIntents();
    const index=entries.findIndex(x=>x.requestId===requestId&&x.token===token&&x.claim===claim);
    if(index<0)return; // Removed, expired, or replaced: never resurrect.
    if(shown)entries.splice(index,1);
    else delete entries[index].claim; // A later explicit completion may retry.
    storeBatchNotificationIntents(entries);
   });
  }
 }catch{/* A notification problem never interrupts result delivery. */}
}

async function restoreServerBatch(){
 let previous=null;
 try{previous=localStorage.getItem(durableBatchKey);}catch{}
 const latest=await api('batch-latest');
 const pending=['running','paused'].includes(latest.state);
 // A submitted request with a lost response must be replayed using the same ID.
 if(batchState?.server_request_id&&!batchState.server_id)return;
 const bid=pending?latest.batch_id:previous||latest.batch_id;
 if(!bid)return;
 const status=await api('batch-status',{batch_id:bid,include_plan:true});
 const readerRequest=readerImportPending?await readerAutomationRequestId():null;
 const matchesReader=readerRequest&&status.request_id===readerRequest;
 if(readerImportPending&&!pending&&!matchesReader)return;
 if(matchesReader)readerImportPending=false;
 batchState={server_id:bid,server_request_id:status.request_id,results:[]};
 rememberServerBatch(bid);
 applyServerStatus(status);
 el('resume').hidden=false;
 if(status.state==='paused'){
  await readServerStatus();
  if(batchState.results.length)renderBatchResults();
  const reason=pausedReasonText(status,'計算を一時停止しています。');
  showErrorLog(buildErrorLog({messageText:reason,detail:status.error_detail||''}));
  message(reason,true);
 }
}
function waitForBatchUpdate(){
 return new Promise(resolve=>{
  if(typeof document.visibilityState==='undefined'){setTimeout(resolve,12000);return;}
  let timer;
  const wake=()=>{
   if(document.visibilityState==='hidden')return;
   clearTimeout(timer);
   document.removeEventListener('visibilitychange',wake);
   window.removeEventListener('online',wake);
   resolve();
  };
  document.addEventListener('visibilitychange',wake);
  window.addEventListener('online',wake);
  if(document.visibilityState!=='hidden')timer=setTimeout(wake,12000);
 });
}
async function executeServerBatch(resume=false){
 if(!batchState.server_id){
  const {jobs,batch_mode,focus,policy,rules,meta_sha256,meta_preset_id,force_recalculate,
   auto_moves,compare_moves,move_strategy,move_threshold,move_threshold_setting,reader_automation_digest}=batchState;
  const request_id=batchState.server_request_id;
  const first=await api('batch-start',{request_id,jobs,batch_mode,focus,policy,rules,meta_sha256,
   meta_preset_id,force_recalculate,auto_moves,compare_moves,move_strategy,move_threshold,
   move_threshold_setting,reader_automation_digest});
  batchState.server_id=first.batch_id;
  rememberServerBatch(first.batch_id);
  sessionStorage.removeItem('pvpoke-app-batch');
  serverStatus=null;
 }
 if(stopRequested){
  applyServerStatus(await api('batch-cancel',{batch_id:batchState.server_id}));
 }else if(resume&&serverStatus?.state==='paused'){
  await api('batch-resume',{batch_id:batchState.server_id});
 }
 let shown=-1;
 for(;;){
  const status=await readServerStatus(!serverStatus);
  if(status.index!==shown&&batchState.results.length){renderBatchResults();shown=status.index;}
  const text=status.index+' / '+status.total+'構成 完了';
  if(status.state==='running'){
   message(text+'。サーバーで計算しています。');
   const etaSeconds=status.index>0&&Number.isFinite(status.elapsed_seconds)
    ?Math.ceil(status.elapsed_seconds*(status.total-status.index)/status.index):null;
   appDockUpdate({progress:status.total?Math.round(status.index/status.total*100):0,etaSeconds,message:text});
   await waitForBatchUpdate();
   continue;
  }
  if(status.state==='paused'){
   const reason=pausedReasonText(status,'計算を一時停止しました。');
   showErrorLog(buildErrorLog({messageText:reason,detail:status.error_detail||''}));
   message(reason,true);appDockFinish(false,'計算を一時停止しました',reason,false);
   el('resume').hidden=false;
   return;
  }
  const done=status.state==='done',final=batchState;
  if(done)void maybeNotifyBatchDone(status.request_id||final.server_request_id,status.batch_id);
  const endMessage=done?text+'。計算結果を保存しました。':text+'。計算を中止しました。';
  message(endMessage);appDockFinish(done,done?'計算完了':'計算を中止しました',endMessage,done);
  if(done&&readerAutomation?.digest===final.reader_automation_digest&&
   final.server_request_id===await readerAutomationRequestId())returnReaderAutomation(latestBatchCompletedResults(final),status.discard_safe);
  batchState=null;
  el('resume').hidden=true;
  if(!status.can_undo||!done){serverStatus=null;renderQueueActions();}
  return;
 }
}
async function editServerQueue(undo){
 if(!serverStatus||queueEditing)return;
 queueEditing=true;
 renderQueueActions();
 try{
  const status=await api('batch-edit',{batch_id:serverStatus.batch_id,undo,species_ids:[...queueSelected]});
  if(!batchState){
   batchState={server_id:status.batch_id,results:[]};
   el('resume').hidden=false;
  }
  applyServerStatus(status);
  queueSelected.clear();
  el('queueNotice').textContent=undo?'除外した対象を計算順に戻しました。':'未着手の構成を計算対象から除外しました。';
  if(!active&&status.state!=='paused')Promise.resolve().then(()=>el('resume').onclick());
 }catch(e){el('queueNotice').textContent=e.message;}
 finally{queueEditing=false;renderQueueActions();}
}
if(el('queueRemove'))el('queueRemove').onclick=()=>editServerQueue(false);
if(el('queueUndo'))el('queueUndo').onclick=()=>editServerQueue(true);

async function executeBatch(){
 if(!appDockState.running){
  appDockStart('個体値厳選を計算中',batchState.jobs.length+'構成の計算を開始します…',true);
 }
 for(;batchState.index<batchState.jobs.length;){
  await honorStop();
  const job=batchState.jobs[batchState.index];
  const stepMsg=job.name+'｜'+moveLabel(job.candidate)+'（'+(batchState.index+1)+' / '+batchState.jobs.length+'構成）';
  message(stepMsg);
  const donePct=batchState.jobs.length>1?Math.round((batchState.index/batchState.jobs.length)*100):null;
  appDockUpdate({progress:donePct,message:stepMsg});
  let result;
  if(batchState.run_ref){runRef=batchState.run_ref;result=await api('result',{run_ref:runRef,wait_seconds:2});}
  else{
   const data={candidate:job.candidate,ivs:job.ivs,batch_mode:job.batch_mode||batchState.batch_mode||'simple',focus_opponents:batchState.focus,report_format:batchState.report_format,selection_policy:batchState.policy,force_recalculate:batchState.force_recalculate===true,wait_seconds:0};
   if(batchState.policy?.ranking_quota&&(job.rules||batchState.rules))data.rules=job.rules||batchState.rules;
   if(job.rules||batchState.rules)data.rules=job.rules||batchState.rules;
   if(batchState.meta_sha256)data.expected_meta_sha256=batchState.meta_sha256;
   if(batchState.meta_preset_id)data.meta_preset_id=batchState.meta_preset_id;
   batchState.start_request_id=batchState.start_request_id||calculationRequestId();cacheBatch();
   data.request_id=batchState.start_request_id;
   result=await api('run',data);runRef=result.run_ref;batchState.run_ref=runRef;
   sessionStorage.setItem('pvpoke-app-run',runRef);cacheBatch();
  }
  await honorStop();
  result=await finish(result);
  if(batchState.compare_moves??batchState.auto_moves){
   if(!/^[a-f0-9]{64}$/.test(result.calculation_version||''))throw Error('計算データの更新版を識別できません。単一構成で計算するか、計算環境の設定を確認してください');
   if(batchState.calculation_version&&batchState.calculation_version!==result.calculation_version)throw Error('計算中にゲームデータまたは計算処理が更新されました。古い結果を混ぜず、新しく計算し直してください');
   batchState.calculation_version=result.calculation_version;
  }
  result.display_name=job.name;
  result.source_sections=job.source_sections||[];result.source_records=job.source_records||[];result.pokemon_status=job.pokemon_status;
  result.moveset_group=job.moveset_group;result.moveset_plan=job.moveset_plan;
  if(job.saved_selection)result.saved_selection=job.saved_selection;
  batchState.meta_sha256=result.meta_sha256;await honorStop();batchState.results.push(result);batchState.index++;
  batchState.run_ref=null;delete batchState.start_request_id;runRef=null;sessionStorage.removeItem('pvpoke-app-run');cacheBatch();
  renderBatchResults();
 }
 const doneMsg=batchState.jobs.length+'構成すべての計算と推薦が完了しました。';
 message(doneMsg);
 appDockFinish(true,'計算完了',doneMsg,true);
 el('results').scrollIntoView?.({block:'start'});el('results').focus?.({preventScroll:true});
 if(readerAutomation)returnReaderAutomation(latestBatchCompletedResults(batchState));
 sessionStorage.removeItem('pvpoke-app-batch');batchState=null;runRef=null;el('resume').hidden=true;
}
async function connect(auto=false){credential=auto?'':el('credential').value.trim();if(!auto&&!credential){message('接続キーを入力してください。',true);return;}el('connect').disabled=true;try{if(!auto&&el('remember').checked){try{await api('session');credential='';}catch(e){if(e.status!==401)throw e;el('remember').checked=false;}}const cat=await api('catalog');if(!cat.ready)throw Error(cat.error||'ゲームデータを読込中です。少し待って接続してください。');catalog=cat.species;refreshPurifyPreview();serverBatches=cat.server_selection_batches===true;cpms=Array.isArray(cat.cpms)?cat.cpms:[];activeSelectionContext=cat.selection_context||null;el('savedSelectionOpen').hidden=!savedSelectionsEnabled();el('includeSavedLabel').hidden=!savedSelectionsEnabled();el('savedSelectionOpen').onclick=openSavedSelections;moveCatalog=cat.moves||{};prepareLabels();presets=cat.app_presets||cat.presets;el('credential').value='';el('login').hidden=true;el('workspace').hidden=false;el('selectionSettingsOpen').hidden=false;updateLowScorePanelVisibility();const opts=el('preset');opts.replaceChildren();const custom=document.createElement('option');custom.value='';custom.textContent='直接指定・貼り付け';opts.append(custom);for(const p of presets){const o=document.createElement('option');o.value=presetKey(p);o.textContent=p.name+' / '+p.fast+' / '+p.charged1+' / '+p.charged2;opts.append(o);}el('presetHint').textContent='登録済みの技構成 '+presets.length+'件。プリセット外も、全ポケモンの選択・CSV貼り付けから計算できます。';const speciesOptions=Object.keys(catalog).sort((a,b)=>(catalog[a].name_ja||catalog[a].name||a).localeCompare(catalog[b].name_ja||catalog[b].name||b,'ja'));el('allSpecies').replaceChildren();el('speciesList').replaceChildren();for(const sid of speciesOptions){const label=(catalog[sid].name_ja||catalog[sid].name||sid)+' ('+sid+')';const o=document.createElement('option');o.value=sid;o.textContent=label;el('allSpecies').append(o);const hint=document.createElement('option');hint.value=sid;hint.label=label;el('speciesList').append(hint);}if(purifyPageMode){message('リトレーン後の試算専用です。通常の厳選は開始していません。');return;}const preferred=presets.find(p=>p.species==='quagsire'&&p.charged2==='STONE_EDGE')||presets[0];if(preferred)setCandidate(preferred);runRef=sessionStorage.getItem('pvpoke-app-run');try{batchState=JSON.parse(sessionStorage.getItem('pvpoke-app-batch')||'null');}catch{batchState=null;}if(batchState?.jobs){const jobs=batchState.jobs.every(j=>j.moveset_group!==undefined)?batchState.jobs.filter((j,i,a)=>a.findIndex(x=>x.moveset_group===j.moveset_group)===i):batchState.jobs;setImportedJobs(jobs);if(batchState.auto_moves!==undefined)el('autoMoves').checked=batchState.auto_moves;if(batchState.move_threshold!==undefined)el('moveThreshold').value=batchState.move_threshold_setting??batchState.move_threshold;if(batchState.move_strategy)el('moveStrategy').value=batchState.move_strategy;}if(batchState?.results?.length)renderBatchResults();el('resume').hidden=!(runRef||batchState);message('接続できました。');if(new URLSearchParams(location.search||'').get('tool')==='low-score'){el('lowScorePanel').scrollIntoView?.();await loadLowScores();}await refreshMetaStatus(true);if(serverBatches&&!runRef&&(!batchState||batchState.server_request_id))await restoreServerBatch();if(readerAutomation&&batchState&&(batchState.reader_automation_digest!==readerAutomation.digest||(batchState.server_request_id&&batchState.server_request_id!==await readerAutomationRequestId())))throw Error('別の計算が残っています。既存の計算を完了または中止してください');await autoImportReader();if(!active&&batchState&&(readerAutomation||batchState.server_id||batchState.server_request_id)&&serverStatus?.state!=='paused')Promise.resolve().then(()=>el('resume').onclick());}catch(e){credential='';if(!auto||e.status!==401)message(e.message,true);}finally{el('connect').disabled=false;}}
el('connect').onclick=()=>connect(false);
el('preset').onchange=()=>{bulkStatusUndo=null;el('bulkStatusUndo').hidden=true;setPreset();};el('species').onchange=()=>{inputPokemonStatus=null;bulkStatusUndo=null;el('bulkStatusUndo').hidden=true;resolveTypedSpecies();el('allSpecies').value=el('species').value;el('preset').value='';moves();};
el('allSpecies').onchange=()=>{inputPokemonStatus=null;bulkStatusUndo=null;el('bulkStatusUndo').hidden=true;el('species').value=el('allSpecies').value;el('preset').value='';moves();};
el('charged3').onchange=updateExtraChargedMoveSummary;
el('charged1').onchange=el('charged2').onchange=()=>{
 fillExtraChargedMove(el('charged3'),currentCandidate());
 updateExtraChargedMoveSummary();
};
if(el('megaLevel'))el('megaLevel').onchange=()=>{const smWrap=el('superMaxHypothesisWrap'),smSel=el('superMaxHypothesis');const show=el('megaLevel').value==='4'&&!el('megaMoveSettings')?.hidden;if(smWrap)smWrap.hidden=!show;if(!show&&smSel)smSel.value='none';};
el('singleForm').onclick=()=>{if(!active&&!batchState){inputPokemonStatus=null;bulkStatusUndo=null;el('bulkStatusUndo').hidden=true;if(el('queueExclusionNote')){el('queueExclusionNote').hidden=true;el('queueExclusionNote').textContent='';}setImportedJobs(null);message('単一種のフォームに切り替えました。貼り付けた元の入力は上の欄に残っています。');}};
async function importInput(){
 if(active||batchState)return false;
 if(metaWorking||metaDraft){
  message('メタ編集を保存するか閉じてから取り込んでください。',true);
  return false;
 }
 setBusy(true);
 try{
  if(!chosenMeta())await refreshMetaStatus(true);
  if(!chosenMeta())throw Error('メタプリセットを選択してください。');
  const quota=readRankingQuota();
  const parsed=await api('import',{text:el('importText').value,current:currentCandidate(),registered_movesets:importRegisteredMovesets(),
   all_species_mode:el('importAllSpecies')?.checked===true,
   ...(quota?.enabled===true?{ranking_quota:{bands:quota.bands,overrides:quota.overrides}}:{})});
  const jobs=parsed.jobs||[parsed];
  if(!jobs.length)throw Error('取り込む個体値がありません');
  setCandidate(jobs[0].candidate);el('ivs').value=jobs[0].ivs;
  setImportedJobs(jobs);bulkStatusUndo=null;el('bulkStatusUndo').hidden=true;
  if(el('queueExclusionNote')){
   const excluded=parsed.excluded_pre_evolutions||[],notes=[...(parsed.cp_notices||[])];
   if(excluded.length)notes.unshift('※ '+excluded.join('、')+' は計算対象外とし、個体値のみ進化先へ引き継いでいます');
   el('queueExclusionNote').hidden=!notes.length;
   el('queueExclusionNote').textContent=notes.join('。');
  }
  message([...jobs.map(j=>j.name+'：'+j.candidate_count+'個体'),...(parsed.warnings||[]),'取り込みました。計算を準備します。'].join('\n'));
  return true;
 }catch(e){message(e.message,true);return false;}finally{setBusy(false);}
}
async function autoImportReader(){
 if(!readerImportPending||readerImportInFlight||active||batchState||el('workspace').hidden)return;
 readerImportPending=false;readerImportInFlight=true;
 try{
  el('importText').value=readerInputText;
  if(await importInput())await startSelection();
 }finally{readerImportInFlight=false;if(readerImportPending&&!batchState)Promise.resolve().then(autoImportReader);}
}
el('importInput').onclick=async()=>{if(await importInput())await startSelection();};
el('importText').addEventListener?.('paste',()=>{
 // Paste fires before the browser inserts text. It uses the same guarded import as the button.
 if(serverBatches&&!active&&!batchState)setTimeout(()=>{if(!active&&!batchState&&el('importText').value.trim())el('importInput').onclick();},0);
});
el('evaluation').onchange=()=>{el('evaluation').value='app';el('run').textContent='計算して結果を表示';};
function handleCalculationError(e){
 if(batchState?.server_id||batchState?.server_request_id){
  if(!batchState.server_id&&[400,409,413].includes(e.status)){
   void removeBatchNotification(batchState.server_request_id);
   batchState=null;sessionStorage.removeItem('pvpoke-app-batch');
  }
  el('resume').hidden=!batchState;
  if(batchState&&e.status!==401&&(e.transient||e.name==='TypeError'||e.name==='AbortError')){
   window.addEventListener('online',()=>{if(!active&&batchState)el('resume').onclick();},{once:true});
  }
  const detail=batchState?.server_id?e.message+'\n通信が復旧したら「前の計算を再開」で保存済み結果を取得できます。':e.message;
  showErrorLog(buildErrorLog({messageText:detail,detail:serverStatus?.error_detail||'',apiPath:e.apiPath||'',status:e.status??null}));
  message(detail,true);appDockFinish(false,'計算状態を確認してください',detail,false);
  return;
 }
 if(stopRequested&&!stopError){
  batchState=null;runRef=null;
  sessionStorage.removeItem('pvpoke-app-run');sessionStorage.removeItem('pvpoke-app-batch');
  el('resume').hidden=true;
  const msg='計算を中止しました。完了済みの結果は表示したままです。';
  message(msg);
  appDockFinish(false,'計算を中止しました',msg,false);
  return;
 }
 if(batchState&&!batchState.results.length&&!batchState.run_ref&&!batchState.start_request_id){
  batchState=null;sessionStorage.removeItem('pvpoke-app-batch');
 }
 const errMsg=(stopError||e).message;
 const errTarget=stopError||e;
 showErrorLog(buildErrorLog({messageText:errMsg,detail:serverStatus?.error_detail||'',apiPath:errTarget?.apiPath||'',status:errTarget?.status??null}));
 message(errMsg+'\n完了済みの結果は表示を保持しています。後続の対象は未実行です。',true);
 appDockFinish(false,'計算エラー',errMsg,false);
 el('resume').hidden=!(runRef||batchState);
}
async function cancelPausedOrPendingBatch(){
 if(active)return;
 if(batchState?.server_id&&serverStatus?.state==='paused'){
  try{
   if(el('cancelPausedBatch'))el('cancelPausedBatch').disabled=true;
   const status=await api('batch-cancel',{batch_id:batchState.server_id});
   applyServerStatus(status);
   const text=status.index+' / '+status.total+'構成 完了。計算を中止しました。';
   batchState=null;serverStatus=null;
   try{localStorage.removeItem(durableBatchKey);}catch{}
   sessionStorage.removeItem('pvpoke-app-batch');
   el('resume').hidden=true;
   syncCancelControls();
   renderQueueActions();
   message(text);
   if(readerImportPending&&!readerImportInFlight)Promise.resolve().then(autoImportReader);
  }catch(e){
   if(el('cancelPausedBatch'))el('cancelPausedBatch').disabled=false;
   message(e.message,true);
  }
  return;
 }
 if(batchState&&!batchState.server_id){
  batchState=null;runRef=null;
  sessionStorage.removeItem('pvpoke-app-run');sessionStorage.removeItem('pvpoke-app-batch');
  el('resume').hidden=true;
  syncCancelControls();
  message('未完了の計算を中止しました。');
  if(readerImportPending&&!readerImportInFlight)Promise.resolve().then(autoImportReader);
 }
}
if(el('cancelPausedBatch'))el('cancelPausedBatch').onclick=cancelPausedOrPendingBatch;
el('cancelRun').onclick=async()=>{
 if(stopRequested)return;
 if(!active&&serverStatus?.state==='paused'){
  await cancelPausedOrPendingBatch();
  return;
 }
 if(!active||!calculating)return;
 stopRequested=true;el('cancelRun').disabled=true;
 message('中止を要求しました。処理終了を確認中です。');
 appDockUpdate({message:'中止を要求しました。処理終了を確認中です…'});
 if(batchState?.server_id){
  try{applyServerStatus(await api('batch-cancel',{batch_id:batchState.server_id}));}
  catch(e){stopRequested=false;el('cancelRun').disabled=false;message(e.message,true);}
 }else if(runRef){
  try{await stopActiveRun();}catch(e){
   message('サーバー側の停止を確認できませんでした: '+e.message,true);
  }
 }
};

async function includeSavedCandidates(jobs){
 const speciesIds=[...new Set(jobs.map(job=>job.candidate.species).filter(isOrdinarySelectionForm))];
 const snapshots=new Map();
 for(let i=0;i<speciesIds.length;i+=128){
  await honorStop();
  const data=await api('missing-analysis',{action:'selection_pool',species_ids:speciesIds.slice(i,i+128)});
  for(const [species,snapshot] of Object.entries(data.snapshots))snapshots.set(species,snapshot);
 }
 await honorStop();
 return jobs.map(job=>{
  const saved=snapshots.get(job.candidate.species);
  if(!saved?.ivs.length)return job;
  const incoming=job.ivs.replace(/[，、]/g,',').split(/\r?\n/).filter(line=>line.trim()).map(line=>{
   const parts=line.split(',').map(part=>part.trim());
   if(parts.length!==3||parts.some(part=>!/^\d{1,2}$/.test(part)||Number(part)>15))
    throw Error(job.name+'の個体値を確認してください。');
   return parts.map(Number).join('/');
  });
  const seen=new Set(incoming);
  if(!incoming.length||seen.size!==incoming.length)throw Error(job.name+'の個体値が空欄または重複しています。');
  const added=saved.ivs.filter(iv=>!seen.has(iv));
  return {...job,ivs:[...incoming,...added].map(iv=>iv.replaceAll('/',',')).join('\n'),
   candidate_count:incoming.length+added.length,
   saved_selection:{revision:saved.revision,links:saved.links,added_ivs:added,
    needs_reevaluation:Boolean(saved.needs_reevaluation||saved.freshness?.needs_reevaluation),
    freshness_reasons:saved.freshness?.reasons||[]}};
 });
}

async function startSelection(){
 el('evaluation').value='app';
 if(active||batchState||metaWorking||metaDraft)return;
 if(!chosenMeta()){message('メタプリセットを選択してください。',true);return;}
 calculating=true;stopRequested=false;stopPromise=null;stopError=null;
 setBusy(true);el('results').hidden=true;
 appDockStart('個体値厳選を計算中','計算条件を準備しています…',true);
 try{
  const current=currentCandidate();
  const keep=importedSingle?.candidate.species===current.species&&importedSingle.ivs.trim()===el('ivs').value.trim();
  if(keep&&importedSingle?.candidate?.level_override!=null&&current.level_override==null){
   current.level_override=importedSingle.candidate.level_override;
  }
  const inputJobs=importedJobs||[{...(keep?importedSingle:{}),candidate:current,ivs:el('ivs').value,
   name:catalog[el('species').value]?.name_ja||el('species').value,
   source_records:keep?importedSingle.source_records:[],source_sections:keep?importedSingle.source_sections:[],pokemon_status:inputPokemonStatus}];
  for(const job of inputJobs){
   if(job.candidate&&job.candidate.level_override==null){
    const rec=job.source_records?.find(r=>r?.species===job.candidate.species&&(r.level_override!=null||r.current_level!=null||r.level!=null));
    const recLvl=rec?.level_override??rec?.current_level??rec?.level;
    if(recLvl!=null&&!isNaN(Number(recLvl)))job.candidate.level_override=Number(recLvl);
   }
  }
  const auto_moves=el('autoMoves').checked===true,threshold=Number(el('moveThreshold').value);
  if(auto_moves&&(!Number.isFinite(threshold)||threshold<0||threshold>1000))throw Error('技の平均Rating下限は0〜1000で指定してください');
  if(auto_moves&&el('evaluation').value!=='app')throw Error('自動の技比較は「アプリで自動推薦」で使用してください');
  const mode=auto_moves?el('moveStrategy').value:'manual';
  const rules=currentBattleRules(),meta_preset_id=selectedMetaId,meta_sha256=chosenMeta().sha256;
  const focus=el('focus').value.split('\n').map(x=>x.trim()).filter(Boolean);
  const policy={meaningful_win_lead:Number(el('lead').value)};
  const quota=readRankingQuota();
  if(quota?.enabled===true)policy.ranking_quota={bands:quota.bands,overrides:quota.overrides};
  const force_recalculate=el('forceRecalculate').checked===true;
  const compareSaved=!readerAutomation&&savedSelectionsEnabled()&&el('includeSaved').checked===true;
  const frozen=freezeSelectionModes(cpEligibleJobs(inputJobs,rules));
  const candidates=compareSaved?await includeSavedCandidates(frozen):frozen;
  const jobs=planMovesets(candidates,mode).map(job=>{
   if(!job.reader_mega)return job;
   const override=rules.cup_id==='all'?{...rules,cup_id:'great_mega',allow_cp_downscaling:true}:rules;
   return {...job,rules:override};
  });
  const compare_moves=el('evaluation').value==='app'&&(auto_moves||jobs.some((j,i,a)=>a.filter(x=>x.moveset_group===j.moveset_group).length>1));
  const plans=[...new Map(jobs.map(j=>[j.moveset_group,j.moveset_plan])).values()];
  el('movePlanSummary').textContent=plans.map(p=>p.selected+' / '+p.total+'構成を計算'+(p.omitted?'（選外 '+p.omitted+'構成は未計算）':'')+(p.incomplete?'。技性能データが不足しているため、自動候補の追加を省略しました。':'')).join(' / ');
  batchState={reader_automation_digest:readerAutomation?.digest||null,jobs,auto_moves,compare_moves,move_strategy:mode,move_threshold:auto_moves?threshold:0,move_threshold_setting:threshold,
   index:0,results:[],run_ref:null,meta_preset_id,meta_sha256,
   batch_mode:'simple',report_format:'app',focus,policy,force_recalculate,rules};
  if(serverBatches){
   serverStatus=null;
   queueSelected.clear();
   if(el('queueNotice'))el('queueNotice').textContent='';
   const readerRequestId=await readerAutomationRequestId();
   batchState.server_request_id=readerRequestId||calculationRequestId();
   cacheBatch();
   await honorStop();
   if(!readerRequestId)await armBatchNotification(batchState.server_request_id);
   await executeServerBatch();
  }else{cacheBatch();await executeBatch();}
 }catch(e){handleCalculationError(e);}finally{calculating=false;setBusy(false);}
}
el('run').onclick=startSelection;
el('resume').onclick=async()=>{
 if(active||!(runRef||batchState))return;
 calculating=true;stopRequested=false;stopPromise=null;stopError=null;setBusy(true);
 appDockStart('個体値厳選を再開中','前回の計算状態を確認しています…',true);
 try{
  if(batchState?.server_id||batchState?.server_request_id){await executeServerBatch(true);}
  else if(batchState){await executeBatch();}
  else{const result=await finish(await api('result',{run_ref:runRef,wait_seconds:2}));renderSelectionResults([result]);runRef=null;sessionStorage.removeItem('pvpoke-app-run');el('resume').hidden=true;const msg='計算と結果の確認が完了しました。';message(msg);appDockFinish(true,'計算完了',msg,true);}
 }catch(e){handleCalculationError(e);}finally{calculating=false;setBusy(false);}
};
el('disconnect').onclick=async()=>{try{await api('logout');}catch(e){message('ログアウトできませんでした。再試行してください。',true);return;}disableBatchNotifications();credential='';catalog={};resetPurifyPreview();metaState=null;selectedMetaId=null;clearMetaExport();nameEntries=[];opponentLabels.clear();displayedResults=[];nicknameBindings=[];presets=[];lastResult=null;setImportedJobs(null);currentLevelOverride=null;batchState=null;el('savedSelectionPanel').replaceChildren();el('savedSelectionPanel').hidden=true;el('savedSelectionOpen').setAttribute('aria-expanded','false');el('results').replaceChildren();el('workspace').hidden=true;el('selectionSettingsOpen').hidden=true;el('selectionSettings').hidden=true;el('login').hidden=false;resetMetaUpload();message('接続を解除しました。このブラウザのログイン情報も削除しました。');};
// Opt-in reader automation uses the existing authenticated browser and selected meta.
// One-shot read-only preview. No ordinary work queue, write, automation,
// sessionStorage, global results binding, or search handoff via app links.
let purifyInput=null, purifyGeneration=0, purifyPageMode=false;
const purifySeen=new Set();
const purifySchema='pokemoniv-box-purification-preview-v1';
const purifyScope='purification-evaluation-v1';
function resetPurifyPreview(){
 purifyGeneration++;purifyInput=null;purifyPageMode=false;
 if(el('purifyPreviewPanel'))el('purifyPreviewPanel').hidden=true;
 if(el('purifyPreviewResult'))el('purifyPreviewResult').replaceChildren();
 if(el('purifyPreviewStatus'))el('purifyPreviewStatus').textContent='';
}
function purifyMessage(text){
 const status=el('purifyPreviewStatus');if(status)status.textContent=text;
}
function fillPurifySelect(id,values,name){
 el(id).replaceChildren();
 const blank=document.createElement('option');blank.value='';blank.textContent='選択してください';el(id).append(blank);
 for(const value of values){
  const opt=document.createElement('option');opt.value=value;opt.textContent=name(value);el(id).append(opt);
 }
}
function purifyLabel(id){return catalog[id]?.name_ja||catalog[id]?.name||id;}
function refreshPurifyMoves(){
 const id=el('purifyPreviewTarget').value, p=catalog[id]||{};
 for(const [field,moves] of [['purifyPreviewFast',p.fastMoves],['purifyPreviewCharge1',p.chargedMoves],['purifyPreviewCharge2',p.chargedMoves]]){
  fillPurifySelect(field,(moves||[]).filter(x=>x!=='FRUSTRATION'),m=>moveCatalog[m]?.name_ja||m);
 }
}
function refreshPurifyPreview(){
 if(!purifyInput||!Object.keys(catalog).length)return;
 fillPurifySelect('purifyPreviewTarget',purifyInput.targets.filter(id=>Object.hasOwn(catalog,id)),purifyLabel);
 refreshPurifyMoves();
 el('purifyPreviewRun').disabled=false;
}
function receivePurifyInput(){
 const params=new URLSearchParams(location.hash.slice(1));
 if(!params.has('purify_preview')&&!params.has('purify_preview_sha256'))return false;
 // Never leave original records in the address bar/history even on malformed
 // data or a fragment combining multiple incompatible operations.
 history.replaceState(null,'',location.pathname+location.search);
 resetPurifyPreview();
 purifyPageMode=true;
 el('purifyPreviewPanel').hidden=false;
 el('purifyPreviewRun').disabled=true;
 if(active||calculating||readerImportPending){purifyMessage('通常の厳選が進行中です。このデータは取り込んでいません。');return true;}
 const gen=purifyGeneration;
 const encoded=params.get('purify_preview'),sha=params.get('purify_preview_sha256');
 const reject=()=>{if(gen===purifyGeneration)purifyMessage('試算データを確認できません。読み取りアプリの専用ボタンから送り直してください。');};
 if([...params.keys()].length!==2||params.getAll('purify_preview').length!==1||params.getAll('purify_preview_sha256').length!==1||
    !encoded||encoded.length>10923||!/^[A-Za-z0-9_-]+$/.test(encoded)||!/^[a-f0-9]{64}$/.test(sha||'')||!globalThis.crypto?.subtle){reject();return true;}
 async function stage(){
  try{
   const pad='='.repeat((4-encoded.length%4)%4);
   const bytes=Uint8Array.from(atob(encoded.replace(/-/g,'+').replace(/_/g,'/')+pad), c=>c.charCodeAt(0));
   if(!bytes.length||bytes.length>8192)throw Error();
   const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
   if(Array.from(digest,x=>x.toString(16).padStart(2,'0')).join('')!==sha)throw Error();
   const d=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
   if(d.schema!==purifySchema||d.profile!=='assume-tl25-or-higher-no-buddy-v1'||!Number.isSafeInteger(d.issued_ms)||d.issued_ms>Date.now()+60000||Date.now()-d.issued_ms>600000||
      !/^[a-f0-9]{32}$/.test(d.nonce||'')||purifySeen.has(d.nonce)||purifySeen.size>=128||!Array.isArray(d.rows)||d.rows.length<1||d.rows.length>24)throw Error();
   const targets=new Set();
   for(const [i,row] of d.rows.entries()){
    if(!row||row.row_id!==i||row.actual_status!=='shadow'||row.source_kind!=='box_shadow_badge'||
       !/^[a-z0-9_]{1,64}$/.test(row.source_species||'')||!Array.isArray(row.verified_evolution_targets)||row.verified_evolution_targets.length>8||
       row.verified_evolution_targets.some(id=>typeof id!=='string'||!/^[a-z0-9_]{1,64}$/.test(id)))throw Error();
    targets.add(row.source_species);row.verified_evolution_targets.forEach(id=>targets.add(id));
   }
   if(gen!==purifyGeneration)return;
   purifySeen.add(d.nonce);
   purifyInput={encoded,sha,targets:[...targets],rowCount:d.rows.length};
   purifyMessage(d.rows.length+'件の読取データを受信しました。進化先と技を選んで試算してください。');
   refreshPurifyPreview();
  }catch{reject();}
 }
 stage();
 return true;
}
function displayPurifyPreview(result,rowCount){
 if(!result||result.schema!==purifyScope||result.preview_only!==true||!Array.isArray(result.rows)||result.rows.length!==rowCount)throw Error('試算結果を確認できません');
 const target=el('purifyPreviewResult');target.replaceChildren();
 function line(parent,text,tag='p'){const el=document.createElement(tag);el.textContent=text;parent.append(el);return el;}
 const labels={ranked_reference_only:'参考厳選を計算済み',excluded_post_cp_over_cap:'進化後の試算CPが1500を超過、未評価',ranking_unavailable:'対照計算を確認できません',evolution_target_unverified:'この進化先を確認できないため未計算',post_purification_level_unverified:'PLを確定できないため未計算'};
 const ranked=result.rows.filter(row=>row.status==='ranked_reference_only').length;
 purifyMessage(ranked+'件を参考評価、'+(rowCount-ranked)+'件は未評価。対照'+result.reference_opponent_count+' / 登録'+result.configured_opponent_count+'技構成、シールド'+result.condition_count+'条件。');
 for(const [index,row] of result.rows.entries()){
  if(!row.observed||row.row_id!==index||row.observed.status!=='shadow')throw Error('元の行を確認できません');
  const section=document.createElement('section');section.className='card';target.append(section);
  const source=row.observed, calc=row.evaluation;
  line(section,'#'+(index+1)+' '+purifyLabel(source.source_species)+'（元はシャドウ）','h3');
  line(section,'元の個体値：'+source.ivs.join('/')+'　元のCP：'+source.cp);
  line(section,labels[row.status]||'安全な照合材料が足りないため未計算');
  if(calc)line(section,'試算用個体値：'+calc.ivs.join('/')+'　リトレーン後CP：'+calc.post_purification_source_cp+'　'+purifyLabel(calc.species)+'にしてからのCP：'+calc.post_purification_evolved_cp+(calc.goal_cp==null?'':'　強化目標CP：'+calc.goal_cp));
  if(row.reference_summary)line(section,'試算の平均Rating：'+row.reference_summary.mean_matrix_rating+(row.reference_summary.grade?'　'+row.reference_summary.grade:''));
  const handoff=row.original_search_handoff;
  if(handoff&&handoff.kind==='manual-original-search-only'&&handoff.row_id===index&&handoff.status==='shadow'&&handoff.cp===source.cp&&handoff.source_species===source.source_species&&String(handoff.ivs)===String(source.ivs)&&/&shadow&cp\d+$/.test(handoff.query)){
   line(section,'元の個体を手動で検索（候補が複数あれば個体値を照合）：');
   const field=document.createElement('input');field.readOnly=true;field.value=handoff.query;field.setAttribute('aria-label','元の個体の検索式');section.append(field);
   const copy=document.createElement('button');copy.type='button';copy.textContent='元の検索式をコピー';section.append(copy);
   const status=line(section,'');status.setAttribute('role','status');
   copy.onclick=async()=>{try{await navigator.clipboard.writeText(field.value);status.textContent='元の検索式をコピーしました。';}catch{field.focus();field.select();status.textContent='コピーできませんでした。表示中の検索式を手動でコピーしてください。';}};
  }
 }
}
if(el('purifyPreviewTarget'))el('purifyPreviewTarget').onchange=refreshPurifyMoves;
if(el('purifyPreviewClose'))el('purifyPreviewClose').onclick=resetPurifyPreview;
if(el('purifyPreviewRun'))el('purifyPreviewRun').onclick=async()=>{
 const input=purifyInput,gen=purifyGeneration;
 if(!input)return;
 const target=el('purifyPreviewTarget').value;
 const moves=['purifyPreviewFast','purifyPreviewCharge1','purifyPreviewCharge2'].map(id=>el(id).value);
 if(!target||moves.some(x=>!x)||moves[1]===moves[2]){purifyMessage('進化先、ノーマル技と異なる2つのスペシャル技を選んでください。');return;}
 purifyInput=null;el('purifyPreviewRun').disabled=true;
 purifyMessage('元の記録を変更せずに試算しています…');
 try{
  const result=await api('purification-preview',{payload:input.encoded,sha256:input.sha,target,moves});
  if(gen===purifyGeneration)displayPurifyPreview(result,input.rowCount);
 }catch{if(gen===purifyGeneration){el('purifyPreviewResult').replaceChildren();purifyMessage('試算を確認できませんでした。通常の厳選や元の記録は変更していません。必要なら読み取りアプリから送り直してください。');}}
};

let readerAutomation=null;
try{readerAutomation=JSON.parse(sessionStorage.getItem('pokemoniv-reader-automation')||'null');}catch{}
function configureReaderAutomation(params){
 const nonce=params.get('automation'),digest=params.get('digest');
 if(!nonce&&!digest){readerAutomation=null;sessionStorage.removeItem?.('pokemoniv-reader-automation');return;}
 if(!/^[a-f0-9]{64}$/.test(nonce||'')||!/^[a-f0-9]{64}$/.test(digest||''))throw Error('Invalid automation request');
 if(batchState&&(!readerAutomation||readerAutomation.digest!==digest||readerAutomation.nonce!==nonce))throw Error('別の計算が残っています。既存の計算を完了または中止してください');
 readerAutomation={nonce,digest};sessionStorage.setItem('pokemoniv-reader-automation',JSON.stringify(readerAutomation));
}
function discardSearchKey(query){return query.split('&').filter(t=>!['favorite','!favorite'].includes(t.trim().toLowerCase())).join('&');}
function isProvisionalOrUnexploredResult(r){
 const s=r?.selection;
 if(!s||s.complete!==true)return true;
 if(r.disguise_model||s.disguise_model)return true;
 // Saved app results predating the opponent flag cannot establish cleanup eligibility.
 if(s.provisional_disguise_opponent===true||
    (s.format==='app-recommendations-v1'&&s.provisional_disguise_opponent!==false))return true;
 const species=String(r.candidate?.species||s.candidate?.species||'').toLowerCase();
 if(species==='mimikyu'||species==='mimikyu_busted'||species.startsWith('minior'))return true;
 if(s.minior_experimental)return true;
 const superMaxMode=r.rules?.super_max_mode||s.rules?.super_max_mode;
 if(superMaxMode==='hypothesis_1_pl52'||superMaxMode==='hypothesis_2_pl53')return true;
 if(r.mega_condition?.super_max_cp_applied===true||r.comparison_mode==='unconfirmed_reference_only')return true;
 if(r.provisional===true||s.provisional===true||Boolean(r.provisional_model||s.provisional_model))return true;
 if(r.unexplored===true||s.unexplored===true||s.coverage_incomplete===true)return true;
 if(r.cleanup_eligible===false||s.cleanup_eligible===false)return true;
 if(r.saved_selection?.needs_reevaluation===true||r.freshness?.needs_reevaluation===true||
    s.needs_reevaluation===true||r.pool_diff?.needs_reevaluation===true||r.pool_diff?.cleanup_eligible===false)return true;
 if(r.iv_search&&r.iv_search.state!=='complete')return true;
 if(r.observed_search&&(r.observed_search.status!=='complete'||
    !['policy_found','no_policy_in_declared_class'].includes(r.observed_search.stop_reason)||
    r.observed_search.policy_scope_truncated===true))return true;
 if(r.tactic_search&&r.tactic_search.state!=='complete')return true;
 if(Array.isArray(s.excluded)?s.excluded.length>0:(typeof s.excluded==='number'&&s.excluded>0))return true;
 return false;
}
function readerDiscardQueries(results,keep=[]){
 // A search sent as a keep candidate must never also be sent for cleanup.
 const protectedSearches=new Set(keep.map(item=>discardSearchKey(item.search)));
 if(typeof cpReviewRequired==='function'&&results.some(cpReviewRequired))return [];
 for(const r of results)for(const source of r.source_records||[]){
  if(source.cp_review)protectedSearches.add(discardSearchKey(xxlProtectedSearch(statusSearch(source.search_string,source.pokemon_status||r.pokemon_status))));
 }
 // Fail closed: every applicable evolution/moveset must explicitly dominate the IV.
 const sources=new Map();
 for(const r of results)for(const source of r.source_records||[]){
  const q=discardSearchKey(xxlProtectedSearch(statusSearch(source.search_string,source.pokemon_status||r.pokemon_status)));
  if(protectedSearches.has(q))continue;
  if(q.split('&').some(t=>t.trim().toLowerCase()==='!xxl'))continue; // Ambiguous size-dependent forms require review; never widen their identity.
  if(!q||/[;,|\n\r]/.test(q)||!/(?:^|&)cp[0-9]+(?:&|$)/i.test(q))continue;
  if(!sources.has(q))sources.set(q,[]);sources.get(q).push({r,iv:source.ivs});
 }
 return [...sources].filter(([q,entries])=>entries.length&&entries.every(({r,iv})=>{
  if(isProvisionalOrUnexploredResult(r))return false;
  const s=r.selection;
  if(!s.dominated_by?.[iv]?.length)return false;
  const keep=(s.recommendations||[]).flatMap(x=>[x,...(x.equivalent_candidates||[])]);
  return ![...keep,...(s.review_candidates||[]),...(s.additional_candidates||[])].some(x=>x.ivs===iv);
 })).map(([q])=>q);
}
function returnReaderAutomation(results,discardSafe=true){
 if(!readerAutomation)return;
 const keep=displayedResults.some(r=>r.selection?.recommendations?.length)?JSON.parse(overlayExport(displayedResults)):{format:'pokemoniv-overlay-v2',items:[]};
 const result={format:'pokemoniv-automation-v1',...readerAutomation,keep,discard:discardSafe?readerDiscardQueries(results,keep.items):[]};
 const bytes=new TextEncoder().encode(JSON.stringify(result));
 if(bytes.length>18000){message('計算完了。結果が大きいため自動で返せません。Androidへ送るボタンから分割して適用してください。',true);return;}
 let binary='';for(const b of bytes)binary+=String.fromCharCode(b);
 const encoded=btoa(binary).replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
 const url='intent://automation?payload='+encoded+'#Intent;scheme=pokemonivreader;package=com.example.pokemonivreader;end';
 const button=node('button','整理結果を読み取りアプリへ返す',el('results'),'primary');
 button.onclick=()=>window.location.assign(url);
 readerAutomation=null;sessionStorage.removeItem?.('pokemoniv-reader-automation');
 message('計算完了。自動で戻らない場合は「整理結果を読み取りアプリへ返す」を押してください。');
 try{window.location.assign(url);}catch{}
}

// Reader-to-browser handoff is kept in a URL fragment, never sent in an HTTP request.
function receiveReaderInput(){
 const params=new URLSearchParams(location.hash.slice(1));
 const encoded=params.get('ivdata');
 if(!encoded)return false;
 // Remove imported data from the address bar before parsing or showing it.
 history.replaceState(null,'',location.pathname+location.search);
 try{
  if(encoded.length>512000||!/^[A-Za-z0-9_-]+$/.test(encoded))throw Error('Invalid payload');
  const pad='='.repeat((4-encoded.length%4)%4);
  const bytes=Uint8Array.from(atob(encoded.replace(/-/g,'+').replace(/_/g,'/')+pad),c=>c.charCodeAt(0));
  const value=new TextDecoder('utf-8',{fatal:true}).decode(bytes);
  if(bytes.length>384000||!/(?:^|\r?\n)#[ \t]+\S/.test(value))throw Error('Invalid IV input');
  if(value===readerInputText&&(readerImportPending||active))return false;
  if(active&&readerAutomation&&params.get('digest')!==readerAutomation.digest){
   message('自動厳選が進行中です。完了後に読み取りアプリからもう一度送ってください。',true);
   return false;
  }
  configureReaderAutomation(params);readerInputText=value;readerImportPending=true;
  if(!active)el('importText').value=value;
  message('読み取りアプリから個体値を受け取りました。接続後に取り込み、計算します。');
  return true;
 }catch(e){message('読み取りデータを自動入力できませんでした。コピーした内容を手動で貼り付けてください。',true);return false;}
}
const access=new URLSearchParams(location.hash.slice(1)).get('access');
if(receivePurifyInput()){connect(true);}else if(access){history.replaceState(null,'',location.pathname+location.search);el('remember').checked=false;el('credential').value=access;connect(false);}else{receiveReaderInput();connect(true);}
if(typeof window!=='undefined')window.addEventListener('hashchange',()=>{if(receivePurifyInput())return;if(receiveReaderInput()){resetPurifyPreview();autoImportReader();}});
</script></body></html>'''


def _extract_shared_block(start_marker: str, end_marker: str) -> str:
    start = HTML.index(start_marker) + len(start_marker)
    end = HTML.index(end_marker, start)
    return HTML[start:end].strip()


SHARED_META_EDITOR_CSS = _extract_shared_block(
    '/*SHARED_META_EDITOR_CSS_START*/', '/*SHARED_META_EDITOR_CSS_END*/'
)
SHARED_META_EDITOR_JS = _extract_shared_block(
    '/*SHARED_META_EDITOR_JS_START*/', '/*SHARED_META_EDITOR_JS_END*/'
)





