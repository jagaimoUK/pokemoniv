"""Mobile-first Party Builder page, protected by the existing app session."""
HTML = r'''<!doctype html>
<html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>パーティ作成</title><style>
.think-modes,.think-plans>div:first-of-type{display:flex;gap:6px;flex-wrap:wrap;margin:6px 0}.think-modes button{min-height:44px;padding:6px 10px;font-size:14px}
.think-modes button[aria-pressed=true],.think-card[aria-pressed=true]{background:#3c6c59;border-color:#a1e6c7}
.think-steps,.think-roles{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:4px;padding:0;list-style:none;margin:8px 0}
.think-steps li{min-width:0;font-size:12px;text-align:center;border-bottom:2px solid #557769;padding:4px 0;color:#adc5bd}
.think-steps li[data-past]{border-color:#91baaa}.think-steps li[aria-current=step]{color:#ebfff6;border-color:#a1e6c7;font-weight:bold}
.think-board{margin:6px 0 10px}.think-board h4,.think-plans h4{margin:4px 0 6px;font-size:14px}
.think-grid,.think-grid.tools{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px;align-items:stretch}
.think-card{position:relative;display:grid;justify-items:center;align-content:center;gap:4px;padding:5px 2px;border-radius:9px;min-height:56px;min-width:0;font-size:12px;background:#293f40}
.think-card:disabled{opacity:1;cursor:default}.think-card:disabled:not([aria-pressed=true]){border-color:#597771}
.think-name{max-width:100%;overflow-wrap:anywhere;text-align:center}
.think-types{display:flex;justify-content:center;gap:3px}.think-types span{min-width:1.4em;border-radius:4px;font-weight:bold;background:var(--think-type,#a4b8b3);color:#112227;padding:0 2px}
.think-marker:not(:empty){position:absolute;right:1px;top:1px;font-size:10px;background:#e1faea;color:#213c33;border-radius:3px;padding:0 2px}
.think-roles{grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}.think-slot{border:1px solid #53736e;border-radius:8px;padding:4px;text-align:center;min-width:0;overflow-wrap:anywhere}.think-slot strong{display:block;font-size:12px}
.think-step-text,.think-feedback,.think-tip p,.think-result p{font-size:13px;margin:6px 0}.think-tip{border-left:3px solid #b7d98c;background:#294741;padding:6px 8px;margin:6px 0;font-size:13px}.think-tip p:last-child{margin-bottom:0}.think-feedback:empty{display:none}
#practicePick .think-modes [hidden],#practicePick .think-steps[hidden]{display:none}
#practicePick,#practiceReview{scroll-margin-top:8px}#practiceReview .think-result{background:#243f3d;border-radius:11px;padding:8px;margin:8px 0}
.think-result h4{font-size:15px;margin:2px 0 8px}.think-matrix{width:100%;table-layout:fixed;border-spacing:2px;font-size:12px}
.think-matrix :is(th,td){padding:4px 2px;text-align:center;word-break:normal;overflow-wrap:anywhere;background:#304b4b;border-radius:4px}
.think-rating{font-size:17px;font-weight:700}.think-rating[data-rating=余裕],.think-rating[data-rating=拮抗以上]{color:#a3f4c9}
.think-rating[data-rating=厳しめ]{color:#ffdc9b}.think-rating[data-rating=厳しい]{color:#ffc0bc}.think-rating[data-rating=未計算]{color:#c0cbd0}

.continuity-table{max-width:100%;overflow-x:auto}.continuity-table table{width:100%;min-width:420px}.continuity-table td,.continuity-table th{vertical-align:top}.continuity-table td p{margin:5px 0;font-size:.85em}
:root{font:16px system-ui,sans-serif;background:#122126;color:#e2f1e9;color-scheme:dark}*{box-sizing:border-box}
body{margin:0}main{max-width:1040px;margin:auto;padding:16px 14px 110px}h1{margin:9px 0}h2{font-size:19px;margin:0 0 12px}h3{font-size:16px}
p{line-height:1.65;color:#b6cac4}a{color:#bbebd4}
.party-page-heading,.party-library-heading{display:flex;align-items:center;justify-content:space-between;gap:8px}
.party-page-heading h1,.party-library-heading h2{min-width:0;overflow-wrap:anywhere}
#partyLibraryOpen{flex:none;min-height:44px;font-size:14px;padding:6px 10px}
:is(#partyLibrary,#partyVideoPicker){width:min(460px,calc(100% - 20px));max-height:calc(100dvh - 24px);padding:16px;overflow:auto;overscroll-behavior:contain;color:inherit;background:#203138;border:1px solid #699e8b;border-radius:16px}
:is(#partyLibrary,#partyVideoPicker)::backdrop{background:#10191bd9}
.party-library-heading h2{margin:0}
.party-library-heading button{flex:none;min-height:44px}
#partyLibraryMessage{margin:8px 0;overflow-wrap:anywhere}
#partyLibraryMessage:empty{margin:0}
section{margin-top:15px;padding:17px;border:1px solid #47645d;border-radius:20px;background:#203138}
nav,.tools,.tabs{display:flex;flex-wrap:wrap;gap:8px;align-items:center}
button,nav a{border:1px solid #76a797;border-radius:16px;min-height:48px;padding:11px 15px;background:#385c50;color:#edf8f1;font:inherit;cursor:pointer;text-decoration:none}
button:disabled{opacity:.45}input,select,textarea{width:100%;border:1px solid #67887d;border-radius:12px;padding:11px;min-height:45px;background:#12252b;color:inherit;font:inherit}
input[type=checkbox]{width:auto;min-height:unset}label{font-size:13px;display:block;margin:10px 0 5px}
textarea{min-height:95px;resize:vertical}summary{cursor:pointer;min-height:44px;padding:10px 0;font-weight:bold}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.suggestions{display:flex;flex-direction:column;gap:6px;margin-top:6px;max-height:260px;overflow:auto}.suggestions button{text-align:left;width:100%;font-size:13px}.mon{padding:10px;border-radius:16px;background:#29413f;border:1px solid #557769}
.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
.fields label:first-child{grid-column:1/-1}
.tabs{margin:14px 0}.tabs button[aria-pressed=true]{background:#638b72}section[hidden],div[hidden]{display:none}
#status{white-space:pre-wrap;border-radius:14px;padding:12px;overflow-wrap:anywhere}
#swapAdvice,#weakResult,#selectionResult,#partyQualityResult{scroll-margin-top:16px}
.party-field-error{display:block;color:#ffbcb5;font-size:13px;line-height:1.45;margin-top:4px;overflow-wrap:anywhere}
.party-field-error:empty{display:none}[aria-invalid=true]{border-color:#ffaaa4}
.quality-board{--quality-up:#a1efd1;--quality-down:#ffc0bb;--quality-mixed:#f8dfa3;color:#edf7f3}
.quality-board h3{margin:12px 0 4px}.quality-board h4{margin:14px 0 6px}
.quality-board p{margin:6px 0 10px;font-size:13px;line-height:1.5}
.quality-scroll{max-width:100%;overflow-x:auto;overscroll-behavior-inline:contain}
.quality-board .quality-table :is(th,td){padding:8px 6px;text-align:center;border-inline:0}
.quality-board .quality-table :is(th,td):first-child{width:clamp(64px,13vw,132px);text-align:left;position:sticky;left:0;background:#1b2d30}
.quality-board .quality-table thead th{background:#294340}
.quality-plan-choices{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px}
.quality-plan-choices button{font-size:13px;min-height:44px;padding:7px 9px}
.quality-plan-choices button[aria-pressed=true]{background:#638b72;color:#101e1d;border-color:#b7e2cf;font-weight:700}
.quality-battle-bars{display:grid;gap:8px}
.quality-battle-row{display:grid;grid-template-columns:3.4rem minmax(0,1fr) minmax(6rem,auto);align-items:center;gap:6px;font-size:12px}
.quality-battle-bar{display:flex;overflow:hidden;min-height:14px;background:#172b2e;border-radius:5px}
.quality-battle-bar>span{flex-basis:0}
.quality-battle-win{background:#59b897}.quality-battle-loss{background:#df8584}
.quality-battle-draw{background:#d7c383}.quality-battle-missing{background:#819492}
.quality-br{display:block;border-radius:5px;padding:4px 2px;font-variant-numeric:tabular-nums}
.quality-br-win{background:#31584c;color:#b4f0d9}.quality-br-loss{background:#673f43;color:#ffd4d0}
.quality-br-tie{background:#566061;color:#edf7f3}
.quality-stack>span,.quality-stack>strong,.quality-stack>small{display:block;margin:0 0 4px}
.quality-stack small,.quality-card small{font-size:12px;color:#bed3c9}
.quality-up{color:var(--quality-up)}.quality-down{color:var(--quality-down)}.quality-mixed{color:var(--quality-mixed)}
.quality-delta{display:inline-block;font-weight:700;margin-inline-end:.4em;font-variant-numeric:tabular-nums}
.quality-changes{display:grid;gap:6px}
.quality-change{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:6px;align-items:center}
.quality-card{padding:8px;background:#193034;border:1px solid #537c71;border-radius:8px;overflow-wrap:anywhere}
.quality-card strong,.quality-card small{display:block}
.quality-type{display:inline-grid;place-items:center;vertical-align:middle;margin:0 3px 3px 0;width:1.6em;height:1.6em;
 border:1px solid var(--type-color,#b6c6c2);border-radius:.42em;color:var(--type-color,#b6c6c2);font-size:12px;font-weight:700}
.quality-shields{table-layout:fixed;text-align:center}.quality-shields th:first-child{width:22%}
.quality-shields :is(td,th){text-align:center;padding:3px}
.quality-shields button{width:100%;height:100%;min-height:46px;padding:3px;border-radius:7px;background:#263e40;font-size:12px}
.quality-shields button[aria-pressed=true]{outline:2px solid #a2e6ca;outline-offset:-2px;background:#365b51}
.quality-board .quality-detail{margin-top:16px}
@media(max-width:420px){.quality-board .quality-table{font-size:12px}.quality-board .quality-table :is(th,td){padding:6px 4px}.quality-card{padding:6px}}

#metaWeights{display:flex;flex-direction:column;gap:7px;margin-top:10px}
.weight-row{display:flex;gap:12px;align-items:center;justify-content:space-between;border:1px solid #4c6a5f;border-radius:14px;padding:8px 10px;background:#2a4140}
.weight-row span{flex:1;min-width:0;overflow-wrap:anywhere}
.weight-row select{width:115px;flex:0 0 115px;min-height:44px}
.weight-row small{display:block;color:#abc8bd;font-size:11px;margin-top:3px}
#metaWeightStatus{font-size:13px;margin-top:8px}
#metaFilter{margin-top:5px}
footer{position:fixed;bottom:0;left:0;right:0;background:#172d2cf5;border-top:1px solid #638276;padding:10px}
footer .tools{max-width:700px;margin:auto}footer button{flex:1}
.result{padding-top:10px;border-top:1px solid #557769;margin-top:10px}li{padding:4px 0}
.completion-card{padding:12px;margin:10px 0;border:1px solid #6a9586;border-radius:16px;background:#29413f}
dialog.party-comparison{position:fixed;inset:0;margin:0;width:100%;max-width:100%;height:100dvh;max-height:100dvh;border:0;border-radius:0;padding:0;background:#122126;color:#e2f1e9;overflow-y:auto;overscroll-behavior:contain;font-size:16px}
.party-comparison::backdrop{background:#122126}
.compare-header{position:sticky;top:0;z-index:5;background:#122126;padding:12px max(12px,env(safe-area-inset-right)) 12px max(12px,env(safe-area-inset-left));display:flex;justify-content:space-between;align-items:center;gap:12px;border-bottom:1px solid #47645d}.compare-header h2{margin:0;font-size:20px}.compare-header button{flex-shrink:0}
.compare-content{max-width:900px;margin:auto;padding:12px 12px max(24px,env(safe-area-inset-bottom))}.compare-content>p{font-size:16px;margin:12px 0}
.compare-controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.compare-controls label{margin:3px 0;font-size:16px}.compare-controls select{font-size:16px;min-height:48px;padding:10px 6px}
.party-comparison .compare-heatmap{table-layout:fixed;font-size:16px;width:100%;border-spacing:6px}
.party-comparison .compare-heatmap th,.party-comparison .compare-heatmap td{min-width:0;max-width:none;white-space:normal;overflow-wrap:anywhere;padding:12px 8px}
.party-comparison .compare-heatmap th{font-size:17px;position:static;text-align:center;background:#203138;border-radius:12px}
.party-comparison .compare-heatmap th:first-child{min-width:0;width:auto;position:static}
.party-comparison .compare-heatmap td{border-radius:14px;vertical-align:top}
.party-comparison .compare-heatmap td strong{display:block;font-size:18px;line-height:1.5;font-weight:600}
.party-comparison .compare-heatmap td span{display:block;padding:8px 0 2px;font-size:22px;line-height:1.4}
.party-comparison .compare-heatmap td small{display:block;font-size:16px;line-height:1.5}
.compare-scroll{overflow:visible;max-height:none;margin:12px 0}.compare-opponent{font-size:22px;line-height:1.5;margin:16px 0 8px}.compare-paging{justify-content:space-between;margin:14px 0}.compare-paging span{font-size:16px}
.heat-scroll{overflow-x:auto;max-width:100%;margin:12px 0}
.heatmap{border-collapse:separate;border-spacing:3px;text-align:center;font-size:12px;width:100%}
.heatmap th{padding:7px 3px;min-width:51px;max-width:95px;overflow-wrap:anywhere}
.heatmap th:first-child{min-width:95px;position:sticky;left:0;background:#203138;z-index:1;text-align:left}
.heatmap td{white-space:pre-line;font-variant-numeric:tabular-nums;padding:8px 2px;border-radius:8px}
.heat-win{background:#236e96;color:#fff}.heat-mid{background:#85819e;color:#fff}.heat-loss{background:#953276;color:#fff}.heat-unknown{background:#52615d;color:#fff}
.guide-banner{padding:11px 14px;margin:10px 0 14px;border:1px solid #96debf;border-left:5px solid #96debf;border-radius:14px;background:rgba(150,222,191,.1);font-size:14px;line-height:1.6}
.step-pill{display:inline-block;padding:1px 8px;margin-right:5px;border-radius:999px;background:#96debf;color:#112b23;font-weight:800;font-size:12px}
.guide-hint{display:inline-flex;align-items:center;gap:4px;padding:4px 8px;margin:4px 0;border-radius:8px;background:rgba(150,222,191,.15);border-left:3px solid #96debf;color:#96debf;font-size:13px;font-weight:700}
.mega-index-card{padding:12px;margin:10px 0;border:1px solid #6a9586;border-radius:16px;background:#263c3b}
.mega-badge{display:inline-block;padding:3px 10px;border-radius:999px;background:#96debf;color:#112b23;font-weight:800;font-size:13px;margin-right:8px}
.mega-badge.warn{background:#e7b17a;color:#28190b}
.mini-table{width:100%;border-collapse:collapse;margin:8px 0;font-size:13px}
.mini-table th,.mini-table td{border:1px solid #4c6a5f;padding:6px 8px;text-align:left}
.mini-table th{background:#1b2d30}
.refinement-table,.party-readable-table{table-layout:fixed;font-variant-numeric:tabular-nums}
.refinement-table caption,.party-readable-table caption{text-align:left;font-weight:700;padding:4px 0}
.refinement-table :is(th,td),.party-readable-table :is(th,td){padding:6px 5px;overflow-wrap:anywhere;vertical-align:top}
.refinement-table th:first-child{width:30%}
.refinement-table meter,.party-readable-table meter{display:block;width:100%;height:0.65rem;margin:3px 0 0}
.refinement-table [data-unknown],.party-readable-table [data-unknown]{color:#e7d2af}
.party-readable-table th:first-child{width:35%}
.party-readable-table details{margin:0;border:0;padding:0;background:none}
.party-result-head,.party-choice-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px}
.party-result-head h2,.party-result-head h3{margin:0}
.party-choice-actions button,.party-result-head button,.party-candidate-dialog button{min-height:44px}
.party-candidate-dialog{max-width:min(760px,calc(100% - 20px));width:100%;max-height:90dvh;overflow:auto;color:inherit;background:#19292b;border:1px solid #699e8b;border-radius:14px;box-sizing:border-box}
.party-candidate-dialog::backdrop{background:#10191be0}
.party-candidate-dialog .party-readable-table th:first-child{width:28%}
.party-candidate-dialog .compare-controls{margin-top:12px}
.party-candidate-dialog .compare-controls select{width:100%}
.party-candidate-dialog td small{display:block}
.party-choice-roster{font-size:.9rem;line-height:1.45;margin:5px 0 8px}
#partyCurrentTable[hidden],.party-result-head button[hidden]{display:none}
.diff-gain{box-shadow:inset 0 0 0 2px #96debf}
.diff-loss{box-shadow:inset 0 0 0 2px #f29bc5}
.diff-tag{display:inline-block;font-size:12px;font-weight:700;padding:1px 6px;border-radius:6px;margin-top:4px;background:rgba(0,0,0,.35)}
.mega-moves-editor{margin-top:10px;border:1px solid #4c6a5f;border-radius:12px;padding:8px 10px;background:#1d3031}
.mega-moves-editor summary{cursor:pointer;font-weight:700;color:#96debf}
.mega-form-move-box{margin-top:10px;padding:10px;border:1px solid #4c6a5f;border-radius:10px;background:#243938}
.mega-form-move-box h4{margin:0 0 8px;font-size:14px}
.move-source-badge{display:inline-block;font-size:11px;font-weight:700;padding:1px 6px;border-radius:6px;margin-left:4px;background:#355650;color:#c9eee0}
.move-source-badge.shared{background:#2d5d4e;color:#96debf}
.move-source-badge.override{background:#5d4d2d;color:#f5d58c}
#manualSwapMovesWrap{margin:8px 0;padding:10px;border:1px solid #4c6a5f;border-radius:12px;background:#1d3031}
.mega-diag-list{margin:8px 0;padding:8px 12px 8px 26px;border-radius:10px;background:rgba(231,177,122,.12);border-left:3px solid #e7b17a;font-size:13px;color:#f3dfc6}
.calc-dock{position:fixed;right:16px;bottom:108px;z-index:45;width:min(340px,calc(100vw - 24px));padding:12px 14px;border:1px solid #82bca8;border-radius:16px;background:rgba(19,36,40,.96);box-shadow:0 8px 24px rgba(0,0,0,.55);backdrop-filter:blur(6px)}
.calc-dock.done.inline-result{position:static;margin:16px auto 124px;width:min(340px,calc(100vw - 24px))}
.calc-dock.done{border-color:#96debf}.calc-dock.error{border-color:#e28da3;background:rgba(56,28,36,.96)}
.calc-dock-head{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-bottom:6px}
.calc-dock-title{display:flex;align-items:center;gap:8px;font-weight:700;font-size:14px;min-width:0}
.calc-dock-spin{width:14px;height:14px;border:2px solid rgba(150,222,191,.3);border-top-color:#96debf;border-radius:50%;flex:none;animation:calcSpin .8s linear infinite}
.calc-dock.done .calc-dock-spin,.calc-dock.error .calc-dock-spin{display:none}
@keyframes calcSpin{to{transform:rotate(360deg)}}
.calc-dock-meta{font-size:12px;color:#b8d7cc;font-variant-numeric:tabular-nums;margin:4px 0 6px}
.calc-dock-msg{font-size:13px;color:#e2f1e9;line-height:1.45;overflow-wrap:anywhere}
.calc-dock-bar{height:7px;border-radius:999px;background:#102024;overflow:hidden;margin:6px 0}
.calc-dock-fill{height:100%;width:0%;background:linear-gradient(90deg,#5db494,#96debf);transition:width .35s ease}
.calc-dock-bar.indeterminate .calc-dock-fill{width:38%;animation:calcIndet 1.2s ease-in-out infinite}
@keyframes calcIndet{0%{transform:translateX(-110%)}100%{transform:translateX(280%)}}
.calc-dock-actions{display:flex;gap:6px;flex:none}
.calc-dock-actions button{min-height:32px;padding:4px 10px;font-size:12px;border-radius:10px}
@media(max-width:760px){.calc-dock{left:8px;right:8px;width:auto;bottom:108px}}
@media(max-width:550px){main{padding:12px 10px 124px}section{padding:12px}.mon{padding:8px}.fields{grid-template-columns:1fr}}
.actions{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.secondary{background:#233d38;border-color:#67887d}.note{font-size:13px;color:#b6cac4}[hidden]{display:none!important}
/*SHARED_META_EDITOR_CSS*/

#tournamentRegistry .tour-roles{overflow-wrap:anywhere}
#tournamentRegistry .tour-roles summary{cursor:pointer;padding:9px 0;color:inherit;font-weight:600}
#tournamentRegistry .tour-roles details{border-top:1px solid #819ba966;margin-top:6px;min-width:0}
#tournamentRegistry .tour-roles label{display:grid;grid-template-columns:minmax(0,1fr);margin:7px 0}
#tournamentRegistry .tour-roles :is(button,textarea,select){max-width:100%;width:100%;min-width:0;white-space:normal;margin:4px 0;box-sizing:border-box}
#tournamentRegistry .role-reason{margin:8px 0;padding:10px;border:1px solid #92beb6;border-radius:10px}
#tournamentRegistry .role-reason>strong{display:block;margin-bottom:4px}
#tournamentRegistry .tour-roles .role-run{background:#13685d;color:white}
#tournamentRegistry .tour-workflow-step{padding:12px;margin:14px 0;border:1px solid #657487;border-radius:9px;min-width:0}
#tournamentRegistry .tour-workflow-step input:not([type=checkbox]):not([type=radio]),#tournamentRegistry .tour-workflow-step select{max-width:100%}
#tournamentRegistry .tour-workflow-step select{overflow:hidden;text-overflow:ellipsis}
#tournamentRegistry .event-table{width:100%;table-layout:fixed;border-collapse:collapse}
#tournamentRegistry .event-table th,#tournamentRegistry .event-table td{padding:6px;border-bottom:1px solid #657487;text-align:left;overflow-wrap:anywhere}
#tournamentRegistry .tour-controls{display:flex;flex-wrap:wrap;align-items:end;gap:8px;margin:8px 0}
#tournamentRegistry .tour-controls>*{min-width:0;max-width:100%}
#tournamentRegistry .tour-controls label>select{display:block;width:100%}
body:has(#selection:not([hidden]) #tourEventAnalysis[data-workflow-active])>footer{position:static}
.tour-priority-card{border:1px solid #638276;border-radius:10px;padding:10px;margin:8px 0}
.tour-priority-heading{display:flex;gap:9px;align-items:flex-start;overflow-wrap:anywhere}
.tour-priority-heading h5{margin:0;font-size:1rem}
.tour-priority-number{flex:none;display:grid;place-items:center;width:1.65em;height:1.65em;border-radius:50%;background:#54d6ad;color:#102324}
.tour-priority-card p{margin:8px 0}

#tournamentRegistry button,#tournamentRegistry select,#tournamentRegistry summary{min-height:44px;touch-action:manipulation}
#tournamentRegistry button[aria-pressed=true]{outline:2px solid currentColor;outline-offset:1px;font-weight:bold}
#tournamentRegistry .tour-slots,#tournamentRegistry .tour-buttons{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:8px 0}
#tournamentRegistry .tour-slots details,#tournamentRegistry #tourRecords,#tournamentRegistry #tourEditor{border:1px solid #657487;padding:8px;border-radius:6px;min-width:0}
#tournamentRegistry summary,#tournamentRegistry button,#tournamentRegistry p,#tournamentRegistry label{overflow-wrap:anywhere}
#tournamentRegistry .tour-slots input,#tournamentRegistry .tour-slots select,#tournamentRegistry #tourName{width:100%;max-width:100%;box-sizing:border-box}
#tournamentRegistry .tour-slots label{display:block;margin:4px 0}
#tournamentRegistry .tour-slots details[open]{grid-column:1/-1}
#tournamentRegistry .tour-error{border-left:4px solid #de4949;padding-left:8px}
#tournamentRegistry .tour-error:empty{display:none}
#tournamentRegistry #tourCsvExample{white-space:pre-wrap;overflow-wrap:anywhere}
#tournamentRegistry [hidden]{display:none!important}

.tour-match-review{box-sizing:border-box;position:fixed;inset:0;width:min(100%,580px);height:100%;height:100dvh;max-height:none;max-width:100%;margin:auto;border:0;border-radius:0;padding:0 12px 12px;background:#f1f4fc;color:#18274b;overflow:auto;overflow-wrap:anywhere;color-scheme:light}
.tour-match-review::backdrop{background:#111b36b8}
.tour-match-review p,.tour-match-review h3,.tour-match-review h4,.tour-match-review label{color:inherit}
.tour-match-review .trv-meta{font-size:.86rem;color:#e4ebff}
.tour-match-review .trv-header-nav{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}
.tour-match-review .trv-header-nav>button{margin:0}
.tour-match-review .trv-header h3{font-size:1.25rem;font-weight:750;margin:8px 0}
.tour-match-review .trv-own{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
.tour-match-review .trv-own>span{min-width:0;padding:4px;background:#eff2ff;border-radius:8px;font-size:.85rem;text-align:center}
.tour-match-review .think-types{justify-content:center;margin-block:3px}
@media(min-width:380px){.tour-match-review .trv-own{grid-template-columns:repeat(6,minmax(0,1fr))}}
.tour-match-review *{box-sizing:border-box}
.tour-match-review .trv-header{background:linear-gradient(128deg,#202984,#3156ec 70%,#6646f4);padding:12px;margin:0 -12px 12px;color:#fff;border-radius:16px 16px 0 0}
.tour-match-review h3,.tour-match-review h4,.tour-match-review p{margin:4px 0 8px}
.tour-match-review .trv-card{background:white;border:1px solid #dce4f4;border-radius:14px;padding:10px;margin:8px 0}
.tour-match-review button,.tour-match-review select,.tour-match-review input:not([type=checkbox]){min-height:44px;max-width:100%}
.tour-match-review button{color:#283d99;background:#eff2ff;border:1px solid #aebbf1;white-space:normal}
.tour-match-review label{display:block;margin:4px 0}
.tour-match-review .trv-match{width:100%;text-align:left;margin:6px 0;padding:8px;color:#18274b;background:#fff;border:2px solid #e0e6f2;border-radius:10px}
.tour-match-review .trv-match[aria-pressed=true]{border-color:#3f51ec;background:#ecf0ff}
.tour-match-review .trv-three{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;text-align:center;margin-top:5px}
.tour-match-review .trv-three span:first-child{border-right:1px dashed #99a7cb}
.tour-match-review .trv-three small,.tour-match-review .trv-three strong{display:block}
.tour-match-review .trv-result{display:inline-block;margin-inline-start:6px;padding:1px 6px;border-radius:8px;background:#edf0f6}
.tour-match-review .trv-result.win{background:#d6f6ee;color:#006956}
.tour-match-review .trv-result.loss{background:#fce5ec;color:#9b163c}
.tour-match-review .trv-score{font-size:2em}
.tour-match-review .trv-hypothesis{background:#fff7e6;color:#68451c;border-radius:12px;padding:9px;margin:8px 0}
.tour-match-review .trv-footer{background:#f1f4fc;padding:8px 0 max(8px,env(safe-area-inset-bottom));z-index:1}
.tour-match-review .trv-footer>button{width:100%}
#tournamentRegistry .tour-match-review .role-reason{background:#f0f8f7;color:#142e3d}
.tour-match-review #tourReviewCompareRoles{background:#e7f7f3;color:#075a50;min-height:44px;padding:10px;border-radius:8px}
.tour-match-review .tour-roles textarea{min-height:80px}
.tour-match-review .tour-roles .role-run{color:white;background:#13685d}
.tour-match-review .trv-question{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:6px}
.tour-match-review input,.tour-match-review select,.tour-match-review textarea{background:white;color:#18274b}
.tour-record-review-entry>button{min-height:44px}

.party-estimate,.field-team{display:block;grid-column:1/-1;min-width:0;padding:12px;margin:8px 0;background:#183e34;color:#f2f5e9;border:1px solid #78aa90;border-radius:10px}
.party-estimate p,.field-team p{margin:.4em 0;color:inherit;font-size:14px}
.party-estimate[hidden]{display:none}
#fieldSection{overflow-wrap:anywhere}
#fieldSection summary{padding:11px 2px;cursor:pointer;line-height:1.6}
#fieldSection button{max-width:100%;white-space:normal;min-height:44px}
#partyFieldResult{scroll-margin-top:80px}
#partyFieldResult select{max-width:100%;min-width:0}
#fieldSection,#partyBuildSource{scroll-margin-top:80px}
#fieldSource{justify-content:space-between;margin-bottom:6px}
#fieldWatch{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:6px}
#fieldWatch label{display:flex;align-items:center;gap:8px;padding:8px;border:1px solid #577974;border-radius:8px}
#fieldWatch label:has(:checked){border-color:#9fe2c0;background:#274f43}
#fieldWatch input{width:auto;flex:none;margin:0}
#fieldSection .field-choice{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr));gap:10px}
#fieldSection .field-choice .field-team{grid-column:auto}
#fieldSection .field-alert{border-left:3px solid #ecbf71;background:#403831;padding:10px 12px;margin:10px 0;color:#ffe4a8}
#fieldSection .field-summary{padding:10px 0;font-weight:700}
#fieldSection .field-line{padding:8px 0;border-bottom:1px solid #577974}
#fieldSection .field-line strong{display:block;font-variant-numeric:tabular-nums}
#fieldSection .field-line p{margin:2px 0}
#fieldSection .field-line .field-negative{color:#ffd0ac}
/*PARTY_WORKSPACE_CSS*/
@media(min-width:1000px){
 main:has(#partyPages:not([hidden])>div:not([hidden])>div.party-comparison){
  max-width:min(1080px, calc(100% - 48px));
 }
}
#workspace #partyCalculation{background:#dbd9c8;border-color:#b3b7a0;color:#303c30}
#partyCalculation #status{background:#c9cebb}
#partyCalculation #status[data-tone=idle]{background:#ebe8da}
#partyCalculation #status[data-tone=warning]{background:#eadfc5;color:#574421}
#partyCalculation #status[data-tone=error]{background:#ead8d3;color:#693c37}
#partyCalculation #result>p{color:inherit}
#workspace #winningLines{background:#dbd9c8;color:#303c30;padding:10px;border-radius:12px;margin:10px 0;scroll-margin:12px}
#workspace #winningLines :is(h3,h4,summary,strong,p,small){color:inherit;overflow-wrap:anywhere;margin:5px 0}
#workspace #winningLines p,#workspace #winningLines summary{font-size:13px;line-height:1.55}
#workspace #winningLines .line-grid,#workspace #winningLines .line-tabs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}
#workspace #winningLines .line-tabs{grid-template-columns:repeat(2,minmax(0,1fr))}
#workspace #winningLines button{transition:none;touch-action:manipulation;-webkit-tap-highlight-color:transparent;margin:0;min-height:44px;width:100%;border:1px solid #a7b095;color:#303c30;background:#c9cebb;border-radius:7px;font-size:13px;padding:5px}
#workspace #winningLines button:disabled{opacity:.65}
#workspace #winningLines button[aria-pressed=true],#workspace #winningLines>button:not(:disabled):last-of-type{background:#3e5140;color:#fff}
#workspace #winningLines>button{margin-top:6px}
#workspace #winningLines .line-card,#workspace #winningLines .line-grid button{min-width:0;background:#ebe8da;display:flex;flex-direction:column;align-items:center;text-align:center;gap:2px;padding:5px 2px;border-radius:7px;line-height:1.35}
#workspace #winningLines .line-grid button[aria-pressed=true]{background:#3e5140;color:white}
#workspace #winningLines .line-grid :is(strong,small){font-size:12px;max-width:100%;margin:1px 0}
#workspace #winningLines img{max-width:100%;object-fit:contain;filter:saturate(.8) contrast(.91) sepia(.12)}
#workspace #winningLines .line-down img{filter:saturate(.45) contrast(.91) sepia(.12) brightness(.65);opacity:.65}
#workspace #winningLines .line-down b{font-size:12px;background:#566052;color:white;padding:2px 4px;border-radius:4px}
#workspace #winningLines progress{width:96%;height:8px;accent-color:#3e5140;display:block}
#workspace #winningLines progress:last-child{accent-color:#67546f}
#workspace #winningLines details{background:#ebe8da;color:#303c30;padding:6px 9px;margin:5px 0;border-radius:8px}
#workspace #winningLines details summary{cursor:pointer}
@media(min-width:720px){#workspace #winningLines .line-grid button{padding:8px}#workspace #winningLines .line-grid:has(button){grid-template-columns:repeat(6,minmax(0,1fr))}#workspace #winningLines .line-tabs{grid-template-columns:repeat(auto-fit,minmax(110px,1fr))}}
#aiSpectator{scroll-margin-top:12px;margin:8px 0}#aiSpectator .ai-spectator-board{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
#aiSpectator .ai-spectator-side{min-width:0;margin:0;padding:8px;border-radius:9px;background:#293f40;border:1px solid #597771}
#aiSpectator .ai-spectator-side h4,#aiSpectator .ai-spectator-side p{margin:3px 0;font-size:13px;overflow-wrap:anywhere}
#aiSpectator .ai-spectator-pokemon{padding:5px 3px;border:1px solid transparent;border-radius:6px;margin:2px 0;min-width:0}
#aiSpectator .ai-spectator-pokemon[data-active]{border-color:#a1e6c7}
#aiSpectator .ai-spectator-pokemon strong{display:block;font-size:12px;overflow-wrap:anywhere}
#aiSpectator progress{display:block;width:100%;height:8px;accent-color:#91baaa}
#aiSpectator .ai-spectator-controls select{width:auto;min-width:76px;min-height:44px}
#aiSpectator .ai-spectator-seek{width:100%;padding:0;accent-color:#91baaa}
#aiSpectator .ai-spectator-events{padding-left:17px;margin:4px 0;font-size:12px;overflow-wrap:anywhere}
#aiSpectator .ai-spectator-events li{padding:2px 0}
 .tour-consultation{min-width:0;margin-block:12px}
 .tour-consult-controls,.tour-consultation fieldset{min-width:0}
 .tour-consult-controls{padding:0;border:0}
 .tour-consultation :is(textarea,select){max-width:100%;width:100%;box-sizing:border-box}
 .tour-consultation textarea{overflow-wrap:anywhere;resize:vertical}
 .tour-consultation fieldset>label{display:flex;gap:8px;align-items:center;min-height:44px}
 .tour-consultation .tour-consult-controls>label{display:block}
 .tour-consultation .tour-controls{display:flex;flex-wrap:wrap;gap:6px;margin-block:6px}
 .tour-consultation button{min-height:44px;white-space:normal;overflow-wrap:anywhere}
 .tour-consultation .tour-consult-raw{white-space:pre-wrap;overflow-wrap:anywhere;max-height:45vh;overflow:auto}
 #partyVideoOpen{display:block;min-height:44px;margin:0 0 8px;padding-inline:16px}
 #partyVideoPicker{max-width:min(440px,calc(100% - 24px));max-height:85dvh;box-sizing:border-box}
 #partyVideoMatches{display:grid;gap:6px;max-height:48vh;overflow:auto}
 #partyVideoMatches button{min-height:44px;width:100%;white-space:normal;text-align:left;overflow-wrap:anywhere}
#workspace .opp-plans{background:#f4f1e4;color:#23392f;border-radius:15px;padding:10px;margin:12px 0;overflow-wrap:anywhere;scroll-margin:8px}
#workspace .opp-plans :is(h3,h4,p,summary,strong,b,label,small){color:inherit;line-height:1.45;margin:4px 0}
#workspace .opp-plans :is(p,small,label){font-size:12px}
#workspace .opp-plans :is(button,select){background:#fffdf6;color:#23392f;border:1px solid #bcc8ba;font-size:13px;width:100%;min-width:0;min-height:44px;line-height:1.4;padding:6px 4px;margin:2px 0;white-space:normal;overflow-wrap:anywhere;box-shadow:none;touch-action:manipulation}
#workspace .opp-plans button:disabled{opacity:.6}
#workspace .opp-plans details{background:transparent;color:inherit;border:0;border-top:1px solid #b4c4b5;padding:7px 0;margin:6px 0}
#workspace .opp-plans summary{font-size:14px;padding:6px 0}
#workspace .opp-plans .opp-sort,#workspace .opp-plans .opp-trio{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;margin:7px 0}
#workspace .opp-plans button[aria-pressed=true],#workspace .opp-plans .opp-trio~button:not(:disabled){background:#215746;color:#fff}
#workspace .opp-plans .opp-rank{display:grid;align-items:center;grid-template-columns:14px repeat(3,minmax(0,1fr)) 48px;border-radius:11px}
#workspace .opp-plans .opp-mon,#workspace .opp-plans .opp-value{display:flex;flex-direction:column;align-items:center;text-align:center;font-size:11px;font-weight:600;min-width:0;align-self:start}
#workspace .opp-plans .opp-value{align-self:center;font-size:13px;font-variant-numeric:tabular-nums;color:#225f4d}
#workspace .opp-plans .opp-mon img{object-fit:contain;max-width:100%}
#workspace .opp-plans .opp-rank>.opp-mon:first-of-type{color:#754109}
#workspace .opp-plans .opp-watch{background:#fbe3bf;color:#67340a;border-radius:10px;margin:7px 0;padding:6px 8px;font-size:13px}
#workspace .opp-plans .opp-watch button{border:0;color:inherit;background:#fff4df}
#workspace .opp-plans .opp-fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
#workspace .opp-plans .opp-fork{background:#fffdf6;border-radius:9px;margin:5px 0;padding:7px 9px;font-size:13px}
</style></head><body><main><nav><a href="/app">← 個体値厳選</a><a href="/flashcards">フラッシュカード</a><!--TEAM_BATTLE_NAV--></nav>
<div class="party-page-heading"><h1>パーティ構築</h1></div>
<section id="auth"><h2>アプリに接続</h2><p>ログイン済みのブラウザでは自動接続します。</p><div class="tools"><input id="key" type="password" autocomplete="off" placeholder="接続キー"><button id="login">接続する</button></div></section>
<div id="workspace" hidden>
<button id="partyVideoOpen" type="button" aria-haspopup="dialog" aria-controls="partyVideoPicker">録画を分析</button>
<div id="partyBanner">
 <strong id="partyCaption"></strong><div id="partySavedState" class="party-work-small">未保存</div>
 <button id="partyLibraryOpen" type="button" aria-controls="partyLibrary" aria-haspopup="dialog" hidden>切り替え・保存</button>
 <label id="partyEnvironment">対戦環境<select id="partyCup" aria-label="対戦環境"></select></label>
</div>
<dialog id="partyGestures" aria-labelledby="gestureTitle"><div class="party-work-row"><h2 id="gestureTitle">操作方法</h2><button type="button" id="gestureClose" aria-label="閉じる">×</button></div>
<details><summary>ポケモンの固定</summary>カードを長押しすると、そのポケモンを固定します。同じカードを再び長押しすると、その1体以外の入力済みの枠を固定します。もう一度長押しすると元の固定状態に戻ります。種族・個体・技の個別指定はカードを開いて設定します。</details>
<details><summary>枠のリセット</summary>右から左へスワイプするとその枠を空にします。左から右へスワイプすると、確認後に全枠を空にします。保存済みの内容は変わりません。</details>
</dialog>
<div id="partyPages" hidden></div>

<dialog id="partyLibrary" aria-labelledby="partyLibraryTitle">
<div class="party-library-heading"><h2 id="partyLibraryTitle">パーティを保存・切り替え</h2><button id="partyLibraryClose" type="button" autofocus>閉じる</button></div>
<p>自分6体と相手6体、技・個体値、詳細戦略の相手と条件をパーティごとに保存できます。保存済みは最大32件です。</p>
<label for="partyName">パーティ名</label><input id="partyName" value="新しいパーティ" maxlength="60">
<p id="partyState" role="status">新規パーティ（未保存）</p>
<label><input type="checkbox" id="partyProtection" checked> 保存したパーティの保有個体を保護</label>
<p class="note">保存済み保護対象のポケモンは、自動厳選後の整理候補から安全側に除外します。個別の博士送り操作は行いません。</p>
<details id="partyOwnedBindingPanel"><summary>実際の保有個体を紐付ける</summary>
 <p class="note">同じ個体値でも別個体があります。実際に使う個体を選んでから保存してください。</p>
 <button type="button" id="partyOwnedBindingLoad">手持ちから選ぶ・再確認</button>
 <div id="partyOwnedBindingSlots"></div><p role="status" id="partyOwnedBindingMessage"></p>
</details>
<div class="tools"><button id="save">保存・上書き</button><button id="saveAs">別パーティとして保存</button></div>
<p id="partyBattleHandoff" hidden><a id="partyBattleLink">保存済みのこの6体で対戦へ</a><span id="partyBattleSaveHint" hidden>対戦へ進むには、変更した編成を先に保存してください。</span></p>
<label for="saved">保存済みのパーティ</label><select id="saved"><option value="">読み込むパーティを選ぶ</option></select>
<button id="load">選んだパーティを読み込む</button>
<p id="partyLibraryMessage" role="status"></p>
</dialog>
<div class="tabs"><button data-tab="compose" aria-pressed="true">構築</button><button data-tab="weakness">分析</button><button data-tab="selection">相手・選出</button><button data-tab="settings" aria-label="共通設定">共通設定</button></div>
<div id="compose"><section id="partyBuilder" class="party-work-panel">
<div class="party-work-row"><strong>自分のパーティ</strong><button type="button" class="party-text" id="gestureOpen">操作方法</button><small id="partyCount"></small></div>
<div class="grid" id="members"></div>
<div id="lockSummary" class="party-work-small"></div><div id="partyTip" role="status"></div>
<label><input type="checkbox" id="ownedOnly" checked> 現在持っている個体だけで構築</label>
<div class="party-work-small" id="partySourceHelp"></div>
<div id="primaryAnalyze"></div>
<div class="party-work-small" id="partyActionHelp">現在の構築と改善案を比較</div>
<div id="partyQualityApplied" aria-live="polite"></div><div id="ownedBuildResult" aria-live="polite"></div></section>
<div class="party-work-row party-links"><button id="partyHome">構築</button><button id="partyTournament">大会分析</button><button id="partyTraining">対戦練習</button></div>
<section class="party-work-panel"><div class="tools">
<button type="button" id="openStock">手持ち・育成候補</button>
<button type="button" id="fieldJump" class="secondary">後続対策・補完比較へ</button>
<button id="partyCurrentTable" type="button" hidden>採用中の6体の相性表</button></div>
<details><summary>編成ルール・IVの扱い</summary><p>見せ合い6体から対戦する3体を選びます。IV省略時はPvPoke標準値を使用。CP1500/Lv50・同一図鑑番号は1枠。6体登録と3体選出のメガ上限は大会ルールに従います。</p></details></section>
<section id="fieldSection" tabindex="-1"><h2>後続対策と6体の補完</h2>
<p>通常スーパーリーグ用の試算です。空き枠があれば補完し、6体そろっていればそのまま選出を比較します。相手の後続2体に対策役を1体ずつ当て、共通の弱点を先発で補う形をACCと呼びます。</p>
<div id="fieldSource" class="tools"><span id="fieldSourceNote"></span><button type="button" id="fieldSettings" class="secondary">候補を設定</button></div>
<p>枠ごとの種族・保有個体値の候補欄があっても、この試算では入力済みの枠の個体と技を固定します。</p>
<details id="fieldWatchBox"><summary>警戒する後続2体を指定（任意）</summary>
<p>「相手・選出」に6体を入力し、警戒する相手の枠を2つ選択してください。後続を仮定してACCを作り、先発に出る場合や選ばれない場合も検証します。空欄なら自動で予想します。</p>
<div id="fieldWatch" class="tools"></div><button id="fieldEnemy" type="button" class="secondary">相手の6体を編集</button></details>
<div class="tools"><button type="button" id="fieldRun">補完と選出を比較（ACC含む）</button>
<button type="button" class="secondary" id="fieldRemember">比較用に現在の6体を控える</button></div>
<p id="fieldRememberNote"></p><div id="partyScenarios"></div>
<button id="futureRun" type="button">保存した3環境で同じ6体を比較</button>
<div id="partyFieldResult" aria-live="polite" hidden></div></section>
<section><h2>候補個体・空き枠</h2>
<label for="partyBuildSource">空き枠の候補<select id="partyBuildSource"><option value="confirmed_inventory" selected>現在持っている個体（台帳で確認済み）</option><option value="theory">理想の候補（未所持を含む仮案）</option></select></label>
<p>保有モードは通常GLで、実測CP・技を確認できる手持ちだけを使います。入力済み枠はそのまま残します。理想モードは候補表・メタを使用し、手持ちとは見なしません。</p>
<details><summary>候補個体の設定</summary>
<label><input type="checkbox" id="qualityUseSelectionHistory">最新厳選履歴から同じ姿のIV仮案も比較（保有未確認）</label>
<label><input type="checkbox" id="qualityMoveVariants">技構成も最適化する（取得可否は要確認）</label><p>強化・進化はリーグ上限内だけを仮案として評価します。確定済みの手持ちとは分けて表示し、勝手に育成・保存しません。</p></details>
<p>固定枠を残して最大48候補から探索します。「手持ち一覧から候補を読み込む」は従来の手動候補表への追加です。</p>
<div class="tools"><button id="loadOwnedPool" type="button">手持ち一覧から候補を読み込む</button></div>
<textarea id="pool" placeholder="azumarill,BUBBLE,ICE_BEAM,PLAY_ROUGH,0,15,15"></textarea>
<details><summary>探索・評価オプション</summary><label><input id="strategyRefinement" type="checkbox" checked> 詳細戦略を構築と補完に反映</label>
<p>一次探索の上位最大3案を、共通の重要相手最大3条件で追加比較します。未評価がある場合は順位を維持します。外すと従来の高速な静的評価のみ。1体交換候補の順位は静的評価です。</p>
<details><summary>相手の技・個体値が不明なときの比較</summary>
<label><input id="opponentUncertainty" type="checkbox"> 上位案の技・IV感度を比較する（追加計算）</label>
<p>重要度上位2グループ・各最大2技構成を、入力IV・積最大・攻撃最大・防御最大で比較。同じ担当が条件変更にも対応できるかを調べます。標本内の頑健性であり勝率ではありません。通常の高速探索では追加計算しません。</p>
<label for="hypotheses">追加する相手の技構成（任意・最大8件）</label><textarea id="hypotheses" placeholder="名前から相手の別技構成を追加"></textarea>
<p>メタに含まれる相手の別技構成を追加できます。対象外の種・上限を超える技構成は計算せず、結果に範囲を表示します。1体交換候補の順位は静的評価のままです。</p></details></details>
<div class="tools"><button id="autoComplete">自動補完を最後まで実行</button><button id="recommend">1体だけ入れ替え候補を探す</button><button id="build">候補から6体を提案</button></div>
<p>自動補完は最大10回の1体交換を繰り返し探索し、最大3案と相性表を表示します。改善が止まっても全対面への完全対応は保証しません。候補欄が空ならメタから最大24種の仮候補を利用（所持・技・IVの確認が必要）。追加探索はシールド2-2の静的比較です。</p></section></div>
<div id="weakness" hidden>
<div id="partyOverview"></div>
<section><h2>自分の6体を分析・改善</h2><p>今の6体をみるか、変更してよい範囲を選びます。</p><div class="tools"><button id="compareIndividuals" type="button">6種族を維持して個体を比較</button><button id="compareReplacements" type="button">種族の入れ替えを探す</button></div></section>
<section><h2>概要</h2><div id="partyQualityResult" aria-live="polite" hidden></div>
<div id="analysisQualityAnchor"></div><div id="weakResult">分析後に表示します。</div><h3>相性表・入れ替え提案</h3><div id="swapAdvice"></div></section>
<details id="analysisAdvanced"><summary>専門的な分析・手動交換</summary><p><button type="button" data-tab="strategy">詳細戦略を比較</button></p>
<section id="megaImportanceSection"><h2>メガシンカの重要性指数（通常 / シャドウ / メガ比較）</h2><p>パーティ内のメガ候補について、通常・シャドウとの単体差（固有の勝ち筋）と、パーティ全体の補完率・深刻度への貢献を0〜100の指数で表します。</p><div class="tools"><button id="runMegaImportance" type="button">メガ重要性を比較する</button></div><div id="megaImportanceResult">「メガ重要性を比較する」を押すと比較結果を表示します。</div></section>
<section id="manualSwapSection"><h2>1体交換して相性比較（全シールド対応）</h2><p>入れ替えたい1枠、または「交換先から全枠を比較」を選び、同じポケモンの別形態（例：ヤミラミ ↔ メガヤミラミ）や任意のポケモンと交換したときの補完率・相性表をシールド別に比較します。</p><div class="fields"><label for="manualSwapSlot">入れ替える枠<select id="manualSwapSlot"></select></label><label for="manualSwapSearch">交換先のポケモン（IDまたは名前）<input id="manualSwapSearch" list="speciesList" placeholder="例：sableye_mega / ヤミラミ"></label></div><div id="manualSwapQuickForms" class="tools" style="margin:8px 0"></div><div id="manualSwapMovesWrap" hidden></div><div class="tools"><button id="runManualSwap" type="button">この1体交換を相性比較で調べる</button></div><div id="manualSwapResult"></div></section>
</details></div>
<div id="selection" hidden><div id="partyLineup"></div><section id="tour3v3Settings"><h4>動的3対3の相手条件</h4><details><summary>3対3の比較条件（任意）</summary>
<p>相手と選出に6体を入力すると指定順で比較します。空なら苦手対面と重要度からメタの別種族6体を選びます。通常スーパーリーグ専用です。</p>
<label>相手の先発と控えの枠順<input id="qualityOrder" value="1,2,3" maxlength="12" aria-describedby="qualityOrderError"><span id="qualityOrderError" class="party-field-error" aria-live="polite"></span></label>
<label>相手の傾向<select id="qualityTendency"><option value="save_shield">盾を残す</option><option value="hold">ゲージ温存</option><option value="stay">対面維持</option><option value="catch">交代受け</option><option value="sacrifice">犠牲</option><option value="farm">通常技を優先</option><option value="standard">標準</option></select></label>
<label><input type="checkbox" id="qualityObserved">入力した相手について実際に観測した傾向</label>
<label><input type="checkbox" id="qualityExtra">余った予算で追加の方針を比較</label></details></section><section id="tournamentRegistry" aria-labelledby="tournamentRegistryTitle">
 <h2 id="tournamentRegistryTitle">大会相手と試合を記録</h2>
 <div class="tour-controls">
  <label for="tourOpponent">登録済みの相手<select id="tourOpponent"><option value="">選択してください</option></select></label>
  <button type="button" id="tourLoad">登録済みの相手を読み込む</button>
  <button type="button" id="tourAdd">相手の6体をタップで登録</button>
 </div>
 <p id="tourNotice" role="status"></p>
 <nav class="tour-controls" aria-label="大会分析の機能">
  <a href="#tournamentExport" id="tourManualLink">APIなしで分析</a>
  <a href="#tournamentVertexReview" id="tourVertexLink" hidden>Vertexで分析</a>
  <a href="#tournamentAnalysisHistory" id="tourHistoryLink">分析履歴を開く</a>
 </nav>
 <div id="tourEditor" hidden>
  <h3 id="tourEditorTitle">相手の6体を登録</h3>
  <label for="tourName">相手識別名<input id="tourName" maxlength="40" autocomplete="off"></label>
  <p>ポケモン名は日本語・英語どちらでも入力できます。技が分からない場合は「不明」のまま保存できます。</p>
  <div id="tourSlots" class="tour-slots"></div>
  <div class="tour-controls"><button type="button" id="tourSaveRoster">6体を保存</button><button type="button" id="tourCancelRoster">閉じる</button></div>
  <p id="tourRosterError" class="tour-error" role="alert"></p>
 </div>
 <div id="tourRecords" hidden>
  <div class="tour-controls">
   <label for="tourRoster">登録パーティ<select id="tourRoster"></select></label>
   <button type="button" id="tourNewVersion">この相手の別編成を登録</button>
   <label for="tourSeries">試合を記録するセット<select id="tourSeries"></select></label>
  </div>
  <details><summary>登録した6体と技を見る</summary><ol id="tourRosterSummary"></ol></details>
  <p id="tourPastGames" role="status"></p>
  <div id="tourMatchEditor">
   <h3 id="tourGameTitle">第1試合</h3>
   <div class="tour-controls" id="tourRoles" role="group" aria-label="記録する枠">
    <button type="button" id="tourLead">先発</button><button type="button" id="tourBench">控え（順不同）</button>
    <button type="button" id="tourClearLead">先発を不明にする</button>
   </div>
   <div class="tour-buttons" id="tourPicks" role="group" aria-label="登録した6体から選択"></div>
   <p id="tourPicksStatus" aria-live="polite"></p>
   <fieldset><legend>自分の勝敗（任意）</legend><div class="tour-controls" id="tourOutcomes">
    <label><input type="radio" name="tourOutcome" value="win"> 勝ち</label>
    <label><input type="radio" name="tourOutcome" value="loss"> 負け</label>
    <label><input type="radio" name="tourOutcome" value="draw"> 引き分け</label>
    <label><input type="radio" name="tourOutcome" value="" id="tourOutcomeUnknown" checked> 不明</label>
   </div></fieldset>
   <button type="button" id="tourSaveGame">表示中の試合の選出と勝敗を保存</button>
   <p id="tourGameError" class="tour-error" role="alert"></p>
  </div>
  <p id="tourClosedSeries" hidden>このセットは終了しています。追加する場合は「新しいセット」を選択してください。</p>
  <details id="tourUnassigned" hidden><summary>セット・試合番号が不明な記録</summary><ul id="tourUnassignedRows"></ul></details>
  <button type="button" id="tourUseAnalysis">選んだ相手の編成と試合で分析を準備</button>
  <button type="button" id="tourPracticeRegistered" hidden>この登録6体で選出を練習</button>
  <button type="button" id="tourClearAnalysis" hidden>登録済みデータの利用を解除</button>
  <p id="tourAnalysisSource" role="status"></p>
 </div>
 <details id="tourCsv"><summary>一括入力：CSV（任意）</summary>
  <label for="tourCsvKind">登録する内容<select id="tourCsvKind"><option value="rosters">相手と6体</option><option value="games">選択中の相手の試合</option><option value="games-multi">複数相手の試合</option></select></label>
  <label for="tourCsvText">CSVを貼り付け</label>
  <p id="tourCsvHint"></p><pre id="tourCsvExample"></pre>
  <textarea id="tourCsvText" aria-describedby="tourCsvHint tourCsvError" maxlength="64000" autocomplete="off"></textarea>
  <div class="tour-controls"><button type="button" id="tourCopyExample">例をコピー</button>
  <button type="button" id="tourPreviewCsv">内容を確認</button><button type="button" id="tourSaveCsv" hidden>確認した内容を登録</button></div>
  <div id="tourCsvError" class="tour-error" role="alert"></div><p id="tourCsvStatus" role="status"></p>
 </details>
</section>
<section><h2>相手6体</h2><p>名前から選ぶと推奨技が入ります。技をタップして変更できます。</p><textarea id="enemy" placeholder="clodsire,POISON_STING,STONE_EDGE,EARTHQUAKE"></textarea><button id="select">相手6体への選出を比較</button> <button id="aiSpectatorOpen" type="button">AI対AIを観戦</button> <button type="button" id="winningOpen">双方の3体を選んで勝ち筋を比較</button> <div class="tools"><label for="practiceOpponentMode">選出練習の相手</label><select id="practiceOpponentMode"><option value="random">ランダム</option><option value="hard">自分が不利（苦手）</option><option value="even">拮抗</option><option value="easy">自分が有利</option><option value="manual">入力した相手6体</option></select><button id="practiceOpen" type="button">対戦なしで選出を練習</button></div><div id="practicePick" hidden></div><div id="practiceReview" aria-live="polite"></div><section id="winningLines" hidden></section><div id="aiSpectator" hidden></div>
<p>双方ともチーム全体のシールドは2枚。静的な近似であり、実際の3対3勝率ではありません。</p><div id="selectionResult"></div>
<!--SAVED_PRACTICE_NAV_START--><aside id="savedPracticeFromParty" class="note">
<p><a id="savedPracticePartyLink" href="/app/team-battle#saved-practice-positions">保存した対戦局面から練習</a><br>この選出比較とは別です。以前の練習で保存した自分の局面を開けます。</p>
</aside><!--SAVED_PRACTICE_NAV_END--></section>

<section id="tournamentExport"><details><summary>大会相手の分析データを出力（API不要）</summary>
<p>「構築」の自分6体と、この画面で指定した相手の公開登録6体を使います。不明は空欄のまま。「対戦なしで選出を練習」で同じ相手への3体を確定すると、計算結果も別枠で付けます。</p>
<div id="tourLegacyHistory"><label for="tournamentHistory">許諾済みの対戦履歴（任意・1行1試合・最大64試合）</label>
<p id="tournamentHistoryHelp">セット番号,試合番号,先発,控え,控え。分からない欄は「?」。控えの順番は無視します。例：1,1,ヌオー,マリルリ,?</p>
<textarea id="tournamentHistory" maxlength="12000" aria-describedby="tournamentHistoryHelp" autocomplete="off" ></textarea></div>
<label><input id="tournamentHistoryPermitted" type="checkbox"> 履歴は分析に使う許諾を得た記録だけを入力しました</label>
<p>大会前の準備・大会後の復習用です。名前・試合リンク・動画は不要ですが、出力には編成と観測内容が含まれます。元の記録は変更せず、ここから外部AIには送りません。</p>
<div class="tools"><button id="tournamentBuildExport" type="button">匿名の出力を作る</button></div>
<p id="tournamentExportStatus" role="status"></p>
<div id="tournamentOutput" hidden>
<label for="tournamentExportPreview">AIへの依頼文・JSON・CSV</label><textarea id="tournamentExportPreview" readonly rows="5"></textarea>
<div class="tools"><button id="tournamentCopy" type="button">依頼文・JSON・CSVをコピー</button><button id="tournamentSaveJSON" type="button">JSONを保存</button><button id="tournamentSaveCSV" type="button">CSVを保存</button></div>
</div></details><!--TOURNAMENT_SYNTHETIC_SMOKE--></section><!--TOURNAMENT_VERTEX_REVIEW--><section id="tournamentAnalysisHistory"><details><summary>相手分析の履歴（本人のみ）</summary>
<p>保存された結果と観測を読み返せます。表示操作ではVertexへの送信・再計算は行いません。</p>
<button type="button" id="tournamentHistoryLoad">履歴を表示</button>
<p role="status" id="tournamentHistoryStatus"></p><ul id="tournamentHistoryEntries"></ul>
<button type="button" id="tournamentHistoryPrev" hidden>前のページ</button>
<button type="button" id="tournamentHistoryNext" hidden>次のページ</button>
<pre id="tournamentHistoryDetail" style="white-space:pre-wrap;overflow-wrap:anywhere"></pre></details></section></div>
<div id="strategy" hidden><button type="button" id="strategyBack">分析に戻る</button>
<section><h2>詳細戦略の結果</h2><div id="strategyResult" aria-live="polite">対象と条件を指定して計算してください。未計算はunknownです。</div></section>
<section id="strategyConfig"><h2>比較する対面</h2><p>自分の6体は「構築」で指定。相手は名前から1体または6体を追加できます。通常技限定・受け後の仕事・シールド方針を一度に比較します。</p>
<label for="strategyEnemy">相手のポケモン</label><textarea id="strategyEnemy" placeholder="clodsire,POISON_STING,STONE_EDGE,EARTHQUAKE"></textarea>
<button id="copyEnemy">相手と選出の入力を使う</button><div class="fields">
<label>対象の自分（後追い分岐では引き先）<select id="strategySelf"></select></label>
<label>対象の相手（分岐では相手初手）<select id="strategyOpponent"></select></label></div>
<details open><summary>受けた後に果たす仕事</summary><p>自分シールド0枚・開始HP100%と75%・相手2枚。相手の最初のゲージ技が当たった後の行動だけを数えます。</p>
<label>計算前に固定する条件<select id="workKind"><option value="charged">指定ゲージ技を撃つ</option><option value="fast_damage">通常技で指定割合を削る</option><option value="force_shield">相手のシールドを使わせる</option></select></label>
<label>指定するゲージ技<select id="workMove"></select></label>
<label>通常技で削る相手最大HPの割合（%）<input id="workFraction" type="number" min="1" max="100" value="15"></label></details>
<details><summary>シールドとブラフの詳細</summary><p>標準・ブラフ有無の4条件・観測温存・手動を別々に比較。通常技限定以外は双方が通常の攻撃方針です。</p>
<label>相手の技構成<select id="publicMoves"><option value="1">公開チームシート（指定技が既知）</option><option value="0">非公開（公開習得技と観測履歴で判断）</option></select></label>
<div class="fields"><label>温存・手動時の自分ブラフ<select id="selfBait"><option value="1">選択的に使う</option><option value="0">使わない</option></select></label><label>温存・手動時の相手ブラフ<select id="opponentBait"><option value="1">選択的に使う</option><option value="0">使わない</option></select></label></div>
<p>観測温存：可能な技のダメージ上限がHPの危険閾値以上なら貼る。それ以外は初回を受け、2回目以降は温存枚数を超え、HPの半分以上の被害があり得る場合に貼ります。危険時は温存枚数より生存を優先。ダメージ上限は公開種族値からの保守的な上界で、実測確率は使いません。</p>
<div class="fields"><label>危険閾値（現在HPに対する比率）<input id="dangerRatio" type="number" min="0.5" max="1" step="0.05" value="0.95"></label><label>平常時に温存する枚数<input id="reserve" type="number" min="0" max="2" value="1"></label></div>
<label>自分の手動方針（受ける=0、貼る=1、相手ゲージ技の順）<input id="manualSelf" value="0,1,0,1"></label><label>相手の手動方針<input id="manualOpponent" value="0,1,0,1"></label><p>指定が尽きた後は受けます。攻撃技の正体を見る前に決める方針です。</p></details>
<details><summary>初手→交代→後追い（限定モデル）</summary>
<label><input id="includeBranch" type="checkbox"> 相手6体の合法な後追い候補を計算する</label>
<div class="fields"><label>自分の初手<select id="strategyLead"></select></label><label>残り1体<select id="strategyCloser"></select></label><label>初手の経過ターン（最短）<input id="leadTurns" type="number" min="0" max="12" value="2"></label><label>相手の後追い遅延ターン（最短）<input id="chaseDelay" type="number" min="0" max="12" value="2"></label></div>
<p>双方合計2枚から消費を引き継ぎます。交代に1ターンを使い、未処理の通常技がなくなる境界まで待つため、実際の遅延も結果に表示します。次の交代・引き直し・残り2体の実対戦はunknown。完全な3対3ではありません。</p></details>
<button id="runStrategy">詳細条件を比較する</button></section></div>
<div id="settings" hidden><section class="party-work-panel"><h2>画面の表示</h2>
<label><input type="checkbox" id="partyReviewNumbers"> 画面の要素番号を表示</label>
<button type="button" id="partyShowGuide">操作方法</button></section><section><h2>共通の分析条件</h2><div id="megaRuleSettings"><label for="partyRuleset">大会ルール（メガシンカ上限）<select id="partyRuleset"><option value="cp1500-lv50">通常スーパーリーグ（CP1500 / 3体選出メガ0体）</option><option value="great_mega">スーパーリーグ・メガエディション（CP1500 / 6体複数可・3体選出メガ1体）</option><option value="mega_edition">メガエディション標準（CP1500 / 6体複数可・3体選出メガ1体）</option><option value="custom">カスタム大会（3体選出メガ上限を明示指定）</option></select></label>
<div id="customMegaRulesWrap" class="fields" hidden><label for="customCupId">カップID（任意）<input id="customCupId" placeholder="例：special_double_mega"></label><label for="maxMegasInThree">3体選出メガ許可数（0〜3体）<select id="maxMegasInThree"><option value="0">0体（メガ禁止）</option><option value="1" selected>1体</option><option value="2">2体</option><option value="3">3体</option></select></label><label for="maxMegasInSix">6体登録メガ上限（1〜6体）<select id="maxMegasInSix"><option value="1">1体</option><option value="2">2体</option><option value="3">3体</option><option value="4">4体</option><option value="5">5体</option><option value="6" selected>6体</option></select></label></div></div>
<label for="meta">メタプリセット</label><select id="meta"></select>
<div class="tools" style="margin-top:8px"><button id="partyMetaEdit" type="button" class="secondary">選択中のメタの内容を編集</button></div>
<p id="partyMetaNotice" class="note" role="status" aria-live="polite"></p>
<div id="partyMetaEditor" class="meta-editor-shell" role="region" aria-label="メタのポケモンと技を編集" hidden></div>
<p>パーティの保存・切り替えは上部の「切り替え・保存」から操作できます。</p>
<h3>メタポケモン別の重要度</h3>
<p>選択したメタに登録されているポケモンを表示します。同じポケモンの技違いはまとめて扱い、値1が標準・0は評価対象外・大きいほど重視します。</p>
<label for="metaFilter">ポケモンを絞り込む（日本語・英語）</label><input id="metaFilter" type="search" placeholder="例：ドオー、Clodsire">
<p id="metaWeightStatus" role="status">メタのポケモン一覧を読み込みます。</p>
<div id="metaWeights" aria-label="メタポケモン別の重要度"></div>
<p id="metaWeightSaveStatus" role="status"></p>
<p>重要度はポケモンごとに自動保存し、別のメタや再読み込み後も引き継ぎます。パーティ保存時には現在の値も記録します。詳細戦略では重要度は使用しません。メタは最大500技構成に対応します。</p></section></div>
<section id="partyCalculation"><h2>計算状況と結果</h2><div id="status" role="status" aria-live="polite" data-tone="idle">接続を確認しています。</div><div id="result"></div></section>
</div></main><aside id="calcDock" class="calc-dock" role="status" aria-live="polite" hidden><div class="calc-dock-head"><div class="calc-dock-title"><span class="calc-dock-spin" aria-hidden="true"></span><span id="calcDockTitle">計算中</span></div><div class="calc-dock-actions"><button id="calcDockCancel" type="button" hidden>中止</button><button id="calcDockClose" type="button" hidden>閉じる</button></div></div><div id="calcDockBar" class="calc-dock-bar indeterminate"><div id="calcDockFill" class="calc-dock-fill"></div></div><div id="calcDockMeta" class="calc-dock-meta"></div><div id="calcDockMsg" class="calc-dock-msg"></div></aside><footer><div class="tools"><p class="guide-hint" style="display:block;width:100%;margin:0 0 6px">入力した6体の相性・動的対戦を確認。空き枠がある場合は候補を提案します。</p><button id="analyze" disabled>パーティを分析</button><button id="cancel" disabled>計算を中止</button></div></footer>
<datalist id="speciesList"></datalist><script>
'use strict';
const $=id=>document.getElementById(id);
let key='',catalog={},metaItems=[],partyMetaState=null,partyMetaWorking=false,partyMetaDraft=null,partyId=null,revision=0,activeJob=null,latest=null,inputRevision=0,lastReportRevision=-1,currentTab='compose';
const name=id=>partyDisplay(id);
let partyMoveNames={},rosterEditors={};
let metaWeightRows=[],metaWeightValues={},metaWeightCache=new Map(),metaWeightTicket=0,metaWeightReady=false;
let metaWeightDefaults={},pendingMetaWeights={},metaWeightSaving=null,metaWeightSaveTimer;
function node(tag,text,cls){const n=document.createElement(tag);if(text!=null)n.textContent=text;if(cls)n.className=cls;return n}
function status(text,tone='normal'){
 const line=$('status');
 line.dataset.tone=tone;
 line.textContent=text;
}
let calcDockState={running:false,startedAt:0,progress:null,serverEta:null,serverAt:0,canCancel:false,timer:null};
function fmtDur(sec){const s=Math.max(0,Math.round(sec));const m=Math.floor(s/60),r=s%60;return m>0?(m+'分'+String(r).padStart(2,'0')+'秒'):(r+'秒');}
function renderCalcDockMeta(){
 if(!calcDockState.running)return;
 const elapsed=(Date.now()-calcDockState.startedAt)/1000;
 const parts=[];
 if(calcDockState.progress!=null)parts.push(Math.round(calcDockState.progress)+'%');
 parts.push('経過 '+fmtDur(elapsed));
 let eta=null;
 if(calcDockState.serverEta!=null){
  const drift=(Date.now()-calcDockState.serverAt)/1000;
  eta=Math.max(1,Math.round(calcDockState.serverEta-drift));
 }
 if(eta!=null)parts.push('残り 約'+fmtDur(eta));
 $('calcDockMeta').textContent=parts.join(' ・ ');
}
function dockStart(title,msg,canCancel=false){
 if(calcDockState.timer&&typeof clearInterval==='function')clearInterval(calcDockState.timer);
 calcDockState={running:true,startedAt:Date.now(),progress:null,serverEta:null,serverAt:0,canCancel,timer:null};
 const d=$('calcDock');d.hidden=false;d.className='calc-dock';
 $('calcDockTitle').textContent=title||'計算中';
 $('calcDockMsg').textContent=msg||'処理を開始しています…';
 $('calcDockBar').className='calc-dock-bar indeterminate';$('calcDockFill').style.width='38%';
 $('calcDockCancel').hidden=!canCancel;$('calcDockCancel').disabled=false;$('calcDockClose').hidden=true;
 renderCalcDockMeta();
 if(typeof setInterval==='function')calcDockState.timer=setInterval(renderCalcDockMeta,1000);
}
function dockUpdate({progress=null,etaSeconds=null,message=null}={}){
 if(!calcDockState.running)return;
 if(typeof progress==='number'&&Number.isFinite(progress)){
  calcDockState.progress=Math.max(0,Math.min(100,progress));
  $('calcDockBar').className='calc-dock-bar';$('calcDockFill').style.width=calcDockState.progress+'%';
 }
 if(typeof etaSeconds==='number'&&Number.isFinite(etaSeconds)&&etaSeconds>0){
  calcDockState.serverEta=etaSeconds;calcDockState.serverAt=Date.now();
 }
 if(message!=null)$('calcDockMsg').textContent=message;
 renderCalcDockMeta();
}
function dockFinish(ok,title,msg){
 if(calcDockState.timer&&typeof clearInterval==='function'){clearInterval(calcDockState.timer);calcDockState.timer=null;}
 const elapsed=calcDockState.startedAt?((Date.now()-calcDockState.startedAt)/1000):0;
 calcDockState.running=false;
 const d=$('calcDock');d.hidden=false;d.className='calc-dock '+(ok?'done':'error');
 $('calcDockTitle').textContent=title||(ok?'計算完了':'計算を終了しました');
 $('calcDockMsg').textContent=msg||'';
 $('calcDockBar').className='calc-dock-bar';$('calcDockFill').style.width=ok?'100%':'0%';
 $('calcDockMeta').textContent=elapsed>=0.1?('所要時間 '+fmtDur(elapsed)):'';
 $('calcDockCancel').hidden=true;$('calcDockClose').hidden=false;
}
$('calcDockClose').onclick=()=>{$('calcDock').hidden=true;};
$('calcDockCancel').onclick=()=>{$('calcDockCancel').disabled=true;$('cancel').click();};
function tab(target,fromJob=false){
 if(fromJob&&partyViews.stack.length){partyViews.completedTab=target;return}
 currentTab=target;if(target==='compose'&&typeof refreshFieldInputs==='function')refreshFieldInputs();$('analyze').textContent=target==='strategy'?'詳細条件を比較':'パーティを分析';if(target==='strategy')strategyTargets();['compose','weakness','selection','strategy','settings'].forEach(id=>$(id).hidden=id!==target);document.querySelectorAll('[data-tab]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.tab===target)));partyShowTab(target)}
document.querySelectorAll('[data-tab]').forEach(x=>x.onclick=()=>tab(x.dataset.tab));
$('strategyBack').onclick=()=>tab('weakness');
async function api(path,body={},credential=key){
 const h={'Content-Type':'application/json'};if(credential)h.Authorization='Bearer '+credential;
 const r=await fetch('/app-api/'+path,{method:'POST',headers:h,body:JSON.stringify(body),credentials:'same-origin'});
 if(path==='tournament-analysis'){
  let data=null;
  try{data=await r.json();}catch{}
  const isObject=data!==null&&typeof data==='object'&&!Array.isArray(data);
  const status=r.status,detail='（HTTP '+status+'）';
  let message;
  if(status===401||status===403)message='大会分析の認証を確認できません。入力をコピーしてから、厳選アプリに入り直してください。'+detail;
  else if(status===429)message='短時間に操作が集中しました。CSVは残っています。1分ほど待ってから「内容を確認」を押してください。'+detail;
  else if(status===413)message='CSVが大きすぎます。少ない行に分けて取り込んでください。'+detail;
  else if(status>=500)message='大会分析サーバーに接続できません。入力は残っています。登録中だった場合は、再登録の前に登録済み一覧を確認してください。'+detail;
  else if(!r.ok)message=(isObject&&typeof data.error==='string'?data.error:'大会分析の入力を確認してください。'+detail);
  else if(!isObject||typeof data.error==='string')message='大会分析の応答形式が正しくありません。入力は残っています。登録中だった場合は、再登録の前に登録済み一覧を確認してください。'+detail;
  if(message)throw Object.assign(Error(message),{status,code:isObject&&typeof data.error==='string'&&/^[a-z_]{1,80}$/.test(data.error)?data.error:null});
  return data;
 }
 const data=await r.json().catch(()=>({error:'サーバー応答を読み取れません'}));if(!r.ok)throw Object.assign(Error(data.error||'HTTP '+r.status),{status:r.status});return data;
}
/*PARTY_INPUT*/
/*SHARED_META_EDITOR_JS*/
function populatePartyMetaSelect(items,selectedId){
 const sel=$('meta');sel.replaceChildren();
 for(const m of (items||[]).filter(x=>x.available!==false)){sel.append(new Option(m.name+' ('+m.rows+'件)',m.id));}
 if(selectedId&&items.some(x=>x.id===selectedId&&x.available!==false))sel.value=selectedId;
}
function syncPartyMetaControls(){
 const blocked=!!activeJob||partyMetaWorking||!!partyMetaDraft;
 if($('meta'))$('meta').disabled=blocked;
 if($('analyze')&&!$('workspace').hidden)$('analyze').disabled=blocked;
 if(partyMetaEditor)partyMetaEditor.syncControls();
}
const partyMetaEditor=createSharedMetaEditor({
 idPrefix:'partyMetaEditor',
 getRoot:()=>$('partyMetaEditor'),
 getOpenButton:()=>$('partyMetaEdit'),
 getCatalog:()=>catalog,
 getMoves:()=>partyMoveNames,
 getSelectedMeta:()=>metaItems.find(x=>x.id===$('meta').value)||null,
 getMetaState:()=>partyMetaState,
 isBlocked:()=>!!activeJob||partyMetaWorking,
 isWorking:()=>partyMetaWorking,
 setWorking:v=>{partyMetaWorking=v;syncPartyMetaControls();},
 apiCall:(path,body)=>api(path,body),
 onStateChange:d=>{partyMetaDraft=d;syncPartyMetaControls();},
 onNotice:(msg,err)=>{if($('partyMetaNotice')){$('partyMetaNotice').textContent=msg;$('partyMetaNotice').style.color=err?'#ffb6b6':'';}},
 onSaved:async(saved,preview)=>{
  partyMetaState=saved;metaItems=saved.items||[];
  populatePartyMetaSelect(metaItems,saved.saved_id);
  metaWeightCache.clear();
  await loadMetaWeightRows();
  inputRevision++;checkOpponentPatterns();
  if($('partyMetaNotice')){$('partyMetaNotice').textContent='保存しました。'+preview.rows+'構成をパーティ分析・重要度一覧へ反映しました。';$('partyMetaNotice').style.color='';}
  status('メタプリセットを保存しました（'+preview.rows+'構成）');
 },
});
if($('partyMetaEdit'))$('partyMetaEdit').onclick=()=>partyMetaEditor.open();
// An explicit clear of an own slot uses the same empty defaults as normal initialization.
function ownPartySlotHasInput(card){
 return [...card.querySelectorAll('[data-field]')].some(field=>
  !field.closest('[data-mega-wrap]')?.hidden&&
  (field.type==='checkbox'?field.checked:!!field.value.trim()));
}
function createOwnPartySlot(row,slot){
 const card=createMon(row),clear=node('button','この枠を空にする','secondary');
 clear.type='button';clear.style.gridColumn='1/-1';
 clear.setAttribute('aria-label','この枠を空にする（'+(slot+1)+'枠目）');
 attachTrainingEstimate(card);
 addQualityLocks(card,row.quality_lock,row.owned_ivs_text,slot);
 const refreshClear=()=>{clear.disabled=!ownPartySlotHasInput(card)};
 card.querySelector('.fields').prepend(clear);
 partyReference(clear,'25j');partyEditor(card,slot);
 card.addEventListener('input',refreshClear);
 card.addEventListener('change',refreshClear);
 refreshClear();
 clear.onclick=()=>{
  if($('members').children[slot]!==card||!ownPartySlotHasInput(card))return;
  partyClearCards(slot);
  $('members').children[slot].querySelector('summary').focus();
  status((slot+1)+'枠目を空にしました。保存済みのパーティは変更していません。');
 };
 return card;
}
function renderMon(rows=[]){clearQualityResult();$('partyFieldResult')?.replaceChildren();$('members').replaceChildren();for(let i=0;i<6;i++)$('members').append(createOwnPartySlot(rows[i]||{},i));if(typeof refreshFieldInputs==='function')refreshFieldInputs();partyResetView()}
function getMon(){return [...$('members').children].map((box,i)=>readPartyCard(box,i))}
function revealPartyFieldError(error){
 const field=error.partyField;if(!field)return;
 if(field.closest('#members')){
  if($('partyLibrary')?.open)$('partyLibrary').close();
  tab('compose');
 }else if(field.closest('#selection'))tab('selection');else if(field.closest('#compose'))tab('compose');
 for(let parent=field.parentElement;parent;parent=parent.parentElement)if(parent.tagName==='DETAILS')parent.open=true;
 field.focus();
 // Focusing a species field refreshes suggestions and clears earlier errors.
 setPartyFieldError(field,error.message);
}
function locks(){return [...$('members').children].flatMap((box,i)=>box.querySelector('[data-field=locked]').checked?[i]:[])}
function normalizeMetaId(value){
 const s=String(value||'').trim().toLowerCase();
 return s.endsWith('_shadow-shadow')?s.slice(0,-7):s;
}
function parseMetaWeightRows(csv){
 const unique=new Set(),rows=[];
 for(const line of String(csv||'').split(/\r?\n/)){
  if(!line.trim())continue;
  const id=normalizeMetaId(line.split(',')[0]);
  if(!id)continue;
  if(!catalog[id])throw Error('メタに未登録のポケモン: '+id);
  if(!unique.has(id)){unique.add(id);rows.push(id);}
 }
 if(!rows.length)throw Error('メタにポケモンが登録されていません');
 return rows;
}
function restoreMetaWeightValues(saved){
 metaWeightValues={...metaWeightDefaults};
 for(const [key,value] of Object.entries(saved||{})){
  const id=catalog[key]?key:(()=>{try{return resolvePartyName(key)}catch(_){return key}})();
  if(typeof value==='number'&&Number.isFinite(value)&&value>=0)metaWeightValues[id]=value;
 }
}
function renderMetaWeightRows(){
 const root=$('metaWeights');root.replaceChildren();
 if(!metaWeightReady){$('metaWeightStatus').textContent='メタのポケモン一覧を確認できません。設定を再読み込みしてください。';return;}
 const query=normalizePartyName($('metaFilter').value),filtered=metaWeightRows.filter(id=>!query||
  [id,catalog[id]?.name,catalog[id]?.name_ja,...(catalog[id]?.aliases||[])]
   .some(x=>x&&normalizePartyName(x).includes(query)));
 $('metaWeightStatus').textContent='メタ登録 '+metaWeightRows.length+'種 / 表示 '+filtered.length+'種。重要度は各ポケモンのメニューで変更できます。';
 if(!filtered.length){root.append(node('p','一致するポケモンはありません'));return;}
 for(const id of filtered){
  const div=node('div',null,'weight-row'),span=node('span'),ja=node('strong',partyDisplay(id));
  const english=node('small',catalog[id]?.name||id);span.append(ja,english);
  const select=node('select');select.dataset.species=id;select.setAttribute('aria-label',partyDisplay(id)+' の重要度');
  let options=[0,1,2,3,4,5,10,20],value=metaWeightValues[id]??1;
  if(!options.includes(value))options=[...options,value].sort((a,b)=>a-b);
  for(const n of options)select.append(new Option(n===0?'0（対象外）':n===1?'1（標準）':String(n)+'（重視）',String(n)));
  select.value=String(value);
  select.onchange=()=>{
   const value=Number(select.value);metaWeightValues[id]=value;pendingMetaWeights[id]=value;inputRevision++;
   $('metaWeightSaveStatus').textContent='重要度を自動保存中…';
   clearTimeout(metaWeightSaveTimer);metaWeightSaveTimer=setTimeout(()=>flushMetaWeights().catch(()=>{}),250);
  };
  div.append(span,select);root.append(div);
 }
}
async function flushMetaWeights(){
 clearTimeout(metaWeightSaveTimer);
 if(metaWeightSaving){await metaWeightSaving;return flushMetaWeights();}
 if(!Object.keys(pendingMetaWeights).length)return;
 metaWeightSaving=(async()=>{
  while(Object.keys(pendingMetaWeights).length){
   const changes=pendingMetaWeights;pendingMetaWeights={};
   try{
    await api('party/meta-weights',{changes});Object.assign(metaWeightDefaults,changes);
    $('metaWeightSaveStatus').textContent='重要度を自動保存しました（別メタにも引き継ぎます）';
   }catch(e){
    pendingMetaWeights={...changes,...pendingMetaWeights};
    $('metaWeightSaveStatus').textContent='重要度の自動保存に失敗しました。次の変更・計算・パーティ保存時に再試行します: '+e.message;
    throw e;
   }
  }
 })();
 try{await metaWeightSaving}finally{metaWeightSaving=null;}
}
async function loadMetaWeightRows(mayReport=()=>true){
 const selected=metaItems.find(x=>x.id===$('meta').value),ticket=++metaWeightTicket;
 metaWeightReady=false;metaWeightRows=[];$('metaWeights').replaceChildren();
 $('metaWeightStatus').textContent='メタ登録ポケモンを読み込み中…';
 if(!selected){$('metaWeightStatus').textContent='メタプリセットを選択してください';return;}
 const key=selected.id+'|'+selected.sha256;
 try{
  let rows=metaWeightCache.get(key);
  if(!rows){
   const data=await api('meta-preset-export',{id:selected.id,expected_sha256:selected.sha256});
   rows=parseMetaWeightRows(data.csv);metaWeightCache.set(key,rows);
  }
  if(ticket!==metaWeightTicket)return;
  metaWeightRows=rows;metaWeightReady=true;renderMetaWeightRows();
 }catch(e){
  if(ticket!==metaWeightTicket)return;
  $('metaWeightStatus').textContent='メタの一覧を取得できません: '+e.message;
  if(mayReport())status('重要度一覧の読み込みに失敗: '+e.message);
 }
}
function getWeights(){
 if(!metaWeightReady)throw Error('メタの重要度一覧が準備できていません。メタプリセットを確認してください');
 const result={};
 for(const id of metaWeightRows){const value=metaWeightValues[id]??1;if(value!==1)result[id]=value;}
 if(metaWeightRows.every(id=>(metaWeightValues[id]??1)===0))throw Error('重要度がすべて0です。少なくとも1体を対象にしてください');
 return result;
}
$('meta').addEventListener('change',()=>{inputRevision++;syncPartyMetaControls();loadMetaWeightRows()});
$('metaFilter').addEventListener('input',e=>{e.stopPropagation();renderMetaWeightRows()});
const pct=v=>(v*100).toFixed(1)+'%';
function label(id){const r=latest?.labels?.[id];return r?name(r.species)+' '+r.ivs.join('/')+' CP'+r.cp:id.slice(0,8)}
function addLine(parent,text){parent.append(node('p',text))}
function showReplacements(r){
 const root=$('swapAdvice');root.replaceChildren();root.append(node('h3','次に何をすればよい？'));
 const info=r.recommendations;
 if(!info){addLine(root,'まだ入れ替え候補は比較していません。候補を自動探索すると、改善した1体交換案と理由が表示されます。');
  const btn=node('button','入れ替え候補を探す');btn.onclick=()=>wrap('analyze',true);root.append(btn);return}
 const source=info.source==='registered'?'登録済みの候補から':info.source==='meta_provisional'?'メタプリセットから仮候補を抽出して':'';
 addLine(root,source+info.candidate_count+'体を比較。指標は同じメタに対する2-2の静的なBattle Ratingで、実戦勝率ではありません。');
 if(info.source==='meta_provisional')addLine(root,'仮候補は所持個体ではありません。実際に使う前に所持・技・IV・CPを確認してください。');
 if(info.status==='unknown'){addLine(root,'計算できない対面があるため入れ替えを断定できません。');return}
 if(!info.items?.length){addLine(root,'この候補集合では改善する1体交換がありません。候補を追加するか、メタや固定枠を見直してください。');return}
 root.append(partyComparisonHeading(r,'1体入れ替え候補'));
 for(const [i,item] of info.items.entries()){
  const el=node('div',null,'result');
  const old=r.labels[item.out],replacement=r.labels[item.in];if(!old||!replacement)continue;
  el.append(node('strong',(i+1)+'案: '+name(old.species)+' → '+name(replacement.species)+'（'+(item.slot+1)+'枠目）'));
  const detail=node('details');detail.append(node('summary','入れ替えの効果と技構成'));
  partyBeforeAfter(detail,info.baseline,item.after);
  if(item.resolved.length)addLine(detail,'新たに対応できる相手: '+item.resolved.map(x=>name(r.labels[x]?.species||x)).join('、'));
  if(item.new_holes.length)addLine(detail,'注意: 新たな未対応相手 '+item.new_holes.map(x=>name(r.labels[x]?.species||x)).join('、'));
  partyReadableTable(detail,'入れ替え先の仮構成',['技','IV','CP'],[[replacement.moves.filter(Boolean).map(partyMoveLabel).join(' / '),replacement.ivs.join('/'),replacement.cp]]);
  const btn=node('button',i===0?'最優先案を6体に反映':'この案を6体に反映');
  btn.onclick=()=>applyRecommendedSwap(r,item);el.append(btn,detail);root.append(el);
 }
 addLine(root,'案は診断結果であり、自動保存しません。反映後は再分析し、必要ならパーティを保存してください。');
}
// Calculation rows intentionally omit editor locks; restore them before rebuilding cards.
function renderSwapPreservingLocks(rows){
 const previous=getMon(),fine=qualityLocks(),ownedTexts=qualityOwnedIvTexts(previous);
 const fixed=new Set(locks());
 renderMon(rows.map((row,slot)=>({...row,quality_lock:fine[slot],
   owned_ivs_text:retainedQualityOwnedIvText(previous[slot],row,ownedTexts[slot]),locked:fixed.has(slot)})));
}
function applyRecommendedSwap(result,item){
 if(activeJob||lastReportRevision!==inputRevision){status('分析後に入力が変わっています。入れ替え候補を再計算してください。');return}
 const rows=getMon(),old=result.labels[item.out],next=result.labels[item.in];
 if(!next||!old||!rows[item.slot]||rows[item.slot].species!==old.species||locks().includes(item.slot)||hasQualityLock(item.slot)){
  status('対象枠が変更または固定されています。再分析してください。');return;
 }
 rows[item.slot]={species:next.species,fast:next.moves[0],charged1:next.moves[1],charged2:next.moves[2],
  atk:next.ivs[0],def:next.ivs[1],hp:next.ivs[2],level_override:next.level,...(next.mega_level!=null?{mega_level:next.mega_level}:{}),...(next.charged3?{charged3:next.charged3}:{})};
 renderSwapPreservingLocks(rows);inputRevision++;lastReportRevision=-1;latest=null;$('partyCurrentTable').hidden=true;strategyTargets();
 $('swapAdvice').replaceChildren(node('p','入れ替えを反映しました。以下の数値は変更前のものです。再分析してください。'));
 $('partyState').textContent='未保存の変更あり（上部の「切り替え・保存」から保存）';
 status(name(old.species)+'を'+name(next.species)+'に入れ替えました。まだ保存していません。');
 tab('compose');$('members').scrollIntoView({block:'start',behavior:'smooth'});
}

function showCompletion(result){
 const opt=result.optimization,root=$('swapAdvice');root.replaceChildren();
 root.append(partyComparisonHeading(result,'自動補完の最終候補'));
 const settings=node('details');settings.append(node('summary','探索条件と対象'));root.append(settings);
 addLine(settings,(opt.source==='registered'?'登録した候補':'メタからの仮候補')+' '+opt.candidate_count+'体を対象に最大'+opt.max_steps+'手・幅'+opt.beam_width+'で探索。比較した構成: '+opt.explored+'件。'+opt.scope);
 if(opt.source==='meta_provisional')addLine(root,'仮候補は所持個体とは限りません。IV・技・CPも確認してください。');
 if(opt.status==='unknown'){addLine(root,'未計算があるため候補は決定できません。');return}
 if(!opt.finalists?.length){addLine(root,'到達可能な候補がありません。');return}
 if(opt.status==='no_improvement')addLine(root,'この候補範囲では改善できる交換がありません。現在の6体を表示します。');
 const fmt=v=>(100*v).toFixed(1)+'%';
 const display=id=>name(result.labels[id]?.species||id);
 const comparison=node('dialog',null,'party-comparison');comparison.setAttribute('aria-label','パーティの相性比較');root.append(comparison);
 function heat(parent,index){
  parent.replaceChildren();
  const header=node('div',null,'compare-header'),close=node('button','比較を閉じる');
  header.append(node('h2','パーティの相性比較'),close);parent.append(header);
  const content=node('div',null,'compare-content');parent.append(content);
  const previousOverflow=document.body.style.overflow;
  close.onclick=()=>parent.close();
  parent.onclose=()=>{document.body.style.overflow=previousOverflow;};
  document.body.style.overflow='hidden';
  parent.showModal();
  const controls=node('div',null,'compare-controls');
  controls.addEventListener('input',e=>e.stopPropagation());
  function select(title,options,value){const label=node('label',title),x=node('select');
   x.setAttribute('aria-label',title);for(const [v,t] of options)x.append(new Option(t,String(v)));x.value=String(value);label.append(x);controls.append(label);return x;}
  const candidate=select('比較する提案',opt.finalists.map((p,i)=>[i,'候補 '+String.fromCharCode(65+i)]),index);
  const own=select('自分のシールド',[[0,'0枚'],[1,'1枚'],[2,'2枚']],2);
  const enemy=select('相手のシールド',[[0,'0枚'],[1,'1枚'],[2,'2枚']],2);
  const mode=select('比較表示',[['slots','ポケモン別の相性'],['summary','全体の対応力']],'slots');
  content.append(controls);
  const legend=node('details');legend.append(node('summary','記号と比較条件の説明'));
  addLine(legend,'○ 550以上 / △ 451〜549 / × 450以下 / ? 未計算。勝てる担当数はRating>500。静的な1対1比較で、3対3勝率ではありません。探索と入れ替え理由の基準は2枚対2枚です。');content.append(legend);
  const summary=node('p'),opponent=node('h3',null,'compare-opponent'),outer=node('div',null,'compare-scroll'),paging=node('div',null,'tools compare-paging');
  const previous=node('button','前へ'),next=node('button','次へ'),info=node('span');
  paging.append(previous,info,next);content.append(opponent,paging,outer,summary);let page=0;
  const symbol=v=>v==null?'?':v>=550?'○':v<=450?'×':'△';
  const tone=v=>v==null?'heat-unknown':v>=550?'heat-win':v<=450?'heat-loss':'heat-mid';
  function stats(row){const r=row?.ratings||[];return r.length!==6||r.some(x=>x==null)?{best:null,answers:null}:{best:Math.max(...r),answers:r.filter(x=>x>500).length};}
  function draw(){
   const plan=opt.finalists[Number(candidate.value)],key=own.value+'-'+enemy.value;
   const before=opt.baseline_by_shield?.[key]||(key==='2-2'?opt.baseline_heatmap:[])||[];
   const after=plan.by_shield?.[key]||(key==='2-2'?plan.heatmap:[])||[];
   const afterMap=new Map(after.map(r=>[r.opponent,r]));
   const rows=before.map(r=>({before:r,after:afterMap.get(r.opponent)}));
   let gained=0,lost=0,unknown=0;
   for(const r of rows){const a=stats(r.before),b=stats(r.after);if(a.best==null||b.best==null)unknown++;else{if(a.best<=500&&b.best>500)gained++;if(a.best>500&&b.best<=500)lost++;}}
   summary.textContent='表示対象 '+rows.length+'相手 / 新たに対応 '+gained+' / 対応を失う '+lost+' / 未計算 '+unknown+'。同じ相手・同じシールド条件で比較。';
   const table=node('table',null,'heatmap compare-heatmap'),thead=node('thead'),head=node('tr');
   table.setAttribute('aria-label','最初と提案後の相性比較');table.dataset.shields=key;table.dataset.mode=mode.value;
   const slots=mode.value==='slots',size=slots?1:8;
   page=Math.max(0,Math.min(page,Math.ceil(rows.length/size)-1));
   if(slots)head.append(node('th','最初の6体'),node('th','提案後'));
   else head.append(node('th','相手'),node('th','最初の6体'),node('th','提案後'));
   thead.append(head);table.append(thead);const body=node('tbody');
   opponent.textContent=slots&&rows[page]?'対 '+display(rows[page].before.opponent):'全体の対応力';
   for(const r of rows.slice(page*size,page*size+size)){
    if(!slots){
     const tr=node('tr');tr.append(node('th',display(r.before.opponent)));
     for(const row of [r.before,r.after]){const v=stats(row),td=node('td');td.className=tone(v.best);
      td.append(node('span',v.best==null?'?':symbol(v.best)+' '+v.best),node('small',v.answers==null?'未計算':'勝てる担当 '+v.answers+'体'));tr.append(td);}
     body.append(tr);
    }else for(let i=0;i<6;i++){
     const tr=node('tr');
     for(const [roster,row] of [[opt.baseline_roster||result.roster,r.before],[plan.roster,r.after]]){
      const v=row?.ratings?.[i]??null,td=node('td');td.className=tone(v);
      td.append(node('strong',display(roster[i])),node('span',symbol(v)+' '+(v??'?')));tr.append(td);
     }
     body.append(tr);
    }
   }
   table.append(body);outer.replaceChildren(table);
   info.textContent=rows.length?(page*size+1)+'–'+Math.min(rows.length,page*size+size)+' / '+rows.length:'比較データがありません';
   previous.textContent=slots?'前の相手':'前へ';next.textContent=slots?'次の相手':'次へ';
   previous.disabled=page===0;next.disabled=(page+1)*size>=rows.length;
  }
  for(const x of [candidate,own,enemy])x.onchange=()=>draw();
  mode.onchange=()=>{page=0;draw();};
  previous.onclick=()=>{page--;draw();};next.onclick=()=>{page++;draw();};draw();
 }
 for(const [i,plan] of opt.finalists.entries()){
  const box=node('div',null,'completion-card');
  box.append(node('h3','最終候補 '+String.fromCharCode(65+i)+(i===0?'（評価上位）':'')));
  box.append(node('p',plan.roster.map(display).join(' / '),'party-choice-roster'));
  const why=node('details');why.append(node('summary','入れ替えの効果と理由'));box.append(why);
  partyBeforeAfter(why,opt.baseline,plan.summary);
  addLine(why,'入れ替え '+plan.steps.length+'回 / '+(plan.stop==='step_limit'?'最大10手で停止':'候補内で改善が停止'));
  if(plan.steps.length){const d=node('details');d.append(node('summary','入れ替え履歴'));const ol=node('ol');
   plan.steps.forEach(step=>{
    const li=node('li');li.append(node('strong',display(step.out)+' → '+display(step.in)));
    const reason=step.reason;
    if(reason){
     addLine(li,'交換直前の6体・2枚対2枚で比較。改善した相手 '+reason.benefit_count+' / 悪化した相手 '+reason.cost_count+'（重要度順に各最大5件）');
     const backup=r=>Number.isFinite(r.before_backup)&&Number.isFinite(r.after_backup)?'、2番目のRating '+r.before_backup+'→'+r.after_backup:'';
     for(const r of reason.benefits||[])addLine(li,
      display(r.opponent)+'：'+(r.weak_members.length?r.weak_members.map(display).join('・')+'が勝てない（Rating 500以下）':'担当の厚みを改善')+
      '。勝てる担当 '+r.before_answers+'→'+r.after_answers+'体、6体の最高Rating '+r.before_best+'→'+r.after_best+
      backup(r)+'。'+display(step.out)+' '+r.out_rating+' → '+display(step.in)+' '+r.in_rating);
     for(const r of reason.costs||[])addLine(li,'注意：'+display(r.opponent)+'への担当 '+r.before_answers+'→'+r.after_answers+'体、最高Rating '+r.before_best+'→'+r.after_best+backup(r));
     if(!reason.benefits?.length)addLine(li,'個別の対応数・最高Ratingが増えた相手はありません。総合指標の改善に基づく交換です。');
    }
    ol.append(li);
   });
   d.append(ol);why.append(d);}
   const selected=plan.roster.every((id,slot)=>id===result.roster[slot]);
  const tools=node('div',null,'party-choice-actions'),view=node('button','相性表'),apply=node('button',selected?'採用中の6体':'この6体を反映');
   view.type=apply.type='button';apply.disabled=selected;
  tools.append(apply,view);box.insertBefore(tools,why);
  view.onclick=()=>heat(comparison,i);
  apply.onclick=()=>applyCompletedParty(result,plan);
  root.append(box);
 }
 addLine(root,'提案の反映と保存は別操作です。比較は選択したメタの静的Ratingであり、3対3勝率ではありません。');
}
function applyCompletedParty(result,plan){
 if(activeJob||latest!==result||lastReportRevision!==inputRevision){status('入力が変わったため反映できません。再計算してください。');return;}
 const current=getMon(),fixed=locks();
 if(current.length!==6||current.some((m,i)=>m.species!==result.labels[result.roster[i]]?.species)||result.roster.some((id,i)=>(fixed.includes(i)||hasQualityLock(i))&&id!==plan.roster[i])){
  status('6体または固定枠が変更されています。再計算してください。');return;
 }
 const next=plan.roster.map((id,i)=>{
  const p=result.labels[id];if(!p)throw Error('提案のデータが見つかりません');
  return id===result.roster[i]?{...current[i]}:{species:p.species,fast:p.moves[0],charged1:p.moves[1],charged2:p.moves[2],atk:p.ivs[0],def:p.ivs[1],hp:p.ivs[2],level_override:p.level,...(p.mega_level!=null?{mega_level:p.mega_level}:{}),...(p.charged3?{charged3:p.charged3}:{})};
 });
 renderSwapPreservingLocks(next);
 inputRevision++;lastReportRevision=-1;latest=null;$('partyCurrentTable').hidden=true;strategyTargets();
 $('swapAdvice').replaceChildren(node('p','完成候補を反映しました。古い分析結果は無効です。再計算してください。'));
 $('weakResult').replaceChildren();$('selectionResult').replaceChildren();$('strategyResult').replaceChildren();delete $('strategyResult').dataset.calculated;
 $('partyState').textContent='未保存の変更あり（上部の「切り替え・保存」から保存）';
 status('6体の反映が完了しました。再分析し、必要なら保存してください。');
 tab('compose');$('members').scrollIntoView({block:'start',behavior:'smooth'});
}
const refinementMetricNames={pressure:'通常技で削る',absorb:'受け後の仕事',conserve:'温存して対応',chase:'後追い最悪値の余裕'};
function partyBar(value,percent=false){
 const result=node('span');
 if(!Number.isFinite(value)||value<0||value>1){result.textContent='未計算';result.dataset.unknown='true';return result;}
 result.textContent=percent?pct(value):value.toFixed(3);
 const meter=node('meter');meter.min=0;meter.max=1;meter.value=value;meter.setAttribute('aria-hidden','true');result.append(meter);
 return result;
}
function partyReadableTable(root,title,columns,rows,empty='該当なし'){
 if(!rows.length){if(title)root.append(node('h3',title));addLine(root,empty);return;}
 const table=node('table',null,'mini-table party-readable-table');
 if(title)table.append(node('caption',title));
 const head=node('thead'),row=node('tr'),body=node('tbody');
 for(const name of columns){const th=node('th',name);th.scope='col';row.append(th);}
 head.append(row);table.append(head);
 for(const values of rows){const tr=node('tr');
  values.forEach((value,index)=>{
   const cell=node(index?'td':'th');if(!index)cell.scope='row';
   if(value instanceof Node)cell.append(value);else cell.textContent=value??'未計算';
   tr.append(cell);
  });body.append(tr);
 }
 table.append(body);root.append(table);
}
function partyBeforeAfter(parent,before,after){
 partyReadableTable(parent,'入れ替え前後',['指標','変更前','変更後'],
  [['未対応（D0）','d0',true],['担当1体（D1）','d1',true],['深刻度','severity0',false],['補完度','coverage',true],
   ['2体目の余裕','backup_coverage',true]]
   .map(([title,key,percent])=>[title,
     partyBar(before?.unknown_weight>=1-1e-9?null:before?.[key],percent),
     partyBar(after?.unknown_weight>=1-1e-9?null:after?.[key],percent)]));
 if(before?.complete&&after?.complete)addLine(parent,'2体目の余裕は、相手ごとに2番目のRatingを500以下で0、550以上で満点として重み付けした参考値。交換順位には使いません。');
}
function partyCoverageRows(summary){
 const unknown=summary?.unknown_weight;
 const allUnknown=unknown>=1-1e-9;
 return [partyBar(allUnknown?null:summary?.d0,true),partyBar(allUnknown?null:summary?.d1,true),partyBar(unknown,true)];
}
function showRefinementTable(detail,root,beforeSensitivity){
 const finalists=detail.finalists;
 if(!finalists.length){addLine(root,'詳細比較：候補を評価できませんでした。');return;}
 const table=node('table',null,'mini-table refinement-table');
 table.append(node('caption',beforeSensitivity?'詳細比較（技・IV感度比較前）':'詳細比較'));
 const thead=node('thead'),head=node('tr'),topic=node('th','役割指標');topic.scope='col';head.append(topic);
 for(const p of finalists){
  const th=node('th',p.rank+'位（一次 '+p.static_rank+'位）');th.scope='col';head.append(th);
 }
 thead.append(head);table.append(thead);
 const tbody=node('tbody');
 for(const [key,title] of [['total','総合'],...Object.entries(refinementMetricNames)]){
  const tr=node('tr'),th=node('th',title);th.scope='row';tr.dataset.metric=key;tr.append(th);
  for(const p of finalists){
   const m=p.detail.metrics[key];
   const value=key==='total'?p.detail.score:m?.known_weight>=1-1e-9?m.coverage:null;
   const isKnown=Number.isFinite(value)&&value>=0&&value<=1;
   const td=node('td');
   if(!isKnown){td.textContent='未評価';td.dataset.unknown='true';}
   else{
    td.textContent=value.toFixed(3);
    const meter=node('meter');meter.min=0;meter.max=1;meter.value=value;meter.setAttribute('aria-hidden','true');td.append(meter);
   }
   tr.append(td);
  }
  tbody.append(tr);
 }
 table.append(tbody);root.append(table);
 root.append(node('p','役割指標：0〜1。勝率ではありません。評価できなかった条件は未評価と表示します。','note'));
}
function showRefinement(result,root,tableRoot=root,actions=true){
 const detail=result.refinement;if(!detail)return;
 root.append(node('h3','構築に使った詳細戦略'));
 showRefinementTable(detail,tableRoot,Boolean(result.uncertainty));
 addLine(root,detail.scope);
 addLine(root,'評価対象: '+detail.targets.map(label).join(' / ')+'（メタ '+detail.target_count+'条件中）');
 addLine(root,detail.ranking_changed?'詳細戦略により候補順位が変わりました。以下の役割指標が理由です。':
  detail.status==='unknown'?'未評価条件があるため、候補順位は一次探索のままです。':'詳細戦略で比較し、候補順位を維持しました。');
 const policy=node('details');policy.append(node('summary','評価基準と順位の決め方'));
 Object.entries(detail.criteria).forEach(([k,v])=>addLine(policy,v));addLine(policy,detail.ranking_rule);root.append(policy);
 const metricNames=refinementMetricNames;
 for(const p of detail.finalists){
  const box=node('div',null,'completion-card');
  box.append(node('strong','詳細比較 '+p.rank+'位（一次探索 '+p.static_rank+'位）'));
  addLine(box,p.roster.map(label).join(' / '));
  const partial=Object.entries(p.detail.metrics).filter(([,m])=>m.known_weight<1-1e-9);
  if(partial.length)partyReadableTable(box,'評価済みの範囲',['役割','評価済み重み'],
   partial.map(([k,m])=>[metricNames[k],partyBar(m.known_weight,true)]));
  const facts=node('details');facts.append(node('summary','役割を果たせた相手と担当'));
  partyReadableTable(facts,'役割と担当',['役割','相手','担当'],Object.entries(p.detail.evidence).flatMap(([k,values])=>
   values.map(e=>[metricNames[k],label(e.opponent),e.members.map(label).join('・')])));
  const b=p.detail.branch;
  if(b.status==='calculated')addLine(facts,'限定的な後追い：初手 '+label(b.lead)+' → 引き先 '+label(b.safe)+
   ' / 対 '+label(b.opponent_lead)+' / 最悪Rating '+b.worst_rating);
  else addLine(facts,'後追い：未評価（'+(b.reason||'一部の分岐が未評価')+'）');
  if(b.chases?.length)partyReadableTable(facts,'後追いの対面',['相手','Rating'],b.chases.map(c=>[label(c.opponent),c.rating]));
  box.append(facts);
  if(actions&&result.search)addBuildChoice(result,p,box);
  root.append(box);
 }
 addLine(root,'詳細計算 '+detail.elapsed_seconds+'秒 / 再利用 '+detail.cache.hits+' / 同一ジョブ内再利用 '+detail.cache.memory_hits+' / 新規対戦 '+detail.cache.new_battles);
}
function addBuildChoice(result,plan,box){
 const selected=plan.roster.every(id=>result.roster.includes(id));
 const actions=node('div',null,'party-choice-actions');
 const apply=node('button',selected?'採用中の6体':'この6体を反映');apply.type='button';apply.disabled=selected;
 apply.onclick=()=>{const fixed=locks(),remaining=plan.roster.filter(id=>!fixed.some(i=>result.roster[i]===id));
  const ordered=result.roster.map((id,i)=>fixed.includes(i)?id:remaining.shift());
  applyCompletedParty(result,{roster:ordered});};
 actions.append(apply,partyComparisonButton(result,'相性表',plan.roster));box.append(actions);
}
function showUncertainty(result,root,actions=true){
 const r=result.uncertainty;if(!r)return;
 const panel=node('div');panel.dataset.uncertainty='true';root.append(panel);
 panel.append(node('h3','相手の技・IVに対する頑健性'));
 addLine(panel,r.status==='unknown'?'未評価条件があるため、比較前の全候補順位を維持しました。':
  r.ranking_changed?'技・IV感度により最終推薦の順位が変わりました。':'技・IV感度を比較し、推薦順を維持しました。');
 addLine(panel,'最大'+r.budget.max_groups+'グループ・各'+r.budget.max_movesets+'技構成の標本内評価。追加対面 '+r.evaluated_cells+'/'+r.requested_cells+' / '+r.elapsed_seconds+'秒。勝率ではありません。');
 const modes={source:'入力・標準IV',rank1:'積最大IV',attack:'攻撃最大IV',defense:'防御最大IV'};
 const assumptions=node('details');assumptions.append(node('summary','調べた技・IV・CPと評価範囲'));
 for(const g of r.groups){addLine(assumptions,name(g.species)+'：採用技構成 '+Math.min(g.available_movesets,2)+' / 候補 '+g.available_movesets);
  for(const h of g.hypotheses){const p=h.combatant;addLine(assumptions,
   h.iv_modes.map(m=>modes[m]).join('・')+' / '+[p.fast,p.charged1,p.charged2].map(partyMoveLabel).join(' / ')+
   ' / IV '+[p.atk,p.def,p.hp].join('/')+' / Lv '+(p.level_override??p.level)+' / CP '+(p.cp??'未評価')+
   (h.status==='unknown'?' / 未評価：'+h.reason:''));}}
 if(r.unused_alternatives.length)addLine(assumptions,'対象グループ外の追加入力 '+r.unused_alternatives.length+'件は未評価です。');
 r.notes.forEach(t=>addLine(assumptions,t));panel.append(assumptions);
 for(const plan of r.finalists){const box=node('div',null,'result');
  box.append(node('strong','最終推薦 '+plan.uncertainty_rank+'位（感度比較前 '+plan.before_uncertainty_rank+'位）'));
  addLine(box,plan.roster.map(label).join(' / '));
  const s=plan.uncertainty;
  partyReadableTable(box,'標本内の頑健性',['指標','評価'],[
   ['固定担当が不足する重み',partyBar(s.status==='calculated'?s.uncovered_weight:null,true)],
   ['最悪Ratingの加重値',s.status==='calculated'?s.guaranteed_rating:null]]);
  if(s.status!=='calculated')addLine(box,'頑健性は未評価を含みます。');
  const d=node('details');d.append(node('summary','担当を固定した評価変動と代替不能な役割'));
  for(const g of s.groups){partyReadableTable(d,'対 '+name(g.species)+'｜固定担当の最良最悪Rating '+(g.best_fixed_responder_rating??'未評価'),
   ['固定担当','Rating範囲','変動幅'],g.members.map(m=>[label(m.member)+(m.robust_answer?' ✓':''),m.worst_rating==null?null:m.worst_rating+'〜'+m.best_rating,m.worst_rating==null?null:m.spread]));}
  if(s.groups.some(g=>g.members.some(m=>m.robust_answer)))addLine(d,'✓ は全標本でRatingが500を超えた担当です。');
  for(const u of s.unique_answers){const group=r.groups.find(g=>g.id===u.group);addLine(d,
   label(u.member)+'を外すと、'+name(group.species)+'への標本内の頑健な担当がなくなります。');}
  box.append(d);if(actions&&result.search)addBuildChoice(result,plan,box);panel.append(box);
 }
 addLine(panel,'詳細セル再利用 '+r.cache.hits+' / 同一ジョブ内再利用 '+r.cache.memory_hits+' / 新規対戦 '+r.cache.new_battles);
}
function showBuiltPartySave(result,root=$('swapAdvice')){
 const panel=node('section',null,'result');
 panel.id='saveBuiltParty';
 panel.append(node('h3','この6体を保存'));
 const field=node('label','パーティ名'),input=node('input');
 input.type='text';input.maxLength=60;
 input.value=$('partyName').value.trim()||'分析で作成したパーティ';
 field.append(input);panel.append(field);
 const save=node('button','この6体を新しいパーティとして保存');save.type='button';
 const feedback=node('p','元の保存パーティは上書きしません。');
 feedback.setAttribute('role','status');
 save.onclick=async()=>{
  if(latest!==result||lastReportRevision!==inputRevision||activeJob){
   feedback.textContent='分析後に入力が変更されました。保存するには再分析してください。';return;
  }
  const name=input.value.trim();
  if(!name){feedback.textContent='パーティ名を入力してください。';input.focus();return;}
  $('partyName').value=name;
  save.disabled=true;
  try{
   const saved=await saveParty(true,feedback);
   if(saved){input.disabled=true;save.textContent='保存済み';}
   else save.disabled=false;
  }catch(e){save.disabled=false;feedback.textContent=e.message;}
 };
 panel.append(save,feedback);root.prepend(panel);
}
function partyRosterKey(roster){return JSON.stringify([...(roster||[])].sort());}
function partyComparisonButton(result,title,preferred,current=false){
 const button=node('button',title);button.type='button';
 button.onclick=()=>showPartyCandidateComparison(result,preferred,current);
 return button;
}
function partyComparisonHeading(result,title,button='候補を表で比較',preferred,current=false){
 const head=node('div',null,'party-result-head');
 head.append(node('h3',title),partyComparisonButton(result,button,preferred,current));return head;
}
function showPartyCandidateComparison(result,preferred,current=false){
 if(latest!==result||lastReportRevision!==inputRevision){status('入力が変わりました。相性表を見るには再分析してください。');return;}
 const opt=result.optimization,search=result.search||result.lineup_heatmap;
 const swaps=(result.recommendations?.items||[]).slice(0,3).map(item=>({
  roster:result.roster.map((id,i)=>item.slot===i?item.in:id),summary:item.after
 }));
 const primary=opt?.finalists||(result.search?search?.finalists:null)||(swaps.length?swaps:search?.finalists)||[];
 const ordered=result.uncertainty?.finalists||result.refinement?.finalists||primary;
 const key=p=>partyRosterKey(p.roster),baseKey=partyRosterKey(result.roster);
 const plans=new Map();
 for(const p of [...(search?.finalists||[]),...primary,...(result.refinement?.finalists||[]),...(result.uncertainty?.finalists||[])]){
  const k=key(p);plans.set(k,{...plans.get(k),...p,by_shield:p.by_shield||plans.get(k)?.by_shield,summary:p.summary||plans.get(k)?.summary});
 }
 if(!plans.has(baseKey))plans.set(baseKey,{roster:result.roster,summary:result.team,by_shield:opt?.baseline_by_shield,heatmap:opt?.baseline_heatmap});
 else if(!plans.get(baseKey).summary)plans.get(baseKey).summary=result.team;
 const get=p=>plans.get(key(p));
 const shortlist=[...new Set([...ordered,...primary].map(get))].slice(0,3);
 const focused=preferred&&plans.get(partyRosterKey(preferred));
 const visible=current?[plans.get(baseKey)]:shortlist.length?shortlist:[plans.get(baseKey)];
 const columns=visible.map((p,i)=>[p,key(p)===baseKey?'採用中':'候補 '+String.fromCharCode(65+i)]);
 const dialog=node('dialog',null,'party-candidate-dialog');
 dialog.setAttribute('aria-label',current?'採用中の6体の相性表':'候補をまとめて比較');
 const head=node('div',null,'party-result-head'),close=node('button','閉じる');close.type='button';
 head.append(node('h2',current?'採用中の6体の相性表':'候補をまとめて比較'),close);dialog.append(head);
 close.onclick=()=>dialog.close();dialog.addEventListener('close',()=>dialog.remove(),{once:true});
 const headers=['比較項目',...columns.map(([,title])=>title)];
 const row=(name,cell)=>[name,...columns.map(([p])=>cell(p))];
 if(!current)partyReadableTable(dialog,'候補の概要（静的評価は2枚対2枚）',headers,[
  row('編成',p=>p.roster.map(label).join('・')),
  row('未対応',p=>partyCoverageRows(p.summary)[0]),
  row('担当1体',p=>partyCoverageRows(p.summary)[1]),
  row('詳細戦略',p=>Number.isFinite(p.detail?.score)?p.detail.score.toFixed(3):'未評価'),
 ]);
 const controls=node('div',null,'compare-controls'),body=node('div');
 function choose(title,values){
  const label=node('label',title),select=node('select');select.setAttribute('aria-label',title);
  for(const [value,name] of values)select.append(new Option(name,String(value)));
  label.append(select);controls.append(label);select.onchange=paint;return select;
 }
 const own=choose('自分のシールド',[[2,'2枚'],[1,'1枚'],[0,'0枚']]);
 const enemy=choose('相手のシールド',[[2,'2枚'],[1,'1枚'],[0,'0枚']]);
 const mode=choose('表示内容',[['all','候補を横に比較'],['slots','候補1つの6枠を見る']]);
 const pick=choose('6枠を見る候補',columns.map(([,title],i)=>[i,title]));
 if(current||focused&&visible.includes(focused)){mode.value='slots';pick.value=String(current?0:visible.indexOf(focused));}
 if(current){mode.parentElement.hidden=true;pick.parentElement.hidden=true;}
 const targets=choose('6枠で見る相手',[]);
 const before=node('button','前の相手を表示'),after=node('button','次の相手を表示');
 before.type=after.type='button';const nav=node('div',null,'party-choice-actions');nav.append(before,after);
 dialog.append(controls,body,nav,node('p','同じ相手・同じシールド条件での1対1の計算値です。Ratingが500を超えた枠を有利と表示します。「未計算」は勝敗に含めません。実戦勝率ではありません。','note'));
 let first=0,lastCondition='',opponents=[];
 function paint(){
  const condition=own.value+'-'+enemy.value;
  const rows=p=>p.by_shield?.[condition]||(condition==='2-2'?p.heatmap:[])||[];
  const lookups=visible.map(p=>new Map(rows(p).map(r=>[r.opponent,r.ratings])));
  if(lastCondition!==condition){
   lastCondition=condition;first=0;
   const prev=targets.value;
   opponents=[...new Set(lookups.flatMap(m=>[...m.keys()]))];
   targets.replaceChildren(...opponents.map(id=>new Option(label(id),id)));
   if(opponents.includes(prev))targets.value=prev;
  }
  const slots=mode.value==='slots',i=Number(pick.value),plan=visible[i];
  pick.parentElement.hidden=current||!slots;targets.parentElement.hidden=!slots;nav.hidden=slots||opponents.length<=8;
  body.replaceChildren();
  if(!opponents.length){addLine(body,'このシールド条件の対面は未計算です。');return;}
  if(slots){
   const rates=lookups[i].get(targets.value);
   partyReadableTable(body,'6枠の相性表',['ポケモン','対面Rating'],plan.roster.map((id,k)=>[label(id),rates?.[k]]));
   return;
  }
  const lo=first,hi=Math.min(first+8,opponents.length);
  partyReadableTable(body,'相手ごとの候補比較（'+(lo+1)+'〜'+hi+' / '+opponents.length+'）',['相手',...headers.slice(1)],opponents.slice(lo,hi).map(id=>row(label(id),p=>{
   const rates=lookups[visible.indexOf(p)].get(id);
   if(rates?.length!==6||!rates.every(Number.isFinite))return '未計算';
   const best=Math.max(...rates),box=node('span',best+'');
   box.append(node('small','有利 '+rates.filter(v=>v>500).length+'体'));
   return box;
  })));
  before.disabled=lo===0;after.disabled=hi===opponents.length;
 }
 before.onclick=()=>{first=Math.max(0,first-8);paint();};after.onclick=()=>{first+=8;paint();};
 document.body.append(dialog);paint();dialog.showModal();close.focus();
}
function showBuiltMatchups(result,root=$('swapAdvice')){
 const search=result.search||result.lineup_heatmap,all=search?.finalists||[],isBuild=!!result.search;
 if(!all.some(row=>row.by_shield))return;
 const panel=node('details');panel.id='build-matchups';
 panel.append(node('summary',isBuild?'構築案の相性表（全9シールド条件）':'現在の6体の相性表（全9シールド条件）'));
 addLine(panel,isBuild?'完成した候補だけの静的な1対1の対面Ratingです。未入力枠を含む元構成との差や、実戦勝率は出しません。':'現在の6体の静的な1対1の対面Ratingです。実戦勝率ではありません。');
 const controls=node('div',null,'compare-controls');
 controls.addEventListener('input',e=>e.stopPropagation());
 controls.addEventListener('change',e=>e.stopPropagation());
 function field(title,entries,initial,id){
  const label=node('label',title),select=node('select');select.id=id;
  for(const [value,text] of entries)select.append(new Option(text,String(value)));
  select.value=String(initial);label.append(select);controls.append(label);return select;
 }
 const disp=id=>partyDisplay(result.labels[id]?.species||id);
 const candidate=field('構築候補',all.map((_,i)=>[i,'候補 '+String.fromCharCode(65+i)]),0,'build-matchup-candidate');
 if(!isBuild)candidate.parentElement.hidden=true;
 const shields=[[0,'0枚'],[1,'1枚'],[2,'2枚']];
 const own=field('自分のシールド',shields,2,'build-matchup-own');
 const enemy=field('相手のシールド',shields,2,'build-matchup-enemy');
 const ids=search.heatmap_targets||[];
 const opponent=field('相手',ids.map(id=>[id,disp(id)]),ids[0]??'','build-matchup-opponent');
 const summary=node('p'),out=node('div');summary.id='build-matchup-summary';summary.setAttribute('aria-live','polite');
 panel.append(controls,summary,out);
 function render(){
  if(!panel.open)return;
  const plan=all[Number(candidate.value)],key=own.value+'-'+enemy.value;
  const row=plan.by_shield?.[key]?.find(item=>item.opponent===opponent.value);
  const ratings=plan.roster.map((_,index)=>row?.ratings?.[index]??null);
  const favorable=ratings.filter(v=>v!=null&&v>500).length,tied=ratings.filter(v=>v===500).length;
  const difficult=ratings.filter(v=>v!=null&&v<500).length,unknown=ratings.filter(v=>v==null).length;
  summary.textContent='有利 '+favorable+'体 ／ 互角 '+tied+'体 ／ 不利 '+difficult+'体 ／ 未計算 '+unknown+'体';
  const table=node('table',null,'compare-heatmap');table.style.cssText='table-layout:fixed;width:100%;overflow-wrap:anywhere';
  table.setAttribute('aria-label','6体の各枠の対面');table.dataset.shields=key;
  const head=node('thead'),header=node('tr'),body=node('tbody');
  header.append(node('th','編成の枠'),node('th','対面Rating'));head.append(header);
  plan.roster.forEach((id,i)=>{
   const tr=node('tr'),rating=ratings[i];
   const tone=rating==null?'heat-unknown':rating>500?'heat-win':rating<500?'heat-loss':'heat-mid';
   tr.append(node('td',(i+1)+'枠目 '+disp(id)),node('td',rating==null?'? 未計算':String(rating),tone));
   body.append(tr);
  });
  table.append(head,body);out.replaceChildren(table);
 }
 for(const control of [candidate,own,enemy,opponent])control.addEventListener('change',render);
 panel.addEventListener('toggle',render);
 root.append(partyComparisonHeading(result,isBuild?'構築候補の相性':'採用中の6体',isBuild?'候補を表で比較':'相性表',undefined,!isBuild),panel);
}
function showMatchupBrief(result,root){
 const brief=result.matchup_brief;if(!brief)return;
 const panel=node('section');panel.dataset.matchupBrief='true';
 panel.append(node('h3','有利・不利対面の要点'));
 addLine(panel,(brief.source==='configured'?'指定相手の設定技':'メタの想定技')+
  'での参考（シールド2対2）。相手の実際の技が不明なら結果は変わります。3対3勝率や交代成功の保証ではありません。');
 const short=id=>name(result.labels?.[id]?.species||id);
 const sections=[
  ['difficult','不利・互角：有利な担当なし',r=>r.rating===500
   ?'互角の候補：'+short(r.member)+'。有利とは判定していません。'
   :'比較上の最善：'+short(r.member)+'。単独で任せず、選出の組み合わせを見直す。'],
  ['narrow','注意：担当が1体',r=>'担当候補：'+short(r.member)+'。この相手に備えて温存を検討。'],
  ['favorable','有利：担当候補が複数',r=>'担当候補：'+short(r.member)+'ほか'+(r.answers-1)+'体。'],
  ['unknown','保留：未計算の対面あり',()=> 'データ不足。有利・不利や担当は判定しません。'],
 ];
 for(const [key,title,advice] of sections){
  const rows=brief.rows?.[key]||[];if(!rows.length)continue;
  panel.append(node('h4',title));const list=node('ul');
  for(const row of rows){
   const li=node('li',short(row.opponent)+'：'+advice(row));
   const profile=result.labels?.[row.opponent]?.moves;
   if(profile?.length)li.append(node('small','（計算に使用した技：'+profile.filter(Boolean).map(partyMoveLabel).join('・')+'）'));
   list.append(li);
  }
  panel.append(list);
 }
 root.append(panel);
}
function showOwnedBuildProposal(result,still,mode='build'){
 const pane=$('ownedBuildResult');pane.replaceChildren();
 const owned=result.search?.source==='confirmed_inventory'||result.kind==='owned_build_unavailable';
 const inv=result.inventory||result.search?.inventory||{};
 const unavailable=result.kind==='owned_build_unavailable';
 const title=unavailable?'保有だけでは6体を完成できません':owned?'保有個体から空き枠を補う案':'理想の構築案（手持ちではない）';
 pane.append(node('h3',title));
 if(owned){
  const fixed=inv.fixed_count??0,needed=inv.required_additional_species??0;
  if(!unavailable||inv.status==='insufficient')
   addLine(pane,'入力済み '+fixed+'枠 × 台帳から必要な別種 '+needed+'体。条件の合う台帳候補 '+(inv.unique_additional_species??0)+'種。入力済み枠の所持はこの計算では確認していません。');
  if(inv.has_more||inv.compared_subset)addLine(pane,'台帳／候補の一部を比較しています。表示されない種を未所持とは判断しません。');
  if(inv.inferred_levels)addLine(pane,'候補に、実測CPから半レベルが一意に逆算できた個体を含みます。CPは元の実測値です。');
  const reasons={unsupported_form:'未対応の形態',unknown_current_cp_or_iv:'現在CP・個体値が未確認',cp_over_limit:'実測CPが1500を超過',level_unconfirmed:'PLが確定しない',level_or_cp_conflict:'CPとPLが合わない',moves_unconfirmed:'実際の技が未確認／使えない',unsupported_rules:'現行ルールに非対応',fixed_species_excluded:'入力済み枠と同種',equal_combat_configuration:'同じ条件の試算を共有'};
  const skips=Object.entries(inv.skipped||{}).filter(([key,n])=>Object.hasOwn(reasons,key)&&Number.isInteger(n)&&n>0);
  if(skips.length){
   const details=node('details');details.append(node('summary','台帳の候補を絞った理由'));
   for(const [key,n] of skips)addLine(details,reasons[key]+' '+n+'件');
   pane.append(details);
  }
 }
 if(unavailable){
  if(inv.status==='unsupported_rules')addLine(pane,'保有による空枠補完は、まず通常スーパーリーグに対応しています。大会ルールは変更していません。');
  else if(inv.status==='inventory_unavailable')addLine(pane,'手持ち台帳を確認できませんでした。理想個体を混ぜたり、現在の編成を変更したりしていません。');
  else addLine(pane,'確認できない個体・不足する種を仮候補で埋めていません。未登録か未所持かはこの結果だけでは分かりません。');
  const ideal=node('button','理想の仮案を別に計算');ideal.type='button';
  ideal.onclick=()=>{if(!still())return;$('partyBuildSource').value='theory';wrap(mode==='field'?'field':'build');};pane.append(ideal);
  return;
 }
 latest=result;lastReportRevision=inputRevision;
 const filled=result.search.filled_slots||[];
 const plans=result.search.finalists||[];
 $('swapAdvice').replaceChildren();$('weakResult').replaceChildren();
 showBuiltMatchups(result,pane);
 show(result,{proposalOnly:true});
 const details=node('button','提案の詳しい分析');details.type='button';
 details.onclick=()=>{if(latest===result&&still())tab('weakness');};pane.append(details);
 const shown=node('div');pane.append(shown);
 function readyPlan(plan,index){
  if(!Array.isArray(plan.roster)||plan.roster.length!==6||plan.roster.some(id=>!result.labels[id]))return;
  const body=index===0?shown:node('details');
  if(index!==0){body.append(node('summary','比較候補 '+(index+1)));shown.append(body);}
  partyReadableTable(body,index===0?'この条件での先頭案':'候補 '+(index+1),
   ['枠','ポケモン','個体値','CP／PL','出どころ'],
   plan.roster.map((key,i)=>{
    const card=result.labels[key],fill=filled.includes(i);
    return [i+1,partyDisplay(card.species),card.ivs.join('/'),(owned&&fill?'実測CP ':fill?'試算CP ':'計算CP ')+card.cp+' ／ '+card.level,
            !fill?'入力済み・所持未照合':owned?'確認済みの手持ち':'理想・所持未確認'];
   }));
  body.append(partyComparisonButton(result,'この候補の相性表',plan.roster));
  if(!filled.length)return;
  const action=node('button','この案で空き枠を埋める（未保存）'),feedback=node('p');
  action.type='button';feedback.setAttribute('role','status');body.append(action,feedback);
  action.onclick=async()=>{
   if(!still()||latest!==result||activeJob){feedback.textContent='入力や構築条件が変わりました。再分析してください。';return;}
   action.disabled=true;
   try{
    if(owned&&inv.ledger_revision!=null){
     const fresh=await api('party/owned-candidates',{});
     if(fresh.ledger_revision!==inv.ledger_revision){feedback.textContent='手持ち台帳が更新されました。再分析してください。';return;}
    }
    if(!still()||latest!==result||activeJob){feedback.textContent='入力や構築条件が変わりました。再分析してください。';return;}
    const keep=locks(),current=getMon();
    if(filled.some(i=>current[i]?.species||keep.includes(i))){feedback.textContent='空き枠が変わりました。再分析してください。';return;}
    const next=current.map((m,i)=>{
     if(!filled.includes(i))return {...m,locked:keep.includes(i)};
     const p=result.labels[plan.roster[i]];
     return {species:p.species,fast:p.moves[0],charged1:p.moves[1],charged2:p.moves[2],
             atk:p.ivs[0],def:p.ivs[1],hp:p.ivs[2],level_override:p.level,
             ...(p.mega_level!=null?{mega_level:p.mega_level}:{}),...(p.charged3?{charged3:p.charged3}:{})};
    });
    renderSwapPreservingLocks(next);inputRevision++;lastReportRevision=-1;latest=null;updatePartyBattleLink();strategyTargets();
    $('partyCurrentTable').hidden=true;
    for(const id of ['swapAdvice','weakResult','selectionResult','strategyResult'])$(id).replaceChildren();
    delete $('strategyResult').dataset.calculated;
    pane.replaceChildren(node('p','空き枠に反映しました。既存の保存、手持ち台帳、GOの個体は変更していません。'));
    addLine($('swapAdvice'),'補完した枠：'+filled.map(i=>i+1).join('、')+'。入力済み枠は変更していません。');
    if(plan.roster.every((id,i)=>id===result.roster[i])){
     latest=result;lastReportRevision=inputRevision;showBuiltPartySave(result,pane);
    }
    $('partyState').textContent='未保存の変更あり（上部の「切り替え・保存」から保存）';
   }catch{feedback.textContent='候補を確認できませんでした。編成は変更していません。';}
   finally{action.disabled=false;}
  };
 }
 plans.forEach(readyPlan);
}
function isCompleteBuildReport(result){
 return Array.isArray(result.search?.filled_slots)&&result.search.filled_slots.length===0;
}
function show(result,{proposalOnly=false,selectionHandoff=null}={}){latest=result;lastReportRevision=inputRevision;
 if(!proposalOnly){
 if(result.search&&!isCompleteBuildReport(result)){const fixed=new Set(result.search.locked||[]),filled=result.search.filled_slots;
 const current=getMon();
 renderMon(result.roster.map((id,i)=>{
 const p=result.labels[id];
 if(Array.isArray(filled)&&!filled.includes(i))return {...current[i]};
 return {species:p.species,fast:p.moves[0],charged1:p.moves[1],charged2:p.moves[2],
 atk:p.ivs[0],def:p.ivs[1],hp:p.ivs[2],level_override:p.level,
 ...(p.mega_level!=null?{mega_level:p.mega_level}:{}),...(p.charged3?{charged3:p.charged3}:{}),
 locked:fixed.has(id)};}));}
 updatePartyBattleLink();
 if(result.optimization)showCompletion(result);else showReplacements(result);
 if(result.search){
 showBuiltPartySave(result);
 if(Array.isArray(result.search.filled_slots)){
  const filled=result.search.filled_slots.map(i=>i+1);
  addLine($('swapAdvice'),filled.length?'補完した枠：'+filled.join('、')+'。入力済みの枠は変更していません。':'6枠とも入力済みのため、この構成をそのまま分析しました。');
 }
 }
 showBuiltMatchups(result);
 }
 const t=result.team,overview=$('weakResult');
 overview.replaceChildren(partyComparisonHeading(result,proposalOnly?'提案中の6体（未反映）':'採用中の6体','相性表',result.roster,!proposalOnly));
 const currentTable=$('partyCurrentTable');
 currentTable.hidden=proposalOnly;
 currentTable.onclick=proposalOnly?null:()=>showPartyCandidateComparison(result,result.roster,true);
 const gaps=t.critical.slice(0,3).map(row=>label(row.opponent));
 if(gaps.length)addLine(overview,'特に確認したい相手：'+gaps.join('、'));
 else addLine(overview,t.unknown_weight>0?'計算済みの範囲に未対応の重要相手はありません。未計算の対面は別に表示します。':
  'この条件で「未対応の重要相手」に該当した相手はありません。');
 partyReadableTable(overview,'6体の対応力（2枚対2枚）',['対象','未対応 D0','担当1体 D1','未計算'],[['相手メタ',...partyCoverageRows(t)]]);
 addLine(overview,'相手メタの重要度で重み付けした割合です。未計算は有利・不利に含めず、勝率でもありません。');
 if(t.unknown_weight>0)addLine(overview,'未計算の対面があります。未計算は有利・不利に含めません。');
 if(result.search?.source==='meta_provisional')addLine(overview,'候補未入力のためメタから仮の6体を提案しました。手持ち・技・個体値は確認してください。');
 showMatchupBrief(result,overview);
 const root=node('details');root.append(node('summary','シールド・補完ペア・3体選出の詳細数値'));overview.append(root);
 const candidateData=result.uncertainty||result.refinement;
 if(candidateData){
  const ranking=node('details');ranking.append(node('summary','候補の順位・評価根拠'));
  ranking.append(partyComparisonHeading(result,'候補の比較'));
  showUncertainty(result,ranking,!proposalOnly);
  if(result.uncertainty&&result.refinement){const d=node('details');d.append(node('summary','技・IV感度比較前の詳細戦略の順位'));showRefinement(result,d,d,false);ranking.append(d);}
  else showRefinement(result,ranking,ranking,!proposalOnly);
  overview.append(ranking);
 }
 if(result.search&&t.complete&&Number.isFinite(t.backup_coverage))
  addLine(root,'2体目の余裕（2枚対2枚）：'+pct(t.backup_coverage)+'。相手ごとに2番目のRatingを500以下で0、550以上で満点として重み付け。構築の一次候補が同点なら、比較できる各条件で新たな未対応を作らない範囲で優先します。');
 addLine(root,'未対応の深刻度（0〜1）：'+(t.unknown_weight>=1-1e-9?'未計算':t.severity0.toFixed(3)));
 partyReadableTable(root,'シールド条件別の未対応',['自分–相手','未対応 D0','担当1体 D1','未計算'],
  Object.entries(result.scenarios||{}).map(([k,v])=>[k,...partyCoverageRows(v)]));
 partyReadableTable(root,'未対応の重要相手',['相手','最良 Rating','重要度'],
  t.critical.map(x=>[label(x.opponent),x.best_rating,partyBar(x.weight,true)]),'計算済みの範囲に該当なし');
 partyReadableTable(root,'相手の危険な2体の組み合わせ',['相手ペア','担当集中','釣り出し警告'],
  (result.danger_pairs||[]).slice(0,10).map(x=>[x.opponents.map(label).join(' + '),partyBar(x.assignment_deficit),partyBar(x.trap_risk)]),
  '計算済みの範囲に警告対象なし');
 addLine(root,'警告は計算済みの選出候補での静的指標（0〜1）です。敗北を予測するものではありません。');
 const pairRows=result.pairs.map(x=>{
  const detail=node('details');detail.dataset.pairRoles='true';
  detail.append(node('summary',x.members.map(id=>name(result.labels[id]?.species||id)).join(' + ')));
  for(const [k,title] of [['pressure','通常技の圧力'],['absorb','ゲージ技を受ける役割']]){
   const role=x[k];addLine(detail,title+'：'+(role?role.evaluated+'/'+role.total+'条件を評価（標本内）':'未評価'));
   for(const e of role?.evidence||[])addLine(detail,label(e.member)+' → '+label(e.opponent));
   for(const e of role?.rescue||[])addLine(detail,label(e.covers_for)+'が静的2-2で対応できない '+label(e.opponent)+' に '+label(e.member)+' がこの役割を担当');
   if(role?.status==='unknown')addLine(detail,'未評価条件あり。役割なし・敗北とは判定していません。');
  }
  const allUnknown=x.unknown_weight>=1-1e-9;
  return [detail,partyBar(allUnknown?null:x.balance),partyBar(allUnknown?null:x.hole,true),partyBar(x.unknown_weight,true)];
 });
 partyReadableTable(root,'全15ペアの相互補完',['ペア・担当詳細','補完度','穴','未計算'],pairRows);
 addLine(root,'ペアを開くと評価できた役割・担当相手が確認できます。補完度は0〜1です。');
 root.append(node('h3','注目ペアのCore Breaker'));const cb=node('ul');result.pairs.slice(0,5).forEach(x=>{if(x.core_breakers.length)cb.append(node('li',x.members.map(label).join(' + ')+' に共通して有利: '+x.core_breakers.slice(0,3).map(z=>label(z.opponent)).join('、')))});root.append(cb);
 root.append(node('h3',result.triples.length+'組の3体別の穴'));
 if(result.mega_policy)addLine(root,'大会ルール上限: 6体登録メガ最大'+result.mega_policy.max_megas_in_six+'体 / 3体選出メガ最大'+result.mega_policy.max_megas_in_three+'体');
 partyReadableTable(root,null,['3体','未対応 D0','担当1体 D1','未計算'],
  result.triples.map(x=>[x.members.map(label).join(' / '),...partyCoverageRows(x.summary)]));
 if(proposalOnly)return;
 const sel=$('selectionResult');sel.replaceChildren();if(result.selection.status==='計算済み'&&Array.isArray(result.selection.recommendations)){sel.append(node('h3','推奨選出（先頭が初手）'));result.selection.recommendations.forEach((x,i)=>{const b=node('div',null,'result');b.append(node('strong',(i+1)+'案: '+x.selection.map(label).join(' → ')));addLine(b,'保守的な静的比較値 '+x.worst+' / 危険な相手選出 '+x.worst_opponent.map(label).join(' / '));sel.append(b)})}else addLine(sel,result.selection.missing_condition||result.selection.status);
 const review=selectionHandoff&&result.selection.status==='計算済み'&&result.opponent_preview;
 const selected=review?.selected?.selection;
 if(Array.isArray(selected)&&selected.length===3&&new Set(selected).size===3&&
    selected.every((id,i)=>result.roster.includes(id)&&id===result.selection.recommendations?.[0]?.selection?.[i])&&
    review.selected.complete!==false&&Array.isArray(review.comparison)&&review.comparison.length&&
    Array.isArray(review.opponent_patterns)&&review.opponent_patterns.length&&
    review.opponent_patterns.every(row=>Array.isArray(row?.selection)&&row.selection.length===3&&
      new Set(row.selection).size===3&&row.selection.every(id=>result.labels[id])&&Number.isFinite(row.own_relative_floor))){
  const labels=Object.fromEntries(Object.entries(result.labels).map(([k,v])=>[k,v.species]));
  const slots=selected.map(id=>result.roster.indexOf(id));
  const handoff={...selectionHandoff,request:{...selectionHandoff.request,practice_slots:slots}};
  showOpponentPatterns(sel,{review,labels},handoff,'推奨1案');
 }
 $('result').replaceChildren(node('p','キャッシュ再利用 '+result.cache.hits+' / 新規セル '+result.cache.computed+' / '+result.elapsed_seconds+'秒'),
 node('p','未計算: '+result.not_calculated.join('、')));
 const proposed=!!(result.optimization||result.recommendations||result.search||result.lineup_heatmap);
 tab(proposed?'weakness':result.selection.status==='計算済み'?'selection':'weakness',true);
 const target=proposed?$('swapAdvice'):$(currentTab==='selection'?'selectionResult':'weakResult');
 if(!result.quality&&!partyViews.stack.length)requestAnimationFrame(()=>target.scrollIntoView({block:'start',behavior:'smooth'}));
}
function toggleCustomMegaRules(){const custom=$('partyRuleset')?.value==='custom';if($('customMegaRulesWrap'))$('customMegaRulesWrap').hidden=!custom;}
function partyRulePayload(){
 const preset=$('partyRuleset')?.value||'cp1500-lv50';
 if(preset==='cp1500-lv50')return {ruleset:'cp1500-lv50'};
 if(preset==='custom'){
  const cup=($('customCupId')?.value||'').trim()||'custom_cup';
  return {ruleset:'cp1500-lv50',mega_rules:{cup_id:cup,max_megas_in_three:Number($('maxMegasInThree')?.value??1),max_megas_in_six:Number($('maxMegasInSix')?.value??6)}};
 }
 return {ruleset:preset,mega_rules:{cup_id:preset}};
}
function restorePartyRules(ruleset,megaRules){
 const sel=$('partyRuleset');if(!sel)return;
 const hasExplicit=megaRules&&typeof megaRules==='object'&&megaRules.max_megas_in_three!=null;
 const cup=megaRules?.cup_id||(ruleset&&ruleset!=='cp1500-lv50'?ruleset:'');
 if(hasExplicit|| (cup&&!['cp1500-lv50','great_mega','mega_edition'].includes(cup))){
  sel.value='custom';
  if($('customCupId'))$('customCupId').value=cup;
  if($('maxMegasInThree')&&megaRules?.max_megas_in_three!=null)$('maxMegasInThree').value=String(megaRules.max_megas_in_three);
  if($('maxMegasInSix')&&megaRules?.max_megas_in_six!=null)$('maxMegasInSix').value=String(megaRules.max_megas_in_six);
 }else if(cup==='great_mega'||cup==='mega_edition'){
  sel.value=cup;
 }else{
  sel.value='cp1500-lv50';
 }
 toggleCustomMegaRules();
}
$('partyRuleset')?.addEventListener('change',()=>{inputRevision++;toggleCustomMegaRules();});
function partyCalculationRequest(mode,findSwaps=false,autoComplete=false,selectionOpponents=null,qualityIntent=null,savedOnly=false){
 const members=getMon(),lockedSlots=locks();
 const hasVacancy=members.some(p=>!p.species&&!p.raw_name);
 if(mode==='analyze'&&hasVacancy){
  if(qualityIntent==='individuals'||qualityIntent==='replacements')throw Error('比較の前に構築で自分の6体を決めてください');
  mode='build';findSwaps=false;autoComplete=false;
 }
 if(mode==='build')for(const [i,member] of members.entries()){
  if(!member.species&&member.raw_name)throw Error((i+1)+'枠目のポケモン名を確認してください');
  if(!member.species&&lockedSlots.includes(i))throw Error((i+1)+'枠目は未選択のため固定できません');
 }
 if(mode!=='build'){
  try{validatePartyAnalysisMembers(members)}catch(error){
   const i=members.findIndex(m=>!m.species||!catalog[m.species]);
   const field=$('members').children[i]?.querySelector('[data-field=species]');
   if(field)throw partyFieldFailure(field,error.message);
   throw error;
  }
 }
 const request={mode,members,locked_slots:lockedSlots,meta_preset_id:$('meta').value,meta_sha256:metaItems.find(x=>x.id===$('meta').value)?.sha256,group_weights:mode==='strategy'||savedOnly?{}:getWeights(),...partyRulePayload(),strategy_refinement:$('strategyRefinement').checked};
 if(findSwaps||autoComplete)request.candidate_pool=partyRosterRows('pool');
 if(findSwaps)request.auto_replacements=true;
 if(autoComplete)request.auto_complete=true;
 if(mode==='build'){
  request.build_source=$('partyBuildSource').value;
  request.candidate_pool=request.build_source==='theory'?partyRosterRows('pool'):[];
  request.complete_partial=true;
 }
 if(mode==='build'||mode==='analyze'){
  request.completion_heatmap=true;
  request.quality=partyQualityOptions(mode==='build'?'build':qualityIntent);
  if(mode==='analyze'&&request.quality.source==='theory')request.quality.pool=partyRosterRows('pool');
  const enemy=partyRosterRows('enemy');if(enemy.length===6)request.opponents=enemy;
 }
 if(mode==='select')request.opponents=selectionOpponents??partyRosterRows('enemy');
 if(mode==='strategy'){request.opponents=partyRosterRows('strategyEnemy');request.strategy=getStrategy()}
 if(mode!=='strategy'){request.opponent_uncertainty=$('opponentUncertainty').checked;
  if(request.opponent_uncertainty)request.opponent_hypotheses=partyRosterRows('hypotheses');}
 return request;
}
let startPending=false,cancelRequestedJob=null;
async function run(mode,findSwaps=false,autoComplete=false,practiceSlots=null,practiceOpponents=null,registeredSource=null,qualityIntent=null,resuming=false,practiceThinking=null){
 if(mode!=='future'&&mode!=='spectator')await flushMetaWeights();
 function getRequest(){
  if(mode==='field'||mode==='future'){
   const r=fieldRequest(mode,practiceThinking?.stock);
   if(practiceThinking?.change)r.comparison_members=practiceThinking.plan.roster.map(k=>qualityCard(practiceThinking.change.result.labels[k]));
   return r;
  }
  if(mode==='spectator'){
   const members=practiceThinking?.spectatorMembers??getMon();validatePartyAnalysisMembers(members);
   const opponents=registeredSource?aiSpectatorRegisteredRows(registeredSource,registeredSelectionOpponents(registeredSource)):practiceOpponents??partyRosterRows('enemy');
   const payload=aiSpectatorRequest(members,opponents,partyRulePayload());
   if(practiceThinking?.fixedSlots)payload.fixed_slots=practiceThinking.fixedSlots;
   return payload;
  }
  if(mode==='practice_draw'){
   const members=getMon();validatePartyAnalysisMembers(members);
   return {mode,members,opponent_mode:$('practiceOpponentMode').value,...partyRulePayload()};
  }
  // Only the explicit registered-roster action bypasses the independent enemy draft.
  const exactRegistered=registeredSource?registeredSelectionOpponents(registeredSource):null;
  const request=partyCalculationRequest(mode,findSwaps,autoComplete,exactRegistered,qualityIntent);
  if(mode==='analyze'&&request.mode==='analyze'&&qualityIntent==='current'&&request.ruleset==='cp1500-lv50'&&!request.opponent_hypotheses?.length){
   request.workspace_analysis=true;
  }
  if(request.workspace_analysis&&!request.opponents&&partyRosterRows('enemy').length)
   throw Error('相手を指定する場合は「相手・選出」で6体を入力してください。');
  if(practiceSlots)request.practice_slots=practiceSlots;
  if(mode==='select'&&registeredSource?.reviewedMatch?.ref)request.pattern_match=registeredSource.reviewedMatch.ref;
  if(practiceOpponents)request.opponents=practiceOpponents;
  return request;
 }
 const request=getRequest(),submitted=JSON.stringify(request);
 if(!request.fixed_slots)closeWinningLines();
 if(mode!=='spectator')$('partyFieldResult').replaceChildren();
 let qualityProgressKey;
 const submittedRevision=inputRevision;
 function inputsStillMatch(){try{return submittedRevision===inputRevision&&submitted===JSON.stringify(getRequest())&&(!practiceThinking||practiceThinking.selectionUnchanged())}catch(_){return false}}
 const actualMode=request.mode;
 if(mode!=='spectator'&&!resuming&&!practiceThinking?.change&&!practiceThinking?.stock)clearQualityResult();
 if(request.quality&&!practiceThinking?.change&&!practiceThinking?.stock)partyBegin(request);
 const modeTitle=request.fixed_slots?'指定した3体で勝ち筋を比較中':request.spectator?'AI同士の選出・対戦を計算中':request.strategic_preview?'補完・先発・後続を検証中':actualMode==='practice_draw'?'相手6体を抽選中':actualMode==='strategy'?'詳細戦略を計算中':actualMode==='build'?'候補から6体を構築中':actualMode==='select'?'選出を比較中':autoComplete?'自動補完を実行中':findSwaps?'入れ替え候補を探索中':'パーティを分析中';
 const {job_id:job}=await api('party/start',request);activeJob=job;$('cancel').disabled=false;$('analyze').disabled=true;status('計算中...');
 dockStart(modeTitle,'準備しています…',true);
 for(;;){await new Promise(resolve=>setTimeout(resolve,2000));const s=await partyReadStatus(job);
 if((mode==='select'||request.quality)&&s.job_id!==job)throw Error('選出の受付番号が一致しません。比較し直してください。');
 if(s.status==='running'&&s.static_result&&cancelRequestedJob!==job&&inputsStillMatch()){
  const q=s.static_result.quality,key=q?.counts?[q.executed,q.cached,q.counts.completed].join('/'):'static';
  if(key!==qualityProgressKey){
   if(!qualityProgressKey)tab(actualMode==='build'?'compose':'weakness',true);
   if(q?.counts)renderPartyQuality(s.static_result,inputsStillMatch);
   else if(!resuming)previewStaticParty(s.static_result);
   qualityProgressKey=key;
  }
 }
 if(s.status==='done'){if(cancelRequestedJob===job){if(mode!=='spectator')clearQualityResult();const msg='計算結果は反映しません。';status(msg,'warning');dockFinish(false,'中止要求済み',msg);}else if(!inputsStillMatch()){if(mode!=='spectator')clearQualityResult();const msg='計算中に入力が変更されました。以前の入力の結果は表示しません。再計算してください。';status(msg,'warning');dockFinish(false,'入力変更のため破棄',msg);}else{
 if(request.spectator){
  if(s.result.kind!=='ai_spectator')throw Error('観戦の結果形式が不正です。');
  const replayContext={request,inputsStillMatch,detached:true,verifyReview:registeredSource?.reviewedMatch?.verify};
  if(request.fixed_slots)showWinningLines(s.result,replayContext);
  else showAiSpectator(s.result,replayContext);
  const msg='AI対AIの試算。実戦勝率ではありません。';status(msg);dockFinish(true,'観戦準備完了',msg);$('calcDock').hidden=true;break;
 }
 if(request.quality){
  rememberPartyStockResult(s.result,request,inputsStillMatch,job);
  partyReceive(s.result,request,inputsStillMatch,practiceThinking,job);
 }
 if(s.result.kind==='strategic_preview'){
 fieldResult(s.result,inputsStillMatch,practiceThinking);
 if(!practiceThinking?.stock)partyFieldReady(s.result);
 if(practiceThinking?.change){
  const ctx=practiceThinking.change;
  ctx.scenario={result:s.result,plan:practiceThinking.plan,still:inputsStillMatch};
  partyViews.change=ctx;tab('weakness',true);if(!partyViews.stack.length)window.scrollTo(0,0);
 }else if(practiceThinking?.stock&&!partyViews.stack.length){
  partyOpenStock();
 }
 const pending=s.result.fields.reduce((n,f)=>n+(f.trials?.pending||0),0);
 const note=pending?'計算の続きがあります。結果欄から再開できます。':s.result.aggregate.complete===false?'時計終了や未計算を含むため、総合判定は保留です。':'補完と選出を比較しました。';
 status(note,pending||s.result.aggregate.complete===false?'warning':'normal');dockFinish(true,pending?'途中結果':'比較完了',note);
 // The result itself has a live summary. Keep the mobile practice controls
 // visible and do not show a full progress bar for a partial calculation.
 $('calcDock').hidden=true;break;
 }else if(s.result.kind==='practice_opponent'){
 const composition=selectionCompositionKey(s.result.opponents);
 const differentBand=practiceThinking?.expectedBand&&practiceThinking.expectedBand!==s.result.band;
 if(!composition||differentBand||(practiceThinking?.lastComposition===composition)){
  const msg=differentBand?'前と同じ難度の別編成を引けませんでした。前の結果を残しました。':composition?'同じ6種・形態でした。前の結果を残しました。':'相手の編成を確認できません。前の結果を残しました。';
  status(msg,'warning');dockFinish(false,'別編成なし',msg);break;
 }
 if(!openSelectionPractice(s.result.opponents,s.result.band,true,null,request.opponent_mode)){
  const msg=$('status').textContent||'選出練習を開けませんでした。';
  dockFinish(false,'練習を開けません',msg);break;
 }
 }else if(s.result.kind==='strategy')showStrategy(s.result);else if(s.result.kind==='selection_practice')showSelectOnlyPractice(s.result,{job,request,inputsStillMatch,verifyReview:registeredSource?.reviewedMatch?.verify},practiceThinking);else if(s.result.kind==='owned_build_unavailable'||(!isCompleteBuildReport(s.result)&&(s.result.search?.source==='confirmed_inventory'||s.result.search?.reference_only===true)))showOwnedBuildProposal(s.result,inputsStillMatch,mode);else show(s.result,{selectionHandoff:{job,request,inputsStillMatch,verifyReview:registeredSource?.reviewedMatch?.verify}});if(request.quality){tab(actualMode==='build'?'compose':'weakness',true);renderPartyQuality(s.result,inputsStillMatch,()=>wrap(mode,findSwaps,autoComplete,practiceSlots,practiceOpponents,registeredSource,qualityIntent,true));partyShowResult(s.result,request,inputsStillMatch);}const msg=s.result.kind==='practice_opponent'?'相手6体が決まりました。':s.result.kind==='owned_build_unavailable'?'保有条件で完成できない理由を表示しました。':'計算完了。実戦勝率ではありません。';status(msg);dockFinish(true,'計算完了',msg);
 if(s.result.workspace||s.result.quality?.plans?.length)$('calcDock').classList.add('inline-result');
 }break}
 if(s.status==='error'||s.status==='cancelled'){if(mode!=='spectator')clearQualityResult();const msg=s.message||s.status;status(msg,s.status==='cancelled'?'warning':'error');dockFinish(false,s.status==='cancelled'?'計算を中止しました':'計算エラー',msg);break}
 const etaTxt=typeof s.eta_seconds==='number'&&s.eta_seconds>0?' / 残り約'+fmtDur(s.eta_seconds):'';
 status('計算中 '+(s.progress||0)+'% / '+(s.message||'')+etaTxt);
 dockUpdate({progress:s.progress,etaSeconds:s.eta_seconds,message:s.message||'対面を計算しています'});}
 activeJob=null;$('cancel').disabled=true;$('analyze').disabled=false;
}
async function wrap(mode,findSwaps=false,autoComplete=false,practiceSlots=null,practiceOpponents=null,registeredSource=null,qualityIntent=null,resuming=false,practiceThinking=null){
 if(startPending||activeJob)return;
 startPending=true;$('analyze').disabled=true;
 try{await run(mode,findSwaps,autoComplete,practiceSlots,practiceOpponents,registeredSource,qualityIntent,resuming,practiceThinking)}
 catch(e){if(e.partyField)revealPartyFieldError(e);
  else if(e.status===401)partyReconnectStart();
  else{status(e.message,'error');dockFinish(false,'計算エラー',e.message)}}
 finally{startPending=false;activeJob=null;cancelRequestedJob=null;$('cancel').disabled=true;$('analyze').disabled=false;}
}
$('analyze').onclick=()=>{if(currentTab==='strategy'){strategyTargets();wrap('strategy');}else wrap('analyze',false,false,null,null,null,'current');};
$('compareIndividuals').onclick=()=>wrap('analyze',false,false,null,null,null,'individuals');
$('compareReplacements').onclick=()=>wrap('analyze',false,false,null,null,null,'replacements');
$('recommend').onclick=()=>wrap('analyze',true);
$('autoComplete').onclick=()=>wrap('analyze',false,true);
$('build').onclick=()=>wrap('build');$('select').onclick=()=>wrap('select');
$('aiSpectatorOpen').onclick=()=>wrap('spectator');
$('winningOpen').onclick=()=>openWinningLines();
$('practiceOpponentMode').onchange=()=>{inputRevision++;$('practicePick').hidden=true;$('practiceReview').replaceChildren();};
$('practiceOpen').onclick=()=>{
 if(activeJob||startPending)return;
 partyAutoSelectedSwap.forgetSelection();
 $('practicePick').hidden=true;
 $('practiceReview').replaceChildren();
 if($('practiceOpponentMode').value!=='manual'){wrap('practice_draw');return;}
 openSelectionPractice(partyRosterRows('enemy'));
};
function registeredSelectionOpponents(source){
 if(!source||typeof getTournamentRegisteredInput!=='function'||source!==getTournamentRegisteredInput()||
     (typeof source.rehearsalStillCurrent==='function'&&!source.rehearsalStillCurrent()))
  throw Error('分析に使う登録編成が変わりました。この相手で選出練習を開き直してください。');
 const rows=source.opponent;
 if(!Array.isArray(rows)||rows.length!==6)throw Error('登録済みの相手が6体揃っていません。');
 const incomplete=rows.flatMap((r,i)=>{
  const p=catalog[r.species], charges=new Set(p?.chargedMoves||[]);
  const charged=charges.has(r.charged1)&&((!r.charged2&&charges.size===1)||(charges.has(r.charged2)&&r.charged2!==r.charged1));
  return p?.fastMoves?.includes(r.fast)&&charged?[]:[(i+1)+'枠目 '+partyDisplay(r.species)];
 });
 if(incomplete.length)throw Error(incomplete.join('、')+' の技構成が未確定です。編成を追加・修正するか、APIなしの分析を利用してください。');
 return rows;
}
function openRegisteredSelectionPractice(source){
 if(activeJob||startPending)return false;
 const opponents=registeredSelectionOpponents(source);
 return openSelectionPractice(opponents,null,false,source);
}
const THINKING_TYPES={normal:['無','ノーマル','#9e9b78'],fire:['炎','ほのお','#e98169'],water:['水','みず','#71baf3'],electric:['電','でんき','#f3d764'],grass:['草','くさ','#78ce85'],ice:['氷','こおり','#84dadd'],fighting:['闘','かくとう','#e8a27e'],poison:['毒','どく','#ce8cdb'],ground:['地','じめん','#d6b77b'],flying:['飛','ひこう','#b8acf1'],psychic:['超','エスパー','#f497bf'],bug:['虫','むし','#bccb72'],rock:['岩','いわ','#cfb56c'],ghost:['霊','ゴースト','#b499d7'],dragon:['竜','ドラゴン','#99a7e9'],dark:['悪','あく','#b49887'],steel:['鋼','はがね','#b4c9d1'],fairy:['妖','フェアリー','#f9aace']};
const THINKING_PLANS=[['direct','軸と補完','軸に強い相手を、残りの2体で受ける。'],['lure','誘い出し','前の2体で対策役を表に出し、残した切り札を通す。'],['other','別の選出','読みが外れても止められる相手と自分の勝ち筋を考える。']];
function thinkingCardTone(card,species){
 const types=(Array.isArray(catalog[species]?.types)?catalog[species].types:[]).filter(x=>Object.hasOwn(THINKING_TYPES,x));
 const chips=node('span',null,'think-types');
 for(const type of types){
  const [glyph,label,color]=THINKING_TYPES[type],chip=node('span',glyph);
  chip.title=label;chip.setAttribute('aria-label',label);chip.style.setProperty('--think-type',color);chips.append(chip);
 }
 if(!types.length)chips.append(node('span','―'));card.append(chips);
}
// Six canonical species/form IDs from the approved catalog, irrespective of slot order or moves.
function selectionCompositionKey(rows){
 if(!Array.isArray(rows)||rows.length!==6)return null;
 const ids=rows.map(r=>r?.species);
 if(ids.some(id=>typeof id!=='string'||!Object.hasOwn(catalog,id)))return null;
 return JSON.stringify(ids.sort());
}
const SELECTION_REFLECTIONS={
 missed_backline:'裏の切り札を見落とした',overcommitted:'本命に寄せすぎた',no_win_plan:'自分の勝ち筋を通せなかった',
 lured:'誘い出しに対応しづらかった',shared_weakness:'共通の弱点に対応しづらかった'
};
function selectionReflectionContext(members,rules){
 const fields=m=>({species:m.species,fast:m.fast||null,charged1:m.charged1||null,charged2:m.charged2||null});
 return {own:members.map(fields),ruleset:rules,stats:members.map(m=>[m.atk??null,m.def??null,m.hp??null,m.level_override??null])};
}
function reviewSelectionReflection(parent,handoff){
 const request=handoff?.request;
 if(!request||request.members?.length!==6||request.opponents?.length!==6||request.practice_slots?.length!==3)return;
 const fields=m=>({species:m.species,fast:m.fast||null,charged1:m.charged1||null,charged2:m.charged2||null});
 const wrap=node('details'),feedback=node('p'),select=node('select');
 const label=node('label','今回見直したい判断');
 label.append(select);
 select.append(new Option('選んでください',''),...Object.entries(SELECTION_REFLECTIONS).map(([id,title])=>new Option(title,id)));
 const save=node('button','練習の振り返りを保存');
 save.type='button';save.disabled=true;
 select.onchange=()=>{save.disabled=!select.value;};
 const attempts=new Map();
 feedback.setAttribute('role','status');
 save.onclick=async()=>{
  if(!handoff.inputsStillMatch()||!select.value)return;
  save.disabled=select.disabled=true;
  try{
   const id=attempts.get(select.value)||crypto.randomUUID().replaceAll('-','');
   attempts.set(select.value,id);
   const {counts}=await api('tournament-analysis',{operation:'save-selection-reflection',id,reason:select.value,
    ...selectionReflectionContext(request.members,request.ruleset),picks:request.practice_slots,opponents:request.opponents.map(fields)});
   feedback.textContent='保存済み。この編成・ルールで同じ判断を振り返った回数 '+counts[select.value]+'件。';
  }catch(e){
   feedback.textContent='保存を確認できません。選んだ項目を保持しました。';
   save.disabled=select.disabled=false;
  }
 };
 wrap.append(node('summary','苦手の振り返り'),node('p','気になった判断を自分で記録できます。'),label,save,feedback);
 parent.append(wrap);
}
function openSelectionPractice(opponents,band=null,drawn=false,registeredSource=null,requestedMode=null){
 try {
  if(!Array.isArray(opponents)||opponents.length!==6)throw Error('相手6体を入力してください');
  const selectionInputs=()=>partyCalculationRequest('select',false,false,registeredSource?registeredSelectionOpponents(registeredSource):drawn?opponents:null);
  const initial=JSON.stringify(selectionInputs()), initialRevision=inputRevision, members=getMon();
  if(members.length!==6)throw Error('自分の6体を入力してください');
  const picked=[];
  let mode='challenge',step=2,axis=null,ownAxis=null,plan=null,hint=false,running=false;
  $('practiceReview').replaceChildren();$('selectionResult').replaceChildren();
  const pane=$('practicePick');pane.hidden=false;pane.replaceChildren(node('h3','6→3 選出思考練習'));
  const context=node('p',requestedMode==='field'?'補完比較で選んだ相手6体':registeredSource?'登録済みの編成':drawn?((({hard:'自分が不利（苦手）',even:'拮抗',easy:'自分が有利'})[band]||'ランダム')+'で引いた編成'):'入力した相手編成');
  if(band)context.append(document.createTextNode('。見せ合い相性の目安で、選出・交代で変わります。'));
  if(requestedMode==='hard')context.append(document.createTextNode(' 過去の苦手傾向ではなく、今の6体との計算上の相性で出題しています。'));
  if(!registeredSource)context.append(document.createTextNode(' 実際の大会選出は記録なし。'));
  const modeBar=node('div',null,'think-modes'),stepBar=node('ol',null,'think-steps');
  modeBar.setAttribute('role','group');modeBar.setAttribute('aria-label','練習モード');
  const mkButton=(label,action)=>{
   const b=node('button',label);b.type='button';b.onclick=action;return b;
  };
  const changeMode=value=>{if(mode!==value&&$('practiceReview').firstElementChild){$('practiceReview').replaceChildren();partyAutoSelectedSwap.forgetSelection();}mode=value;step=value==='learn'?0:2;hint=false;refresh();};
  const challenge=mkButton('実戦モード',()=>changeMode('challenge')),learn=mkButton('学習モード',()=>changeMode('learn'));
  modeBar.append(challenge,learn);
  for(const title of ['相手の軸','裏の狙い','自分の3体','振り返り'])stepBar.append(node('li',title));
  const inline=node('p',null,'think-feedback');inline.setAttribute('role','status');
  const instruction=node('p',null,'think-step-text'), tip=node('div',null,'think-tip');
  const enemyBlock=node('div',null,'think-board'), ownBlock=node('div',null,'think-board');
  const enemyList=node('div',null,'think-grid'),controls=node('div',null,'tools think-grid');
  enemyBlock.append(node('h4','相手の6体'),enemyList);
  ownBlock.append(node('h4','自分の6体'),controls);
  const makeCards=(rows,parent,side)=>rows.map((row,i)=>{
   const name=partyDisplay(row.species), btn=mkButton(null,()=>{
    inline.textContent='';
    if($('practiceReview').firstElementChild){$('practiceReview').replaceChildren();partyAutoSelectedSwap.forgetSelection();}
    if(side==='enemy'){if(mode==='learn'&&step===0)axis=axis===i?null:i;}
    else if(mode==='learn'&&step===0)ownAxis=ownAxis===i?null:i;
    else if(step===2){
     const pos=picked.indexOf(i);if(pos>=0)picked.splice(pos,1);else if(picked.length<3)picked.push(i);
    }
    refresh();
   });
   btn.className='think-card'; btn.setAttribute('aria-label',name);
   const marker=node('span',null,'think-marker');marker.setAttribute('aria-hidden','true');
   thinkingCardTone(btn,row.species);btn.append(node('span',name,'think-name'),marker);parent.append(btn);
   return {btn,marker};
  });
  const enemyCards=makeCards(opponents,enemyList,'enemy'), ownCards=makeCards(members,controls,'own');
  const slots=node('div',null,'think-roles'),summary=node('p'),plans=node('div',null,'think-plans'),route=node('div',null,'think-tip');
  summary.setAttribute('aria-live','polite');
  const planButtons=THINKING_PLANS.map(([id,name])=>mkButton(name,()=>{if($('practiceReview').firstElementChild){$('practiceReview').replaceChildren();partyAutoSelectedSwap.forgetSelection();}plan=plan===id?null:id;refresh();}));
  const planChoices=node('div',null,'think-modes');planChoices.append(...planButtons);
  plans.append(node('h4','相手は軸をどう通す？'),planChoices,route);
  const nav=node('div',null,'think-modes');
  const back=mkButton('戻る',()=>{step--;hint=false;refresh();}),
   skip=mkButton('選出へスキップ',()=>{step=2;hint=false;refresh();}),
   next=mkButton('',()=>{step++;hint=false;refresh();}),
   showHint=mkButton('ヒントを見る',()=>{hint=!hint;refresh();});
  const submit=mkButton('選出を確定して振り返る',async()=>{
   if(activeJob||startPending||picked.length!==3||submit.disabled)return;
   try{
    if(initialRevision!==inputRevision||initial!==JSON.stringify(selectionInputs()))throw Error('編成が変更されました。選出練習を開き直してください。');
    running=true;inline.textContent='同じ条件で選出を比較しています。';refresh();
    const captured=JSON.stringify([mode,picked,axis,ownAxis,plan]);
    const practiceThinking={selectionUnchanged:()=>pane.contains(submit)&&captured===JSON.stringify([mode,picked,axis,ownAxis,plan]),mode,axis:mode==='learn'?opponents[axis]?.species:null,
     ownAxis:mode==='learn'?members[ownAxis]?.species:null,plan:mode==='learn'?plan:null,
     // Read the bound registry history only in the after-submit view.
     registeredSource,again:()=>openSelectionPractice(opponents,band,drawn,registeredSource,requestedMode),
     nextDraw:drawn&&requestedMode&&requestedMode!=='field'&&selectionCompositionKey(opponents)?()=>wrap('practice_draw',false,false,null,null,null,null,true,
       {lastComposition:selectionCompositionKey(opponents),expectedBand:requestedMode==='random'?null:band,selectionUnchanged:()=>pane.contains(submit)&&
         captured===JSON.stringify([mode,picked,axis,ownAxis,plan])&&$('practiceOpponentMode').value===requestedMode}):null};
    await wrap('select',false,false,[...picked],drawn?opponents:null,registeredSource,null,false,practiceThinking);
    inline.textContent=$('practiceReview').firstElementChild?'':$('status').textContent||'比較できませんでした。選出を残しました。';
   }catch(e){inline.textContent=e.message;status(e.message);}
   finally{running=false;refresh();}
  });
  nav.append(back,skip,next,showHint);
  const refresh=()=>{
   const learning=mode==='learn',pick=step===2;
   challenge.setAttribute('aria-pressed',String(!learning));learn.setAttribute('aria-pressed',String(learning));
   challenge.disabled=learn.disabled=running;stepBar.hidden=!learning;
   const stepShown=pick&&$('practiceReview').firstElementChild?3:step;
   [...stepBar.children].forEach((item,i)=>{
    item.toggleAttribute('data-past',i<stepShown);
    if(i===stepShown)item.setAttribute('aria-current','step');else item.removeAttribute('aria-current');
   });
   instruction.textContent=!learning?'相手の6体を見て、先発から3体を選びます。確定するまで相手の記録やヒントは表示しません。':
    ['相手が通したい軸と、自分が通したい軸を各1体タップ（任意）。',
     '軸と補完、誘い出し、別の選出のどれを警戒するか考えます。',
     '本命を止める役と控えの対応を考えて、先発から順に3体選びます。'][step];
   enemyCards.forEach(({btn,marker},i)=>{
    const selectable=learning&&step===0;
    btn.disabled=!selectable||running;btn.setAttribute('aria-pressed',String(learning&&axis===i));
    marker.textContent=learning&&axis===i?'軸':'';
   });
   ownCards.forEach(({btn,marker},i)=>{
    const order=picked.indexOf(i), hypotheses=learning&&step===0;
    btn.disabled=running||(!pick&&!hypotheses)||(pick&&picked.length===3&&order<0);
    btn.setAttribute('aria-pressed',String((learning&&ownAxis===i)||order>=0));
    marker.textContent=order>=0?String(order+1):learning&&ownAxis===i?'軸':'';
   });
   const name=axis===null?'相手の軸':partyDisplay(opponents[axis].species);
   const ours=ownAxis===null?'自分の勝ち筋':partyDisplay(members[ownAxis].species);
   plans.hidden=!learning||step!==1;
   planButtons.forEach((b,i)=>{b.disabled=running;b.setAttribute('aria-pressed',String(THINKING_PLANS[i][0]===plan));});
   route.replaceChildren();
   const routeText=plan==='lure'?['誘い役①','誘い役②',name+'（切り札）']:plan==='direct'?[name,'補完①','補完②']:plan==='other'?['別の先発','別の控え','別の軸']:null;
   if(routeText)route.append(node('strong',routeText.join(' → ')),node('p',THINKING_PLANS.find(row=>row[0]===plan)[2]+' 実際にその順で出すとは限りません。'));
   route.hidden=!routeText;
   const sharedType=axis===null?null:(catalog[opponents[axis].species]?.types||[]).find(type=>
    Object.hasOwn(THINKING_TYPES,type)&&opponents.some((m,i)=>i!==axis&&catalog[m.species]?.types?.includes(type)));
   const overlap=sharedType?opponents.filter((m,i)=>i!==axis&&catalog[m.species]?.types?.includes(sharedType))
    .map(m=>partyDisplay(m.species)).join('・'):null;
   tip.hidden=!learning||!hint;
   tip.replaceChildren(node('strong',['🎯 相手と自分の軸','⚠ 裏の狙い','↔ 読み外しにも備える'][step]),node('p',[
    name+'は誰に止められますか。'+ours+'を通すのに邪魔になる相手も見てみます。',
    name+'を先発にするとは限りません。こちらの対策を前の2体で誘うなら、その代役を残せますか。',
    name+'と別の先発を想定し、'+ours+'をあきらめなくてよい並びを考えます。対策役が1体だけになっていないか確認します。'][step]));
   if(overlap&&(step===1||step===2))tip.append(node('p',name+'と同じ'+THINKING_TYPES[sharedType][1]+'タイプを持つ '+overlap+
    ' にも注意。タイプが同じだけでは相性や相手の戦術は決まりません。'));
   summary.hidden=slots.hidden=!pick;
   summary.textContent=picked.length+'/3体を選択。もう一度タップすると解除。';
   slots.replaceChildren(...['先発','控え①','控え②'].map((role,i)=>{
    const card=node('div',null,'think-slot');card.append(node('small',role),node('strong',picked[i]===undefined?'―':partyDisplay(members[picked[i]].species)));return card;
   }));
   next.hidden=!learning||pick;next.textContent=step===0?'次へ：裏の狙い':'次へ：自分の選出';
   next.disabled=running;back.hidden=!learning||step===0;back.disabled=running;
   skip.hidden=!learning||pick;skip.disabled=running;showHint.hidden=!learning;showHint.disabled=running;
   showHint.textContent=hint?'ヒントを閉じる':'ヒントを見る';showHint.setAttribute('aria-expanded',String(hint));
   submit.hidden=!pick;submit.disabled=running||picked.length!==3;
  };
  const watch=mkButton('この6体でAI対AIを観戦',()=>{
   if(activeJob||startPending||running)return;
   try{
    if(initialRevision!==inputRevision||initial!==JSON.stringify(selectionInputs()))throw Error('編成が変更されました。選出練習を開き直してください。');
    // This is a separate hypothetical match, never opening historical picks.
    void wrap('spectator',false,false,null,drawn?opponents:null,registeredSource,null,false,{selectionUnchanged:()=>pane.contains(watch)});
   }catch(error){inline.textContent=error.message;}
  });
  // Keep the primary practice submission independent from the optional replay action.
  const watchActions=node('div',null,'think-spectator-actions');
  watchActions.append(watch,winningButton('この6体で勝ち筋を比較',()=>{
   const fixed=JSON.stringify(picked);
   openWinningLines({source:registeredSource,opponents:drawn?opponents:null,picked,
    current:()=>!pane.hidden&&pane.contains(watch)&&initialRevision===inputRevision&&
     initial===JSON.stringify(selectionInputs())&&fixed===JSON.stringify(picked)});
  }));
  pane.append(context,modeBar,stepBar,instruction,tip,enemyBlock,plans,ownBlock,summary,slots,nav,submit,inline,watchActions);
  if(requestedMode==='hard'){
   void api('tournament-analysis',{operation:'list-selection-reflections',
    ...selectionReflectionContext(members,$('partyRuleset').value)}).then(({counts})=>{
    if(!instruction.isConnected||initialRevision!==inputRevision)return;
    const ranked=Object.entries(counts).filter(([id,n])=>Object.hasOwn(SELECTION_REFLECTIONS,id)&&Number.isInteger(n)&&n>0)
      .sort((a,b)=>b[1]-a[1]);
    if(!ranked.length)return;
    const [focus,n]=ranked[0];
    const note=node('p','この編成・ルールの振り返りから優先して確認　'+SELECTION_REFLECTIONS[focus]+'（'+n+'件）。');
    context.after(note);
    if(mode==='learn'&&step===0){plan=focus==='lured'||focus==='missed_backline'?'lure':focus==='no_win_plan'?'direct':'other';refresh();}
   }).catch(()=>{});
  }
  refresh();return true;
 }catch(e){status(e.message);return false;}
}
function selectPracticeGroups(patterns){
 const grouped=new Map(), value=row=>Number.isFinite(row.own_relative_floor)?row.own_relative_floor:null;
 const byDanger=(a,b)=>(a===null)-(b===null)||(a??0)-(b??0);
 for(const row of patterns){
  const members=row.selection.slice().sort(), key=JSON.stringify(members), lead=row.selection[0];
  if(!grouped.has(key))grouped.set(key,{members,byLead:new Map()});
  const leads=grouped.get(key).byLead, previous=leads.get(lead);
  if(!previous)leads.set(lead,{...row,own_relative_floor:value(row)});
  else if(previous.own_relative_floor!==value(row))previous.own_relative_floor=null;
 }
 const groups=Array.from(grouped.values(),group=>{
  const leads=Array.from(group.byLead.values()).sort((a,b)=>byDanger(value(a),value(b))||
    a.selection[0].localeCompare(b.selection[0]));
  const floor=leads.length===3&&leads.every(row=>value(row)!==null)?value(leads[0]):null;
  return {members:group.members, leads, floor};
 });
 return groups.sort((a,b)=>byDanger(a.floor,b.floor));
}
function selectPracticeDetails(title,fill){
 const panel=node('details');
 panel.append(node('summary',title));
 panel.addEventListener('toggle',function openOnce(){
  if(!panel.open)return;
  panel.removeEventListener('toggle',openOnce);fill(panel);
 });
 return panel;
}
const SELECT_PRACTICE_TRANSFER='pvpoke-select-practice-transfer-v1';
const SELECT_PRACTICE_FIELDS=['species','fast','charged1','charged2','atk','def','hp','level_override'];
function selectionPracticeQuickRequest(request,result,ownOrder,enemyOrder){
 if(request?.ruleset!=='cp1500-lv50'||request.mega_rules!=null||result.review.kind!=='static_relative_comparison')return null;
 const {members,opponents,practice_slots:slots}=request,review=result.review;
 if(members?.length!==6||opponents?.length!==6||slots?.length!==3||
    new Set(slots).size!==3||slots.some(i=>!Number.isInteger(i)||i<0||i>5))return null;
 const key=ids=>JSON.stringify(ids);
 if(ownOrder?.length!==3||enemyOrder?.length!==3||new Set(ownOrder).size!==3||new Set(enemyOrder).size!==3||
    !review.opponent_patterns.some(row=>key(row.selection)===key(enemyOrder)&&Number.isFinite(row.own_relative_floor)))return null;
 const chosen=slots.map(i=>members[i]);
 if(chosen.some((row,i)=>row?.species!==result.labels[review.selected.selection[i]]))return null;
 const lookup=(ids,rows)=>ids.map(id=>{
  const matches=rows.filter(row=>row.species===result.labels[id]);
  return matches.length===1?matches[0]:null;
 });
 const isChosen=key(ownOrder)===key(review.selected.selection);
 if(!isChosen&&!review.alternatives.some(row=>key(row.selection)===key(ownOrder)&&row.complete))return null;
 const own=isChosen?chosen:lookup(ownOrder,members),opponent=lookup(enemyOrder,opponents);
 if([...own,...opponent].some(row=>!row||row.mega_level!=null||row.charged3||
    SELECT_PRACTICE_FIELDS.slice(0,3).some(k=>typeof row[k]!=='string'||!row[k])||
    (!row.charged2&&!(new Set(catalog[row.species]?.chargedMoves||[]).size===1&&
      catalog[row.species].chargedMoves.includes(row.charged1)))))return null;
 const project=row=>Object.fromEntries(SELECT_PRACTICE_FIELDS.filter(k=>k==='charged2'||row[k]!=null).map(k=>[k,row[k]??'']));
 return {quick_three:true,own_members:own.map(project),opponent_members:opponent.map(project)};
}
function selectionPracticeLaunchButton(pane,label,handoff,result,own,enemy){
 if(!handoff)return null;
 const payload=selectionPracticeQuickRequest(handoff.request,result,own,enemy);
 return payload?selectionPracticeLaunchPayload(pane,label,handoff,payload):null;
}
function selectionPracticeHasExactStats(payload){
 return [...payload.own_members,...payload.opponent_members].every(row=>
   ['atk','def','hp'].every(k=>Number.isInteger(row[k])&&row[k]>=0&&row[k]<=15)&&
   Number.isFinite(row.level_override)&&row.level_override>=1&&row.level_override<=50&&Number.isInteger(row.level_override*2));
}
function appendReviewedSwitchSetup(pane,handoff,payload){
 const details=node('details');
 details.id='reviewSwitchStats';
 details.addEventListener('input',event=>event.stopPropagation());
 details.addEventListener('change',event=>event.stopPropagation());
 details.append(node('summary','交代練習の個体条件を入力'),
  node('p','記録にない個体値・レベルを練習用に指定します。仮想局面のみに使い、試合記録やAI分析には反映しません。'));
 const fields=[];
 const columns=[['atk','攻撃IV',0,15,1],['def','防御IV',0,15,1],
  ['hp','HP IV',0,15,1],['level_override','PL',1,50,.5]];
 for(const [side,label] of [['own_members','自分'],['opponent_members','相手']]){
  payload[side].forEach((row,i)=>{
   const missing=columns.filter(([stat,,min,max,step])=>
    !(typeof row[stat]==='number'&&row[stat]>=min&&row[stat]<=max&&Number.isInteger(row[stat]/step)));
   if(!missing.length)return;
   const box=node('fieldset'),inputs=node('div',null,'think-modes');
   box.append(node('legend',label+' '+(i===0?'先発':'控え'+i)+' '+partyDisplay(row.species)),inputs);
   for(const [stat,name,min,max,step] of missing){
    const field=node('label',name+' '), input=node('input');
    input.type='number';input.min=min;input.max=max;input.step=step;input.required=true;
    input.style.width='5rem';input.autocomplete='off';input.dataset.species=row.species;input.dataset.stat=stat;
    field.append(input);inputs.append(field);fields.push({side,i,stat,input});
   }
   details.append(box);
  });
 }
 const resolve=()=>{
  const next={quick_three:true,own_members:payload.own_members.map(row=>({...row})),
   opponent_members:payload.opponent_members.map(row=>({...row}))};
  for(const {side,i,stat,input} of fields){
   if(!input.reportValidity())return null;
   next[side][i][stat]=input.valueAsNumber;
  }
  return selectionPracticeHasExactStats(next)?next:null;
 };
 const open=selectionPracticeLaunchPayload(pane,'この個体条件で交代練習を開く',handoff,resolve,()=>true,null,'switch-opening');
 if(open){details.append(open);pane.append(details);}
}
function selectionPracticeTarget(){
 return [...document.querySelectorAll('nav a')].find(a=>a.getAttribute('href')==='/app/team-battle');
}
function selectionPracticeLaunchPayload(pane,label,handoff,payload,still=()=>true,savedSource=null,intent=null){
 const reportError=handoff.onError||status;
 const battle=selectionPracticeTarget();
 if(!battle)return null;
 const button=node('button',label);button.type='button';
 button.onclick=async()=>{
  if(!pane.contains(button)||!handoff.inputsStillMatch()||!still()){
   reportError('対戦条件が変更されました。選出の振り返りをやり直してください。');return;
  }
  try{
   const transfer=typeof payload==='function'?payload():payload;
   if(!transfer)return;
   if(handoff.verifyReview){
    button.disabled=true;
    await handoff.verifyReview();
    if(!pane.contains(button)||!handoff.inputsStillMatch()||!still())throw Error('試合または編成が変わりました。');
   }
   if(savedSource){
    button.disabled=true;
    await savedSource.confirm();
    if(!pane.contains(button)||!handoff.inputsStillMatch()||!still())throw Error('対戦条件が変更されました。比較し直してください。');
   }
   const target=new URL(battle.href,location.href);
   if(target.origin!==location.origin||target.pathname!=='/app/team-battle')return;
   const nonce=crypto.randomUUID(),saved=savedBattleSnapshot;
   const source=handoff.detached?null:savedSource?savedSource.ref:saved&&partyId===saved.id&&revision===saved.revision&&partyBattleState()===saved.state
     ?{id:saved.id,revision:saved.revision}:null;
   sessionStorage.setItem(SELECT_PRACTICE_TRANSFER,JSON.stringify({nonce,at:Date.now(),source,payload:transfer,...(intent?{intent}:{})}));
   target.search='';target.hash=new URLSearchParams({'selection-practice':nonce}).toString();
   location.assign(target.href);
  }catch(error){reportError((handoff.verifyReview||savedSource)&&[404,409].includes(error.status)?'試合が更新されています。振り返りを開き直してください。':savedSource?error.message:'練習の編成を渡せませんでした。現在の選出は変更していません。');}
  finally{if(savedSource||handoff.verifyReview)button.disabled=false;}
 };
 return button;
}
const PAIR_POLICY_LABELS={
 'native-standard-both-v1':'標準CPU同士',
 'native-self-hold-first-charge-once-v1':'自分だけ最初のゲージ技を1回温存'
};
const PAIR_OUTCOMES={self_ko_win:'勝ち',opponent_ko_win:'負け',simultaneous_ko:'同時KO'};
function continuityCards(rows){
 if(!Array.isArray(rows)||rows.length!==3||new Set(rows.map(row=>row?.species)).size!==3||
    rows.some(row=>!row||row.mega_level!=null||row.charged3||
    SELECT_PRACTICE_FIELDS.slice(0,3).some(k=>typeof row[k]!=='string'||!row[k])||
    (!row.charged2&&!(new Set(catalog[row.species]?.chargedMoves||[]).size===1&&
      catalog[row.species].chargedMoves.includes(row.charged1)))))return null;
 return rows.map(row=>Object.fromEntries(SELECT_PRACTICE_FIELDS.filter(k=>k==='charged2'||row[k]!=null).map(k=>[k,row[k]??''])));
}
function verifyContinuityReply(reply,request){
 if(reply?.comparison!=='fixed_native_scenarios_not_probability'||reply.practice_start!=='from_full_health'||
    reply.policy!==request.policy||reply.ruleset_id!==request.ruleset_id||!(/^[a-f0-9]{64}$/).test(reply.condition_key))return null;
 const expected=request.candidates.flatMap(own=>request.cases.map(foe=>own.id+'/'+foe.id));
 if(!Array.isArray(reply.rows)||reply.rows.length!==expected.length)return null;
 const verified=new Map();
 for(const row of reply.rows){
  const key=row?.candidate_id+'/'+row?.case_id;
  if(!expected.includes(key)||verified.has(key)||!['completed','uncomputed'].includes(row.status)||
     (row.status==='completed'&&!Object.hasOwn(PAIR_OUTCOMES,row.outcome)))return null;
  verified.set(key,row);
 }
 const completed=reply.rows.filter(row=>row.status==='completed').length;
 if(reply.counts?.requested!==expected.length||reply.counts.completed!==completed||
    reply.counts.uncomputed!==expected.length-completed)return null;
 return verified;
}
function storedContinuityStamp(p,request){
 if(!p||typeof p.id!=='string'||!p.id||!Number.isSafeInteger(p.revision)||p.revision<1||
    p.ruleset!=='cp1500-lv50'||p.mega_rules!=null||request.ruleset!=='cp1500-lv50'||request.mega_rules!=null||
    typeof p.meta_preset_id!=='string'||!(typeof p.meta_sha256==='string'&&/^[a-f0-9]{64}$/.test(p.meta_sha256))||
    p.meta_preset_id!==request.meta_preset_id||p.meta_sha256!==request.meta_sha256||
    !Array.isArray(p.members)||p.members.length!==6)return null;
 const rows=continuityCards(p.members.slice(0,3))?.concat(continuityCards(p.members.slice(3))||[]);
 if(!rows||rows.length!==6||new Set(rows.map(r=>r.species)).size!==6)return null;
 for(const row of rows){
  const entry=catalog[row.species],iv=[row.atk,row.def,row.hp],level=row.level_override;
  if(!entry||isPartyMegaSpecies(row.species,entry)||!entry.fastMoves?.includes(row.fast)||
     !entry.chargedMoves?.includes(row.charged1)||!entry.chargedMoves?.includes(row.charged2)||row.charged1===row.charged2||
     (iv.some(v=>v!==undefined)&&iv.some(v=>!Number.isInteger(v)||v<0||v>15))||
     (level!==undefined&&(!Number.isInteger(level*2)||typeof level!=='number'||level<1||level>50)))return null;
 }
 return {ref:{id:p.id,revision:p.revision}, rows, signature:JSON.stringify([p.id,p.revision,p.ruleset,p.meta_preset_id,p.meta_sha256,rows])};
}
function currentSavedContinuityA(){
 const saved=savedBattleSnapshot;
 try{
  if(!saved||saved.id!==partyId||saved.revision!==revision||partyBattleState()!==saved.state)return null;
  return {id:saved.id,revision:saved.revision,state:saved.state};
 }catch(_){return null;}
}
async function readSavedContinuityPair(a,b,handoff){
 const changed=()=>Error('保存版・技・IV/PL・通常GLまたはメタが変わりました。保存編成を選び直してください。');
 const now=currentSavedContinuityA();
 if(!now||now.id!==a.id||now.revision!==a.revision||now.id===b.ref.id||!handoff.inputsStillMatch())throw changed();
 let p,q,meta;
 // Owner-scoped reads only. Unlike the saved CSV digest, the game-data version
 // is shared and pinned by the one Native comparison, not reconstructed here.
 try{[p,q,meta]=await Promise.all([api('party/get',{id:a.id}),api('party/get',{id:b.ref.id}),api('meta-presets')]);}
 catch(_){throw changed();}
 const entry=meta.items?.find(item=>item.id===handoff.request.meta_preset_id&&item.available!==false);
 const own=storedContinuityStamp(p,handoff.request),other=storedContinuityStamp(q,handoff.request);
 if(entry?.sha256!==handoff.request.meta_sha256||!own||!other||own.ref.id!==a.id||own.ref.revision!==a.revision||
    partyBattleState(p.members,{ruleset:p.ruleset})!==a.state||other.signature!==b.signature||
    !handoff.inputsStillMatch())throw changed();
 return own.ref;
}
function showContinuityComparison(panel,initial,handoff,launchBase){
 const {request}=handoff;
 const section=node('section'),cap=node('details'),result=node('div'),note=node('p');
 cap.append(node('summary','同じ相手でA/Bの対戦を比較'));
 addLine(cap,'通常GLの初期状態から、同じ相手・CPU方針・固定された乱数条件で比較します。ゲージ技のスワイプ精度は比べません。仮の対戦例で、実戦勝率の予測ではありません。');
 const labelTrio=rows=>rows.map(row=>partyDisplay(row.species)).join(' → ');
 addLine(cap,'A 選んだ順番：'+labelTrio(initial.own_members));
 addLine(cap,'相手X（仮）：'+labelTrio(initial.opponent_members));
 function chooser(container,title,rows,pick){
  const team=node('fieldset');team.append(node('legend',title));
  const controls=['先発','控え1','控え2'].map((label,i)=>{
   const parent=node('label',label+' '), select=node('select');
   select.append(new Option('選択',''));
   rows.forEach((row,j)=>select.append(new Option(partyDisplay(row.species),String(j))));
   if(pick?.[i]>=0)select.value=String(pick[i]);
   parent.append(select);team.append(parent);return select;
  });
  container.append(team);
  return {controls,team,read:()=>{
   const values=controls.map(s=>s.value);
   return values.every(Boolean)?continuityCards(values.map(i=>rows[Number(i)])):null;
  }};
 }
 addLine(cap,'Bは既定で今の自分6体から選びます。別の保存編成を使う場合は下で選択します。');
 const chosen=initial.own_members.map(row=>request.members.findIndex(r=>r.species===row.species));
 const b=chooser(cap,'B 別の選出・順番',request.members,[chosen[1],chosen[0],chosen[2]]);
 const aRef=currentSavedContinuityA();
 const chooseSaved=node('label'), useSaved=node('input');useSaved.type='checkbox';
 chooseSaved.append(useSaved,document.createTextNode(' Bを別の保存パーティから選ぶ'));
 const savedPanel=node('div');savedPanel.hidden=true;
 const savedLabel=node('label','Bの保存パーティ '),savedSelect=node('select');
 const savedState=node('p'), savedChoose=node('div');
 savedState.setAttribute('role','status');
 savedLabel.append(savedSelect);
 addLine(savedPanel,'A/Bは同じ通常GLと現在のメタから読み込みます。保存当時の対戦データは再現しません。Bの編成を読み込んでも、今のAは上書きしません。');
 savedPanel.append(savedLabel,savedState,savedChoose);
 const savedFoe=chooser(savedPanel,'比較する相手Xを3体選ぶ（仮）',request.opponents,null);
 let savedList=new Map(),savedB=null,savedBChooser=null,listRevision=0;
 if(aRef)cap.append(chooseSaved,savedPanel);
 else addLine(cap,'別の保存編成と比べるには、現在のAを保存・再読込してから選出してください。');
 const second=node('label'), enabled=node('input');enabled.type='checkbox';
 second.append(enabled,document.createTextNode(' 相手Yも比較する'));cap.append(second);
 const foreign=node('div');foreign.hidden=true;cap.append(foreign);
 const y=chooser(foreign,'相手Y（仮）',request.opponents,null);
 const policyLabel=node('label','CPU方針 '),policy=node('select');
 for(const [id,name] of Object.entries(PAIR_POLICY_LABELS))policy.append(new Option(name,id));
 policyLabel.append(policy);cap.append(policyLabel);
 const run=node('button','同じ条件で比較');run.type='button';
 note.setAttribute('role','status');note.setAttribute('aria-live','polite');
 cap.addEventListener('input',event=>event.stopPropagation()); // only the comparison options, not roster input
 cap.append(run,note,result);section.append(cap);panel.append(section);
 let revision=0,running=false;
 const inputs=()=>[enabled.checked,policy.value,useSaved.checked,savedSelect.value,
  ...b.controls.concat(y.controls,savedFoe.controls,savedBChooser?.controls||[]).map(node=>node.value)].join('|');
 const still=(version,sent)=>cap.isConnected&&panel.contains(cap)&&handoff.inputsStillMatch()&&revision===version&&sent===inputs();
 function changed(){
  ++revision;foreign.hidden=useSaved.checked||!enabled.checked;
  result.replaceChildren();note.textContent='条件を変えました。比較し直してください。';
 }
 for(const control of [enabled,policy,...b.controls,...y.controls,...savedFoe.controls])
  control.addEventListener('change',changed);
 useSaved.addEventListener('change',async()=>{
  changed();
  savedPanel.hidden=!useSaved.checked; b.team.hidden=useSaved.checked; second.hidden=useSaved.checked;
  const version=++listRevision;
  savedB=savedBChooser=null;savedChoose.replaceChildren();
  savedSelect.replaceChildren(new Option('選択してください',''));savedList.clear();
  for(const control of savedFoe.controls)control.value='';
  if(!useSaved.checked)return;
  if(!handoff.inputsStillMatch()){savedState.textContent='Aが変更されました。選出し直してください。';return;}
  savedSelect.disabled=true;savedState.textContent='保存一覧を確認しています。';
  try{
   const response=await api('party/list');
   if(version!==listRevision||!cap.isConnected||!handoff.inputsStillMatch())return;
   for(const row of response.items||[]){
    if(row.id===aRef.id||row.member_count!==6||typeof row.id!=='string'||
       !Number.isSafeInteger(row.revision)||row.revision<1)continue;
    savedList.set(row.id,row.revision);savedSelect.append(new Option(row.name,row.id));
   }
   savedState.textContent=savedList.size?'比較に使うBを選んでください。':'ほかに保存された6体編成がありません。';
  }catch(_){if(version===listRevision)savedState.textContent='保存一覧を確認できませんでした。';}
  finally{if(version===listRevision)savedSelect.disabled=false;}
 });
 savedSelect.addEventListener('change',async()=>{
  changed();
  const version=++listRevision,id=savedSelect.value,rev=savedList.get(id);
  savedB=savedBChooser=null;savedChoose.replaceChildren();
  if(!rev||id===aRef.id)return;
  savedState.textContent='Bの保存版を確認しています。';
  try{
   const p=await api('party/get',{id});
   if(version!==listRevision||!cap.isConnected||!handoff.inputsStillMatch())return;
   const stamp=storedContinuityStamp(p,request);
   if(!stamp||stamp.ref.id!==id||stamp.ref.revision!==rev)throw Error();
   savedB=stamp;
   savedBChooser=chooser(savedChoose,'保存したBから3体を選ぶ',stamp.rows,null);
   for(const control of savedBChooser.controls)control.addEventListener('change',changed);
   savedState.textContent='保存したBは比較専用です。自分の編成や保存内容は変更されません。';
  }catch(_){if(version===listRevision)savedState.textContent='Bは保存版・メタ・リーグまたは編成の条件が一致しません。一覧を開き直してください。';}
 });
 const display=(row,own,foe)=>{
  const bits=[];
  const isCount=(v,max)=>Number.isInteger(v)&&v>=0&&v<=max;
  const named=(item,allowed)=>item&&allowed.some(r=>r.species===item.species)?partyDisplay(item.species):null;
  const eventLabel=event=>event?.side==='self'?named(event,own):event?.side==='opponent'?named(event,foe):null;
  const validTurn=event=>Number.isInteger(event?.turn)&&event.turn>=1;
  const first=row.first_ko?.events;
  if(Array.isArray(first)&&first.length<=2){
   const facts=first.filter(validTurn).map(x=>eventLabel(x)).filter(Boolean);
   if(facts.length)bits.push('最初のKO：'+facts.join('・'));
   if(first.length===1&&first[0]?.side==='self'&&first[0].species===own[0].species)
    bits.push('この順番では自分の先発が先に倒れました');
   const resource=state=>{
    const side=state?.own, slot=side?.slots?.[side.active_slot];
    if(!named(slot,own)||!isCount(slot.max_hp,999)||slot.max_hp===0||!isCount(slot.hp,slot.max_hp)||
       !isCount(slot.energy,100)||!isCount(side.shields,2))return null;
    return partyDisplay(slot.species)+' HP '+slot.hp+'/'+slot.max_hp+'、ゲージ '+slot.energy+'、盾 '+side.shields+'枚';
   };
   const before=resource(row.first_ko.before), after=resource(row.first_ko.after);
   if(before&&after)bits.push('最初のKO前→後（自分）：'+before+' → '+after);
  }
  const shield=row.evidence?.shield_trade,farm=row.evidence?.farm_down_finish;
  if(validTurn(shield)&&eventLabel(shield))
   bits.push((shield.side==='self'?'相手':'自分')+'の盾が消費されたゲージ技を確認（'+shield.turn+'ターン目）');
  else if(validTurn(farm)&&farm.side==='self'&&named(farm,own)&&named({species:farm.target},foe)&&isCount(farm.retained_energy,100))
   bits.push('通常技で'+partyDisplay(farm.target)+'を倒し、ゲージ '+farm.retained_energy+' を保持');
  const caught=row.evidence?.switch_catch, thrower=foe.find(member=>member.species===caught?.species);
  const receiver=caught&&named({species:caught.into},own);
  if(validTurn(caught)&&Number.isSafeInteger(caught.seq)&&caught.seq>0&&caught.side==='opponent'&&
     receiver&&thrower&&[thrower.charged1,thrower.charged2].includes(caught.move))
    bits.push('交代受けを観測：自分の'+receiver+'が交代後に相手のゲージ技を受けた（'+caught.turn+'ターン目）');
  const replacement=row.first_replacement?.event;
  if(validTurn(replacement)&&eventLabel(replacement))
    bits.push('KO後に'+eventLabel(replacement)+'（'+replacement.turn+'ターン目）');
  const drop=row.evidence?.post_replacement_hp_drop;
  if(validTurn(drop)&&drop.side==='self'&&named(drop,own)&&named({species:drop.target},foe)&&
     Number.isInteger(drop.bucket_before)&&Number.isInteger(drop.bucket_after)&&drop.bucket_before<=20&&
     drop.bucket_after>=0&&drop.bucket_before>drop.bucket_after)
    bits.push('交代後に'+named(drop,own)+'の命中と'+partyDisplay(drop.target)+'のHP目盛り低下を確認');
  const hold=row.alternate_action;
  if(validTurn(hold)&&hold.chosen==='fast'&&['charge_0','charge_1','charge_2'].includes(hold.available)&&named(hold,own))
    bits.push('ゲージ技を温存し通常技（'+hold.turn+'ターン目）');
  return bits;
 };
 run.addEventListener('click',async()=>{
  if(running)return;
  result.replaceChildren();
  if(!handoff.inputsStillMatch()){note.textContent='パーティが変更されました。選出を振り返り直してください。';return;}
  const fromSaved=useSaved.checked&&!!aRef,storedB=savedB;
  const bMembers=fromSaved?savedBChooser?.read():b.read(), primary=fromSaved?savedFoe.read():initial.opponent_members;
  const useY=!fromSaved&&enabled.checked,secondary=useY?y.read():null;
  if(fromSaved&&(!storedB||!bMembers||!primary)){
   note.textContent='別の保存パーティBと、B・相手Xそれぞれの3体・順番を指定してください。';return;
  }
  if(!bMembers||JSON.stringify(initial.own_members)===JSON.stringify(bMembers)||
     (useY&&(!secondary||JSON.stringify(primary)===JSON.stringify(secondary)))){
   note.textContent='BはAと異なる3体または順番を、相手Yを使う場合はXと異なる3体または順番を選んでください。';return;
  }
  const candidates=[{id:'A',members:initial.own_members},{id:'B',members:bMembers}];
  const cases=[{id:'X',members:primary}];
  if(secondary)cases.push({id:'Y',members:secondary});
  const sent={quick_three:true,ruleset_id:'cp1500-lv50-v1',policy:policy.value,candidates,cases};
  const version=revision, captured=inputs();
  running=true;run.disabled=true;note.textContent='同じ条件で比較しています。';
  tournamentHypothesis=null;
  try{
   const check=fromSaved?()=>readSavedContinuityPair(aRef,storedB,handoff):null;
   const ownRef=check?await check():null;
   if(check&&!still(version,captured))return;
   const reply=await api('team-battle/party-continuity',sent);
   if(check&&still(version,captured))await check();
   if(!still(version,captured)){if(panel.contains(cap))note.textContent='条件が変わったため、前の結果は表示しません。';return;}
   const checked=verifyContinuityReply(reply,sent);
   if(!checked)throw Error('比較条件を確認できなかったため結果を表示しません。');
   if(!fromSaved&&sent.cases.length===1&&sent.policy==='native-standard-both-v1')
    rememberTournamentHypothesis(sent,checked,()=>still(version,captured));
   note.textContent=PAIR_POLICY_LABELS[sent.policy]+' / '+reply.counts.completed+'件計算済み・'+reply.counts.uncomputed+'件未計算';
   const table=node('table'),caption=node('caption','同条件で比較（固定シナリオ）'),head=node('thead'),body=node('tbody'), header=node('tr');
   for(const text of ['相手（仮）','A','B','比較']){const cell=node('th',text);cell.scope='col';header.append(cell);}
   head.append(header);table.append(caption,head,body);
   const danger=node('ul');
   for(const foe of cases){
    const tr=node('tr'),h=node('th',foe.id+' '+labelTrio(foe.members));h.scope='row';tr.append(h);
    const rows=candidates.map(x=>checked.get(x.id+'/'+foe.id));
    for(let i=0;i<rows.length;i++){
     const row=rows[i],own=candidates[i],done=row.status==='completed';
     const cell=node('td',done?PAIR_OUTCOMES[row.outcome]:'未計算'+(row.reason==='timeout'?'（時間切れ）':''));
     const facts=display(row,own.members,foe.members);
     if(facts.length){
      const trace=node('details');
      trace.append(node('summary',done?'対戦の途中経過':'途中の観測のみ'));
      for(const fact of facts)trace.append(node('p',fact));
      cell.append(trace);
     }
     const button=launchBase('練習：'+own.id+'/'+foe.id,
       {quick_three:true,own_members:own.members,opponent_members:foe.members},()=>still(version,captured),
       check?{ref:own.id==='A'?ownRef:storedB.ref,confirm:check}:null);
     if(button)cell.append(button);
     tr.append(cell);
    }
    const rank={opponent_ko_win:0,simultaneous_ko:1,self_ko_win:2};
    const both=rows.every(row=>row.status==='completed');
    if(both&&rows.every(row=>['self_ko_win','opponent_ko_win'].includes(row.outcome))&&
        rows.some(row=>row.outcome==='opponent_ko_win')){
     const winner=rows.findIndex(row=>row.outcome==='self_ko_win');
     const subject=foe.id+'：'+labelTrio(foe.members)+'。';
     if(winner<0)danger.append(node('li',subject+'この試算ではA・Bともに敗北。対処は未確認です。'));
     else{
      const win=candidates[winner], loss=candidates[1-winner];
      danger.append(node('li',subject+loss.id+'は敗北。試算で勝った順番は'+win.id+'：'+labelTrio(win.members)+
       '。表の「練習：'+win.id+'/'+foe.id+'」から試せます。'));
     }
    }
    const delta=both?rank[rows[1].outcome]-rank[rows[0].outcome]:null;
    tr.append(node('td',delta===null?'判定なし':delta===0?'この条件では同じ':
     (delta>0?'この条件ではBが上。Bの先発から練習':'この条件ではAが上。Aの先発から練習')));
    body.append(tr);
   }
   const tableShell=node('div',null,'continuity-table');tableShell.tabIndex=0;tableShell.setAttribute('role','region');
   tableShell.setAttribute('aria-label','同じ相手で比較した表');tableShell.append(table);
   if(danger.childElementCount){
    const warning=node('section');warning.setAttribute('aria-label','警戒する相手順と対処');
    warning.append(node('h4','警戒する相手順と対処'),
     node('p','両案がKO決着した固定CPU試算のみ。静的相性や実戦勝率ではなく、練習候補です。'),danger);
    result.append(warning);
   }
   result.append(tableShell);
   addLine(result,'この表では交代受け・起点作り・あえて倒される手の優劣は比較しません。練習は表示した編成と順番で通常GLの最初からです。同じ乱数や途中の局面は再現しません。');
  }catch(error){if(still(version,captured))note.textContent=error.message;}
  finally{running=false;run.disabled=false;}
 });
}
function showOpponentChargeContrast(pane,selected,handoff){
 const box=node('details'),form=node('div'),choice=node('select'),label=node('label','比較する例 '),result=node('div');
 const msg=node('p');msg.setAttribute('role','status');
 // This local chooser is not a roster edit; retain the normal handoff revision.
 box.addEventListener('input',event=>event.stopPropagation());
 box.append(node('summary','相手のゲージ技を1回変えて比べる'));
 addLine(box,'通常GLの同じ3体・同じ順番で最初から試算し、自分のシールドが無く相手にゲージ技が2択ある最初の場面で、相手だけ別の技を1回選びます。普段のCPU設定や保存パーティは変わりません。');
 choice.append(new Option('現在選んだ3体と、表示した仮の相手','selected'));
 choice.append(new Option('固定のお手本（現在のパーティとは別）','built_in'));
 label.append(choice);form.append(label);
 const run=node('button','同じ条件で技だけ比較');run.type='button';
 form.append(run,msg,result);box.append(form);pane.append(box);
 let generation=0;
 choice.onchange=()=>{generation++;msg.textContent='';result.replaceChildren();};
 run.onclick=async()=>{
  if(!pane.contains(box))return;
  if(!handoff.inputsStillMatch()){msg.textContent='編成や条件が変わりました。選出を確定し直してください。';return;}
  const version=++generation,contrast=choice.value;
  const active=()=>generation===version&&pane.contains(box)&&handoff.inputsStillMatch();
  const selectedInput=contrast==='selected'?{own_members:selected.own_members,opponent_members:selected.opponent_members}:{};
  const send={quick_three:true,ruleset_id:'cp1500-lv50-v1',mode:'second-opponent-charge-once-v1',contrast,...selectedInput};
  result.replaceChildren();run.disabled=true;msg.textContent='同じ分岐まで確認しています。';
  try{
   const r=await api('team-battle/party-continuity',send);
   if(!active())return;
   if(r?.comparison!=='same_prefix_one_opponent_move'||r.contrast!==contrast||r.mode!==send.mode||
      r.ruleset_id!==send.ruleset_id||!['verified_comparison','uncomputed'].includes(r.status))throw Error();
   if(r.status==='uncomputed'){
    rememberTournamentDynamic(r,active);
    msg.textContent=r.reason==='no_legal_alternate'?'条件を満たす技の分岐が見つかりませんでした。未計算です。':
      r.reason==='native_timeout'||r.reason==='time_budget'||r.reason==='decision_budget'?'両方の完走を確認できなかったため未計算です。勝敗には含めません。':
      '同じ条件で2回の対戦を確認できなかったため未計算です。勝敗には含めません。';
    return;
   }
   const a=r.original,b=r.variant,f=r.fork;
   if(!a||!b||!f?.before||!Object.hasOwn(PAIR_OUTCOMES,a.outcome)||!Object.hasOwn(PAIR_OUTCOMES,b.outcome)||
      a?.own_after?.species!==f.before.species||b?.own_after?.species!==f.before.species||
      ![f.turn,f.decisions_before,f.before.hp,a.own_after.hp,b.own_after.hp].every(Number.isInteger)||
      typeof a.resolved_move!=='string'||typeof b.resolved_move!=='string'||a.resolved_move===b.resolved_move||
      !/^[a-f0-9]{64}$/.test(r.condition_key||''))throw Error();
   rememberTournamentDynamic(r,active);
   msg.textContent=(contrast==='built_in'?'固定のお手本':'現在選んだ3体の仮試合')+'：2回とも完走。分岐まで同じ'+f.decisions_before+'手。';
   addLine(result,f.turn+'ターン目：相手 '+partyDisplay(f.active_opponent)+'、こちら '+partyDisplay(f.before.species)+'。分岐前HP '+f.before.hp+'。');
   for(const [label,row] of [['いつものCPU',a],['別の技を1回',b]]){
    addLine(result,label+'：'+partyMoveLabel(row.resolved_move)+' → 直後HP '+row.own_after.hp+' ／ 結果 '+PAIR_OUTCOMES[row.outcome]);
   }
   const gap=b.own_after.hp-a.own_after.hp;
   addLine(result,'直後のHP差 '+(gap>0?'+':'')+gap+'。'+(a.outcome===b.outcome?'この試算では勝敗は同じです。':'この試算では勝敗が変わりました。')+'実戦の勝率・選出率ではありません。');
  }catch{if(active())msg.textContent='技の比較結果を確認できませんでした。勝敗には含めません。';}
  finally{run.disabled=false;}
 };
}
function showFixedWaitComparison(pane){
 const box=node('details'),run=node('button','固定の例で比べる'),msg=node('p'),result=node('div');
 run.type='button'; msg.setAttribute('role','status');
 box.append(node('summary','待ってからの交代と今すぐ交代を比べる'));
 addLine(box,'通常GLの固定例です。現在のパーティは使わず、同じ局面からヌオーを残す場合とエアームドへ交代する場合を比較します。');
 box.append(run,msg,result); pane.append(box);
 run.onclick=async()=>{
  if(run.disabled||!pane.contains(box))return;
  run.disabled=true;result.replaceChildren();msg.textContent='共通の局面から試算しています。';
  try{
   const sample='quagsire-hold-or-swap-fixed-gl-v1';
   const r=await api('team-battle/party-continuity',{quick_three:true,ruleset_id:'cp1500-lv50-v1',wait_comparison:sample});
   if(!pane.contains(box))return;
   const a=r?.wait?.at_comparison,b=r?.switch?.at_comparison;
   if(r?.sample_id!==sample||r.source!=='fixed_synthetic_example'||r.status!=='verified_comparison'||
      r.wait?.confirmed_forced_replacement!==true||r.switch?.confirmed_voluntary_switch!==true||
      !a||!b||a.turn!==b.turn||a.elapsed_ms!==b.elapsed_ms)throw Error();
   msg.textContent='同じ '+a.turn+' ターン目で比較。試合の勝敗は判定しません。';
   const table=node('table');table.append(node('caption','自分側に残ったもの'));
   const head=node('tr');
   for(const label of ['選択','ヌオーHP','エアームドHP／ゲージ','盾','交代待ち']) {
    const cell=node('th',label);cell.scope='col';head.append(cell);
   }
   const thead=node('thead'),tbody=node('tbody');thead.append(head);table.append(thead,tbody);
   for(const [label,row] of [['残す → ひんし後に交代',a],['今すぐ交代',b]]){
    const tr=node('tr'),title=node('th',label);title.scope='row';tr.append(title);
    for(const value of [row.lead.hp,row.bench.hp+' ／ '+row.bench.energy,row.shields,(row.switch_clock_ms/1000)+'秒'])tr.append(node('td',String(value)));
    tbody.append(tr);
   }
   result.append(table);
  }catch{if(pane.contains(box))msg.textContent='同じ条件を確認できなかったため未計算です。';}
  finally{run.disabled=false;}
 };
}
// Expensive ordering/rules were already evaluated by the existing select job.
function showSelectionThinkingReview(pane,result,handoff,thinking){
 const review=result.review, rows=review.comparison;
 if(!thinking||!Array.isArray(rows)||!rows.length)return;
 const names=ids=>ids.map(id=>partyDisplay(result.labels[id]||id)).join(' → ');
 const keyed=ids=>JSON.stringify([ids[0],...ids.slice(1).sort()]);
 const own=rows.find(r=>r.source==='selected');
 if(!own||!Array.isArray(own.cells))return;
 const scopes=new Map(own.cells.map(c=>[keyed(c.selection),c]));
 const chosen=new Map();
 const use=(id,title,detail,cell)=>{
  const key=cell&&keyed(cell.selection);
  if(!key||chosen.has(key)||chosen.size>=3)return;
  chosen.set(key,{id,title,detail,selection:cell.selection});
 };
 const byDanger=[...own.cells].sort((a,b)=>(a.floor===null)-(b.floor===null)||
  (a.floor??0)-(b.floor??0)||keyed(a.selection).localeCompare(keyed(b.selection)));
 let observed=0,unknown=0,historyTotal=0,otherVersion=0;
 const observations=new Map(),registered=thinking.registeredSource,source=registered?.history;
 const reviewed=registered?.reviewedMatch;
 const enemyMap=new Map(Object.entries(result.labels).filter(([id])=>own.cells.some(cell=>cell.selection.includes(id)))
  .map(([id,name])=>[name,id]));
 // Opponent identities and observations remain bound to the registered roster,
 // never guessed from draft CSV or species names across roster versions.
 if(source&&typeof globalThis.TournamentExport?.parseTournamentHistory==='function'){
  try{
   for(const record of TournamentExport.parseTournamentHistory(source,catalog)){
    historyTotal++;
    const ids=[record.lead,...record.bench];
    if(ids.some(x=>x===null)){unknown++;continue;}
    const mapped=ids.map(x=>enemyMap.get(x)), k=keyed(mapped);
    if(!scopes.has(k)){otherVersion++;continue;}
    observations.set(k,(observations.get(k)||0)+1);observed++;
   }
  }catch(_){historyTotal=0;observed=0;unknown=0;otherVersion=0;observations.clear();}
 }
 if(reviewed?.observed){
  const actual=reviewed.observed.map(id=>enemyMap.get(id));
  use('reviewed','この試合で観測',reviewed.title+'の先発と控え。練習の控え順は仮定です。',scopes.get(keyed(actual)));
 }
 const [most,nextMost]=[...observations].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0]));
 if(most)use('observed',nextMost?.[1]===most[1]?'記録で最多（同数あり）':'記録で最多',most[1]+'/'+observed+'試合（先発・控え判明）。限られた記録から次戦の選出は断定できません。',scopes.get(most[0]));
 const danger=byDanger.find(c=>c.floor!==null);
 if(danger&&chosen.has(keyed(danger.selection))&&chosen.get(keyed(danger.selection)).id==='observed'){
  const item=chosen.get(keyed(danger.selection));item.title='記録最多・計算上厳しい';item.detail+=' 選んだ3体への既存静的比較でも最も厳しい候補です。';
 }else use('danger','計算上厳しい','選んだ3体への既存静的比較で最も厳しい候補。相手が選ぶ頻度とは別です。',danger);
 const axis=enemyMap.get(thinking.axis), exclude=c=>!chosen.has(keyed(c.selection));
 if(axis&&thinking.plan==='lure')use('lure','誘い出しの仮説','軸を控えに置いた仮候補。誘い出しや控えの登場順を計算・観測したものではありません。',byDanger.find(c=>exclude(c)&&c.selection.slice(1).includes(axis)));
 else if(axis&&thinking.plan==='direct')use('direct','軸＋補完の仮説','選んだ軸が先発の仮候補。控えが補完する意図を断定しません。',byDanger.find(c=>exclude(c)&&c.selection[0]===axis));
 const other=byDanger.find(c=>exclude(c)&&(!axis||!c.selection.includes(axis)));
 use('other','別の選出（仮）',axis?'考えた軸を含まない候補。':'未観測の候補。ここから相手の選出頻度は推定しません。',other);
 if(chosen.size<3)use('hypothetical','別条件（仮）','他の候補と同じ計算条件の仮の選出。',byDanger.find(exclude));
 if(!chosen.size)return;
 const table=node('table',null,'think-matrix'),top=node('div',null,'think-result');
 top.id='selectionThinkingComparison';
 top.append(node('h4','想定した相手ごとの選出比較'));
 top.append(node('p',historyTotal?'確認できた先発・3体の記録：'+observed+'/'+historyTotal+'試合（不明 '+unknown+'・現在の編成で照合できない '+otherVersion+'）。':
  'この編成で照合できる観測記録がないため、相手が選ぶ可能性は不明です。'));
 if(thinking.axis||thinking.ownAxis)top.append(node('p',
  (thinking.axis?'相手の軸（自分の仮説）：'+partyDisplay(thinking.axis)+'。':'')+
  (thinking.ownAxis?'自分の軸：'+partyDisplay(thinking.ownAxis)+'。':'')));
 const columns=[...chosen.values()],hdr=node('tr'),rowTitle=node('th','自分の選出');rowTitle.scope='col';hdr.append(rowTitle);
 for(const column of columns){const cell=node('th',column.title);cell.scope='col';hdr.append(cell);}
 const thead=node('thead');thead.append(hdr);table.append(thead);
 const body=node('tbody'),details=node('details');details.append(node('summary','相手3体・数値・未計算の理由'));
 for(const col of columns){
  const area=node('div');area.append(node('p',col.title+'：'+names(col.selection)+'。'+col.detail));
  const launchBar=node('div',null,'think-modes');
  const buttons=[rows[0],rows[1]].filter(Boolean).map((line,i)=>selectionPracticeLaunchButton(
   pane,(i?'推薦Aで練習：':'自分の選出で練習：')+col.title,handoff,result,line.selection,col.selection
  )).filter(Boolean);
  if(buttons.length){launchBar.append(...buttons);area.append(launchBar);}
  details.append(area);
 }
 details.append(node('p','練習は指定の順番・技・個体条件で始める仮の対戦です。未記録のHPや実戦の控え順を再現しません。'));
 const symbol=n=>!Number.isFinite(n)?['―','未計算']:n>=0.10?['◎','余裕']:n>=0?['○','拮抗以上']:n>=-0.10?['△','厳しめ']:['×','厳しい'];
 const ownRows=rows.slice(0,3);
 ownRows.forEach((line,i)=>{
  const row=node('tr'),h=node('th',i===0?'自分の回答':'推薦 '+['A','B'][i-1]);h.scope='row';row.append(h);
  const byCase=new Map(line.cells.map(c=>[keyed(c.selection),c.floor]));
  const context=node('p',(i===0?'自分の回答':'推薦 '+['A','B'][i-1])+'：'+names(line.selection)+' ／ ');
  const counts=[];
  for(const col of columns){
   const n=byCase.get(keyed(col.selection)),[mark,label]=symbol(n);
   const cell=node('td',mark,'think-rating');cell.dataset.rating=label;
   cell.setAttribute('aria-label',label);
   row.append(cell);counts.push(col.title+' '+(Number.isFinite(n)?n.toFixed(3):'未計算（必要な対面の値が不足）'));
  }
  context.append(document.createTextNode(counts.join(' ／ ')));details.append(context);
  body.append(row);
 });
 table.append(body); top.append(table);
 if(ownRows.length<3)top.append(node('p','条件内の別案が足りないため、比較できる案だけ表示しています。'));
 top.append(node('p','◎ 余裕 ／ ○ 拮抗以上 ／ △ 厳しめ ／ × 厳しい ／ ― 未計算。対面を組み合わせた静的指数で、3対3の結果・実戦勝率ではありません。'));
 details.append(node('p','全行とも同じ各対面の盾条件・先発を使用。既存の静的下限が 0.100以上＝◎、0以上＝○、−0.100以上＝△、それ未満＝×。未計算は判定なし。控えの前後は評価しません。'));
 const follow=node('div',null,'think-modes');
 const repeat=node('button','同じ6体で選び直す');repeat.type='button';
 repeat.onclick=()=>{
  if(!pane.isConnected||!handoff?.inputsStillMatch()){status('編成が変わりました。選出練習を開き直してください。');return;}
  if(thinking.again())$('practicePick').scrollIntoView({block:'start'});
 };
 follow.append(repeat);
 if(thinking.nextDraw){
  const next=node('button','同じ出題条件で別の6体を引く');next.type='button';
  const feedback=node('p');feedback.setAttribute('role','status');
  next.onclick=async()=>{
   if(activeJob||startPending)return;
   if(!next.isConnected||!handoff?.inputsStillMatch()){feedback.textContent='編成が変わりました。選出練習を開き直してください。';return;}
   next.disabled=true;feedback.textContent='同じ出題条件で抽選しています…';
   try{await thinking.nextDraw();if(next.isConnected)feedback.textContent=$('status').textContent;}
   finally{next.disabled=false;}
  };
  follow.append(next,feedback);
 }
 const sources=node('button',thinking.registeredSource?'大会の別の相手を選ぶ':'出題元を変更');sources.type='button';
 sources.onclick=()=>{
  const target=thinking.registeredSource?$('selectionTournamentSources'):$('practiceOpponentMode');
  if(!target)return;
  tab('selection');target.focus({preventScroll:true});target.scrollIntoView({block:'center'});
 };
 follow.append(sources);
 top.append(details,follow);
 reviewSelectionReflection(top,handoff);
 pane.append(top);
 addThinkingNative(top,handoff,result,ownRows,columns,names);
}
function addThinkingNative(panel,handoff,result,rows,columns,names){
 if(!handoff||rows.length<2)return;
 const section=node('details');section.append(node('summary','動的3対3試算（自分の回答と推薦A）'));
 const cases=[], unavailable=[];
 let candidates=null;
 for(const col of columns){
  if(cases.length===2){unavailable.push(col.title+'：2条件の計算上限');continue;}
  const own=selectionPracticeQuickRequest(handoff.request,result,rows[0].selection,col.selection);
  const alt=selectionPracticeQuickRequest(handoff.request,result,rows[1].selection,col.selection);
  if(!own||!alt){unavailable.push(col.title+'：対面未計算または通常GLで技構成を引き継げない');continue;}
  if(!candidates)candidates=[{id:'A',members:own.own_members},{id:'B',members:alt.own_members}];
  cases.push({wire:{id:'case'+cases.length,members:own.opponent_members},col});
 }
 panel.append(section);
 section.append(node('p','同じ初期状態・自分と相手に同じ標準CPU方針・同じ固定乱数で比較します。途中のHP・ゲージ・盾・能力・交代時計は対戦エンジンが引き継ぎます。実戦勝率ではありません。'));
 if(cases.some(({wire})=>wire.members.some(m=>[m.atk,m.def,m.hp,m.level_override].some(v=>v==null)))||
    candidates?.some(({members})=>members.some(m=>[m.atk,m.def,m.hp,m.level_override].some(v=>v==null))))
  section.append(node('p','個体値・レベルの未指定欄は既存エンジンの仮設定を使用。実際の個体は特定していません。'));
 if(unavailable.length)section.append(node('p','試算の対象外：'+unavailable.join(' ／ ')));
 if(!cases.length)return;
 const statusLine=node('p');statusLine.setAttribute('role','status');
 statusLine.textContent='未計算 0/'+(cases.length*2)+'件。推薦Bは静的比較のみ。';
 const run=node('button','この条件で3対3を試算');run.type='button';
 const data=node('div');section.append(run,statusLine,data);
 run.onclick=async()=>{
  if(run.disabled||!handoff.inputsStillMatch())return;
  run.disabled=true;data.replaceChildren();statusLine.textContent='3対3を試算しています。';
  const sent={quick_three:true,ruleset_id:'cp1500-lv50-v1',policy:'native-standard-both-v1',candidates,cases:cases.map(x=>x.wire)};
  try{
   const verified=verifyContinuityReply(await api('team-battle/party-continuity',sent),sent);
   if(!section.isConnected||!handoff.inputsStillMatch())return;
   if(!verified)throw Error('試算結果と送信した条件が一致しません。');
   const count=[...verified.values()].filter(x=>x.status==='completed').length;
   statusLine.textContent='完走 '+count+'/'+verified.size+'件。未完走は負けに含めません。';
   const list=node('ul');
   for(const {wire,col} of cases){
    const scores=sent.candidates.map(x=>{
     const row=verified.get(x.id+'/'+wire.id), who=x.id==='A'?'自分の回答':'推薦A';
     const score=row.status==='completed'?PAIR_OUTCOMES[row.outcome]:
      '未完走（'+(({timeout:'対戦が時間切れ',native_timeout:'試算が時間切れ',time_budget:'待ち時間の上限',decision_budget:'手数の上限'})[row.reason]||'処理を完了できませんでした')+'）';
     return who+'：'+score;
    });
    list.append(node('li',col.title+'（'+names(col.selection)+'） ／ '+scores.join(' ／ ')));
   }
   data.append(list);
  }catch(e){
   if(section.isConnected&&handoff.inputsStillMatch())statusLine.textContent='未計算 '+(cases.length*2)+'件。'+e.message;
  }finally{run.disabled=false;}
 };
}
function showSelectOnlyPractice(result,handoff=null,practiceThinking=null){
 if(result.review?.selected?.complete===false)handoff=null;
 rememberTournamentStatic(result,handoff);
 partyAutoSelectedSwap.forgetSelection();
 const pane=$('practiceReview'), review=result.review;
 const team=ids=>ids.map(id=>partyDisplay(result.labels[id]||id)).join(' → ');
 const score=n=>n==null?'未計算':n.toFixed(3);
 pane.replaceChildren(node('h3','選出の振り返り'));
 showSelectionThinkingReview(pane,result,handoff,practiceThinking);
 addLine(pane,'選んだ順：'+team(review.selected.selection)+' ／ 保守的な静的比較値 '+score(review.selected.relative_floor));
 addLine(pane,'相手が選ぶ確率や勝率ではありません。控えの逆順は同じ比較値です。');
 const groups=selectPracticeGroups(review.opponent_patterns);
 const threat=groups.find(group=>group.floor!==null&&group.floor<0);
 const names=ids=>ids.map(id=>partyDisplay(result.labels[id]||id)).join('・');
 if(threat)addLine(pane,'静的比較で要警戒：'+names(threat.members)+'（相手の初手：'+partyDisplay(result.labels[threat.leads[0].selection[0]]||threat.leads[0].selection[0])+'）');
 const practiceGroup=threat||groups.find(group=>group.floor!==null);
 const reviewed=practiceThinking?.registeredSource?.reviewedMatch;
 const observed=reviewed?.observed;
 const fromMatch=observed&&review.opponent_patterns.find(row=>{
  const ids=row.selection.map(id=>result.labels[id]);
  return ids[0]===observed[0]&&ids.slice(1).every(id=>observed.slice(1).includes(id));
 });
 const practiceOpponent=observed||reviewed?.switching?fromMatch?.selection:practiceGroup?.leads[0].selection;
 if(reviewed?.switching && !document.querySelector('nav a[data-b05-selection="1"]'))
  addLine(pane,'この環境では交代直後の設定を開けません。選んだ条件で最初からの練習は利用できます。');
 let selectedForContrast=null;
 if(practiceOpponent&&handoff){
  const launch=selectionPracticeLaunchButton(pane,'選んだ3体で最初から練習',handoff,result,review.selected.selection,practiceOpponent);
  if(launch){
   addLine(pane,'練習の相手（仮の候補・順番指定）：'+team(practiceOpponent)+'。実際の選出ではありません。通常GLの最初からで、同じ乱数や途中の局面は再現しません。');
   pane.append(launch);
   const alternative=review.alternatives.find(row=>row.source==='same_trio_other_lead'&&row.complete);
   const alternate=alternative&&selectionPracticeLaunchButton(pane,'別の先発で最初から練習：'+team(alternative.selection),
    handoff,result,alternative.selection,practiceOpponent);
   if(alternate)pane.append(alternate);
   const selected=selectionPracticeQuickRequest(handoff.request,result,review.selected.selection,practiceOpponent);
   if(selected&&document.querySelector('nav a[data-b05-selection="1"]')){
    if(selectionPracticeHasExactStats(selected)){
     const opening=selectionPracticeLaunchPayload(pane,'相手の交代直後を練習',handoff,selected,()=>true,null,'switch-opening');
     if(opening)pane.append(opening);
    }else if(reviewed?.switching){
     appendReviewedSwitchSetup(pane,handoff,selected);
    }else{
     addLine(pane,'交代直後を同じ編成で練習するには、双方3体の個体値とレベルが必要です。最初からの練習は使えます。');
    }
   }
   showContinuityComparison(pane,selected,handoff,
    (label,payload,still,source)=>selectionPracticeLaunchPayload(pane,label,handoff,payload,still,source));
   const reviewHeading=pane.firstElementChild;
   partyAutoSelectedSwap.lock({input:handoff.request,selected,
    isCurrent:()=>pane.firstElementChild===reviewHeading&&handoff.inputsStillMatch()});
   selectedForContrast=selected;
  }else if(handoff.request.ruleset!=='cp1500-lv50'||handoff.request.mega_rules!=null){
   addLine(pane,'大会・メガ条件を通常GLに置き換えて練習することはできません。');
  }
 }
 showOpponentPatterns(pane,result,handoff,'自分の選出');
 pane.append(selectPracticeDetails('相手の3体の組み合わせ（'+groups.length+'組）',panel=>{
  const list=node('ol');
  for(const group of groups){
   const item=node('li');
   item.append(selectPracticeDetails(names(group.members)+' ／ 最も厳しい初手での比較値 '+score(group.floor),section=>{
    const leads=node('ul');
    for(const row of group.leads)leads.append(node('li','相手の初手：'+partyDisplay(result.labels[row.selection[0]]||row.selection[0])+
      ' ／ 静的比較値 '+score(row.own_relative_floor)+' ／ 盾2対2の初手Rating '+(row.own_lead_rating_2_2??'未計算')));
    section.append(leads);
   }));
   list.append(item);
  }
  panel.append(list);
 }));
 pane.append(selectPracticeDetails('相手の合法パターン（'+review.opponent_patterns.length+'順）',panel=>{
  const list=node('ol');
  for(const row of review.opponent_patterns)list.append(node('li',team(row.selection)+' ／ 静的比較値 '+score(row.own_relative_floor)+' ／ 盾2対2の初手Rating '+(row.own_lead_rating_2_2??'未計算')));
  panel.append(list);
 }));
 if(selectedForContrast)showOpponentChargeContrast(pane,selectedForContrast,handoff);
 if(handoff)showFixedWaitComparison(pane);
 pane.append(selectPracticeDetails('別の先発・別の選出の一覧',panel=>{
  const alts=node('ul');panel.append(alts);
  for(const row of review.alternatives)alts.append(node('li',team(row.selection)+' ／ 静的比較値 '+score(row.relative_floor)+' ／ 選んだ案との差 '+score(row.delta_from_selection)));
 }));
 pane.scrollIntoView({block:'nearest'});
}
$('cancel').onclick=async()=>{
 const job=activeJob;
 if(!job||cancelRequestedJob===job)return;
 cancelRequestedJob=job;$('cancel').disabled=true;
 try{await api('party/cancel',{job_id:job});
  if(activeJob===job){status('中止要求を送信しました');dockUpdate({message:'中止要求を送信しました…'});}
 }catch(e){if(activeJob===job){cancelRequestedJob=null;$('cancel').disabled=false;status(e.message);}}
};
const PARTY_HANDOFF_KEY='pvpoke_party_handoff_v1';
function partyCandidateKey(r){return [r.species,r.fast,r.charged1,r.charged2,r.atk??'',r.def??'',r.hp??'',r.level_override??'',r.mega_level??'',r.charged3??''].join('|');}
function mergeOwnedIntoPool(incoming){
 const existing=partyRosterRows('pool');
 const seen=new Set(existing.map(partyCandidateKey));
 const merged=[...existing];let added=0;
 for(const item of incoming){
  if(!item||!item.species||!catalog[item.species])continue;
  if(merged.length>=48||rosterEditors.pool.size()+added>=48)break;
  const k=partyCandidateKey(item);
  if(seen.has(k))continue;
  seen.add(k);merged.push(item);added++;
 }
 if(added){
  rosterEditors.pool.appendRows(merged.slice(existing.length));
  $('pool').dispatchEvent(new Event('input',{bubbles:true}));
 }
 return {added,total:merged.length};
}
function consumePartyHandoff(){
 let raw=null;try{raw=localStorage.getItem(PARTY_HANDOFF_KEY);if(raw)localStorage.removeItem(PARTY_HANDOFF_KEY);}catch(_){return;}
 if(!raw)return;
 let items;try{items=JSON.parse(raw);}catch(_){return;}
 if(!Array.isArray(items)||!items.length)return;
 const valid=items.filter(x=>x&&x.species&&catalog[x.species]);
 if(!valid.length)return;
 let slots=[];try{slots=getMon();}catch(_){slots=Array.from({length:6},()=>({}));}
 while(slots.length<6)slots.push({});
 let placed=0;const overflow=[];
 for(const item of valid){
  const emptyIdx=slots.findIndex(m=>!m||!m.species);
  if(emptyIdx>=0){slots[emptyIdx]=item;placed++;}else{overflow.push(item);}
 }
 if(placed>0){renderMon(slots);inputRevision++;}
 let poolAdded=0;
 if(overflow.length){poolAdded=mergeOwnedIntoPool(overflow).added;}
 const hasMega=valid.some(x=>isPartyMegaSpecies(x.species,catalog[x.species]));
 const names=valid.slice(0,3).map(x=>partyDisplay(x.species)).join(' / ')+(valid.length>3?' 他':'');
 const megaHint=(hasMega&&$('partyRuleset')?.value==='cp1500-lv50')?'（メガ個体を含むため、必要に応じて大会ルールを変更してください）':'';
 status('手持ち・不足分析から '+valid.length+'件（'+names+'）を読み込みました'+megaHint);
}
$('loadOwnedPool').onclick=async()=>{
 try{
  $('loadOwnedPool').disabled=true;
  const target=appliedPartyLoad;
  const res=await api('party/owned-candidates',{});
  if(target!==appliedPartyLoad){status('切り替えたパーティの候補には追加していません。');return}
  const items=Array.isArray(res.items)?res.items:[];
  if(!items.length){status('手持ち一覧（確認済み個体）に登録がありません。不足個体分析から登録してください。');return;}
  const {added,total}=mergeOwnedIntoPool(items);
  const megaCount=items.filter(x=>isPartyMegaSpecies(x.species,catalog[x.species])).length;
  status('手持ちから '+items.length+'件（うちメガ個体 '+megaCount+'件）を取得し、候補プールへ '+added+'件追加しました（合計 '+total+'件）');
 }catch(e){if(e.partyField){revealPartyFieldError(e)}status(e.message);}finally{$('loadOwnedPool').disabled=false;}
};
function populateSaved(items,selected=partyId){$('saved').replaceChildren(new Option('読み込むパーティを選ぶ',''));items.forEach(x=>$('saved').append(new Option(x.name,x.id)));$('saved').value=selected||'';}
async function setup(){
 const [cat,presets,saved,defaults]=await Promise.all([api('catalog'),api('meta-presets'),api('party/list'),api('party/meta-weights')]);
 metaWeightDefaults=defaults.weights||{};restoreMetaWeightValues();
 if(!cat.ready)throw Error('ゲームデータがまだ準備中です');catalog=cat.species;partyMoveNames=cat.moves||{};partyMetaState=presets;metaItems=presets.items;
 populatePartyMetaSelect(metaItems,presets.default_id);syncPartyMetaControls();setupField(cat);
 populateSaved(saved.items);renderMon();await loadMetaWeightRows();if(!rosterEditors.enemy){rosterEditors.enemy=partyRosterEditor('enemy',6);rosterEditors.pool=partyRosterEditor('pool',48);rosterEditors.strategyEnemy=partyRosterEditor('strategyEnemy',6);rosterEditors.hypotheses=partyRosterEditor('hypotheses',8);}$('workspace').hidden=false;$('auth').hidden=true;$('partyLibraryOpen').hidden=false;$('analyze').disabled=false;status('6体を入力して分析できます。すべて空なら候補から提案します','idle');consumePartyHandoff();partyShowTab('compose');if(location.hash==='#select-only-practice')tab('selection');}
$('login').onclick=async()=>{key=$('key').value.trim();try{await setup();if(key)await api('session',{}).catch(()=>{})}catch(e){$('workspace').hidden=false;status(e.message)}};
let savingParty=false,savingPartyTarget=null,pendingPartyLoad=null,savedBattleSnapshot=null,partyLoadTicket=0,appliedPartyLoad=0;
function partyBattleState(members=getMon(),rules=partyRulePayload()){
 return JSON.stringify([members.map(({species,fast,charged1,charged2,charged3,atk,def,hp,level_override,mega_level})=>[
  species,fast,charged1,charged2,charged3,atk,def,hp,level_override,mega_level]),rules]);
}
function updatePartyBattleLink(){
 partyAutoSelectedSwap.refresh();
 const root=$('partyBattleHandoff'),link=$('partyBattleLink'),hint=$('partyBattleSaveHint');
 const battle=selectionPracticeTarget();
 const handoff=savedBattleSnapshot;
 root.hidden=!battle||!handoff;
 let matches=false;
 if(!root.hidden){try{matches=partyId===handoff.id&&revision===handoff.revision&&partyBattleState()===handoff.state&&
  getMon().every(row=>row.species);}catch(_){}}
 link.hidden=!matches;hint.hidden=!battle||!handoff||matches;
 if(matches){
  link.href=battle.getAttribute('href')+'#'+new URLSearchParams({party:handoff.id,revision:String(handoff.revision)});
 }else link.removeAttribute('href');
 return matches;
}
$('partyBattleLink').addEventListener('click',e=>{if(!updatePartyBattleLink())e.preventDefault();});
// Identity selections are independent from combatant/candidate dedup keys.
let partyOwnedDraft=null;
function partyOwnedStamp(){
 return JSON.stringify([inputRevision,getMon().map(m=>[m.species,m.atk,m.def,m.hp])]);
}
function partyOwnedReset(message=''){
 partyOwnedDraft=null;
 $('partyOwnedBindingSlots').replaceChildren();
 $('partyOwnedBindingMessage').textContent=message;
}
function partyOwnedPayload(members){
 if(!partyOwnedDraft)return {};
 if(partyOwnedDraft.stamp!==partyOwnedStamp()){
  if(partyOwnedDraft.explicit)throw Error('編成を変更したため、手持ちの紐付けを再確認してください。');
  $('partyOwnedBindingMessage').textContent='編成変更後の紐付けは再確認してください。以前の保護記録は解除しません。';
  return {};
 }
 if(partyOwnedDraft.slots.some(x=>x===undefined))throw Error('各枠の手持ち、または紐付け解除を選んでください。');
 return {owned_bindings:{ledger_revision:partyOwnedDraft.ledger,slots:partyOwnedDraft.slots}};
}
function partyOwnedChoiceValue(value,records,prior){
 if(value==='defer')return 'defer';
 if(value==='')return null;
 if(value==='prior'&&prior)return prior;
 if(typeof value==='string'&&value.startsWith('record:')){
  const record=records.get(value.slice('record:'.length));
  if(record&&typeof record.instance_id==='string')return record;
 }
 throw Error('保有個体の選択を確認してください。');
}
$('partyOwnedBindingLoad').onclick=async()=>{
 const target=partyId,rev=revision,stamp=partyOwnedStamp(),members=getMon();
 const button=$('partyOwnedBindingLoad');button.disabled=true;
 const current=()=>target===partyId&&rev===revision&&stamp===partyOwnedStamp();
 const previous=partyOwnedDraft?.stamp===stamp?partyOwnedDraft.slots:[];
 const valid=m=>m.species&&[m.atk,m.def,m.hp].every(Number.isSafeInteger);
 try{
  // A lookup only reads exact form and IV; one bounded page per populated slot.
  // The owner ledger revision obtained by the first response fences every page.
  const first=members.find(valid);
  if(!first)throw Error('手持ちを確認するにはポケモンと個体値を入力してください。');
  const query=(m,after,ledger)=>({species:m.species,atk:m.atk,def:m.def,hp:m.hp,...(after?{after}:{}),...(ledger===undefined?{}:{ledger_revision:ledger})});
  const seed=await api('party/owned-candidates',{identity_lookup:query(first)});
  if(!current())return;
  if(!Number.isSafeInteger(seed.ledger_revision)||!Array.isArray(seed.items))throw Error('手持ち台帳を確認できませんでした。');
  const draft={ledger:seed.ledger_revision,slots:members.map(m=>m.species?'defer':null),stamp,explicit:true};
  const wrap=$('partyOwnedBindingSlots');wrap.replaceChildren();
  partyOwnedDraft=draft;
  const statusNames={confirmed_owned:'保有確認済み',confirmed_absent:'未所持確認済み',unknown:'保有不明'};
  for(const [i,m] of members.entries()){
   if(!m.species)continue;
   const label=node('div',null,'party-owned-slot');label.append(node('strong',(i+1)+'枠目 '+partyDisplay(m.species)));
   if(!valid(m)){label.append(node('p','個体値を入力すると検索できます。紐付けは保留します。','note'));wrap.append(label);continue;}
   const select=node('select');select.setAttribute('aria-label',(i+1)+'枠目の実保有個体');
   const note=node('p','未読み込み','note');
   const more=node('button','続きの個体を確認');more.type='button';more.hidden=true;
   const load=node('button','この枠の手持ちを確認');load.type='button';
   select.append(new Option('紐付けの判断を保留（以前の保護を維持）','defer'),new Option('この枠の紐付けを解除',''));
   const records=new Map();let cursor=null,loaded=false,pending=false;
   // Preserve a previously verified explicit choice only if the server still
   // accepts its revision; it was not inferred from a matching IV.
   const old=previous[i];
   if(old&&typeof old==='object'&&Number.isSafeInteger(old.revision)&&partyOwnedDraft===draft){
    const opt=new Option('以前の確認済み個体（CP '+old.current_cp+'）','prior');
    select.append(opt);select.value='prior';draft.slots[i]=old;
   }
   function choose(){
    const val=select.value;
    draft.slots[i]=partyOwnedChoiceValue(val,records,old);
    partyMarkSaved(false);
   }
   select.onchange=choose;
   const active=()=>current()&&partyOwnedDraft===draft;
   async function page(initial=false,provided=null){
    if(!active()||pending)return;
    pending=true;load.disabled=true;more.disabled=true;
    note.textContent=loaded?'続きの個体を取得中…':'手持ちを確認中…';
    try{
     const data=provided||await api('party/owned-candidates',{identity_lookup:query(m,initial?null:cursor,draft.ledger)});
     if(!active())return;
     if(data.ledger_revision!==draft.ledger||!Array.isArray(data.items)||typeof data.has_more!=='boolean'||
       (data.has_more&&(typeof data.next_after!=='string'||data.next_after===cursor)))throw Error('保有個体が更新されました。読み込み直してください。');
     for(const r of data.items){
      if(typeof r.instance_id!=='string'||!Number.isSafeInteger(r.instance_revision)||records.has(r.instance_id))continue;
      const bindable=r.state==='confirmed_owned'&&r.bindable===true&&Number.isSafeInteger(r.current_cp);
      const statusText=statusNames[r.state]||'状態を確認できません';
      const moveText=r.moves_status==='single_charged'?' ／ ゲージ技1つ':r.moves_status==='unobserved'?' ／ 技未確認':'';
      const opt=new Option(statusText+' ／ CP '+(r.current_cp??'不明')+' ／ 個体 '+r.instance_id.slice(-8)+moveText,'record:'+r.instance_id);
      opt.disabled=!bindable;
      records.set(r.instance_id,bindable?{instance_id:r.instance_id,revision:r.instance_revision,current_cp:r.current_cp}:null);
      select.append(opt);
     }
     loaded=true;cursor=data.next_after;more.hidden=!data.has_more;load.hidden=true;
     const selectable=[...records.values()].filter(Boolean).length;
     note.textContent=selectable+'件の選択可能な個体 ／ '+records.size+'件の記録'+
       (data.has_more?'（未取得の続きがあります）':records.size===0?'（該当記録なし。未所持とは限りません）':selectable===0?'（保有不明・未所持・CP未確認のみ）':'（全件確認済み）');
    }catch(e){if(active())note.textContent=e.message+' 紐付け判断を保留できます。';}
    finally{pending=false;load.disabled=false;more.disabled=false;}
   }
   load.onclick=()=>page(true);
   more.onclick=()=>page(false);
   label.append(select,note,load,more);wrap.append(label);
   if(m===first)await page(true,seed);
  }
  partyMarkSaved(false);
  $('partyOwnedBindingMessage').textContent='必要な枠の手持ちを確認してください。保留した枠の保護は解除しません。';
 }catch(e){$('partyOwnedBindingMessage').textContent=e.message;}
 finally{button.disabled=false;}
};
function restorePartyOwnedStatus(response){
 const status=response.owned_binding_status;
 $('partyProtection').checked=status?.protection_enabled!==false;
 $('partyProtection').disabled=!status;
 partyOwnedReset(status?'保存した紐付け：'+status.slots.filter(x=>x.status==='verified').length+
  '件確認済み'+(status.unresolved_count?'／'+status.unresolved_count+'件は再確認が必要':''):'保有個体の紐付けは未確認です。');
 // Do not send a null unlink for stale/ambiguous evidence automatically.
 if(status&&Number.isSafeInteger(status.ledger_revision)&&!status.unresolved_count&&
   status.slots.some(x=>x.status==='verified')&&status.slots.every(x=>x.status!=='stale')){
  partyOwnedDraft={ledger:status.ledger_revision,stamp:partyOwnedStamp(),explicit:false,
    slots:getMon().map((_,i)=>{const x=status.slots[i];return x?.status==='verified'?{instance_id:x.instance_id,revision:x.revision,current_cp:x.current_cp}:null;})};
 }
}
$('partyProtection').onchange=()=>partyMarkSaved(false);
function partySavePayload(asNew){
 const members=getMon();
 return {...partyOwnedPayload(members),...($('partyProtection').disabled?{}:{protection_enabled:$('partyProtection').checked}),id:asNew?null:partyId,revision:asNew?0:revision,name:$('partyName').value,members,locked_slots:locks(),quality_locks:qualityLocks(),
  manual_iv_candidates:partyManualIvSnapshot(members),
  meta_preset_id:$('meta').value,meta_sha256:metaItems.find(x=>x.id===$('meta').value)?.sha256,group_weights:getWeights(),
  ...partyRulePayload(),
  strategy:{...getStrategy(),enemy_csv:$('strategyEnemy').value},strategy_refinement:$('strategyRefinement').checked,opponents:partyRosterRows('enemy'),candidate_pool:partyRosterRows('pool'),
  opponent_uncertainty:$('opponentUncertainty').checked,opponent_hypotheses:partyRosterRows('hypotheses')};
}
// Compare raw draft fields too: pending edits may be partial/invalid and cannot be parsed.
function partyLoadDraftStamp(){
 return JSON.stringify([inputRevision,$('partyName').value,$('partyProtection').checked, JSON.stringify(partyOwnedDraft?.slots||[]),
  [...$('members').querySelectorAll('input,select,textarea')].map(x=>[x.value,x.checked,x.dataset.species])]);
}
async function saveParty(asNew=false,feedback=null){
 if(savingParty){if(feedback)feedback.textContent='別の保存処理が進行中です。';return false;}
 savingParty=true;
 const snapshotId=partyId,snapshotRevision=revision,loaded=appliedPartyLoad;
 try{
 const obj=partySavePayload(asNew),sent=JSON.stringify(obj);
 let r;
 savingPartyTarget=obj.id;
 if(obj.id&&pendingPartyLoad?.id===obj.id)pendingPartyLoad.saveConflict=true;
 try{await flushMetaWeights();r=await api('party/save',obj);}
 finally{savingPartyTarget=null;}
 if(!r.saved||!r.id)throw Error('保存を確認できませんでした。');
 if(loaded!==appliedPartyLoad)return true;
 let dirty=true;try{dirty=sent!==JSON.stringify(partySavePayload(asNew));}catch(_){}
 if(partyId===snapshotId&&revision===snapshotRevision){
  partyId=r.id;revision=r.revision;
  savedBattleSnapshot={id:partyId,revision,state:partyBattleState(obj.members,{ruleset:obj.ruleset,...(obj.mega_rules?{mega_rules:obj.mega_rules}:{})})};
  updatePartyBattleLink();
  $('partyState').textContent='保存中のパーティ: '+obj.name+'（revision '+revision+'）';
 }
 partyMarkSaved(!dirty);
 const unsaved='送信時点の内容を保存しました。以降の編集は未保存です。';
 status(dirty?unsaved:'保存済み。自分・相手・詳細戦略を記録しました。revision '+r.revision);
 if(feedback)feedback.textContent=dirty?unsaved:feedback===$('partyLibraryMessage')
  ?'保存しました。':'保存しました。上部の「切り替え・保存」から読み込めます。';
 const refreshTicket=partyLoadTicket,refreshSelection=$('saved').value;
 try{
  const items=(await api('party/list')).items;
  if(loaded===appliedPartyLoad&&refreshTicket===partyLoadTicket&&refreshSelection===$('saved').value)populateSaved(items,partyId);
 }catch(e){
  if(loaded===appliedPartyLoad&&refreshTicket===partyLoadTicket){
   const message=(dirty?unsaved+' ':'保存は完了しましたが')+'一覧の更新に失敗: '+e.message;
   status(message);if(feedback)feedback.textContent=message;
  }
 }
 return true;
 }catch(e){if(loaded===appliedPartyLoad){if(e.partyField)revealPartyFieldError(e);else{status(e.message);if(feedback)feedback.textContent=e.message;}}return false;}
 finally{savingParty=false;}
}
$('partyLibraryOpen').onclick=()=>{
 const panel=$('partyLibrary');
 if(panel.open)return;
 $('partyLibraryMessage').textContent='';
 panel.showModal();
};
$('partyLibraryClose').onclick=()=>$('partyLibrary').close();
$('partyLibrary').onclose=()=>{
 const panel=$('partyLibrary'),opener=$('partyLibraryOpen'),focused=document.activeElement;
 // The browser normally restores the opener. A deferred close must not steal a newer focus.
 if(!panel.open&&!document.querySelector('dialog[open]')&&!opener.hidden&&
    (!focused||focused===document.body||panel.contains(focused)))opener.focus();
};
$('save').onclick=()=>saveParty(false,$('partyLibraryMessage'));
$('saveAs').onclick=()=>saveParty(true,$('partyLibraryMessage'));
$('load').onclick=async()=>{
 const id=$('saved').value,messageBox=$('partyLibraryMessage'),loading='読み込み中…';
 if(id&&id===savingPartyTarget){
  messageBox.textContent='このパーティを保存中です。保存結果を確認してから読み込んでください。';
  return;
 }
 const ticket=++partyLoadTicket,draft=partyLoadDraftStamp(),attempt={id,saveConflict:false};
 const current=()=>ticket===partyLoadTicket&&!attempt.saveConflict&&draft===partyLoadDraftStamp();
 let committing=false;
 try{
 if(!id)throw Error('読み込むパーティを選んでください');
 pendingPartyLoad=attempt;messageBox.textContent=loading;
 const p=await api('party/get',{id,include_owned_bindings:true}).catch(()=>api('party/get',{id}));
 if(!current()||id===savingPartyTarget)return;
 committing=true;++appliedPartyLoad;
 partyId=p.id;revision=p.revision;$('partyName').value=p.name;
 megaFormOverrides={};manualSwapEditedRow=null;
 restorePartyRules(p.ruleset,p.mega_rules);
 clearQualityResult();renderMon((p.members||[]).map((m,i)=>({...m,quality_lock:p.quality_locks?.[i],locked:(p.locked_slots||[]).includes(i),
  owned_ivs_text:partyManualIvText(p.manual_iv_candidates,m,i)})));
 if(metaItems.some(x=>x.id===p.meta_preset_id))$('meta').value=p.meta_preset_id;
 restoreMetaWeightValues(p.group_weights);
 const csv=rows=>(rows||[]).map(x=>[x.species,x.fast,x.charged1,x.charged2,...(['atk','def','hp'].every(k=>k in x)?[x.atk,x.def,x.hp]:[])].join(',')).join('\n');
 $('enemy').value=csv(p.opponents);$('pool').value=csv(p.candidate_pool);
 rosterEditors.enemy.refresh(p.opponents||[]);rosterEditors.pool.refresh(p.candidate_pool||[]);
 restoreStrategy(p.strategy,csv(p.opponents));
 $('strategyRefinement').checked=p.strategy_refinement!==false;
 $('opponentUncertainty').checked=p.opponent_uncertainty===true;
 $('hypotheses').value=csv(p.opponent_hypotheses);rosterEditors.hypotheses.refresh(p.opponent_hypotheses||[]);
 latest=null;lastReportRevision=-1;$('swapAdvice').replaceChildren();$('weakResult').replaceChildren();$('selectionResult').replaceChildren();
 $('strategyResult').replaceChildren();delete $('strategyResult').dataset.calculated;
 inputRevision++;checkOpponentPatterns();restorePartyOwnedStatus(p);savedBattleSnapshot={id:partyId,revision,state:partyBattleState()};updatePartyBattleLink();$('partyState').textContent='保存中のパーティ: '+p.name+'（revision '+revision+'）';
 const message='読み込みました。自分・相手・詳細戦略を復元しました';
 status(message);$('partyLibraryMessage').textContent=message;
 // Apply the whole saved snapshot in one turn. Metadata may finish later but never writes the draft.
 partyMarkSaved(true);
 const loadedDraft=partyLoadDraftStamp();
 void loadMetaWeightRows(()=>ticket===partyLoadTicket&&loadedDraft===partyLoadDraftStamp());
}catch(e){if(committing||current()){status(e.message);messageBox.textContent=e.message;}}
 finally{
  if(pendingPartyLoad===attempt)pendingPartyLoad=null;
  if(ticket===partyLoadTicket&&messageBox.textContent===loading)messageBox.textContent='読み込み結果は反映されませんでした。';
 }
};
 let megaFormOverrides={},manualSwapEditedRow=null;
 $('workspace').addEventListener('input',e=>{
  if(e.target?.closest?.('#partyOverview,#partyLineup,#partyPages,#partyCup,#ownedOnly,#partyReviewNumbers'))return;
  if(e.target&&e.target.closest&&e.target.closest('#partyScenarios,#partyFieldResult,#megaImportanceSection,#manualSwapSection,#partyMetaEditor,#saveBuiltParty,#partyName,#partyOwnedBindingPanel,#partyProtection,#tournamentVertexReview,#tournamentRegistry'))return;
  closeWinningLines();clearQualityResult();$('partyFieldResult').replaceChildren();inputRevision++;partyResetView();$('partyCurrentTable').hidden=true;
  $('ownedBuildResult').replaceChildren();
  megaFormOverrides={};
  manualSwapEditedRow=null;
  const root=$('strategyResult');if(root.dataset.calculated&&!root.querySelector('[data-stale]')){const msg=node('p','入力が変更されています。以下は以前の条件の結果です。再計算してください。');msg.dataset.stale='true';root.prepend(msg)}
  updatePartyBattleLink();refreshManualSwapControls();
 });
// Check after the existing revision and editor handlers. Filters stop propagation.
function checkOpponentPatterns(){
 for(const root of document.querySelectorAll('.opp-plans'))root.checkPatterns?.();
}
for(const event of ['input','change','click'])$('workspace').addEventListener(event,checkOpponentPatterns);
function baseSpeciesForSwap(sid){
 return String(sid||'').replace(/_shadow-shadow$/,'_shadow').replace(/_shadow$/,'').replace(/_(?:mega|primal)(?:_[xy])?$/,'');
}
function quickFormsForSpecies(sid){
 if(!sid||!catalog||!Object.keys(catalog).length)return [];
 const base=baseSpeciesForSwap(sid);
 const candidates=[base,base+'_shadow',base+'_mega',base+'_mega_x',base+'_mega_y',base+'_primal'];
 const seen=new Set();
 const out=[];
 for(const c of candidates){
  if(!c||c===sid||seen.has(c)||!catalog[c])continue;
  seen.add(c);out.push(c);
 }
 return out;
}
function collectSharedMovesets(members){
 const out={};
 if(typeof sharedDefaultMoveset!=='function')return out;
 const ids=new Set();
 for(const m of members||[]){
  if(!m||!m.species)continue;
  ids.add(m.species);
  for(const f of quickFormsForSpecies(m.species))ids.add(f);
 }
 for(const sid of ids){
  const found=sharedDefaultMoveset(sid,catalog[sid]);
  if(found)out[sid]=found;
 }
 return out;
}
function moveSourceLabel(src){
 return {party_slot:'パーティ設定',shared_moveset:'厳選共有技',override:'分析用変更',template:'同種族引継',catalog_default:'推奨技',fallback:'仮技'}[src]||'';
}
function createMoveEditorRow(sid,initialRow,options={}){
 const entry=catalog[sid]||{};
 const fasts=entry.fastMoves||[];
 const chargeds=entry.chargedMoves||[];
 const extras=partyExtraChargedMoves(entry);
 const isMega=isPartyMegaSpecies(sid,entry);
 const box=node('div',null,'mega-form-move-box');
 const heading=node('h4',options.title||partyDisplay(sid));
 if(options.source){
  const badge=node('span',moveSourceLabel(options.source),'move-source-badge'+(options.source==='shared_moveset'?' shared':options.source==='override'?' override':''));
  if(badge.textContent)heading.append(badge);
 }
 box.append(heading);
 const fields=node('div',null,'fields');
 const selects={};
 for(const [k,label,pool] of [['fast','通常技',fasts],['charged1','ゲージ技1',chargeds],['charged2','ゲージ技2',chargeds]]){
  const lbl=node('label',label),sel=node('select');
  sel.setAttribute('aria-label',(options.ariaPrefix||partyDisplay(sid))+' '+label);
  if(k==='charged2'&&new Set(pool).size===1){
   sel.append(new Option('なし',''));sel.disabled=true;
  }else for(const m of pool)sel.append(new Option(partyMoveLabel(m),m));
  if(initialRow[k]&&pool.includes(initialRow[k]))sel.value=initialRow[k];
  selects[k]=sel;lbl.append(sel);fields.append(lbl);
 }
 function syncChoice(){
  const one=selects.charged1,two=selects.charged2;
  if(one.value===two.value){
   const alt=chargeds.find(m=>m!==one.value);
   if(alt)two.value=alt;
  }
  for(const s of [one,two])for(const o of s.options)o.disabled=o.value===(s===one?two.value:one.value);
  if(selects.charged3){
   for(const o of selects.charged3.options)o.disabled=!!o.value&&(o.value===one.value||o.value===two.value);
   if(selects.charged3.value&&(selects.charged3.value===one.value||selects.charged3.value===two.value))selects.charged3.value='';
  }
 }
 selects.charged1.onchange=()=>{syncChoice();options.onChange?.(readValues());};
 selects.charged2.onchange=()=>{syncChoice();options.onChange?.(readValues());};
 selects.fast.onchange=()=>{options.onChange?.(readValues());};
 if(isMega){
  const mlLbl=node('label','メガレベル'),mlSel=node('select');
  mlSel.setAttribute('aria-label',(options.ariaPrefix||partyDisplay(sid))+' メガレベル');
  for(const [v,t] of [['1','1（基礎）'],['2','2（高レベル）'],['3','3（MAX）'],['4','4（スーパーMAX）']])mlSel.append(new Option(t,v));
  const defMl=Array.isArray(entry.tags)&&entry.tags.includes('supermega')?'4':'3';
  mlSel.value=initialRow.mega_level!=null&&['1','2','3','4'].includes(String(initialRow.mega_level))?String(initialRow.mega_level):defMl;
  mlSel.onchange=()=>{options.onChange?.(readValues());};
  selects.mega_level=mlSel;mlLbl.append(mlSel);fields.append(mlLbl);
  if(extras.length){
   const c3Lbl=node('label','追加ゲージ技（3つ目）'),c3Sel=node('select');
   c3Sel.setAttribute('aria-label',(options.ariaPrefix||partyDisplay(sid))+' 追加ゲージ技（3つ目）');
   c3Sel.append(new Option('なし',''));
   for(const m of extras)c3Sel.append(new Option(partyMoveLabel(m),m));
   c3Sel.value=initialRow.charged3&&extras.includes(initialRow.charged3)?initialRow.charged3:'';
   c3Sel.onchange=()=>{syncChoice();options.onChange?.(readValues());};
   selects.charged3=c3Sel;c3Lbl.append(c3Sel);fields.append(c3Lbl);
  }
 }
 syncChoice();
 box.append(fields);
 function readValues(){
  const out={species:sid,fast:selects.fast.value,charged1:selects.charged1.value,charged2:selects.charged2.value};
  if(isMega&&selects.mega_level)out.mega_level=Number(selects.mega_level.value);
  if(isMega&&selects.charged3)out.charged3=selects.charged3.value;
  return out;
 }
 const tools=node('div',null,'tools');
 tools.style.marginTop='8px';
 if(options.applyLabel&&options.onApply){
  const applyBtn=node('button',options.applyLabel);applyBtn.type='button';
  applyBtn.onclick=()=>options.onApply(readValues());
  tools.append(applyBtn);
 }
 if(typeof saveSharedMoveset==='function'){
  const shareBtn=node('button','厳選設定と共有（保存）');shareBtn.type='button';
  shareBtn.onclick=()=>{
   try{
    const vals=readValues();
    saveSharedMoveset(vals);
    options.onShare?.(vals);
    status(partyDisplay(sid)+'の技構成を厳選アプリと共有保存しました（次回からデフォルトで使用します）。');
   }catch(err){status(err.message);}
  };
  tools.append(shareBtn);
 }
 if(tools.children.length)box.append(tools);
 return {box,readValues};
}
function renderManualSwapMoveEditor(){
 partyAutoSelectedSwap.refresh();
 const wrap=$('manualSwapMovesWrap');
 if(!wrap)return;
 let members=[];try{members=getMon();}catch(_){members=[];}
 const slot=Number($('manualSwapSlot')?.value||0);
 let sid='';
 try{sid=resolveSpeciesFromInput($('manualSwapSearch')?.value||'');}catch(_){sid='';}
 wrap.dataset.swapRenderKey=sid&&catalog[sid]?[slot,sid].join(':'):'';
 if(!sid||!catalog[sid]){
  wrap.hidden=true;wrap.replaceChildren();
  manualSwapEditedRow=null;dropPartySwapStatDraft();
  return;
 }
 if(!manualSwapEditedRow||manualSwapEditedRow.slot!==slot||manualSwapEditedRow.row.species!==sid){
  manualSwapEditedRow={slot,row:buildReplacementRow(sid,members[slot])};
 }
 wrap.hidden=false;
 wrap.replaceChildren();
 const editor=createMoveEditorRow(sid,manualSwapEditedRow.row,{
  title:'交換先の技を確認・変更: '+partyDisplay(sid),
  ariaPrefix:'交換先',
  onChange:vals=>{manualSwapEditedRow={slot,row:{...manualSwapEditedRow.row,...vals}};partyAutoSelectedSwap.refresh();},
  onShare:vals=>{manualSwapEditedRow={slot,row:{...manualSwapEditedRow.row,...vals}};partyAutoSelectedSwap.refresh();},
 });
 wrap.append(editor.box,partySwapStatControls(slot,sid,members[slot]));
}
function refreshManualSwapControls(){
 const sel=$('manualSwapSlot'),quick=$('manualSwapQuickForms');
 if(!sel||!quick)return;
 let members=[];try{members=getMon();}catch(_){members=[];}
 const prev=sel.value;
 sel.replaceChildren();
 members.forEach((m,i)=>{
  const label=(i+1)+'枠目: '+(m&&m.species?partyDisplay(m.species):'未選択');
  sel.append(new Option(label,String(i)));
 });
 sel.append(new Option('交換先から全枠を比較','-1'));
 if(prev!==''&&Number(prev)>=-1&&Number(prev)<members.length)sel.value=prev;
 const idx=Number(sel.value||0);
 const curSid=members[idx]?.species||'';
 quick.replaceChildren();
 const forms=quickFormsForSpecies(curSid);
 if(!forms.length){
  if(curSid)quick.append(node('small','同種族の別形態候補はありません（下の入力欄から任意のポケモンを選べます）。'));
 }else{
  quick.append(node('small','同種族の別形態: '));
  for(const fsid of forms){
   const btn=node('button',partyDisplay(fsid)+'と比較');
   btn.type='button';
   btn.onclick=()=>{$('manualSwapSearch').value=fsid;manualSwapEditedRow=null;renderManualSwapMoveEditor();runManualSwapComparison(idx,fsid);};
   quick.append(btn);
  }
 }
 renderManualSwapMoveEditor();
}
$('manualSwapSlot')?.addEventListener('change',refreshManualSwapControls);
$('manualSwapSearch')?.addEventListener('input',renderManualSwapMoveEditor);
$('manualSwapSearch')?.addEventListener('change',()=>{
 let sid='';try{sid=resolveSpeciesFromInput($('manualSwapSearch')?.value||'');}catch(_){}
 const slot=Number($('manualSwapSlot')?.value||0);
 const key=sid&&catalog[sid]?[slot,sid].join(':'):'';
 if($('manualSwapMovesWrap')?.dataset.swapRenderKey===key)partyAutoSelectedSwap.refresh();
 else renderManualSwapMoveEditor();
});
document.querySelectorAll('.tabs button').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.tab==='weakness')refreshManualSwapControls();}));
function resolveSpeciesFromInput(raw){
 if(typeof resolvePartyName==='function'){
  const sid=resolvePartyName(raw,catalog);
  if(sid)return sid;
 }
 const q=String(raw||'').trim();
 if(!q)return '';
 const lower=q.toLowerCase();
 if(catalog[lower])return lower;
 return '';
}
function buildReplacementRow(sid,template){
 let pool=[];try{pool=partyRosterRows('pool');}catch(_){pool=[];}
 const pooled=pool.find(r=>r.species===sid);
 if(pooled)return {...pooled};
 const entry=catalog[sid]||{};
 const fasts=entry.fastMoves||[];
 const chargeds=entry.chargedMoves||[];
 const extras=partyExtraChargedMoves(entry);
 const shared=typeof sharedDefaultMoveset==='function'?sharedDefaultMoveset(sid,entry):null;
 const dm=entry.default_moves&&typeof entry.default_moves==='object'?entry.default_moves:null;
 const defs=Array.isArray(entry.defaultMoves)?entry.defaultMoves:[];
 let fast=dm&&fasts.includes(dm.fast)?dm.fast:(defs[0]&&fasts.includes(defs[0])?defs[0]:(fasts[0]||''));
 let c1=dm&&chargeds.includes(dm.charged1)?dm.charged1:(defs[1]&&chargeds.includes(defs[1])?defs[1]:(chargeds[0]||''));
 let c2=(dm&&chargeds.includes(dm.charged2)&&dm.charged2!==c1)?dm.charged2:((defs[2]&&chargeds.includes(defs[2])&&defs[2]!==c1)?defs[2]:(chargeds.find(m=>m!==c1)||''));
 const sameFamily=Boolean(template&&baseSpeciesForSwap(template.species)===baseSpeciesForSwap(sid));
 if(sameFamily){
  if(fasts.includes(template.fast))fast=template.fast;
  if(partyChargedPair(chargeds,template.charged1,template.charged2)){
   c1=template.charged1;c2=template.charged2;
  }
 }
 if(shared){
  fast=shared.fast;c1=shared.charged1;c2=shared.charged2;
 }
 const row={species:sid,fast,charged1:c1,charged2:c2};
 if(sameFamily&&[template.atk,template.def,template.hp].every(v=>Number.isInteger(v)&&v>=0&&v<=15)){
  row.atk=template.atk;row.def=template.def;row.hp=template.hp;
 }
 if(isPartyMegaSpecies(sid,entry)){
  if(shared?.mega_level!=null)row.mega_level=shared.mega_level;
  else if(sameFamily&&Number.isInteger(template.mega_level))row.mega_level=template.mega_level;
  if(shared?.charged3&&extras.includes(shared.charged3))row.charged3=shared.charged3;
  else if(sameFamily&&template.charged3&&extras.includes(template.charged3))row.charged3=template.charged3;
 }
 return row;
}
function partySwapSummaryComplete(summary){
 return summary?.before?.complete===true&&summary?.after?.complete===true;
}
function partySwapScopeText(scope){
 if(!scope)return '';
 return '順位・全体数値：重要度付きメタ '+scope.ranking_meta_rows+' 技構成（指定相手'+scope.specified_opponent_rows+'体は相性表のみ）。相性表は同じポケモンをまとめ、最大'+scope.display_cap+'件：'+scope.display_rows+' / '+scope.distinct_target_rows+'件（省略'+scope.display_omitted_rows+'件）。計算全体とは区別します。';
}
function openSwapComparisonDialog(res,isCurrent,dynamicOut=null){
 const cmp=res.comparison,labels=res.labels||{};
 const disp=id=>partyDisplay(labels[id]?.species||id);
 const fmt=v=>(100*v).toFixed(1)+'%';
 const signedPct=v=>(v>=0?'+':'')+(100*v).toFixed(1)+'%';
 const signedNum=v=>(v>=0?'+':'')+v.toFixed(3);
 let dlg=document.querySelector('dialog.manual-swap-dialog');
 if(!dlg){dlg=node('dialog',null,'party-comparison manual-swap-dialog');dlg.setAttribute('aria-label','パーティの相性比較（1体交換）');$('weakness').append(dlg);}
 dlg.replaceChildren();
 const header=node('div',null,'compare-header'),close=node('button','比較を閉じる');
 header.append(node('h2','1体交換の相性比較: '+disp(cmp.old)+' → '+disp(cmp.new)),close);
 dlg.append(header);
 const content=node('div',null,'compare-content');dlg.append(content);
 const prevOverflow=document.body.style.overflow;
 close.onclick=()=>dlg.close();
 dlg.onclose=()=>{document.body.style.overflow=prevOverflow;};
 document.body.style.overflow='hidden';
 dlg.showModal();

 const controls=node('div',null,'compare-controls');
 controls.addEventListener('input',e=>e.stopPropagation());
 function mkSelect(title,options,value){const l=node('label',title),x=node('select');
  x.setAttribute('aria-label',title);for(const [v,t] of options)x.append(new Option(t,String(v)));x.value=String(value);l.append(x);controls.append(l);return x;}
 const own=mkSelect('自分のシールド',[[0,'0枚'],[1,'1枚'],[2,'2枚']],2);
 const enemy=mkSelect('相手のシールド',[[0,'0枚'],[1,'1枚'],[2,'2枚']],2);
 const mode=mkSelect('比較表示',[['summary','全体の対応力（差分ハイライト）'],['slots','ポケモン別の相性']],'summary');
 content.append(controls);

 const scopeText=partySwapScopeText(res.comparison_scope);if(scopeText)addLine(content,scopeText);
 if(!partySwapSummaryComplete(cmp.by_shield?.['2-2']))
  addLine(content,'2対2は未計算・順位未確定です。比較できる盾条件でのみ手動交換できます。');
 const metricsBox=node('div',null,'completion-card');content.append(metricsBox);
 const applyBtn=node('button','この交換をパーティに反映（'+(cmp.slot+1)+'枠目を変更）');
 applyBtn.type='button';
 applyBtn.onclick=()=>{
  if(!isCurrent()){
   dlg.close();
   status('比較後に入力が変わりました。交換は反映していません。再比較してください。');
   return;
  }
  if(locks().includes(cmp.slot)||hasQualityLock(cmp.slot)){status('この枠には固定条件があります。');return;}
  if(!partySwapSummaryComplete(cmp.by_shield?.[own.value+'-'+enemy.value])){
   status('選択した盾条件では比較が未計算です。交換は反映していません。');return;
  }
  const cur=getMon();
  cur[cmp.slot]={...res.replacement};
  renderSwapPreservingLocks(cur);refreshManualSwapControls();inputRevision++;
  latest=null;lastReportRevision=-1;
  for(const id of ['swapAdvice','weakResult','selectionResult','strategyResult','manualSwapResult','result']){
   $(id).replaceChildren();
  }
  delete $('strategyResult').dataset.calculated;
  dlg.close();
  status((cmp.slot+1)+'枠目を '+disp(cmp.new)+' に変更しました。再分析してください。');
 };
 content.append(applyBtn);
 if(dynamicOut){
  const dynamic=node('details');dynamic.open=true;
  dynamic.append(node('summary','動的比較（選出順を固定）'),dynamicOut);content.append(dynamic);
  dlg.addEventListener('close',()=>partyAutoSelectedSwap.closed(dynamicOut),{once:true});
 }

 const opponent=node('h3',null,'compare-opponent'),paging=node('div',null,'tools compare-paging'),outer=node('div',null,'compare-scroll');
 const previous=node('button','前へ'),next=node('button','次へ'),info=node('span');
 paging.append(previous,info,next);content.append(opponent,paging,outer);
 let page=0;
 const symbol=v=>v==null?'?':v>=550?'○':v<=450?'×':'△';
 const tone=v=>v==null?'heat-unknown':v>=550?'heat-win':v<=450?'heat-loss':'heat-mid';
 function stats(row){const r=row?.ratings||[];return r.length!==6||r.some(x=>x==null)?{best:null,answers:null}:{best:Math.max(...r),answers:r.filter(x=>x>500).length};}

 function draw(){
  const key=own.value+'-'+enemy.value;
  const s=cmp.by_shield?.[key];
  const complete=partySwapSummaryComplete(s);
  applyBtn.disabled=!complete;
  applyBtn.textContent=complete?'この交換をパーティに反映（'+(cmp.slot+1)+'枠目を変更）':'比較未計算のため反映不可';
  metricsBox.replaceChildren();
  addLine(metricsBox,'シールド条件: 自分 '+own.value+'枚 / 相手 '+enemy.value+'枚');
  if(!complete)addLine(metricsBox,'未計算の対面があるため全体の補完率・深刻度・改善／悪化件数は比較できません。相性表には確認できた対面のみ表示します。');
  if(!s){outer.replaceChildren(node('p','選択したシールド条件のデータがありません。'));return;}
  if(complete){
   addLine(metricsBox,'補完率: '+fmt(s.before.coverage)+' → '+fmt(s.after.coverage)+'（'+signedPct(s.coverage_delta)+'）');
   addLine(metricsBox,'深刻度: '+s.before.severity0.toFixed(3)+' → '+s.after.severity0.toFixed(3)+'（'+signedNum(s.severity_delta)+'）');
   if(Number.isFinite(s.before.backup_coverage)&&Number.isFinite(s.after.backup_coverage))
    addLine(metricsBox,'2体目の余裕（Rating 500〜550を0〜100%に換算）: '+fmt(s.before.backup_coverage)+' → '+fmt(s.after.backup_coverage));
   addLine(metricsBox,'改善した相手: '+s.benefit_count+'件 / 悪化した相手: '+s.cost_count+'件');
  }
  if(res.mega_policy&&res.mega_policy.max_megas_in_three===0&&isPartyMegaSpecies(res.replacement?.species,catalog[res.replacement?.species])){
   addLine(metricsBox,'※ 現在の大会ルール（3体選出メガ0体）では対戦選出にメガ枠を使えません。');
  }

  const before=s.before_heatmap||[],after=s.after_heatmap||[];
  const afterMap=new Map(after.map(r=>[r.opponent,r]));
  const rows=before.map(r=>({before:r,after:afterMap.get(r.opponent)}));
  const table=node('table',null,'heatmap compare-heatmap'),thead=node('thead'),head=node('tr');
  table.dataset.shields=key;table.dataset.mode=mode.value;
  const slots=mode.value==='slots',size=slots?1:10;
  page=Math.max(0,Math.min(page,Math.max(0,Math.ceil(rows.length/size)-1)));
  if(slots)head.append(node('th','交換前'),node('th','交換後'));
  else head.append(node('th','相手'),node('th','交換前'),node('th','交換後'));
  thead.append(head);table.append(thead);const body=node('tbody');
  opponent.textContent=slots&&rows[page]?'対 '+disp(rows[page].before.opponent):'全体の対応力（'+key+' シールド）';

  for(const r of rows.slice(page*size,page*size+size)){
   if(!slots){
    const tr=node('tr');tr.append(node('th',disp(r.before.opponent)));
    const va=stats(r.before),vb=stats(r.after);
    const tdA=node('td');tdA.className=tone(va.best);
    tdA.append(node('span',va.best==null?'?':symbol(va.best)+' '+va.best),node('small',va.answers==null?'未計算':'勝てる担当 '+va.answers+'体'));
    const tdB=node('td');tdB.className=tone(vb.best);
    let diffLabel='';
    if(va.best!=null&&vb.best!=null){
     if(vb.answers>va.answers||(vb.answers===va.answers&&vb.best>va.best)){tdB.classList.add('diff-gain');diffLabel='改善 +'+(vb.best-va.best);}
     else if(vb.answers<va.answers||(vb.answers===va.answers&&vb.best<va.best)){tdB.classList.add('diff-loss');diffLabel='悪化 '+(vb.best-va.best);}
    }
    tdB.append(node('span',vb.best==null?'?':symbol(vb.best)+' '+vb.best),node('small',vb.answers==null?'未計算':'勝てる担当 '+vb.answers+'体'));
    if(diffLabel)tdB.append(node('small',diffLabel,'diff-tag'));
    tr.append(tdA,tdB);body.append(tr);
   }else{
    for(let i=0;i<6;i++){
     const tr=node('tr');
     const va=r.before?.ratings?.[i]??null,vb=r.after?.ratings?.[i]??null;
     const tdA=node('td');tdA.className=tone(va);
     tdA.append(node('strong',disp(cmp.before_roster[i])),node('span',symbol(va)+' '+(va??'?')));
     const tdB=node('td');tdB.className=tone(vb);
     tdB.append(node('strong',disp(cmp.after_roster[i])),node('span',symbol(vb)+' '+(vb??'?')));
     if(va!=null&&vb!=null&&vb!==va){
      tdB.classList.add(vb>va?'diff-gain':'diff-loss');
      tdB.append(node('small',(vb>va?'+':'')+(vb-va),'diff-tag'));
     }
     tr.append(tdA,tdB);body.append(tr);
    }
   }
  }
  table.append(body);outer.replaceChildren(table);
  info.textContent=rows.length?(page*size+1)+'–'+Math.min(rows.length,page*size+size)+' / '+rows.length:'比較データがありません';
  previous.textContent=slots?'前の相手':'前へ';next.textContent=slots?'次の相手':'次へ';
  previous.disabled=page===0;next.disabled=(page+1)*size>=rows.length;
 }
 for(const x of [own,enemy])x.onchange=()=>draw();
 mode.onchange=()=>{page=0;draw();};
 previous.onclick=()=>{page--;draw();};next.onclick=()=>{page++;draw();};
 draw();
 return dlg;
}
function partySlotSwapPayload({readback, selected, slots, sourceRoster, expectedMeta, replacementInput, slot, rules}) {
 const required=['species','fast','charged1','charged2','atk','def','hp','level_override'];
 const owns=(obj,key)=>Object.hasOwn(obj,key);
 const complete=(card)=>{
  if(!card||card.mega_level!=null||card.charged3||!required.every(k=>owns(card,k)))return null;
  if(required.slice(0,4).some(k=>typeof card[k]!=='string'||!card[k])||card.charged1===card.charged2||
     required.slice(4,7).some(k=>!Number.isInteger(card[k])||card[k]<0||card[k]>15)||
     typeof card.level_override!=='number'||!Number.isInteger(card.level_override*2)||card.level_override<1||card.level_override>50)return null;
  return Object.fromEntries(required.map(k=>[k,card[k]]));
 };
 const stamp=card=>JSON.stringify(complete(card));
 if(rules?.ruleset!=='cp1500-lv50'||rules.mega_rules!=null||readback?.kind!=='swap_comparison'||
    !/^[a-f0-9]{64}$/.test(expectedMeta?.sha256||'')||readback.meta?.id!==expectedMeta.id||
    readback.meta?.sha256!==expectedMeta.sha256||readback.comparison?.slot!==slot||
    !Array.isArray(slots)||slots.length!==3||new Set(slots).size!==3||
    slots.some(n=>!Number.isInteger(n)||n<0||n>5)||!Array.isArray(sourceRoster)||sourceRoster.length!==6)return null;
 const index=slots.indexOf(slot);
 if(index<0)return null;
 const own=selected?.own_members?.map(complete),opponent=selected?.opponent_members?.map(complete);
 const replacement=complete(replacementInput);
 if(!replacement||stamp(readback.replacement)!==stamp(replacement)||own?.length!==3||opponent?.length!==3||
    [...own,...opponent].includes(null)||slots.some((i,j)=>stamp(sourceRoster[i])!==stamp(own[j]))||
    stamp(own[index])===stamp(replacement))return null;
 const changed=own.map((c,i)=>i===index?replacement:c);
 if([own,opponent,changed].some(rows=>new Set(rows.map(c=>c.species)).size!==3))return null;
 const mode='same-selected-slot-swap-v1',ruleset_id='cp1500-lv50-v1',quick_three=true,policy='native-standard-both-v1';
 return {
   wire:{mode,quick_three,ruleset_id,selected_index:index,own,opponent,replacement},
   verify:{quick_three,ruleset_id,policy,candidates:[{id:'A',members:own},{id:'B',members:changed}],cases:[{id:'X',members:opponent}]},
 };
}

// Scope: one background, read-only two-cell Native comparison, only after a
// separate static result has been rendered. This module does not edit the roster.
function createPartySlotSwapController({request, verify, afterPaint, paint}) {
 let selection=null, job=null;
 const mounted=new WeakSet();
 const ownText='確定した選出がありません。相手と選出で3体を確定してください。';
 const unsupported='同じ通常GL・選出内の交換枠・技・個体値・PL・メタを確認できないため、静的比較だけを表示します。';
 const stale='条件が変わったため、動的比較結果を表示しません。';
 function safe(test){try{return Boolean(test())}catch(_){return false}}
 function matches(candidate) {
  return candidate&&safe(candidate.current)&&selection===candidate.selection;
 }
 function stop(render) {
  const previous=job; job=null;
  if(previous&&render&&safe(previous.visible))paint(previous.root,{state:'stale',message:stale});
 }
 function forgetSelection() { selection=null; stop(true); }
 function canReadSelection(lock){return Boolean(lock&&safe(lock.isCurrent));}
 function rosterStamp(rows) {
  const keys=['species','fast','charged1','charged2','atk','def','hp','level_override','mega_level','charged3'];
  return Array.isArray(rows)&&rows.length===6
   ?JSON.stringify(rows.map(card=>keys.map(key=>card?.[key]??null)))
   :null;
 }
 function lock({input,selected,isCurrent}) {
  // The caller supplies only its successful explicit selection review. Never
  // derive a trio from the static recommendation, saved roster order, or names.
  forgetSelection();
  if(!input||!selected||!safe(isCurrent)||input.ruleset!=='cp1500-lv50'||input.mega_rules!=null||
     typeof input.meta_preset_id!=='string'||!input.meta_preset_id||!/^[a-f0-9]{64}$/.test(input.meta_sha256||'')||
     !Array.isArray(input.practice_slots)||input.practice_slots.length!==3||
     new Set(input.practice_slots).size!==3||
     input.practice_slots.some(i=>!Number.isInteger(i)||i<0||i>5)||
     !Array.isArray(selected.own_members)||selected.own_members.length!==3||
     !Array.isArray(selected.opponent_members)||selected.opponent_members.length!==3||
     !rosterStamp(input.members)||!rosterStamp(input.opponents))return false;
  selection={
   selected:JSON.parse(JSON.stringify(selected)),slots:input.practice_slots.slice(),
   metaId:input.meta_preset_id,metaSha:input.meta_sha256,
   ownStamp:rosterStamp(input.members),foeStamp:rosterStamp(input.opponents),isCurrent
  };
  return true;
 }
 function read({...args}) {
  const current=selection;
  if(!canReadSelection(current))return {message:ownText};
  const {inputs,slot}=args;
  if(!inputs||!current.slots.includes(slot)||
     current.ownStamp!==rosterStamp(inputs.members)||current.foeStamp!==rosterStamp(inputs.opponents)||
     current.metaId!==inputs.meta_preset_id||current.metaSha!==inputs.meta_sha256)return {message:unsupported};
  const pair=partySlotSwapPayload({readback:args.readback,selected:current.selected,slots:current.slots,
   sourceRoster:inputs.members,expectedMeta:{id:current.metaId,sha256:current.metaSha},
   replacementInput:args.replacement,slot,rules:inputs});
  return {pair,selection:current,message:pair?'':unsupported};
 }
 function accepted(pair,response){
  if(response?.mode!==pair.wire.mode||response.selected_index!==pair.wire.selected_index||
     response.change!==(pair.wire.own[pair.wire.selected_index].species===pair.wire.replacement.species
       ?'same_canonical_form':'different_canonical_form'))return null;
  return verify(response,pair.verify);
 }
 function mount(args) {
  // The same static DOM instance may not start a second request.
  if(!args.root||mounted.has(args.root))return;
  mounted.add(args.root);
  stop(true);
  if(!safe(args.visible)||!safe(args.isCurrent))return;
  const snapshot=read(args);
  if(!snapshot.pair){
   paint(args.root,{state:'uncomputed',message:snapshot.message});
   return;
  }
  const current={
   root:args.root,selection:snapshot.selection,
   visible:args.visible,current:()=>safe(args.isCurrent)&&canReadSelection(snapshot.selection),
  };
  const pair=snapshot.pair;
  job=current;
  const hasJob=()=>job===current&&safe(current.visible)&&matches(current);
  const refresh=()=>{
   if(job===current&&!hasJob()){
    stop(true);return false;
   }
   return hasJob();
  };
  paint(args.root,{state:'planned',pair,message:'静的比較を表示しました。同じ選出順・仮の相手の2試合を試算します。'});
  afterPaint(async()=>{
   if(!refresh())return;
   paint(args.root,{state:'running',pair,message:'動的比較を計算中（最大2試合）。静的比較は引き続き確認できます。'});
   try {
    const response=await request(pair.wire);
    if(!refresh())return;
    const rows=accepted(pair,response);
    if(!rows){
     paint(args.root,{state:'uncomputed',pair,message:'試算の比較条件が一致しなかったため、動的結果は表示しません。'});
     return;
    }
    paint(args.root,{state:'done',pair,rows,counts:response.counts});
   }catch(error){
    if(!refresh())return;
    const code=error?.status;
    const message=code===409||code===429?'計算が混み合っているため、動的比較は未計算です。自動再試行はしません。':
     code===422?'指定した姿・技・個体値・PLを維持できないため、動的比較は未計算です。':
     '動的比較結果を取得できませんでした。静的比較はそのまま利用できます。';
    paint(args.root,{state:'uncomputed',pair,message});
   }
  });
 }
 return {lock,forgetSelection,mount,refresh(){
   if(job&&(!safe(job.visible)||!matches(job)))stop(true);
 },closed(root){if(job?.root===root)stop(false);}};
}

function partySwapExplicitValue(field,value){
 if(typeof value!=='string'||value.trim()==='')return null;
 value=value.trim();
 if(field==='level_override'){
  const parsed=Number(value);
  return /^[0-9]{1,2}(?:\.[05])?$/.test(value)&&Number.isInteger(parsed*2)&&parsed>=1&&parsed<=50?parsed:null;
 }
 const parsed=Number(value);
 return /^[0-9]{1,2}$/.test(value)&&parsed>=0&&parsed<=15?parsed:null;
}
const PARTY_SWAP_STAT_FIELDS=[['atk','攻撃IV'],['def','防御IV'],['hp','HP IV'],['level_override','PL（1〜50、0.5刻み）']];
let partySwapStatDraft=null;
function partySwapStatKey(slot,sid,member){
 return JSON.stringify([slot,sid,...SELECT_PRACTICE_FIELDS.map(field=>member?.[field]??null)]);
}
function dropPartySwapStatDraft(){partySwapStatDraft=null;}
function partySwapStatsInvalid(slot,sid,member){
 if(partySwapStatDraft?.key!==partySwapStatKey(slot,sid,member))return false;
 return PARTY_SWAP_STAT_FIELDS.some(([key])=>{
  const v=partySwapStatDraft.values[key]??'';
  return partySwapStatDraft.bad[key]||(v!==''&&partySwapExplicitValue(key,v)===null);
 });
}
function partySwapStatsFor(slot,sid,member){
 if(partySwapStatDraft?.key!==partySwapStatKey(slot,sid,member))return null;
 const values=PARTY_SWAP_STAT_FIELDS.map(([key])=>[key,partySwapExplicitValue(key,partySwapStatDraft.values[key]??'')]);
 return values.some(([,value])=>value===null)?null:Object.fromEntries(values);
}
function partySwapStatControls(slot,sid,member){
 const key=partySwapStatKey(slot,sid,member);
 if(partySwapStatDraft?.key!==key)partySwapStatDraft={key,values:{},bad:{}};
 const draft=partySwapStatDraft,section=node('details'),intro=node('p'),inputs=node('div',null,'fields');
 section.id='dynamicSwapStatFields';
 section.append(node('summary','交換先の個体値・PL（動的比較用、任意）'),intro,inputs);
 intro.setAttribute('role','status');
 const refresh=()=>{
  intro.textContent=partySwapStatsInvalid(slot,sid,member)
   ?'指定した数値の範囲や刻みを確認してください。'
   :partySwapStatsFor(slot,sid,member)
   ?'指定したIVとPLは仮の交換条件です。静的比較の後、選出と相手が揃えば動的に試算します。元のパーティには保存しません。'
   :'4値を指定しない場合は、以前と同じ静的比較だけを行います。明示していないPLを実個体の値とは扱いません。';
 };
 for(const [field,title] of PARTY_SWAP_STAT_FIELDS){
  const label=node('label','交換先の'+title), input=node('input');
  input.type='number';input.min=field==='level_override'?'1':'0';
  input.max=field==='level_override'?'50':'15';input.step=field==='level_override'?'0.5':'1';
  input.dataset.dynamicStat=field;input.value=draft.values[field]??'';
  input.addEventListener('input',()=>{
   if(partySwapStatDraft!==draft)return;
   draft.values[field]=input.value;draft.bad[field]=input.validity.badInput;
   refresh();partyAutoSelectedSwap.refresh();
  });
  label.append(input);inputs.append(label);
 }
 refresh();
 return section;
}
function paintPartyDynamicSwap(root,view){
 const main=node('p',view.message||'');
 main.setAttribute('role','status');
 root.replaceChildren(main);
 root.dataset.state=view.state;
 if(view.pair){
  const names=rows=>rows.map(row=>partyDisplay(row.species)).join(' → ');
  const {own,opponent,selected_index,replacement}=view.pair.wire;
  addLine(root,'固定選出：'+names(own)+'。'+(selected_index===0?'先発':'控え'+selected_index)+'の'+partyDisplay(own[selected_index].species)+'だけを'+partyDisplay(replacement.species)+'へ交換。');
  addLine(root,'仮の相手（順番固定）：'+names(opponent)+'。通常GL・標準CPUの固定例。実戦勝率ではありません。');
 }
 if(view.state!=='done')return;
 main.textContent=view.counts.completed+' / '+view.counts.requested+' 試合が完走、'+view.counts.uncomputed+'試合は未計算。';
 const labels=[['A','交換前'],['B','交換後']];
 const terminal=row=>row.status==='completed'?PAIR_OUTCOMES[row.outcome]:
  '未計算'+(['timeout','time_budget','decision_budget'].includes(row.reason)?'（時間・計算上限）':'');
 const safeNumber=(v,max)=>Number.isInteger(v)&&v>=0&&v<=max;
 const snapshot=row=>{
  const side=row.first_ko?.after?.own, active=side?.slots?.[side.active_slot];
  if(!active||!safeNumber(active.max_hp,999)||!active.max_hp||!safeNumber(active.hp,active.max_hp)||
     !safeNumber(active.energy,100)||!safeNumber(side.shields,2)||typeof active.species!=='string')return '確認できる記録なし';
  return partyDisplay(active.species)+'：HP '+active.hp+'/'+active.max_hp+'、ゲージ '+active.energy+'、盾 '+side.shields+'枚';
 };
 const a=view.rows.get('A/X'),b=view.rows.get('B/X');
 partyReadableTable(root,'同じ相手での動的試算',['比較','結果','最初のKO直後の自分側'],
  labels.map(([id,name])=>{const row=view.rows.get(id+'/X');return [name,terminal(row),snapshot(row)];}));
 if(a.status!=='completed'||b.status!=='completed')addLine(root,'両方の完走を確認できていないため、勝敗差は判定しません。');
 else addLine(root,a.outcome===b.outcome?'この固定例では勝敗が同じでした。':'この固定例では勝敗が変わりました。');
}
const partyAutoSelectedSwap=createPartySlotSwapController({
 request:wire=>api('team-battle/party-continuity',wire),
 verify:verifyContinuityReply,paint:paintPartyDynamicSwap,
 afterPaint:callback=>requestAnimationFrame(()=>requestAnimationFrame(callback)),
});
$('workspace').addEventListener('input',()=>partyAutoSelectedSwap.refresh());
$('workspace').addEventListener('change',()=>partyAutoSelectedSwap.refresh());

function manualSwapInputs(){
 return {members:getMon(),opponents:partyRosterRows('enemy'),locked_slots:locks(),quality_locks:qualityLocks(),meta_preset_id:$('meta').value,
  meta_sha256:metaItems.find(x=>x.id===$('meta').value)?.sha256,group_weights:getWeights(),...partyRulePayload()};
}
async function runManualSwapComparison(explicitSlot=null,explicitSid=null){
 if(startPending||activeJob||$('runManualSwap').disabled)return;
 try{
  const members=getMon();
  validatePartyAnalysisMembers(members);
  const slot=explicitSlot!=null?explicitSlot:Number($('manualSwapSlot')?.value||0);
  const sid=explicitSid||resolveSpeciesFromInput($('manualSwapSearch')?.value||'');
  if(!sid)throw Error('交換先のポケモンを指定してください');
  const useEdited=manualSwapEditedRow&&manualSwapEditedRow.slot===slot&&manualSwapEditedRow.row?.species===sid;
  const baseReplacement=useEdited?{...manualSwapEditedRow.row}:buildReplacementRow(sid,members[slot]);
  if(partySwapStatsInvalid(slot,sid,members[slot]))throw Error('交換先のIVは0〜15の整数、PLは1〜50の0.5刻みで指定してください。');
  const explicitStats=partySwapStatsFor(slot,sid,members[slot]);
  if(slot===-1&&!explicitStats&&partySwapStatDraft?.key===partySwapStatKey(slot,sid,members[slot])&&
     PARTY_SWAP_STAT_FIELDS.some(([field])=>String(partySwapStatDraft.values[field]??'').trim()!==''))
   throw Error('交換先のIVとPLは4値すべてを指定するか、空欄にしてください。');
  const replacement=explicitStats?{...baseReplacement,...explicitStats}:baseReplacement;
  $('runManualSwap').disabled=true;
  status('1体交換（全シールド）を比較しています...');
  dockStart('1体交換を比較中',partyDisplay(sid)+'との全9シールド比較を実行しています…',false);
  const inputs=manualSwapInputs(),submittedInput=JSON.stringify(inputs);
  const submittedRevision=inputRevision,submittedParty=partyId,submittedSavedRevision=revision;
  const draft=()=>JSON.stringify([$('manualSwapSlot').value,$('manualSwapSearch').value,manualSwapEditedRow,partySwapStatDraft]);
  const submittedDraft=draft();
  const isCurrent=()=>{
   try{return !startPending&&!activeJob&&inputRevision===submittedRevision&&partyId===submittedParty
    &&revision===submittedSavedRevision&&draft()===submittedDraft&&JSON.stringify(manualSwapInputs())===submittedInput;}
   catch(_){return false;}
  };
  const res=await api('party/compare-swap',{...inputs,slot:slot===-1?'all':slot,replacement});
  if(!isCurrent()){
   const msg='比較中に入力が変わりました。以前の結果は表示しません。再比較してください。';
   status(msg,'warning');dockFinish(false,'入力変更のため破棄',msg);return;
  }
  const out=$('manualSwapResult');out.replaceChildren();
  if(slot===-1){
   if(res.kind!=='swap_rank'||!Array.isArray(res.rows)||res.rows.length!==6)throw Error('全枠の比較結果を確認できません。');
   const reason={locked:'固定条件あり',duplicate:'同じポケモンの重複',mega_limit:'メガ上限を超過',identical:'変更なし'};
   const direction={improved:'改善',equal:'同等',worse:'悪化',unknown:'未計算',excluded:'対象外'};
   const pct=v=>(v>=0?'+':'')+(100*v).toFixed(1)+'%';
   out.append(node('h3',partyDisplay(res.replacement.species)+'を入れるなら'));
   addLine(out,'同じ交換先・重要度付きメタ・2対2の盾で、全枠を静的比較。実戦勝率や動的な順位ではありません。手持ち・育成は別途確認してください。');
   addLine(out,partySwapScopeText(res.comparison_scope));
   addLine(out,(explicitStats?'指定した交換先: ':'交換先（計算上の仮条件）: ')+[res.replacement.fast,res.replacement.charged1,res.replacement.charged2].filter(Boolean).map(partyMoveLabel).join(' / ')+'　IV '+[res.replacement.atk,res.replacement.def,res.replacement.hp].join('/')+'　PL '+res.replacement.level_override);
   for(const row of res.rows){
    const box=node('div',null,'result'),old=partyDisplay(res.labels[row.old]?.species||row.old);
    box.append(node('strong',(row.rank!=null?row.rank+'位　':'')+(row.slot+1)+'枠目 '+old+'：'+(direction[row.status]||'未確認')));
    if(row.reason)addLine(box,reason[row.reason]||'対象外');
    if(row.comparison){
     const comp=row.comparison,summary=comp.summary;
     if(row.status!=='unknown')addLine(box,'補完率 '+pct(summary.coverage_delta)+' / 対策なし '+pct(summary.d0_delta)+' / 対策1体 '+pct(summary.d1_delta));
     else addLine(box,'計算できない対面があります。順位は表示しません。');
     const btn=node('button','全9シールドの詳細');
     btn.type='button';
     btn.onclick=()=>{
      if(!isCurrent()){status('条件が変わりました。再比較してください。');return;}
      const dynamicOut=node('section',null,'result');
      const detail={...res,kind:'swap_comparison',comparison:comp,mega_policy:{...res.mega_policy,after_megas_in_six:row.after_megas_in_six}};
      const dlg=openSwapComparisonDialog(detail,isCurrent,dynamicOut);
      partyAutoSelectedSwap.mount({root:dynamicOut,readback:detail,inputs,slot:row.slot,
       replacement:explicitStats?replacement:null,isCurrent,visible:()=>dlg.open&&dlg.contains(dynamicOut)});
     };
     box.append(btn);
    }
    out.append(box);
   }
   status('交換先から全枠を比較しました。');
   dockFinish(true,'全枠の比較完了','固定条件を維持し、対応する全枠の相性を表示しました。');
   return;
  }
  const std=res.comparison?.summary;
  if(std){
   const disp=id=>partyDisplay(res.labels?.[id]?.species||id);
   addLine(out,'直近の比較: '+disp(res.comparison.old)+' → '+disp(res.comparison.new)+' / 補完率 '+((std.coverage_delta>=0?'+':'')+(100*std.coverage_delta).toFixed(1)+'%')+'（詳細は比較ダイアログで確認）');
  }
  const dynamicOut=node('section',null,'result');dynamicOut.id='manualSwapDynamic';
  const dialog=openSwapComparisonDialog(res,isCurrent,dynamicOut);
  status('1体交換の相性比較を表示しました。');
  dockFinish(true,'1体交換の比較完了',partyDisplay(sid)+'との全シールド比較を表示しました。');
  // The ordinary static view is already complete; its result, controls and writes
  // are never touched by the optional, one-shot dynamic calculation.
  partyAutoSelectedSwap.mount({root:dynamicOut,readback:res,inputs,slot,
   replacement:explicitStats?replacement:null,isCurrent,visible:()=>dialog.open&&dialog.contains(dynamicOut)});
 }catch(e){status(e.message,'error');if(calcDockState.running)dockFinish(false,'比較エラー',e.message);}finally{if($('runManualSwap'))$('runManualSwap').disabled=false;}
}
$('runManualSwap')?.addEventListener('click',()=>runManualSwapComparison());
function formatFormMovesSummary(lbl){
 if(!lbl||!Array.isArray(lbl.moves))return '';
 const parts=[lbl.moves.map(m=>partyMoveLabel(m)).join(' / ')];
 const extras=[];
 if(lbl.mega_level!=null)extras.push('メガLv'+lbl.mega_level);
 if(lbl.charged3)extras.push('3つ目:'+partyMoveLabel(lbl.charged3));
 return extras.length?parts[0]+'（'+extras.join('・')+'）':parts[0];
}
function syncSlotCardMovesIfSameSpecies(slot,vals){
 const cards=$('members')?.children;
 const card=cards?.[slot];
 if(!card)return;
 const current=readPartyCard(card,slot);
 if(current.species!==vals.species||locks().includes(slot)||hasQualityLock(slot))return;
 const all=getMon();
 all[slot]={...all[slot],fast:vals.fast,charged1:vals.charged1,charged2:vals.charged2,
  ...(vals.mega_level!=null?{mega_level:vals.mega_level}:{}),
  ...(vals.charged3!==undefined?{charged3:vals.charged3}:{})};
 renderSwapPreservingLocks(all);refreshManualSwapControls();inputRevision++;
}
function renderMegaImportance(res){
 const root=$('megaImportanceResult');root.replaceChildren();
 const imp=res.mega_importance,labels=res.labels||{};
 const disp=id=>partyDisplay(labels[id]?.species||id);
 const fmt=v=>(100*v).toFixed(1)+'%';
 if(!imp||!imp.items||!imp.items.length){
  addLine(root,imp?.scope||'現在の6体にメガシンカ対象ポケモンが含まれていません。');return;
 }
 if(!imp.rule_allowed){
  addLine(root,'※ 現在の大会ルールは「3体選出メガ0体」です。対戦選出にメガ枠を使えないため、下の指数はメガ許可ルールを想定した参考値です。');
 }
 for(const item of imp.items){
  const card=node('div',null,'mega-index-card');
  const badge=node('span','重要性指数 '+item.importance_index.toFixed(1)+' / 100（'+item.tier+'）','mega-badge'+(item.rule_allowed?'':' warn'));
  const title=node('h3');title.append(badge,(item.slot+1)+'枠目: '+disp(item.mega_id));
  card.append(title);
  const bd=item.score_breakdown;
  const ratingTxt=typeof bd.weighted_rating_lift==='number'?(' / 平均Rating差 '+(bd.weighted_rating_lift>=0?'+':'')+bd.weighted_rating_lift.toFixed(1)):'';
  addLine(card,'内訳（2-2/1-1/0-0加重）: パーティ貢献 '+bd.party_impact+' /50 + 固有の勝ち筋 '+bd.unique_wins+' /30 + 単体底上げ '+bd.solo_lift+' /20'+ratingTxt);
  const pc=item.party_contribution;
  if(pc.baseline){
   const baseLabel=item.baseline_kind==='shadow'?'シャドウ':'通常';
   addLine(card,'パーティ貢献（'+baseLabel+' → メガ、2-2基準）: 補完率 '+fmt(pc.baseline.coverage)+' → '+fmt(pc.mega.coverage)+'（'+(pc.coverage_gain>=0?'+':'')+fmt(pc.coverage_gain)+'） / 深刻度 '+pc.baseline.severity0.toFixed(3)+' → '+pc.mega.severity0.toFixed(3));
  }
  const tbl=node('table',null,'mini-table');
  const thead=node('thead'),hr=node('tr');
  ['形態','使用技','単体カバー率(2-2/1-1/0-0)','メタ勝ち数(2-2)'].forEach(t=>hr.append(node('th',t)));
  thead.append(hr);tbl.append(thead);
  const tbody=node('tbody');
  for(const [kind,label] of [['normal','通常'],['shadow','シャドウ'],['mega','メガ']]){
   const f=item.forms?.[kind];if(!f)continue;
   const lbl=labels[f.id]||{};
   const src=f.move_source||item.move_sources?.[kind];
   const tr=node('tr');
   const moveTd=node('td',formatFormMovesSummary(lbl));
   const srcLabel=moveSourceLabel(src);
   if(srcLabel){
    const sbadge=node('span',srcLabel,'move-source-badge'+(src==='shared_moveset'?' shared':src==='override'?' override':''));
    moveTd.append(sbadge);
   }
   const bs=f.by_shield||{};
   const covParts=['2-2','1-1','0-0'].filter(k=>bs[k]&&bs[k].evaluated>0).map(k=>fmt(bs[k].coverage));
   const covText=covParts.length>1?covParts.join(' / '):fmt(f.solo.coverage);
   const avgText=f.solo.avg_rating!=null?'（平均'+f.solo.avg_rating+'）':'';
   tr.append(node('td',label+(item.active_kind===kind?'（現在）':'')),moveTd,node('td',covText+avgText),node('td',f.solo.wins+' / '+f.solo.evaluated));
   tbody.append(tr);
  }
  tbl.append(tbody);card.append(tbl);
  if(item.unique_mega_win_count>0){
   const topNames=item.unique_mega_wins.slice(0,5).map(u=>disp(u.opponent)+'('+u.mega_rating+')').join('、');
   addLine(card,'通常・シャドウでは勝てずメガで初めて勝てる相手: '+item.unique_mega_win_count+'件（'+topNames+'）');
  }else{
   addLine(card,'通常・シャドウでは勝てずメガで初めて勝てる相手: 0件');
  }
  if(Array.isArray(item.diagnostic_notes)&&item.diagnostic_notes.length){
   const ul=node('ul',null,'mega-diag-list');
   for(const note of item.diagnostic_notes)ul.append(node('li',note));
   card.append(ul);
  }

  const editorDetails=node('details',null,'mega-moves-editor');
  editorDetails.append(node('summary','技を確認・変更（メガ・通常・シャドウ）'));
  const slotKey=String(item.slot);
  for(const [kind,label] of [['mega','メガ形態'],['normal','通常形態'],['shadow','シャドウ形態']]){
   const f=item.forms?.[kind];if(!f)continue;
   const lbl=labels[f.id]||{};
   const vsid=lbl.species;
   if(!vsid||!catalog[vsid])continue;
   const [fast='',charged1='',charged2='']=lbl.moves||[];
   const initRow={fast,charged1,charged2,...(lbl.mega_level!=null?{mega_level:lbl.mega_level}:{}),...(lbl.charged3?{charged3:lbl.charged3}:{})};
   const src=f.move_source||item.move_sources?.[kind];
   const editor=createMoveEditorRow(vsid,initRow,{
    title:label+': '+partyDisplay(vsid),
    ariaPrefix:label+'('+partyDisplay(vsid)+')',
    source:src,
    applyLabel:'この技で再分析',
    onApply:vals=>{
     megaFormOverrides[slotKey]={...(megaFormOverrides[slotKey]||{}),[kind]:{
      fast:vals.fast,charged1:vals.charged1,charged2:vals.charged2,
      ...(vals.mega_level!=null?{mega_level:vals.mega_level}:{}),
      ...(vals.charged3!==undefined?{charged3:vals.charged3}:{}),
     }};
     executeMegaImportance();
    },
    onShare:vals=>{
     syncSlotCardMovesIfSameSpecies(item.slot,vals);
    },
   });
   editorDetails.append(editor.box);
  }
  if(megaFormOverrides[slotKey]){
   const resetBtn=node('button','この枠の分析用技変更をリセット');resetBtn.type='button';resetBtn.style.marginTop='8px';
   resetBtn.onclick=()=>{delete megaFormOverrides[slotKey];executeMegaImportance();};
   editorDetails.append(resetBtn);
  }
  card.append(editorDetails);
  root.append(card);
 }
}
async function executeMegaImportance(){
 try{
  const members=getMon();validatePartyAnalysisMembers(members);
  $('runMegaImportance').disabled=true;
  status('メガシンカの重要性指数を計算しています...');
  dockStart('メガ重要度を計算中','通常・シャドウ・メガの多シールド比較を実行しています…',false);
  const payload={
   members,
   meta_preset_id:$('meta').value,
   meta_sha256:metaItems.find(x=>x.id===$('meta').value)?.sha256,
   group_weights:getWeights(),
   species_movesets:collectSharedMovesets(members),
   ...(Object.keys(megaFormOverrides).length?{form_overrides:megaFormOverrides}:{}),
   ...partyRulePayload(),
  };
  const res=await api('party/mega-importance',payload);
  renderMegaImportance(res);
  status('メガシンカの重要性指数を計算しました。');
  dockFinish(true,'メガ重要度の計算完了','通常・シャドウ・メガの比較結果を表示しました。');
 }catch(e){status(e.message);if(calcDockState.running)dockFinish(false,'計算エラー',e.message);}finally{if($('runMegaImportance'))$('runMegaImportance').disabled=false;}
}
$('runMegaImportance')?.addEventListener('click',()=>executeMegaImportance());
/*PARTY_FIELD*/
bindField();
/*PARTY_WORKSPACE*/
/*AI_SPECTATOR*/
setup().then(()=>refreshManualSwapControls()).catch(()=>{status('ログインが必要です。接続キーを入力してください。')});
/*TOURNAMENT_EXPORT*/
let tournamentReview=null,tournamentContrast=null,tournamentPacket=null;
let tournamentHypothesis=null;
function rememberTournamentHypothesis(request,checked,still){
 // One result scoped to the exact same local A/B inputs. No historic or
 // anonymous results, other policies, saved-party B, or additional cases.
 if(!$('tournamentVertexReview')||!(checked instanceof Map)||
    checked.size!==2||!checked.has('A/X')||!checked.has('B/X')||
    ![checked.get('A/X'),checked.get('B/X')].some(r=>r.status==='completed'))return;
 function project(rows){
  if(!Array.isArray(rows)||rows.length!==3)return null;
  return rows.every(row=>SELECT_PRACTICE_FIELDS.slice(0,4).every(k=>typeof row[k]==='string'&&row[k])&&
   ['atk','def','hp'].every(k=>Number.isInteger(row[k])&&row[k]>=0&&row[k]<=15)&&
   (row.level_override==null||(Number.isInteger(row.level_override*2)&&row.level_override>=1&&row.level_override<=50)))
   ? rows.map(row=>Object.fromEntries(SELECT_PRACTICE_FIELDS.map(k=>[k,row[k]??null]))) :null;
 }
 const own_a=project(request.candidates[0].members),own_b=project(request.candidates[1].members),
   opponent=project(request.cases[0].members);
 if(!own_a||!own_b||!opponent)return;
 tournamentHypothesis={case:{own_a,own_b,opponent},still};
}
function currentTournamentHypothesis(report){
 const h=tournamentHypothesis;
 if(!h||!h.still()||report.scope.rules.kind!=='cp1500-lv50'||
    report.scope.rules.max_megas_in_three!==0||report.scope.rules.max_megas_in_six!==0)return null;
 if(!h.case.own_a.concat(h.case.own_b).every(r=>report.rosters.own.includes(r.species))||
    !h.case.opponent.every(r=>report.rosters.opponent.includes(r.species)))return null;
 return h;
}
function clearTournamentOutput(){
 tournamentPacket=null;$('tournamentExportPreview').value='';$('tournamentOutput').hidden=true;
 $('tournamentExportStatus').textContent='';
}
function rememberTournamentStatic(result,handoff){
 tournamentReview=handoff?{result,handoff}:null;tournamentContrast=null;clearTournamentOutput();
}
function rememberTournamentDynamic(result,still){
 if(result.contrast!=='selected')return;
 tournamentContrast={result,still};clearTournamentOutput();
}
function tournamentInput(){
 const registered=typeof getTournamentRegisteredInput==='function'?getTournamentRegisteredInput():null;
 const own=getMon(),opponent=registered?.opponent??partyRosterRows('enemy'),settings=partyRulePayload();
 const signature=rows=>JSON.stringify(rows.map(r=>SELECT_PRACTICE_FIELDS.map(k=>r?.[k]??null)));
 const h=tournamentReview?.handoff;
 // Random draws are separate from the user's public registered six; do not
 // attach their calculation to a different explicit opponent roster.
 const same=h?.inputsStillMatch()&&signature(h.request.members)===signature(own)&&
   signature(h.request.opponents)===signature(opponent);
 return {own,opponent,rules:settings,metaId:$('meta').value,history:registered?.history??$('tournamentHistory').value,
   ...(registered?{outcomes:registered.outcomes,registeredRoster:registered.identity}:{}),
   historyPermitted:$('tournamentHistoryPermitted').checked,
   staticReview:same?tournamentReview.result:null,
   dynamicReview:same&&tournamentContrast?.still()?tournamentContrast.result:null};
}
function tournamentStamp(input){
 return JSON.stringify([inputRevision,input.own,input.opponent,input.rules,input.metaId,input.history,
   input.historyPermitted,input.outcomes??null,input.registeredRoster??null,!!input.staticReview,input.dynamicReview?.status??null]);
}
function currentTournamentPacket(){
 try{if(tournamentPacket&&tournamentPacket.stamp===tournamentStamp(tournamentInput()))return tournamentPacket.output;}catch{}
 clearTournamentOutput();$('tournamentExportStatus').textContent='条件が変わりました。匿名の出力を作り直してください。';return null;
}
function setupTournamentExport(){
 const panel=$('tournamentExport'),message=$('tournamentExportStatus');
 // Also invalidate when loading/applying a roster rebuilds the cards.
 new MutationObserver(()=>{if(tournamentPacket)clearTournamentOutput();}).observe($('members'),{childList:true});
 for(const kind of ['input','change']){
  panel.addEventListener(kind,event=>{event.stopPropagation();clearTournamentOutput();});
  $('workspace').addEventListener(kind,event=>{if(!panel.contains(event.target)&&!event.target.closest('#tournamentVertexReview')&&tournamentPacket)clearTournamentOutput();});
 }
 $('tournamentBuildExport').onclick=()=>{
  clearTournamentOutput();
  try{
   const input=tournamentInput();
   const data=TournamentExport.buildTournamentExport(input,catalog,resolvePartyName);
   const output=TournamentExport.formatTournamentExport(data);
   tournamentPacket={stamp:tournamentStamp(input),output};
   $('tournamentExportPreview').value=output.combined;$('tournamentOutput').hidden=false;
   const n=data.observations.sample;
   message.textContent='履歴 '+n.matches+'試合（先発確認 '+n.lead_known+'・3体確認 '+n.trio_known+'）。'+
     '静的比較 '+(data.analysis.static?'あり':'未計算')+'、動的比較 '+(data.analysis.dynamic?.status==='verified_comparison'?'あり':'未計算')+'。';
  }catch(error){message.textContent=error.message||'匿名データを作れませんでした。';}
 };
 $('tournamentCopy').onclick=async()=>{
  const data=currentTournamentPacket();if(!data)return;
  try{await navigator.clipboard.writeText(data.combined);message.textContent='コピーしました。外部には送っていません。';}
  catch{const area=$('tournamentExportPreview');area.focus();area.select();message.textContent='上の欄を手動でコピーしてください。';}
 };
 for(const [kind,button,mime] of [['json','tournamentSaveJSON','application/json'],['csv','tournamentSaveCSV','text/csv']]){
  $(button).onclick=()=>{
   const data=currentTournamentPacket();if(!data)return;
   const url=URL.createObjectURL(new Blob([data[kind]],{type:mime+';charset=utf-8'}));
   const a=node('a');a.href=url;a.download='tournament-analysis.'+kind;document.body.append(a);a.click();a.remove();
   setTimeout(()=>URL.revokeObjectURL(url),1000);
  };
 }
}
setupTournamentExport();
function setupTournamentSyntheticSmoke(){
 const panel=$('tournamentSyntheticSmoke');
 if(!panel)return;
 const output=$('tournamentSyntheticStatus'), opts=$('tournamentSyntheticControls');
 const consent=$('tournamentSyntheticConsent'), run=$('tournamentSyntheticExecute'), check=$('tournamentSyntheticCheck');
 let ready=false,busy=false,consumed=false;
 const sync=()=>{run.disabled=!ready||busy||consumed||!consent.checked;};
 const unavailable='Gemini試験を利用できません。上の手動出力はそのまま使えます。';
 check.onclick=async()=>{
  if(busy)return;
  busy=true;ready=false;opts.hidden=true;consent.checked=false;sync();
  try {
   const result=await api('tournament-analysis',{operation:'get-settings'});
   ready=result?.choices?.['gemini-4-hydrogen']?.includes('medium')===true &&
     result.model==='gemini-4-hydrogen' && result.thinking==='medium';
   opts.hidden=!ready;
   output.textContent=ready?'管理者・試験条件を確認しました。':unavailable;
  } catch {output.textContent=unavailable;}
  finally {busy=false;sync();}
 };
 consent.onchange=sync;
 run.onclick=async()=>{
  if(run.disabled||!consent.checked)return;
  busy=true;consumed=true;sync();
  try {
   const id=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
   const reply=await api('tournament-analysis',{operation:'run-synthetic',request_id:id,consent:true});
   output.textContent=reply?.status==='complete'?'合成試験が完了しました。':'合成試験の完了を確認できませんでした。手動出力は引き続き利用できます。';
  } catch {output.textContent=unavailable;}
  finally {busy=false;consent.checked=false;sync();}
 };
}
setupTournamentSyntheticSmoke();
function setupTournamentVertexReview(){
 const panel=$('tournamentVertexReview');
 if(!panel)return;
 const prepare=$('tournamentVertexPrepare'),controls=$('tournamentVertexControls'), consent=$('tournamentVertexConsent'),
   preview=$('tournamentVertexPreview'),run=$('tournamentVertexRun'),message=$('tournamentVertexStatus'), privateOpponent=$('tournamentPrivateOpponent'),
   output=$('tournamentVertexResult'),useCase=$('tournamentVertexHypotheses');
 let draft=null,busy=false;
 const inputs=()=>{const input=tournamentInput();return {...input,staticReview:null,dynamicReview:null};};
 const sync=()=>{prepare.disabled=busy;run.disabled=busy||!draft||!consent.checked;};
 const clear=()=>{draft=null;consent.checked=false;preview.value='';controls.hidden=true;sync();};
 const unchanged=(stamp,approved,report)=>{try{return stamp===tournamentStamp(inputs())&&
   (useCase.checked?(approved!==null&&currentTournamentHypothesis(report)===approved):approved===null);}catch{return false;}};
 useCase.onchange=()=>{clear();output.textContent='';message.textContent='送信する範囲を確認し直してください。';};
 prepare.onclick=async()=>{
  if(busy)return;
  output.textContent='';clear();busy=true;sync();
  try{
   const input=inputs(),stamp=tournamentStamp(input);
   const report=TournamentExport.buildTournamentExport(input,catalog,resolvePartyName);
   const approved=useCase.checked?currentTournamentHypothesis(report):null;
   if(useCase.checked&&!approved)throw Error('先に現在の通常GL・標準CPUのA/B対Xだけを比較してください。');
   const alias=(privateOpponent?.value||'').trim().normalize('NFC');
   if(Array.from(alias).length>40||/[\p{C}@]/u.test(alias)||alias.includes('://'))throw Error('履歴用の相手識別名を確認してください。');
   const settings=await api('tournament-analysis',{operation:'get-settings'});
   if(settings?.model!=='gemini-4-hydrogen'||settings.thinking!=='medium'||
      settings?.choices?.['gemini-4-hydrogen']?.includes('medium')!==true)
    throw Error('管理者設定でVertexを利用できません。');
   if(!unchanged(stamp,approved,report))throw Error('内容が変わりました。送信前に作り直してください。');
   draft={report,stamp,approved,alias,rosterId:input.registeredRoster};
   preview.value=JSON.stringify(approved?{観測データ:report,追加比較_サーバー内のみ:approved.case}:report,null,2);
   controls.hidden=false;
   message.textContent='ここまでは分析データを外部に送っていません。';
  }catch(e){message.textContent=e.message||'Vertexは利用できません。手動出力をお使いください。';}
  finally{busy=false;sync();}
 };
 consent.onchange=sync;
 if(privateOpponent)privateOpponent.oninput=()=>{clear();message.textContent='履歴用の相手を変えたため、送信内容を確認し直してください。';};
 run.onclick=async()=>{
  if(run.disabled||!draft||!consent.checked)return;
  const {report,stamp,approved,alias,rosterId}=draft;
  clear();output.textContent='';
  if(!unchanged(stamp,approved,report)){message.textContent='内容が変わりました。送信していません。';return;}
  busy=true;sync();message.textContent='同意されたデータを1回送信しています。';
  try{
   const requestId=Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('');
   const result=await api('tournament-analysis',{operation:'run-vertex-review',
     action:approved?'hypotheses':'commentary',fixed_case:approved?.case??null,
     request_id:requestId,consent:true,report,private_opponent_alias:alias,
     ...(rosterId?{private_roster_id:rosterId}:{})});
   if(!unchanged(stamp,approved,report)){message.textContent='条件が変わったため、送信済みの古い結果は表示しません。';return;}
   if(result?.status!=='complete'||!result.analysis){
    message.textContent='分析の完了を確認できませんでした。手動出力は引き続き利用できます。';return;
   }
   message.textContent='観測から得た仮説です。実際の選出確率・勝率ではありません。'+
    (result.history_saved===true?' 履歴に保存しました。':result.history_saved===false?' 履歴に保存できなかったため、必要ならこの結果をコピーしてください。':'');
   const analysis=result.analysis,names={lead_pressure:'初手への圧力',shield_draw:'シールド消費',switch_timing:'交代のタイミング',limited_evidence:'根拠不足'};
   const refs=ids=>Array.isArray(ids)&&ids.length?ids.join('・'):'なし';
   const lines=['参照した観測：'+refs(analysis.observations)];
   for(const h of (analysis.hypotheses||[])){
    lines.push((names[h.kind]||'仮説')+'（'+(h.confidence==='limited'?'限定的な根拠':'未確認')+'）');
    lines.push('根拠：'+refs(h.evidence)+' ／ 反例：'+refs(h.counterexamples));
   }
   const labels={self_ko_win:'勝ち',opponent_ko_win:'負け',simultaneous_ko:'同時KO'};
   if(approved)for(const item of (result.calculations||[])){
    lines.push(item.result.id+'：通常GL・同じ相手Xの固定試算');
    for(const row of item.result.rows)
     lines.push(row.candidate_id+'：'+(row.status==='completed'?(labels[row.outcome]||'未判定'):'未計算'));
   }
   output.textContent=lines.join('\n');
  }catch{message.textContent='分析の完了を確認できませんでした。手動出力は引き続き利用できます。';}
  finally{busy=false;sync();}
 };
 sync();
}
setupTournamentVertexReview();
function setupTournamentSavedHistory(){
 const load=$('tournamentHistoryLoad'),prev=$('tournamentHistoryPrev'),next=$('tournamentHistoryNext'),
       list=$('tournamentHistoryEntries'),message=$('tournamentHistoryStatus'),detail=$('tournamentHistoryDetail');
 if(!load)return;
 let page=0,op=0,loading=false,filter=null;
 const roster=ids=>ids?.length?ids.map(s=>partyDisplay(s)).join(' / '):'相手の6体の記録なし';
 const jdate=value=>{const d=new Date(value);return Number.isNaN(d.valueOf())?'日時不明':d.toLocaleString('ja-JP');};
 const ref=ids=>ids?.length?ids.join('・'):'なし';
 const titles={lead_pressure:'初手への圧力',shield_draw:'シールド消費',switch_timing:'交代のタイミング',limited_evidence:'根拠不足'};
 async function view(id){
  if(loading)return;
  const stamp=++op;detail.textContent='';
  try{
   const saved=await api('tournament-analysis',{operation:'read-history',id});
   if(stamp!==op)return;
   const h=saved.analysis_record,a=h.analysis;
   if(h.event_report){
    const record=h.event_report,sample=record.observations?.sample||{};
    const scope=saved.record_selection?'選択した試合の分析':'大会分析';
    const lines=[(saved.private_alias||'大会全体')+' / '+jdate(saved.created_at)+' / '+h.model,
     '保存済みの'+scope+'（'+(Number.isInteger(sample.games)?sample.games+'試合':'集計条件あり')+'）',
     '観測に基づく仮説で、選出確率や勝率ではありません。'];
    for(const item of a?.hypotheses||[])lines.push((titles[item.kind]||'仮説')+'／根拠：'+ref(item.evidence)+'／反例：'+ref(item.counterexamples));
    tournamentPriorityCards(detail,h.priority_cards,id=>{
     const recordMatch=record.observations?.matches?.find(x=>x.id===id);
     if(!recordMatch)return null;
     return {label:'分析時点の保存試合を開く',action:()=>{
      const outcome={win:'勝ち',loss:'負け',draw:'引き分け'}[recordMatch.outcome]||'勝敗不明';
      const stamp=node('p','この分析を保存した '+jdate(saved.created_at)+' 時点の観測です。現在の編成を上書きしません。');
      const selected=recordMatch.selected?.map(partyDisplay).join('・')||'選出不明';
      const box=node('section');box.tabIndex=-1;
      box.append(node('h5','保存時点の試合記録'),stamp,node('p','先発：'+(recordMatch.lead?partyDisplay(recordMatch.lead):'不明')+' ｜ 選出：'+selected+' ｜ '+outcome));
      detail.querySelector('[data-tournament-review-match]')?.remove();box.dataset.tournamentReviewMatch='true';
      detail.append(box);box.focus();
     }};
    });
    detail.append(node('p',lines.join('\n')));message.textContent='保存済みの'+scope+'を表示しています。';return;
   }
   const lines=[(saved.private_alias||'相手未指定')+' / '+jdate(saved.created_at)+' / '+h.model+' / '+h.thinking,roster(h.opponent),
    '観測 '+h.sample.matches+'試合（先発 '+h.sample.lead_known+'、選出3体 '+h.sample.trio_known+'）',
    '観測記録：'];
   for(const m of h.observations)lines.push(m.id+'：'+(m.lead?partyDisplay(m.lead):'先発不明')+' / '+m.bench.map(x=>x?partyDisplay(x):'不明').join(' / '));
   lines.push('AIの仮説（実際の選出確率・勝率ではありません）：');
   for(const item of a.hypotheses)lines.push((titles[item.kind]||'仮説')+'／根拠 '+ref(item.evidence)+'／反例 '+ref(item.counterexamples));
   lines.push('参照した観測：'+ref(a.observations));
   const outcomes={self_ko_win:'勝ち',opponent_ko_win:'負け',simultaneous_ko:'同時KO'};
   for(const c of h.calculations)lines.push(c.id+'（固定条件の追加試算）：'+c.rows.map(row=>row.candidate_id+' '+(row.status==='completed'?(outcomes[row.outcome]||'未判定'):'未計算')).join(' / '));
   detail.textContent=lines.join('\n');message.textContent='保存済みの分析を表示しています。';
  }catch{if(stamp===op)message.textContent='この履歴を読み込めませんでした。';}
 }
 async function refresh(index,selected=filter,replace=false){
  if(loading&&!replace)return;
  const stamp=++op;loading=true;load.disabled=true;prev.disabled=true;next.disabled=true;
  message.textContent='履歴を読み込んでいます。';detail.textContent='';if(replace)list.replaceChildren();
  try{
   const data=await api('tournament-analysis',{operation:'list-history',page:index,...(selected||{})});
   if(stamp!==op)return;
   page=index;filter=selected;list.replaceChildren();
   const groups=new Map();
   for(const item of data.entries){
    const selectedEvent=$('tourWorkflowEvent');
    const eventLabel=item.event_id&&item.event_id===selectedEvent?.value?selectedEvent.selectedOptions[0]?.text:null;
    const label=item.event_id?(eventLabel||'大会分析')+(item.private_alias?'／'+item.private_alias:'（大会全体）'):(item.private_alias||'相手未指定');
    const group=item.event_id?'event:'+item.event_id+':'+(item.scope_opponent_id||'all'):item.opponent_id?'opponent:'+item.opponent_id:'alias:'+label;
    if(!groups.has(group)){
     const li=node('li'),nested=node('ul');
     const choice=node('button',label+' の履歴に絞る');choice.type='button';
     choice.onclick=()=>refresh(0,item.event_id?{event_id:item.event_id,...(item.scope_opponent_id?{opponent_id:item.scope_opponent_id}:{})}:
      item.opponent_id?{opponent_id:item.opponent_id}:{private_alias:item.private_alias||''});
     li.append(choice,nested);list.append(li);groups.set(group,nested);
    }
    const li=node('li'),b=node('button',jdate(item.created_at)+'｜'+(item.event_id||item.record_selection?label:roster(item.opponent))+'｜観測 '+item.observations+'試合');
    b.type='button';b.onclick=()=>view(item.id);li.append(b);groups.get(group).append(li);
   }
   prev.hidden=page===0;next.hidden=!data.has_more;
   message.textContent=data.entries.length?'分析の行を選ぶと結果を表示できます。':'保存された分析はまだありません。';
  }catch{if(stamp===op){list.replaceChildren();message.textContent='履歴を表示できませんでした。管理者としての接続を確認してください。';}}
  finally{if(stamp===op){loading=false;load.disabled=false;prev.disabled=false;next.disabled=false;}}
 }
 load.onclick=()=>refresh(0,filter);prev.onclick=()=>refresh(page-1);next.onclick=()=>refresh(page+1);
 $('tournamentAnalysisHistory').addEventListener('tournament:history-filter',event=>{
  const id=event.detail;
  const safeOpponent=value=>typeof value==='string'&&/^[0-9a-f]{32}$/.test(value);
  const safeEvent=value=>typeof value==='string'&&/^[A-Za-z0-9_-]{1,40}$/.test(value);
  const scope=id&&safeEvent(id.event_id)?{event_id:id.event_id,...(safeOpponent(id.opponent_id)?{opponent_id:id.opponent_id}:{})}:
   safeOpponent(id)?{opponent_id:id}:null;
  void refresh(0,scope,true);
 });
}
setupTournamentSavedHistory();
/*TOURNAMENT_WINNING_LINE_UI*/
/*TOURNAMENT_ROLES*/
/*TOURNAMENT_MATCH_REVIEW*/
/*TOURNAMENT_REGISTRY*/
/*TOURNAMENT_REHEARSAL_UI*/
/*TOURNAMENT_DOCUMENT_UI*/
/*TOURNAMENT_PGTM_UI*/
/*PARTY_QUALITY*/
/*STRATEGY_UI*/
</script></body></html>'''


from pathlib import Path
from pvpoke_app_ui import SHARED_META_EDITOR_CSS, SHARED_META_EDITOR_JS
HTML = HTML.replace('/*SHARED_META_EDITOR_CSS*/', SHARED_META_EDITOR_CSS)
HTML = HTML.replace('/*SHARED_META_EDITOR_JS*/', SHARED_META_EDITOR_JS)
from pvpoke_party_quality import MAX_MANUAL_IVS_PER_SLOT

HTML = HTML.replace('/*PARTY_QUALITY*/', Path(__file__).with_name('pvpoke_party_quality_ui.js')
                    .read_text(encoding='utf-8').replace('/*MAX_MANUAL_IVS_PER_SLOT*/24', str(MAX_MANUAL_IVS_PER_SLOT)))
HTML = HTML.replace('/*STRATEGY_UI*/', Path(__file__).with_name('pvpoke_party_strategy_ui.js').read_text(encoding='utf-8'))

HTML = HTML.replace('/*PARTY_FIELD*/', '\n'.join(
    Path(__file__).with_name(file).read_text(encoding='utf-8')
    for file in ('pvpoke_party_field.js', 'pvpoke_party_scenarios.js')))
HTML = HTML.replace('/*AI_SPECTATOR*/', '\n'.join(Path(__file__).with_name(name).read_text(encoding='utf-8') for name in ('pvpoke_party_spectator_ui.js', 'pvpoke_party_lines_ui.js', 'pvpoke_party_patterns.js')))
HTML = HTML.replace('/*PARTY_WORKSPACE_CSS*/', Path(__file__).with_name('pvpoke_party_workspace.css').read_text(encoding='utf-8'))
HTML = HTML.replace('/*PARTY_WORKSPACE*/', '\n'.join(
    Path(__file__).with_name(file).read_text(encoding='utf-8')
    for file in ('pvpoke_party_stock.js', 'pvpoke_party_changes.js', 'pvpoke_party_report.js', 'pvpoke_party_comparison.js', 'pvpoke_party_workspace.js')))
HTML = HTML.replace('/*PARTY_INPUT*/', Path(__file__).with_name('pvpoke_party_input.js').read_text(encoding='utf-8'))

HTML = HTML.replace('/*TOURNAMENT_EXPORT*/', Path(__file__).with_name('pvpoke_tournament_export.js').read_text(encoding='utf-8'))

HTML = HTML.replace('/*TOURNAMENT_ROLES*/', Path(__file__).with_name('pvpoke_tournament_roles_ui.js').read_text(encoding='utf-8'))
HTML = HTML.replace('/*TOURNAMENT_REGISTRY*/', 'const battleVideoVisual = ' +
    Path(__file__).with_name('pvpoke_battle_video_visual.js').read_text(encoding='utf-8') + ';\n' + '\n'.join(
    Path(__file__).with_name(name).read_text(encoding='utf-8')
    for name in ('pvpoke_battle_video_stream.js','pvpoke_battle_video_mp4.js','pvpoke_battle_video_stream_ui.js',
                 'pvpoke_battle_video_team_ui.js','pvpoke_battle_video_consult_ui.js',
                 'pvpoke_battle_video_projection.js', 'pvpoke_battle_video_timeline.js',
                 'pvpoke_battle_video_local.js', 'pvpoke_battle_video_review_ui.js', 'pvpoke_tournament_bo3_ui.js', 'pvpoke_tournament_registry_ui.js')))
HTML = HTML.replace('/*TOURNAMENT_DOCUMENT_UI*/', Path(__file__).with_name('pvpoke_tournament_document_ui.js').read_text(encoding='utf-8'))

HTML = HTML.replace('/*TOURNAMENT_REHEARSAL_UI*/', Path(__file__).with_name('pvpoke_tournament_rehearsal_ui.js').read_text(encoding='utf-8'))

HTML = HTML.replace('/*TOURNAMENT_PGTM_UI*/', Path(__file__).with_name('pvpoke_tournament_pgtm_ui.js').read_text(encoding='utf-8'))

HTML = HTML.replace('/*TOURNAMENT_WINNING_LINE_UI*/', Path(__file__).with_name('pvpoke_tournament_winning_line_ui.js').read_text(encoding='utf-8'))

HTML = HTML.replace('/*TOURNAMENT_MATCH_REVIEW*/', Path(__file__).with_name('pvpoke_tournament_match_review_ui.js').read_text(encoding='utf-8'))
