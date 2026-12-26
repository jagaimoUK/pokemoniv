'use strict';

const assert = require('node:assert/strict');

// Runs inside the existing local-only browser fixture after opening game two
// from the synthetic two-game playlist. Its file interval is [11, 16.5)
// seconds and the file starts 60 seconds into the source stream.
module.exports = async function visualReview({
 width, conf, first, mp4, calls, videoRequests, errors, send, js, find, wait, tap, text, has, layout, attach,
}) {
 const host = '#tourVideoVisual';
 const player = find('#tourVideoPlayer');
 const status = host + ' [role=status]';
 const saves = () => videoRequests.filter(r => r.operation === 'save-video-review');
 const seek = async seconds => {
  await js(player + '.currentTime=' + seconds);
  await wait(player + '.paused && !' + player + '.seeking && Math.abs(' + player + '.currentTime-' + seconds + ')<0.000002');
 };
 const awaitSeek = seconds =>
  wait(player + '.paused && !' + player + '.seeking && Math.abs(' + player + '.currentTime-' + seconds + ')<0.000002');
 const control = (caption, tag = 'button', attribute = 'textContent') => `(() => {
  const root = ${find(host)};
  const el = [...root.querySelectorAll(${JSON.stringify(tag)})].find(e =>
   ${attribute === 'textContent' ? 'e.textContent' : 'e.getAttribute("aria-label")'} === ${JSON.stringify(caption)});
  if (!el) return null;
  let selector = "";
  for (let n = el; n !== root; n = n.parentElement)
   selector = " > :nth-child(" + ([...n.parentElement.children].indexOf(n) + 1) + ")" + selector;
  return ${JSON.stringify(host)} + selector;
 })()`;
 const press = async (caption, tag, attribute) => {
  const selector = await js(control(caption, tag, attribute));
  assert.ok(selector, 'missing video annotation control ' + caption);
  await tap(selector);
 };
 const countRows = () => js('document.querySelectorAll("' + host + ' ol li").length');
 const openRecord = async game => {
  if (!await js(find(first) + '.open')) await tap(first + ' summary');
  await tap(first + ' .tour-record-review-entry:nth-of-type(' + game + ') label input');
  await tap('#tourVideoOpen');
 };
 const caption = await text('#tourVideoGame');
 const before = calls.length;
 await has(host, '映像を見て記録');
 await layout();
 assert.equal(await countRows(), 0);
 await js(player + '.currentTime=16.5');
 await awaitSeek(11);
 assert.equal(await countRows(), 0);
 await press('相手の交代');
 await has(status, '71.000秒に相手の交代を追加しました');

 // The exact manual time 72.625s is between two measured frames.
 await seek(12.625);
 await has('#tourVideoAlign', '72.625秒');
 assert.equal(await js(find('#tourVideoSave') + '.disabled'), true);
 await press('自分の交代');
 await has(status, '72.625秒に自分の交代を追加しました');
 await has(host, '配信 72.625秒 ／ 試合内 1.625秒');
 await press('自分の交代');
 await has(status, '同じ時刻に記録済みです');
 await seek(13.125);
 await press('相手の盾');
 await seek(13.625);
 await press('相手の盾');
 await seek(14.125);
 await press('相手の盾');
 await has(status, '相手の盾は2回記録済み');
 await seek(15.125);
 await press('勝敗を記録・訂正', 'summary');
 await press('不明');
 await press('勝ち');
 await has(status, '75.125秒に勝ちを追加しました');
 await seek(15.625);
 await press('自分の盾');
 await has(status, '勝敗の後に交代や盾');
 assert.equal(await countRows(), 5);
 await tap('#tourVideoStreamGame1');
 await awaitSeek(2);
 assert.equal(await countRows(), 0);
 await tap('#tourVideoStreamGame2');
 await awaitSeek(11);
 assert.equal(await countRows(), 5);
 assert.equal(calls.length, before, 'editing annotations stays on the device until save');
 await layout();
 await press('72.625秒 自分の交代');
 await awaitSeek(12.625);
 await tap('#tourVideoSave');
 await has('#tourVideoMessage', '振り返りを保存しました');
 const expected = [
  [71000000, 'opponent', 'switch'],
  [72625000, 'self', 'switch'],
  [73125000, 'opponent', 'shield'],
  [73625000, 'opponent', 'shield'],
  [75125000, 'result', 'win'],
 ];
 assert.equal(saves().length, 1);
 const saved = saves()[0];
 assert.deepEqual(saved.visual, expected);
 assert.equal(saved.review.clock[3], 11000000);
 assert.equal(saved.review.stream.end_us, 16500000);
 assert.equal(saved.review.stream.offset_us, 60000000);
 assert.ok(saved.review.points.every(point => point[2] !== 1625000));
 assert.equal(await text('#tourVideoGame'), caption);
 await tap('#tourVideoConsultStart');
 await has('#tourVideoConsultFindings', '72.625秒 自分の交代');
 await has('#tourVideoConsultFindings', '大会記録と異なります');
 await tap('#tourVideoConsultSave');
 await has('#tourVideoConsultStatus', '相談を保存しました');
 assert.equal(videoRequests.at(-1).visual_us, 72625000);
 assert.equal(videoRequests.at(-1).visual, undefined, 'consultation derives evidence from saved marks');
 await layout();

 await tap('#tourDeselectAllRecords');
 assert.ok(await js(find('#tourVideoReview') + '.hidden'));
 assert.ok(await js(player + '.hidden && !' + player + '.hasAttribute("src")'));
 assert.equal(await countRows(), 0);
 assert.equal(await text('#tourVideoMessage'), '');
 assert.equal(await text('#tourVideoVisualTime'), '');
 await send('Page.reload');
 await tap('.tabs [data-tab=selection]');
 await tap('#tourContinueAnalysis');
 await tap('#tourReadRecords');
 await tap('#tourRegistryKey');
 await send('Input.insertText', {text:conf.key});
 await tap('#tourRegistryReconnect button');
 await openRecord(1);
 await has('#tourVideoMessage', '保存した振り返りを開きました');
 for (const label of ['71.000秒 相手の交代','72.625秒 自分の交代','73.125秒 相手の盾','73.625秒 相手の盾','75.125秒 勝ち'])
  await has(host, label);
 assert.equal(await countRows(), 5);
 assert.equal(await text('#tourVideoGame'), caption);
 await press('73.125秒 相手の盾');
 await has('#tourVideoVisualTime', '元動画を開くとこの位置に戻ります');
 assert.equal(await js(find('#tourVideoStreamSecond') + '.valueAsNumber'), 73.125);
 assert.equal(await js(find('#tourVideoUrl') + '.value'), '');
 assert.ok(await js(find('#tourVideoStreamCurrent') + '.hidden'));
 await attach('#tourVideoOriginal', mp4);
 await has('#tourVideoPlayback', '照合済み');
 await awaitSeek(13.125);
 await press('75.125秒 勝ち');
 await awaitSeek(15.125);
 await tap('#tourVideoConsultHistory summary');
 await tap('#tourVideoConsultHistory0');
 await has('#tourVideoConsultStatus', '保存時の相談');
 await awaitSeek(12.625);
 await tap('#tourVideoConsultFindings details:first-of-type > summary');
 await tap('#tourVideoConsultVisual2');
 await awaitSeek(13.125);
 await layout();

 await press('73.625秒 相手の盾を取り消す', 'button', 'aria-label');
 await has(status, '73.625秒 相手の盾を取り消しました');
 assert.equal(await countRows(), 4);
 assert.equal(saves().length, 1);
 await tap('#tourVideoSave');
 await has('#tourVideoMessage', '振り返りを保存しました');
 assert.equal(saves().length, 2);
 assert.equal(saves()[1].ref, saved.ref);
 assert.deepEqual(saves()[1].review, saved.review, 'manual annotations do not alter measured or calculated data');
 assert.deepEqual(saves()[1].visual, expected.filter((_, i) => i !== 3));

 await tap('#tourDeselectAllRecords');
 await openRecord(2);
 await has('#tourVideoMessage', 'まだ振り返りはありません');
 assert.notEqual(await text('#tourVideoGame'), caption);
 assert.equal(await countRows(), 0);
 assert.equal(await text('#tourVideoConsultHistory'), '');
 assert.ok(await js(player + '.hidden && !' + player + '.hasAttribute("src")'));
 await tap('#tourDeselectAllRecords');
 await openRecord(1);
 await has('#tourVideoMessage', '保存した振り返りを開きました');
 assert.equal(await countRows(), 4);
 await has(host, '73.125秒 相手の盾');
 assert.doesNotMatch(await text(host), /73\.625秒 相手の盾/);
 assert.equal(await text('#tourVideoGame'), caption);
 assert.doesNotMatch(JSON.stringify(videoRequests), /\.mp4|youtube|data:video|blob:|file:|source_identity/);
 assert.deepEqual(errors, []);
 await layout();
 console.log(width, 'PASS visual switch, shield and outcome; exact source seek; bounds, cancellation and record isolation');
};
