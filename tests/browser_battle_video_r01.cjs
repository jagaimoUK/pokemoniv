'use strict';
// Scenarios reuse the ordinary authenticated /app/party fixture and SQLite.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

async function checkAppearance({js, find, layout, width}) {
 await layout();
 const issues = await js(`(()=>{
  const root=${find('#tourVideoR01 .video-review-timeline')};
  const issues=[];
  const view=root.getBoundingClientRect();
  for(let parent=root.parentElement; parent && parent.id!=="workspace"; parent=parent.parentElement){
   const bounds=parent.getBoundingClientRect();
   if(view.left<bounds.left-1 || view.right>bounds.right+1)issues.push("outside "+parent.id);
  }
  for(const child of root.querySelectorAll("button,.vr-action,.vr-metric,.vr-move")){
   const bounds=child.getBoundingClientRect();
   if(bounds.width && (bounds.left<view.left-1 || bounds.right>view.right+1 ||
      child.scrollWidth>child.clientWidth+1)){
    issues.push("overflow "+child.className+" ("+child.scrollWidth+"/"+child.clientWidth+
     ", panel "+Math.round(view.width)+") "+child.textContent.trim());
   }
  }
  const rgb=s=>s.match(/[\\d.]+/g).map(Number);
  const lum=c=>c.slice(0,3).map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4)
   .reduce((a,x,i)=>a+x*[.2126,.7152,.0722][i],0);
  for(const node of root.querySelectorAll(".vr-support label,.vr-seek output,.vr-sub,.vr-time-button,.vr-match-state,.vr-axis-labels>span")){
   if(!node.getClientRects().length)continue;
   let bg=rgb(getComputedStyle(node).backgroundColor);
   for(let p=node.parentElement; bg[3]===0 && p; p=p.parentElement)bg=rgb(getComputedStyle(p).backgroundColor);
   const ls=[lum(bg),lum(rgb(getComputedStyle(node).color))];
   const ratio=(Math.max(...ls)+.05)/(Math.min(...ls)+.05);
   if(ratio<4.5)issues.push(node.className+" "+ratio.toFixed(2));
  }
  return [...new Set(issues)];
 })()`);
 assert.deepEqual(issues, [], `${width}px: R01 overflow or contrast`);
}

module.exports = async function runR01({
 width, fixtures, folder, videoRequests, errors, send, js, find, wait, tap, text, has, layout, select, screenshot,
}) {
 const first = '#tourRecordList article:first-child details';
 const entry = first + ' [data-video-ref]';
 const record = first + ' label input';
 const ribbon = '#tourVideoR01';
 const mark = ribbon + ' .vr-support button';
 const player = find('#tourVideoPlayer');
 const slider = ribbon + ' input[type=range]';
 assert.equal(await js('location.pathname'), '/app/party');
 await tap(first + ' summary');
 const attach = async (selector, file) => {
  const {root} = await send('DOM.getDocument');
  const {nodeId} = await send('DOM.querySelector', {nodeId:root.nodeId, selector});
  await send('DOM.setFileInputFiles', {nodeId, files:[file]});
 };
 const fill = (selector, value) => js(`(()=>{
  const input=${find(selector)};
  input.value=${JSON.stringify(String(value))};
  input.dispatchEvent(new Event("input",{bubbles:true}));
 })()`);
 const stable = () => wait(player + '.readyState>0 && !' + player + '.seeking && ' + player + '.paused');
 const openSaved = async () => {
  await tap('#tourDeselectAllRecords');
  if (!await js(find(first) + '.open')) await tap(first + ' summary');
  await tap(entry);
  await has('#tourVideoMessage', '保存した振り返りを開きました');
 };
 const save = async () => {
  await tap('#tourVideoSave');
  await has('#tourVideoMessage', '振り返りを保存しました');
  return videoRequests.filter(r => r.operation === 'save-video-review').at(-1);
 };
 const appearance = () => checkAppearance({js,find,layout,width});

 // Analyse before choosing a game. Clicking an automatic candidate after
 // selecting a game must wait for the canonical record read.
 await tap('#tourVideoLocal > summary');
 const localFile = path.join(fixtures, 'local.mp4');
 const candidate = '#tourVideoLocalGame1';
 await attach('#tourVideoLocalFile', localFile);
 await has('#tourVideoLocalStatus', '試合候補 1件');
 await tap(candidate);
 await has('#tourVideoLocalStatus', '未紐付け');
 await tap(record);
 await tap(candidate);
 await has('#tourVideoLocalStatus', '区間を開きました');
 await has(ribbon, '映像の観測結果です。ターンは未確定です。');
 await stable();
 assert.ok(await js(find('#tourVideoPreview') + '.hidden && !' + find('#tourVideoPreview') + '.hasAttribute("src")'));
 await appearance();

 const transport = ribbon + ' .vr-transport button';
 const speed = ribbon + ' select[aria-label="再生速度"]';
 assert.equal(await js(player + '.playbackRate'), 1);
 await select(speed, 4);
 assert.equal(await js(player + '.playbackRate'), 1.5);
 await tap(ribbon + ' .vr-gear');
 const settings = ribbon + ' dialog[open]';
 await fill(settings + ' [aria-label="戻る秒数"]', 2);
 await fill(settings + ' [aria-label="進む秒数"]', 4);
 await tap(settings + ' .vr-primary');
 await tap(transport + ':last-child');
 await stable();
 assert.equal(await js(player + '.currentTime'), 4);
 await tap(transport + ':first-child');
 await stable();
 assert.equal(await js(player + '.currentTime'), 2);
 await tap(transport + ':nth-child(2)');
 await wait('!' + player + '.paused && ' + player + '.playbackRate===1.5');
 await tap(transport + ':nth-child(2)');
 await stable();
 await select(speed, 2);
 assert.equal(await js(player + '.playbackRate'), 1);

 await js(player + '.currentTime=2.21');
 await stable();
 await tap(mark);
 await has(mark, '外す');
 const localSaved = await save();
 assert.equal(localSaved.viewer.position, 2210000);
 assert.deepEqual(localSaved.viewer.marks, [2210000]);
 assert.equal(localSaved.review.points[localSaved.focus][2], 2000000);
 await openSaved();
 await has(mark, '外す');
 assert.equal(await js(find(slider) + '.value'), '2210000');

 // Reanalyse before selecting the saved game. The same bytes must recover
 // the saved asset, even when the unlinked scan assigned another salt.
 const scanUnlinked = async file => {
  await tap('#tourDeselectAllRecords');
  await attach('#tourVideoLocalFile', file);
  await has('#tourVideoLocalStatus', '試合候補 1件');
  if (!await js(find(first) + '.open')) await tap(first + ' summary');
  await tap(record);
  await tap(candidate);
 };
 await scanUnlinked(localFile);
 await has('#tourVideoLocalStatus', '区間を開きました');
 await has(mark, '外す');
 const reopened = await save();
 assert.equal(reopened.review.asset, localSaved.review.asset);
 assert.match(reopened.previous, /^[a-f0-9]{64}$/);
 assert.deepEqual(reopened.viewer, localSaved.viewer);

 await scanUnlinked(path.join(fixtures, 'different.mp4'));
 await has('#tourVideoMessage', '保存した試合の録画と異なります');
 assert.ok(await js(player + '.hidden'));
 assert.equal(videoRequests.filter(r => r.operation === 'save-video-review').length, 2);

 const rounded = structuredClone(localSaved.review);
 rounded.stream.end_us += 800;
 const roundedFile = path.join(folder, 'rounded.json');
 fs.writeFileSync(roundedFile, JSON.stringify(rounded));
 await attach('#tourVideoImport', roundedFile);
 await has('#tourVideoMessage', '未保存です');
 await attach('#tourVideoOriginal', localFile);
 await stable();
 await fill(slider, rounded.stream.end_us - 1);
 await stable();
 assert.ok(await js('!' + player + '.hidden && ' + player + '.currentTime===' + player + '.duration'));
 await tap(transport + ':first-child');
 await stable();
 await tap(transport + ':last-child');
 await stable();
 assert.ok(await js('!' + player + '.hidden && ' + player + '.currentTime===' + player + '.duration'));

 const android = path.join(fixtures, width === 1280 ? 'android-4096.json' : 'android.json');
 if (width === 1280) assert.ok(fs.statSync(android).size > 480000);
 const androidDoc = JSON.parse(fs.readFileSync(android, 'utf8'));
 await attach('#tourVideoImport', android);
 await has('#tourVideoR01', '観測時刻');
 await select('#tourVideoTimeline', androidDoc.points.length - 1);
 const androidSave = await save();
 assert.deepEqual(androidSave.review, androidDoc);
 assert.equal(androidSave.viewer.position, androidDoc.points.at(-1)[1]);
 await openSaved();
 assert.equal(await js(find('#tourVideoTimeline') + '.selectedIndex'), androidDoc.points.length - 1);
 await appearance();

 await attach('#tourVideoImport', path.join(fixtures, 'practice.json'));
 await has('#tourVideoMessage', '未保存です');
 await fill(slider, 850000);
 await has('#tourVideoTeamAnchor', '選択時刻 0.850秒 ／ 試算の開始 0.500秒');
 await tap(mark);
 const practiceSave = await save();
 assert.equal(practiceSave.focus, 2);
 assert.equal(practiceSave.viewer.position, 850000);
 assert.deepEqual(practiceSave.visual, []);
 await openSaved();
 await has('#tourVideoTeamAnchor', '選択時刻 0.850秒 ／ 試算の開始 0.500秒');
 await has('#tourVideoConsultBasis', '選択時刻 0.850秒 ／ 観測 1.000秒');
 await tap(ribbon + ' .vr-footer .vr-primary');
 await has('#tourVideoTeamStatus', '0.500秒');
 await tap('#tourVideoTeamStart0');
 await has('#tourVideoTeamBoard', '自分 quagsire');
 assert.equal(videoRequests.findLast(r => r.operation === 'video-team').focus, 1);
 await screenshot('r01-practice');
 await appearance();
 assert.doesNotMatch(JSON.stringify(videoRequests), /\.mp4|data:video|blob:|file:|source_identity/);
 assert.deepEqual(errors, []);
 console.log(width, 'PASS R01 local candidate, stop/bookmark/restore, rounded end, Android v2, layout and practice');
};

module.exports.checkAppearance = checkAppearance;
