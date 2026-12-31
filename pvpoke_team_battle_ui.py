"""Mobile web client for saved-party and free-roster practice battles."""

from pathlib import Path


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
.preview-grid{column-gap:8px;row-gap:0}.preview-grid>*{min-width:0}
.preview-grid ul{list-style:none;padding:0;margin:0}
.preview-grid h3{margin:0 0 8px}
.preview-grid .pick{align-items:flex-start;min-width:0}
.preview-grid .pick-order:empty{display:none}
.preview-grid .pick>span{min-width:0}
@supports(grid-template-rows:subgrid){
 .preview-grid{grid-template-rows:auto repeat(6,auto)}
 .preview-column{display:grid;grid-row:span 7;grid-template-rows:subgrid}
 .preview-column ul{display:grid;grid-row:span 6;grid-template-rows:subgrid}
}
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
.slot-stats{display:grid;grid-template-columns:minmax(5.25em,1fr) repeat(3,minmax(0,1fr));gap:6px}
.slot-stats input{min-width:0;width:100%;padding-inline:6px;appearance:textfield}
.slot-stats input::-webkit-inner-spin-button,.slot-stats input::-webkit-outer-spin-button{-webkit-appearance:none;margin:0}
.slot-search,.slot-species-results{min-width:0}
.slot-species-results{max-height:144px;overflow:auto;overscroll-behavior:contain;margin:0 0 4px}
.slot-species-results button{display:block;width:100%;text-align:left;min-height:44px;padding:5px 8px;margin:0 0 2px;overflow-wrap:anywhere}
.slot-species-results button[aria-selected=true]{outline:2px solid #baf4c9;outline-offset:-2px}
#opponent-save-name{display:block;width:100%;margin:5px 0 12px;min-height:44px;border:1px solid #76a797;border-radius:10px;padding:8px 10px;font:inherit;color:inherit;background:#12252b}
#opponent-save-status{margin:4px 0;overflow-wrap:anywhere}
#series-status{padding:8px 12px;margin:8px 0;border:1px solid #47645d;border-radius:12px}
#series-status p{margin:0}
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
  touch-action:none;box-shadow:none}#battle-tap:focus-visible{outline-offset:-4px}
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
#battle-tap[data-queued=true] span{background:#234c59;color:#fff2be}
.hit-spark{position:absolute;z-index:2;left:64%;bottom:60%;font-size:clamp(22px,9vw,42px);font-weight:900;
  color:#ffefb4;text-shadow:0 0 8px #ef9748;pointer-events:none;opacity:0;transform:translate(-50%,50%)}
.hit-spark[data-visible=true]{opacity:1}
.hit-spark[data-fast-trail]::after{content:attr(data-fast-trail);position:absolute;left:67%;top:56%;
  font-size:.48em;line-height:1;opacity:.78;pointer-events:none}
#hint-steps li{display:flex;align-items:center;gap:4px}
.practice-head{display:flex;gap:8px;justify-content:space-between;align-items:center}
#practice-settings{width:min(400px,calc(100% - 24px));max-height:82dvh;overflow:auto;color:inherit;background:#20363a;
  border:1px solid #91bba8;border-radius:16px;padding:14px}
#practice-settings::backdrop{background:#081713c9}
#battle-menu .danger{background:#713b42}
#settings-in-battle{display:block;margin-top:3px}
#settings-in-battle button{min-width:44px;min-height:44px;padding:2px 6px;font-size:1.15rem}
#practice-shell[data-immersive=true]{background:#122126;width:100%;max-width:none;height:100dvh;overflow:auto;padding:0}
#practice-shell[data-immersive=true]>:not(#battle),
#practice-shell[data-immersive=true] #battle>.battle-top,
#practice-shell[data-immersive=true] #battle>details,
#practice-shell[data-immersive=true] #status:empty,
#battle-fullscreen-aux #close,
#battle-fullscreen-aux #controls:not(:has(button:not(#close):not([hidden]))){display:none}
#practice-shell[data-immersive=true] #battle{width:min(100%,720px);margin:0 auto;padding:4px}
#practice-shell[data-immersive=true] #battle:fullscreen{
  width:100%;overflow:auto;padding:max(4px,env(safe-area-inset-top)) max(4px,env(safe-area-inset-right))
  max(4px,env(safe-area-inset-bottom)) max(4px,env(safe-area-inset-left))
}
#battle:fullscreen>.battle-top,#battle:fullscreen>.arena-stage,#battle:fullscreen>.battle-options,
#battle:fullscreen>#prompt,#battle:fullscreen>#battle-fullscreen-aux{width:min(100%,720px);margin-inline:auto}
#practice-shell[data-immersive=true] .field-plane{height:max(320px,calc(100dvh - 171px - env(safe-area-inset-top) - env(safe-area-inset-bottom)))}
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
/* Reference: 360×800 GBL game frame; anchor to playable width and available height,
   not Android status bars or browser chrome. Never cover the right-side switch targets. */
.field-plane{height:clamp(430px,179cqw,650px);height:min(clamp(430px,179cqw,650px),max(345px,calc(100svh - 110px)));min-height:0}
.arena-stage .battle-hud{grid-template-columns:39% 39%;justify-content:space-between}
.battle-hud .enemy .arena-heading h3{text-align:right}
#pattern-cpu:not([hidden]){display:block;text-align:right;color:#a3efd2;font-size:.8rem;margin-bottom:4px}
.battle-hud .enemy .side-indicators{flex-direction:row-reverse}
/* 720px-wide reference: visible border ~208×22px, colored core ~11px.
   Use a CSS paint rather than the browser's narrower native meter fill. */
.field-hp-anchor{position:absolute;z-index:3;width:29%;pointer-events:none}
.field-hit-label{position:absolute;left:50%;top:-3px;transform:translate(-50%,-100%);pointer-events:none;
  color:#fff;text-shadow:0 1px 2px #141414,0 0 3px #141414;font-weight:800;white-space:nowrap;font-size:clamp(9px,3cqw,16px)}
.field-hp{display:block;width:100%;height:clamp(9px,3.05cqw,19px);pointer-events:none;
  appearance:none;-webkit-appearance:none;border:1px solid #bed0d1;border-radius:7px;overflow:hidden;
  --hp-color:#64db8b;
  background:linear-gradient(to right,var(--hp-color) var(--hp-fill,0%),#47545a 0) center/100% 62% no-repeat,#243940}
/* Keep full-screen portrait HP bars close to phone-proportional width. */
@media (orientation: portrait) and (max-width: 600px) { #practice-shell[data-immersive=true] .field-hp-anchor{width:min(29vw,34%)} }
.field-hp[data-health=low]{--hp-color:#ef786a}
.field-hp[data-health=medium]{--hp-color:#edd16b}
.field-hp[data-health=unknown]{background:repeating-linear-gradient(135deg,#47545a 0 4px,#bed0d1 4px 7px)}
.field-hp::-webkit-meter-bar,.field-hp::-webkit-meter-optimum-value,
.field-hp::-webkit-meter-suboptimum-value,.field-hp::-webkit-meter-even-less-good-value{
  background:transparent;border:0;box-shadow:none}
.field-hp::-moz-meter-bar{background:transparent;border:0}
.field-hp-anchor[data-side=own]{left:5%;top:48%}
.field-hp-anchor[data-side=enemy]{right:14%;top:19%}
.fighter--enemy{left:70%;bottom:51%;width:clamp(82px,29%,140px)}
.fighter--own{left:27%;bottom:24%;width:clamp(120px,49%,230px)}
#field-switch{right:3px;bottom:25%;max-width:25%}
#battle-tap span{bottom:21%}
#actions{position:absolute;z-index:4;inset:auto 0 0;margin:0;padding:0 8px 6px;pointer-events:none}
#actions button{pointer-events:auto}
#actions [data-lane=charge]{gap:clamp(12px,12cqw,52px);align-items:start}
#actions [data-lane=charge]:has(>button:nth-child(3):not([hidden])){gap:4px}
#actions button[data-action^=charge_]{display:flex;flex-direction:column;align-items:center;gap:3px;
  flex:0 1 27%;padding:0 1px 2px;border:0;background:transparent;box-shadow:none;text-align:center}
#actions button[data-action^=charge_] .move-gauge{order:-1;display:grid;place-items:center;
  width:min(100%,clamp(54px,24cqw,94px));height:auto;aspect-ratio:1;border-radius:50%;position:relative;
  border:3px solid #b8cad7;background:#172f41df;isolation:isolate;overflow:hidden;pointer-events:none}
#actions .move-gauge i{position:absolute;inset:0;background:var(--charge-fill,none)}
#actions [data-full=true]:not(:disabled) .move-gauge{border-color:#f5cd78;box-shadow:0 0 0 2px #20190b88}
#actions .move-stacks{position:relative;z-index:2;color:#fff;text-shadow:0 1px 2px #132932;
  font-size:clamp(15px,5cqw,22px);font-variant-numeric:tabular-nums}
#actions .move-title{font-size:clamp(10px,3cqw,14px);line-height:1.12;overflow-wrap:anywhere;
  color:#fff;text-shadow:0 1px 3px #000,0 0 3px #000}
#actions .move-state{min-height:0;color:#ffe9a5}
#actions .move-state:empty,#actions .move-readiness:not(:has([data-info]:not([hidden]))){display:none}
.hit-spark{left:70%;bottom:66%}
.hit-spark[data-target=own]{left:27%;bottom:42%}
#battle-center{position:absolute;z-index:5;inset:50% auto auto 50%;translate:-50% -50%;
  max-width:85%;font-size:clamp(17px,5cqw,24px);line-height:1.17;text-align:center;font-weight:800;
  color:white;text-shadow:0 2px 5px #000,0 0 4px #000;overflow-wrap:anywhere;pointer-events:none;
  padding:5px 10px;border-radius:8px;background:#102020dd}
/* The native reference's charged captions are horizontally centered in the
   upper part of the field; keep its major tap/animation area unobstructed. */
#battle-center[data-cue=charged],#battle-center[data-cue=incoming]{top:max(23%,116px);white-space:pre-line}
#battle-center[data-cue=countdown],#battle-center[data-cue=go]{font-size:clamp(60px,23cqw,104px);background:transparent}
.hit-spark[data-turns="1"]{font-size:clamp(25px,9cqw,40px)}
.hit-spark[data-turns="2"]{font-size:clamp(28px,10cqw,44px)}
.hit-spark[data-turns="3"],.hit-spark[data-turns="4"],.hit-spark[data-turns="5"]{font-size:clamp(31px,11cqw,49px)}
#swipe-board{position:absolute;inset:0;z-index:7;touch-action:none;user-select:none;overflow:hidden;
  background:linear-gradient(#12294294,transparent 44%,#18242964);outline-offset:-4px}
#swipe-status{position:absolute;top:max(23%,116px);left:50%;translate:-50% -50%;margin:0;width:90%;text-align:center;
  color:#fff;font-size:clamp(16px,5.2cqw,25px);font-weight:800;text-shadow:0 2px 4px #000;pointer-events:none}
#swipe-targets{position:absolute;inset:0;pointer-events:none;contain:layout paint}
.swipe-target{position:absolute;left:0;top:0;translate:-50% -50%;aspect-ratio:1;border:2px solid #edf2ffeb;border-radius:50%;
  background:var(--swipe-color,#cfdae377);display:grid;place-items:center}
#swipe-board[data-profile=steel] .swipe-target{background:#5998a680;border-color:#c4e7ee}
.swipe-target::after{content:'';width:31%;aspect-ratio:1;border:3px solid #fff;border-radius:50%}
#swipe-board[data-inactive=true]{cursor:default}
#battle[data-swiping=true] #actions,#battle[data-swiping=true] #field-switch,#battle[data-swiping=true] #battle-tap{visibility:hidden}
.battle-options{flex-wrap:wrap;justify-content:flex-start;margin-top:7px}.battle-options button{min-height:44px}
#autotap-wrap{margin-right:auto}.battle-info{margin:3px 0}#diagnostics-preview{width:100%;box-sizing:border-box} .battle-info summary{min-height:44px;display:flex;align-items:center;cursor:pointer}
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
#battle-hint:has(#hint-matchup:not([hidden])){max-height:calc(100dvh - 24px)}
#hint-matchup{border-top:1px solid #577975;padding-top:7px;font-size:.86rem;line-height:1.42;color:#dcf6eb}
#hint-reason{font-size:.85rem;line-height:1.42}
#battle-hint .hint-limits{font-size:.75rem;color:#cce4e0;line-height:1.35}
.scenario-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:8px;margin:8px 0}
.scenario-card{padding:9px;background:#142d37;border:1px solid #82b3ad;border-radius:12px}
.scenario-card h3{margin:0}.scenario-card ol{padding-left:1.45em}
.scenario-card li{margin-bottom:.3rem}.scenario-metrics{color:#c3f1df;font-weight:700}
#scenario-output p{font-size:.92rem}#scenario-review{margin-top:7px}
#switch-clock-lesson{box-sizing:border-box;width:min(30rem,calc(100% - 24px));max-height:calc(100dvh - 24px);overflow:auto;padding:16px}
#switch-clock-lesson h2{margin-top:0}
#switch-clock-actions{display:flex;flex-wrap:wrap;gap:8px}
#switch-clock-actions button{min-height:44px}
#switch-clock-actions button[hidden]{display:none}
</style></head><body><main id="practice-shell">
<nav><a href="/app/party">← パーティ作成</a></nav>
<header class="practice-head"><h1 id="practice-title">練習対戦</h1><span id="settings-home"><button type="button" id="settings-open" aria-haspopup="dialog" aria-controls="practice-settings">⚙ 設定</button></span></header>
<dialog id="practice-settings" aria-labelledby="settings-title">
<h2 id="settings-title">対戦設定</h2>
<div id="battle-menu" class="helper-row" hidden>
<button id="fullscreen-toggle" type="button">全画面にする</button>
<button id="menu-end-battle" class="danger" type="button">対戦を終了</button>
</div><p id="fullscreen-note" role="status" hidden></p>
<label for="practice-language">表示言語 / Language</label>
<select id="practice-language"><option value="ja">日本語</option><option value="en">English</option></select>
<label><input type="checkbox" id="swipe-default" autocomplete="off" checked><span id="swipe-default-label">ゲージ技のスワイプ練習を初期状態でオン</span></label>
<label><input type="checkbox" id="battle-sound" checked>自分の技の音</label>
<label><input type="checkbox" id="enemy-sound">相手の技の音</label>
<label><input type="checkbox" id="scene-sound" checked><span id="scene-sound-label">開始・スワイプ・結果の音</span></label>
<label><span id="sfx-volume-label">対戦の音量</span> <input type="range" id="sfx-volume" min="0" max="100" step="5" value="70"></label>
<fieldset class="battle-info"><legend>表示する情報</legend>
<label><input type="checkbox" data-show="hp" autocomplete="off">HPの数値</label>
<label><input type="checkbox" data-show="energy" autocomplete="off">スペシャル技のゲージ数値</label>
<label><input type="checkbox" data-show="counts" autocomplete="off">技1の回数・あと何回</label>
<label><input type="checkbox" data-show="lastmove" autocomplete="off" checked>直前の技・通常技名（スペシャル技の発動案内は常に表示）</label>
</fieldset>
<details id="battle-diagnostics" class="battle-info">
<summary id="diagnostics-title">対戦診断ログ</summary>
<label><input id="diagnostics-capture" type="checkbox" autocomplete="off" checked><span id="diagnostics-capture-label">このタブで記録する</span></label>
<p id="diagnostics-privacy">このタブのメモリだけに保持します。自動送信・永続保存はしません。</p>
<p id="diagnostics-range" role="status"></p>
<label id="diagnostics-preview-label" for="diagnostics-preview">直近16件のプレビュー</label>
<textarea id="diagnostics-preview" rows="5" readonly spellcheck="false" autocomplete="off" aria-describedby="diagnostics-privacy"></textarea>
<button id="diagnostics-copy" type="button" disabled>診断ログをコピー</button>
<p id="diagnostics-result" role="status"></p>
</details>
<button id="settings-close" type="button">閉じる</button></dialog>
<p id="status" role="status" aria-live="polite"></p>
<p id="disguise-model" hidden>ばけのかわの計算には仮仕様を使用します。</p>
<section id="login" hidden><h2>ログイン</h2>
<form id="login-form"><label for="key">接続キー</label><input id="key" type="password" required>
<button>接続</button></form>
<button id="reconnect-opponent-owner" type="button" class="ghost" hidden>現在の接続で確認</button></section>
<section id="setup" hidden><h2>対戦パーティの準備</h2>
<button id="restore-series" type="button" class="ghost" hidden></button>
<!--TACTICAL_LEARNING_PANEL-->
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
<p id="manual-stat-note">CPは10〜1500。個体値を入力する場合は攻撃・防御・HPをすべて入力してください。CPのみ入力した場合、一致する代表個体で計算します。CPが空欄の場合は対戦用のCPで計算します。</p>
<div id="own-custom-slots" class="builder-list"></div>
</div>
<label for="cpu-mode">CPUの編成モード</label>
<select id="cpu-mode" aria-describedby="cpu-description">
<option value="manual">手動</option><option value="random" selected>ランダム</option>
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
<p>CPが不明な場合は空欄のまま練習できます。CPを入力した場合は一致する代表個体で計算します。</p>
<div id="cpu-custom-slots" class="builder-list"></div>
<label for="opponent-save-name">相手パーティ名</label>
<input type="text" id="opponent-save-name" maxlength="60" autocomplete="off">
<button id="save-opponent" type="button" class="ghost">相手の6体を新規保存</button>
<p id="opponent-save-status" role="status"></p>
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
<p><a id="pick-only-link" href="/app/party#select-only-practice" target="_blank" rel="noopener">対戦なしで6→3選出を練習（別タブ）</a></p>
<p>パーティ作成で双方の6体を指定します。ここで選んだパーティは引き継ぎません。</p>
<label for="series-format">試合形式</label>
<select id="series-format"><option value="single">1試合</option><option value="bo3">BO3（2勝先取）</option></select>
<p id="manual-roster-error" role="status" hidden></p>
<button id="start">見せ合いを始める</button></div>
<div id="three-setup" hidden>
<p>1体目が先発です。スーパーリーグで、見せ合いをせずに始まります。</p>
<div id="quick-editor">
<div id="quick-own-slots" class="builder-list"></div>
<label for="quick-opponent">相手の3体</label>
<select id="quick-opponent"><option value="mirror">同じ種族と技（ミラーマッチ）</option><option value="custom">指定する</option><option value="saved">保存編成を指定</option><option value="saved-random">保存編成から均等抽選</option></select>
<label id="quick-saved-wrap" hidden>保存編成<select id="quick-saved"></select></label>
<fieldset id="quick-draw" hidden><legend>抽選候補（保存編成）</legend><div id="quick-draw-parties"></div>
<label for="quick-draw-seed">抽選番号</label><input id="quick-draw-seed" type="number" min="0" max="4294967295" step="1">
</fieldset>
<p id="quick-source-note" role="status" hidden><span id="quick-source-method"></span><br><strong>実戦の遭遇率：不明</strong></p>
<div id="quick-cpu-slots" class="builder-list" hidden></div>
</div>
<details class="subbox" id="fast-count-setup">
<summary id="fast-count-label">1ターン技を数える練習（任意）</summary>
<label id="fast-count-side-label" for="fast-count-side">どちらの先発の技1を数えるか</label>
<select id="fast-count-side" autocomplete="off">
<option id="fast-count-off" value="">練習なし（通常対戦）</option>
<option id="fast-count-self" value="self">自分の先発</option>
<option id="fast-count-opponent" value="opponent">相手の先発</option></select>
<p id="fast-count-rules">指定した先発の1ターン技の命中を数えます。最初のゲージ技・交代・ひんしなどまで。回答は対戦終了後です。</p>
<p><a id="fast-count-solo" href="/practice/fast-count/" target="_blank" rel="noopener">光と音だけの基礎練習を開く（別タブ）</a></p>
</details>
<button id="quick-start">3対3を始める</button>
<!--GENERATED_SHIELD_START-->
<!--BANKED_CHARGE_START-->
<!--SWITCH_CATCH_START-->
<!--SWITCH_CLOCK_START-->
<!--B05_SELECTED_START-->
<!--B05_START-->
<details class="subbox" id="practice-history" hidden data-quick-history="0" data-generated-history="0">
<summary id="history-title">保存済みの対戦局面</summary>
<p id="saved-practice-note" hidden>以前にこのアプリで練習して保存した局面です。今回の選出比較とは別です。選ぶだけでは始まらず、再現を押した時に版と局面を確認します。</p>
<label id="history-key-label" for="history-key">接続キーで履歴を確認</label>
<input id="history-key" type="password" autocomplete="off">
<button id="history-load" type="button">自分の記録を表示</button>
<label id="history-select-label" for="history-select" hidden>保存済み記録を選ぶ</label>
<select id="history-select" hidden></select>
<p id="history-position-results" role="status" hidden></p>
<button id="history-replay" type="button" hidden>局面を再現する</button>
<button id="history-favorite" type="button" aria-pressed="false" hidden>お気に入り</button>
<p id="history-status" role="status"></p>
</details>
</div></section>
<section id="series-status" aria-label="BO3の練習結果" hidden>
<p id="series-score" role="status"></p><ol id="series-games" hidden></ol>
</section>
<section id="preview" hidden><h2>3体を選ぶ</h2>
<p>チェック順が先発・2番手・3番手になります。</p>
<p id="roster-notice" role="note" hidden></p>
<p id="selection-time" role="timer" aria-label="選出の残り時間"></p>
<p id="selection-expired" role="status" aria-live="polite"></p>
<div class="grid preview-grid">
<div class="preview-column" role="group" aria-labelledby="selection-count"><h3 id="selection-count">自分 0 / 3</h3><ul id="picks"></ul></div>
<div class="preview-column" role="group" aria-labelledby="preview-enemy-heading"><h3 id="preview-enemy-heading">CPUの6体</h3><ul id="preview-enemy"></ul></div>
</div>
<button id="select-three">対戦開始</button></section>
<section id="battle" hidden>
<div class="battle-top"><h2 id="phase" aria-live="polite"></h2><p id="clock"></p></div>
<div class="arena-stage">
<div class="battle-hud">
<div class="arena own">
<div class="arena-heading"><h3 id="active-own"></h3></div>
<div class="side-indicators"><span id="own-remaining" class="pips" role="img"></span>
<span id="own-shields" class="pips shields" role="img"></span></div>
<div id="tempo-own" class="hud-tempo" role="img" hidden></div>
<p id="own-hp-number" class="arena-extra" data-info="hp" hidden></p>
<p id="last-own-move" class="arena-extra" data-info="lastmove" hidden></p>
<p id="own-count" class="arena-extra" data-info="counts" hidden></p>
<span id="settings-in-battle"></span></div>
<div class="arena enemy">
<div class="arena-heading"><h3 id="active-enemy"></h3></div>
<strong id="pattern-cpu" hidden>標準CPU</strong>
<div class="side-indicators"><span id="enemy-remaining" class="pips" role="img"></span>
<span id="enemy-shields" class="pips shields" role="img"></span></div>
<div id="tempo-enemy" class="hud-tempo" role="img" hidden></div>
<p id="enemy-hp-number" class="arena-extra" data-info="hp" hidden></p>
<p id="last-move" class="arena-extra" data-info="lastmove" hidden></p>
<p id="enemy-count" class="arena-extra" data-info="counts" hidden></p></div>
</div>
<div class="field-plane">
<div class="field-hp-anchor" data-side="own"><meter id="own-hp" class="field-hp" min="0" max="100" aria-label="自分のHP"></meter><span id="own-hit-label" class="field-hit-label" hidden></span></div>
<div class="field-hp-anchor" data-side="enemy"><meter id="enemy-hp" class="field-hp" min="0" max="100" aria-label="相手の推定HP"></meter><span id="enemy-hit-label" class="field-hit-label" hidden></span></div>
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
<div id="actions" aria-label="対戦操作" role="group">
<div class="action-lane" data-lane="charge" role="group" aria-label="ゲージ技" hidden></div>
<div class="action-lane" data-lane="shield" role="group" aria-label="シールド" hidden></div>
</div>
</div>
<div id="battle-center" hidden></div>
<div id="swipe-board" role="group" aria-label="ゲージ技のスワイプ練習" hidden>
<p id="swipe-status"></p><div id="swipe-targets" aria-hidden="true"></div></div>
</div>
<p id="prompt" role="timer" aria-label="対戦中の選択猶予"></p>
<div class="battle-options">
<label title="全18タイプ。丸をなぞった数で練習用の威力が変わります。">
<input type="checkbox" id="swipe-opt" autocomplete="off" checked><span id="swipe-option-label">ゲージ技のスワイプ練習</span></label>
<label id="autotap-wrap"><input type="checkbox" id="autotap" autocomplete="off">技1を自動で打つ</label>
<span id="fast-mode">技1：手動</span>
<button id="wait-once" type="button" class="ghost">1ターン待つ</button>
<button id="audio-resume" type="button" class="ghost" hidden>音を再開</button>
<button id="hint-open" type="button" aria-haspopup="dialog">技のカウント</button>
<button id="restart-battle" type="button" class="ghost">最初から始める</button>
</div>
<details class="subbox"><summary>控え・公開された相手</summary>
<div class="grid"><div><h3 id="own-heading"></h3><ul id="own-team"></ul></div>
<div><h3 id="enemy-heading"></h3><ul id="enemy-team"></ul></div></div></details>
<div id="battle-fullscreen-aux"></div>
<dialog id="battle-hint" aria-labelledby="hint-title">
<p class="hint-state">Ⅱ　対戦を一時停止中</p>
<h3 id="hint-title">この場面の技カウント</h3>
<div class="hint-card"><span id="hint-icon" class="hint-icon" aria-hidden="true"></span><p id="hint-choice"></p></div>
<ol id="hint-steps" class="hint-steps" aria-label="行動と確認の順序"></ol>
<p id="hint-reason"></p>
<p id="hint-matchup" hidden></p>
<p class="hint-limits">今のゲージからの目安です。相手の行動は予測せず、最善手や勝敗は計算していません。</p>
<button id="hint-close" type="button" autofocus>閉じて対戦を再開</button>
</dialog>
</section>
<section id="end" hidden><h2>対戦結果</h2><p id="result" role="status"></p><p id="result-clock"></p><p id="timeout-review-note" hidden></p>
<div id="fast-count-result" class="subbox" hidden>
  <h3 id="fast-count-title">1ターン技のカウント結果</h3>
  <p id="fast-count-target"></p>
  <form id="fast-count-form" hidden>
    <label id="fast-count-guess-label" for="fast-count-guess">命中は何回？</label>
    <input id="fast-count-guess" type="number" inputmode="numeric" min="0" max="10000" step="1" required autocomplete="off">
    <button type="submit" id="fast-count-submit">採点する</button>
    <button type="button" class="ghost" id="fast-count-skip">スキップ</button>
  </form>
  <p id="fast-count-feedback" role="status"></p>
</div>
<div id="review-wrap" hidden>
  <button id="review">勝ち方・もっと楽に勝つ手を調べる</button>
  <div id="review-output" aria-live="polite"></div>
  <button id="scenario-review" type="button">相手の方針別に比較する</button>
  <p id="scenario-consent">対戦後の仮想比較です。実際の相手の編成も計算に使いますが、未公開の控えや技は表示しません。</p>
  <div id="scenario-output" aria-live="polite"></div>
  <details id="recall-wrap" hidden>
    <summary id="recall-title">控えのゲージとHPを思い出す</summary>
    <form id="recall-form">
      <p id="recall-pokemon"></p>
      <label id="recall-energy-label" for="recall-energy">残りゲージ（通常技何回分・端数切り捨て）</label>
      <input id="recall-energy" type="number" min="0" max="100" step="1" inputmode="numeric" required>
      <label id="recall-hp-label" for="recall-hp">交代時のおおよその残りHP</label>
      <select id="recall-hp" required></select>
      <button id="recall-submit" type="submit">答え合わせ</button>
      <button id="recall-skip" type="button">スキップ</button>
    </form>
    <p id="recall-feedback" role="status"></p>
    <meter id="recall-hp-bar" min="0" max="100" hidden></meter>
    <ul id="recall-moves"></ul>
  </details>
</div>
<div class="helper-row">
<button id="rematch" hidden>選出を変えてもう一度</button>
<button id="repeat-selection" class="ghost" hidden>同じ相手でもう一度</button>
<button id="next-series-game" hidden>次の試合へ</button>
</div></section>
<p id="fixed-lesson-result" role="status" hidden></p>
<p id="practice-save-status" role="status" hidden></p>
<button id="practice-save-retry" type="button" hidden>結果の保存を再試行</button>

<div id="controls" hidden><button id="save-practice-position" type="button" hidden>この局面を保存</button><button id="refresh" hidden>状態を取得し直す</button><button id="close">対戦を終了</button></div>

</main><script>
/*BATTLE_DIAGNOSTICS_ADAPTER*/
</script><script>
'use strict';
const $ = id => document.getElementById(id);
let language='ja';
try{if(localStorage.getItem('battle-ui-language')==='en') language='en';}catch{}
const t=(ja,en)=>language==='en'?en:ja;
const SWIPE_DEFAULT_KEY='battle-ui-swipe-default';
let swipeDefault=true, swipeBattleId=null;
try{swipeDefault=localStorage.getItem(SWIPE_DEFAULT_KEY)!=='off';}catch{}
$('swipe-default').checked=$('swipe-opt').checked=swipeDefault;
$('swipe-default').addEventListener('change',()=>{
  swipeDefault=$('swipe-default').checked;
  $('swipe-opt').checked=swipeDefault;
  try{localStorage.setItem(SWIPE_DEFAULT_KEY,swipeDefault?'on':'off');}catch{}
});
const createFastCount=(()=>{
/*FAST_COUNT_ADAPTER*/
return createBattleCount;
})();
let fastCountExercise=null;

const route = 'team-battle/';
/*TACTICAL_LEARNING_VIEW*/
const learningRoot=$('tactical-learning');
const learning=learningRoot?createTacticalLearning(learningRoot,
  $('banked-charge-start')?()=>$('banked-charge-start').click():null):null;
let key='', catalog={}, moves={}, speciesAliases={}, current=null, loaded=false, busy=false, stale=false;
let practiceMoveVersion=null;
let reconnectOpponentSave=false, practicePartyOwner=null, suspendedPartySelection=null;
let recall;

// Optional, failure-isolated adapter. Never pass raw API responses, identifiers,
// network errors, DOM events or clipboard data into the core diagnostic recorder.
const DIAG_CAPACITY=160,DIAG_PREVIEW_ROWS=16;
let diag=null,diagEpoch=null,diagPartial=false,diagCopyVersion=0,diagFailed=false;
const diagnosticGuard=fn=>{try{return fn();}catch{return undefined;}};
function projectDiagnosticState(state){
  const view=state?.observation;
  if(!view?.own) {
    return Number.isInteger(state?.result?.turns)&&Number.isInteger(state?.revision)
      ? {revision:state.revision,turn:state.result.turns,settledAttacks:[]} : null;
  }
  const slot=view.own.active_slot;
  const attacks=Array.isArray(view.recent_events)?view.recent_events.slice(-64):[];
  return {revision:state.revision,turn:view.turn,ownSlot:slot,ownEnergy:view.own.team?.[slot]?.energy_points,
    settledAttacks:attacks.map(e=>({seq:e?.seq,turn:e?.turn,actor:e?.actor,kind:e?.kind,moveId:e?.move_id}))};
}
const B05_SELECTED='opponent-switch-selected-opening-v1';
let selectedSwitchOpening=null;
const B05_IDS=new Set(['opponent-switch-opening-v1','opponent-switch-one-fast-v1','opponent-switch-two-fast-v1']);
function isB05(state){
  return state?.mode==='fixed_tactical_lesson'&&state.tactical_source==='synthetic_fixed'&&(B05_IDS.has(state.exercise_id)||state.exercise_id===B05_SELECTED);
}
function beginDiagnostics(state,freshOpening=false){
  if(isB05(state))return;
  if(freshOpening)diagFailed=false;
  if(diagFailed||!$('diagnostics-capture').checked||state?.status!=='battle'||
     typeof createBattleDiagnostics!=='function')return;
  const ok=diagnosticGuard(()=>{
    diagCopyVersion++;diag=null;diagEpoch=null;
    $('diagnostics-result').textContent='';$('diagnostics-preview').value='';
    delete $('diagnostics-preview').dataset.full;
    diag=createBattleDiagnostics({capacity:DIAG_CAPACITY,publicMoveIds:Object.keys(moves)});
    diagEpoch=diag.begin();
    diagPartial=!freshOpening&&(state.observation?.turn!==1||state.revision!==0);
    diag.observe(diagEpoch,projectDiagnosticState(state));
    diag.state(diagEpoch,'visibility',document.hidden?'hidden':'visible');
    captureDiagnosticState('fullscreen',document.fullscreenElement===battleSurface?'native':immersiveFallback?'expanded':'windowed');
    diag.state(diagEpoch,'pause',settingsPaused?'settings':pausedAt!==null?'hint':'running');
    return true;
  });
  if(!ok){diag=null;diagEpoch=null;diagFailed=true;}
}
function endDiagnostics(){
  const recorder=diag,token=diagEpoch;
  diagEpoch=null;diagnosticGuard(()=>recorder?.end(token));
}
function captureDiagnosticState(kind,value){
  diagnosticGuard(()=>{if(diagEpoch)diag?.state(diagEpoch,kind,value);});
}
function observeDiagnostics(state){
  diagnosticGuard(()=>{if(diagEpoch)diag?.observe(diagEpoch,projectDiagnosticState(state));});
}
function diagnosticOutcome(error){
  const status=error?.status;
  return status===409?'conflict':!status?'transport_error':status>=500?'server_error':'rejected';
}
function renderDiagnostics(){
  diagnosticGuard(()=>{
    const enabled=!diagFailed&&$('diagnostics-capture').checked&&typeof createBattleDiagnostics==='function';
    const snap=diag?.snapshot(),rows=snap?.rows??[];
    $('diagnostics-capture').disabled=typeof createBattleDiagnostics!=='function';
    $('diagnostics-title').textContent=t('対戦診断ログ','Battle diagnostics');
    $('diagnostics-capture-label').textContent=t('このタブで記録する','Record in this tab');
    $('diagnostics-privacy').textContent=t('このタブのメモリだけに保持します。自動送信・永続保存はしません。',
      'Kept only in this tab. Nothing is uploaded or stored permanently.');
    const full=$('diagnostics-preview').dataset.full==='true';
    $('diagnostics-preview-label').textContent=full?t('コピー用の全件テキスト','Full log for manual copy'):
      t('直近16件のプレビュー','Preview of the last 16 entries');
    $('diagnostics-copy').textContent=t('診断ログをコピー','Copy diagnostic log');
    $('diagnostics-copy').disabled=!enabled||!rows.length;
    const turns=rows.map(row=>row.turn).filter(Number.isInteger);
    const range=turns.length?t('／ターン ',' / turns ')+Math.min(...turns)+'–'+Math.max(...turns):'';
    const partial=diagPartial&&snap?.initial?t('／途中から記録',' / started mid-battle'):'';
    const dropped=snap?.dropped?t('／古い記録 ', ' / dropped ')+snap.dropped+t(' 件を除外',''):'';
    $('diagnostics-range').textContent=enabled?rows.length+' / '+DIAG_CAPACITY+t(' 件（このタブの対戦）',' entries (this tab)')+
      range+partial+dropped:t('診断ログは無効です。','Diagnostics are off or unavailable.');
    if(!full)
      $('diagnostics-preview').value=enabled?rows.slice(-DIAG_PREVIEW_ROWS).map(row=>JSON.stringify(row)).join('\n'):'';
  });
}
$('diagnostics-capture').addEventListener('change',()=>{
  diagCopyVersion++;diagFailed=false;
  $('diagnostics-result').textContent='';delete $('diagnostics-preview').dataset.full;
  if(!$('diagnostics-capture').checked){
    const recorder=diag;diag=null;diagEpoch=null;diagPartial=false;
    diagnosticGuard(()=>recorder?.clear());
  }else if(current?.status==='battle')beginDiagnostics(current);
  renderDiagnostics();
});
$('diagnostics-copy').addEventListener('click',async()=>{
  const recorder=diag,version=diagCopyVersion;
  const text=diagnosticGuard(()=>recorder?.copyText());
  if(!text||!$('diagnostics-capture').checked||$('diagnostics-copy').disabled)return;
  try{
    await navigator.clipboard.writeText(text);
    if(version===diagCopyVersion&&recorder===diag)
      $('diagnostics-result').textContent=t('コピーしました。','Copied.');
  }catch{
    if(version!==diagCopyVersion||recorder!==diag||!$('practice-settings').open)return;
    const panel=$('diagnostics-preview');
    panel.dataset.full='true';panel.value=text;panel.focus();panel.select();
    $('diagnostics-preview-label').textContent=t('コピー用の全件テキスト','Full log for manual copy');
    $('diagnostics-result').textContent=t('自動コピーできませんでした。表示中のテキストを選択してコピーしてください。',
      'Automatic copy was blocked. Copy the selected text manually.');
  }
});
document.addEventListener('pointerdown',diagnosticPointer,true);
document.addEventListener('pointercancel',diagnosticPointer,true);
function diagnosticPointer(event){
  diagnosticGuard(()=>{
    if(!diagEpoch||current?.status!=='battle'||!event.isTrusted)return;
    const target=event.target.closest('#battle-tap,#wait-once,.action-lane[data-lane=charge] button,#swipe-board');
    if(!target)return;
    const surface=target.id==='battle-tap'?'battle_field':target.id==='wait-once'?'wait_button':
      target.id==='swipe-board'?'swipe_board':'charge_button';
    diag.touch(diagEpoch,event.type==='pointerdown'?'start':'cancel',surface,event.pointerType);
  });
}

function resetRecall(){
  recall={revision:null,seq:0,complete:true,opponents:new Map(),question:null,matchups:new Map()};
  $('hint-matchup').textContent='';$('hint-matchup').hidden=true;
  $('recall-wrap').open=false;
  $('recall-form').reset();
  $('recall-feedback').textContent='';
  $('recall-moves').replaceChildren();
  $('recall-hp-bar').hidden=true;
}

// Validate the whole rolling window, including events already counted. A contiguous
// prefix alone cannot prove the last hit arrived. Never consult a roster here.
function publicEvents(events){
  return Array.isArray(events)&&events.length<=24&&events.every(e=>
    Number.isSafeInteger(e?.seq)&&e.seq>0&&['self','opponent'].includes(e.actor)&&
    ['fast','charged','switch','charge_announced','passive','disguise_busted','faint'].includes(e.kind)&&
    (e.kind==='disguise_busted'||(typeof e.species==='string'&&e.species.length>0))&&
    (!['fast','charged','passive'].includes(e.kind)||(typeof e.move_id==='string'&&e.move_id.length>0)));
}

function validateCountWindow(state,catalogMoves,tracker){
  const w=state.count_window, events=state.observation.recent_events;
  if(!w||w.revision!==state.revision||!Number.isSafeInteger(w.tail)||w.tail<tracker.seq||
     w.tail!==(events.at(-1)?.seq??0)||events.length!==Math.min(w.tail,24)||
     typeof w.version!=='string'||!/^[a-f0-9]{64}$/.test(w.version)||
     (tracker.version&&tracker.version!==w.version)||!Array.isArray(w.resolved)||
     (state.revision===tracker.revision&&w.tail!==tracker.seq)) return false;
  const window=new Map();
  let n=0;
  for(const e of events){
    if(!Number.isSafeInteger(e.turn)||e.turn<1||e.turn>state.observation.turn||
       e.seq!==w.tail-events.length+window.size+1) return false;
    const signature=JSON.stringify([e.turn,e.kind,e.actor,e.species,e.move_id,e.shielded,
      e.previous_species,e.forced,e.by_move,e.disguise]);
    if(e.seq<=tracker.seq&&tracker.window?.get(e.seq)!==signature) return false;
    window.set(e.seq,signature);
    if(e.actor!=='opponent'||!['cramorant','mimikyu'].includes(e.species)||
       !['fast','charged'].includes(e.kind)) continue;
    const row=w.resolved[n++];
    if(!Array.isArray(row)||row[0]!==e.seq||row[1]!==e.species||row[2]!==e.move_id||
       !Array.isArray(row[3])) return false;
    const m=catalogMoves[e.move_id], units=row[3];
    if(!Number.isInteger(units[0])||units[0]<=0||units[0]>100) return false;
    if(e.kind==='fast'){
      if(units.length!==2||units[0]!==m?.energyGain||units[1]!==m?.cooldown||
         !Number.isInteger(units[1]/TURN_MS)||units[1]<TURN_MS||units[1]>5*TURN_MS) return false;
    }else if(units.length!==1||units[0]!==m?.energy) return false;
  }
  if(n!==w.resolved.length) return false;
  tracker.version=w.version;
  tracker.window=window;
  return true;
}

// All inputs are from responses already visible during the battle. Never read
// the review service, the CPU roster, or the engine's energy/HP state.
function recordRecall(state, catalogMoves, tracker){
  const view=state?.observation;
  if(state?.mode!=='quick_three'||!Number.isSafeInteger(state.revision)) return;
  if(tracker.revision!==null&&state.revision<tracker.revision) return;
  const generation=state.opening_revision;
  const valid=!view?.eventsMissing&&publicEvents(view?.recent_events);
  const opening=valid&&view.turn===1&&view.phase==='turn'&&!view.recent_events.length;
  // A recovery may already be past the first turn or even past the new result.
  if(tracker===recall&&tracker.revision!==null&&tracker.battle===state.battle_id&&
     ((generation!=null&&generation!==tracker.generation)||
      (generation==null&&state.revision>tracker.revision&&
       (opening||view?.turn<tracker.turn||(valid&&(view.recent_events.at(-1)?.seq??0)<tracker.seq))))){
    resetRecall();
    tracker=recall;
  }
  if(state.status!=='battle'||!view) return;
  if(tracker.revision===null){
    tracker.battle=state.battle_id;
    tracker.generation=generation;
    tracker.start=opening&&(generation==null||generation===state.revision)?state.revision:null;
  }else if(tracker.battle!==state.battle_id){
    tracker.battle=null;
    tracker.matchups.clear();
  }
  if(!valid||(tracker.battle&&!validateCountWindow(state,catalogMoves,tracker))){
    tracker.unverified=true;
    tracker.question=null;
    for(const member of tracker.opponents.values()) member.known=false;
    if(!valid||state.count_window) tracker.complete=false;
  }
  // A retry can contradict the public move list even with an identical event window.
  // Invalidate only this decision, shared by the hint and review. Never replay a hit.
  const prior=tracker.matchups.get(tracker.lastKey);
  if(prior?.revision===state.revision&&prior.charges.length&&
     (tracker.unverified||tracker.lastKey!==view.turn+'/'+view.phase||
      !matchesResolvedMoves(publicTarget(view.opponent,prior.id),tracker.opponents.get(prior.id),catalogMoves))){
    prior.charges=[];
  }
  if(tracker.revision===state.revision) return;
  const consecutive=tracker.revision!==null&&tracker.revision+1===state.revision;
  // A reconnect can skip the observation in which the bench HP was sampled.
  // Keep already proven historical questions, but do not build new ones from a discontinuity.
  if(tracker.revision!==null&&!consecutive) tracker.complete=false;
  tracker.revision=state.revision;
  tracker.turn=view.turn;
  const events=valid?view.recent_events.filter(event=>event.seq>tracker.seq):[];
  const latestSwitch=events.findLast(event=>event.actor==='opponent'&&event.kind==='switch');
  for(const event of events){
    if(event.seq!==tracker.seq+1) tracker.complete=false;
    tracker.seq=event.seq;
    if(!tracker.complete||event.actor!=='opponent') continue;
    // An announcement is not a spend. Only its public resolution can clear it.
    if(event.kind==='charge_announced'&&['cramorant','mimikyu'].includes(event.species)){
      const member=tracker.opponents.get(event.species);
      if(member){
        if(member.pendingCharge) member.uncertainSpend=true;
        member.pendingCharge={turn:event.turn};
      }
    }else if(event.kind==='fast'||event.kind==='charged'){
      const id=event.species;
      if(!tracker.opponents.has(id)){
        // Some forms use special energy rules. Omit them from this drill.
        tracker.opponents.set(id,{points:0,gain:0,fast:null,known:!id.startsWith('aegislash'),moves:[]});
      }
      const member=tracker.opponents.get(id);
      if(tracker.unverified&&(id==='cramorant'||id==='mimikyu')) member.known=false;
      if(!member.known) continue;
      const move=catalogMoves[event.move_id];
      if(event.kind==='fast'){
        const gain=move?.energyGain;
        member.known=Number.isInteger(gain)&&gain>0&&(!member.fast||member.fast===event.move_id);
        if(!member.known) continue;
        member.gain=gain;
        member.fast=event.move_id;
        member.points=Math.min(100,member.points+gain);
      }else{
        const cost=move?.energy;
        member.known=Number.isInteger(cost)&&cost>0&&cost<=member.points;
        if(!member.known) continue;
        member.points-=cost;
        if(id==='cramorant'||id==='mimikyu'){
          const spent=member.usedCharges??=new Map();
          if((member.pendingCharge&&member.pendingCharge.turn!==event.turn)||
             (spent.has(event.move_id)&&spent.get(event.move_id)!==cost)) member.uncertainSpend=true;
          member.pendingCharge=null;
          spent.set(event.move_id,cost);
        }
      }
      member.moves.push(event.move_id);
      if(member.moves.length>4) member.moves.shift();
    }else if(event===latestSwitch&&consecutive&&event.forced===false&&event.species===view.opponent.active_species){
      const id=event.previous_species;
      const member=tracker.opponents.get(id);
      const visible=view.opponent.revealed?.find?.(row=>row?.species===id);
      const hp=visible?.hp_bucket_5pct;
      if(member?.known&&member.fast&&visible?.seen_moves?.includes?.(member.fast)&&!visible.fainted&&
         Number.isInteger(hp)&&hp>=0&&hp<=20){
        tracker.question={species:id,turn:event.turn,energy:Math.floor(member.points/member.gain),hp,moves:[...member.moves]};
      }
    }
  }
  if(!fastCountExercise&&tracker.battle) recordMatchup(view,tracker);
}

const disguiseText=d=>d==='intact'?t(' · ばけのかわ未発動',' · Disguise intact'):d==='busted'?t(' · ばけのかわ発動済',' · Disguise busted'):'';
const gulpText=f=>f==='cramorant_gulping'?t(' · サシカマスをくわえた',' · Gulping'):f==='cramorant_gorging'?t(' · ピカチュウをくわえた',' · Gorging'):'';
function publicTarget(opponent,id){
  if(opponent?.active_species!==id||!Array.isArray(opponent.revealed)) return;
  const rows=opponent.revealed.filter(row=>row?.species===id);
  if(rows.length===1&&rows[0].fainted===false) return rows[0];
}

function matchesResolvedMoves(visible,member,catalogMoves){
  const seen=visible?.seen_moves, spent=member?.usedCharges;
  // The native view lists each resolved move once, in no guaranteed order.
  return !!spent&&Array.isArray(seen)&&seen.length===spent.size+1&&seen.includes(member.fast)&&
    [...spent].every(([mid,cost])=>seen.includes(mid)&&catalogMoves[mid]?.energy===cost)&&
    member.gain<=100&&member.gain===catalogMoves[member.fast]?.energyGain;
}

// The review identifies a public turn and phase, not a copy of the observation.
// Keep the pre-action facts only. A later reveal must never fill an earlier gap.
function recordMatchup(view,tracker){
  const {turn,phase,opponent,own,legal_actions:legal}=view, id=opponent.active_species;
  const key=turn+'/'+phase;
  tracker.lastKey=key;
  const duplicate=tracker.matchups.has(key);
  tracker.matchups.set(key,null);
  if(duplicate||(id!=='cramorant'&&id!=='mimikyu')) return;
  const visible=publicTarget(opponent,id);
  if(!visible) return;
  const member=tracker.opponents.get(id), active=own.team[own.active_slot];
  const disguise=id==='mimikyu'&&visible.disguise===opponent.active_disguise?visible.disguise:null;
  const form=id==='cramorant'?opponent.active_gulp_form:null;
  const charges=[];
  const spent=member?.usedCharges;
  // A catalogue refresh or an unmatched reveal invalidates the whole balance.
  // Never resolve an unknown move by consulting an opponent loadout.
  if(phase==='turn'&&tracker.start!==null&&tracker.complete&&member?.known&&member.fast&&
     !tracker.unverified&&!member.pendingCharge&&!member.uncertainSpend&&matchesResolvedMoves(visible,member,moves)){
    const turns=moves[member.fast]?.cooldown/TURN_MS;
    for(const [mid,cost] of spent){
      if(!Number.isInteger(cost)||cost<=0||cost>100||!Number.isInteger(turns)||turns<1||turns>5) continue;
      const {hits}=chargeReadiness({fast_move:member.fast,energy_points:member.points},{energy_cost:cost});
      if(Number.isInteger(hits)) charges.push({mid,fast:member.fast,turns,hits,cost});
    }
  }
  const switches=own.team.filter((_,i)=>legal.includes('switch_'+i)).map(row=>row.species);
  const ready=active.charged_moves.filter((_,i)=>legal.includes('charge_'+i)).map(row=>row.move_id);
  tracker.matchups.set(key,{turn,id,form,disguise,charges,switches,ready,actor:active.species,
    revision:tracker.revision,shields:opponent.shields,legal:[...legal]});
}

function matchupText(entry){
  const {turn,id,form,disguise,charges,switches,ready,legal}=entry;
  const state=disguiseText(disguise)||gulpText(form)||(id==='mimikyu'
    ?t(' · ばけのかわ不明',' · Disguise unknown'):t(' · くわえた姿は未確認',' · Loaded form not observed'));
  const parts=[t(turn+'ターン目','Turn '+turn)+' · '+name(id)+state+t('（練習用）',' (practice)')];
  for(const {mid,fast,turns,hits,cost} of charges){
    const label=move(mid)+t('（消費'+cost+'）',' ('+cost+' energy)');
    parts.push(hits?t(label+'まで、'+move(fast)+'（'+turns+'ターン技）あと'+hits+'回が目安',
      label+' needs about '+hits+' more hits with '+move(fast)+' ('+turns+' turns)')
      :t(label+'は追加の命中なしで届く目安',label+' may already be ready'));
  }
  parts.push(charges.length?t('未使用の技は不明','Unseen moves are unknown')
    :t('相手のゲージ技までの回数は不明','Hits until the opposing charge are unknown'));
  const options=[];
  if(ready.length) options.push(t('今撃つ','Charge now'));
  if(legal.includes('fast')) options.push(t('技1','Fast attack'));
  if(legal.includes('wait')) options.push(t('待つ','Wait'));
  if(switches.length) options.push(t('交代','Switch'));
  if(legal.includes('shield_yes')) options.push(t('盾を使う','Shield'));
  if(legal.includes('shield_no')) options.push(t('盾を温存','Save shield'));
  if(options.length) parts.push(t('選べる手　','Available actions · ')+options.join(' / '));
  return parts.join(' · ');
}

function reviewedMatchup(turn,phase,index){
  if(current?.mode!=='quick_three'||current.status!=='terminated'||current.battle_id!==recall.battle||
     recall.start===null||current.revision!==recall.revision+1||!recall.complete||fastCountExercise) return;
  const entry=recall.matchups.get(turn+'/'+phase);
  if(entry&&entry.turn===turn&&(index===undefined||index===entry.revision-recall.start)) return entry;
}

function recommendationMatchup(result){
  const at=reviewedMatchup(result.turn,result.type==='shield'?'shield':'turn',result.index);
  if(!at||at.actor!==result.species) return;
  if(result.type==='shield'){
    if(typeof result.use_shield==='boolean'&&at.legal.includes(result.use_shield?'shield_yes':'shield_no')) return at;
  }else if(result.type==='switch'){
    if(result.opponent_gulp_form!==undefined&&(!gulpText(at.form)||at.form!==result.opponent_gulp_form)) return;
    if(at.switches.includes(result.target)) return at;
  }else if(at.ready.includes(result.move_id)){
    if(result.type==='other_charge'&&at.ready.length>1) return at;
    if(['charge_now','charge_later'].includes(result.type)&&at.legal.includes('fast')) return at;
  }
}

function showRecallQuestion(){
  const question=recall.question;
  if(!question) return;
  $('recall-pokemon').textContent=t(question.turn+'ターン目に控えへ','Switched out on turn '+question.turn)+' · '+name(question.species);
  if(!$('recall-hp').options.length){
    $('recall-hp').replaceChildren(...['', '1', '2', '3', '4'].map((value,i)=>
      new Option([t('選択してください','Select'), '0–25%', '>25–50%', '>50–75%', '>75–100%'][i],value)));
  }
}
resetRecall();
$('recall-wrap').addEventListener('toggle',()=>{if($('recall-wrap').open) showRecallQuestion();});
$('recall-skip').addEventListener('click',()=>{$('recall-wrap').open=false;});
$('recall-form').addEventListener('submit',event=>{
  event.preventDefault();
  const question=recall.question;
  if(!question||current?.status!=='terminated') return;
  const correct=Number($('recall-energy').value)===question.energy&&
    Number($('recall-hp').value)===Math.max(1,Math.ceil(question.hp/5));
  const hpText=question.hp===0?t('約0～2.5%（ひんしではない）','About 0–2.5% (not fainted)'):t('約','about ')+question.hp*5+'%';
  $('recall-feedback').textContent=(correct?t('正解。','Correct. '):t('答え合わせ。','Answer. '))+
    t('通常技 ','Fast attacks worth: ')+question.energy+t('回分・HP ',' · HP ')+hpText;
  const bar=$('recall-hp-bar');
  bar.value=question.hp*5;
  bar.setAttribute('aria-label',t('交代時の概算HP','Approximate HP when switching out'));
  bar.hidden=false;
  $('recall-moves').replaceChildren(...question.moves.map(id=>{
    const row=document.createElement('li');
    row.textContent=move(id);
    return row;
  }));
});
const picks = [];
let selectionDeadline=0, selectionTimer=null, selectionSeconds=90;
const TURN_MS=500, OPENING_MS=2000, SHIELD_PROMPT_MS=5000, REPLACE_PROMPT_MS=8000;
// The native and disguise 3v3 engines both use 45000 ms and accept a swap from <= one turn.
const SWITCH_MS=45000;
$('autotap').checked=false;
let openingPending=false, openingAudioCycle=0;
let centerGoUntil=0,centerMove=null,centerTimer=null,centerChargeSeq=null;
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
    const gauge=document.createElement('span'),state=document.createElement('span'),stacks=document.createElement('b');
    state.className='move-state';
    title.className='move-title';readiness.className='move-readiness';
    energy.dataset.info='energy';energy.hidden=true;
    remaining.dataset.info='counts';remaining.hidden=true;
    energy.className='move-energy';remaining.className='move-remaining';
    gauge.className='move-gauge';gauge.setAttribute('aria-hidden','true');
    stacks.className='move-stacks';stacks.hidden=true;
    gauge.append(document.createElement('i'),stacks);readiness.append(energy,remaining);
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
  if(!entry||!Object.hasOwn(catalog,sid)) return false;
  if((entry.tags||[]).includes('mega')) return false;
  if(sid.startsWith('minior')||sid.startsWith('cramorant_')) return false;
  return true;
}
function clauseOf(sid){
  const entry=catalog[sid];
  if(!entry) return sid;
  return String(entry.dex || sid.replace(/_shadow$/,''));
}
function normQuery(text){
  return String(text||'').normalize('NFKC').trim().toLowerCase()
    .replace(/[ぁ-ゖ]/g,ch=>String.fromCharCode(ch.charCodeAt(0)+96))
    .replace(/[\s_()・.\-]+/g,'');
}
let speciesSearch=[];
function buildSpeciesCatalogIndex(){
  speciesAliases=Object.create(null);
  speciesSearch=Object.entries(catalog).filter(([sid,e])=>isLegalSpecies(sid,e))
    .sort((a,b)=>name(a[0]).localeCompare(name(b[0]),'ja')).map(([sid,entry])=>{
      const shadow=sid.endsWith('_shadow');
      const baseId=sid.replace(/_shadow$/,'');
      const baseName=name(baseId);
      const region=baseId.match(/_(alolan|galarian|hisuian|paldean)$/)?.[1];
      const prefixes={alolan:['a','アロ'],galarian:['g','ガラ'],hisuian:['h','ヒス'],paldean:['p','パル']}[region];
      const aliases=new Set([sid,entry.name,entry.name_ja,...(entry.aliases||[])].filter(Boolean).map(normQuery));
      if(shadow){
        for(const prefix of ['s','shadow','シャドウ']){
          aliases.add(normQuery(prefix+baseName));
          aliases.add(normQuery(prefix+baseId));
        }
      }
      if(prefixes){
        const root=name(baseId.replace(/_[^_]+$/,''));
        for(const prefix of prefixes) aliases.add(normQuery((shadow?'s':'')+prefix+root));
      }
      for(const alias of aliases) (speciesAliases[alias]??=[]).push(sid);
      const localized=entry.name_ja||entry.name||sid;
      const label=shadow&&!/シャドウ|shadow/i.test(localized)?localized+'（シャドウ）':localized;
      return {sid,aliases:[...aliases],label};
    });
}
function resolveSpecies(raw){
  const id=String(raw||'').trim().toLowerCase();
  if(isLegalSpecies(id,catalog[id])) return id;
  const exact=speciesAliases[normQuery(raw)];
  return exact?.length===1 ? exact[0] : '';
}
function speciesCandidates(raw){
  const q=normQuery(raw);
  if(!q) return [];
  const rank=item=>item.aliases.includes(q)?0:item.aliases.some(alias=>alias.startsWith(q))?1:2;
  return speciesSearch.filter(item=>item.aliases.some(alias=>alias.includes(q)))
    .map(item=>({item,rank:rank(item)})).sort((a,b)=>a.rank-b.rank).slice(0,8).map(({item})=>item);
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
const savedPartyRevisions = new Map();
const copiedStats = ['atk','def','hp','level_override'];
const rosterStats = [...copiedStats,'cp'];
function clearCopiedStats(slot){
  for(const key of rosterStats) delete slot[key];
}
function validSecond(entry,row){
  const pool=new Set(entry?.chargedMoves||[]);
  return pool.has(row.charged1)&&(pool.size===1 ? row.charged2==='' :
    pool.has(row.charged2)&&row.charged1!==row.charged2);
}
function supportedSavedRows(party, rows){
  if((party.ruleset!=null && party.ruleset!=='cp1500-lv50') || party.mega_rules && Object.keys(party.mega_rules).length){
    throw Error('保存パーティの大会・メガ条件はこの対戦では使えません');
  }
  if(!Array.isArray(rows) || rows.length!==6) throw Error('保存済みの6体が必要です');
  for(const row of rows){
    const raw=String(row?.species||'').trim().toLowerCase();
    const sid=raw.endsWith('_shadow-shadow')?raw.slice(0,-7):raw;
    const entry=catalog[sid];
    if(!entry || !isLegalSpecies(sid,entry) ||
       row.mega_level!=null && row.mega_level!=='' || row.charged3!=null && row.charged3!==''){
      throw Error('この対戦に未対応の保存メンバーです: '+raw);
    }
    if(!entry.fastMoves?.includes(row.fast) || !entry.chargedMoves?.includes(row.charged1) ||
       !validSecond(entry,{...row,charged2:row.charged2??''})){
      throw Error('現在の対戦データと保存技が一致しません: '+raw);
    }
  }
}
async function readSelectedParty(id){
  const party=await api('party/get',{id});
  const revision=savedPartyRevisions.get(id);
  if(revision!==undefined && livePartyRevision(party)!==revision){
    throw Error('保存パーティが更新されました。接続し直してから再選択してください');
  }
  return party;
}
function livePartyRevision(party){
  return Number.isSafeInteger(party.revision)&&party.revision>0?party.revision:undefined;
}
function refreshSlotStats(card,slot){
  for(const input of card.querySelectorAll('.slot-stats input')){
    input.value=slot[input.dataset.stat]??'';
    input.disabled=busy||!slot.species;
  }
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
    clearCopiedStats(slotObj);
    slotObj.species='';slotObj.fast='';slotObj.charged1='';slotObj.charged2='';
    info.textContent=allowEmpty?'未指定（自動補完）':'ポケモンを指定してください';
    info.className='slot-resolved'+(allowEmpty?'':' warn');
    refreshSlotStats(card,slotObj);
    for(const sel of [fSel,c1Sel,c2Sel]){sel.replaceChildren();sel.disabled=true;}
    return;
  }
  if(!sid){
    clearCopiedStats(slotObj);
    slotObj.species='';
    info.textContent='候補からポケモンを選んでください';
    refreshSlotStats(card,slotObj);
    info.className='slot-resolved warn';
    for(const sel of [fSel,c1Sel,c2Sel]){sel.replaceChildren();sel.disabled=true;}
    return;
  }
  const changed=slotObj.species!==sid;
  slotObj.species=sid;
  const entry=catalog[sid];
  const defs=defaultMovesFor(sid);
  if(changed){
    clearCopiedStats(slotObj);
    slotObj.fast=defs.fast;
    slotObj.charged1=defs.charged1;
    slotObj.charged2=defs.charged2;
  }
  const iv=[slotObj.atk,slotObj.def,slotObj.hp];
  info.textContent=name(sid)+' ('+sid+')'+(iv.every(v=>v!=null)?' / IV '+iv.join('/'):'')+
    (slotObj.level_override!=null?' / PL '+slotObj.level_override:'');
  info.className='slot-resolved';
  refreshSlotStats(card,slotObj);
  fSel.disabled=busy;c1Sel.disabled=busy;c2Sel.disabled=busy;
  fillMoveSelect(fSel, entry.fastMoves||[], slotObj.fast);
  fillMoveSelect(c1Sel, entry.chargedMoves||[], slotObj.charged1);
  if(new Set(entry.chargedMoves||[]).size===1){
    c2Sel.replaceChildren(new Option('1種類のみ',''));c2Sel.disabled=true;
  }else fillMoveSelect(c2Sel, entry.chargedMoves||[], slotObj.charged2);
  slotObj.fast=fSel.value;
  slotObj.charged1=c1Sel.value;
  slotObj.charged2=c2Sel.value;
}
let activeSpeciesSearch=null;
window.visualViewport?.addEventListener('resize',()=>activeSpeciesSearch?.());
function revealSpeciesSearch(panel,input){
  if(panel.hidden||document.activeElement!==input) return;
  const viewport=window.visualViewport;
  const top=viewport?.offsetTop??0;
  const bottom=top+(viewport?.height??window.innerHeight);
  const panelTop=panel.getBoundingClientRect().top;
  const inputBottom=input.getBoundingClientRect().bottom;
  if(inputBottom>bottom-10) window.scrollBy({top:inputBottom-bottom+10});
  else if(panelTop<top+10) window.scrollBy({top:panelTop-top-10});
}
function buildSlotEditor(containerId, slots, {allowEmpty, labelPrefix, stats=[]}){
  const root=$(containerId);
  const drafts=[...root.querySelectorAll('.slot-species')].map(input=>input.value);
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
    spInput.value=slotObj.species||'';
    spInput.className='slot-species';
    spInput.autocomplete='off';
    spInput.setAttribute('role','combobox');
    spInput.setAttribute('aria-autocomplete','list');
    spInput.setAttribute('aria-expanded','false');
    spInput.setAttribute('aria-label',labelPrefix+(i+1)+'体目のポケモン');
    spInput.placeholder='例：マリルリ / Sフシギバナ';
    const search=document.createElement('div'), results=document.createElement('div');
    search.className='slot-search';
    results.id=containerId+'-candidates-'+i;
    results.className='slot-species-results';
    results.setAttribute('role','listbox');
    results.setAttribute('aria-label','ポケモンの候補');
    results.hidden=true;
    spInput.setAttribute('aria-controls',results.id);
    search.append(results,spInput);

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
    let activeIndex=-1;
    const keepInView=()=>requestAnimationFrame(()=>revealSpeciesSearch(results,spInput));
    const closeResults=()=>{
      results.hidden=true;
      spInput.setAttribute('aria-expanded','false');
      spInput.removeAttribute('aria-activedescendant');
      activeIndex=-1;
    };
    const selectSpecies=sid=>{
      spInput.value=sid;
      closeResults();
      refresh();
    };
    const showResults=()=>{
      const values=speciesCandidates(spInput.value);
      results.replaceChildren(...values.map(({sid,label},index)=>{
        const button=document.createElement('button');
        button.type='button';
        button.id=results.id+'-'+index;
        button.tabIndex=-1;
        button.setAttribute('role','option');
        button.setAttribute('aria-selected','false');
        button.textContent=label+' · '+sid;
        button.addEventListener('pointerdown',event=>event.preventDefault());
        button.addEventListener('click',()=>selectSpecies(sid));
        return button;
      }));
      closeResults();
      if(values.length){
        results.hidden=false;
        spInput.setAttribute('aria-expanded','true');
        keepInView();
      }
    };
    spInput.addEventListener('focus',()=>{activeSpeciesSearch=keepInView;showResults();});
    spInput.addEventListener('blur',()=>{activeSpeciesSearch=null;closeResults();refresh();});
    spInput.addEventListener('change',refresh);
    spInput.addEventListener('compositionend',showResults);
    spInput.addEventListener('input',event=>{
      if(event.isComposing) return;
      if(!spInput.value.trim()||isLegalSpecies(spInput.value,catalog[spInput.value])) refresh();
      showResults();
    });
    spInput.addEventListener('keydown',event=>{
      if(event.isComposing||event.keyCode===229||results.hidden) return;
      const choices=[...results.children];
      if(event.key==='Escape'){event.preventDefault();closeResults();return;}
      if(event.key==='Enter'&&choices.length){event.preventDefault();choices[Math.max(0,activeIndex)].click();return;}
      if(event.key!=='ArrowUp'&&event.key!=='ArrowDown') return;
      event.preventDefault();
      activeIndex=(activeIndex+(event.key==='ArrowDown'?1:choices.length-1)+choices.length)%choices.length;
      choices.forEach((choice,index)=>choice.setAttribute('aria-selected',String(index===activeIndex)));
      spInput.setAttribute('aria-activedescendant',choices[activeIndex].id);
      choices[activeIndex].scrollIntoView({block:'nearest'});
    });
    clearBtn.addEventListener('click',()=>selectSpecies(''));
    const statGrid=document.createElement('div');
    statGrid.className='slot-stats';
    for(const stat of stats){
      const label=document.createElement('label'), input=document.createElement('input');
      const text={cp:'CP',atk:'攻撃',def:'防御',hp:'HP'}[stat];
      label.textContent=text;
      input.type='number';
      input.inputMode='numeric';
      input.step='1';
      input.min=stat==='cp'?'10':'0';
      input.max=stat==='cp'?'1500':'15';
      input.dataset.stat=stat;
      input.setAttribute('aria-label',title.textContent+' '+(stat==='cp'?text:'個体値 '+text));
      input.addEventListener('input',()=>{
        if(input.validity.badInput) slotObj[stat]=NaN;
        else if(input.value==='') delete slotObj[stat];
        else slotObj[stat]=input.valueAsNumber;
        if(stat==='cp') delete slotObj.level_override;
        updateSetupControls();
      });
      label.append(input);
      statGrid.append(label);
    }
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

    card.append(head,search,resolved);
    if(stats.length) card.append(statGrid);
    card.append(moveGrid);
    syncSlotCard(card,slotObj,allowEmpty);
    if(drafts[i]!=null) spInput.value=drafts[i];
    return card;
  }));
}
function applyRowsToEditor(containerId, slots, rows, allowEmpty){
  const cards=[...$(containerId).querySelectorAll('.builder-slot')];
  for(let i=0;i<slots.length;i++){
    const src=rows[i]||{};
    const raw=String(src.species||'').trim().toLowerCase();
    const sid=raw.endsWith('_shadow-shadow')?raw.slice(0,-7):raw;
    clearCopiedStats(slots[i]);
    for(const key of rosterStats) if(src[key]!=null) slots[i][key]=src[key];
    if(src.observed_cp!=null) slots[i].cp=src.observed_cp;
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
    if(!s.fast || !s.charged1 || !validSecond(catalog[s.species],s)){
      return {ok:false, reason:(i+1)+'体目の技構成を確認してください'};
    }
    if(s.cp!=null&&(!Number.isInteger(s.cp)||s.cp<10||s.cp>1500)){
      return {ok:false,reason:(i+1)+'体目のCPは10〜1500の整数で入力してください'};
    }
    const iv=[s.atk,s.def,s.hp];
    if(iv.some(v=>v!=null)&&iv.some(v=>!Number.isInteger(v)||v<0||v>15)){
      return {ok:false,reason:(i+1)+'体目の個体値は0〜15の整数で3つ入力してください'};
    }
    const row={species:s.species, fast:s.fast, charged1:s.charged1, charged2:s.charged2};
    for(const key of rosterStats) if(s[key]!=null) row[key]=s[key];
    filled.push(row);
  }
  if(requireAll && filled.length!==slots.length) return {ok:false, reason:slots.length+'体すべて指定してください'};
  return {ok:true, members:filled};
}
function quickSavedEntry(id){
  const revision=savedPartyRevisions.get(id);
  return id&&Number.isSafeInteger(revision)&&revision>0 ? {id,revision}:null;
}
function quickSavedDraw(){
  const seed=$('quick-draw-seed').valueAsNumber;
  const candidates=[...$('quick-draw-parties').querySelectorAll(':checked')].map(node=>quickSavedEntry(node.value));
  return Number.isInteger(seed)&&seed>=0&&seed<=4294967295&&candidates.length&&candidates.every(Boolean)
    ? {candidates,seed}:null;
}
function quickSourceNote(){
  const mode=$('quick-opponent').value, note=$('quick-source-note');
  note.hidden=!loaded||$('practice-format').value!=='quick'||mode==='mirror';
  $('quick-source-method').textContent=mode==='saved' ? t('出典：指定した保存編成','Source: a saved team you select')
    : mode==='saved-random' ? t('出典：選んだ保存編成を均等抽選','Source: an equal-weight draw from selected saved teams')
    : t('出典：この画面で入力する練習編成','Source: a practice team entered here');
}
function updateSetupControls(){
  const quick=$('practice-format').value==='quick';
  const quickMode=$('quick-opponent').value;
  $('six-setup').hidden=quick;
  $('three-setup').hidden=!quick;
  $('quick-cpu-slots').hidden=quickMode!=='custom';
  $('quick-saved-wrap').hidden=quickMode!=='saved';
  $('quick-draw').hidden=quickMode!=='saved-random';
  $('quick-draw').disabled=busy;
  $('quick-saved').disabled=busy;
  quickSourceNote();
  $('quick-start').disabled=busy||!validateCustomRoster(quickOwnSlots,{requireAll:true}).ok||
    (quickMode==='custom'&&!validateCustomRoster(quickCpuSlots,{requireAll:true}).ok)||
    (quickMode==='saved'&&!quickSavedEntry($('quick-saved').value))||(quickMode==='saved-random'&&!quickSavedDraw());
  const generatedShield=$('generated-shield-start');
  if(generatedShield) generatedShield.disabled=$('quick-start').disabled;
  const selectedSwitch=$('b05-selected-start');
  if(selectedSwitch){
    selectedSwitch.hidden=!selectedSwitchOpening||!quick||quickMode!=='custom';
    selectedSwitch.disabled=busy||!currentSelectedSwitchRosters();
    $('b05-selected-panel').hidden=selectedSwitch.hidden;
    $('b05-selected-stage').disabled=selectedSwitch.disabled;
    const compare=$('b06-selected-compare');
    if(compare){
      compare.disabled=selectedSwitch.disabled;
      if(!currentSelectedSwitchRosters())$('b06-selected-result').replaceChildren();
    }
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
  $('start').disabled=busy||!ready||(seriesRecoveryHeld&&$('series-format').value==='bo3');
  $('series-format').disabled=busy;
  const statError=$('manual-roster-error');
  const ownCheck=ownSrc==='custom'&&validateCustomRoster(ownSlots,{requireAll:true});
  const saveRoster=validateCustomRoster(cpuSlots,{requireAll:true});
  const activeRows=[ownCheck, mode==='manual'&&oppSrc==='custom'&&saveRoster];
  const warning=activeRows.find(check=>check?.reason?.match(/CP|個体値/));
  statError.hidden=!warning;
  statError.textContent=warning?.reason||'';
  $('opponent-save-name').disabled=busy;
  $('save-opponent').disabled=busy||reconnectOpponentSave||!practicePartyOwner||!saveRoster.ok||!$('opponent-save-name').value.trim();
  $('copy-own-saved').disabled=busy||!$('own').value;
  $('copy-cpu-saved').disabled=busy||(!$('opponent').value && !$('own').value);

  for(const sel of document.querySelectorAll('.builder-list select')){
    const card=sel.closest('.builder-slot');
    const hasSp=Boolean(card && resolveSpecies(card.querySelector('.slot-species').value));
    sel.disabled=busy||!hasSp||(sel.classList.contains('slot-c2')&&sel.options.length===1&&sel.value==='');
  }
  for(const inp of document.querySelectorAll('.slot-species, .slot-clear')) inp.disabled=busy;
  for(const input of document.querySelectorAll('.slot-stats input')){
    const species=input.closest('.builder-slot').querySelector('.slot-species');
    input.disabled=busy||!resolveSpecies(species.value);
  }
}

function list(id, values){
  $(id).replaceChildren(...values.map(value=>{
    const row=document.createElement('li');
    row.textContent=value;
    return row;
  }));
}
async function api(path, payload={}, credential=key, signal=(current?.best_of_three||payload?.best_of_three)?seriesPage.signal:undefined){
  const headers={'Content-Type':'application/json'};
  if(credential) headers.Authorization='Bearer '+credential;
  const response=await fetch('/app-api/'+path,{method:'POST',headers,credentials:'same-origin',
    body:JSON.stringify(payload),signal});
  const data=await response.json().catch(()=>null);
  if(signal?.aborted)throw new DOMException('Page left','AbortError');
  if(!response.ok || !data){
    const error=Error(response.status===422&&data?.error==='Quick battle roster is unsupported'
      ?unsupportedBattleMessage():data?.error || (response.status===401 ? '接続キーを入力してください。' : '通信に失敗しました。'));
    error.status=response.status;
    throw error;
  }
  // A damaged response must not crash the existing animation or manufacture an opening.
  if(data.mode==='quick_three'&&data.observation){
    const events=data.observation.recent_events,tail=data.count_window?.tail;
    const ok=publicEvents(events)&&(tail===undefined||
      (Number.isSafeInteger(tail)&&tail>=0&&events.length===Math.min(tail,24)&&events.every((e,i)=>e.seq===tail-events.length+i+1)));
    if(!ok){
      data.observation.eventsMissing=true;
      data.observation.recent_events=[];
    }
    if(!ok||!practiceMoveVersion||data.count_window?.version!==practiceMoveVersion) delete data.count_window;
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
let fastSyncBoundary=null;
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
  const node=$('fighter-'+side), body=node.querySelector('.fighter-body');
  if(kind==='hit'&&node.dataset.motionKind==='fast'&&node.dataset.cueVisible==='true')return;
  cancelFighterEffect(side);
  node.dataset.motionKind=kind;
  node.dataset.motionRevision=String(rev);
  node.querySelector('.fighter-cue').textContent={enter:'↻',charge:'◆',fast:side==='own'?'↗':'↙',hit:'!'}[kind];
  node.dataset.cueVisible='true';
  const own=side==='own', reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const at=(factor)=>'translate('+(own?factor:-factor)+'px,'+(own?-factor/2:factor/2)+'px)';
  let frames;
  if(kind==='enter') frames=[{opacity:0,transform:'scale(.6)'},{opacity:1,transform:'scale(1.03)',offset:.65},{opacity:1,transform:'none'}];
  else if(kind==='hit') frames=[{transform:'none'},{transform:at(-8),opacity:.66,offset:.3},{transform:'none',opacity:1}];
  else if(kind==='fast') frames=[{transform:'none'},{transform:at(-6),offset:.24},{transform:at(19),offset:.75},{transform:'none'}];
  else frames=[{transform:'none'},{transform:at(kind==='charge'?22:12),offset:.42},{transform:'none'}];
  const duration=kind==='fast'?FAST_WINDUP_MS:kind==='hit'?190:265;
  const animation=!reduced&&typeof body.animate==='function'
    ?body.animate(frames,{duration,easing:'ease-out'}):null;
  const timer=setTimeout(()=>{node.dataset.cueVisible='false';fighterEffects.delete(side);},duration);
  fighterEffects.set(side,{animation,timer});
}
/*BATTLE_SOUND_ADAPTER*/
/*FAST_HIT_VISUAL_ADAPTER*/
let battleAudio=null, pendingResume=null;
const battleSfx=createBattleSound(), shapeVolume=()=>(Number($('sfx-volume').value)||0)/100;
const impacts=new Map(), pendingSounds=new Map();
const audioEnabled=()=>shapeVolume()>0&&['battle-sound','enemy-sound','scene-sound'].some(id=>$(id).checked);
const soundEnabled=who=>$(who==='self'?'battle-sound':who==='opponent'?'enemy-sound':'scene-sound').checked;
function playBattleCue(kind,actor,key,options={}){
 if(document.hidden||pausedAt!==null||stale||!soundEnabled(actor))return;
 battleSfx.play(battleAudio,kind,{...options,actor,key,volume:shapeVolume()});
}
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
    playBattleCue('fast',who,hit.key,{turns:hit.turns,move:hit.move});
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
function playAttack(who,turns,move,key){
 if(!soundEnabled(who)||!audioEnabled()||document.hidden||pausedAt!==null)return;
 if(battleAudio?.state==='running'){playBattleCue('fast',who,key,{turns,move});return;}
 if(pendingResume?.context===battleAudio&&battleAudio)
   pendingSounds.set(who,{turns,move,key,at:performance.now(),battle:current?.battle_id});
 showAudioState();
}
function clearImpact(id){
  const effect=impacts.get(id);
  if(effect){clearTimeout(effect.timer);effect.animation?.cancel();impacts.delete(id);}
  const spark=$(id);
  spark.dataset.visible='false';
  delete spark.dataset.fastTrail;delete spark.dataset.fastStyle;
  spark.style.color='';
}
// Synthetic display intervals. Neither the battle clock nor input waits on these.
const FAST_WINDUP_MS=135, fastCues=new Map();
function queueFastCue(actor,show,frame){
  let lane=fastCues.get(actor);
  if(!lane){
    lane={queue:[],timer:null};
    fastCues.set(actor,lane);
  }
  lane.queue.push({show,frame});
  function next(){
    const cue=lane.queue.shift();
    if(!cue){
      fastCues.delete(actor);
      if(!fastCues.size&&lastVisual?.finishing)resetVisual();
      return;
    }
    lane.timer=setTimeout(next,cue.show());
    if(cue.frame)settleFastCount();
  }
  if(lane.timer===null)next();
}
function clearFastImpact(){
  for(const lane of fastCues.values())clearTimeout(lane.timer);
  fastCues.clear();
  settleFastCount();
  if(lastVisual?.finishing){
    lastVisual.finishing=false;
    $('battle').hidden=true;
    $('battle').inert=false;
  }
  for(const side of ['own','enemy']){
    if(['fast','hit'].includes($('fighter-'+side).dataset.motionKind))cancelFighterEffect(side);
  }
  clearImpact('hit-spark');clearImpact('hit-own');
  clearBattleHitLabels();pendingSounds.clear();
}
function fastTurns(move){
  const turns=moves[move]?.cooldown/500;
  return Number.isInteger(turns)&&turns>=1&&turns<=5?turns:null;
}
function launchFast(actor,revision,key,turns,move){
  queueFastCue(actor,()=>{
    pendingSounds.delete(actor);
    showFighterEffect(actor==='self'?'own':'enemy','fast',revision);
    playBattleCue('windup',actor,key,{turns,move});
    return FAST_WINDUP_MS;
  });
}
function drawAttackImpact(event,revision){
  if(event.kind!=='fast')return;
  const id=event.actor==='self'?'hit-spark':'hit-own',spark=$(id);
  clearImpact(id);
  const turns=fastTurns(event.move_id);
  spark.dataset.visible='true';spark.dataset.revision=String(revision);
  spark.dataset.seq=String(event.seq);
  spark.dataset.outcome='hit';spark.dataset.turns=turns??'';
  const visual=selectFastHitVisual({kind:event.kind,actor:event.actor,moveId:event.move_id,turns,
    reducedMotion:matchMedia('(prefers-reduced-motion: reduce)').matches});
  spark.textContent=visual.symbol;
  spark.style.color=visual.color??'';
  if(visual.trail){
    spark.dataset.fastTrail=visual.trail;spark.dataset.fastStyle=visual.style;
  }else{
    delete spark.dataset.fastTrail;delete spark.dataset.fastStyle;
  }
  const duration=visual.durationMs;
  const animation=visual.frames.length&&spark.animate
    ?spark.animate(visual.frames,{duration,easing:'ease-out'}):null;
  impacts.set(id,{animation,timer:setTimeout(()=>clearImpact(id),duration)});
  if(turns!==null)playAttack(event.actor,turns,event.move_id,current.battle_id+':'+openingAudioCycle+':fast:'+event.seq);
  return duration;
}
// This is a display interval only. It neither delays the engine nor lets a
// swipe preview masquerade as an accepted action.
const CHARGED_CAPTION_MS=1700, CHARGED_BEFORE_SHIELD_MS=850;
function centerAttackText(entries,charged){
 return entries.map(e=>t(e.actor==='self'?'自分：':'相手：',e.actor==='self'?'You: ':'Opponent: ')+move(e.move_id)+
   (charged&&e.shielded===true
     ?t(e.actor==='self'?'（シールドで防がれた）':'（シールドで防いだ）',e.actor==='self'?' (blocked by shield)':' (you used a shield)')
     :'')).join(charged?'\n':' / ');
}
function drawCenter(){
  clearTimeout(centerTimer);centerTimer=null;
  const el=$('battle-center'),now=performance.now();
  let cue='',value='',until=0;
  if(current?.status==='battle'&&!stale&&!document.hidden){
    const left=nextTickAt-(pausedAt??now);
    if(openingPending&&nextTickAt>0&&left>0){cue='countdown';value=String(Math.ceil(left/1000));}
    else if(pausedAt===null&&!swipeSession){
      // An incoming attack may intentionally have no publicly known move ID.
      // Follow the currently offered shield prompt, not a queued input.
      const choosingShield=localPrompt(current.observation)==='shield';
      const justSettled=choosingShield&&centerMove?.charged&&centerMove.revision===current.revision&&centerMove.until>now;
      if(justSettled){
        cue='charged';until=centerMove.until;value=centerAttackText(centerMove.entries,true);
      }else if(choosingShield){
        cue='incoming';value=t('相手がスペシャル技！','Incoming charged attack!');
      }else if(centerGoUntil>now){cue='go';value='GO';until=centerGoUntil;}
      else if(centerMove?.until>now){
        if(centerMove.charged||document.querySelector('[data-show="lastmove"]').checked){
          cue=centerMove.charged?'charged':'move';until=centerMove.until;
          value=centerAttackText(centerMove.entries,centerMove.charged);
        }
      }
    }
  }
  if(cue==='countdown')playBattleCue('countdown',null,current.battle_id+':'+openingAudioCycle+':countdown:'+value);
  if(cue==='go')playBattleCue('go',null,current.battle_id+':'+openingAudioCycle+':go');
  if(el.textContent!==value)el.textContent=value;
  el.dataset.cue=cue;el.hidden=!value;
  if(until>now)centerTimer=setTimeout(drawCenter,Math.ceil(until-now));
}
function showCenterMoves(fresh,{recovered=false}={}){
  if(recovered){centerMove=null;drawCenter();return;}
  const now=performance.now(),had=centerChargeSeq??0;
  const confirmed=fresh.filter(e=>e.move_id&&['self','opponent'].includes(e.actor)&&
    ['charged','charge'].includes(e.kind)&&e.seq>had);
  if(confirmed.length){
    const entries=['self','opponent'].map(who=>confirmed.reduce((found,e)=>
      e.actor===who&&(!found||e.seq>found.seq)?e:found,null)).filter(Boolean);
    centerChargeSeq=Math.max(...entries.map(e=>e.seq));
    // A CMP turn can settle our charged move and request our shield in the
    // same response. Keep the just-confirmed name briefly; the shield
    // controls and prompt are already live, with no CPU move ID.
    const hold=localPrompt(current.observation)==='shield'?CHARGED_BEFORE_SHIELD_MS:CHARGED_CAPTION_MS;
    centerMove={entries,charged:true,revision:current.revision,until:now+hold};
  }else if(!(centerMove?.charged&&centerMove.until>now)){
    const fast=['self','opponent'].map(who=>fresh.findLast(e=>e.actor===who&&e.kind==='fast'&&e.move_id)).filter(Boolean);
    if(fast.length)centerMove={entries:fast,charged:false,until:now+410};
  }
  drawCenter();
}
function drawTempo(view){
  for(const [side,who] of [['own','self'],['enemy','opponent']]){
    const node=$('tempo-'+side), pending=(view.fast_timing||[]).find(e=>e.actor===who);
    const latest=[...view.recent_events].reverse().find(e=>e.actor===who&&
      ['fast','charged','charge','charge_announced','switch','forced_switch'].includes(e.kind));
    const charged=false; // Charged moves have a name cue, not a separate visual meter animation.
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
  centerGoUntil=0;centerMove=null;centerChargeSeq=null;drawCenter();
  if(lastVisual===null) return;
  for(const side of ['own','enemy']){
    cancelFighterEffect(side);
    const actor=$('fighter-'+side);
    delete actor.dataset.motionKind;delete actor.dataset.motionRevision;
  }
  lastVisual=null;fastSyncBoundary=null;
}
const isResolvedAttack=event=>['fast','charged','charge'].includes(event.kind);
function latestAttack(view,actor){
  return [...view.recent_events].reverse().find(event=>event.actor===actor&&event.move_id&&(isResolvedAttack(event)||event.kind==='passive'));
}
function renderLatestAttacks(view){
  for(const [id,actor] of [['last-own-move','self'],['last-move','opponent']]){
    const event=latestAttack(view,actor);
    const passive=event?.kind==='passive';
    const title=passive?t('うのミサイル：','Gulp Missile: '):event?.kind==='fast'?t('技1：','Fast: '):t('スペシャル技：','Charged: ');
    const detail=passive?(event.move_id==='GULP_MISSILE_ARROKUDA'?t('サシカマス','Arrokuda'):t('ピカチュウ','Pikachu')):event?move(event.move_id):'';
    $(id).textContent=event?title+detail:'';
  }
}
function unsupportedBattleMessage(){
  return t('この対戦で使われたフォルム変化や特殊技には未対応です。勝敗は付きません。対応している別のポケモン・技で対戦を作り直してください。',
    'This battle used an unsupported form change or special move. No result was recorded. Start a new battle with supported Pokémon and moves.');
}
function packetFastImpacts(fresh,turn,identityChanged){
  const unique=new Map(),conflicts=new Set();
  let boundary=-1;
  for(const event of fresh){
    if(!['self','opponent'].includes(event.actor))continue;
    if(['switch','forced_switch'].includes(event.kind))boundary=Math.max(boundary,event.seq);
    if(event.kind!=='fast'||typeof event.move_id!=='string'||!event.move_id.trim()||
       typeof event.species!=='string'||!event.species.trim()||
       !Number.isSafeInteger(event.seq)||event.seq<1||!Number.isSafeInteger(event.turn)||
       event.turn<1||event.turn>turn||turn-event.turn>2||event.shielded===true)continue;
    const known=unique.get(event.seq);
    if(known&&(known.turn!==event.turn||known.actor!==event.actor||known.move_id!==event.move_id||
       known.species!==event.species))conflicts.add(event.seq);
    unique.set(event.seq,event);
  }
  // A faint alone can leave the same combatant displayed: keep its KO hit.
  // A switch changes the bound sprite. If an identity changed with no public
  // switch marker, do not guess when an event should be shown.
  if(identityChanged&&boundary<0)return [];
  return [...unique.values()].filter(e=>e.seq>boundary&&!conflicts.has(e.seq)).sort((a,b)=>b.seq-a.seq);
}
function selectVisibleHitEffects(fresh, currentTurn, active, changed=[]) {
  const switches={self:-1,opponent:-1}, hits=new Map(), conflicts=new Set();
  const side=x=>x==='self'||x==='opponent';
  for(const event of fresh){
    if(!side(event?.actor)||!Number.isSafeInteger(event.seq)||event.seq<1||
      !Number.isSafeInteger(event.turn)||event.turn>currentTurn||event.turn<1)continue;
    if(event.kind==='switch'||event.kind==='forced_switch'){
      switches[event.actor]=Math.max(switches[event.actor],event.seq);
      continue;
    }
    if(event.kind!=='fast'&&event.kind!=='charged'||currentTurn-event.turn>2)continue;
    const effect=event.ui_hit_effect, target=event.actor==='self'?'opponent':'self';
    const valid=event.shielded===false&&typeof active[target]==='string'&&effect?.target_species===active[target]&&
      (effect.kind==='super'||effect.kind==='resisted');
    const key=[event.actor,event.kind,event.move_id,event.turn,valid?effect.kind:null,valid?effect.target_species:null];
    if(hits.has(event.seq)&&hits.get(event.seq).proof!==JSON.stringify(key))conflicts.add(event.seq);
    hits.set(event.seq,{target, valid, kind:effect?.kind, seq:event.seq, proof:JSON.stringify(key)});
  }
  const result=Object.create(null);
  for(const {target,valid,kind,seq} of hits.values()){
    if(!valid||conflicts.has(seq)||seq<=switches[target]||changed.includes(target)&&switches[target]<0)continue;
    if(!result[target]||seq>result[target].seq)result[target]={kind,seq};
  }
  return result;
}
const battleHitLabelTimers={self:null,opponent:null};
function clearBattleHitLabel(side){
  clearTimeout(battleHitLabelTimers[side]);battleHitLabelTimers[side]=null;
  const el=$(side==='self'?'own-hit-label':'enemy-hit-label');
  el.hidden=true;el.textContent='';
}
function clearBattleHitLabels(){clearBattleHitLabel('self');clearBattleHitLabel('opponent');}
function drawBattleHitLabels(fresh,turn,active,changed=[],duration=1250){
  changed.forEach(clearBattleHitLabel);
  const labels=selectVisibleHitEffects(fresh,turn,active,changed);
  for(const [side,label] of Object.entries(labels)){
    clearTimeout(battleHitLabelTimers[side]);
    const el=$(side==='self'?'own-hit-label':'enemy-hit-label');
    el.textContent=label.kind==='super'?t('効果ばつぐん！','Super effective!')
      :t('いまひとつ…','Not very effective…');
    el.hidden=false;
    // Short training cue based on visible reference frames, not a GO timer.
    battleHitLabelTimers[side]=setTimeout(()=>clearBattleHitLabel(side),duration);
  }
}
function publicFastStarts(view,previous){
  const starts={...previous};
  for(const row of view.fast_timing||[]){
    if(!['self','opponent'].includes(row?.actor)||!Number.isSafeInteger(row.started_turn)||
       row.started_turn<1||row.started_turn>view.turn||!Number.isInteger(row.turns)||
       row.turns<1||row.turns>5||!Number.isInteger(row.left)||row.left<1||row.left>row.turns||
       view.turn-row.started_turn>=row.turns||row.started_turn<=(starts[row.actor]?.started_turn??0))continue;
    starts[row.actor]=row;
  }
  return starts;
}
function updateFighters(view,active,seen){
  const snapshot={
    battle:current.battle_id,revision:current.revision,turn:view.turn,
    ownKey:active.combatant_id||active.species,
    enemyKey:view.opponent.active_species,ownHp:active.hp,enemyHp:seen?.hp_bucket_5pct,
    maxSeq:view.recent_events.reduce((max,e)=>e.kind!=='charge_announced'&&Number.isSafeInteger(e.seq)?Math.max(max,e.seq):max,-1),
    ownFainted:view.own?.team?.filter(e=>e.hp===0).length, enemyFainted:view.opponent?.revealed?.filter(e=>e.fainted).length,
    announcedSeq:view.recent_events.reduce((max,e)=>e.kind==='charge_announced'&&Number.isSafeInteger(e.seq)&&(max===undefined||e.seq>max)?e.seq:max,undefined)
  };
  const previous=lastVisual;
  if(previous?.battle===snapshot.battle&&
     (snapshot.revision<=previous.revision||snapshot.turn<previous.turn)) return;
  fighterIdentity('own',active.species);
  fighterIdentity('enemy',view.opponent.active_species);
  if(previous?.battle===snapshot.battle)
    snapshot.maxSeq=Math.max(snapshot.maxSeq,previous.maxSeq);
  const changed=previous?.battle===snapshot.battle?[
    ...(snapshot.ownKey!==previous.ownKey?['self']:[]),
    ...(snapshot.enemyKey!==previous.enemyKey?['opponent']:[]),
  ]:[];
  const priorStarts=previous?.battle===snapshot.battle?{...previous.starts}:null;
  if(priorStarts){
    for(const who of changed) delete priorStarts[who];
    for(const e of view.recent_events){
      if(Number.isInteger(e.seq)&&e.seq>previous.maxSeq&&['switch','forced_switch'].includes(e.kind))
        delete priorStarts[e.actor];
    }
  }
  snapshot.starts=publicFastStarts(view,priorStarts);
  lastVisual=snapshot;
  if(document.hidden||pausedAt!==null) return;
  if(!previous||previous.battle!==snapshot.battle){
    clearFastImpact();
    showFighterEffect('own','enter',snapshot.revision);
    showFighterEffect('enemy','enter',snapshot.revision);
    return;
  }
  const fresh=view.recent_events.filter(e=>Number.isInteger(e.seq)&&e.seq>previous.maxSeq&&
    (e.kind!=='charge_announced'||e.seq!==previous.announcedSeq));
  const recovered=fastSyncBoundary?.battle===snapshot.battle&&snapshot.revision<=fastSyncBoundary.revision;
  showCenterMoves(recovered?[]:fresh,{recovered});
  if(recovered){clearFastImpact();return new Set();}
  for(const event of fresh){
   const key=snapshot.battle+':'+openingAudioCycle+':'+event.seq;
   if(!['self','opponent'].includes(event.actor))continue;
   if(['charged','charge'].includes(event.kind)){
    playBattleCue('charged',event.actor,key+':charged');
    if(event.shielded)playBattleCue('shield',event.actor==='self'?'opponent':'self',key+':shield');
   }else if(['switch','forced_switch'].includes(event.kind))playBattleCue('switch',event.actor,key+':switch');
  }
  for(const [prop,who] of [['ownFainted','self'],['enemyFainted','opponent']])
    if(snapshot[prop]>previous[prop])playBattleCue('faint',who,snapshot.battle+':'+openingAudioCycle+':'+who+':faint:'+snapshot[prop]);
  // Faint can arrive in a later response while the same defender is still
  // on screen. Retire pending impacts only when a switch rebinds the sprite.
  if(changed.length||fresh.some(e=>['switch','forced_switch'].includes(e.kind)))clearFastImpact();
  const species={self:active.species,opponent:view.opponent.active_species};
  const fast=packetFastImpacts(fresh,snapshot.turn,changed.length);
  drawBattleHitLabels(fresh.filter(e=>e.kind!=='fast'),snapshot.turn,species,changed);
  const presentedFastSeqs=new Set();
  for(const who of ['self','opponent']){
    const own=who==='self',target=own?'opponent':'self',hp=own?'enemyHp':'ownHp';
    if(changed.includes(who))showFighterEffect(own?'own':'enemy','enter',snapshot.revision);
    const key=snapshot.battle+':'+openingAudioCycle+':windup:'+who+':';
    const start=snapshot.starts[who],prior=priorStarts?.[who];
    const hits=fast.filter(e=>e.actor===who&&e.species===species[who]).slice(0,3).reverse();
    for(const hit of hits){
      const turns=fastTurns(hit.move_id);
      // A 1T action normally resolves in the very step that started it.
      // Its confirmed seq is the only public proof of execution in that case.
      const launched=prior&&hit.turn>=prior.started_turn&&hit.turn<prior.started_turn+prior.turns&&
        (!turns||prior.turns===turns);
      if(!launched)launchFast(who,snapshot.revision,key+'seq:'+hit.seq,turns,hit.move_id);
      queueFastCue(who,()=>{
        const duration=drawAttackImpact(hit,snapshot.revision);
        presentedFastSeqs.add(hit.seq);
        clearBattleHitLabel(target);
        // packetFastImpacts has already excluded hits before a switch.
        drawBattleHitLabels(fresh.filter(e=>e.seq===hit.seq),snapshot.turn,species,[],320);
        if(!changed.includes(target)&&snapshot[hp]<previous[hp])
          showFighterEffect(own?'enemy':'own','hit',snapshot.revision);
        return duration;
      },presentedFastSeqs);
    }
    if(start&&start.started_turn!==prior?.started_turn&&!hits.some(hit=>hit.turn>=start.started_turn)){
      launchFast(who,snapshot.revision,key+'turn:'+start.started_turn,start.turns,own?active.fast_move:null);
    }
  }
  return presentedFastSeqs;
}
function localPrompt(view){
  if(view?.phase==='shield'&&view.legal_actions.includes('shield_no')) return 'shield';
  if(view?.phase==='replace'&&view.legal_actions.some(action=>action.startsWith('switch_'))) return 'replace';
  return '';
}
// Calibrated visual starting point from the 360×800 neutral-type recording,
 // not the game's private hit thresholds. Sizes are in reference-width pixels.
const SWIPE_TARGET_COUNT=24, SWIPE_LEAD_MS=850, SWIPE_ACTIVE_MS=4750;
const swipeNodes=[ [.82,.54],[.83,.72],[.66,.58],[.41,.67],[.28,.75],
  [.35,.63],[.60,.66],[.72,.72],[.85,.64],[.53,.56],[.28,.67],[.17,.78] ];
let swipeSession=null;
// Double Iron Bash shows repeated groups descending diagonally on alternating sides.
const steelSwipeWaves=[
  [.68,.44,-1],[.38,.44,1],[.74,.43,-1],[.31,.44,1],[.64,.44,-1],[.39,.43,1],
];
// Fairy's apparent orbit comes from new, fixed circles appearing in sequence.
// Positions are reference-screen fractions projected into the existing board.
const fairySwipeOrbit=[
 [.494,.596],[.278,.626],[.147,.706],[.172,.808],[.283,.893],
 [.503,.901],[.719,.886],[.839,.803],[.856,.700],[.717,.618],
];
// The capture shows a denser sequence than the app's 24 scoring slots.
// Keep the 24-slot contract and match the local beat with periodic dropped
// beats, so there is no new final pause or early damage submission.
const FAIRY_SWIPE_LIFE_MS=620;
const fairySwipeDiameters=[16,34,52,64,75,79,78,76,66,47,21];
const fairySwipeSlopes=fairySwipeDiameters.map((d,i,rows)=>{
 const back=i>0?d-rows[i-1]:null, next=i<rows.length-1?rows[i+1]-d:null;
 if(back===null||next===null)return back??next;
 return back*next>0?2*back*next/(back+next):0;
});
function fairySwipeRadius(f){
 const sample=f*10, i=Math.min(9,Math.floor(sample)), u=sample-i, u2=u*u, u3=u2*u;
 const [a,b]=[fairySwipeDiameters[i],fairySwipeDiameters[i+1]];
 return ((2*u3-3*u2+1)*a+(u3-2*u2+u)*fairySwipeSlopes[i]+
  (-2*u3+3*u2)*b+(u3-u2)*fairySwipeSlopes[i+1])/2;
}
function fairySwipeBeat(index){return index+Math.floor(index/3)+(index===23?1:0);}
function fairySwipeStart(index){return fairySwipeBeat(index)*132;}
function fairySwipeTarget(index,elapsed,width,height){
 const age=elapsed-fairySwipeStart(index),life=FAIRY_SWIPE_LIFE_MS;
 if(age<0||age>life)return null;
 const f=age/life,[x,y]=fairySwipeOrbit[fairySwipeBeat(index)%fairySwipeOrbit.length];
 return swipeCircle(x,y,fairySwipeRadius(f),f,width,height,0,40);
}
// Observed center paths and size bands, redrawn as plain circles. No video pixels
// or assets. Coordinates are normalized to the field (not the full phone).
const swipeTraits={
 normal:'#cfdae377', steel:'#5998a680',
 fire:['#f08a35c7','rise',16,46], grass:['#62b960cc','lob',31,49],
 electric:['#edc13ccc','fall',29,47], dark:['#656279cf','shortWave',11,50],
 poison:['#ac55c3d6','pods',23,51], bug:['#8cb825db','ripple',36,54],
 rock:['#aea17edb','diagonal',26,36], ice:['#63c1c0d9','rows',23,35],
 water:['#4b9fccdc','stream',33,48], fairy:'#db78b8d9',
 psychic:['#ec7a78df','orbitWide',21,55], ground:['#cb7b40da','hop',22,44],
 fighting:['#d14f65d9','pairs',23,43], ghost:['#7364bcd9','lanes',25,41],
 flying:['#91acd9db','wind',27,44], dragon:['#3c91c9e3','cluster',29,45],
};
function swipeCircle(x,y,radius,phase,width,height,minRadius=24,maxRadius=radius){
 const limit=Math.min(Math.max(maxRadius,minRadius)*width/360,width/2,height/2);
 const rad=Math.min(Math.max(radius,minRadius)*width/360,width/2,height/2);
 return {x:Math.max(limit,Math.min(width-limit,x*width)),y:Math.max(limit,Math.min(height-limit,y*height)),radius:rad,phase};
}
function swipeTarget(index,elapsed,width,height,profile){
 if(index<0||index>=SWIPE_TARGET_COUNT||width<=0||height<=0)return null;
 if(profile==='fairy')return fairySwipeTarget(index,elapsed,width,height);
 if(profile==='steel'){
  const wave=Math.floor(index/4), order=index%4;
  const age=elapsed-wave*715-order*73;
  if(age<0||age>925)return null;
  const f=age/925,[x,y,side]=steelSwipeWaves[wave];
  const travel=order*.067+f*.245;
  return swipeCircle(x+side*travel*.63,y+travel,24+25*f,f,width,height);
 }
 if(profile==='normal'){
  const age=elapsed-index*162;
  if(age<0||age>1150)return null;
  const f=age/1150,a=swipeNodes[index%swipeNodes.length],b=swipeNodes[(index+1)%swipeNodes.length];
  return swipeCircle(a[0]+(b[0]-a[0])*f*.65,a[1]+(b[1]-a[1])*f*.65,24+21*f,f,width,height);
 }
 const trait=swipeTraits[profile];
 if(!Array.isArray(trait)||index<0||index>=SWIPE_TARGET_COUNT||width<=0||height<=0)return null;
 const [,pattern,r0,r1]=trait;
 const grouped=['fall','pods','shortWave','rows','pairs','lanes','cluster'].includes(pattern);
 const groupSize=pattern==='cluster'?6:pattern==='lanes'?3:4;
 const wave=Math.floor(index/groupSize),j=index%groupSize;
 const start=grouped?wave*(groupSize===6?1170:groupSize===3?535:710)+j*(pattern==='cluster'?26:64):index*162;
 const life=pattern==='cluster'?1170:grouped?940:1160;
 const age=elapsed-start;
 if(age<0||age>life)return null;
 const f=age/life;
 const theta=(index*.30+f*.7)*Math.PI*2;
 let x,y;
 switch(pattern){
  case 'rise': x=.49+.17*Math.sin(index*.89+f); y=.82-.29*f; break;
  case 'lob': x=(index%2?.28:.72)+(index%2?-.30:.30)*(f-.5); y=.72-.30*Math.sin(Math.PI*f)+.08*Math.sin(index*1.7); break;
  case 'fall': x=[.24,.51,.76,.46][j]+.075*Math.sin(wave*1.5+j); y=.40+.32*f+.025*j; break;
  case 'shortWave': x=[.28,.72,.56,.40,.70,.27][wave]+(wave%2?-.16:.16)*f+.025*j; y=.50+.22*f+.025*j; break;
  case 'pods': x=.18+.23*j+.08*Math.sin(wave*1.8+j+f*2); y=.72-.23*f+.07*Math.sin(wave+j); break;
  case 'ripple': x=f; y=.46+.10*Math.sin((index/5+f)*Math.PI*2); break;
  case 'diagonal': x=1-f; y=.30+.54*f+.04*Math.sin(index*.6); break;
  case 'rows': x=.20+.20*j+.08*Math.sin(wave*1.5); y=.31+.49*f; break;
  case 'stream': x=1-f; y=.30+.50*f+.08*Math.sin(f*Math.PI*2+Math.floor(index/6)); break;
  case 'orbitWide': x=.50+.43*Math.cos(theta); y=.53+.30*Math.sin(theta); break;
  case 'hop': x=f; y=.63-.13*Math.abs(Math.sin((f*2+index*.25)*Math.PI)); break;
  case 'pairs': x=.50+.20*Math.sin(j*2.4+wave*1.7)+.05*f; y=.60+.16*Math.cos(j*2.4+wave*1.7)-.045*f; break;
  case 'lanes': x=(wave%2?1-f:f)*.72+.14+.15*(j-1); y=(wave%2?.46:.73)+.018*Math.cos(f*Math.PI); break;
  case 'wind': x=1-f; y=.52+.18*Math.sin(f*Math.PI*1.45+index*1.05); break;
  case 'cluster': {
   const a=j*Math.PI/3+wave*.48;
   x=.20+.61*f+.135*Math.cos(a); y=.36+.38*f+.083*Math.sin(a);
   break;
  }
  default: return null;
 }
 const startRadius=Math.max(24,r0);
 return swipeCircle(x,y,startRadius+(r1-startRadius)*f,f,width,height);
}
function swipeSegmentHits(x,y,from,to,radius){
 const dx=to.x-from.x,dy=to.y-from.y,d=dx*dx+dy*dy;
 const t=d?Math.min(1,Math.max(0,((x-from.x)*dx+(y-from.y)*dy)/d)):0;
 return (x-from.x-t*dx)**2+(y-from.y-t*dy)**2<=radius*radius;
}
const SWIPE_TRACE_MS=125;
function sameSwipeGeometry(a,b){
 return ['left','top','width','height'].every(k=>Math.abs(a[k]-b[k])<=.5);
}
function swipeSampleTime(sample,received){
 const stamp=sample.timeStamp;
 return Number.isFinite(stamp)&&stamp>=0&&stamp<=received+1?Math.min(stamp,received):received;
}
// Intersect the finger path with each already drawn interval, not an unpainted
// future position. A frame drop holds the displayed circle at its last position.
function hitDrawnSwipe(svp,before,next,padding){
 const frames=svp.frames;
 const at=(t)=>{
  if(next.time===before.time)return next;
  const f=(t-before.time)/(next.time-before.time);
  return {x:before.x+(next.x-before.x)*f,y:before.y+(next.y-before.y)*f};
 };
 for(let n=0;n<frames.length;n++){
  const frame=frames[n], following=frames[n+1]?.stamp??Infinity;
  const from=Math.max(before.time,frame.stamp),to=Math.min(next.time,following);
  if(from>to||from>=following)continue;
  const a=at(from),b=at(to);
  frame.targets.forEach((target,i)=>{
   if(target&&!svp.hits.has(i)&&swipeSegmentHits(target.x,target.y,a,b,target.radius+padding))svp.hits.add(i);
  });
 }
}
function dismissSwipe(){
 const old=swipeSession;if(!old)return;
 swipeSession=null;cancelAnimationFrame(old.raf);clearTimeout(old.timer);
 $('swipe-targets').replaceChildren();$('swipe-board').hidden=true;
 $('battle').dataset.swiping='false';
}
function matchSwipeGuard(svp){
 return swipeSession===svp&&!document.hidden&&!stale&&current?.battle_id===svp.battle&&
   current.revision===svp.revision&&current.observation?.legal_actions.includes(svp.action);
}
function beginChargeSwipe(action,view){
 if(!$('swipe-opt').checked||fastCountExercise||!/^charge_[0-2]$/.test(action))return false;
 const learned=view.own.team[view.own.active_slot].charged_moves[Number(action.at(-1))];
 const profile=learned?.swipe_profile;
 if(!Object.hasOwn(swipeTraits,profile))return false;
 stopBattleClock();nextTickAt=0;clearFastImpact();
 const board=$('swipe-board'),layer=$('swipe-targets'),label=$('swipe-status');
 const svp={battle:current.battle_id,revision:current.revision,action,profile,moveName:move(learned.move_id),starts:performance.now()+SWIPE_LEAD_MS,
  pointer:null,last:null,frames:[],hits:new Set(),raf:null,timer:null,circles:Array.from({length:SWIPE_TARGET_COUNT},()=>{
   const el=document.createElement('span');el.className='swipe-target';el.hidden=true;return el;
  })};
 swipeSession=svp;drawCenter();board.dataset.profile=profile;board.dataset.hitCount='0';
 const trait=swipeTraits[profile];board.style.setProperty('--swipe-color',Array.isArray(trait)?trait[0]:trait);
 board.hidden=false;board.dataset.inactive='true';$('battle').dataset.swiping='true';
 layer.replaceChildren(...svp.circles);
 function frame(now){
  if(!matchSwipeGuard(svp)){if(swipeSession===svp)dismissSwipe();return;}
  const time=now-svp.starts,rect=board.getBoundingClientRect();
  if(svp.frames.length&&!sameSwipeGeometry(svp.frames.at(-1).rect,rect)){svp.frames.length=0;svp.last=null;}
  const inactive=String(time<0), caption=time<0?svp.moveName:'';
  if(board.dataset.inactive!==inactive)board.dataset.inactive=inactive;
  if(label.textContent!==caption)label.textContent=caption;
  const targets=svp.circles.map((el,index)=>{
   const target=svp.hits.has(index)?null:swipeTarget(index,time,rect.width,rect.height,svp.profile);
   const hidden=!target;
   if(el.hidden!==hidden)el.hidden=hidden;
   if(!target)return null;
   el.style.transform='translate3d('+target.x+'px,'+target.y+'px,0)';
   el.style.width=2*target.radius+'px';
   return target;
  });
  const stamp=performance.now();
  svp.frames.push({stamp,rect,targets});
  while(svp.frames.length>1&&(svp.frames.length>48||svp.frames[1].stamp<stamp-SWIPE_TRACE_MS))svp.frames.shift();
  svp.raf=requestAnimationFrame(frame);
 }
 svp.raf=requestAnimationFrame(frame);
 svp.timer=setTimeout(()=>{
  if(!matchSwipeGuard(svp)){if(swipeSession===svp)dismissSwipe();return;}
  const payload=svp.action+':'+svp.hits.size;dismissSwipe();step(payload,true);
 },SWIPE_LEAD_MS+SWIPE_ACTIVE_MS);
 return true;
}
const swipeBoard=$('swipe-board');
function sampleSwipe(e,directTap=false){
 const svp=swipeSession;
 if(!svp||svp.pointer!==e.pointerId||!matchSwipeGuard(svp))return;
 const now=performance.now(),bounds=swipeBoard.getBoundingClientRect();
 const latest=svp.frames.at(-1);
 if(!latest||!sameSwipeGeometry(latest.rect,bounds)){svp.last=null;return;}
 // Only pointer history expires. The last valid geometry remains visible
 // on the board until the next paint, even during a dropped frame.
 const oldHits=svp.hits.size;
 const samples=(e.getCoalescedEvents?.()||[]).concat(e);
 const padding=e.pointerType==='touch'?8:e.pointerType==='pen'?4:2;
 for(const sample of samples){
  const time=swipeSampleTime(sample,now),elapsed=time-svp.starts;
  if(elapsed<0||elapsed>SWIPE_ACTIVE_MS||now-time>SWIPE_TRACE_MS||(svp.last&&time<svp.last.time))continue;
  const next={x:sample.clientX-bounds.left,y:sample.clientY-bounds.top,time};
  const before=!directTap&&svp.last&&time-svp.last.time<=SWIPE_TRACE_MS?svp.last:next;
  hitDrawnSwipe(svp,before,next,padding);
  svp.last=next;
 }
 swipeBoard.dataset.hitCount=String(svp.hits.size);
 if(svp.hits.size>oldHits)playBattleCue('swipe',null,svp.battle+':swipe:'+svp.revision+':'+svp.hits.size);
}
swipeBoard.addEventListener('pointerdown',e=>{
 const svp=swipeSession;
 if(!svp||svp.pointer!==null||(e.pointerType!=='touch'&&e.button!==0))return;
 svp.pointer=e.pointerId;svp.last=null;
 sampleSwipe(e,true);
 try{swipeBoard.setPointerCapture(e.pointerId);}catch{} // A capture failure must not discard the tap.
});
swipeBoard.addEventListener('pointermove',event=>sampleSwipe(event));
for(const event of ['pointerup','pointercancel','lostpointercapture']){
 swipeBoard.addEventListener(event,e=>{
  if(swipeSession?.pointer===e.pointerId){
   if(event==='pointerup')sampleSwipe(e);
   swipeSession.pointer=null;swipeSession.last=null;
  }
 });
}
let queuedInputSeq=0;
function canQueueDuringTurn(view,action){
  if(view?.phase!=='turn') return false;
  if(view.legal_actions.includes(action)||action==='fast') return true;
  if(!view.legal_actions.includes('wait')) return false;
  const own=view.own, active=own?.team?.[own.active_slot];
  if(!active) return false;
  if(/^charge_[0-2]$/.test(action)){
    const move=active.charged_moves?.[Number(action.at(-1))];
    return Boolean(move&&Number.isSafeInteger(move.energy_cost)&&move.energy_cost>0&&active.energy_points>=move.energy_cost);
  }
  if(/^switch_[0-2]$/.test(action)){
    const slot=Number(action.at(-1));
    return slot!==own.active_slot&&own.team?.[slot]?.hp>0&&own.switch_timer_ms<=TURN_MS;
  }
  return false;
}
function chooseBattleAction(action){
  const view=current?.observation;
  if(current?.status!=='battle'||stale||document.hidden||pausedAt!==null||swipeSession) return;
  if(localPrompt(view)){
    if(!busy&&view.legal_actions.includes(action)) step(action,true);
    return;
  }
  if(!canQueueDuringTurn(view,action)) return;
  if(action==='fast'&&queuedInput&&queuedInput.action!=='fast'&&queuedInput.active===activeKey(view)) return;
  queuedInput={action,active:activeKey(view),seq:++queuedInputSeq};
  diagnosticGuard(()=>{if(diagEpoch)diag?.acceptInput(diagEpoch,action);});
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
function beginOpening(){
  beginDiagnostics(current,true);
  stopBattleClock({reset:true});
  resetVisual();
  openingPending=true;openingAudioCycle++;fastSyncBoundary=null;
}
function drawPrompt(){
  const area=$('prompt');
  const deadline=promptKind?t('残り ','Time left ')+Math.max(0,Math.ceil((promptUntil-(pausedAt??performance.now()))/1000))+t(' 秒',' s'):'';
  area.textContent=(promptKind==='shield'?t('相手がスペシャル技！ · ','Incoming charged attack! · '):'')+deadline;
  drawCenter();
}
function scheduleBattle(){
  stopBattleClock();
  if(swipeSession)return;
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
  if(!nextTickAt||nextTickAt<now) nextTickAt=now+(openingPending?OPENING_MS:TURN_MS);
  drawPrompt();
  if(openingPending) promptTimer=setInterval(drawPrompt,250);
  battleTimer=setTimeout(()=>{
    if(busy||stale||document.hidden||pausedAt!==null||current?.observation!==view) return;
    if(openingPending)centerGoUntil=performance.now()+370;
    openingPending=false;
    drawPrompt();
    const requested=queuedInput?.active===activeKey(view)?queuedInput.action:null;
    const action=legal.includes(requested)?requested
      : view.phase==='turn'&&$('autotap').checked&&legal.includes('fast')?'fast'
      : legal.includes('wait')?'wait':null;
    // Retain a queued turn action across cooldown/post-charge turns until legal.
    if(action===requested||!canQueueDuringTurn(view,requested)) queuedInput=null;
    if(action&&!beginChargeSwipe(action,view))step(action,true);
  },Math.max(0,nextTickAt-now));
}
document.addEventListener('visibilitychange',()=>{
  captureDiagnosticState('visibility',document.hidden?'hidden':'visible');
  if(document.hidden){dismissSwipe();clearFastImpact();battleSfx.stop();pendingResume=null;centerGoUntil=0;centerMove=null;drawCenter();}
  else unlockBattleAudio({create:false});
  stopBattleClock({reset:pausedAt===null});
  scheduleBattle();
});
function displayOptions(){
  for(const box of document.querySelectorAll('[data-show]'))
    for(const field of document.querySelectorAll('[data-info="'+box.dataset.show+'"]')) field.hidden=!box.checked||(box.dataset.show==='counts'&&!!fastCountExercise);
}
for(const box of document.querySelectorAll('[data-show]')) box.addEventListener('change',()=>{
  if(current?.status==='battle') renderBattle(current.observation);
});
function chargeRounds(energy,cost){
  if(!Number.isFinite(energy)||!Number.isSafeInteger(cost)||cost<=0)return {rounds:0,nextPercent:0};
  const units=Math.min(100,Math.max(0,energy)),rounds=Math.floor(units/cost);
  return {rounds,nextPercent:100*(units-rounds*cost)/cost};
}
function chargeFill(rounds,nextPercent){
  // Each opaque full layer covers all earlier rounds. Only its color and
  // the next partial layer can be visible, even after spending a charge.
  const tint=i=>'hsl('+(174+24*i/(i+1))+' 51% '+(78/(1+.66*i))+'%)';
  const base=rounds?tint(rounds-1):'transparent';
  return nextPercent?'linear-gradient(to top,'+tint(rounds)+' '+nextPercent+'%,'+base+' 0)':base;
}
function chargeReadiness(active,charged){
  const gain=moves[active.fast_move]?.energyGain;
  const cost=charged.energy_cost, energy=active.energy_points;
  const missing=Math.max(0,cost-energy);
  const hits=missing===0?0:Number.isFinite(gain)&&gain>0?Math.ceil(missing/gain):null;
  return {cost,energy,hits};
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
  const entry=recall.matchups.get(view.turn+'/'+view.phase), note=$('hint-matchup');
  note.hidden=!entry||current.mode!=='quick_three'||current.battle_id!==recall.battle||
    current.revision!==entry.revision||view.opponent.active_species!==entry.id||!!fastCountExercise;
  note.textContent=note.hidden?'':matchupText(entry);
  $('hint-icon').textContent=icon;
  $('hint-steps').replaceChildren(...sequence.map(label=>{
    const item=document.createElement('li');item.textContent=label;return item;
  }));
}
// Use the user's actual activation before the asynchronous game request returns.
document.addEventListener('click',event=>{
  if(event.isTrusted&&event.target.closest('button,input,select')&&
     (current?.status==='battle'||event.target.closest('#start,#quick-start,#select-three,#rematch,#repeat-selection,#next-series-game,#demo-reset,#demo-shield')))
    unlockBattleAudio({retry:true});
},true);
const manualFastTap=$('battle-tap');
let manualFastPointerType='';
manualFastTap.addEventListener('pointerdown',event=>{
  if(!event.isPrimary)return;
  manualFastPointerType=event.pointerType;
  if(event.pointerType==='touch'&&!manualFastTap.disabled&&!$('autotap').checked){
    chooseBattleAction('fast');
  }
});
manualFastTap.addEventListener('click',event=>{
  // A compatibility click can arrive on a later turn without device
  // metadata. A real mouse/pen down replaces the last device; a keyboard
  // activation has detail 0 and does not inherit the last touch.
  if(typeof PointerEvent==='function'&&(event.pointerType==='touch'||
     (event.detail>0&&(manualFastPointerType==='touch'||event.sourceCapabilities?.firesTouchEvents))))return;
  if(!$('autotap').checked)chooseBattleAction('fast');
});
for(const id of ['battle-sound','enemy-sound','scene-sound','sfx-volume']) $(id).addEventListener('change',()=>{
  if(!soundEnabled(id==='battle-sound'?'self':'opponent')) pendingSounds.delete(id==='battle-sound'?'self':'opponent');
  battleSfx.stop();unlockBattleAudio();showAudioState();
});
$('sfx-volume').addEventListener('input',()=>{if(!audioEnabled())battleSfx.stop();});
$('wait-once').addEventListener('click',()=>chooseBattleAction('wait'));
$('autotap').addEventListener('change',()=>{if($('autotap').checked) unlockBattleAudio();if(current?.status==='battle') renderBattle(current.observation);});
$('hint-open').addEventListener('click',()=>{
  if(current?.status!=='battle'||stale||pausedAt!==null||document.hidden||swipeSession) return;
  pausedAt=performance.now();battleSfx.stop();
  captureDiagnosticState('pause','hint');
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
  captureDiagnosticState('pause','running');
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
Object.assign(translation,{
  '保存編成を指定':'Choose a saved team','保存編成から均等抽選':'Draw equally from saved teams',
  '保存編成':'Saved team','抽選候補（保存編成）':'Saved teams to draw from','抽選番号':'Draw number',
  '実戦の遭遇率：不明':'Live encounter rate: unknown'
});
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
const fastCountLabels={
  'fast-count-label':['1ターン技を数える練習（任意）','One-turn fast attack counting (optional)'],
  'fast-count-side-label':['どちらの先発の技1を数えるか','Choose which lead’s fast attacks to count'],
  'fast-count-off':['練習なし（通常対戦）','Off (standard battle)'],
  'fast-count-self':['自分の先発','Your lead'],
  'fast-count-opponent':['相手の先発','Opponent lead'],
  'fast-count-rules':['指定した先発の1ターン技の命中を数えます。最初のゲージ技・交代・ひんしなどまで。回答は対戦終了後です。',
    'Count confirmed one-turn fast hits by the chosen lead until the first charged attack, switch, knockout, or other boundary. Answer after the battle.'],
  'fast-count-solo':['光と音だけの基礎練習を開く（別タブ）','Open the light and sound drill (new tab)'],
  'fast-count-title':['1ターン技のカウント結果','One-turn fast attack counting result'],
  'fast-count-guess-label':['命中は何回？','How many hits?'],
  'fast-count-submit':['採点する','Check answer'],
  'fast-count-skip':['スキップ','Skip'],
};
function applyLanguage(){
  document.documentElement.lang=language;  for(const [id,ja,en] of [
    ['history-title','保存済みの対戦局面','Saved battle positions'],
    ['history-key-label','接続キーで履歴を確認','Access key for history'],
    ['saved-practice-note','以前にこのアプリで練習して保存した局面です。今回の選出比較とは別です。選ぶだけでは始まらず、再現を押した時に版と局面を確認します。',
      'These positions were saved in this app, separately from this party comparison. Selecting one does not start a battle. Replay verifies the version and position.'],
    ['history-load','自分の記録を表示','Show my records'],
    ['history-select-label','保存済み記録を選ぶ','Choose saved record'],
    ['history-replay','局面を再現する','Replay this position'],
    ['save-practice-position','この局面を保存','Save this position'],
  ]) $(id).textContent=t(ja,en);
  const bankedTrial=$('banked-charge-start');
  if(bankedTrial) bankedTrial.textContent=t('ゲージ温存を練習','Practice banking a charged move');
  if($('switch-catch-start')) $('switch-catch-start').textContent=t('交代受けを練習','Practice catching a charged move');
  const shieldTrial=$('generated-shield-start');
  if(shieldTrial){
    $('generated-shield-label').textContent=t('盾の判断だけ練習する','Practice shield decisions');
    shieldTrial.textContent=t('指定した編成で盾の局面を作る','Generate a shield choice from these teams');
  }

  for(const [id,ja,en] of [
    ['recall-title','控えのゲージとHPを思い出す','Recall the bench Pokémon’s energy and HP'],
    ['recall-energy-label','残りゲージ（通常技何回分・端数切り捨て）','Remaining energy (whole fast attacks, rounded down)'],
    ['recall-hp-label','交代時のおおよその残りHP','Approximate HP when switching out'],
    ['recall-submit','答え合わせ','Check answer'],['recall-skip','スキップ','Skip'],
  ]) $(id).textContent=t(ja,en);
  for(const [id,labels] of Object.entries(fastCountLabels)) $(id).textContent=t(...labels);
  for(const [node,ja,en] of translatedNodes) node.nodeValue=t(ja,en);
  quickSourceNote();
  $('scenario-review').textContent=t('相手の方針別に比較する','Compare opponent styles');
  $('scenario-consent').textContent=t('対戦後の仮想比較です。実際の相手の編成も計算に使いますが、未公開の控えや技は表示しません。','Post-match simulation. Uses the actual opponent lineup without displaying unrevealed teammates or moves.');
  for(const [id,[attribute,ja,en]] of Object.entries(translatedAttributes)) $(id).setAttribute(attribute,t(ja,en));
  $('scene-sound-label').textContent=t('開始・スワイプ・結果の音','Start, swipe and result sounds');
  $('sfx-volume-label').textContent=t('対戦の音量','Battle volume');
  $('swipe-default-label').textContent=t('ゲージ技のスワイプ練習を初期状態でオン','Enable charged move swipes by default');
  $('swipe-option-label').textContent=t('ゲージ技のスワイプ練習','Charged move swipe practice');
  for(const [lane,ja,en] of [['charge','ゲージ技','Charged attacks'],['shield','シールド','Shields']]){
    document.querySelector('[data-lane="'+lane+'"]').setAttribute('aria-label',t(ja,en));
  }
}
applyLanguage();
const settings=$('practice-settings'),shell=$('practice-shell'),battleSurface=$('battle');
let immersiveFallback=false,fullscreenPending=false;
const isBattleFullscreen=()=>document.fullscreenElement===battleSurface||immersiveFallback;
function refreshFullscreen(){
  const wide=isBattleFullscreen(),aux=$('battle-fullscreen-aux');
  captureDiagnosticState('fullscreen',document.fullscreenElement===battleSurface?'native':immersiveFallback?'expanded':'windowed');
  shell.dataset.immersive=String(wide);
  // Keep warnings, saving and resync available inside fullscreen without
  // rendering the setup/navigation. The End action is in settings.
  if(wide&&$('controls').parentNode!==aux)aux.append($('status'),$('disguise-model'),$('controls'));
  if(!wide&&$('controls').parentNode===aux){
    $('login').before($('status'),$('disguise-model'));
    $('fixed-lesson-result').after($('controls'));
  }
  $('fullscreen-toggle').textContent=wide?t('全画面を解除','Exit full screen'):t('全画面にする','Full screen');
  const notice=$('fullscreen-note');
  notice.textContent=immersiveFallback?t('対戦画面を拡大しました。このブラウザではタブやアドレスバーは非表示にできません。',
    'The battle area is expanded. This browser cannot hide its tabs or address bar.'): '';
  notice.hidden=!immersiveFallback;
}
async function setBattleFullscreen(enable){
  if(fullscreenPending)return;
  fullscreenPending=true;
  try{
    if(!enable){
      immersiveFallback=false;
      if(document.fullscreenElement===battleSurface)try{await document.exitFullscreen();}catch{}
      return;
    }
    if(current?.status!=='battle')return;
    if(typeof battleSurface.requestFullscreen==='function'&&document.fullscreenEnabled){
      try{await battleSurface.requestFullscreen();}catch{}
      if(document.fullscreenElement===battleSurface){
        if(current?.status!=='battle')try{await document.exitFullscreen();}catch{}
        return;
      }
    }
    if(current?.status==='battle')immersiveFallback=true;
  }finally{fullscreenPending=false;refreshFullscreen();}
}
document.addEventListener('fullscreenchange',refreshFullscreen);
$('fullscreen-toggle').addEventListener('click',()=>{
  if(fullscreenPending)return;
  const enable=!isBattleFullscreen();
  // Close the top-layer modal and release its pause before making the native
  // request. Keep requestFullscreen in the original user activation task.
  closeSettings();
  void setBattleFullscreen(enable);
});
$('menu-end-battle').addEventListener('click',()=>{if(!current||busy)return;closeSettings();$('close').click();});
function renderSettingsLocation(inBattle){
  const opener=$('settings-open'),slot=$(inBattle?'settings-in-battle':'settings-home');
  if(opener.parentNode!==slot)slot.append(opener);
  if(inBattle&&settings.parentNode!==battleSurface)battleSurface.append(settings);
  if(!inBattle&&settings.parentNode===battleSurface){
    if(settings.open){settingsPaused=false;settings.close();}
    $('practice-title').parentElement.after(settings);
    if(isBattleFullscreen())void setBattleFullscreen(false);
  }
  opener.textContent=inBattle?'⚙':t('⚙ 設定','⚙ Settings');
  opener.setAttribute('aria-label',t('対戦設定','Battle settings'));
  $('battle-menu').hidden=!inBattle;
  $('menu-end-battle').textContent=t('対戦を終了','End battle');
  $('menu-end-battle').disabled=busy;
  refreshFullscreen();
}
let settingsPaused=false;
$('settings-open').addEventListener('click',()=>{
  if(settings.open||fullscreenPending||$('battle-hint').open||swipeSession) return;
  if(current?.status==='battle'&&pausedAt===null){
    pausedAt=performance.now(); settingsPaused=true;
    captureDiagnosticState('pause','settings');
    stopBattleClock(); clearFastImpact();battleSfx.stop();drawPrompt();
  }
  delete $('diagnostics-preview').dataset.full;
  renderDiagnostics();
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
function opponentHealth(row){
  if(row?.fainted===true) return {value:0,label:t('ひんし','Fainted')};
  const bucket=row?.hp_bucket_5pct;
  if(row?.fainted!==false||!Number.isInteger(bucket)||bucket<0||bucket>20)
    return {value:null,label:t('HP 不明','HP unknown')};
  // A rounded zero can still be alive. Only the painted tick uses a minimum.
  if(bucket===0) return {value:4,label:t('HP 残りわずか','HP very low')};
  return {value:bucket*5,label:t('HP 約','HP ≈')+bucket*5+'%'};
}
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
  $('active-own').textContent=name(active.species)+disguiseText(active.disguise)+gulpText(active.gulp_form);
  $('active-enemy').textContent=name(opponent.active_species)+disguiseText(opponent.active_disguise)+gulpText(opponent.active_gulp_form);
  $('own-hp').value=active.max_hp?100*active.hp/active.max_hp:0;
  const revealed=opponent.revealed??[];
  const seen=revealed.find(row=>row.species===opponent.active_species);
  const health=opponentHealth(seen);
  $('enemy-hp').value=health.value??0;
  $('enemy-hp').setAttribute('aria-valuetext',health.label);
  for(const id of ['own-hp','enemy-hp']){
    const bar=$(id);
    bar.dataset.health=id==='enemy-hp'&&health.value===null?'unknown':
      bar.value<=20?'low':bar.value<=50?'medium':'high';
    bar.style.setProperty('--hp-fill',bar.value+'%');
  }
  $('own-hp-number').textContent='HP '+active.hp+' / '+active.max_hp;
  $('enemy-hp-number').textContent=health.label;
  drawPips('own-remaining',own.team.filter(row=>row.hp>0).length,3,'自分の残りポケモン');
  drawPips('enemy-remaining',3-revealed.filter(row=>row.fainted===true).length,3,'相手の残りポケモン');
  drawPips('own-shields',own.shields,2,'自分の残りシールド');
  drawPips('enemy-shields',opponent.shields,2,'相手の残りシールド');
  const presentedFastSeqs=updateFighters(view,active,seen);
  drawTempo(view);
  $('own-count').textContent=t('直近の通常技：','Recent fast attacks: ')+(view.eventsMissing?t('不明','Unknown'):view.recent_events.filter(e=>e.actor==='self'&&e.kind==='fast'&&e.species===active.species).length+t('回',''));
  $('enemy-count').textContent=t('直近に見えた通常技：','Observed fast attacks: ')+(view.eventsMissing?t('不明','Unknown'):view.recent_events.filter(e=>e.actor==='opponent'&&e.kind==='fast'&&e.species===opponent.active_species).length+t('回',''));
  const fastQueued=queuedInput?.action==='fast'&&queuedInput.active===activeKey(view);
  $('battle-tap').dataset.queued=String(fastQueued);
  $('tap-caption').textContent=$('autotap').checked?t('自動で技1','Auto fast attacks'):fastQueued?t('技1を入力済み','Fast attack queued'):t('タップで技1','Tap to fast attack');
  showAudioState();
  $('fast-mode').textContent=$('autotap').checked?t('技1：自動','Fast attacks: auto'):t('技1：手動','Fast attacks: manual');
  $('battle-tap').disabled=stale||Boolean(kind)||$('autotap').checked;
  $('wait-once').hidden=Boolean(kind);
  $('wait-once').disabled=stale||!view.legal_actions.includes('wait');
  $('wait-once').dataset.queued=String(queuedInput?.action==='wait');
  $('hint-open').disabled=stale;
  if(pausedAt!==null) updateHint(view,active);
  const showHp=document.querySelector('[data-show="hp"]').checked;
  const showEnergy=document.querySelector('[data-show="energy"]').checked;
  const showCounts=!fastCountExercise&&document.querySelector('[data-show="counts"]').checked;
  list('own-team',own.team.map((row,i)=>(i===own.active_slot?t('場：','Active: '):'')+name(row.species)+
    (showHp?' · HP '+row.hp+'/'+row.max_hp:'')+(showEnergy?t(' · ゲージ ',' · Energy ')+row.energy_points:'')+disguiseText(row.disguise)));
  list('enemy-team',revealed.map(row=>(row.species===opponent.active_species?t('場：','Active: '):'')+
    name(row.species)+(showHp||row.fainted===true?' · '+opponentHealth(row).label:'')+disguiseText(row.disguise)));
  renderLatestAttacks(view);
  const labels={shield_yes:t('シールドを使う','Use shield'),shield_no:t('使わない','No shield')};
  for(const [i,charged] of active.charged_moves.entries()){
    const action='charge_'+i, button=actionButtons.get(action);
    if(!button) continue;
    const {energy,cost,hits}=chargeReadiness(active,charged);
    const {rounds,nextPercent}=chargeRounds(energy,cost);
    const full=rounds>0, ready=view.legal_actions.includes(action);
    button.dataset.full=String(full);
    button.style.setProperty('--charge-fill',chargeFill(rounds,nextPercent));
    const stacks=button.querySelector('.move-stacks');
    stacks.hidden=rounds<2;
    stacks.textContent=rounds>=2?'×'+rounds:'';
    const title=move(charged.move_id);
    const state=full?(ready?t('発動可','Ready'):t('充填済み','Charged')):'';
    const remaining=!full&&hits!==null?t('技1あと'+hits+'回',hits+' fast attacks to go'):'';
    button.querySelector('.move-title').textContent=title;
    button.querySelector('.move-state').textContent=state;
    button.querySelector('.move-energy').textContent=energy+' / '+cost;
    button.querySelector('.move-remaining').textContent=remaining;
    const stored=rounds>=2?t(rounds+'発分',rounds+' charges'):'';
    labels[action]=[title,state,stored,showEnergy?t('ゲージ ','Energy ')+energy+' / '+cost:'',showCounts?remaining:''].filter(Boolean).join('、');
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
      : !canQueueDuringTurn(view,action));
    if(action.startsWith('shield_')&&button.textContent!==labels[action]) button.textContent=labels[action]||'';
    button.dataset.queued=String(queuedInput?.action===action);
  }
  for(const lane of document.querySelectorAll('.action-lane')){
    lane.hidden=![...lane.children].some(button=>!button.hidden);
  }
  displayOptions();
  return presentedFastSeqs;
}
function renderFastCount(presentedFastSeqs){
  const ex=fastCountExercise;
  if(ex&&current&&ex.battleId===current.battle_id&&ex.collector&&ex.lastSnapshot!==current){
    ex.lastSnapshot=current;
    (ex.frames??=[]).push({snapshot:current,presentedFastSeqs});
  }
  settleFastCount(false);
  drawFastCount();
}
function settleFastCount(redraw=true){
  const ex=fastCountExercise;
  if(!ex?.frames?.length)return;
  // A displayed hit or cancellation can be the last update. Drain in revision
  // order without waiting for another API render or enqueuing a new snapshot.
  while(ex.frames.length){
    const frame=ex.frames[0];
    if(frame.presentedFastSeqs&&fastCues.get(ex.side)?.queue.some(cue=>cue.frame===frame.presentedFastSeqs))return;
    ex.collector.ingest(frame.snapshot,frame.presentedFastSeqs);
    ex.frames.shift();
  }
  if(redraw&&ex.lastSnapshot===current&&current.status!=='battle')drawFastCount();
}
function drawFastCount(){
  const ex=fastCountExercise;
  const finished=!!ex&&ex.battleId===current?.battle_id&&['terminated','truncated','unavailable'].includes(current.status);
  $('fast-count-result').hidden=!finished;
  if(!finished) return;
  const state=ex.collector?.current().state??'unverified';
  $('fast-count-target').textContent=t(...fastCountLabels['fast-count-'+ex.side])+' · '+name(ex.species)+' / '+move(ex.moveId);
  $('fast-count-form').hidden=state!=='answer';
  let feedback='';
  if(state==='unverified') feedback=t('命中の表示や記録を確認できない区間があるため、採点しません。','Not scored: not all relevant hit cues or events could be verified.');
  if(state==='cancelled') feedback=t('採点をスキップしました。','Scoring skipped.');
  if(state==='graded'){
    const {actual,error,correct}=ex.grade;
    const signed=error>0?'+'+error:String(error);
    feedback=t((correct?'正解！':'')+'実際の命中：'+actual+'回 · 誤差：'+signed+'回',
      (correct?'Correct! ':'')+'Confirmed hits: '+actual+' · Error: '+signed);
  }
  if($('fast-count-feedback').textContent!==feedback) $('fast-count-feedback').textContent=feedback;
}
function resetFastCount(){
  fastCountExercise=null;
  $('fast-count-guess').value='';
  $('fast-count-side').value='';
}
$('fast-count-form').addEventListener('submit',event=>{
  event.preventDefault();
  const input=$('fast-count-guess');
  if(!input.reportValidity()) return;
  const grade=fastCountExercise?.collector?.answer(input.valueAsNumber);
  if(grade?.state==='graded'&&Number.isSafeInteger(grade.actual)) fastCountExercise.grade=grade;
  renderFastCount();
});
$('fast-count-skip').addEventListener('click',()=>{
  fastCountExercise?.collector?.cancel();
  renderFastCount();
});
function renderFixedLesson(){
  $('pattern-cpu').hidden=!isPattern(current);
  const panel=$('fixed-lesson-result');
  panel.hidden=!['fixed_tactical_lesson','generated_shield'].includes(current?.mode);
  if(panel.hidden) return;
  const result=current.exercise_result;
  const hint={
    'banked-charge-v1':t('交代してゲージを温存し、同じポケモンに戻って技を撃ちます。','Switch to save energy, then return to the same Pokémon and use its charged move.'),
    'shield-choice-v1':t('盾を使う場合と温存する場合を、同じ攻撃で比べられます。','Compare using and saving a shield against the same attack.'),
    'switch-catch-v1':t('控えに交代する場合と居座る場合を比べます。違いを見るには盾を温存してください。',
      'Compare switching to a reserve with staying in. Save your shield to see the difference.'),
    'charge-timing-v1':t('相手が前回のゲージ技を使ってからの通常技を数え、今撃つかもう一度通常技を打つか選びます。',
      'Count completed fast moves since the last charged attack, then choose whether to use a charged move or wait one fast move.'),
    'comeback-v1':t('残り1体から、通常技とゲージ技を組み合わせて勝ち筋を探します。','Find a winning line with one Pokémon left.'),
    'hold-lead-v1':t('残り体数の差を生かし、どの控えを終盤に残すか考えます。','Use your team advantage and decide which reserve to keep.'),
    'faint-replacement-v1':t('先発を残すために交代するか、そのまま控えを無傷で出すか選びます。','Switch out to save the lead, or let it faint to bring in a healthy reserve.'),
  };
  let message=isB05(current)
    ?t('仮想局面：相手が交代した直後です。実戦記録ではありません。','Synthetic position just after the opposing switch, not a recorded match.')
    :hint[current.exercise_id];
  if(result?.status==='unverified') message=t('盾とHPの差を確認できませんでした。','Shield and HP changes could not be verified.');
  if(result?.status==='banked_charge_unverified') message=t('交代・ゲージ・命中のつながりを確認できませんでした。','The switch, energy and charged hit could not be verified.');
  if(['banked_charge_verified','banked_charge_spent'].includes(result?.status)){
    const label=result.status==='banked_charge_verified'?t('交代後もゲージを温存できました。','You saved the energy across both switches. '):t('交代せずに先に技を使いました。','You used the move before switching. ');
    message=label+move(result.move_id)+' '+result.energy_before+' → '+result.energy_after+' (−'+result.energy_cost+')';
  }
  if(result?.status==='switch_catch_unverified') message=t('この操作では交代受けを比較できませんでした。','This action did not produce a comparable catch.');
  if(result?.status==='switch_catch_shielded') message=t('盾を使用しました。HP差の比較は盾を温存した場合だけ表示します。','You shielded. Damage comparison is available only without shielding.');
  if(result?.status==='switch_catch_compared'){
    const {actual,lead_hit:lead,caught:reserve}=result;
    const label=actual==='caught'?t('今回は交代先で受け、先発のHPを残しました。','The reserve took the hit and protected the lead’s HP. '):t('今回は先発で受けました。','The lead took the attack. ');
    message=label+t('この固定局面の同じ攻撃「'+move(lead.move_id)+'」：先発はHP −'+lead.hp_lost+'、交代先はHP −'+reserve.hp_lost+'。',
      'This scenario, same attack ('+move(lead.move_id)+'): lead HP −'+lead.hp_lost+', reserve HP −'+reserve.hp_lost+'.');
  }
  if(result?.status==='shield_compared'){
    const {actual,used,saved}=result;
    const label=actual==='used'?t('今回は盾を使用。','You used a shield. '):t('今回は盾を温存。','You saved the shield. ');
    message=label+t('同じ攻撃「'+move(used.move_id)+'」：盾を使うとHP −'+used.hp_lost+'・盾 −'+used.shields_used+
      '、温存するとHP −'+saved.hp_lost+'・盾 −'+saved.shields_used+'。',
      'Same attack ('+move(used.move_id)+'): use shield: HP −'+used.hp_lost+', shields −'+used.shields_used+
      '; save shield: HP −'+saved.hp_lost+', shields −'+saved.shields_used+'.');
  }
  if(isPattern(current))message='相手の'+patternLabels[current.exercise_id]+'まで再現済み。以降は標準CPUとの練習です。';
  if(current.tactical_data){
    const date=current.tactical_data.source_updated_at.slice(0,10);
    message=t('合成局面 · 承認済み対戦データ '+date+'。','Generated position · approved battle data '+date+'. ')+message;
  }
  if(panel.textContent!==message) panel.textContent=message||'';
}
// Reports belong to exactly one terminal state. All recovery paths, including a
// manual refresh after a failed rematch, converge here before displaying results.
let reviewOwner=null;
function syncReviewOwner(){
  const next=!stale&&current?.status==='terminated'?current:null;
  if(reviewOwner===next) return;
  reviewOwner=next;
  $('review-output').replaceChildren();
  $('scenario-output').replaceChildren();
}
function isReviewOwner(owner){
  return !!owner&&!stale&&owner===current&&owner===reviewOwner&&owner.status==='terminated';
}
function render(){
  if(seriesAway)return;
  syncReviewOwner();
  learning?.practiceSnapshot(current);
  if(current?.status==='battle'&&!diagEpoch&&!isB05(current))beginDiagnostics(current);
  else if(diagEpoch&&current&&(isB05(current)||current.status!=='battle'))endDiagnostics();
  if($('practice-settings').open)renderDiagnostics();
  const nextSwipeBattleId=current?.battle_id??null;
  if(nextSwipeBattleId!==swipeBattleId){
    swipeBattleId=nextSwipeBattleId;
    $('swipe-opt').checked=swipeDefault;
  }
  const view=current?.observation;
  recordRecall(current,moves,recall);
  $('recall-wrap').hidden=current?.status!=='terminated'||!recall.question;
  const disguiseNotice=$('disguise-model'),model=current?.disguise_model;
  disguiseNotice.hidden=!['practice-disguise-v1','provisional-v1'].includes(model);
  if(model==='practice-disguise-v1')disguiseNotice.textContent=t(
    '練習ルール：盾でばけのかわを温存できます。発動時は1ダメージ（残りHP1ならひんし）。交代後も固有の防御低下は残ります。',
    'Practice rules: a shield preserves Disguise. Triggering it deals 1 HP (faint at 1 HP). Its Defense penalty persists after switching.');
  if(model==='provisional-v1')disguiseNotice.textContent=t(
    'ばけのかわの計算には仮仕様を使用します。','Disguise uses a provisional rule.');
  $('login').hidden=loaded&&!reconnectOpponentSave;
  $('setup').hidden=!loaded||!!current||reconnectOpponentSave;
  const unconfirmed=(!current||current.best_of_three)&&tabSeriesStart();
  if(unconfirmed&&!busy&&!$('status').textContent.includes(seriesUnconfirmed()))
    message(($('status').textContent+' '+seriesUnconfirmed()).trim());
  if(!$('setup').hidden){
    const resume=$('restore-series');
    resume.disabled=busy;
    if(!busy){
      const saved=readSeries();
      seriesRecoveryHeld=!releaseSeriesEntry(saved);
      $('series-format').querySelector('option[value="bo3"]').disabled=seriesRecoveryHeld;
      if(seriesRecoveryHeld){
        const notice=seriesHoldNotice();
        if(!$('status').textContent.includes(notice))message(($('status').textContent+' '+notice).trim());
      }
      resume.hidden=!saved;
      resume.textContent=unconfirmed?t('前の保存済みBO3を再開','Resume previously saved BO3'):
        t('保存したBO3を再開','Resume saved BO3');
    }
  }
  $('reconnect-opponent-owner').hidden=!reconnectOpponentSave;
  $('reconnect-opponent-owner').disabled=busy;
  $('preview').hidden=current?.status!=='select_three';
  // A terminal response can overtake the last confirmed impact. End the
  // clock and expose results immediately, keeping only the old field inert
  // until its existing cues finish. Never infer a hit from the result.
  const timedOut=current?.status==='truncated'&&current.result?.outcome==='timeout';
  const finishing=(current?.status==='terminated'||timedOut)&&lastVisual?.battle===current.battle_id&&
    fastCues.size>0&&!document.hidden&&pausedAt===null&&!stale;
  if(finishing)lastVisual.finishing=true;
  $('battle').inert=finishing;
  $('battle').hidden=current?.status!=='battle'&&!finishing;
  renderSettingsLocation(current?.status==='battle');
  if(swipeSession&&!matchSwipeGuard(swipeSession))dismissSwipe();
  $('end').hidden=!current||!!view;
  renderFixedLesson();
  $('save-practice-position').hidden=!(current?.mode==='generated_shield'&&$('practice-history').dataset.generatedHistory==='1'||current?.mode==='quick_three'&&$('practice-history').dataset.quickHistory==='1')||current.status!=='battle'||!key||$('practice-history').hidden;
  $('save-practice-position').disabled=busy||stale;
  $('history-load').disabled=busy;
  $('history-replay').disabled=busy||!$('history-select').value;
  renderHistoryFavorite();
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
  $('timer-seconds').disabled=busy;
  $('login-form').querySelector('button').disabled=busy;
  updateSetupControls();
  if(current?.status==='select_three') renderPreview(view);
  else stopSelectionTimer();
  let presentedFastSeqs;
  if(current?.status==='battle') presentedFastSeqs=renderBattle(view);
  else{
    if(current?.status==='terminated'&&lastVisual?.battle===current.battle_id){
      const outcome={self_ko_win:'win',opponent_ko_win:'loss',simultaneous_ko:'draw'}[current.result?.outcome];
      if(outcome)playBattleCue(outcome,null,current.battle_id+':'+openingAudioCycle+':result');
    }
    if(!finishing)resetVisual();
    if(pausedAt!==null){
      pausedAt=null;
      if($('battle-hint').open) $('battle-hint').close();
    }
  }
  scheduleBattle();
  const b05=isB05(current)||isPattern(current);
  const tactical=b05||['generated_shield','saved_tactical_replay'].includes(current?.mode);
  $('restart-battle').hidden=b05;
  $('restart-battle').disabled=busy||stale||tactical;
  $('restart-battle').textContent=t('最初から始める','Restart battle');
  const practiceSaveStatus=$('practice-save-status'), saveRetry=$('practice-save-retry');
  const conflict=current?.mode==='saved_tactical_replay'&&current?.practice_save==='conflict';
  const retryable=current?.mode==='saved_tactical_replay'&&current?.practice_save==='unavailable';
  const unsaved=conflict||retryable;
  practiceSaveStatus.hidden=!unsaved;
  practiceSaveStatus.textContent=conflict?t('同じ保存番号に異なる練習結果があるため、既存記録を守って保存を停止しました。画面を閉じると未保存の結果は残りません。','The result conflicts with an existing record. Saving stopped without changing it. Closing this page will discard the unsaved result.'):retryable?t(
    '練習の結果を保存できませんでした。再戦・終了の前に保存を再試行してください。画面を閉じると未保存の結果は残りません。',
    'The result was not saved. Retry before rematching or ending the battle. Closing this page will discard the unsaved result.'):'';
  saveRetry.hidden=!retryable;
  saveRetry.disabled=busy||!retryable;
  saveRetry.textContent=t('結果の保存を再試行','Retry saving the result');
  const series=current?.best_of_three, seriesStatus=$('series-status');
  seriesStatus.hidden=!series;
  if(series){
    $('series-score').textContent=series.complete
      ? t('BO3終了　','BO3 finished · ')+series.wins+'–'+series.losses+' '+(series.wins===2?t('勝利','Win'):t('敗北','Loss'))
      : t('BO3 第','BO3 G')+series.game+t('試合　',' · ')+series.wins+'–'+series.losses;
    if(!seriesRecoverable)$('series-score').textContent+=t(
      ' · 再読込時に自動復元できません。この画面で続けてください。',' · Cannot restore on reload. Continue on this page.');
    const games=$('series-games');
    games.hidden=!series.games.length;
    list('series-games',series.games.map(game=>{
      const outcome=game.outcome==='self_ko_win'?t('勝利','Win'):t('敗北','Loss');
      return outcome+' · '+game.turns+t('ターン',' turns')+' · '+game.own_species.map(name).join(' / ');
    }));
  }
  const finished=['terminated','truncated'].includes(current?.status);
  $('rematch').hidden=!finished||b05||!!series;
  $('repeat-selection').hidden=!finished||tactical||current?.mode==='quick_three'||!!series;
  $('next-series-game').hidden=!finished||!series||series.complete;
  for(const id of ['rematch','repeat-selection','next-series-game']) $(id).disabled=busy||stale||unsaved;
  $('repeat-selection').textContent=t('同じ相手でもう一度','Rematch with the same three');
  $('next-series-game').textContent=finished&&['self_ko_win','opponent_ko_win'].includes(current.result?.outcome)
    ? t('次の試合へ','Next game') : t('この試合の選出へ','Pick three again for this game');
  if(unsaved)$('close').disabled=true;
  $('rematch').textContent=(current?.mode==='quick_three'||tactical)?t('同じ3体ですぐ再戦','Rematch with the same three')
    : t('選出を変えてもう一度','Pick three again from the same six');
  renderFastCount(presentedFastSeqs);
  $('review-wrap').hidden=current?.status!=='terminated'||tactical;
  const timeoutReview=$('timeout-review-note');
  timeoutReview.hidden=!timedOut||b05;
  timeoutReview.textContent=timedOut?t(
    '時間切れのため勝敗は未判定です。勝ち筋の提案は表示しません。同じ相手で再戦し、最初のゲージ技の使い方を変えて試せます。',
    'No winner was determined before time ran out. No winning line is shown. Rematch and try changing when you use your first charged attack.'):'';

  $('review').disabled=busy||stale;
  $('scenario-review').disabled=busy||stale;
  if(current&&!view){
    const labels={self_ko_win:t('勝利','Win'),opponent_ko_win:t('敗北','Loss'),simultaneous_ko:t('引き分け（同時KO）','Draw (double KO)'),
      timeout:'時間切れ',unsupported:unsupportedBattleMessage(),unavailable:'対戦エンジンに接続できません'};
    $('result').textContent=labels[current.result?.outcome || current.status]||'対戦終了';
    $('result-clock').textContent=current.result
      ? current.result.turns+'ターン · 経過 '+(current.result.elapsed_ms/1000)+'秒':'';
  }
}
const seriesRecoveryKey='pokemoniv.bo3';
function clearBattle({preserveSeries=false}={}){
  if(!preserveSeries&&current?.best_of_three) try{
    if(JSON.parse(sessionStorage.getItem(seriesRecoveryKey))?.id===current.battle_id)sessionStorage.removeItem(seriesRecoveryKey);
  }catch{}
  seriesRecoverable=true;
  endDiagnostics();
  battleSfx.stop();
  preparedPartyId=null;
  dismissSwipe();
  if(isBattleFullscreen())void setBattleFullscreen(false);
  openingPending=false;
  resetFastCount();
  current=null;
  resetRecall();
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
  if(!quiet)message((!current||current.best_of_three)&&tabSeriesStart()?seriesUnconfirmed():'');
  try{await task();}
  catch(error){message(error.message);}
  finally{busy=false;render();}
}
const seriesPendingKey='pokemoniv.bo3.pending', seriesStartKey='pokemoniv.bo3.start';
let seriesPage=new AbortController(), seriesAway=false;
function tabSeriesStart(){
  try{return sessionStorage.getItem(seriesStartKey);}catch{return null;}
}
function finishSeriesStart(token,prior=null){
  if(sessionStorage.getItem(seriesStartKey)!==token)return false;
  if(prior===null)sessionStorage.removeItem(seriesStartKey);
  else sessionStorage.setItem(seriesStartKey,prior);
  return sessionStorage.getItem(seriesStartKey)===prior;
}
const seriesUnconfirmed=()=>t('前のBO3の開始・保存を確認できません。自動復元を停止しました。',
  'Previous BO3 start or save unconfirmed. Automatic recovery stopped.');
const seriesNotStarted=()=>t('BO3の復元情報を保存できません。対戦は開始していません。',
  'Cannot save BO3 recovery data. Battle not started.');
const seriesHoldNotice=()=>t('保存したBO3の復元を保留しています。前の対戦との紐付けを解除できないため、新しいBO3は開始できません。「保存したBO3を再開」を押してください。',
  'Saved BO3 recovery is on hold. Cannot unlink the previous battle to start a new BO3. Select “Resume saved BO3”.');
let partyHandoffHash=null, seriesRecoverable=true, seriesRecoveryHeld=false;
const seriesToken=()=>crypto.getRandomValues(new Uint32Array(4)).join('-');
function readSeries(){
  try{
    const saved=JSON.parse(sessionStorage.getItem(seriesRecoveryKey));
    if(typeof saved?.id==='string'&&/^[-_a-z0-9]{32}$/i.test(saved.id))return saved;
  }catch{}
  return null;
}
function releaseSeriesEntry(saved){
  // Returning to setup retires this entry's claim, never the saved battle.
  const token=history.state?.[seriesRecoveryKey];
  if(!token)return true;
  try{
    const state={...history.state};
    delete state[seriesRecoveryKey];
    history.replaceState(state,'');
    if(!history.state?.[seriesRecoveryKey])return true;
  }catch{}
  if(saved?.token!==token)return true;
  try{
    const copy={...saved};
    delete copy.token;
    const record=JSON.stringify(copy);
    sessionStorage.setItem(seriesRecoveryKey,record);
    return sessionStorage.getItem(seriesRecoveryKey)===record;
  }catch{return false;}
}
async function startSeries(payload,seconds){
  if(seriesRecoveryHeld)throw Error(seriesHoldNotice());
  // Guard this history entry before sending. Reload must never resume the
  // previous score while a new start or its recovery record is unconfirmed.
  const previous={...history.state}, hash=location.hash;
  delete previous[seriesRecoveryKey];
  let token,prior,priorStart;
  try{
    token=seriesToken();
    history.replaceState({...previous,[seriesPendingKey]:token},'');
    if(history.state?.[seriesPendingKey]!==token)throw Error();
    prior=sessionStorage.getItem(seriesRecoveryKey);
    sessionStorage.setItem(seriesRecoveryKey,prior??'{}');
    if(sessionStorage.getItem(seriesRecoveryKey)!==(prior??'{}'))throw Error();
    if(prior===null)sessionStorage.removeItem(seriesRecoveryKey);
    // History entries share this tab's unresolved start, not history.state.
    priorStart=sessionStorage.getItem(seriesStartKey);
    sessionStorage.setItem(seriesStartKey,token);
    if(sessionStorage.getItem(seriesStartKey)!==token)throw Error();
  }catch{
    if(token&&priorStart!==undefined)try{finishSeriesStart(token,priorStart);}catch{}
    try{
      history.replaceState({...previous,[seriesPendingKey]:previous?.[seriesPendingKey]||'not-started'},'');
    }catch{}
    // Best-effort explanation on reload. Safety does not depend on writing it.
    try{
      const fragment=new URLSearchParams(location.hash.slice(1));
      if(!history.state?.[seriesPendingKey]&&!fragment.has('party')&&!fragment.has('revision')){
        const old=JSON.parse(sessionStorage.getItem(seriesRecoveryKey));
        if(old?.id)sessionStorage.setItem(seriesPendingKey,old.id);
      }
    }catch{}
    throw Error(seriesNotStarted());
  }
  let started;
  try{started=await api(route+'start',payload);}
  catch(error){
    if([400,401,403,404,409,422].includes(error.status)){
      try{
        if(finishSeriesStart(token,priorStart)&&history.state?.[seriesPendingKey]===token)
          history.replaceState(previous,'');
      }catch{}
      throw error;
    }
    throw Error(seriesUnconfirmed());
  }
  if(!started?.best_of_three||!/^[-_a-z0-9]{32}$/i.test(started.battle_id))throw Error(seriesUnconfirmed());
  if(tabSeriesStart()!==token)throw Error(seriesUnconfirmed());
  seriesRecoverable=saveSeriesRecovery(started.battle_id,seconds,{token,hash,prior});
  if(seriesRecoverable)message('');
  return started;
}
function saveSeriesRecovery(id,seconds,{token,hash,prior,manual=false}){
  // Rematches retain both the ID and timer. Never overwrite a later record
  // from a redraw, including the redraw immediately before an explicit close.
  try{
    if(sessionStorage.getItem(seriesRecoveryKey)!==prior||sessionStorage.getItem(seriesStartKey)!==(manual?null:token))return false;
    const record=JSON.stringify({...(manual?JSON.parse(prior):{}),id,seconds,token});
    sessionStorage.setItem(seriesRecoveryKey,record);
    if(sessionStorage.getItem(seriesRecoveryKey)!==record)return false;
    try{sessionStorage.removeItem(seriesPendingKey);}catch{}
    if(location.hash!==hash||(!manual&&history.state?.[seriesPendingKey]!==token))return false;
    const fragment=new URLSearchParams(hash.slice(1));
    if((fragment.has('party')||fragment.has('revision'))&&(manual||partyHandoffHash!==hash))return false;
    const state={...history.state,[seriesRecoveryKey]:token};
    delete state[seriesPendingKey];
    let url=location.href;
    if(partyHandoffHash===hash){
      fragment.delete('party');
      fragment.delete('revision');
      const rest=fragment.toString();
      url=location.pathname+location.search+(rest?'#'+rest:'');
    }
    history.replaceState(state,'',url);
    if(history.state?.[seriesPendingKey]||history.state?.[seriesRecoveryKey]!==token)return false;
    partyHandoffHash=null;
    return manual||finishSeriesStart(token);
  }catch{return false;}
}
async function openPartyHandoff(){
  // Remember the attempted link even if stale: the user can manually choose
  // a valid roster. A later, unprocessed link must never be consumed.
  partyHandoffHash=location.hash;
  const fragment=new URLSearchParams(partyHandoffHash.slice(1));
  if(!fragment.has('party') && !fragment.has('revision')) return;
  const id=fragment.get('party')||'', version=fragment.get('revision')||'';
  const revision=Number(version);
  if(!id.trim() || id.length>64 || !/^[1-9][0-9]*$/.test(version) ||
     !Number.isSafeInteger(revision) || fragment.getAll('party').length!==1 ||
     fragment.getAll('revision').length!==1){
    throw Error('パーティの対戦リンクが無効です。パーティ機能から開き直してください');
  }
  if(!savedPartyRevisions.has(id)){
    throw Error('このパーティは現在のアカウントで開けません');
  }
  if(savedPartyRevisions.get(id)!==revision){
    throw Error('保存パーティが更新されました。パーティ機能から開き直してください');
  }
  const party=await readSelectedParty(id);
  if(party.id!==id || livePartyRevision(party)!==revision){
    throw Error('保存パーティが更新されました。パーティ機能から開き直してください');
  }
  supportedSavedRows(party,party.members);
  $('practice-format').value='preview';
  $('own-source').value='saved';
  $('own').value=id;
}
const PARTY_RECENT_KEY='pokemoniv-practice-party-recent-v1';
const PARTY_RECENT_AGE=30*24*60*60*1000, PARTY_RECENT_LIMIT=30;
let preparedPartyId=null;
function recentPartyRows(rows, known, now=Date.now()){
  if(!Array.isArray(rows))return [];
  return rows.filter(row=>row&&known.has(row.id)&&Number.isSafeInteger(row.at)&&
    row.at>now-PARTY_RECENT_AGE&&row.at<=now)
    .sort((a,b)=>b.at-a.at).slice(0,PARTY_RECENT_LIMIT);
}
function recentPartyId(rows, known, now=Date.now()){
  const tally=new Map();
  for(const {id} of recentPartyRows(rows,known,now))tally.set(id,(tally.get(id)||0)+1);
  // Samples are newest first, so equal counts prefer the more recently used roster.
  return [...tally].sort((a,b)=>b[1]-a[1])[0]?.[0]||'';
}
function readPartyUsage(){
  try{return JSON.parse(localStorage.getItem(PARTY_RECENT_KEY)||'[]');}catch{return [];}
}
function recordPartyUsage(){
  if(!preparedPartyId||!savedPartyRevisions.has(preparedPartyId))return;
  try{
    const at=Date.now(),rows=recentPartyRows(readPartyUsage(),savedPartyRevisions,at);
    localStorage.setItem(PARTY_RECENT_KEY,JSON.stringify([{id:preparedPartyId,at},...rows].slice(0,PARTY_RECENT_LIMIT)));
  }catch{} // Disabled storage must not stop a battle.
}
async function chooseRecentParty(){
  const id=recentPartyId(readPartyUsage(),savedPartyRevisions);
  if(!id||$('own').value)return;
  try{
    const party=await readSelectedParty(id);
    if(party.id!==id||livePartyRevision(party)!==savedPartyRevisions.get(id))return;
    if(!Array.isArray(party.members)||party.members.length!==6)return;
    supportedSavedRows(party,party.members);
    if(!$('own').value&&$('own-source').value==='saved')$('own').value=id;
  }catch{} // Deleted, edited or incompatible rosters never become the default.
}
const SELECT_PRACTICE_TRANSFER='pvpoke-select-practice-transfer-v1';
const SELECT_PRACTICE_MAX_AGE=120000;
function selectionPracticeFresh(at,now=Date.now()){
  return Number.isSafeInteger(at)&&at<=now&&now-at<=SELECT_PRACTICE_MAX_AGE;
}
function takeSelectionPracticeTransfer(){
  const fragment=new URLSearchParams(location.hash.slice(1));
  if(!fragment.has('selection-practice'))return null;
  try{
    const raw=sessionStorage.getItem(SELECT_PRACTICE_TRANSFER);
    sessionStorage.removeItem(SELECT_PRACTICE_TRANSFER);
    history.replaceState(history.state,'',location.pathname+location.search);
    const nonce=fragment.get('selection-practice');
    if([...fragment].length!==1||!(/^[0-9a-f-]{36}$/).test(nonce)||!raw||raw.length>4096)return {};
    const packet=JSON.parse(raw);
    return packet?.nonce===nonce&&selectionPracticeFresh(packet.at)?packet:{};
  }catch(_){return {};}
}
function currentSelectedSwitchRosters(){
  if(!selectedSwitchOpening||$('practice-format').value!=='quick'||$('quick-opponent').value!=='custom')return null;
  const own=validateCustomRoster(quickOwnSlots,{requireAll:true}),cpu=validateCustomRoster(quickCpuSlots,{requireAll:true});
  const fields=['species','fast','charged1','charged2',...copiedStats];
  const same=(rows,source)=>rows.length===source.length&&
    rows.every((row,i)=>fields.every(k=>row[k]===source[i][k]));
  if(!own.ok||!cpu.ok||!same(own.members,selectedSwitchOpening.own_members)||
     !same(cpu.members,selectedSwitchOpening.opponent_members))return null;
  return {own_members:own.members,opponent_members:cpu.members,
    ...(selectedSwitchOpening.role_ref?{role_ref:selectedSwitchOpening.role_ref}:{})};
}
let roleOpening=null,patternOpening=null;
const patternLabels={save_shield:'盾温存',charge:'技の変更',catch:'交代',farm:'起点づくり'};
function isPattern(state){return state?.mode==='fixed_tactical_lesson'&&state.tactical_source==='selection_pattern'}
async function roleRequest(operation,payload){
  try{return await api(route+operation,payload);}
  catch(error){
    if(error.status===409){
      throw Error('練習条件を照合できません。ほかの計算中なら少し待ち、期限切れ・再起動・ログイン変更時は元の試合で再比較してください。');
    }
    throw error;
  }
}
async function acceptSelectionPracticeTransfer(packet){
  const reject=()=>{throw Error('選出の編成を確認できません。パーティの振り返りから開き直してください。');};
  const payload=packet?.payload;
  if(!selectionPracticeFresh(packet?.at)||!payload||payload.quick_three!==true||
     Object.keys(payload).sort().join(',')!=='opponent_members,own_members,quick_three'+(payload.role_ref?',role_ref':''))reject();
  const allowed=new Set(['species','fast','charged1','charged2',...copiedStats]);
  function valid(rows){
    if(!Array.isArray(rows)||rows.length!==3)return false;
    for(const row of rows){
      if(!row||typeof row!=='object'||Object.keys(row).some(k=>!allowed.has(k))||
         typeof row.species!=='string'||!Object.hasOwn(catalog,row.species)||!isLegalSpecies(row.species,catalog[row.species]))return false;
      const entry=catalog[row.species];
      if(!entry.fastMoves?.includes(row.fast)||!entry.chargedMoves?.includes(row.charged1)||
         !validSecond(entry,row))return false;
      const iv=[row.atk,row.def,row.hp],level=row.level_override;
      if(iv.some(v=>v!==undefined)&&iv.some(v=>!Number.isInteger(v)||v<0||v>15))return false;
      if(level!==undefined&&(!Number.isInteger(level*2)||typeof level!=='number'||level<1||level>50))return false;
    }
    return validateCustomRoster(rows,{requireAll:true}).ok;
  }
  if(!valid(payload.own_members)||!valid(payload.opponent_members))reject();
  const roles=payload.role_ref?await roleRequest('selection-roles',payload):null;
  if(packet.source!==null){
    const ref=packet.source;
    if(!ref||typeof ref.id!=='string'||!Number.isSafeInteger(ref.revision)||ref.revision<1||savedPartyRevisions.get(ref.id)!==ref.revision)reject();
    const saved=await readSelectedParty(ref.id);
    if(saved.id!==ref.id||livePartyRevision(saved)!==ref.revision)reject();
  }
  if(!selectionPracticeFresh(packet.at))reject();
  // Explicit blind start. Never populate the opposing editor, even on failure.
  if(packet.intent==='blind-party'){
    if(payload.role_ref)reject();
    current=await api(route+'start',payload);
    beginOpening();
    return;
  }
  const pattern=packet.intent&&typeof packet.intent==='object'?packet.intent:null;
  if(pattern){
    if(!$('b05-selected-start')||payload.role_ref||!Object.hasOwn(patternLabels,pattern.kind)||
       Object.keys(pattern).sort().join(',')!=='binding,condition_key,decisions_before,kind,turn'||
       !Number.isSafeInteger(pattern.turn)||pattern.turn<1||pattern.turn>501||
       !Number.isSafeInteger(pattern.decisions_before)||pattern.decisions_before<0||pattern.decisions_before>199||
       ![pattern.binding,pattern.condition_key].every(x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x)))reject();
  }else if(packet.intent!==undefined&&packet.intent!=='switch-opening')reject();
  const exact=rows=>rows.every(row=>copiedStats.every(k=>Object.hasOwn(row,k)));
  const switchRequested=packet.intent==='switch-opening';
  if(switchRequested&&$('b05-selected-start')&&(roles||(exact(payload.own_members)&&exact(payload.opponent_members)))){
    selectedSwitchOpening=payload;
  }
  $('practice-format').value='quick';$('quick-opponent').value='custom';
  applyRowsToEditor('quick-own-slots',quickOwnSlots,payload.own_members,false);
  applyRowsToEditor('quick-cpu-slots',quickCpuSlots,payload.opponent_members,false);
  updateSetupControls();
  if(roles||selectedSwitchOpening||pattern){
    const editor=$('quick-editor'),advanced=document.createElement('details');
    advanced.className='subbox';
    const title=document.createElement('summary');
    title.textContent=t('両チームの編成・技を確認、変更','Review or change both lineups');
    editor.before(advanced);
    advanced.append(title,editor);
    if(selectedSwitchOpening){
      const panel=$('b05-selected-panel');
      $('three-setup').prepend(panel);
      const note=panel.querySelector('p');
      note.textContent=t('相手の交代先を '+name(payload.opponent_members[1].species)+' と仮定。実戦の交代順は再現しません。',
       'Assumed switch to '+name(payload.opponent_members[1].species)+'. This is not a recorded sequence.');
    }else{
      $('three-setup').prepend($('quick-start'));
    }
  }
  if(pattern){
    const text=patternLabels[packet.intent.kind]+'の直後から開始';
    const start=$('quick-start'),cancel=document.createElement('button'),original=start.textContent;
    const hint=document.createElement('p');
    hint.textContent=packet.intent.turn+'ターン目の'+patternLabels[packet.intent.kind]+'まで再現。以降は標準CPUと対戦します。';
    start.before(hint);
    cancel.type='button';cancel.textContent='戦術を解除して通常練習へ';
    const clear=()=>{
      patternOpening=null;start.textContent=original;hint.remove();cancel.remove();
    };
    cancel.onclick=()=>{if(!busy){clear();message('同じ編成で初手から練習します。')}};
    start.textContent=text;start.after(cancel);
    message('仮の相手を設定しました。記録は保存しません。');
    patternOpening={payload,intent:pattern,at:packet.at,clear};
    return;
  }
  if(roles){
    roleOpening=payload;
    const plan=['先発','交代役','フィニッシャー'].map((label,i)=>label+' '+name(roles.plan[i])).join(' ／ ');
    if(selectedSwitchOpening){
      message('比較した3体で交代判断を練習 ｜ '+plan+'。交代の時点を選んで開始してください。');
      $('b05-selected-start').focus();
    }else{
      message((switchRequested?'この環境で交代直後の練習は使えません。':'')+
        '仮定条件で最初から練習 ｜ 通常GL・相手は標準CPU・同じ個体と乱数条件。自分で操作します。編成や技を変えると通常の練習になります。'+plan);
    }
    return;
  }
  if(selectedSwitchOpening){
    message(t('同じ3体ずつで、相手が控え1体目へ交代した直後を練習できます。自動開始や記録の保存はしません。','Practice just after the opponent switches to their first bench member. No automatic start or saving.'));
    $('b05-selected-start').focus();
  }else if(switchRequested){
    message(t('この編成では交代直後の練習を開始できません。通常練習は使えます。','The switch opening is not available for these lineups. Standard practice is still available.'));
  }else message(t('選出の仮の相手を設定しました。通常GLを最初から練習します。','Hypothetical lineups loaded. Practice begins from the start in Great League.'));
}
const SAVED_PRACTICE_ENTRY='saved-practice-positions';
let fromSavedPracticeLink=false, linkedPracticePosition=null;
function practiceLinkStillTargets(ident){
  if(!ident)return true;
  const params=new URLSearchParams(location.hash.slice(1));
  return [...params.keys()].length===2&&params.get(SAVED_PRACTICE_ENTRY)===''&&params.get('position')===ident;
}
function focusSavedPractice(){
  const fragment=new URLSearchParams(location.hash.slice(1));
  if(!fragment.has(SAVED_PRACTICE_ENTRY))return false;
  // The optional opaque ID only preselects an owner-authorized history item.
  // Replay is always an explicit action and verified again by the engine.
  const params=[...fragment.keys()];
  const raw=fragment.get('position');
  const exact=location.hash==='#'+SAVED_PRACTICE_ENTRY||
    (params.length===2&&new Set(params).size===2&&fragment.get(SAVED_PRACTICE_ENTRY)===''&&
     typeof raw==='string'&&/^[A-Za-z0-9][A-Za-z0-9_:.-]{0,79}$/.test(raw));
  if(!exact||raw===null)history.replaceState(history.state,'',location.pathname+location.search);
  if(!exact){
    linkedPracticePosition=null;clearHistoryLinkSelection();
    message(t('保存局面へのリンクが正しくありません。','The saved-position link is invalid.'));
    return true;
  }
  const panel=$('practice-history');
  if(panel.hidden){
    message(t('この環境では保存した対戦局面を開けません。','Saved battle positions are not available in this environment.'));
    return true;
  }
  if(!fromSavedPracticeLink||linkedPracticePosition!==raw)clearHistoryLinkSelection();
  fromSavedPracticeLink=true;linkedPracticePosition=raw;
  $('practice-format').value='quick';
  $('saved-practice-note').hidden=false;
  updateSetupControls();
  panel.open=true;
  requestAnimationFrame(()=>{
    if(loaded&&!current&&panel.open&&$('practice-format').value==='quick')$('history-title').focus();
  });
  return true;
}
function savedPartySelection(){
  return {ownId:$('own').value,opponentId:$('opponent').value,quickId:$('quick-saved').value,
    checked:new Set([...$('quick-draw-parties').querySelectorAll(':checked')].map(node=>node.value))};
}
function showSavedParties(items,selection=savedPartySelection()){
  const {ownId,opponentId,quickId,checked}=selection;
  savedPartyRevisions.clear();
  for(const party of items){
    const revision=livePartyRevision(party);
    if(revision!==undefined) savedPartyRevisions.set(party.id, revision);
  }
  const options=()=>items.map(party=>new Option(party.name,party.id));
  $('own').replaceChildren(new Option('選択してください',''),...options());
  $('opponent').replaceChildren(new Option('自分のパーティに保存した相手',''),...options());
  const triples=items.filter(party=>party.member_count===3&&quickSavedEntry(party.id));
  $('quick-saved').replaceChildren(new Option(t('保存編成を選択','Choose a saved team'),'',true,true),
    ...triples.map(party=>new Option(party.name,party.id)));
  $('quick-draw-parties').replaceChildren(...triples.map(party=>{
    const label=document.createElement('label'), checkbox=document.createElement('input');
    checkbox.type='checkbox'; checkbox.value=party.id; checkbox.checked=checked.has(party.id); label.append(checkbox, ' '+party.name);
    return label;
  }));
  $('own').value=items.some(p=>p.id===ownId)?ownId:'';
  $('opponent').value=items.some(p=>p.id===opponentId)?opponentId:'';
  $('quick-saved').value=triples.some(p=>p.id===quickId)?quickId:'';
}
async function loadParties(selectionPractice=null,credential=key){
  const owner=practicePartyOwner;
  const data=await api('party/list',{include_practice_owner:true,...(owner?{practice_owner:owner}:{})},credential);
  const verified=typeof data.practice_owner==='string'&&/^[a-f0-9]{64}$/.test(data.practice_owner);
  if(owner&&(!verified||data.practice_owner!==owner)){
    throw Error('下書きを入力した所有者の接続を確認してください。入力は保持しています。');
  }
  if(key!==credential) learning?.reset();
  key=credential;
  practicePartyOwner=verified?data.practice_owner:null;
  showSavedParties(data.items,suspendedPartySelection??undefined);
  suspendedPartySelection=null;
  if(reconnectOpponentSave){
    reconnectOpponentSave=false;
    message('元の所有者への接続を確認しました。保存は入力を確認してから押してください。');
    return;
  }
  partyHandoffHash=null;
  const {items}=data;
  loaded=true;
  if(!items.length){
    $('own-source').value='custom';
    message('保存パーティがありません。「自由編成（6体）」でそのまま対戦できます。');
  }
  const gameData=await api('catalog').catch(()=>null);
  catalog=gameData?.species||{};
  moves=gameData?.moves||{};
  practiceMoveVersion=gameData?.practice_move_version??null;
  buildSpeciesCatalogIndex();
  buildSlotEditor('own-custom-slots', ownSlots, {allowEmpty:false, labelPrefix:'自分',stats:['cp','atk','def','hp']});
  buildSlotEditor('cpu-custom-slots', cpuSlots, {allowEmpty:false, labelPrefix:'CPU',stats:['cp']});
  buildSlotEditor('cpu-fixed-slots', fixedSlots, {allowEmpty:true, labelPrefix:'CPU固定'});
  buildSlotEditor('quick-own-slots',quickOwnSlots,{allowEmpty:false,labelPrefix:'自分',stats:['cp','atk','def','hp']});
  buildSlotEditor('quick-cpu-slots',quickCpuSlots,{allowEmpty:false,labelPrefix:'CPU',stats:['cp']});
  const fragment=new URLSearchParams(location.hash.slice(1));
  if(focusSavedPractice())return;
  if(selectionPractice)await acceptSelectionPracticeTransfer(selectionPractice);
  else{
    const pending=tabSeriesStart()||history.state?.[seriesPendingKey];
    const warning=pending==='not-started'?seriesNotStarted():pending?seriesUnconfirmed():'';
    if(fragment.has('party')||fragment.has('revision')){
      try{await openPartyHandoff();}
      catch(error){throw Error(error.message+(warning?' '+warning:''));}
    }else if(!pending&&!await restoreSeries())await chooseRecentParty();
    if(warning)message(warning);
  }
}
async function restoreSeries(manual=false){
  const saved=readSeries(), hash=location.hash;
  if(!saved)return false;
  try{
    // A copied tab or legacy record has no matching committed entry.
    // Even if all writes failed, it can only be opened by explicit request.
    const matches=()=>performance.getEntriesByType('navigation')[0]?.type==='reload'&&
      !tabSeriesStart()&&typeof saved.token==='string'&&saved.token.length>0&&
      history.state?.[seriesRecoveryKey]===saved.token&&!history.state?.[seriesPendingKey];
    if(!manual&&!matches()){
      if(sessionStorage.getItem(seriesPendingKey)===saved.id)message(seriesNotStarted());
      return false;
    }
    const prior=sessionStorage.getItem(seriesRecoveryKey);
    const pending=sessionStorage.getItem(seriesStartKey);
    const restored=await api(route+'state',{battle_id:saved.id},key,seriesPage.signal);
    if(!restored?.best_of_three||restored.battle_id!==saved.id||location.hash!==hash||
       sessionStorage.getItem(seriesRecoveryKey)!==prior||sessionStorage.getItem(seriesStartKey)!==pending||
       (!manual&&!matches()))return false;
    selectionSeconds=Number.isInteger(saved.seconds)&&saved.seconds>=1&&saved.seconds<=300?saved.seconds:90;
    if(manual){
      const fragment=new URLSearchParams(hash.slice(1));
      seriesRecoverable=!pending&&!fragment.has('party')&&!fragment.has('revision')&&
        saveSeriesRecovery(saved.id,selectionSeconds,{token:seriesToken(),hash,prior,manual});
    }
    current=restored;
    if(current.status==='select_three') resetSelectionTimer();
    return true;
  }catch{return false;}
}
$('restore-series').addEventListener('click',()=>perform(async()=>{
  if(!current&&!await restoreSeries(true))message(t('保存したBO3を再開できませんでした。','Could not resume the saved BO3.'));
}));
async function syncState(battle_id,reason='manual'){
  if(!current||current.battle_id!==battle_id)return;
  stale=true;
  syncReviewOwner();
  clearFastImpact();
  const prior=current;
  const recorder=diag,token=diagEpoch;
  const receipt=diagnosticGuard(()=>recorder?.beginRecovery(token,reason));
  try{
    const priorRevision=current?.battle_id===battle_id&&Number.isSafeInteger(current.revision)?current.revision:-1;
    const recovered=await api(route+'state',{battle_id});
    if(current!==prior)return;
    if(recovered?.battle_id!==battle_id||!Number.isSafeInteger(recovered.revision)||recovered.revision<priorRevision||
       (prior.mode==='quick_three'&&(recovered.mode!==prior.mode||
        (recovered.revision===priorRevision&&recovered.status!==prior.status)))){
      throw Error('古い対戦状態を受信しました。');
    }
    current=recovered;
    diagnosticGuard(()=>recorder?.finishRecovery(token,receipt,'ok',projectDiagnosticState(current)));
    fastSyncBoundary={battle:current.battle_id,revision:current.revision};
    stale=false;
  }catch(error){
    if(current!==prior)return;
    diagnosticGuard(()=>recorder?.finishRecovery(token,receipt,'failed'));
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
    const before=current.status,recorder=diag,token=diagEpoch;
    const inputSeqAtSend=queuedInputSeq;
    const receipt=diagnosticGuard(()=>recorder?.beginStep(token,action));
    try{
      const next=await api(route+'step',{battle_id,revision,action});
      if(next?.battle_id!==battle_id||!Number.isSafeInteger(next.revision)||next.revision<=revision){
        const duplicate=Error('重複または古い対戦応答を受信しました。');
        duplicate.status=409;
        throw duplicate;
      }
      current=next;
      if(receipt)diagnosticGuard(()=>recorder.finishStep(token,receipt,'ok',projectDiagnosticState(current)));
      else observeDiagnostics(current);
    }
    catch(error){
      const reason=diagnosticOutcome(error);
      if(receipt)diagnosticGuard(()=>recorder.finishStep(token,receipt,reason));
      if(!queuedInput||queuedInput.seq<=inputSeqAtSend) queuedInput=null;
      if(error.status!==409 && error.status && error.status<500) {
        if(error.status===404) clearBattle();
        else if(paced) stale=true;
        throw error;
      }
      await syncState(battle_id,reason);
      if(!current?.observation||current.status!=='battle') queuedInput=null;
      if(current?.observation) message('対戦状態を更新しました。現在の操作を選んでください。');
    }
    if(before==='select_three'&&current?.status==='battle'){recordPartyUsage();beginOpening();}
  },{quiet:paced});
}
$('login-form').addEventListener('submit',event=>{
  event.preventDefault();
  if(busy) return;
  const nextKey=$('key').value.trim();
  $('key').value='';
  perform(()=>loadParties(null,nextKey));
});
$('reconnect-opponent-owner').addEventListener('click',()=>perform(()=>loadParties()));
$('series-format').addEventListener('change',updateSetupControls);
$('own').addEventListener('change',updateSetupControls);
$('own-source').addEventListener('change',updateSetupControls);
$('opponent').addEventListener('change',updateSetupControls);
$('opponent-source').addEventListener('change',updateSetupControls);
$('cpu-mode').addEventListener('change',updateSetupControls);
$('copy-own-saved').addEventListener('click',()=>perform(async()=>{
  const id=$('own').value;
  if(!id) return;
  const p=await readSelectedParty(id);
  if($('own').value!==id) throw Error('パーティの選択が変わりました。コピーし直してください');
  supportedSavedRows(p,p.members);
  applyRowsToEditor('own-custom-slots', ownSlots, p.members, false);
}));
$('copy-cpu-saved').addEventListener('click',()=>perform(async()=>{
  const oppId=$('opponent').value, ownId=$('own').value;
  const p=await readSelectedParty(oppId||ownId);
  if($('opponent').value!==oppId || !oppId && $('own').value!==ownId){
    throw Error('パーティの選択が変わりました。コピーし直してください');
  }
  const rows=oppId ? p.members : p.opponents;
  supportedSavedRows(p,rows);
  applyRowsToEditor('cpu-custom-slots', cpuSlots, rows, false);
}));
let pendingOpponentSave=null;
$('opponent-save-name').addEventListener('input',updateSetupControls);
$('save-opponent').addEventListener('click',()=>perform(async()=>{
  const status=$('opponent-save-status'), field=$('opponent-save-name');
  const name=field.value.trim(), roster=validateCustomRoster(cpuSlots,{requireAll:true});
  if(!name||!roster.ok||!practicePartyOwner||reconnectOpponentSave) return;
  if(pendingOpponentSave&&pendingOpponentSave.owner!==practicePartyOwner) return;
  const fingerprint=JSON.stringify([name,roster.members]);
  if(pendingOpponentSave?.fingerprint!==fingerprint){
    pendingOpponentSave={fingerprint,id:crypto.randomUUID().replace(/-/g,''),owner:practicePartyOwner};
  }
  try{
    const request=pendingOpponentSave;
    const {id,revision}=await api('party/save',{id:request.id,revision:0,
      name,members:roster.members,ruleset:'cp1500-lv50',practice_opponent:true,practice_owner:request.owner});
    if(id!==request.id||revision!==1||request.owner!==practicePartyOwner) throw Error('保存を確認できませんでした');
    savedPartyRevisions.set(id,revision);
    if(![...$('opponent').options].some(option=>option.value===id)){
      $('opponent').add(new Option(name,id));
      $('own').add(new Option(name,id));
    }
    $('opponent').value=id;
    pendingOpponentSave=null;
    status.textContent='「'+name+'」を新しいパーティとして保存しました。保存パーティから使えます。';
    field.value='';
  }catch(error){
    status.textContent='保存を確認できませんでした。入力を保持しています。'+error.message;
    if(!error.status||error.status===401||error.status===403||error.status>=500){
      reconnectOpponentSave=true;
      suspendedPartySelection=savedPartySelection();
      showSavedParties([]);
      message('保存を確認できません。下書きは保持しています。元の所有者への接続を確認してください。');
    }
  }
}));
updateSetupControls();
$('practice-format').addEventListener('change',updateSetupControls);
$('quick-opponent').addEventListener('change',()=>{
  if($('quick-opponent').value==='saved-random'&&!$('quick-draw-seed').value){
    $('quick-draw-seed').value=crypto.getRandomValues(new Uint32Array(1))[0];
  }
  updateSetupControls();
});
$('quick-saved').addEventListener('change',updateSetupControls);
$('quick-draw-parties').addEventListener('change',updateSetupControls);
$('quick-draw-seed').addEventListener('input',updateSetupControls);
// The demo owns its session and advances only through explicit lesson actions.
function wireSwitchClockLesson(){
  const open=$('switch-clock-start'), dialog=$('switch-clock-lesson');
  if(!open||!dialog) return;
  const controls={wait:$('switch-clock-wait'),fast:$('switch-clock-bubble'),switch_0:$('switch-clock-swap')};
  const retry=$('switch-clock-retry'), close=$('switch-clock-close');
  const status=$('switch-clock-status'), feedback=$('switch-clock-feedback');
  const problem='switch-window-v1';
  let lease=null, state=null, pending=false, error='', phase='';

  function choose(next){
    const v=next?.observation, own=v?.own, legal=v?.legal_actions;
    if(next?.exercise_id!==problem||next?.mode!=='fixed_tactical_lesson'||next?.status!=='battle'||
       v?.phase!=='turn'||!Array.isArray(legal)||!Number.isInteger(own?.switch_timer_ms)||own.switch_timer_ms<0) return '';
    const clock=own.switch_timer_ms, allowed=legal.includes('switch_0');
    const motion=v.fast_timing?.find(q=>q.actor==='self'&&q.started_turn===40);
    const result=next.exercise_result?.status;
    if(result){
      if((result==='switch_clock_wait_verified'&&v.turn===42&&clock===45000&&own.active_slot===0)||
         (result==='switch_clock_bubble_verified'&&v.turn===44&&clock===45000&&own.active_slot===0))return result;
      return '';
    }
    if(v.turn===40&&clock===1000&&!allowed&&legal.includes('wait')&&legal.includes('fast'))return 'opening';
    if(v.turn===41&&clock===500&&allowed)return 'wait_ready';
    if(v.turn===41&&clock===500&&!allowed&&motion?.left===2&&legal.includes('wait'))return 'bubble_running';
    if(v.turn===42&&clock===0&&!allowed&&motion?.left===1&&legal.includes('wait'))return 'bubble_locked';
    if(v.turn===43&&clock===0&&allowed&&!motion)return 'bubble_released';
    return '';
  }

  function paint(){
    const actions={opening:['wait','fast'],wait_ready:['switch_0'],bubble_running:['wait'],
                   bubble_locked:['wait'],bubble_released:['switch_0']}[phase]||[];
    const result=phase==='switch_clock_wait_verified'||phase==='switch_clock_bubble_verified';
    const guidance={
      opening:t('交代時計と、交代できるかどうかを別々に確認してください。','Compare the clock with whether switching is available.'),
      wait_ready:t('時計は0.5秒ですが、この操作では交代できます。','The clock shows 0.5 s, but you can switch on this action.'),
      bubble_running:t('「あわ」の動作中なので、まだ交代できません。','Bubble is still in progress, so you cannot switch yet.'),
      bubble_locked:t('時計は0.0秒ですが、「あわ」の動作があと1ターン残っています。','The clock is at 0.0 s, but Bubble has one turn remaining.'),
      bubble_released:t('「あわ」の動作が終わり、交代できるようになりました。','Bubble has finished. Switching is now available.'),
      switch_clock_wait_verified:t('この局面では、1ターン待つと時計が0.5秒でもヌオーに交代できました。','In this position, waiting a turn let you switch to Quagsire with 0.5 s left on the clock.'),
      switch_clock_bubble_verified:t('時計が0.0秒になったあとも、「あわ」が終わるまでは交代できませんでした。','When the clock reached 0.0 s, you still had to wait until Bubble finished to switch.'),
    };
    if(state&&phase&&!error){
      const suffix=result?t('交代済み','Switched'):actions.includes('switch_0')?t('交代できる','Switch available'):t('交代できない','Switch unavailable');
      status.textContent=t('交代時計：','Switch clock: ')+(state.observation.own.switch_timer_ms/1000).toFixed(1)+t('秒',' s')+' ／ '+suffix;
    }else status.textContent=pending?t('固定局面を確認中…','Checking the fixed position…'):'';
    feedback.textContent=error||(guidance[phase]||'');
    for(const [key,button] of Object.entries(controls)){
      button.hidden=!!error||!actions.includes(key);
      button.disabled=pending||button.hidden||!state?.observation?.legal_actions.includes(key);
    }
    retry.hidden=!result&&!error;
    retry.disabled=pending;
    close.disabled=pending;
  }

  async function act(fn, closing=false){
    if(pending)return;
    pending=true;
    paint();
    try{await fn();}
    catch{
      phase='';
      error=closing?t('練習の終了を確認できませんでした。もう一度「練習を閉じる」を押せます。',
                      'Closing the lesson was not confirmed. You can try closing it again.')
        :t('局面または操作を確認できなかったため採点しません。同じ固定局面からやり直せます。',
           'This position or action could not be verified. Start the same fixed lesson again.');
    }finally{
      pending=false;
      paint();
      if(dialog.open){
        const focus=[...Object.values(controls),retry,close].find(button=>!button.hidden&&!button.disabled);
        focus?.focus();
      }
    }
  }

  async function closeLease(){
    if(lease){
      try{await api(route+'close',{battle_id:lease});}
      catch(e){if(e.status!==404)throw e;}
    }
    lease=null;
    state=null;
  }

  async function fresh(){
    await closeLease();
    phase='';
    error='';
    paint();
    const next=await api(route+'start',{tactical_problem:problem});
    if(next.exercise_id!==problem||next.mode!=='fixed_tactical_lesson'||
       typeof next.battle_id!=='string'||!(/^[A-Za-z0-9_-]{32}$/).test(next.battle_id))throw Error('Unknown lesson session');
    lease=next.battle_id;
    const incoming=choose(next);
    if(incoming!=='opening'||next.revision!==0)throw Error('Unverified fixed opening');
    state=next;
    phase=incoming;
  }

  open.addEventListener('click',()=>{
    if(busy||current?.status==='battle'||current?.status==='select_three'||dialog.open)return;
    dialog.showModal();
    void act(fresh);
  });
  for(const [action,button] of Object.entries(controls)) button.addEventListener('click',()=>{
    if(!state||button.disabled||button.hidden||!dialog.open)return;
    void act(async()=>{
      const {battle_id,revision}=state;
      const next=await api(route+'step',{battle_id,revision,action});
      const incoming=choose(next);
      if(next.battle_id!==battle_id||next.revision!==revision+1||!incoming)throw Error('Unverified lesson step');
      state=next;
      phase=incoming;
    });
  });
  retry.addEventListener('click',()=>{if(dialog.open&&!retry.hidden)void act(fresh);});
  function leave(){
    void act(async()=>{await closeLease(); phase='';error='';dialog.close();},true);
  }
  close.addEventListener('click',leave);
  dialog.addEventListener('cancel',event=>{event.preventDefault();leave();});
}
wireSwitchClockLesson();
for(const button of document.querySelectorAll('[data-b05-start]')) button.addEventListener('click',()=>perform(async()=>{
  const stage=button.dataset.b05Start;
  if(current||!B05_IDS.has(stage))return;
  const next=await api(route+'start',{tactical_problem:stage});
  if(!isB05(next)||next.exercise_id!==stage||next.status!=='battle'){
    throw Error(t('仮想局面を確認できません。','Synthetic position unavailable.'));
  }
  current=next;
}));
function setupSwitchComparison(select, button, panel, selected=false){
  if(!select||!button||!panel)return;
  select.addEventListener('change',()=>panel.replaceChildren());
  button.addEventListener('click',()=>perform(async()=>{
    const stage=select.value, rosters=selected?currentSelectedSwitchRosters():null;
    if(current||!stage||(!selected&&!B05_IDS.has(stage))||(selected&&!rosters))return;
    panel.textContent='比較しています…';
    select.disabled=button.disabled=true;
    try{
      const data={stage,...rosters};
      const result=await (data.role_ref?roleRequest('switch-compare',data):api(route+'switch-compare',data));
      if(current||select.value!==stage||(selected&&!currentSelectedSwitchRosters()))return;
      const total=result.requested_pairs,n=result.completed_pairs;
      if(result.stage!==stage||!Number.isInteger(n)||!Number.isInteger(total)||n<0||n>total){
        throw Error('比較結果を確認できません');
      }
      const heading=document.createElement('p'), items=document.createElement('ul');
      heading.textContent=(n===0?'未計算':n<total?'比較不足':'比較結果')+'　共通完走 '+n+' / '+total+
        ' 組。'+(result.turn==null?'':result.turn+'ターン目の応手。')+
        '同じ乱数・標準CPUでの仮想試算です。実戦の勝率ではありません。';
      const reason={time_budget:'時間上限',branch_uncomputed:'未完走の選択肢あり',no_shared_turn:'両者が動ける時点に到達できない',
        illegal_prefix_or_policy:'この時点の技または交代を選べない',no_legal_choice:'同時に比較できる候補がない',
        fixture_unavailable:'指定の交代を確認できない',different_actions:'乱数条件で選択肢が異なる',
        version_mismatch:'計算データ版が異なる',different_prefix:'比較の開始条件が異なる'};
      const why=Object.entries(result.uncomputed_reasons||{}).map(([id,count])=>(reason[id]||'計算未確認')+' '+count+'組');
      const scores=[];
      for(const row of result.choices||[]){
        const li=document.createElement('li');
        const name=selected?(catalog[rosters.own_members[row.slot]?.species]?.name_ja||catalog[rosters.own_members[row.slot]?.species]?.name):['ヌオー','ドオー','マリルリ'][row.slot];
        const label=row.choice==='stay_and_fast'?'居座って通常技':(name||'控え')+'へ交代';
        const complete=n>0&&[row.wins,row.draws,row.losses].every(x=>Number.isInteger(x)&&x>=0)&&row.wins+row.draws+row.losses===n;
        const score=complete?100*(row.wins+row.draws/2)/n:null;
        if(score!=null)scores.push(score);
        li.textContent=label+'：'+(score==null?'未計算':row.wins+'勝 '+row.draws+'分 '+row.losses+'敗 ／ 適切度 '+score.toFixed(1));
        items.append(li);
      }
      panel.replaceChildren(heading);
      if(result.public_preview){
        const preview=document.createElement('details');
        const summary=document.createElement('summary');
        summary.textContent='交代前後の状態（最初の試算条件）';
        preview.append(summary);
        for(const [key,label] of [['before','交代前'],['after','交代直後']]){
          const state=result.public_preview[key];
          const line=document.createElement('p');
          line.textContent=label+'・'+state.turn+'ターン目　自分のHP '+state.hp+'/'+state.max_hp+
           '、ゲージ '+state.energy+'/100、盾 '+state.shields+'枚。相手のHP '+(state.opponent_hp_pct==null?'不明':'約'+state.opponent_hp_pct+'%')+
           '、盾 '+state.opponent_shields+'枚。';
          preview.append(line);
        }
        panel.append(preview);
      }
      panel.append(items);
      if(why.length)panel.append(document.createTextNode(why.join('、')));
      if(scores.length>1){
        const spread=document.createElement('p');
        spread.textContent='比較した候補の差 '+(Math.max(...scores)-Math.min(...scores)).toFixed(1)+'点。完走した組だけの比較です。';
        panel.append(spread);
      }
    }catch(error){
      if(select.value===stage)panel.textContent=error.message;
    }finally{
      const available=!selected||!!currentSelectedSwitchRosters();
      select.disabled=button.disabled=!available;
    }
  }));
}
setupSwitchComparison($('b06-stage'),$('b06-compare'),$('b06-result'));
setupSwitchComparison($('b05-selected-stage'),$('b06-selected-compare'),$('b06-selected-result'),true);
$('b05-selected-start')?.addEventListener('click',()=>perform(async()=>{
  const rosters=currentSelectedSwitchRosters();
  if(current||!rosters)return;
  const stage=$('b05-selected-stage')?.value;
  if(!stage)return;
  const data={tactical_problem:B05_SELECTED,...rosters,stage};
  const next=await (data.role_ref?roleRequest('start',data):api(route+'start',data));
  if(!isB05(next)||next.exercise_id!==B05_SELECTED||next.status!=='battle'){
    throw Error(t('仮想局面を確認できません。','Synthetic position unavailable.'));
  }
  current=next;
}));
$('banked-charge-start')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'banked-charge-v1'});
}));
$('switch-catch-start')?.addEventListener('click',()=>perform(async()=>{
  current=await api(route+'start',{tactical_problem:'switch-catch-v1'});
}));
$('generated-shield-start')?.addEventListener('click',()=>perform(async()=>{
  const own=validateCustomRoster(quickOwnSlots,{requireAll:true});
  if(!own.ok) throw Error(own.reason);
  const payload={tactical_generated:'shield',own_members:own.members};
  if($('quick-opponent').value==='custom'){
    const opponent=validateCustomRoster(quickCpuSlots,{requireAll:true});
    if(!opponent.ok) throw Error(opponent.reason);
    payload.opponent_members=opponent.members;
  }
  current=await api(route+'start',payload);
}));
$('quick-start').addEventListener('click',()=>perform(async()=>{
  const own=validateCustomRoster(quickOwnSlots,{requireAll:true});
  if(!own.ok) throw Error(own.reason);
  const payload={quick_three:true,own_members:own.members};
  if($('quick-opponent').value==='custom'){
    const opponent=validateCustomRoster(quickCpuSlots,{requireAll:true});
    if(!opponent.ok) throw Error(opponent.reason);
    payload.opponent_members=opponent.members;
  }else if($('quick-opponent').value==='saved'){
    payload.opponent_saved=quickSavedEntry($('quick-saved').value);
  }else if($('quick-opponent').value==='saved-random'){
    payload.opponent_saved_draw=quickSavedDraw();
  }
  const side=$('fast-count-side').value;
  const lead=side==='opponent'?(payload.opponent_members||payload.own_members)[0]:payload.own_members[0];
  if(side&&moves[lead.fast]?.cooldown!==TURN_MS) throw Error(t(
    '練習対象の先発には1ターンの技1を指定してください。通常対戦は「練習なし」で始められます。',
    'Select a one-turn fast attack for the chosen lead, or turn counting off for a standard battle.'));
  if(patternOpening){
    const {intent,payload:source,at}=patternOpening;
    const same=key=>payload[key]?.length===source[key].length&&payload[key].every((row,i)=>['species','fast','charged1','charged2',...rosterStats]
      .every(k=>row[k]===source[key][i][k]));
    if(side||!selectionPracticeFresh(at)||!same('own_members')||!same('opponent_members'))
      throw Error('編成・技・練習条件が変わりました。選出から比較し直してください。');
    const started=await api(route+'start',{...source,pattern_lesson:intent});
    if(!isPattern(started)||started.exercise_id!==intent.kind)throw Error('戦術を確認できません。');
    current=started;
    patternOpening.clear();beginOpening();return;
  }
  if(roleOpening){
    const same=key=>payload[key]?.every((r,i)=>Object.entries(roleOpening[key][i]).every(([k,v])=>r[k]===v)&&
      !copiedStats.some(k=>r[k]!=null));
    if(same('own_members')&&same('opponent_members'))payload.role_ref=roleOpening.role_ref;
  }
  current=payload.role_ref?await roleRequest('start',payload):await api(route+'start',payload);
  if(!payload.role_ref)roleOpening=null;
  beginOpening();
  if(side){
    const ex={side,species:lead.species,moveId:lead.fast,battleId:current.battle_id};
    try{ex.collector=createFastCount(current,{...ex,oneTurnMoveIds:[ex.moveId],requirePresentedHits:true});}catch{}
    fastCountExercise=ex;
  }
}));
$('start').addEventListener('click',()=>{
  const timer=$('timer-seconds');
  if(!timer.reportValidity()) return;
  const seconds=timer.valueAsNumber;
  perform(async()=>{
    const mode=$('cpu-mode').value;
    const payload={cpu_mode:mode};
    if($('series-format').value==='bo3') payload.best_of_three=true;
    if($('own-source').value==='saved'){
      payload.party_id=$('own').value;
      if(savedPartyRevisions.has(payload.party_id)) payload.party_revision=savedPartyRevisions.get(payload.party_id);
    }else{
      const check=validateCustomRoster(ownSlots,{requireAll:true});
      if(!check.ok) throw Error(check.reason);
      payload.own_members=check.members;
    }
    if(mode==='manual'){
      if($('opponent-source').value==='saved'){
        if($('opponent').value){
          payload.opponent_party_id=$('opponent').value;
          if(savedPartyRevisions.has(payload.opponent_party_id)) payload.opponent_party_revision=savedPartyRevisions.get(payload.opponent_party_id);
        }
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
    current=payload.best_of_three?await startSeries(payload,seconds):await api(route+'start',payload);
    preparedPartyId=payload.party_id||null;
    confirmedCpuFixed=new Set((payload.cpu_fixed||[]).map(row=>row.species));
    selectionSeconds=seconds;
    resetSelectionTimer();
  });
});
$('select-three').addEventListener('click',()=>step(selectionAction()));
async function replayOpening(operation,payload){
  const prior=current;
  const next=await api(route+operation,payload);
  if(prior.mode==='quick_three'&&(current!==prior||next.battle_id!==prior.battle_id||next.mode!==prior.mode||
      next.status!=='battle'||!Number.isSafeInteger(next.revision)||next.revision!==prior.revision+1||
      next.observation?.turn!==1||next.observation.phase!=='turn')){
    throw Object.assign(Error('再開した対戦を確認できません。'),{status:409});
  }
  return next;
}
$('restart-battle').addEventListener('click',()=>perform(async()=>{
  if(current?.status!=='battle'||stale) return;
  const {battle_id,revision}=current;
  const exercise=fastCountExercise;
  try{current=await replayOpening('restart',{battle_id,revision});}
  catch(error){
    if(error.status===409||!error.status||error.status>=500) await syncState(battle_id);
    throw error;
  }
  resetRecall();
  resetFastCount();
  if(exercise&&current.mode==='quick_three'){
    const ex={side:exercise.side,species:exercise.species,moveId:exercise.moveId,battleId:current.battle_id};
    try{ex.collector=createFastCount(current,{...ex,oneTurnMoveIds:[ex.moveId],requirePresentedHits:true});}catch{}
    fastCountExercise=ex;
  }
  $('review-output').replaceChildren();
  $('scenario-output').replaceChildren();
  beginOpening();
}));
async function rematch(sameSelection=false){
  await perform(async()=>{
    const {battle_id,revision}=current;
    try{
      current=await replayOpening('rematch',{battle_id,revision,...(sameSelection?{same_selection:true}:{})});
      resetRecall();
    }
    catch(error){
      if(error.status!==409&&error.status&&error.status<500) throw error;
      await syncState(battle_id);
      if(current?.status!=='select_three'&&current?.status!=='battle') throw error;
    }
    if(current?.status==='select_three'){
      picks.length=0;resetSelectionTimer();
    }
    if(current?.status==='select_three'||current?.status==='battle'){
      if(current.status==='battle') beginOpening();
      resetFastCount();
      $('review-output').replaceChildren();$('scenario-output').replaceChildren();
    }
  });
  if(current?.status==='select_three') $('picks').querySelector('input')?.focus();
}
$('rematch').addEventListener('click',()=>rematch());
$('repeat-selection').addEventListener('click',()=>rematch(true));
$('next-series-game').addEventListener('click',()=>rematch());
$('review').addEventListener('click',()=>perform(async()=>{
  if(current?.status!=='terminated')return;
  const {battle_id,revision}=current, output=$('review-output');
  const owner=reviewOwner;
  if(!isReviewOwner(owner))return;
  const sameReplay=()=>isReviewOwner(owner)&&owner.battle_id===battle_id&&owner.revision===revision;
  output.textContent='対戦を再現して、別の行動を試しています…';
  let report;
  try{report=await api(route+'review',{battle_id,revision});}
  catch(error){if(!sameReplay())return;output.textContent='試算できませんでした。';throw error;}
  if(!sameReplay())return;
  output.replaceChildren();
  const paragraph=text=>{
    const row=document.createElement('p');row.textContent=text;output.append(row);
  };
  if(report.status!=='complete'){
    paragraph('同じ対戦を再現できなかったため、改善案は表示しません。');return;
  }
  const result=report.recommendation;
  let shown;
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
    shown=recommendationMatchup(result);
    if(shown) paragraph(matchupText(shown));
  }
  paragraph('同じCPUと乱数で、その一手だけを変えて試算しました。その後はどちらも同じ自動操作です。対人戦での最適解ではありません。');
  const disguise=current.mode==='quick_three'?report.disguise_advice:null;
  if(disguise){
    const at=reviewedMatchup(disguise.turn,'turn');
    if(at!==shown&&at?.id==='mimikyu'&&at.disguise==='intact'&&at.shields===0&&
       at.ready.includes(disguise.used_move_id)&&at.ready.includes(disguise.alternative_move_id)) paragraph(matchupText(at));
    const used=move(disguise.used_move_id)+' ('+disguise.used_energy+')';
    const alternative=move(disguise.alternative_move_id)+' ('+disguise.alternative_energy+')';
    paragraph(t(disguise.turn+'ターン目：'+used+'でミミッキュの「ばけのかわ」を破りました。'+alternative+'も選べる状態でした。次は消費ゲージの違いを比べてみましょう。',
      'Turn '+disguise.turn+': '+used+' broke Mimikyu’s Disguise. '+alternative+' was also available. Try comparing their energy costs next time.'));
    paragraph(t('練習ルールでの振り返りです。別の技で同じ結果になるとは限りません。',
      'This uses the practice rules. The other move may not produce the same result.'));
  }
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
  const {turn,phase,index}=report.decision;
  const at=reviewedMatchup(turn,phase,index);
  if(at&&['sampled','budget_exhausted'].includes(report.status)) add('p',matchupText(at));
  const label={self_ko_win:t('勝利','Win'),opponent_ko_win:t('敗北','Loss'),simultaneous_ko:t('引き分け','Draw')};
  const summary=row=>[label[row.outcome],t('残HP ','HP ')+row.hp_percent+'%',t('盾 ','Shields ')+row.shields].join(' · ');
  if(report.actual)add('p',t('実際：','Actual: ')+summary(report.actual));
  const grid=add('div','');grid.className='scenario-grid';
  for(const pattern of report.patterns){
    const box=add('article','',grid);box.className='scenario-card';
    add('h3',pattern.id==='shield_conserving'?t('相手が盾を温存','Opponent saves shields'):t('今のCPU','Current CPU'),box);
    add('p',t('決着まで試せた候補：','Completed simulations: ')+pattern.evaluated,box);
    const best=pattern.best_tested;
    if(!best){add('p',t('結果まで確認できた手順なし','No verified result'),box);continue;}
    add('p',t('試した中で良かった手：','Best tested: ')+summary(best.result),box).className='scenario-metrics';
    if(pattern.same_policy_reference)add('p',t('最初を実戦と同じ手にした場合：','Keeping your original first action: ')+summary(pattern.same_policy_reference),box);
    const list=add('ol','',box);
    for(const step of best.timeline){
      const action=step.action==='fast'?t('技1：','Fast: ')+move(step.move_id)
        :step.action.startsWith('charge_')?t('スペシャル技：','Charged: ')+move(step.move_id)
        :step.action.startsWith('switch_')?t(name(step.target)+'に交代','Switch to '+name(step.target))
        :step.action==='shield_yes'?t('盾を使う','Shield')
        :step.action==='shield_no'?t('盾を温存','Save shield'):t('待つ','Wait');
      add('li',t(step.turn+'T · ','Turn '+step.turn+' · ')+action,list);
    }
    if(best.total_inputs>best.shown_inputs)add('small',t('冒頭の操作だけ表示','Showing first inputs only'),box);
  }
  add('p',t('相手の方針を仮定した試算です。すべての手順を調べた最善手ではありません。','These are conditional simulations, not an exhaustive search or a guaranteed best play.'));
  if(report.status==='budget_exhausted')add('p',t('時間内に終わった試行だけ表示しています。','Showing only trials that finished in time.'));
}
$('scenario-review').addEventListener('click',()=>perform(async()=>{
  if(current?.status!=='terminated') return;
  const {battle_id,revision}=current, output=$('scenario-output');
  const owner=reviewOwner;
  if(!isReviewOwner(owner))return;
  output.textContent=t('相手の方針ごとに試算しています…','Comparing opponent styles…');
  const same=()=>isReviewOwner(owner)&&owner.battle_id===battle_id&&owner.revision===revision;
  try{
    const report=await api(route+'scenario-review',{battle_id,revision,include_hypothetical:true});
    if(same()) renderScenarioReport(report,output);
  }
  catch(error){if(!same())return;output.textContent=t('比較できませんでした。','Comparison unavailable.');throw error;}
}));
$('practice-save-retry').addEventListener('click',()=>perform(async()=>{
  if(current?.mode!=='saved_tactical_replay'||current.practice_save!=='unavailable')return;
  await syncState(current.battle_id);
},{quiet:true}));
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
const historyStatus=$('history-status');
const historySelect=$('history-select');
let historyCredential='';
const historyReasons={
  not_native_source:['手入力の記録からは局面を再現できません。','Manual records do not contain an exact battle position.'],
  missing_data:['局面の記録が不足しています。','The position record is incomplete.'],
  version_mismatch:['対戦エンジンまたは技データの版が一致しません。','The battle engine or game data version differs.'],
  invalid_checkpoint:['局面の記録が欠落しているか、連続したイベントを確認できません。','The archived position or event sequence is incomplete.'],
  replay_mismatch:['同じ公開局面を確認できませんでした。','The public position could not be reproduced.'],
  terminal_checkpoint:['決着後の記録からは再開できません。','A completed battle cannot be resumed from its terminal position.'],
  unsupported_checkpoint:['この局面の開始条件は再現に対応していません。','The initial conditions of this position are unsupported.'],
  verification_unavailable:['局面を検証できませんでした。','The position could not be verified.'],
};
const historyFields={
  turn:['ターン','turn'], actions:['行動','actions'], hp:['HP','HP'], energy:['ゲージ','energy'],
  clock:['時計','clock'], engine_provenance:['エンジンと技データの版','engine and data version'],
  events:['連続したイベント','continuous events'],
};
let historyLoadVersion=0;
function historyResultsText(result){
  const fields=['wins','losses','draws'];
  if(!result||!fields.every(k=>Number.isSafeInteger(result[k])&&result[k]>=0&&result[k]<=1000000))return '';
  return t('この局面の再戦：勝 '+result.wins+'／敗 '+result.losses+'／引分 '+result.draws,
           'Replays of this position: W '+result.wins+' / L '+result.losses+' / D '+result.draws);
}
function setHistoryFavorite(option, favorite){
  option.dataset.favorite=String(favorite);
  option.textContent=(favorite?'★ ':'')+option.dataset.baseLabel;
}
function renderHistoryFavorite(){
  const button=$('history-favorite'), option=historySelect.selectedOptions[0];
  const results=$('history-position-results');
  const text=!historySelect.hidden&&option?.value.startsWith('native:')?option.dataset.results||'':'';
  results.hidden=!text;
  if(results.textContent!==text)results.textContent=text;
  const visible=!historySelect.hidden&&!linkedPracticePosition&&
    option?.value.startsWith('native:')&&typeof option.dataset.favorite==='string';
  button.hidden=!visible;
  button.disabled=busy||!visible;
  const checked=visible&&option.dataset.favorite==='true';
  button.setAttribute('aria-pressed',checked?'true':'false');
  button.textContent=checked?t('★ お気に入り','★ Favorite'):t('☆ お気に入り','☆ Favorite');
}
function clearHistoryLinkSelection(){
  historyLoadVersion++;historyCredential='';
  learning?.savedHistory(null);
  historySelect.replaceChildren();
  historySelect.hidden=true;
  $('history-select-label').hidden=true;
  $('history-replay').hidden=true;
  historyStatus.textContent='';
  renderHistoryFavorite();
}
$('history-key').addEventListener('input',clearHistoryLinkSelection);
$('history-load').addEventListener('click',()=>perform(async()=>{
  const nextCredential=$('history-key').value.trim()||historyCredential||key;
  if(nextCredential!==historyCredential)clearHistoryLinkSelection();
  historyCredential=nextCredential;
  const target=linkedPracticePosition,credential=historyCredential,version=++historyLoadVersion;
  const valid=()=>version===historyLoadVersion&&target===linkedPracticePosition&&credential===historyCredential&&practiceLinkStillTargets(target);
  historyStatus.textContent='';
  const selected=historySelect.value;
  try{
    const {items}=await api(route+'history',target
      ?{action:'inspect',battle_id:target}:{action:'list'},credential);
    if(!valid())return;
    historySelect.replaceChildren();
    if(!linkedPracticePosition)learning?.savedHistory(historyCredential===key?items:null);
    $('history-key').value='';
    const candidates=linkedPracticePosition
      ?items.filter(row=>row.kind==='native'&&row.battle_id===linkedPracticePosition)
      :fromSavedPracticeLink?items.filter(row=>row.kind==='native'):items;
    // A native record is only a candidate; existing replay verification still checks
    // engine, game data and continuous public state when explicitly started.
    for(const [index,{kind,battle_id,saved_at,favorite,results}] of candidates.entries()){
      const label=kind==='native'?t('保存した局面','Saved position'):t('手入力の対戦','Manual record');
      const date=Number.isInteger(saved_at)?new Date(saved_at*1000).toLocaleString():'';
      const suffix=fromSavedPracticeLink?'#'+(index+1):battle_id;
      const option=new Option([label,date,suffix].filter(Boolean).join(' · '),kind+':'+battle_id);
      if(kind==='native'){
        option.dataset.results=historyResultsText(results);
        if(typeof favorite==='boolean'){
          option.dataset.baseLabel=option.textContent;
          setHistoryFavorite(option,favorite);
        }
      }
      historySelect.add(option);
    }
    if([...historySelect.options].some(o=>o.value===selected))historySelect.value=selected;
    historySelect.hidden=!candidates.length;
    $('history-select-label').hidden=historySelect.hidden;
    $('history-replay').hidden=historySelect.hidden;
    if(!candidates.length) historyStatus.textContent=linkedPracticePosition
      ?t('指定した練習局面を確認できません。照合できない別の局面は開きません。','The linked practice position was not found. No substitute was selected.')
      :fromSavedPracticeLink
      ?t('自分が保存した練習局面はありません。手入力の記録は再現できません。','No saved practice positions. Manual records cannot be replayed.')
      :t('自分の保存済み記録がありません。','No saved records for this owner.');
  }catch(error){
    if(!valid())return;
    if([401,403,404].includes(error.status))clearHistoryLinkSelection();
    historyStatus.textContent=error.message;
  }
}));
historySelect.addEventListener('change',()=>{historyStatus.textContent='';renderHistoryFavorite();});
$('history-favorite').addEventListener('click',()=>perform(async()=>{
  const option=historySelect.selectedOptions[0];
  if(historySelect.hidden||linkedPracticePosition||!option?.value.startsWith('native:')||
      typeof option.dataset.favorite!=='string')return;
  const credential=historyCredential, version=historyLoadVersion;
  const requested=option.dataset.favorite!=='true';
  const valid=()=>version===historyLoadVersion&&credential===historyCredential&&
    !linkedPracticePosition&&option.isConnected&&historySelect.selectedOptions[0]===option;
  historyStatus.textContent='';
  try{
    const saved=await api(route+'history',{action:'favorite',battle_id:option.value.slice(7),favorite:requested},credential);
    if(!valid())return;
    if(saved.favorite!==requested) throw Error(t('保存を確認できませんでした。','Could not confirm the saved change.'));
    setHistoryFavorite(option,saved.favorite);
    historyStatus.textContent=requested?t('お気に入りに登録しました。','Added to favorites.')
      :t('お気に入りを解除しました。','Removed from favorites.');
  }catch(error){
    if(valid())historyStatus.textContent=error.status===401?error.message:
      t('お気に入りの保存を確認できません。記録を表示し直すか、再試行してください。',
        'Could not confirm the favorite. Reload your records or try again.');
  }
},{quiet:true}));
$('history-replay').addEventListener('click',()=>perform(async()=>{
  historyStatus.textContent='';
  const value=historySelect.value, credential=historyCredential, version=historyLoadVersion;
  const valid=()=>version===historyLoadVersion&&credential===historyCredential&&value===historySelect.value;
  const delimiter=value.indexOf(':');
  if(delimiter<0)return;
  if(linkedPracticePosition&&(!practiceLinkStillTargets(linkedPracticePosition)||value!=='native:'+linkedPracticePosition)){
    clearHistoryLinkSelection();focusSavedPractice();return;
  }
  try{
    const answer=await api(route+'history',{action:'replay',kind:value.slice(0,delimiter),battle_id:value.slice(delimiter+1)},credential);
    if(!valid())return;
    if(answer.status==='verified_native_exact'){
      if(linkedPracticePosition){
        linkedPracticePosition=null;
        history.replaceState(history.state,'',location.pathname+location.search);
      }
      if(historyCredential&&historyCredential!==key){
        learning?.reset();
        key=historyCredential;
      }
      current=answer.session;
      return;
    }
    const labels=historyReasons[answer.status]||historyReasons.verification_unavailable;
    const missing=(answer.missing||[]).filter(field=>Object.hasOwn(historyFields,field)).map(field=>t(...historyFields[field]));
    historyStatus.textContent=t(...labels)+(missing.length?' '+missing.join(' · '):'');
  }catch(error){
    if(valid())historyStatus.textContent=error.message;
  }
}));
$('save-practice-position').addEventListener('click',()=>perform(async()=>{
  await api(route+'history',{action:'save',battle_id:current.battle_id,revision:current.revision});
  message(t('この局面を自分の履歴に保存しました。','Saved this position to your history.'));
}));
const selectionPracticeOnEntry=new URLSearchParams(location.hash.slice(1)).has(SAVED_PRACTICE_ENTRY)
  ?null:takeSelectionPracticeTransfer();
// A cached page bypasses loadParties. Retire its live view before the
// snapshot, without closing the server battle or deleting its recovery record.
window.addEventListener('pagehide',event=>{
  seriesPage.abort();
  if(!event.persisted||(current&&!current.best_of_three))return;
  seriesAway=true;
  shell.hidden=true;
  stopBattleClock({reset:true});
  if(current?.best_of_three)clearBattle({preserveSeries:true});
});
window.addEventListener('pageshow',event=>{
  if(!event.persisted)return;
  seriesPage=new AbortController();
  if(!seriesAway)return;
  seriesAway=false;
  render();
  shell.hidden=false;
});
window.addEventListener('hashchange',()=>{
  partyHandoffHash=null;
  // In-page links must not interrupt a battle or in-flight operation.
  if(loaded&&!current&&!busy)focusSavedPractice();
});
perform(()=>loadParties(selectionPracticeOnEntry));
</script></body></html>'''


_ADAPTER = (Path(__file__).resolve().parent / "practice" / "fast-count" / "battle-count.mjs")
HTML = HTML.replace("/*FAST_COUNT_ADAPTER*/",
                    _ADAPTER.read_text(encoding="utf-8").replace("export function createBattleCount(",
                                                                "function createBattleCount("))

_SOUND_ADAPTER = _ADAPTER.with_name("battle-sound.mjs")
HTML = HTML.replace("/*BATTLE_SOUND_ADAPTER*/",
                    _SOUND_ADAPTER.read_text(encoding="utf-8").replace("export function createBattleSound(",
                                                                      "function createBattleSound("))


_FAST_HIT_VISUAL_ADAPTER = _ADAPTER.with_name("fast-hit-visual.mjs")
_FAST_HIT_VISUAL_JS = _FAST_HIT_VISUAL_ADAPTER.read_text(encoding="utf-8").replace(
    "export function selectFastHitVisual(", "function selectFastHitVisual(")
HTML = HTML.replace("/*FAST_HIT_VISUAL_ADAPTER*/",
                    "const selectFastHitVisual=(()=>{\n" + _FAST_HIT_VISUAL_JS +
                    "\nreturn selectFastHitVisual;})();")


_DIAG_ADAPTER = _ADAPTER.parent.parent / "battle-diagnostics.mjs"
try:
    _DIAG_JS = _DIAG_ADAPTER.read_text(encoding="utf-8").replace("export function createBattleDiagnostics(",
                                                                "function createBattleDiagnostics(")
except (OSError, UnicodeError):
    # The practice app is still usable with diagnostics absent.
    _DIAG_JS = ""
HTML = HTML.replace("/*BATTLE_DIAGNOSTICS_ADAPTER*/", _DIAG_JS)


from pvpoke_tactical_learning import PANEL as _LEARNING_PANEL, SCRIPT as _LEARNING_VIEW
HTML = HTML.replace("<!--TACTICAL_LEARNING_PANEL-->", _LEARNING_PANEL).replace(
    "/*TACTICAL_LEARNING_VIEW*/", _LEARNING_VIEW)
