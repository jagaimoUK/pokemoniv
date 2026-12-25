'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const filename = path.join(__dirname,'..','pvpoke_battle_video_visual.js');
const api = vm.runInNewContext(fs.readFileSync(filename,'utf8'),{},{filename});
const {validate,edit,nearest} = api;
let count = 0;
function eq(actual,expected) {
  count++;
  if (JSON.stringify(actual) !== JSON.stringify(expected)) throw Error('check '+count+' got '+JSON.stringify(actual));
}
function rejects(fn) {
  try { fn(); } catch { count++; return; }
  throw Error('missing rejection '+(count+1));
}
const lo = 9887654321, hi = lo+2000;
const row = (i,a='self',k='switch') => [lo+i,a,k];
const valid = rows => validate(rows,lo,hi);
const change = (rows,r,remove=false) => edit(rows,lo,hi,r,remove);
const shield = (i,a) => row(i,a,'shield'), result = (i,k='win') => row(i,'result',k);
const legal = [row(0),shield(1),shield(2,'opponent'),shield(3),shield(4,'opponent'),result(1999,'draw')];
eq(valid([]),true);
eq(valid(legal),true);
for (const k of ['win','loss','draw','interrupt','unknown']) eq(valid([result(12,k)]),true);
const both = [row(12),row(12,'opponent')];
eq(valid(both),true);
eq(valid([...both,result(12)]),true);
const many = Array.from({length:128},(_,i) => row(i));
eq(valid(many),true);
for (const rows of [
  null,[null],[[lo,'self']],[[...row(0),'extra']],[row(-1)],[row(2000)],[row(0.5)],
  [[String(lo),'self','switch']],[row(Infinity)],[row(0,'either')],[row(0,'self','win')],
  [result(0,'shield')],[row(1),row(0)],[row(0),row(0)],[...legal.slice(0,5),shield(5)],
  [...legal.slice(0,5),shield(5,'opponent')],[result(0),result(1,'loss')],[result(0),row(1)]
]) eq(valid(rows),false);
const first = Object.freeze(row(5)), later = Object.freeze(row(17)), last = Object.freeze(result(31));
const original = Object.freeze([later,last]), sorted = Object.freeze(change(original,first));
eq(sorted,[first,later,last]);
eq(change(sorted,[...first]),sorted);
eq(change(many,row(0)),many);
eq(change(sorted,result(32)),[first,later,result(32)]);
eq(change(sorted,result(23,'interrupt')),[first,later,result(23,'interrupt')]);
eq(change(sorted,first,true),[later,last]);
eq(change(sorted,last,true),[first,later]);
eq(change(sorted,row(6),true),sorted);
eq(original,[later,last]);
for (const r of [row(2000),row(32),result(16,'loss')]) rejects(() => change(sorted,r));
rejects(() => change(legal,shield(5)));
eq(change(many,row(128)),[...many,row(128)]);
eq(valid([...many,row(128)]),true);
eq(nearest([],lo),-1);
eq(nearest([lo+5],hi),0);
for (const [t,i] of [[0,0],[8,0],[9,1],[11,1],[15,1],[16,2],[2000,2]])
  eq(nearest([lo+5,lo+11,lo+20],lo+t),i);
console.log('logic',count);
count = 0;
const doc = {createElement(tag) {
  return {tag,ownerDocument:doc,style:{},children:[],textContent:'',setAttribute(){},
    append(...xs){ this.children.push(...xs); },replaceChildren(...xs){ this.children = xs; }};
}};
const host = doc.createElement('div');
function button(label,node=host) {
  if (node.tag === 'button' && node.textContent.includes(label)) return node;
  for (const child of node.children) {
    const found = button(label,child);
    if (found) return found;
  }
  if (node === host) throw Error('missing '+label);
}
let fileUs = 12500000;
const changes = [], seeks = [];
const events = Object.freeze([Object.freeze([2,'opponent','switch']),Object.freeze([3,'result','draw'])]);
const opts = {originUs:60000000,startUs:11000000,endUs:16500000,
  observationsUs:[11000000,12400000,12600000,16000000],events,rows:[],
  position:() => fileUs,seek:p => seeks.push(p),change:rs => changes.push(rs)};
const panel = api.mount(host,opts);
eq(panel.snapshot(),[]);
eq(changes.length,0);
for (const s of ['自分の交代','相手の交代','自分の盾','相手の盾','勝ち','負け','引分','中断','不明']) button(s);
const click = s => button(s).onclick();
click('自分の交代');
const expected = [[72500000,'self','switch']];
eq(panel.snapshot(),expected);
eq(changes,[expected]);
panel.snapshot()[0][1] = 'opponent';
changes[0][0][2] = 'shield';
eq(panel.snapshot(),expected);
click('自分の交代');
fileUs = 10999999;
click('相手の盾');
fileUs = 16500000;
click('相手の盾');
eq(changes.length,1);
eq(panel.snapshot(),expected);
click('72.500秒');
eq(seeks.length,1);
const p = seeks[0];
eq([p.streamUs,p.fileUs,p.gameUs,p.index],[72500000,12500000,1500000,1]);
click('取り消す');
eq(panel.snapshot(),[]);
eq(changes.slice(1),[[]]);
fileUs = 16000000;
click('勝ち');
const saved = panel.snapshot();
eq(saved,[[76000000,'result','win']]);
eq(changes.slice(2),[saved]);
eq(events,[[2,'opponent','switch'],[3,'result','draw']]);
const oldAdd = button('自分の交代'), oldSeek = button('76.000秒');
const reopened = api.mount(host,{...opts,rows:JSON.parse(JSON.stringify(saved))});
panel.destroy();
eq(reopened.snapshot(),saved);
fileUs = 12500000;
oldAdd.onclick();
oldSeek.onclick();
eq(changes.length,3);
eq(seeks.length,1);
eq(reopened.snapshot(),saved);
click('76.000秒');
eq(seeks.length,2);
reopened.destroy();
console.log('panel',count);
count = 0;
const axis = api.timeline(opts);
const proof = axis.evidence([[72500000,'opponent','switch'],...saved],events);
eq(proof[0].reference,{streamUs:72600000,kind:'switch',deltaUs:100000});
eq(proof[0].observationDeltaUs,-100000);
eq([proof[1].kind,proof[1].reference.kind],['win','draw']);
const wide = api.timeline({originUs:3600123000,startUs:15000367,endUs:17000367,
  observationsUs:[15000367,15042000,16123987]});
eq(wide.record([],15000367,'self','switch'),[[3615123367,'self','switch']]);
eq(wide.at(3615123367).gameUs,0);
rejects(() => wide.evidence(saved,events));
for (const t of [15000366,17000367]) rejects(() => wide.record([],t,'opponent','shield'));
console.log('time',count);
