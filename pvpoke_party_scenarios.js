/* Controller for observed and hypothetical environments in the party editor. */
function initPartyScenarios({root, api, catalog, meta, label = value => value, moveLabel = value => value, onSaved = () => {}}) {
 if (!root) return null;
 const ids = ['current', 'first', 'second'];
 const titles = ['現行メタ', '第1段階', '第2段階'];
 const title = id => titles[ids.indexOf(id)];
 const copy = value => JSON.parse(JSON.stringify(value));
 const make = (tag, value, cls) => {
  const el = document.createElement(tag);
  if (value != null) el.textContent = value;
  if (cls) el.className = cls;
  return el;
 };
 const button = (value, onclick, disabled = false) => Object.assign(make('button', value),
  {type:'button', onclick, disabled});
 const moveText = row => [row.fast,row.charged1,row.charged2].filter(Boolean).map(id => moveLabel(id)).join('・');
 const labelField = (name, field) => {
  const el = make('label', name);
  el.append(field);
  return el;
 };
 function field(name, value, update, options = {}, tag = 'input') {
  const el = Object.assign(make(tag), options, {value: value ?? ''});
  el.oninput = () => update(el.value);
  return labelField(name, el);
 }
 function details(title) {
  const el = make('details');
  el.append(make('summary', title));
  return el;
 }
 function mark(el, id) {
  const badge = make('span', id, 'scenario-number');
  badge.setAttribute('aria-hidden', 'true');
  el.prepend(badge);
  return el;
 }
 const tools = () => make('div', null, 'tools scenario-actions');
 const note = value => make('p', value, 'note');
 const grid = () => make('div', null, 'scenario-fields');
 const saved = new Map(), drafts = new Map(), seeds = new Map(), pending = new Map(), unlocked = new Map();
 const form = {source:'', period:'', league:'', adoption_denominator:'', selection_denominator:'', csv:''};
 let stage = 'current', loaded = false, busy = false, comparing = false, confirm = '', gameVersion = null;
 const shell = details('未来メタ・重要度');
 shell.className = 'party-scenario-editor';
 const css = make('style', [
  '.party-scenario-editor{min-width:0;margin-top:14px}',
  '.party-scenario-editor > summary{font-weight:700}',
  '.party-scenario-editor :is(h3,h4,p,strong){overflow-wrap:anywhere}',
  '.party-scenario-editor .scenario-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,175px),1fr));gap:8px}',
  '.party-scenario-editor .scenario-fields label{min-width:0}',
  '.party-scenario-editor .scenario-fields :is(input,textarea,select){display:block;width:100%;box-sizing:border-box}',
  '.party-scenario-editor .scenario-card{padding:10px;margin:8px 0;background:var(--panel,#24232c);border:1px solid var(--line,#514d5a);border-radius:9px}',
  '.party-scenario-editor .scenario-compare{display:grid;grid-template-columns:minmax(0,1fr) repeat(3,minmax(0,.68fr));gap:4px}',
  '.party-scenario-editor .scenario-compare > *{padding:4px;overflow-wrap:anywhere;border-bottom:1px solid var(--line,#514d5a)}',
  '.party-scenario-editor .scenario-actions button{min-height:44px;max-width:100%;white-space:normal}',
  '.party-scenario-editor .scenario-actions button[aria-pressed=true]{outline:2px solid currentColor}',
  '.party-scenario-editor .scenario-card[hidden]{display:none}',
  '.party-scenario-editor .scenario-number{display:none}',
  '.party-scenario-editor.scenario-show-numbers .scenario-number{display:inline-block;margin-inline-end:.4em;font-size:.8em;color:inherit}'
 ].join('\n'));
 const status = note('');
 status.setAttribute('role', 'status');
 status.setAttribute('aria-live', 'polite');
 const body = make('div');
 const numbers=Object.assign(make('input'),{type:'checkbox'});
 numbers.onchange=()=>shell.classList.toggle('scenario-show-numbers',numbers.checked);
 const toggleNumber=make('label',' 要素番号を表示');
 toggleNumber.prepend(numbers);
 shell.append(toggleNumber,status,body);
 root.append(css, shell);

 const savedRefs = () => ids.filter(id => saved.has(id)).map(id => ({id, revision:saved.get(id).revision}));
 function announce() {
  onSaved(savedRefs());
  root.dispatchEvent(new CustomEvent('party-scenarios-change', {bubbles:true, detail:savedRefs()}));
 }
 const call = (op, payload = {}) => api('party/scenarios', {op, ...payload});
 function releaseSet(id) {
  if (!unlocked.has(id)) unlocked.set(id, new Set());
  return unlocked.get(id);
 }
 function load(item) {
  if (!item) return;
  drafts.set(item.id, copy(item));
  if (item.id !== 'current' || !item.statistics) return;
  for (const k of Object.keys(form)) {
   if (k === 'csv') {
    form[k] = item.statistics.rows.map(r => [r.species,r.fast,r.charged1,r.charged2,r.adoption,r.selection,r.proposal]
     .map(v => v ?? '').join(',')).join('\n');
   } else form[k] = item.statistics[k] ?? '';
  }
 }
 function dirty(id) {
  const value = drafts.get(id);
  return !!value && (!value.revision || JSON.stringify(value) !== JSON.stringify(saved.get(id)));
 }
 function changed() {
  confirm = '';
  const panel = body.querySelector('[data-scenario-confirm]');
  if (panel) panel.hidden = true;
  const save = body.querySelector('[data-scenario-save]');
  if (save) save.disabled = !dirty(stage);
  const stamp = body.querySelector('[data-scenario-stamp]');
  if (stamp) stamp.textContent = dirty(stage) ? '未保存' : '保存済み v' + saved.get(stage).revision;
 }
 async function run(task) {
  if (busy) return;
  busy = true;
  confirm = '';
  status.textContent = '処理中です';
  render();
  try { status.textContent = (await task()) || ''; }
  catch (error) { status.textContent = error?.message || 'シナリオを操作できませんでした'; }
  finally { busy = false; render(); }
 }
 async function refresh(id) {
  const {items, gm_sha256} = await call('list');
  gameVersion = gm_sha256;
  saved.clear();
  for (const item of items) saved.set(item.id, item);
  if (id) {
   drafts.delete(id);
   pending.delete(id);
   seeds.delete(id);
   releaseSet(id).clear();
   if (id === 'current') for (const k of Object.keys(form)) form[k] = '';
   load(saved.get(id));
  } else for (const item of items) if (!drafts.has(item.id)) load(item);
  loaded = true;
  announce();
 }
 shell.addEventListener('toggle', () => {
  if (shell.open && !loaded && !busy) void run(() => refresh());
 });
 function apply(draft) {
  const result = pending.get(stage);
  const proposals = new Map(result.proposals.map(row => [row.species, row]));
  for (const row of draft.rows) {
   const change = proposals.get(row.species);
   if (!row.locked && change) Object.assign(row, {weight:change.weight, reason:change.reason});
  }
  if (stage === 'current') draft.statistics = copy(result.statistics);
  else draft.baseline = copy(result.baseline);
  confirm = '';
  status.textContent = '編集中の値に適用しました。';
  render();
 }

 function statsPanel(draft) {
  const section = details('大会・リーグの統計から変更案を作る');
  section.open = !draft.statistics || pending.has(stage);
  const fields = grid();
  for (const [k, name] of [['source','統計の出典'],['league','大会・リーグ名'],['period','対象期間']])
   fields.append(field(name, form[k], v => {form[k]=v;}, {maxLength:150, disabled:busy}));
  for (const [k, name] of [['adoption_denominator','採用率の分母（登録数）'],['selection_denominator','選出率の分母（選出機会数）']])
   fields.append(field(name, form[k], v => {form[k]=v;}, {type:'number',min:1,max:10000000,disabled:busy}));
  const instructions = note('各行を フォームID,通常技ID,ゲージ技1ID,ゲージ技2ID,採用件数,選出件数,手動候補（0〜20） の7列で入力します。フォーム全体では技3列を、未確認の値は該当列を空欄にします。');
  const csv = field('統計CSVまたは手入力', form.csv, v => {form.csv=v;}, {rows:5, disabled:busy}, 'textarea');
  const importButton = button('統計を読み込んで候補を作る', () => run(async () => {
   const args = {...form};
   for (const key of ['adoption_denominator','selection_denominator'])
    args[key] = String(form[key]).trim() ? Number(form[key]) : null;
   const result = await call('statistics', args);
   pending.set(stage, result);
   return result.proposals.length + 'フォームの変更候補を読み込みました。';
  }), busy);
  section.append(fields,instructions,mark(csv,'M01-6'),mark(importButton,'M01-7'));
  const observed = pending.get(stage)?.statistics || draft.statistics;
  if (observed) {
   const panel = details('読み込んだ観測値');
   const percent = (n, denominator) => n == null ? '未確認' :
    (100*n/denominator).toFixed(1) + '%（' + n + '/' + denominator + '）';
   const list = make('ul');
   for (const r of observed.rows) list.append(make('li', label(r.species) +
    (r.fast ? ' ／ ' + moveText(r) : ' ／ フォーム全体') +
    ' ／ 採用率 ' + percent(r.adoption, observed.adoption_denominator) +
    ' ／ 選出率 ' + percent(r.selection, observed.selection_denominator)));
   panel.append(note([observed.source,observed.league,observed.period].join(' ／ ')),list);
   section.append(panel);
  }
  return section;
 }

 function addPanel(draft) {
  const section = details('ポケモン・技構成を追加');
  const fields = grid(), species = make('input'), speciesName = note('');
  const names = ['通常技','ゲージ技1','ゲージ技2'];
  const moves = names.map(() => make('select'));
  const [fastMove, firstCharged, secondCharged] = moves;
  const selected = () => species.value.trim().toLowerCase();
  const chargedPool = () => [...new Set(catalog[selected()]?.chargedMoves || [])];
  function selectMoves(select, options, emptyLabel = '技を選択') {
   const previous = select.value;
   select.replaceChildren(...options.map(id => Object.assign(make('option',moveLabel(id)),{value:id})));
   select.disabled = busy || !options.length;
   if (!options.length) select.append(Object.assign(make('option',emptyLabel),{value:'',disabled:true,selected:true}));
   if (options.includes(previous)) select.value = previous;
  }
  function updateSecondCharged() {
   const pool = chargedPool();
   selectMoves(secondCharged,pool.filter(id => id !== firstCharged.value),pool.length === 1 ? 'なし' : '技を選択');
  }
  species.disabled = busy;
  species.autocomplete = 'off';
  species.oninput = () => {
   const entry = catalog[selected()];
   speciesName.textContent = entry ? label(selected()) : '';
   selectMoves(fastMove,entry?.fastMoves || []);
   selectMoves(firstCharged,chargedPool());
   updateSecondCharged();
  };
  firstCharged.onchange = updateSecondCharged;
  species.oninput();
  fields.append(labelField('フォームID',species),
   ...moves.map((el,i) => labelField(names[i],el)));
  const add = button('技構成を追加', () => {
   const sid=selected(), [fast,charged1,charged2]=moves.map(el=>el.value);
   const pool = chargedPool();
   const validSecond = pool.length === 1 ? charged2 === '' :
    pool.includes(charged2) && charged1 !== charged2;
   const movesKey = (a,b) => [a,b].sort().join('/');
   const same = draft.rows.find(r=>r.species===sid);
   const duplicate = draft.rows.some(r => r.species===sid && r.fast===fast &&
    movesKey(r.charged1,r.charged2)===movesKey(charged1,charged2));
   if (!catalog[sid]?.fastMoves?.includes(fast) || !pool.includes(charged1) || !validSecond || duplicate) {
    status.textContent = 'フォームIDと未登録の技構成を指定してください。';
    return;
   }
   if (sid.startsWith('minior') || /(^|[_-])(?:mega|primal)([_-]|$)/.test(sid) || draft.rows.length >= 500) {
    status.textContent = '通常GLで計算できるポケモンを500技構成まで指定できます。';
    return;
   }
   draft.rows.push({species:sid,fast,charged1,charged2,weight:same?.weight??1,
    locked:same?.locked??false,reason:same?.reason??'追加した技構成'});
   confirm='';
   render();
  },busy);
  section.append(fields,speciesName,add);
  return section;
 }

 function rowsPanel(draft) {
  const base = saved.get(stage) || seeds.get(stage);
  const prev = new Map((base?.rows||[]).map(r=>[r.species,r]));
  const changes = new Map((pending.get(stage)?.proposals||[]).map(r=>[r.species,r]));
  const groups = new Map();
  for (const row of draft.rows) {
   if (!groups.has(row.species)) groups.set(row.species,[]);
   groups.get(row.species).push(row);
  }
  const pane = make('section'), list = make('div');
  const filter = field('ポケモンで絞り込む','',v=>{
   for (const card of list.children) card.hidden=!card.dataset.species.includes(v.trim().toLowerCase());
  },{type:'search'});
  for (const [sid,rows] of groups) {
   const row=rows[0], change=changes.get(sid), card=make('article',null,'scenario-card');
   card.dataset.species=(sid+' '+label(sid)).toLowerCase();
   const top=tools();
   const lock=button(row.locked?'固定を解除':'重要度を固定',()=>{
    const value=!row.locked;
    if (!value && prev.get(sid)?.locked) releaseSet(stage).add(sid);
    for (const r of rows) r.locked=value;
    confirm='';
    render();
   },busy);
   lock.setAttribute('aria-pressed',String(row.locked));
   top.append(make('strong',label(sid)),mark(lock,(stage==='current'?'M01-':'M02-')+sid+'-a'));
   const values=note('現在 '+(prev.get(sid)?.weight??'—')+' ／ 変更候補 '+(change?.weight??'—'));
   const reason=note(change ? (row.locked?'固定中 ／ ':'')+change.reason : row.reason);
   const weight=Object.assign(make('input'),{value:row.weight,type:'number',min:0,max:20,step:'any',
    inputMode:'decimal',disabled:busy||row.locked});
   weight.oninput=()=>{
    if (!weight.value.trim() || !weight.validity.valid || Number(weight.value)===row.weight) return;
    for (const r of rows) Object.assign(r,{weight:Number(weight.value),reason:'手動で調整'});
    reason.textContent='手動で調整';
    changed();
   };
   weight.onblur=()=>{weight.value=row.weight;};
   const moves=details('技構成 '+rows.length+'件');
   for (const r of rows) {
    const line=tools();
    line.append(note(moveText(r)),
     button('この技構成を外す',()=>{
      draft.rows.splice(draft.rows.indexOf(r),1);
      confirm='';
      render();
     },busy||r.locked||draft.rows.length===1));
    moves.append(line);
   }
   card.append(top,values,labelField(label(sid)+'の変更後重要度',weight),reason,moves);
   list.append(card);
  }
  pane.append(make('h4','ポケモンの重要度'),filter,list);
  return pane;
 }

 function comparison() {
  const pane=make('section'), toggle=button(comparing?'重要度比較を閉じる':'3環境の重要度を比較',()=>{
   comparing=!comparing;render();
  });
  toggle.setAttribute('aria-expanded',String(comparing));
  pane.append(mark(toggle,'M02-23'));
  if (!comparing) return pane;
  const grid=make('div',null,'scenario-compare');
  const columns=ids.map(id=>new Map((drafts.get(id)?.rows||[]).map(r=>[r.species,r])));
  grid.append(...['ポケモン','現行','第1段階','第2段階'].map(name=>make('strong',name)));
  for (const sid of new Set(columns.flatMap(col=>[...col.keys()]))) {
   grid.append(make('span',label(sid)));
   for (const col of columns) {
    const row=col.get(sid);
    grid.append(make('span',row?row.weight+(row.locked?' 固定':''):'—'));
   }
  }
  pane.append(note('編集中の値を表示しています'),grid);
  return pane;
 }

 function confirmPanel(draft) {
  const pane=make('section',null,'scenario-card');
  pane.dataset.scenarioConfirm='';
  if (!confirm) {pane.hidden=true;return pane;}
  const save=confirm==='save';
  const id=draft.id;
  pane.append(make('h4',save?'保存内容の確認':'保存済みの版に戻しますか？'));
  if (save) {
   const previous=new Map(((saved.get(id)||seeds.get(id))?.rows||[]).map(r=>[r.species,r]));
   const next=new Map(draft.rows.map(r=>[r.species,r]));
   const list=make('ul');
   for (const [sid,row] of next) {
    const prior=previous.get(sid);
    if (prior?.weight===row.weight && prior?.locked===row.locked) continue;
    list.append(make('li',label(sid)+' '+(prior?.weight??'新規')+' → '+row.weight+
     (row.locked?'（固定）':prior?.locked?'（固定解除）':'')+' ／ '+row.reason));
   }
   pane.append(note(draft.name+' ／ '+draft.rows.length+'技構成'+
    (draft.statistics?' ／ '+draft.statistics.source+' '+draft.statistics.period:'')+
    (draft.baseline?' ／ 基準 '+title(draft.baseline.id)+' v'+draft.baseline.revision:'')),list);
   for (const [sid] of previous) {
    if (!next.has(sid)) list.append(make('li',label(sid)+'の技構成をすべて外します'));
   }
   if (draft.reason) pane.append(note(draft.reason));
  } else pane.append(note('この環境の未保存の変更と候補を破棄し、保存済みの版を読み込みます。'));
  const actions=tools();
  actions.append(mark(button('取消',()=>{confirm='';render();}),id==='current'?'M01-17d':'M02-22b'),
   button(save?(draft.revision?'更新を保存':'別名で保存'):'保存版に戻す',()=>run(async()=>{
    if (!save) {await refresh(id);return '保存済みの状態を読み込みました。';}
    const {item}=await call('save',{draft:copy(draft),unlocked:[...releaseSet(id)]});
    saved.set(id,item);
    pending.delete(id);
    seeds.delete(id);
    releaseSet(id).clear();
    load(item);
    announce();
    return item.name+' v'+item.revision+' を保存しました。';
   })));
  pane.append(actions);
  return pane;
 }

 function render() {
  body.replaceChildren();
  if (!loaded) {
   body.append(button('シナリオ一覧を読み込む',()=>run(()=>refresh()),busy));
   return;
  }
  const tabs=tools();
  for (const id of ids) {
   const tab=button(title(id)+(dirty(id)?'・未保存':saved.has(id)?'・v'+saved.get(id).revision:''),()=>{
    stage=id;confirm='';status.textContent='';render();
   },busy);
   tab.setAttribute('aria-pressed',String(stage===id));
   tabs.append(mark(tab,'M02-'+(3+ids.indexOf(id))));
  }
  body.append(tabs, note('3環境の対戦分析には保存済みの版を使います。'));
  const draft=drafts.get(stage), pos=ids.indexOf(stage), parent=saved.get(ids[pos-1]);
  if (!draft) {
   if (pos && !parent) body.append(note('先に'+titles[pos-1]+'を保存してください。'));
   const actions=tools();
   actions.append(button(pos?'前段階から新規作成':'選択中のメタから新規作成',()=>run(async()=>{
    const preset=meta()||{};
    const {draft:item}=await call('seed',{id:stage,preset_id:preset.id??null,preset_sha256:preset.sha256??null});
    drafts.set(stage,item);
    seeds.set(stage,copy(item));
    return '変更内容を確認して保存してください。';
   }),busy||!!pos&&!parent),button('保存版を読み込む',()=>run(async()=>{
    await refresh(stage);
    return '保存済みの状態を読み込みました。';
   }),busy));
   body.append(actions);
   return;
  }
  const stamp=note(dirty(stage)?'未保存':'保存済み v'+draft.revision);
  stamp.dataset.scenarioStamp='';
  const origin=pos?'基準 '+title(draft.baseline.id)+' v'+draft.baseline.revision+
   (parent?.revision!==draft.baseline.revision?' ／ 現在の前段階 v'+(parent?.revision??'—'):''):
   '元のメタ '+draft.source.name;
  const fields=grid();
  fields.append(field('シナリオ名',draft.name,v=>{draft.name=v;changed();},{maxLength:80,disabled:busy}),
   field(pos?'仮説の理由（必須）':'変更理由',draft.reason,v=>{draft.reason=v;changed();},{maxLength:400,disabled:busy}));
  body.append(make('h3',title(stage)+(pos?'・予測メタ（仮説）':'・観測データ')),stamp,note(origin),fields);
  if (gameVersion && draft.gm_sha256 !== gameVersion) {
   body.append(note('ゲームデータが変わりました。重要度と技構成を確認して新版を保存してください。'),
    button('現在のゲームデータで確認',()=>run(async()=>{
     const result=await call('revalidate',{draft:copy(draft)});
     drafts.set(stage,result.draft);
     pending.delete(stage);
     return '現在のゲームデータを確認しました。保存内容を確認してください。';
    }),busy));
  }
  if (!pos) body.append(statsPanel(draft));
  const actions=tools();
  if (pos) actions.append(mark(button('保存済み前段階から仮説の変更案を作る',()=>run(async()=>{
   const result=await call('generate',{id:stage,rows:copy(draft.rows)});
   pending.set(stage,result);
   const targets=result.targets.map(label).join('・');
   const outcome=result.proposals.length?result.proposals.length+'フォームの仮説を作成しました。':
    '指定範囲で重要度を引き上げる候補はありませんでした。';
   return targets?'対面の対象 '+targets+'。'+outcome:outcome;
  }),busy),'M02-10'));
  actions.append(mark(button('固定以外に候補を適用',()=>apply(draft),busy||!pending.has(stage)),pos?'M02-11':'M01-9'),
   button('変更案を取消',()=>{pending.delete(stage);confirm='';render();},busy||!pending.has(stage)));
  const save=button('保存内容を確認',()=>{confirm='save';render();},busy||!dirty(stage));
  save.dataset.scenarioSave='';
  const foot=tools();
  foot.append(mark(button('保存済みに戻す',()=>{confirm='restore';render();},busy),'M02-20'),mark(save,pos?'M02-21':'M01-16'));
  body.append(actions,addPanel(draft),rowsPanel(draft),foot,confirmPanel(draft),comparison());
 }
 void run(()=>refresh());
 return {savedRefs,saved:()=>ids.filter(id=>saved.has(id)).map(id=>copy(saved.get(id)))};
}
