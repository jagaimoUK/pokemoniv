// R01録画振り返り。復元済みのターンだけをターン表として表示する。
const battleVideoTimeline = (() => {
 const prefix = 'video-review-timeline';
 const rates = [0.5, 0.75, 1, 1.25, 1.5, 2];
 const sides = {self: '自分', opponent: '相手'};
 const eventLabels = {shield: 'シールド', switch: '交代', fast_start: '通常技の開始',
  fast_hit: '通常技の命中', fast_cancel: '通常技の取消', result: '試合結果'};
 const resultLabels = {win:'勝ち', loss:'負け', draw:'引き分け', interrupt:'中断', unknown:'不明'};
 // The workspace styles shared section and control elements with ID selectors.
 const surface = ':is(.video-review-timeline,#workspace #tourVideoR01 .video-review-timeline)';
 const css = `
${surface}{--bg:#eeece3;--paper:#f9f8f2;--ink:#39463a;--muted:#626d60;--line:#d3d5c7;--green:#d7e2c9;--green-line:#829a75;--selected:#eee0c7;--accent:#536949;--white:#fffdf8;--clock:52px;--hp:35px;--energy:28px;container-type:inline-size;background:var(--bg);color:var(--ink);color-scheme:light;border:0;border-radius:9px;margin:0;padding:0;width:100%;min-width:0;font:14px/1.55 system-ui,-apple-system,sans-serif;text-align:left}
.video-review-timeline *{box-sizing:border-box}
.video-review-timeline [hidden]{display:none!important}
.video-review-timeline .vr-body{padding:14px 8px 18px;min-width:0}
.video-review-timeline h2,.video-review-timeline h3,${surface} p{color:var(--ink);margin:0}
${surface} p{line-height:inherit}
.video-review-timeline h2{font-size:23px;line-height:1.3;margin:11px 0 2px;font-weight:750}
.video-review-timeline h3{font-size:16px;line-height:1.35;margin:0 0 9px;font-weight:700}
.video-review-timeline button,.video-review-timeline input,.video-review-timeline select{font:inherit;color:var(--ink);margin:0}
.video-review-timeline button{cursor:pointer;border:1px solid var(--line);border-radius:8px;background:var(--paper);padding:9px 11px;min-height:42px;min-width:0;white-space:normal}
.video-review-timeline button:disabled{cursor:default;opacity:.57}
.video-review-timeline :is(button,input,select):focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.video-review-timeline .vr-primary{background:var(--accent);color:#fff;border-color:var(--accent);font-weight:700}
.video-review-timeline small,${surface} .vr-sub{font-size:12px;color:var(--muted)}
.video-review-timeline .vr-nav,.video-review-timeline .vr-header,.video-review-timeline .vr-summary{display:flex;align-items:center;justify-content:space-between;gap:6px}
.video-review-timeline .vr-nav{font-size:12px}
.video-review-timeline .vr-nav button{padding:0;border:0;background:transparent}
${surface} .vr-box{border:1px solid var(--line);border-radius:10px;background:var(--paper);color:var(--ink);padding:13px;margin:12px 0 0;min-width:0}
.video-review-timeline .vr-summary strong{color:var(--ink);font-size:17px}
.video-review-timeline .vr-status-tag{background:var(--selected);border-radius:5px;padding:3px 6px;font-size:11px;flex:none}
.video-review-timeline .vr-progress{appearance:none;display:block;width:100%;height:6px;border:0;border-radius:7px;background:#deded0;overflow:hidden;margin:9px 0 5px}
.video-review-timeline .vr-progress::-webkit-progress-bar{background:#deded0}
.video-review-timeline .vr-progress::-webkit-progress-value{background:#88a079}
.video-review-timeline .vr-progress::-moz-progress-bar{background:#88a079}
.video-review-timeline .vr-header h3{margin:0}
.video-review-timeline .vr-gear{background:transparent;border:0;min-width:44px;padding:0;font-size:22px;line-height:1}
.video-review-timeline .vr-screen{background:linear-gradient(155deg,#3b4a41,#6f8068);border-radius:8px;min-height:120px;display:grid;place-content:center;justify-items:center;color:#fffdf8;text-align:center;padding:12px;margin-top:9px}
.video-review-timeline .vr-screen:has(video:not([hidden])){background:#101721;display:block;padding:0}
.video-review-timeline .vr-screen video{display:block;width:100%;max-height:46vh;border-radius:8px}
.video-review-timeline .vr-screen strong{font-size:24px;font-variant-numeric:tabular-nums}
.video-review-timeline .vr-screen small{color:#e8e8db}
.video-review-timeline .vr-time-line{display:flex;justify-content:space-between;flex-wrap:wrap;gap:3px 8px;margin-top:5px;font-variant-numeric:tabular-nums}
.video-review-timeline .vr-seek{display:flex;align-items:center;gap:8px;margin-top:9px}
.video-review-timeline .vr-seek input{width:100%;min-width:0;min-height:36px;padding:0;border:0;background:transparent;accent-color:var(--accent)}
.video-review-timeline .vr-seek output{flex:none;font-size:12px;font-variant-numeric:tabular-nums}
.video-review-timeline .vr-transport,.video-review-timeline .vr-tabs,.video-review-timeline .vr-footer,.video-review-timeline .vr-dialog-actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px;margin-top:10px}
.video-review-timeline .vr-transport{grid-template-columns:repeat(3,minmax(0,1fr))}
.video-review-timeline .vr-transport button{padding:8px 2px;font-weight:650}
.video-review-timeline .vr-support{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:5px;margin-top:6px}
.video-review-timeline .vr-support label{display:flex;align-items:center;gap:7px;margin:0;font-size:12px}
${surface} .vr-select{border:1px solid var(--line);border-radius:6px;background:var(--white);padding:4px 6px;width:auto;min-height:36px}
${surface} .vr-message{margin-top:8px;color:#426347;font-size:12px}
.video-review-timeline .vr-message:empty{display:none}
.video-review-timeline .vr-moment{display:flex;align-items:center;gap:8px;width:100%;min-height:44px;padding:9px 1px;border:0;border-top:1px solid var(--line);border-radius:0;text-align:left;background:transparent}
.video-review-timeline .vr-moment:first-child{border-top:0}
.video-review-timeline .vr-moment[aria-current=true]{background:#e9eada;border-radius:6px}
.video-review-timeline .vr-moment-time{flex:none;min-width:50px;font-variant-numeric:tabular-nums;font-weight:750}
.video-review-timeline .vr-moment-description{flex:1;min-width:0}
.video-review-timeline .vr-moment-description span,.video-review-timeline .vr-moment-description small{display:block}
.video-review-timeline .vr-attention{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-top:8px;border-left:3px solid #aa874e;padding:8px;background:var(--selected);border-radius:4px}
.video-review-timeline .vr-attention button{flex:none;padding-inline:5px;background:var(--white)}
${surface} .vr-table{padding:8px}
.video-review-timeline .vr-header small{flex:none;font-size:11px}
.video-review-timeline .vr-tabs button[aria-pressed=true],.video-review-timeline .vr-choices button[aria-pressed=true]{background:var(--green);border-color:var(--green-line);font-weight:700}
.video-review-timeline .vr-choices{display:grid;gap:7px;margin:10px 0}
.video-review-timeline .vr-choices button{display:flex;justify-content:space-between;align-items:center;text-align:left;gap:6px}
.video-review-timeline .vr-choices small{flex:none;font-variant-numeric:tabular-nums}
${surface} .vr-match{background:#f0f1ee;border:0;border-radius:6px;padding:3px;margin:8px 0}
.video-review-timeline .vr-grid,.video-review-timeline .vr-match-head,.video-review-timeline .vr-axis-labels,.video-review-timeline .vr-side-labels{display:grid;grid-template-columns:minmax(0,1fr) var(--clock) minmax(0,1fr);gap:0 4px;min-width:0;text-align:center;align-items:stretch}
.video-review-timeline .vr-side-labels{padding:5px 3px 0;font-size:12px;font-weight:700}
.video-review-timeline .vr-match-pin{position:sticky;top:0;z-index:2;background:#f0f1ee}
.video-review-timeline .vr-match-head{align-items:center;padding:6px 2px;border:1px solid var(--line);border-top:2px solid var(--accent);border-radius:5px 5px 0 0;font-size:12px;font-weight:700}
.video-review-timeline .vr-match-name{font-size:11px;color:var(--accent)}
${surface} .vr-match-state{padding:3px 2px;font-size:11px;color:var(--muted);overflow-wrap:anywhere}
.video-review-timeline .vr-axis-labels{align-items:center;margin-top:2px;min-height:25px;font-size:11px;font-weight:650}
.video-review-timeline .vr-axis-labels>span{font-size:10px;color:var(--muted)}
.video-review-timeline .vr-cells{display:grid;grid-template-columns:var(--hp) var(--energy) minmax(0,1fr);gap:0 1px;min-width:0;text-align:center;align-items:center}
.video-review-timeline .vr-cells.vr-opponent{grid-template-columns:minmax(0,1fr) var(--energy) var(--hp)}
.video-review-timeline .vr-grid{grid-auto-rows:minmax(42px,auto)}
.video-review-timeline .vr-time-button{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;grid-column:2;border:0;border-bottom:1px solid var(--line);border-radius:0;background:transparent;padding:4px 1px;color:var(--ink);font-size:11px;line-height:1.15;font-weight:500;font-variant-numeric:tabular-nums;white-space:nowrap}
.video-review-timeline .vr-time-button strong{font-size:12px;font-weight:700}
.video-review-timeline .vr-time-button[data-playing],.video-review-timeline:not([data-playing]) .vr-time-button[aria-current=true]{background:var(--selected);border-radius:4px;border-bottom-color:transparent}
.video-review-timeline .vr-lane{display:grid;align-items:stretch;grid-auto-rows:minmax(0,1fr);min-width:0}
.video-review-timeline .vr-action{background:#e8eadf;min-width:0;padding:2px 1px}
.video-review-timeline .vr-action.vr-action-first{border-radius:6px 6px 0 0;margin-top:1px}
.video-review-timeline .vr-action.vr-action-last{border-bottom-left-radius:6px;border-bottom-right-radius:6px;margin-bottom:1px}
.video-review-timeline .vr-action.vr-opponent{background:#e5e0d2}
.video-review-timeline .vr-action.vr-charge{background:#c9dcbb}
.video-review-timeline .vr-action.vr-switch{background:#d8dce6}
.video-review-timeline .vr-action.vr-unknown{background:var(--selected)}
.video-review-timeline .vr-move{grid-column:3;font-size:12px;line-height:1.25;font-weight:550;overflow-wrap:anywhere;padding:2px 0;min-width:0}
.video-review-timeline .vr-opponent .vr-move{grid-column:1}
.video-review-timeline .vr-move small{display:block;color:inherit;font-size:10px;font-weight:400}
.video-review-timeline .vr-action>.vr-move,.video-review-timeline .vr-metrics{grid-row:1}
.video-review-timeline .vr-metrics{display:grid;justify-items:center;gap:3px;grid-column:1;min-width:0}
.video-review-timeline .vr-metrics.vr-e{grid-column:2}
.video-review-timeline .vr-opponent .vr-metrics.vr-hp{grid-column:3}
.video-review-timeline .vr-metric{display:flex;flex-direction:column;align-items:center;justify-content:center;min-width:0;line-height:1.15;font-size:11px;font-weight:650;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.video-review-timeline .vr-hp .vr-metric{white-space:nowrap}
.video-review-timeline .vr-metric small{font-size:9px;font-weight:500;color:var(--ink)}
.video-review-timeline .vr-observation{align-self:stretch;display:grid;align-content:center;gap:2px;margin:1px 0;padding:2px 4px;border-radius:6px;font-size:11px;background:#e8eadf;overflow-wrap:anywhere}
.video-review-timeline .vr-observation.vr-opponent{background:#e5e0d2}
.video-review-timeline .vr-footer{margin:0;background:#f5f4eb;border-top:1px solid var(--line);padding:8px 8px calc(8px + env(safe-area-inset-bottom));border-radius:0 0 9px 9px}
.video-review-timeline dialog{border:1px solid var(--line);background:var(--paper);color:var(--ink);border-radius:12px;width:calc(100% - 28px);max-width:520px;padding:17px;margin:auto;min-width:0}
.video-review-timeline dialog.vr-model-inspector{overflow-wrap:anywhere}
.video-review-timeline .vr-model-inspector .vr-decision-section{margin:10px 0;border-top:1px solid var(--line);padding-top:8px}
.video-review-timeline .vr-model-inspector h4{font-size:13px;font-weight:650;margin:0 0 4px}
.video-review-timeline .vr-model-inspector .vr-decision-section p{margin:2px 0}
.video-review-timeline .vr-model-inspector>button{margin-top:8px}
.video-review-timeline dialog::backdrop{background:#29312999}
.video-review-timeline .vr-setting-row{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:12px 0;border-bottom:1px solid var(--line)}
.video-review-timeline dialog input{width:78px;min-height:42px;background:var(--white);border:1px solid var(--line);border-radius:6px;padding:4px 8px;text-align:right;font-size:16px}
${surface} .vr-form-error{font-size:12px;color:#875327;margin:8px 0 0}
.video-review-timeline .vr-form-error:empty{display:none}

/* H3 adopted static mock: local variable font candidate, verified actual platform font still required. */
.video-review-timeline :is(.vr-match-head,.vr-side-labels,.vr-axis-labels,.vr-action,.vr-time-button){font-family:"R01 Review JP","Noto Sans JP",system-ui,-apple-system,sans-serif;font-synthesis:none}
.video-review-timeline :is(.vr-match-head,.vr-side-labels,.vr-axis-labels){font-weight:400}
.video-review-timeline .vr-known-turn{min-height:34px;padding:3px 1px;gap:0;font-weight:400}
.video-review-timeline .vr-known-turn strong{font-weight:400}
.video-review-timeline .vr-known-turn:not(.vr-source-unknown)>span{display:none}
.video-review-timeline .vr-turn-grid{grid-auto-rows:minmax(34px,auto)}
.video-review-timeline .vr-move{font-weight:350}
.video-review-timeline .vr-metric{font-weight:400}
.video-review-timeline .vr-metrics.vr-e .vr-metric{color:#19241a;font-weight:400}
.video-review-timeline .vr-move small.vr-state-change{color:#4b584c;font-weight:400}
.video-review-timeline .vr-action{position:relative}
.video-review-timeline .vr-action::before,.video-review-timeline .vr-action::after{content:"";position:absolute;top:4px;bottom:4px;width:1px;background:var(--line);pointer-events:none;opacity:.65}
.video-review-timeline .vr-action::before{left:var(--hp)}
.video-review-timeline .vr-action::after{left:calc(var(--hp) + var(--energy) + 1px)}
.video-review-timeline .vr-action.vr-opponent::before{left:auto;right:var(--hp)}
.video-review-timeline .vr-action.vr-opponent::after{left:auto;right:calc(var(--hp) + var(--energy) + 1px)}

@container (min-width:520px){.video-review-timeline .vr-table{--clock:58px;--hp:45px;--energy:42px}.video-review-timeline .vr-move{font-size:13px}.video-review-timeline .vr-metric{font-size:12px}}
@container (max-width:350px){${surface} .vr-table{--clock:45px;--hp:33px;--energy:25px}${surface} .vr-box{padding:10px}${surface} .vr-box.vr-table{padding:5px}${surface} .vr-match{padding:2px}.video-review-timeline .vr-move{font-size:11px}.video-review-timeline .vr-table .vr-header h3{font-size:14px}}
@container (max-width:250px){
 .video-review-timeline .vr-body{padding-inline:3px}
 ${surface} .vr-box.vr-table{--energy:21px;padding-inline:2px}
 ${surface} .vr-match{padding-inline:1px}
 .video-review-timeline :is(.vr-grid,.vr-match-head,.vr-axis-labels,.vr-side-labels){column-gap:2px}
}
`;

 function element(tag, classes, text) {
  const node = document.createElement(tag);
  if (classes) node.className = classes;
  if (text != null) node.textContent = text;
  return node;
 }

 function button(text, action, classes) {
  const node = element('button', classes, text);
  node.type = 'button';
  node.onclick = action;
  return node;
 }

 function section(title, classes = '') {
  const box = element('section', 'vr-box ' + classes);
  box.append(element('h3', '', title));
  return box;
 }

 function stamp(us, decimals = true) {
  const tenths = Math.floor(Math.max(0, us) / 100000);
  const pad = value => String(value).padStart(2, '0');
  const minutes = Math.floor(tenths / 600);
  const time = (decimals ? pad(minutes) : minutes) + ':' + pad(Math.floor(tenths / 10) % 60);
  return decimals ? time + '.' + tenths % 10 : time;
 }

 function limits(doc) {
  if (!doc?.points?.length) return null;
  const offset = doc.stream?.offset_us ?? 0;
  const start = doc.clock[3] + offset;
  const end = (doc.stream?.end_us ?? (doc.clock[3] + doc.points.at(-1)[2] + 1)) + offset;
  return {start, end, offset};
 }

 function valueText(value) {
  if (Array.isArray(value)) return value[0] === value[1] ? String(value[0]) : value.join('〜');
  return value == null ? '' : String(value);
 }

 function correctedEnergy(energy) {
  return energy === null ? 'E 不明（修正）' : 'E ' + valueText(energy) + '（修正）';
 }

 function knownEnergy(value) {
  return (Array.isArray(value) ? value.length === 2 && value[0] <= value[1] && value.every(knownEnergy) :
   Number.isInteger(value) && value >= 0 && value <= 100);
 }

 function speedSelect(label) {
  const select = element('select', 'vr-select');
  select.setAttribute('aria-label', label);
  for (const rate of rates) select.add(new Option(rate + '×', String(rate)));
  select.value = '1';
  return select;
 }

 function numberInput(label, min, max) {
  const input = element('input');
  input.type = 'number';
  input.step = '1';
  input.min = String(min);
  input.max = String(max);
  input.inputMode = 'numeric';
  input.setAttribute('aria-label', label);
  return input;
 }

 function formRow(label, input, suffix) {
  const row = element('label', 'vr-setting-row');
  const control = element('span');
  control.append(input, suffix);
  row.append(element('span', '', label), control);
  return row;
 }

 function statusNode(classes) {
  const status = element('p', classes);
  status.setAttribute('role', 'status');
  return status;
 }

 function viewRows(doc, rows) {
  if (rows?.turns?.length) return rows;
  const range = limits(doc);
  const at = index => range.start + doc.points[index][2];
  return {
   observations: doc.points.map((point, index) => ({sourceUs: at(index), point,
    events: doc.events.filter(event => event[0] === index)})),
   moments: rows?.moments ?? doc.events.flatMap(([index, side, kind]) => {
    if (!['shield', 'switch'].includes(kind) && side !== 'result') return [];
    return [{id: side + ':' + kind + ':' + index, sourceUs: at(index),
     title: side === 'result' ? '試合結果：' + resultLabels[kind] : sides[side] + 'の' + eventLabels[kind]}];
   }),
   checks: rows?.checks ?? [],
  };
 }

 function nearestAt(list, us) {
  return list.filter(row => Number.isSafeInteger(row.sourceUs)).reduce((best, row) =>
   !best || Math.abs(row.sourceUs - us) < Math.abs(best.sourceUs - us) ? row : best, undefined);
 }

 function pointMetrics(slice, points) {
  const hpValues = element('div', 'vr-metrics vr-hp');
  const energyValues = element('div', 'vr-metrics vr-e');
  for (const point of points) {
   if (Number.isFinite(point.hpPercent) && point.hpPercent >= 0 && point.hpPercent <= 100) {
    const hp = element('span', 'vr-metric vr-hp', point.hpPercent + '%');
    hp.setAttribute('aria-label', 'HP ' + point.hpPercent + '%');
    hpValues.append(hp);
   }
   if (knownEnergy(point.energy)) {
    const energy = element('span', 'vr-metric vr-e', valueText(point.energy));
    const kind = point.energyStatus === 'corrected' ? '修正' : point.energyStatus === 'observed' ? '' : '推定';
    if (kind) energy.append(element('small', '', kind));
    energy.setAttribute('aria-label', 'E ' + valueText(point.energy) + ' ' + kind);
    energyValues.append(energy);
   }
  }
  if (hpValues.childElementCount) slice.append(hpValues);
  if (energyValues.childElementCount) slice.append(energyValues);
 }

 function actionSlice(action, turn, head, tail, labelTurn) {
  const node = element('div', ['vr-action', 'vr-cells', 'vr-' + action.side, 'vr-' + action.kind,
   turn === head ? 'vr-action-first' : '', turn === tail ? 'vr-action-last' : ''].join(' '));
  node.dataset.action = action.id;
  const points = (action.points ?? []).filter(point => point.turn === turn);
  if (turn === labelTurn) {
   const label = element('div', 'vr-move', action.label);
   if (action.note) label.append(element('small', /^(?:攻撃|防御)[↑↓]$/.test(action.note) ? 'vr-state-change' : '', action.note));
   node.append(label);
  }
  pointMetrics(node, points);
  return node;
 }

 function place(node, row, column) {
  node.style.gridRow = String(row);
  node.style.gridColumn = String(column);
  return node;
 }

 function timeButton(row, jump, mode='recording') {
  const item = button('', () => jump(row), 'vr-time-button');
  if (row.turn != null) { item.classList.add('vr-known-turn'); item.append(element('strong', '', 'T' + row.turn)); }
  item.append(element('span', '', mode==='model'?stamp(row.modelUs):row.sourceUs == null ? '—' : stamp(row.sourceUs)));
  if(mode==='model'){item.setAttribute('aria-label','T'+row.turn+' 計算経過 '+stamp(row.modelUs));return item;}
  if (row.sourceUs == null) { if(row.turn!=null)item.classList.add('vr-source-unknown'); item.setAttribute('aria-label', 'T' + row.turn + ' 元時刻不明'); }
  else { item.title = '元時刻 ' + (row.sourceUs / 1000000).toFixed(6) + '秒'; if(row.turn!=null) item.setAttribute('aria-label','T'+row.turn+' '+item.title); }
  return item;
 }

  function newAxisLabels(axisTitle = '元時刻') {
   const labels = element('div', 'vr-axis-labels');
   const left = element('div', 'vr-cells');
   const right = element('div', 'vr-cells vr-opponent');
   for (const label of ['HP','E','技']) left.append(element('span', '', label));
   for (const label of ['技','E','HP']) right.append(element('span', '', label));
   labels.append(left, element('span', '', axisTitle), right);
   return labels;
  }

  function matchupGroups(view) {
   const groups = [];
   for (const row of view.turns ?? []) {
    const previous = groups.at(-1);
    if (previous && previous.id === row.matchupId) previous.turns.push(row);
    else groups.push({id:row.matchupId, details:view.matchups?.find(item => item.id === row.matchupId), turns:[row]});
   }
   return groups;
  }

  // Choose the final actually displayed turn without moving input/impact data.
  // A single-matchup filter preserves a label at its visible tail if an action
  // continues into another matchup. Full view renders the name only once at
  // the final visible turn; note/metrics remain tied to original action data.
  function labelTurnFor(action, allTurns, groupTurns, filtered = false) {
   const scope=filtered?groupTurns:allTurns;
   const last=scope.filter(row=>row.turn>=action.startTurn&&row.turn<=action.endTurn).at(-1)?.turn??null;
   return groupTurns.some(row=>row.turn===last)?last:null;
  }
  function renderMatchup(view, group, number, displayLabels, rememberTime, axisTitle = '元時刻', filtered = false) {
   const details = group.details;
   const fragment = element('section', 'vr-match');
   const sticky = element('div', 'vr-match-pin');
   const names = element('div', 'vr-match-head');
   const own = element('span', '', details?.self ?? '自分');
   const opponent = element('span', '', details?.opponent ?? '相手');
   names.append(own, element('span', 'vr-match-name', '対面' + number), opponent);
   sticky.append(names, newAxisLabels(axisTitle==='元時刻'?'ターン':'経過'));
   fragment.append(sticky);
   if (details?.startText) fragment.append(element('p', 'vr-match-state', '開始　' + details.startText));
   const grid = element('div', 'vr-grid vr-turn-grid');
   const actions = view.actions ?? [];
   const first = group.turns[0].turn;
   const last = group.turns.at(-1).turn;
   const localActions = actions.filter(action => action.endTurn >= first && action.startTurn <= last).map(action => {
    const head = Math.max(action.startTurn, first);
    const tail = Math.min(action.endTurn, last);
    const label = displayLabels.has(action.id) ? null : labelTurnFor(action, view.turns, group.turns, filtered);
    if(label!==null) displayLabels.add(action.id);
    return {action, head, tail, label};
   });
   group.turns.forEach((row, index) => {
    rememberTime(grid, row, index);
    Object.keys(sides).forEach((side, sideIndex) => {
     const lane = element('div', 'vr-lane');
     for (const {action, head, tail, label} of localActions) {
      if (action.side !== side || row.turn < head || row.turn > tail) continue;
      lane.append(actionSlice(action, row.turn, head, tail, label));
     }
     if (lane.childElementCount) grid.append(place(lane, index + 1, sideIndex ? 3 : 1));
    });
   });
   fragment.append(grid);
   if (details?.endText) fragment.append(element('p', 'vr-match-state', '終了　' + details.endText));
   return fragment;
  }


 // Presentation-only decision details. The provider must be the existing trusted
 // model/run evidence adapter; raw recording JSON is never a CPU-reason source.
 function normalizeDecisionDetails(value, row, mode) {
  const text = (x, cap=180) => typeof x==='string' ? x.slice(0,cap) : null;
  const int = x => Number.isSafeInteger(x) && x>=0 ? x : null;
  const result={turn:int(row?.turn),sourceUs:mode==='recording'?int(row?.sourceUs):null,
   modelUs:mode==='model'?int(row?.modelUs):null,mode,decisions:[],hits:[],notes:[]};
  if (mode!=='model' || !value || value.turn!==result.turn) return result;
  for(const d of (Array.isArray(value.decisions)?value.decisions:[]).slice(0,24)) {
   if(!d || !['self','opponent'].includes(d.side) || int(d.decisionId)===null || !text(d.action)) continue;
   // An actual reason must be explicitly bound to this decision and side by the
   // trusted producer. This UI check is not authentication or approval.
   const r=d.recordedReason;
   const reason=r?.status==='verified_recorded'&&r.decisionId===d.decisionId&&r.side===d.side&&text(r.evidenceRef)&&text(r.text)?text(r.text):null;
   const candidates=(Array.isArray(d.candidates)?d.candidates:[]).slice(0,12).flatMap(c=>{
    if(!c||!text(c.action)||!['selected','legal','energy_short','illegal','not_equipped','unknown'].includes(c.legality))return [];
    const v=c.counterfactual;
    const outcome=['selected','legal'].includes(c.legality)&&v?.status==='verified_same_conditions'&&v.decisionId===d.decisionId&&v.action===c.action&&text(v.evidenceRef)&&['win','loss','draw','unknown'].includes(v.outcome)?v.outcome:null;
    return [{action:text(c.action),legality:c.legality,energyCost:int(c.energyCost),noShield:int(c.noShield),outcome}];
   });
   result.decisions.push({decisionId:d.decisionId,originalTurn:int(d.originalTurn),side:d.side,action:text(d.action),startEnergy:int(d.startEnergy),reason,candidates});
  }
  for(const h of (Array.isArray(value.hits)?value.hits:[]).slice(0,32)){
   if(!h||int(h.decisionId)===null||!text(h.move)||(int(h.eventId)===null&&h.status!=='unknown'))continue;
   const pre=int(h.pre),post=int(h.post),loss=int(h.loss);
   const verified=h.status==='verified_event'&&int(h.eventId)!==null&&pre!==null&&post!==null&&loss!==null&&pre-post===loss&&text(h.target);
   result.hits.push({eventId:int(h.eventId),decisionId:h.decisionId,originalTurn:int(h.originalTurn),move:text(h.move),target:verified?text(h.target):null,
    pre:verified?pre:null,post:verified?post:null,loss:verified?loss:null,noShield:verified?int(h.noShield):null,shielded:verified&&typeof h.shielded==='boolean'?h.shielded:null});
  }
  result.notes=(Array.isArray(value.notes)?value.notes:[]).slice(0,8).map(x=>text(x)).filter(Boolean);
  return result;
 }
 const legalLabels={selected:'選択',legal:'選択可能',energy_short:'E不足',illegal:'行動不可',not_equipped:'未装備',unknown:'合法性不明'};
 function decisionSummary(detail) {
  if(detail.mode==='recording')return ['映像の観測・条件付き復元です。実CPUの判断理由・別行動の勝敗は未確認です。'];
  const reasons=detail.decisions.filter(d=>d.reason!==null).map(d=>sides[d.side]+'：'+d.reason);
  return [...(detail.decisions.length?[]:['実入力は未確認']),
   ...(reasons.length?['記録された理由 '+reasons.join(' ／ '),...(reasons.length<detail.decisions.length?['他の判断理由は未記録。']:[])]:['CPUの内部判断理由は未記録。']),
   ...(detail.decisions.some(d=>d.candidates.length)?[detail.decisions.some(d=>d.candidates.some(c=>c.outcome!==null))?'候補の勝敗は同条件試算。実戦の最善手とは限りません。':'候補の威力は条件付き無盾計算。別行動の勝敗は未検証。']:[])];
 }
 function decisionDialog(root) {
  const box=element('dialog');box.setAttribute('aria-label','行動理由・比較');
  const title=element('h3'), body=element('div');
  const close=button('閉じる',()=>box.close());box.append(title,body,close);root.append(box);
  const open=(row,value,mode)=>{
   const d=normalizeDecisionDetails(value,row,mode);title.textContent='T'+(d.turn??'不明')+' 行動理由・比較';
   box.className=d.mode==='model'?'vr-model-inspector':'';
   body.replaceChildren(...decisionSummary(d).map(x=>element('p','',x)));
   if(d.mode==='recording')body.append(element('p','vr-sub',d.sourceUs===null?'元時刻は不明です。':'元時刻 '+stamp(d.sourceUs)+'（再生位置は通常のT選択と同じ）'));
   else if(d.decisions.length||d.hits.length||d.notes.length) {
    const extra=element('section','vr-decision-section');
    for(const decision of d.decisions){
     extra.append(element('h4','', '決定 '+decision.decisionId+(decision.originalTurn!==null&&decision.originalTurn!==d.turn?'（元記録T'+decision.originalTurn+'）':'')+' '+sides[decision.side]+' '+decision.action+(decision.startEnergy===null?'':'（開始E '+decision.startEnergy+'）')));
     for(const c of decision.candidates)extra.append(element('p','',c.action+'：'+legalLabels[c.legality]+(c.energyCost===null?'':'／必要E '+c.energyCost)+'／無盾 '+(c.noShield??'不明')+(c.outcome===null?'':'／同条件試算 '+({win:'勝利',loss:'敗北',draw:'引分',unknown:'不明'})[c.outcome])));
    }
    if(d.hits.length)extra.append(element('h4','','命中・被害'));
    for(const h of d.hits)extra.append(element('p','', 'イベント '+(h.eventId??'不明')+(h.originalTurn!==null&&h.originalTurn!==d.turn?'（元記録T'+h.originalTurn+'）':'')+' '+h.move+'：'+(h.loss===null?'命中別の被害不明':h.target+' HP '+h.pre+'→'+h.post+'（実減'+h.loss+'） 無盾 '+(h.noShield??'不明')+(h.shielded?'・盾':''))));
    for(const note of d.notes)extra.append(element('p','vr-sub',note));
    body.append(extra);
   }
   if(box.open)box.close();box.showModal();
  };
  return {open,close:()=>{if(box.open)box.close();}};
 }
 // For a validated complete model turn grid only. It has no media API, source PTS,
 // recorder or game save entry; reuse the actual adopted R01 grid/CSS.
 function mountModelTimeline(host, view, getDetails) {
  if(!view||!Array.isArray(view.turns)||!view.turns.length||view.turns.some((r,i)=>!Number.isSafeInteger(r.turn)||r.turn<1||i&&r.turn!==view.turns[i-1].turn+1||r.sourceUs!=null||!Number.isSafeInteger(r.modelUs)))throw Error('model turn ledger');
  const root=element('section',prefix);root.setAttribute('aria-label','計算対戦のタイムテーブル');
  const body=element('div','vr-body'),table=section('試合のタイムテーブル','vr-table');
  const heading=element('p','vr-sub','計算結果・元録画なし');
  const tabs=element('div','vr-tabs'),all=button('試合全体',()=>{only=null;draw()}),match=button('対面別',()=>{only=selected.matchupId;draw()});tabs.append(all,match);
  const choices=element('div','vr-choices'),list=element('div');table.append(heading,tabs,choices,list);body.append(table);root.append(element('style','',css),body);host.append(root);
  const inspector=decisionDialog(root),groups=matchupGroups(view);let selected=view.turns[0],only=null;
  function choose(row){selected=row;for(const b of list.querySelectorAll('.vr-time-button'))b.toggleAttribute('aria-current',false);list.querySelector('[data-model-turn="'+row.turn+'"]')?.setAttribute('aria-current','true');inspector.open(row,getDetails?.(row),'model');}
  function draw(){all.setAttribute('aria-pressed',String(only===null));match.setAttribute('aria-pressed',String(only!==null));choices.hidden=only===null;
   choices.replaceChildren(...groups.map((group,i)=>button((i+1)+' '+(group.details?.self??'自分')+' × '+(group.details?.opponent??'相手'),()=>{only=group.id;draw()})));
   const labels=new Set();list.replaceChildren(...groups.flatMap((group,i)=>only===null||only===group.id?[renderMatchup(view,group,i+1,labels,(grid,row,index)=>{
    const t=timeButton(row,choose,'model');t.dataset.modelTurn=String(row.turn);if(row.turn===selected.turn)t.setAttribute('aria-current','true');grid.append(place(t,index+1,2));
   },'計算経過',only!==null)]:[]));
  }
  draw();return {destroy(){inspector.close();root.remove();}};
 }
 function mount(host, {media, onBack, onSeek, onEdit, onPractice, onBookmark, inspectRecordingTurns=false} = {}) {
  const root = element('section', prefix);
  root.setAttribute('aria-label', '録画分析');
  root.hidden = true;
  const style = element('style', '', css);
  const body = element('div', 'vr-body');
  const nav = element('div', 'vr-nav');
  const back = button('‹ 試合へ戻る', () => onBack?.());
  back.hidden = !onBack;
  const title = element('h2', '', '録画を振り返る');
  const metadata = element('p', 'vr-sub');
  nav.append(back);
  const summary = element('section', 'vr-box');
  const summaryTop = element('div', 'vr-summary');
  const stateCaption = element('strong');
  const checksCount = element('span', 'vr-status-tag');
  const result = element('p', 'vr-sub');
  const progress = element('progress', 'vr-progress');
  progress.max = 100;
  progress.setAttribute('aria-label', '分析の進み具合');
  summaryTop.append(stateCaption, checksCount);
  summary.append(summaryTop, result, progress);

  const player = element('section', 'vr-box');
  const playerHead = element('div', 'vr-header');
  const gear = button('⚙', openSettings, 'vr-gear');
  gear.setAttribute('aria-label', '録画の設定');
  playerHead.append(element('h3', '', '録画'), gear);
  const screen = element('div', 'vr-screen');
  const emptyTime = element('strong');
  const noMedia = element('small', '', '元動画を開くと映像を確認できます。');
  screen.append(emptyTime, noMedia);
  const priorMedia = media && {parent:media.parentNode, sibling:media.nextSibling, controls:media.controls};
  if (media) {
   media.controls = false;
   screen.prepend(media);
  }
  const timeLine = element('div', 'vr-time-line');
  const originalTime = element('small');
  const selectedTime = element('small');
  timeLine.append(originalTime, selectedTime);
  const seekRow = element('div', 'vr-seek');
  const elapsed = element('output');
  const duration = element('output');
  const slider = element('input');
  slider.type = 'range';
  slider.step = '1';
  slider.setAttribute('aria-label', '録画の再生位置');
  slider.oninput = () => seek({sourceUs:Number(slider.value)});
  seekRow.append(elapsed, slider, duration);
  const transport = element('div', 'vr-transport');
  const rewind = button('', () => skip(-settings.rewind));
  const play = button('▶ 再生', toggleMedia);
  const advance = button('', () => skip(settings.advance));
  transport.append(rewind, play, advance);
  const support = element('div', 'vr-support');
  const ratesControl = element('label', '', '再生速度');
  const speed = speedSelect('再生速度');
  ratesControl.append(speed);
  speed.onchange = () => { if (media) media.playbackRate = Number(speed.value); };
  const mark = button('☆ 場面を記録', toggleMark);
  support.append(ratesControl, mark);
  const playbackMessage = statusNode('vr-message');
  player.append(playerHead, screen, timeLine, seekRow, transport, support, playbackMessage);

  const moments = section('まず見返したい場面');
  const momentList = element('div');
  const checkList = element('div');
  moments.append(momentList, checkList);

  const table = element('section', 'vr-box vr-table');
  const tableHead = element('div', 'vr-header');
  const axisCaption = element('small');
  tableHead.append(element('h3', '', '試合のタイムテーブル'), axisCaption);
  const tabs = element('div', 'vr-tabs');
  const all = button('試合全体', () => changeFilter(false));
  const match = button('対面別', () => changeFilter(true));
  tabs.append(all, match);
  const choices = element('div', 'vr-choices');
  const sideLabels = element('div', 'vr-side-labels');
  sideLabels.append(element('span', '', '自分の行動'), element('span'), element('span', '', '相手の行動'));
  const list = element('div');
  table.append(tableHead, tabs, choices, sideLabels, list);

  const training = section('分析から練習へ');
  const trainingDescription = element('p', 'vr-sub');
  const trainingMessage = statusNode('vr-message');
  training.append(trainingDescription, trainingMessage);
  const footer = element('div', 'vr-footer');
  const toVideo = button('録画へ戻る', () => player.scrollIntoView({block:'nearest'}));
  const practice = button('この局面を練習', train, 'vr-primary');
  footer.append(toVideo, practice);

  const playerSettings = element('dialog');
  playerSettings.setAttribute('aria-label', '録画の設定');
  const rewindValue = numberInput('戻る秒数', 1, 120);
  const advanceValue = numberInput('進む秒数', 1, 120);
  const settingsError = statusNode('vr-form-error');
  const settingsActions = element('div', 'vr-dialog-actions');
  settingsActions.append(button('取消', () => playerSettings.close()), button('適用', applySettings, 'vr-primary'));
  playerSettings.append(element('h3', '', '録画の設定'), formRow('戻る時間', rewindValue, ' 秒'),
   formRow('進む時間', advanceValue, ' 秒'), settingsError, settingsActions);

  const editor = element('dialog');
  editor.setAttribute('aria-label', '確認・修正');
  const editTitle = element('h3');
  const editDetail = element('p', 'vr-sub');
  const energyValue = numberInput('ゲージ残量（0〜100）', 0, 100);
  energyValue.placeholder = '不明';
  const editError = statusNode('vr-form-error');
  const editActions = element('div', 'vr-dialog-actions');
  const saveEdit = button('修正を保存', applyEdit, 'vr-primary');
  editActions.append(button('取消', () => editor.close()), saveEdit);
  editor.append(editTitle, editDetail, formRow('ゲージ残量', energyValue, ''), editError, editActions);
  editor.addEventListener('close', () => { editTarget = null; });

  body.append(nav, title, metadata, summary, player, moments, table, training);
  root.append(style, body, footer, playerSettings, editor);
  host.append(root);
  const reasonInspector=inspectRecordingTurns?decisionDialog(root):null;
  let state = {}, view = null, range = null, selected = null, currentUs = null;
  let mediaUs = null, byMatch = false, matchupId = null, marks = [], editing = false, editTarget = null;
  let playingControl = null, timedRows = [];
  function paintPlayhead(position) {
   // Only real source timestamps may drive a highlight. Playback never
   // changes the selected practice point, scroll, or the table structure.
   let current = null;
   if (mediaAvailable() && !media.paused && !media.seeking) {
    let low = 0, high = timedRows.length;
    while (low < high) {
     const middle = (low + high) >>> 1;
     if (timedRows[middle][1].sourceUs <= position) low = middle + 1;
     else high = middle;
    }
    const prior = timedRows[low - 1];
    const next = timedRows[low];
    if (prior && (position === prior[1].sourceUs || (next &&
     (prior[1].turn == null || prior[1].turn + 1 === next[1].turn)))) current = prior[0];
   }
   if (current === playingControl) return;
   playingControl?.removeAttribute('data-playing');
   playingControl = current;
   playingControl?.setAttribute('data-playing','');
   root.toggleAttribute('data-playing', !!playingControl);
  }
  let timeButtons = [], momentButtons = [], editButtons = [], playbackTimer;
  let selectionPainted = null;
  let settings = {rewind:5, advance:10};

  function refreshSettings() {
   rewind.textContent = '↶ ' + settings.rewind + '秒';
   rewind.setAttribute('aria-label', settings.rewind + '秒戻る');
   advance.textContent = settings.advance + '秒 ↷';
   advance.setAttribute('aria-label', settings.advance + '秒進む');
  }

  function openSettings() {
   rewindValue.value = String(settings.rewind);
   advanceValue.value = String(settings.advance);
   settingsError.textContent = '';
   playerSettings.showModal();
  }

  function applySettings() {
   if (![rewindValue, advanceValue].every(input => input.value && input.validity.valid)) {
    settingsError.textContent = '戻る時間と進む時間を1〜120の整数で入力してください。';
    return;
   }
   settings = {rewind:rewindValue.valueAsNumber, advance:advanceValue.valueAsNumber};
   refreshSettings();
   playerSettings.close();
  }

  function openEdit(check) {
   if (state.busy || !state.canEdit || !onEdit) return;
   seek(check);
   editTarget = check;
   editTitle.textContent = stamp(check.sourceUs) + ' の確認・修正';
   editDetail.textContent = sides[check.side] + '。' + (check.detail ?? '');
   energyValue.value = Number.isInteger(check.energy) ? String(check.energy) : '';
   editError.textContent = '';
   editor.showModal();
  }

  async function applyEdit() {
   if (editing || !editTarget || !state.canEdit || state.busy) return;
   if (!energyValue.validity.valid) {
    editError.textContent = 'ゲージ残量を0〜100の整数で入力してください。不明の場合は空欄にします。';
    return;
   }
   const target = editTarget;
   editing = saveEdit.disabled = true;
   try {
    const choice = selectionAt(target);
    const saved = await onEdit({...choice, side:target.side, energy:energyValue.value === '' ? null : energyValue.valueAsNumber});
    if (editTarget === target) {
     if (saved === false) editError.textContent = '修正を保存できません。入力を残しています。';
     else editor.close();
    }
   } catch {
    if (editTarget === target) editError.textContent = '修正を保存できません。入力を残しています。';
   } finally {
    editing = saveEdit.disabled = false;
   }
  }

  function selectionAt(row) {
   const exact = view?.turns?.find(turn => turn.sourceUs === row.sourceUs);
   const moment = view?.moments?.find(moment => moment.sourceUs === row.sourceUs);
   return {sourceUs:row.sourceUs, turn:row.turn ?? exact?.turn ?? null, momentId:row.id ?? moment?.id ?? null};
  }

  function mediaAvailable() {
   return !!(media && state.mediaReady && !media.hidden && media.readyState && range);
  }

  function playbackEnd() {
   return Math.min(range.end, Math.round(media.duration * 1000000) + range.offset);
  }

  function canTrain(choice) {
   return !!(onPractice && !state.busy && Number.isSafeInteger(choice?.sourceUs) &&
    (typeof state.canPractice === 'function' ? state.canPractice(choice) : state.canPractice));
  }

  function paintPosition() {
   if (!range) return;
   const here = mediaAvailable() ? mediaUs ?? currentUs : currentUs;
   const position = here ?? range.start;
   originalTime.textContent = '元時刻 ' + stamp(position);
   emptyTime.textContent = stamp(position);
   slider.value = String(position);
   slider.setAttribute('aria-valuetext', stamp(position));
   elapsed.textContent = stamp(position - range.start, false);
   paintPlayhead(position);
   const marked = marks.includes(position);
   mark.textContent = marked ? '★ 場面の記録を外す' : '☆ 場面を記録';
   mark.setAttribute('aria-pressed', String(marked));
   if (selectionPainted === selected) return;
   selectionPainted = selected;
   const focusUs = selected?.sourceUs === state.sourceUs ? state.focusUs ?? selected.sourceUs : selected?.sourceUs;
   const focusTurn = selected?.turn ?? view?.turns?.find(row=>row.sourceUs===focusUs)?.turn;
   selectedTime.textContent = focusTurn == null ? '' : '選択 T' + focusTurn;
   for (const [control, row] of timeButtons) {
    const chosen = focusTurn != null ? row.turn === focusTurn :
     row.sourceUs != null && row.sourceUs === focusUs;
    control.toggleAttribute('aria-current', false);
    if (chosen) control.setAttribute('aria-current', 'true');
   }
   for (const [control, moment] of momentButtons) {
    control.toggleAttribute('aria-current', false);
    if (selected?.sourceUs === moment.sourceUs) control.setAttribute('aria-current', 'true');
   }
   const choice = selected ? selectionAt(selected) : null;
   practice.disabled = !canTrain(choice);
   trainingDescription.textContent = practice.disabled ? '再戦の条件がそろった場面で練習できます。' :
    '選んだ場面から、居座り・交代・シールドの使い方を練習できます。';
  }

  function paintControls() {
   const playable = mediaAvailable() && !state.busy;
   for (const control of [play, speed]) control.disabled = !playable;
   for (const control of [slider, rewind, advance, mark]) control.disabled = !!state.busy;
   for (const control of editButtons) control.disabled = !onEdit || !state.canEdit || !!state.busy;
   play.textContent = playable && !media.paused ? 'Ⅱ 一時停止' : '▶ 再生';
  }

  function seek(row) {
   if (!range || state.busy) return;
   if (row.sourceUs == null) {
    selected = row;
    paintPosition();
    return;
   }
   const end = mediaAvailable() ? Math.min(range.end - 1, playbackEnd()) : range.end - 1;
   const next = Math.max(range.start, Math.min(end, row.sourceUs));
   const turn = row.turn ?? view.turns?.find(item => item.sourceUs === next)?.turn;
   selected = {...row, sourceUs:next, turn};
   currentUs = next;
   if (mediaAvailable()) {
    media.pause();
    mediaUs = next;
   }
   if (onSeek) onSeek(next);
   else if (mediaAvailable()) media.currentTime = (next - range.offset) / 1000000;
   paintPosition();
  }

  function skip(seconds) {
   seek({sourceUs:(mediaAvailable() ? mediaUs ?? currentUs : currentUs) + seconds * 1000000});
  }

  async function toggleMedia() {
   if (!mediaAvailable() || state.busy) return;
   if (!media.paused) return media.pause();
   playbackMessage.textContent = '';
   if (mediaUs >= playbackEnd() - 1000) seek({sourceUs:range.start});
   try {
    media.playbackRate = Number(speed.value);
    await media.play();
   } catch {
    playbackMessage.textContent = '録画を再生できません。';
   }
  }

  function readMedia() {
   clearTimeout(playbackTimer);
   if (!mediaAvailable()) return;
   const us = Math.round(media.currentTime * 1000000) + range.offset;
   const end = playbackEnd();
   if (us >= end) {
    media.pause();
    mediaUs = state.resetAtEnd ? range.start : Math.max(range.start, Math.min(range.end - 1, end));
    if (state.resetAtEnd || us >= range.end && us > mediaUs) media.currentTime = (mediaUs - range.offset) / 1000000;
   } else {
    mediaUs = Math.max(range.start, us);
    if (!media.paused && !media.seeking) playbackTimer = setTimeout(readMedia,
     Math.max(10, (end - mediaUs) / (1000 * media.playbackRate)));
   }
   paintControls();
   paintPosition();
  }

  const mediaEvents = ['timeupdate', 'seeking', 'seeked', 'play', 'pause', 'ended', 'loadedmetadata', 'ratechange'];
  mediaEvents.forEach(event => media?.addEventListener(event, readMedia));

  async function toggleMark() {
   if (state.busy || !range) return;
   const us = mediaAvailable() ? mediaUs ?? currentUs : currentUs;
   if (!Number.isSafeInteger(us)) return;
   const add = !marks.includes(us);
   const activeDoc = state.doc;
   try {
    if (onBookmark && await onBookmark(selectionAt({sourceUs:us}), add) === false) return;
    if (state.doc !== activeDoc) return;
    const next = new Set(marks);
    if (add) next.add(us);
    else next.delete(us);
    marks = Array.from(next).sort((a,b) => a - b);
    renderMoments();
    paintPosition();
    playbackMessage.textContent = add ? '場面を記録しました。' : '場面の記録を外しました。';
   } catch {
    playbackMessage.textContent = '場面の記録を更新できません。';
   }
  }

  async function train() {
   if (!selected) return;
   const choice = selectionAt(selected);
   if (!canTrain(choice)) return;
   trainingMessage.textContent = '';
   try {
    if (await onPractice(choice) === false) trainingMessage.textContent = 'この場面から練習を開けません。';
   } catch {
    trainingMessage.textContent = '練習を開けません。';
   }
  }

  function renderMoments() {
   momentButtons = [];
   editButtons = [];
   const ordered = [...(view.moments ?? []), ...marks.map(sourceUs => ({sourceUs,
    title:'記録した場面'}))].sort((a,b) => a.sourceUs - b.sourceUs);
   const buttons = ordered.map(moment => {
    const node = button('', () => followMoment(moment), 'vr-moment');
    const description = element('span', 'vr-moment-description');
    description.append(element('strong', '', moment.title));
    if (moment.detail) description.append(element('small', '', moment.detail));
    const arrow = element('span', '', '›');
    arrow.setAttribute('aria-hidden', 'true');
    node.append(element('span', 'vr-moment-time', stamp(moment.sourceUs)), description, arrow);
    momentButtons.push([node, moment]);
    return node;
   });
   if (!buttons.length) buttons.push(element('p', 'vr-sub', '時刻表から確認する場面を選べます。'));
   momentList.replaceChildren(...buttons);
   checkList.replaceChildren(...(view.checks ?? []).map(check => {
    const banner = element('div', 'vr-attention');
    const wording = element('div');
    const corrected = check.energyStatus === 'corrected';
    wording.append(element('strong', '', stamp(check.sourceUs) + (corrected ? '　修正済み' : '　確認が必要')));
    if (corrected) wording.append(element('br'), button(sides[check.side] + ' ' + correctedEnergy(check.energy),
     () => followMoment(check), 'vr-correction'));
    if (check.detail) wording.append(element('br'), element('small', '', check.detail));
    const edit = button('確認・修正', () => openEdit(check));
    editButtons.push(edit);
    if (!onEdit) edit.hidden = true;
    banner.append(wording, edit);
    return banner;
   }));
   selectionPainted = null;
   paintControls();
  }

  function followMoment(moment) {
   if (state.busy) return;
   const item = view.turns?.find(row => row.sourceUs === moment.sourceUs);
   if (byMatch && item && item.matchupId !== matchupId) {
    matchupId = item.matchupId;
    renderTable();
   }
   seek({...moment, turn:item?.turn});
   player.scrollIntoView({block:'nearest'});
  }

  function rememberTime(grid, row, index) {
   const control = timeButton(row, picked=>{if(state.busy)return;seek(picked);if(picked.turn!=null)reasonInspector?.open(picked,null,'recording');});
   timeButtons.push([control, row]);
   if (Number.isSafeInteger(row.sourceUs)) timedRows.push([control, row]);
   grid.append(place(control, index + 1, 2));
  }

  function renderObservations() {
   const group = element('section', 'vr-match');
   const grid = element('div', 'vr-grid');
   view.observations.forEach((row, index) => {
    rememberTime(grid, row, index);
    Object.keys(sides).forEach((side, sideIndex) => {
     const box = element('div', 'vr-observation vr-' + side);
     const hp = row.point[sideIndex + 3];
     if (hp != null) box.append(element('strong', '', 'HP ' + hp / 10 + '%'));
     else if (row.point[7] !== 'ok') box.append(element('small', '', 'HP読み取りなし'));
     const corrected = view.checks?.find(check => check.sourceUs === row.sourceUs && check.side === side && check.energyStatus === 'corrected');
     if (corrected) box.append(element('span', '', correctedEnergy(corrected.energy)));
     for (const [, who, kind] of row.events) {
      if (who === side) box.append(element('span', '', eventLabels[kind]));
     }
     grid.append(place(box, index + 1, sideIndex ? 3 : 1));
    });
   });
   group.append(grid);
   list.replaceChildren(group);
  }

  function renderTable() {
   const groups = matchupGroups(view);
   const hasTurns = groups.length > 0;
   axisCaption.textContent = hasTurns ? '元動画時刻 ↔ ターン' : '観測時刻';
   tabs.hidden = !hasTurns;
   choices.hidden = !hasTurns || !byMatch;
   all.setAttribute('aria-pressed', String(!byMatch));
   match.setAttribute('aria-pressed', String(byMatch));
   timeButtons = [];
   timedRows = [];
   selectionPainted = null;
   if (!hasTurns) {
    renderObservations();
    return;
   }
   if (byMatch && !groups.some(group => group.id === matchupId)) matchupId = groups[0].id;
   if (byMatch) {
    choices.replaceChildren(...groups.map((group, index) => {
     const known = group.turns.filter(row => row.sourceUs != null);
     const start = known[0]?.sourceUs;
     const end = known.at(-1)?.sourceUs;
     const control = button('', () => {
      matchupId = group.id;
      renderTable();
      if (start != null) seek(known[0]);
      else paintPosition();
      choices.children[index]?.focus({preventScroll:true});
     });
     control.setAttribute('aria-pressed', String(group.id === matchupId));
     control.append(element('span', '', (index + 1) + '　' + (group.details?.self ?? '自分') + ' × ' +
      (group.details?.opponent ?? '相手')));
     if (start != null) control.append(element('small', '', start === end ? stamp(start) : stamp(start) + '–' + stamp(end)));
     return control;
    }));
   }
   const labeledActions = new Set();
   list.replaceChildren(...groups.flatMap((group, index) => !byMatch || group.id === matchupId ?
    [renderMatchup(view, group, index + 1, labeledActions, rememberTime,'元時刻',byMatch)] : []));
  }

  function changeFilter(next) {
   byMatch = next;
   if (next && !matchupId) matchupId = nearestAt(view.turns, currentUs)?.matchupId;
   renderTable();
   paintPosition();
  }

  function update(next = {}) {
   const old = state;
   state = {...state, ...next};
   const changedDoc = state.doc !== old.doc;
   const changedRows = state.rows !== old.rows;
   if (changedDoc || changedRows) {
    range = limits(state.doc);
    if (!range) {
     clearTimeout(playbackTimer);
     if (editor.open) editor.close();
     reasonInspector?.close();
     if (playerSettings.open) playerSettings.close();
     view = selected = null;
     list.replaceChildren();
     momentList.replaceChildren();
     checkList.replaceChildren();
     timeButtons = momentButtons = editButtons = timedRows = [];
     playingControl = null;root.removeAttribute('data-playing');
    } else {
     view = viewRows(state.doc, state.rows);
    }
   }
   root.hidden = !range;
   if (!range) return;
   const switched = changedDoc && (old.doc?.asset !== state.doc.asset || old.doc?.clock[3] !== state.doc.clock[3] ||
    old.doc?.stream?.offset_us !== state.doc.stream?.offset_us || old.doc?.stream?.end_us !== state.doc.stream?.end_us);
   if (switched) {
    byMatch = false;
    matchupId = null;
    marks = [];
    mediaUs = null;
    selected = null;
    currentUs = range.start;
    playbackMessage.textContent = trainingMessage.textContent = '';
    if (editor.open) editor.close();
    reasonInspector?.close();
   }
   if (state.marks) marks = [...new Set(state.marks)].filter(us => Number.isSafeInteger(us) && us >= range.start && us < range.end);
   if (Number.isSafeInteger(next.sourceUs) && next.sourceUs >= range.start && next.sourceUs < range.end) {
    currentUs = next.sourceUs;
    if (selected?.sourceUs !== currentUs) {
     const row = view.turns?.find(row => row.sourceUs === currentUs);
     selected = row ?? {sourceUs:currentUs};
    }
   }
   if (selected?.turn != null && (changedRows || changedDoc)) {
    const row = view.turns?.find(row => row.turn === selected.turn && row.sourceUs === selected.sourceUs);
    selected = row ?? {sourceUs:currentUs};
   }
   if (!selected) selected = nearestAt(view.turns ?? view.observations, currentUs) ?? {sourceUs:currentUs};
   if (changedDoc || changedRows) renderTable();
   if (changedDoc || changedRows || state.marks !== old.marks) renderMoments();
   const checks = view.checks?.filter(check => check.energyStatus !== 'corrected').length ?? 0;
   checksCount.textContent = checks ? '要確認 ' + checks : '';
   checksCount.hidden = !checks;
   stateCaption.textContent = state.status ?? '分析結果を確認できます';
   const recordedResult = state.doc.events.find(([, side]) => side === 'result');
   result.textContent = state.result ?? (recordedResult ? '試合結果：' + resultLabels[recordedResult[2]] : '');
   result.hidden = !result.textContent;
   progress.hidden = !Number.isFinite(state.progress);
   if (!progress.hidden) progress.value = state.progress;
   title.textContent = state.title ?? '録画を振り返る';
   duration.textContent = stamp(range.end - range.start, false);
   metadata.textContent = '元時刻 ' + stamp(range.start) + '–' + stamp(range.end - 1) + ' ／ クリップ ' + duration.textContent;
   slider.min = String(range.start);
   slider.max = String(range.end - 1);
   emptyTime.hidden = noMedia.hidden = mediaAvailable();
   selectionPainted = null;
   paintControls();
   if (mediaAvailable()) readMedia();
   else paintPosition();
  }

  refreshSettings();
  return {update, destroy() {
   clearTimeout(playbackTimer);
   mediaEvents.forEach(event => media?.removeEventListener(event, readMedia));
   if (priorMedia) {
    media.controls = priorMedia.controls;
    const sibling = priorMedia.sibling?.parentNode === priorMedia.parent ? priorMedia.sibling : null;
    priorMedia.parent?.insertBefore(media, sibling);
   }
   root.remove();
  }};
 }

 return {mount, mountModelTimeline, normalizeDecisionDetails, decisionSummary, labelTurnFor};
})();
