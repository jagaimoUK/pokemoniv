/* S04 presents observed inventory and already-computed party results. */
const partyStockReports = new Map();
function rememberPartyStockResult(result, request, still, job) {
 if (result.kind === 'strategic_preview') partyStockReports.set('field', {result, still, job});
 else if (result.quality?.status === 'evaluated' && !result.quality.running)
  partyStockReports.set('quality', {result, still, job});
 if (request.mode === 'build' && result.kind !== 'strategic_preview')
  partyStockReports.set('build', {result, still, job});
}

function partyStockIvs(record) {
 return record.ivs && [record.ivs.attack, record.ivs.defense, record.ivs.hp];
}
function partyStockObserved(card, items) {
 if (!card || !Array.isArray(card.ivs) || !Array.isArray(card.moves) ||
     !Number.isInteger(card.cp) || card.cp < 10 || card.cp > 1500 ||
     !Number.isFinite(card.level) || card.level < 1 || card.level > 50) return null;
 return items.find(record => {
  const ivs = partyStockIvs(record);
  const moves = record.current_moves;
  const charged = card.moves.slice(1).filter(Boolean);
  return record.state === 'confirmed_owned' && record.species_id === card.species &&
   record.current_cp === card.cp && record.current_level === card.level &&
   ivs?.length === card.ivs.length && ivs.every((iv, i) => iv === card.ivs[i]) &&
   moves?.fast === card.moves[0] && Array.isArray(moves.charged) &&
   moves.charged.length === charged.length && moves.charged.every(id => charged.includes(id));
 }) || null;
}
function partyStockCandidate(result, id, ledger, isNormalGL) {
 const card = result.labels[id], quality = result.quality;
 const variant = quality?.variants?.[id];
 const provenance = quality?.provenance?.[id];
 const checked = isNormalGL && ledger && quality?.inventory?.ledger_revision === ledger.ledger_revision;
 const observed = isNormalGL && (partyStockObserved(card, ledger?.items || []) ||
  (checked && provenance === 'confirmed_inventory'));
 if (observed) return {card, state:'ready'};
 if (variant?.requires_training) {
  const origin = result.labels[variant.current];
  if (origin && isNormalGL && (partyStockObserved(origin, ledger?.items || []) || checked))
   return {card, state:'train', origin, kind:variant.kind};
 }
 const sameIv = ledger?.items.some(record => record.state === 'confirmed_owned' &&
  record.species_id === card.species && partyStockIvs(record)?.every((iv, i) => iv === card.ivs[i]));
 if (sameIv) return {card, state:'sameIv'};
 return {card, state:'unknown', origin:variant?.requires_training ? result.labels[variant.current] : null};
}
function partyStockPairedRows(result, ownedIndex, idealIndex) {
 return (result.fields || []).map(field => {
  let common = 0, requested = 0, ownWins = 0, idealWins = 0;
  for (const match of field.matches || []) {
   const own = match.plans?.[ownedIndex]?.results?.[0]?.outcomes;
   const ideal = match.plans?.[idealIndex]?.results?.[0]?.outcomes;
   if (typeof own !== 'string' || typeof ideal !== 'string' || own.length !== ideal.length) continue;
   requested += own.length;
   for (let i = 0; i < own.length; i++) {
    if (!'WLD'.includes(own[i]) || !'WLD'.includes(ideal[i])) continue;
    common++;
    if (own[i] === 'W') ownWins++;
    if (ideal[i] === 'W') idealWins++;
   }
  }
  return {id:field.id, requested, common, ownWins, idealWins};
 });
}

function renderPartyStock(root) {
 const panel = title => partyPanel(root, title);
 const note = (text, cls = 'party-work-small') => node('p', text, cls);
 const button = (text, action, cls = '') => partyButton(text, action, cls);
 const line = (parent, text, cls) => parent.append(note(text, cls));
 const jump = (target, id, click = false) => {
  tab(target);
  const el = $(id);
  if (el?.closest('details')) el.closest('details').open = true;
  if (click) el?.click();
  else el?.scrollIntoView({block:'start'});
 };
 const ledgerLink = text => Object.assign(node('a', text, 'party-work-entry'),
  {href:'/app/missing#inventory-panel', target:'_blank', rel:'noopener'});
 const display = card => partyDisplay(card.species);
 const ivText = card => card.ivs?.join(' / ') || '未確認';
 const stateText = {
  ready:'手持ち・この構成で使用可', train:'手持ち・育成が必要',
  owned:'手持ち確認済み・対戦条件は未照合', sameIv:'同じフォルム・個体値の手持ちあり、構成未照合', unknown:'手持ち未確認',
  absent:'この個体は持っていないと確認済み'
 };
 const tone = {ready:'party-work-good', train:'party-work-warn', unknown:'party-work-warn', absent:'party-work-warn'};
 const environment = {current:'現行メタ', first:'主力対策（予測）', second:'対策の対策（予測）', selected:'選択中のメタ'};
 const normal = $('partyRuleset')?.value === 'cp1500-lv50';

 const available = panel('今持っているポケモンで組む');
 const ideal = panel('理想の構築と比較');
 const recommendations = panel('比較で見つかったポケモン');
 const confirmation = panel('手持ちの確認');
 let currentMembers = [];
 try {currentMembers = getMon();} catch {}
 const full = currentMembers.filter(card => card.species).length === 6;
 const buildOrCompare = source => {
  $('partyBuildSource').value = source;
  if (full) jump('weakness', 'compareReplacements', true);
  else jump('compose', 'build', true);
 };
 const ownedBody = node('div'), idealBody = node('div'), candidateBody = node('div');
 const ledgerNote = note('手持ち台帳を読み込み中…');
 ledgerNote.setAttribute('role', 'status');
 available.append(ownedBody, button(full ? '手持ちで交換候補を比較する' : '手持ちで空き枠を補う',
  () => buildOrCompare('confirmed_inventory')));
 ideal.append(idealBody, button(full ? '理想の交換候補を比較する' : '理想の個体で空き枠を補う',
  () => buildOrCompare('theory')));
 recommendations.append(candidateBody, button('同じ種族の個体値を比較する', () => jump('weakness', 'compareIndividuals', true)),
  button('種族の入れ替え候補を比較する', () => jump('weakness', 'compareReplacements', true)));

 function readerPage() {
  partyPage('読み取りアプリで確認', detail => {
   detail.append(note('読み取りアプリを開き、ゲーム内の個体を読み取って確認してください。台帳に記録された結果は「手持ちを再読み込み」で確認できます。'),
    ledgerLink('厳選アプリの登録・確認を開く'), button('手持ちを再読み込み', () => partyPage('手持ち・育成候補', renderPartyStock)));
  });
 }

 function manualPage(selected) {
  partyPage('手入力で確認', detail => {
   const form = node('form', null, 'party-work-panel');
   const field = (title, config) => {
    const label = node('label', title);
    const input = Object.assign(node('input'), config);
    label.append(input);
    form.append(label);
    return input;
   };
   const species = field('ポケモン・フォルム', {required:true, value:selected ? display(selected) : '', autocomplete:'off'});
   const suggestions = node('datalist');
   suggestions.id = 'partyStockSpecies';
   species.setAttribute('list', suggestions.id);
   species.oninput = () => suggestions.replaceChildren(...partySearch(species.value)
    .map(({id}) => new Option(display({species:id}), id)));
   form.append(suggestions);
   const values = ['攻撃', '防御', 'HP'].map(name => field(name,
    {type:'number', min:0, max:15, step:1, required:true}));
   const cp = field('実測CP', {type:'number', min:10, max:10000, step:1, required:true});
   const feedback = note('');
   feedback.setAttribute('role', 'status');
   const submit = node('button', '所持確認済みとして記録する');
   submit.type = 'submit';
   let instanceId, busy = false;
   const events = new Map();
   const fields = [species, ...values, cp, submit];
   form.append(note('ゲーム内で確認したフォルム・個体値・CPを入力してください。技の記録は手持ち台帳から追加できます。'), submit, feedback);
   detail.append(form, ledgerLink('登録済みの手持ち・技を確認する'));
   form.onsubmit = async event => {
    event.preventDefault();
    if (busy || !form.reportValidity()) return;
    let sid;
    try {
     sid = selected && species.value === display(selected) ? selected.species : resolvePartyName(species.value);
     if (!sid) throw Error('一覧からフォルムまで選んでください。');
    } catch (error) {
     feedback.textContent = error.message;
     species.focus();
     return;
    }
    const [attack, defense, hp] = values.map(input => input.valueAsNumber);
    const observation = {species_id:sid, ivs:{attack, defense, hp}, current_cp:cp.valueAsNumber};
    const text = JSON.stringify(observation);
    busy = true;
    for (const field of fields) field.disabled = true;
    try {
     instanceId ||= crypto.randomUUID();
     if (!events.has(text)) events.set(text, crypto.randomUUID());
     const saved = await api('missing-analysis', {action:'ownership', instance_id:instanceId, event_id:events.get(text), expected_revision:0,
      state:'confirmed_owned', register:true, observation});
     if (saved?.instance_id !== instanceId || saved.state !== 'confirmed_owned' || saved.revision !== 1)
      throw Error('登録の応答を確認できませんでした。同じ内容で再確認できます。');
     feedback.textContent = '手持ち台帳に記録しました。';
     form.append(button('手持ち・育成候補を開く', () => partyPage('手持ち・育成候補', renderPartyStock)));
    } catch (error) {
     busy = false;
     for (const field of fields) field.disabled = false;
     feedback.textContent = error.status === 409 ? '同じ登録が先に確定した可能性があります。手持ち台帳で確認してください。'
      : (error.message || '手持ちを記録できませんでした。');
    }
   };
  });
 }
 confirmation.append(ledgerNote, button('読み取りアプリで確認', readerPage, 'party-work-entry'),
  button('手入力で確認', () => manualPage(null), 'party-work-entry'), ledgerLink('手持ち台帳の確認・更新'),
  button('手持ち一覧を候補欄に読み込む', () => jump('compose', 'loadOwnedPool', true)),
  button('厳選履歴の候補設定', () => jump('compose', 'qualityUseSelectionHistory')));

 function showCandidate(entry) {
  partyPage(display(entry.card), detail => {
   const box = node('section', null, 'party-work-panel');
   box.append(node('strong', stateText[entry.state], tone[entry.state]));
   const info = node('div', null, 'party-work-item');
   line(info, '個体値　' + ivText(entry.card));
   if (entry.card.cp != null)
    line(info, (entry.record || entry.state === 'ready' ? '実測CP ' : '試算CP ') + entry.card.cp +
     (entry.card.level == null ? '' : ' ／ Lv ' + entry.card.level));
   if (entry.card.moves?.some(Boolean)) line(info, entry.card.moves.filter(Boolean).map(id => partyMoveLabel(id)).join('・'));
   box.append(info);
   if (entry.before) line(box, display(entry.before) + ' ' + ivText(entry.before) + ' から変更');
   if (entry.origin) line(box, '育成元の比較条件　' + display(entry.origin) + ' ／ CP ' + entry.origin.cp + ' ／ Lv ' + entry.origin.level);
   if (entry.state === 'train') {
    const kind = {power_up:'強化', evolve:'進化と技の設定', moves:'技の変更'};
    line(box, '育成内容　' + (kind[entry.kind] || '育成後の対戦を試算'));
    if (entry.kind === 'evolve' && entry.origin)
     line(box, '図鑑で照合した進化経路　' + display(entry.origin) + ' → ' + display(entry.card));
    line(box, '必要なすな・アメ・アメXLは未計算です。ゲーム内で必要量を確認してください。');
   }
   if (entry.state === 'absent') line(box, '入手候補。現在の入手経路は未確認です。');
   if (entry.plan?.paired?.common) {
    const p = entry.plan.paired;
    line(box, '構築全体の比較　' + p.before.wins + '勝 → ' + p.after.wins + '勝 ／ 共通完走 ' + p.common + '戦',
     p.after.wins > p.before.wins ? 'party-work-good' : 'party-work-small');
   }
   if (entry.plan?.paired?.regressed) line(box, '変更後に悪化した条件 ' + entry.plan.paired.regressed + '件', 'party-work-warn');
   if (entry.planIndex != null && entry.still?.() && latest === entry.result) {
    box.append(button('この案の比較詳細を開く', () => {
     if (!entry.still() || latest !== entry.result) return;
     jump($('compose').contains($('partyQualityResult')) ? 'compose' : 'weakness', 'partyQualityResult');
     $('partyQualityResult').querySelector('[data-plan-choice="' + entry.planIndex + '"]')?.click();
    }));
   }
   if (entry.state === 'unknown' || entry.state === 'sameIv') box.append(button('読み取りアプリで確認', readerPage, 'party-work-entry'),
    button('手入力で確認', () => manualPage(entry.card), 'party-work-entry'));
   box.append(ledgerLink('手持ち台帳を開く'));
   detail.append(box);
  });
 }

 function roster(parent, cards, changed = []) {
  partyCards(parent, cards.map(card => card?.species ? display(card) : '空き枠'),
   cards.map((_, i) => changed.includes(i) ? 'changed' : ''));
 }
 function draw(ledger) {
  const fieldReport = partyStockReports.get('field');
  const qualityReport = partyStockReports.get('quality');
  const buildReport = partyStockReports.get('build');
  const field = fieldReport?.still() ? fieldReport.result : null;
  const report = qualityReport?.still() ? qualityReport.result : null;
  const build = buildReport?.still() ? buildReport.result : null;
  const quality = report?.quality;
  const cards = (result, team) => team.map(id => partyStockCandidate(result, id, ledger, normal));
  const proven = team => team?.length === 6 && team.every(x => x.state === 'ready');
  const fieldTeams = (field?.teams || []).map(team => cards(field, team));
  const ownedField = fieldTeams.findIndex(proven);
  const comparisonField = fieldTeams.findIndex(team => team.length === 6 && !proven(team));
  const plans = (quality?.ranking || []).map(i => [i, quality.plans[i]])
   .filter(([, plan]) => plan?.roster?.length === 6)
   .map(([i, plan]) => ({i, plan, team:cards(report, plan.roster)}));
  const ownedPlan = plans.find(e => proven(e.team));
  const sameField = ownedField >= 0 && comparisonField >= 0;
  const theoryPlan = plans.find(e => e.i !== 0 && !proven(e.team)) ||
   (quality?.source === 'theory' && !proven(plans[0]?.team) ? plans[0] : null);
  const buildTeam = build?.roster?.length === 6 ? cards(build, build.roster) : null;
  const ownedTeam = fieldTeams[ownedField] || ownedPlan?.team || (proven(buildTeam) ? buildTeam : null);
  const otherTeam = sameField ? fieldTeams[comparisonField] :
   theoryPlan?.team || (build?.search?.reference_only ? buildTeam : null);
  ownedBody.replaceChildren(); idealBody.replaceChildren(); candidateBody.replaceChildren();
  if (ownedTeam) {
   roster(ownedBody, ownedTeam.map(x => x.card));
   line(ownedBody, '表示中の6体は、対戦に使うCP・技が手持ちの記録で確認済みです。');
  } else {
   if (currentMembers.some(card => card.species)) roster(ownedBody, currentMembers);
   const inv = build?.kind === 'owned_build_unavailable' ? build.inventory || build.search?.inventory : null;
   if (inv?.status === 'insufficient')
    line(ownedBody, '台帳から必要な別種 ' + inv.required_additional_species + '体、今回確認できた候補 ' +
     inv.unique_additional_species + '種。', 'party-work-warn');
   else if (inv?.status === 'unsupported_rules') line(ownedBody, '手持ちでの空き枠補完は通常スーパーリーグに対応しています。');
   else if (inv?.status === 'inventory_unavailable') line(ownedBody, '空き枠補完時に手持ち台帳を確認できませんでした。');
   else line(ownedBody, 'すぐ使える手持ちだけで組んだ6体は未確認です。');
  }
  if (otherTeam) {
   const changed = otherTeam.flatMap((x, i) => ownedTeam?.[i]?.card?.species !== x.card.species ? [i] : []);
   roster(idealBody, otherTeam.map(x => x.card), changed);
   line(idealBody, sameField ? '手持ちで使えると確認できていない枠を含む比較案です。' : '手持ちと条件が異なる比較案です。');
  }
  if (sameField) {
   const rows = partyStockPairedRows(field, ownedField, comparisonField).map(r => [
    environment[r.id] || r.id, r.common ? r.ownWins + '勝' : '未計算',
    r.common ? r.idealWins + '勝' : '未計算', r.common + ' / ' + r.requested + '戦'
   ]);
   partyReadableTable(idealBody, '同じ対戦条件での試算', ['環境','手持ち案','比較案','共通完走'], rows);
   idealBody.querySelector('table')?.classList.add('party-work-table');
  } else line(idealBody, '手持ち案と比較案の同条件での対戦は未計算です。');

  if(ownedTeam&&otherTeam){
   const stock={own:ownedTeam.map(x=>qualityCard(x.card)),other:otherTeam.map(x=>qualityCard(x.card))};
   const revision=inputRevision;
   const selectionUnchanged=()=>revision===inputRevision;
   idealBody.append(button('この2案を3環境で比較する',()=>{
    if(!selectionUnchanged()){line(idealBody,'入力が変わりました。開き直してください。');return}
    if(partyScenariosApi?.savedRefs()?.length!==3){jump('compose','partyScenarios');return}
    if(!startPending&&!activeJob){
     tab('compose');
     wrap('future',false,false,null,null,null,null,false,{stock,selectionUnchanged});
    }
   }));
  }else idealBody.append(button('比較する3環境を設定する',()=>jump('compose','partyScenarios')));
  const entries = new Map();
  const byBuild = (id, extra = {}) => {
   if (!id || entries.has(id) || !report.labels[id]) return;
   entries.set(id, {...partyStockCandidate(report, id, ledger, normal), ...extra});
  };
  const base = quality?.plans?.[0]?.roster;
  for (const {i, plan} of plans) {
   if (i === 0) continue;
   plan.roster.forEach((id, j) => {
    if (id !== base?.[j]) byBuild(id, {before:report.labels[base?.[j]], plan, planIndex:i, result:report, still:qualityReport.still});
   });
  }
  for (const id of Object.keys(quality?.variants || {})) byBuild(id);
  if (fieldTeams.length >= 2) {
   fieldTeams[1].forEach((entry, i) => {
    if (field.teams[1][i] !== field.teams[0][i] && !entries.has(field.teams[1][i]))
     entries.set(field.teams[1][i], {...entry, before:fieldTeams[0][i]?.card});
   });
  }
  const relevant = [...entries.values()];
  if (relevant.length === 0) line(candidateBody, '比較結果が出ると、交換案と育成候補をここで確認できます。');
  for (const entry of relevant) {
   const item = button(null, () => showCandidate(entry), 'party-work-entry');
   item.append(node('strong', display(entry.card)),
    node('div', ivText(entry.card) + '　' + stateText[entry.state], tone[entry.state] || 'party-work-small'));
   if (entry.before) item.append(node('div', display(entry.before) + ' から変更', 'party-work-small'));
   candidateBody.append(item);
  }
  if (ledger?.items.length) {
   const listing = node('details');
   listing.append(node('summary', '読み込んだ手持ちの記録（' + ledger.items.length + '件）'));
   for (const record of ledger.items) {
    const card = {species:record.species_id, ivs:partyStockIvs(record), cp:record.current_cp, level:record.current_level,
     moves:[record.current_moves?.fast, ...(record.current_moves?.charged || [])]};
    const state = {confirmed_owned:'owned', confirmed_absent:'absent'}[record.state] || 'unknown';
    listing.append(button(display(card) + '　' + ivText(card) + '　' + stateText[state],
     () => showCandidate({card, state, record}), 'party-work-entry'));
   }
   candidateBody.append(listing);
  }
 }

 let ledgerLoad = 0;
 async function loadLedger() {
  const loading = ++ledgerLoad;
  ledgerNote.textContent = '手持ち台帳を読み込み中…';
  let ledger = null;
  try {
   const data = await api('missing-analysis', {action:'ownership_list', limit:128, include_scopes:false});
   if (loading !== ledgerLoad) return;
   if (!Array.isArray(data.items) || !Number.isSafeInteger(data.ledger_revision)) throw Error();
   ledger = data;
   ledgerNote.textContent = '手持ちの記録 ' + ledger.items.length + '件' + (ledger.has_more ? '（続きは手持ち台帳で確認）' : '');
  } catch {
   try {
    const data = await api('party/owned-candidates', {});
    if (loading !== ledgerLoad) return;
    if (!Array.isArray(data.items) || !Number.isSafeInteger(data.ledger_revision)) throw Error();
    ledger = {...data, items:data.items.map(item => ({state:'confirmed_owned', species_id:item.species,
     ivs:{attack:item.atk, defense:item.def, hp:item.hp}, instance_id:item.instance_id, revision:item.instance_revision, current_cp:item.current_cp, current_level:item.level_override}))};
    ledgerNote.textContent = '確認済みの手持ちを ' + ledger.items.length + '件取得。技・未所持の記録は未取得です。';
   } catch {
    if (loading !== ledgerLoad) return;
    ledgerNote.textContent = '手持ち台帳を取得できませんでした。';
   }
  }
  draw(ledger);
 }
 confirmation.append(button('手持ちを再読み込み', loadLedger));
 draw(null);
 void loadLedger();
}
