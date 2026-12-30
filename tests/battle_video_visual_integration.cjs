'use strict';

const assert = require('node:assert/strict');
const {createHash, webcrypto} = require('node:crypto');
const {readFileSync} = require('node:fs');
const path = require('node:path');
const {test} = require('node:test');
const {setImmediate: settled} = require('node:timers/promises');
const vm = require('node:vm');

// Only the DOM operations used by the review and its panels are needed here.
class Element {
  constructor(tag, ownerDocument) {
    this.tag = tag;
    this.ownerDocument = ownerDocument;
    this.style = {};
    this.attributes = new Map();
    this.children = [];
    this.hidden = this.disabled = false;
    this.selectedIndex = -1;
    this.value = '';
    this.textContent = '';
    if (tag === 'video') {
      this.duration = 2;
      this.load();
    }
  }
  get options() { return this.children; }
  get value() {
    return this.tag === 'select' ? this.options[this.selectedIndex]?.value ?? '' : this.inputValue;
  }
  set value(value) {
    if (this.tag === 'select') this.selectedIndex = this.options.findIndex(option => option.value === value);
    else this.inputValue = value;
  }
  get valueAsNumber() { return this.value === '' ? NaN : Number(this.value); }
  get textContent() { return this.text + this.children.map(child => child.textContent).join(''); }
  set textContent(value) {
    this.replaceChildren();
    this.text = value;
  }
  append(...children) {
    for (const child of children) child.parentElement = this;
    this.children.push(...children);
    if (this.tag === 'select' && this.selectedIndex < 0 && this.children.length) this.selectedIndex = 0;
  }
  after(...siblings) {
    const parent = this.parentElement;
    for (const sibling of siblings) sibling.parentElement = parent;
    parent.children.splice(parent.children.indexOf(this) + 1, 0, ...siblings);
  }
  replaceChildren(...children) {
    for (const child of this.children) child.parentElement = null;
    this.children.length = 0;
    this.text = '';
    this.selectedIndex = -1;
    this.append(...children);
  }
  *descendants() {
    for (const child of this.children) {
      yield child;
      yield* child.descendants();
    }
  }
  querySelectorAll(selector) {
    const tags = selector.split(',');
    return [...this.descendants()].filter(el => tags.includes(el.tag));
  }
  setAttribute(name, value) { this.attributes.set(name, value); }
  removeAttribute(name) { this.attributes.delete(name); delete this[name]; }
  scrollIntoView() {}
  pause() { this.paused = true; }
  load() {
    this.paused = true;
    this.seeking = false;
    this.readyState = this.currentTime = 0;
  }
}

const scripts = ['stream', 'mp4', 'stream_ui', 'team_ui', 'consult_ui', 'visual', 'review_ui'].map(name =>
  (name === 'visual' ? 'const battleVideoVisual = ' : '') +
  readFileSync(path.join(__dirname, `../pvpoke_battle_video_${name}.js`), 'utf8'));

function reviewHarness(call) {
  const node = (tag, text = '') => {
    const el = new Element(tag, document);
    el.textContent = text;
    return el;
  };
  const document = {
    createElement: node,
    createTextNode: text => node('#text', text),
    getElementById: id => [...host.descendants()].find(el => el.id === id) ?? null,
  };
  const Option = function (text, value) {
    const el = node('option', text);
    el.value = value;
    return el;
  };
  class LocalURL extends URL {
    static createObjectURL() { return 'blob:synthetic-test'; }
    static revokeObjectURL() {}
  }
  const battleVideoReview = vm.runInNewContext(scripts.join('\n;\n') + '\n;battleVideoReview', {
    document, node, Option, URL: LocalURL, URLSearchParams, crypto: webcrypto, TextEncoder, performance, clearTimeout, setTimeout,
  });
  const host = node('main');
  const choose = battleVideoReview({host, call, valid: () => true, caption: row => row.ref, fail: assert.fail});
  const element = name => {
    const el = document.getElementById(`tourVideo${name}`);
    assert.ok(el, `Missing review control ${name}`);
    return el;
  };
  const annotationButton = text => {
    const btn = element('Visual').querySelectorAll('button').find(el => el.textContent === text);
    assert.ok(btn, `Missing annotation button ${text}`);
    return btn;
  };
  const click = async el => {
    for (let current = el; current; current = current.parentElement) {
      assert.ok(!current.hidden && !current.disabled && !current.inert, `${el.textContent} is unavailable`);
    }
    assert.equal(typeof el.onclick, 'function');
    await el.onclick();
  };
  const open = async () => {
    await click(element('Open'));
    await settled();
  };
  return {choose, element, annotationButton, click, open};
}

// Bytes for the fixture's asset check only. The video stub has no decoder.
const bytes = new Uint8Array([4, 5, 6]);
const sha256 = data => createHash('sha256').update(data).digest('hex');
const assetSalt = 'b'.repeat(32);
const review = {
  schema: 'battle_video_review_v1', asset: assetSalt + sha256(assetSalt + sha256(bytes)).slice(0, 32),
  clock: [1, 1000, 41, 123_000], engine: null, sampled: false, method: 'portrait', windows: [], events: [],
  points: [[0, 164, 0, 990, 990, null, null, 'partial'], [1, 664, 500_000, 900, 950, null, null, 'partial']],
  stream: {schema: 'battle_video_stream_position_v1', boundary: 'manual', offset_us: 60_000_000, end_us: 800_000},
};
const first = {ref: 'first-game', lead: 0, picks: [1, 2]};
const second = {ref: 'second-game', lead: 1, picks: [0, 2]};
const initialVisual = [60_201_000, 'self', 'switch'];
const addedVisual = [60_513_333, 'opponent', 'shield'];
const initial = {version: 'v1', saved: {review, focus: 0, topic: 'timing', visual: [initialVisual]}};
const noReview = {version: null, saved: null};
const streamUrl = 'https://www.youtube.com/watch?v=SYntheT1c00';

async function scanPlaylist({element, click}, ...games) {
  const url = element('Url');
  url.value = streamUrl;
  url.oninput();
  const permission = element('StreamPermission');
  permission.checked = true;
  permission.onchange();
  const playlist = {
    schema: 'battle_video_playlist_us_v1',
    segments: games.map(({clock, stream: {offset_us, end_us}}) => ['match', offset_us + clock[3], offset_us + end_us]),
    reviews: games,
  };
  const file = element('StreamFile');
  file.files = [{name: 'playlist.json', size: 1000, text: async () => JSON.stringify(playlist)}];
  file.onchange();
  await click(element('StreamScan'));
}

async function openPlaylist(harness, game) {
  await scanPlaylist(harness, game);
  await harness.click(harness.element('StreamGame1'));
}

async function selectOriginal(element) {
  const original = element('Original');
  original.files = [{size: bytes.length, arrayBuffer: async () => bytes.buffer}];
  await original.onchange();
  const player = element('Player');
  assert.equal(player.src, 'blob:synthetic-test');
  return player;
}

async function attachOriginal(element) {
  const player = await selectOriginal(element);
  player.readyState = 1;
  player.onloadedmetadata();
  return player;
}

test('saved annotations seek to their file position and a new annotation keeps its own time', async () => {
  let saved = initial;
  const requests = [];
  const call = async (operation, args) => {
    const request = structuredClone(args);
    requests.push({operation, ...request});
    if (operation === 'save-video-review') {
      const {review, focus, topic, visual} = request;
      saved = {version: 'v2', saved: {review, focus, topic, visual}};
    }
    return structuredClone(request.ref === first.ref ? saved : noReview);
  };
  const {choose, element, annotationButton, click, open} = reviewHarness(call);
  choose(first);
  await open();
  const player = await attachOriginal(element);
  await click(annotationButton('60.201秒 自分の交代'));
  assert.equal(player.currentTime, 0.201);
  assert.equal(element('Timeline').selectedIndex, 0);

  player.currentTime = 0.513333;
  player.onseeked();
  assert.equal(element('Save').disabled, true);
  await click(annotationButton('相手の盾'));
  assert.equal(element('Timeline').selectedIndex, 1);
  assert.equal(element('Save').disabled, false);
  assert.match(element('Message').textContent, /目視注記は未保存/);
  assert.equal(requests.length, 1);

  await click(element('Save'));
  assert.deepEqual(requests[1], {operation: 'save-video-review', ref: first.ref, previous: 'v1',
    review, focus: 1, topic: 'timing', visual: [initialVisual, addedVisual]});
  assert.match(element('Message').textContent, /振り返りを保存しました/);
  assert.equal(player.currentTime, 0.513333);

  choose(null);
  choose(first);
  await open();
  assert.deepEqual(requests[2], {operation: 'read-video-review', ref: first.ref});
  await click(annotationButton('60.513333秒 相手の盾'));
  assert.match(element('VisualTime').textContent, /配信 60\.513333秒.*元動画を開くとこの位置に戻ります/);
  assert.equal((await attachOriginal(element)).currentTime, 0.513333);

  await click(annotationButton('自分の交代'));
  assert.match(element('Visual').textContent, /60\.513333秒 自分の交代/);
  const obsolete = annotationButton('60.513333秒 自分の交代');
  choose(second);
  await open();
  obsolete.onclick();
  assert.equal(element('Details').hidden, true);
  assert.equal(element('Visual').textContent, '');
  assert.equal(element('VisualTime').textContent, '');
  assert.deepEqual(requests[3], {operation: 'read-video-review', ref: second.ref});
  assert.equal(requests.length, 4);
});

test('reimporting the same segment keeps marks, another segment of the file starts empty', async () => {
  const {choose, element, annotationButton, open} = reviewHarness(async () => structuredClone(initial));
  choose(first);
  await open();
  const input = element('Import');
  async function select(data) {
    input.files = [{size: 1000, text: async () => JSON.stringify(data)}];
    await input.onchange();
    assert.match(element('Message').textContent, /未保存/);
  }
  await select(review);
  annotationButton('60.201秒 自分の交代');
  await select({...review, clock: [1, 1000, 41, 1_123_000],
    points: review.points.map(([i, pts, ...rest]) => [i, pts + 1000, ...rest]),
    stream: {...review.stream, end_us: 1_800_000}});
  assert.doesNotMatch(element('Visual').textContent, /60\.201秒/);
});

test('importing the same review keeps unsaved marks from a playlist preview', async () => {
  const harness = reviewHarness(async () => noReview);
  const {choose, element, annotationButton, click, open} = harness;
  choose(first);
  await open();
  await openPlaylist(harness, review);
  await click(annotationButton('自分の交代'));
  annotationButton('60.123秒 自分の交代');

  const input = element('Import');
  input.files = [{size: 1000, text: async () => JSON.stringify(review)}];
  await input.onchange();
  annotationButton('60.123秒 自分の交代');
  assert.match(element('Message').textContent, /未保存です/);
});

test('playlist annotations survive segment switches within the selected match', async () => {
  const segmentB = {...review, clock: [1, 1000, 41, 800_000],
    points: review.points.map(([i, pts, ...rest]) => [i, pts + 677, ...rest]),
    stream: {...review.stream, end_us: 1_500_000}};
  const harness = reviewHarness(async (operation, {ref}) => {
    assert.equal(operation, 'read-video-review');
    return structuredClone(ref === first.ref ? initial : noReview);
  });
  const {choose, element, annotationButton, click, open} = harness;
  const selectA = () => click(element('StreamGame1'));
  const selectB = () => click(element('StreamGame2'));
  const marks = () => element('Visual').querySelectorAll('li').map(item => item.children[0].textContent);
  const savedA = ['60.201秒 自分の交代'];
  const draftA = ['60.123秒 相手の盾'];
  const draftB = ['60.800秒 自分の盾'];

  choose(first);
  await open();
  await scanPlaylist(harness, review, segmentB);
  await selectA();
  assert.deepEqual(marks(), savedA);
  await selectB();
  assert.deepEqual(marks(), []);
  await selectA();
  assert.deepEqual(marks(), savedA, 'returning from B restores the saved annotation on A');

  await click(annotationButton('取り消す'));
  await click(annotationButton('相手の盾'));
  assert.deepEqual(marks(), draftA);
  await selectB();
  await click(annotationButton('自分の盾'));
  assert.deepEqual(marks(), draftB);
  await selectA();
  assert.deepEqual(marks(), draftA, 'returning to A keeps both the unsaved removal and addition');
  await selectB();
  assert.deepEqual(marks(), draftB);

  choose(null);
  assert.equal(element('Visual').textContent, '');
  choose(first);
  await open();
  await scanPlaylist(harness, review, segmentB);
  await selectB();
  assert.deepEqual(marks(), [], 'deselection discards the draft on B');
  await selectA();
  assert.deepEqual(marks(), savedA, 'deselection discards the draft on A');

  await click(annotationButton('相手の盾'));
  choose(second);
  await open();
  await scanPlaylist(harness, review, segmentB);
  await selectA();
  assert.deepEqual(marks(), [], 'a different match can use the same asset and segment without inheriting annotations');
});

test('a video decode error still allows a mark at the selected observation', async () => {
  const {choose, element, annotationButton, click, open} = reviewHarness(async () => structuredClone(initial));
  choose(first);
  await open();
  const timeline = element('Timeline');
  timeline.selectedIndex = 1;
  timeline.onchange();

  const player = await selectOriginal(element);
  player.onerror();
  assert.equal(player.hidden, true);
  assert.equal(player.src, undefined);
  assert.match(element('Playback').textContent, /この形式を再生できません/);

  await click(annotationButton('自分の盾'));
  annotationButton('60.623秒 自分の盾');
  annotationButton('60.201秒 自分の交代');
  assert.equal(element('Save').disabled, false);
});

test('a stream link uses the marked position when the observation is in another second', async () => {
  const harness = reviewHarness(async () => noReview);
  const {choose, element, annotationButton, click, open} = harness;
  choose(first);
  await open();
  const sparse = {...review, points: [review.points[0], [1, 2064, 1_900_000, 900, 950, null, null, 'partial']],
    stream: {...review.stream, end_us: 2_200_000}};
  await openPlaylist(harness, sparse);
  element('Player').duration = 3;
  const player = await attachOriginal(element);
  const link = element('StreamCurrent');
  const timeline = element('Timeline');
  assert.equal(link.href, streamUrl + '&t=60s');

  player.currentTime = 1.05;
  player.onseeked();
  await click(annotationButton('相手の交代'));
  assert.equal(timeline.selectedIndex, 0);
  assert.equal(link.href, streamUrl + '&t=61s');

  timeline.selectedIndex = 1;
  timeline.onchange();
  assert.equal(link.href, streamUrl + '&t=62s');
  await click(annotationButton('61.050秒 相手の交代'));
  assert.equal(player.currentTime, 1.05);
  assert.equal(timeline.selectedIndex, 0);
  assert.equal(link.href, streamUrl + '&t=61s');
  assert.match(element('StreamSelected').textContent, /元配信 00:01:01\.050 ／ 試合内 00:00:00\.927/);
});

test('reopening a saved stream annotation sets the generic link time without authorizing playback', async () => {
  const sparse = {...review, points: [review.points[0], [1, 2064, 1_900_000, 900, 950, null, null, 'partial']],
    stream: {...review.stream, end_us: 2_200_000}};
  let saved = noReview;
  const harness = reviewHarness(async (operation, args) => {
    assert.equal(args.ref, first.ref);
    if (operation === 'save-video-review') {
      const {review, focus, topic, visual} = structuredClone(args);
      assert.deepEqual(visual, [[61_999_999, 'opponent', 'shield']]);
      saved = {version: 'v1', saved: {review, focus, topic, visual}};
    } else assert.equal(operation, 'read-video-review');
    return structuredClone(saved);
  });
  const {choose, element, annotationButton, click, open} = harness;
  choose(first);
  await open();
  await openPlaylist(harness, sparse);
  element('Player').duration = 3;
  const player = await attachOriginal(element);
  player.currentTime = 1.999999;
  player.onseeked();
  await click(annotationButton('相手の盾'));
  await click(element('Save'));
  assert.match(element('Message').textContent, /振り返りを保存しました/);

  choose(null);
  choose(first);
  await open();
  assert.match(element('Message').textContent, /保存した振り返りを開きました/);
  await click(annotationButton('61.999999秒 相手の盾'));
  const url = element('Url');
  const second = element('StreamSecond');
  const link = element('StreamLink');
  const current = element('StreamCurrent');
  assert.equal(url.value, '');
  assert.equal(link.hidden, true);
  assert.equal(current.hidden, true);

  url.value = streamUrl;
  url.oninput();
  assert.equal(second.value, '61.999999');
  assert.equal(link.hidden, false);
  assert.equal(link.href, streamUrl + '&t=61s');
  assert.equal(current.hidden, true);
  assert.equal(current.href, undefined);
  assert.equal(element('StreamPermission').checked, false);

  second.value = '75.125';
  second.oninput();
  assert.equal(link.href, streamUrl + '&t=75s');
  url.value = 'https://youtu.be/SYntheT1c00';
  url.oninput();
  assert.equal(second.value, '75.125');
  assert.equal(link.hidden, false);
  assert.equal(link.href, streamUrl + '&t=75s');
  assert.equal(current.hidden, true);
});

const teamReview = {
  ...review,
  points: [review.points[0], [1, 664, 500_000, 700, 750, null, null, 'partial'],
    [2, 914, 750_000, 500, 740, null, null, 'partial']],
  stream: {...review.stream, end_us: 1_000_000},
  team: {
    schema: 'battle_video_team_v1', engine: '1'.repeat(64), gm: '2'.repeat(64), start: 0,
    shields: [2, 2], steps: [[1, 'fast', 'fast'], [2, 'wait', 'wait']], reserves: [],
    teams: [['quagsire', 'clodsire', 'skarmory'], ['azumarill', 'lanturn', 'noctowl']].map(side =>
      side.map(species => [species, 'WATER_GUN', 'RETURN', 'FRUSTRATION', 0, 15, 15, 40, 1500, null, 0, [0, 0]])),
  },
};
const resultVisual = [60_973_111, 'result', 'win'];
const savedTeamReview = {version: 'v3', saved: {review: teamReview, focus: 0, topic: 'timing',
  visual: [initialVisual, addedVisual, resultVisual]}};

test('a marked time uses the preceding 3-on-3 step and saved practice seeks to the exact mark', async () => {
  const exercise = {
    id: 'saved-exercise', focus: 0, visual_us: addedVisual[0], candidate: 'c'.repeat(64), actions: ['wait'],
    finish: true, start: null, outcome: 'opponent_ko_win', turns: 10,
  };
  const option = {
    id: exercise.candidate, turn: 1, phase: 'turn', actions: [],
    sides: teamReview.team.teams.map(side => ({active: 0, shields: 2, switch_ms: 0,
      team: side.map(([species]) => [species, 100, 100, 0, 0, 0, 0])})),
  };
  const trials = [];
  const harness = reviewHarness(async (operation, args) => {
    if (operation === 'read-video-review') return structuredClone({...savedTeamReview, history: [exercise]});
    assert.equal(operation, 'video-team');
    trials.push(structuredClone(args));
    if (args.candidate === null) return {status: 'ok', options: [option]};
    return {status: 'ok', state: null, steps: [{events: []}], outcome: exercise.outcome, turns: exercise.turns};
  });
  const {choose, element, annotationButton, click, open} = harness;
  choose(first);
  await open();
  const player = await attachOriginal(element);
  const timeline = element('Timeline');
  await click(annotationButton('60.513333秒 相手の盾'));
  assert.equal(player.currentTime, 0.513333);
  assert.equal(timeline.selectedIndex, 1);
  assert.equal(element('TeamPoint').value, '0');
  assert.match(element('TeamAnchor').textContent, /目視注記 60\.513333秒 ／ 試算の開始 60\.123秒/);
  assert.match(element('ConsultBasis').textContent, /注記 60\.513333秒 ／ 観測 60\.623秒/);
  await click(element('TeamInspect'));
  assert.match(element('TeamStatus').textContent, /60\.123秒.*仮定に合う候補 1件/);
  assert.match(element('ConsultBasis').textContent, /注記 60\.513333秒 ／ 観測 60\.623秒/);

  timeline.selectedIndex = 2;
  timeline.onchange();
  assert.equal(player.currentTime, 0.873);
  assert.equal(element('TeamPoint').value, '2');
  const history = element('TeamHistory1');
  assert.match(history.textContent, /注記 60\.513333秒 ／ 試算 60\.123秒/);
  await click(history);
  await settled();
  assert.equal(player.currentTime, 0.513333);
  assert.equal(timeline.selectedIndex, 1);
  assert.equal(element('TeamPoint').value, '0');
  assert.deepEqual(trials, [
    {focus: 0, candidate: null, actions: [], finish: false, save: false, ref: first.ref, version: 'v3'},
    {focus: 0, candidate: exercise.candidate, actions: ['wait'], finish: true, save: false,
      ref: first.ref, version: 'v3'},
  ]);
  assert.match(element('ConsultBasis').textContent, /注記 60\.513333秒.*保存した3対3の練習を参照/);
});

test('consult shows marked evidence and can reopen its source time without recalculation', async () => {
  const {visual} = savedTeamReview.saved;
  const report = {
    focus: 1, visual_us: addedVisual[0], visual, result: 'loss', candidate: null, exercise: null,
    clock: review.clock.slice(0, 2), calculation_id: '3'.repeat(64), analysis: '4'.repeat(64),
    calculation: {status: 'ok', previous: null},
    evidence: teamReview.points.map(([focus, pts, clip_us, own, opponent, , , quality]) => ({
      focus, pts, clip_us, source_us: 60_123_000 + clip_us, hp: [own, opponent], quality, labels: [],
      drops: focus === 2 ? [[0, 200, 1]] : [],
    })),
  };
  const requests = [];
  const {choose, element, annotationButton, click, open} = reviewHarness(async (operation, args) => {
    if (operation === 'read-video-review') return structuredClone(savedTeamReview);
    assert.equal(operation, 'video-consult');
    requests.push(structuredClone(args));
    return structuredClone({status: 'ok', report, ...(args.confirm ? {consultations: [{focus: 1, report,
      questions: args.questions, lineup: args.lineup}]} : {})});
  });
  choose(first);
  await open();
  const player = await attachOriginal(element);
  await click(annotationButton('60.513333秒 相手の盾'));
  await click(element('ConsultStart'));
  assert.deepEqual(requests, [{focus: 1, visual_us: addedVisual[0], candidate: null, exercise: null,
    questions: ['review'], lineup: null, confirm: null, ref: first.ref, version: 'v3'}]);
  const findings = element('ConsultFindings').textContent;
  assert.match(findings, /敗因の候補.*60\.623秒.*記録の結果　負け/);
  assert.match(findings, /目視した結果　60\.973111秒 勝ち。大会記録と異なります/);
  assert.match(findings, /直近の目視注記　60\.513333秒 相手の盾/);
  assert.match(findings, /相談時の目視注記.*解析した観測/);
  assert.match(findings, /試合中の判断（仮定）.*選出（6体から3体）/);
  assert.doesNotMatch(findings, /60\.873秒に自分のHPが低下/);
  element('ConsultQuestion').value = 'intent';
  await click(element('ConsultAsk'));
  assert.match(element('ConsultResponse').textContent, /目視注記　60\.513333秒の相手の盾が手掛かり/);
  await click(element('ConsultSave'));
  assert.deepEqual(requests[1], {...requests[0], questions: ['review', 'intent'], confirm: report.calculation_id});

  await click(annotationButton('60.201秒 自分の交代'));
  const reopen = async () => {
    const button = element('ConsultHistory0');
    button.parentElement.open = true;
    assert.match(button.textContent, /注記 60\.513333秒.*相手の狙いは/);
    await click(button);
    assert.equal(player.currentTime, 0.513333);
    assert.equal(element('Timeline').selectedIndex, 1);
    assert.match(element('ConsultStatus').textContent, /保存時の相談を開きました/);
  };
  await reopen();
  const visualButton = element('ConsultVisual0');
  visualButton.parentElement.open = true;
  assert.equal(visualButton.textContent, '60.201秒 自分の交代');
  await click(visualButton);
  assert.equal(player.currentTime, 0.201);
  assert.equal(element('Timeline').selectedIndex, 0);
  await reopen();
  const observationButton = element('ConsultScene1');
  observationButton.parentElement.parentElement.open = true;
  assert.equal(observationButton.textContent, '60.623秒を確認');
  await click(observationButton);
  assert.equal(player.currentTime, 0.623);
  assert.equal(element('VisualTime').textContent, '');
  assert.equal(requests.length, 2);
});

test('switch candidates show the observed side and PTS, seek without adding marks, and respect the result', async () => {
  const points = [
    [0, 164, 0, 450, 580, null, null, 'partial'],
    [1, 264, 100_000, 440, 575, null, null, 'partial'],
    [2, 364, 200_000, 800, 560, null, null, 'partial'],
    [3, 464, 300_000, 790, 550, null, null, 'partial'],
    [4, 564, 400_000, 770, 910, null, null, 'partial'],
    [5, 664, 500_000, 760, 900, null, null, 'partial'],
  ];
  const requests = [];
  const {choose, element, annotationButton, click, open} = reviewHarness(async (operation, args) => {
    requests.push({operation, ...args});
    return structuredClone({version: 'v1', saved: {review: {...review, points}, focus: 0, topic: 'timing'}});
  });
  choose(first);
  await open();
  const player = await attachOriginal(element);
  const hints = element('SwitchHints');
  assert.equal(hints.hidden, false);
  assert.equal(hints.querySelectorAll('summary')[0].textContent, 'HP表示から見つけた交代候補（2件）');
  hints.open = true;
  const self = element('SwitchHint2');
  const opponent = element('SwitchHint4');
  assert.equal(self.textContent, '自分 60.323秒　HP 44% → 80% ／ PTS 364');
  assert.equal(opponent.textContent, '相手 60.523秒　HP 55% → 91% ／ PTS 564');

  await click(self);
  assert.equal(player.currentTime, 0.323);
  assert.equal(element('Timeline').selectedIndex, 2);
  await click(opponent);
  assert.equal(player.currentTime, 0.523);
  assert.equal(element('Timeline').selectedIndex, 4);
  assert.deepEqual(element('Visual').querySelectorAll('li'), []);
  assert.deepEqual(requests, [{operation: 'read-video-review', ref: first.ref}]);

  const timeline = element('Timeline');
  for (const finishIndex of [3, 4]) {
    timeline.selectedIndex = finishIndex;
    timeline.onchange();
    await click(annotationButton('勝ち'));
    assert.deepEqual(hints.querySelectorAll('button').map(button => button.id), ['tourVideoSwitchHint2']);
  }
  assert.equal(element('Visual').querySelectorAll('li').length, 1);
  assert.match(element('Visual').querySelectorAll('li')[0].textContent, /60\.523秒 勝ち/);
  assert.equal(requests.length, 1);

  choose(null);
  assert.equal(hints.hidden, true);
  assert.equal(hints.textContent, '');
});

test('a manual self-switch suppresses only the HP drop across that switch', async () => {
  const {choose, element, annotationButton, click, open} = reviewHarness(async () => structuredClone(savedTeamReview));
  choose(first);
  await open();
  const timeline = element('Timeline');
  await click(annotationButton('60.513333秒 相手の盾'));
  assert.equal(timeline.selectedIndex, 1);
  assert.match(element('Focus').textContent, /観測　自分HP 70%/);
  assert.doesNotMatch(timeline.options[1].textContent, /HP低下/);
  assert.doesNotMatch(element('Advice').textContent, /自分のHPが29ポイント減少/);

  timeline.selectedIndex = 2;
  timeline.onchange();
  assert.match(timeline.options[2].textContent, /HP低下/);
  assert.match(element('Advice').textContent, /自分のHPが20ポイント減少/);
});

test('changing games ignores a late response containing annotations from the previous game', async () => {
  let finishFirst;
  const call = (operation, {ref}) => {
    assert.equal(operation, 'read-video-review');
    return ref === first.ref ? new Promise(resolve => { finishFirst = resolve; }) : noReview;
  };
  const {choose, element, open} = reviewHarness(call);
  choose(first);
  await open();
  choose(second);
  await open();
  finishFirst(structuredClone(initial));
  await settled();
  assert.equal(element('Game').textContent, second.ref);
  assert.equal(element('Details').hidden, true);
  assert.equal(element('Visual').textContent, '');
  assert.match(element('Message').textContent, /まだ振り返りはありません/);
});
