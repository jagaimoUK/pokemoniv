"use strict";
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {aiSpectatorRosterSnapshot,aiSpectatorRosterStamp,aiSpectatorRegisteredRows,aiSpectatorRequest,validateAiSpectatorResult,aiSpectatorPractice,aiSpectatorEvent,createAiSpectatorPlayback}=require('../pvpoke_party_spectator_ui.js');
const p=species=>({species,fast:'TACKLE',charged1:'SWIFT',charged2:'',atk:1,def:2,hp:3,level_override:20,cp:1000,raw_name:'exclude',private_id:'exclude'});
const own=['a','b','c','d','e','f'].map(p),opp=['g','h','i','j','k','l'].map(p);
const req=aiSpectatorRequest(own,opp,{ruleset:'cp1500-lv50'});
assert.deepEqual(Object.keys(req),['mode','spectator','members','opponents','ruleset']);
assert.deepEqual(req.members[0],{species:'a',fast:'TACKLE',charged1:'SWIFT',charged2:'',atk:1,def:2,hp:3,level_override:20,cp:1000});
assert.throws(()=>aiSpectatorRequest(own.slice(0,5),opp,{ruleset:'cp1500-lv50'}));
assert.throws(()=>aiSpectatorRequest(own,opp,{ruleset:'great_mega'}));
const registryMoves=opp.map(({species,fast,charged1,charged2})=>({species,fast,charged1,charged2}));
let rosterCurrent=true;
const source={opponent:registryMoves,spectatorOpponent:aiSpectatorRosterSnapshot(opp),spectatorStillCurrent:()=>rosterCurrent};
assert.deepEqual(aiSpectatorRegisteredRows(source,registryMoves),aiSpectatorRequest(own,opp,{ruleset:'cp1500-lv50'}).opponents);
assert.notEqual(aiSpectatorRosterStamp(opp),aiSpectatorRosterStamp(opp.map((x,i)=>({...x,cp:i===0?999:x.cp}))));
assert.throws(()=>aiSpectatorRegisteredRows({...source,spectatorOpponent:opp.slice().reverse()},registryMoves));
rosterCurrent=false;assert.throws(()=>aiSpectatorRegisteredRows(source,registryMoves));

const frame=(step,elapsed,leftHp=10,rightHp=10,events=[])=>({step,turn:step+1,elapsed_ms:elapsed,phase:'turn',state:{sides:[{team:own.slice(0,3).map(x=>({species:x.species,hp:leftHp,max_hp:10,energy_points:2,buffs:[0,0],cooldown_ms:0})),active_slot:0,shields:2,switch_timer_ms:0},{team:opp.slice(0,3).map(x=>({species:x.species,hp:rightHp,max_hp:10,energy_points:4,buffs:[0,0],cooldown_ms:0})),active_slot:0,shields:1,switch_timer_ms:0}]},events});
const ev={seq:1,turn:1,kind:'fast',actor:0,species:'a',move_id:'TACKLE',shielded:false};
const r={kind:'ai_spectator',outcome:'opponent_ko_win',frames:[frame(0,0),frame(1,500,10,9,[ev]),frame(2,10500,0,3,[{...ev,seq:2,turn:2,kind:'faint'}])],practice:{quick_three:true,own_members:own.slice(0,3),opponent_members:opp.slice(0,3)}};
const t=validateAiSpectatorResult(r);
assert.deepEqual(t,[['a','b','c'],['g','h','i']]);
const practice=aiSpectatorPractice(r,t);assert.equal(practice.own_members[0].level_override,20);assert.equal(practice.own_members[0].private_id,undefined);
const clone=x=>JSON.parse(JSON.stringify(x));
let bad=clone(r);bad.frames[2].events[0].seq=4;assert.throws(()=>validateAiSpectatorResult(bad));
bad=clone(r);bad.frames[1].state.sides[0].team[0].energy_points=101;assert.throws(()=>validateAiSpectatorResult(bad));
bad=clone(r);bad.frames[1].elapsed_ms=-1;assert.throws(()=>validateAiSpectatorResult(bad));
bad=clone(r);bad.outcome='self_ko_win';assert.throws(()=>validateAiSpectatorResult(bad));
bad=clone(r);bad.practice.opponent_members.reverse();assert.equal(aiSpectatorPractice(bad,t),null);
bad=clone(r);bad.outcome='timeout';bad.frames=bad.frames.slice(0,2);assert.deepEqual(validateAiSpectatorResult(bad),t);
assert.equal(aiSpectatorEvent({...ev,kind:'charged',shielded:true},x=>x,x=>x),'T1 自分 a TACKLE（シールド）');
let id=0,queue=new Map(),paints=[],alive=true;
const clock={setTimeout(fn,ms){const n=++id;queue.set(n,{fn,ms});return n},clearTimeout(n){queue.delete(n)}};
const tick=()=>{const [n,c]=queue.entries().next().value;queue.delete(n);c.fn();return c.ms};
const player=createAiSpectatorPlayback(r.frames,(...a)=>paints.push(a),()=>alive,clock);
player.paint();assert.deepEqual(paints.at(-1),[0,false,1]);player.play();assert.equal(queue.size,1);
assert.equal(tick(),500);assert.deepEqual(paints.at(-1),[1,true,1]);
player.speed(2);assert.equal(queue.values().next().value.ms,5000);player.pause();assert.equal(queue.size,0);
player.seek(2);assert.deepEqual(paints.at(-1),[2,false,2]);player.play();assert.deepEqual(paints.at(-1),[0,true,2]);
assert.equal(tick(),250);assert.equal(tick(),5000);assert.deepEqual(paints.at(-1),[2,false,2]);assert.equal(queue.size,0);
player.seek(-1);player.play();alive=false;tick();assert.equal(queue.size,0);assert.deepEqual(paints.at(-1),[0,false,2]);
console.log('PASS: exact request, unsupported rules, trace bounds/all events, terminal outcome, practice projection, 1/2× playback and end, pause/seek/stale');
const main=fs.readFileSync(path.join(__dirname,'../pvpoke_party_ui.py'),'utf8');
assert.ok(main.includes("if(mode==='spectator')"));assert.ok(main.includes("showAiSpectator(s.result,"));
assert.ok(main.includes("const payload=aiSpectatorRequest(members,opponents,partyRulePayload())"));assert.ok(main.includes('この6体でAI対AIを観戦'));
assert.ok(main.includes("if(mode!=='spectator'&&!resuming"));assert.ok(main.includes('AI_SPECTATOR'));
console.log('PASS: existing app entry, same job, result handler, registered roster path, existing display preservation markers');
// Execute the actual renderer with a minimal DOM, not a browser. Verify exact user-visible
// semantics, paired active states, controls and practice transfer data.
const vm=require('node:vm');
class E{
 constructor(tag,txt='',cls=''){this.tagName=tag;this.textContent=txt??'';this.className=cls||'';this.children=[];this.attrs={};this.dataset={};this.classList={add(){}};this.hidden=false;this.disabled=false;}
 append(...xs){this.children.push(...xs)}
 replaceChildren(...xs){this.children=xs}
 setAttribute(k,v){this.attrs[k]=v}
 contains(x){return this===x||this.children.some(c=>c instanceof E&&c.contains(x))}
 scrollIntoView(){this.scrolled=true}
}
function descendants(e,match){return [e,...e.children.flatMap(c=>c instanceof E?descendants(c,match):[])].filter(match)}
const root=new E('div'),selectionRoot=new E('div');
let inputCurrent=true,practiceCall=null,stop=false;
// WebIDL timer functions reject an arbitrary receiver (unlike the Node mock).
// Exercise the default browser path, not the injected test clock.
const mustBeGlobal=(fn)=>function(){'use strict';if(this!==undefined)throw TypeError('Illegal invocation');return fn(...arguments);};
const context={console,setTimeout:mustBeGlobal(clock.setTimeout),clearTimeout:mustBeGlobal(clock.clearTimeout),
 $:id=>id==='aiSpectator'?root:selectionRoot,
 node:(tag,txt,cls)=>new E(tag,txt,cls),Option:class extends E{constructor(txt,val){super('option',txt);this.value=val;}},
 partyDisplay:x=>'名前-'+x,partyMoveLabel:x=>'技-'+x,
 selectionPracticeLaunchPayload(pane,label,h,p,still){practiceCall={pane,label,h,p,still};return new E('button',label);}};
vm.createContext(context);vm.runInContext(fs.readFileSync(path.join(__dirname,'../pvpoke_party_spectator_ui.js'),'utf8'),context);
context.payload=clone(r);context.handoff={inputsStillMatch:()=>inputCurrent,detached:true};
vm.runInContext('showAiSpectator(payload,handoff)',context);
assert.equal(root.hidden,false);assert.equal(root.scrolled,true);
assert.ok(descendants(root,e=>e.textContent==='先発：名前-a').length);
assert.ok(descendants(root,e=>e.textContent==='控え：名前-b・名前-c').length);
assert.equal(descendants(root,e=>Object.hasOwn(e.attrs,'data-active')).length,2);
assert.ok(descendants(root,e=>e.tagName==='progress').length===12);
root.oninput({stopPropagation(){stop=true}});assert.equal(stop,true);
assert.equal(practiceCall.p.own_members[0].species,'a');assert.equal(practiceCall.h.detached,true);assert.equal(practiceCall.still(),true);
const clickText=text=>descendants(root,e=>e.tagName==='button'&&e.textContent===text)[0].onclick();
alive=true;clickText('再生');clickText('一時停止');assert.equal(queue.size,0);clickText('再生');assert.equal(tick(),500);assert.ok(descendants(root,e=>e.textContent.includes('技-TACKLE')).length);
clickText('一時停止');clickText('次へ');
assert.ok(descendants(root,e=>e.textContent===AI_SPECTATOR_OUTCOME_TEXT()).length);
function AI_SPECTATOR_OUTCOME_TEXT(){return '相手側AIの勝ち（KO）'}
inputCurrent=false;assert.equal(practiceCall.still(),false);
const mirror=clone(r);
for(const f of mirror.frames)f.state.sides[1].team[0].species=own[0].species;
inputCurrent=true;
context.payload=mirror;
vm.runInContext('showAiSpectator(payload,handoff)',context);
const labels=descendants(root,e=>e.tagName==='progress').map(e=>e.attrs['aria-label']);
for(const meter of ['HP','ゲージ']){
 assert.ok(labels.includes('自分の名前-a '+meter));
 assert.ok(labels.includes('相手の名前-a '+meter));
}
assert.equal(new Set(labels).size,12);
console.log('PASS: renderer visible names, 2 active/12 bars, controls, actual event label, result, practice handoff and stale block (mock DOM)');

vm.runInContext(fs.readFileSync(path.join(__dirname,'../pvpoke_party_lines_ui.js'),'utf8'),context);
const counts={tested:1,expected:1,unique:1,wins:0,losses:1,draws:0,unresolved:0};
const fixed={...req,members:own,opponents:opp,fixed_slots:[[0,1,2],[0,1,2]]};
const selected=side=>side.slice(0,3).map(p=>({...p,level:p.level_override}));
const line={...clone(r),selection:{own:selected(own),opponent:selected(opp)},
 comparison:{profile:[{intent:'standard',...counts}],total:counts,probes:[],branches:[]}};
context.validateWinningLines(line,fixed);
assert.equal(context.winningOutcome(line.outcome),'LOSE');
for(const [code,left,right,label] of [['self_ko_win',1,0,'WIN'],['simultaneous_ko',0,0,'DRAW'],
 ['timeout',1,1,null],['turn_limit',1,1,null],['decision_limit',1,1,null]]){
 const replay={...r,outcome:code,frames:[frame(0,0),frame(1,500,left,right)]};
 validateAiSpectatorResult(replay);
 if(label)assert.equal(context.winningOutcome(code),label);
 else assert.match(context.winningOutcome(code),/未確定/);
}
for(const mutate of [x=>x.practice.own_members[0].atk++,x=>x.selection.opponent.reverse(),
 x=>x.comparison.total.tested++,x=>x.outcome='simultaneous_ko']){
 const copy=clone(line);mutate(copy);assert.throws(()=>context.validateWinningLines(copy,fixed));
}
console.log('PASS fixed selections, practice identity, counts, draw and unresolved endings');

// A failed or unrecordable alternative leaves both probes on the standard tab.
inputCurrent=true;
const report=new E('div');
context.report=report;
vm.runInContext('winningSession={result:report,pictures:{}}',context);
const winCounts={...counts,wins:1,losses:0};
const won={...line,seed:1225,outcome:'self_ko_win',frames:[frame(0,0),frame(1,500,3,0)],
 comparison:{...line.comparison,elapsed_ms:1,total:winCounts,profile:[{intent:'standard',...winCounts}]}};
const noWin={...counts,tested:2,expected:2,losses:2};
const counter={...counts,tested:3,expected:3,wins:2};
function displayProbes(alt,reply,limited=false){
 const probes=[{kind:'alternative',counts:alt},{kind:'counter',counts:reply}];
 context.showWinningLines({...won,comparison:{...won.comparison,probes,limited}},{request:fixed,inputsStillMatch:()=>true});
 return descendants(report,e=>e.tagName==='p').map(e=>e.textContent).join('\n');
}
const text=displayProbes(noWin,counter);
assert.match(text,/自分が一手.*0勝 2敗.*2\/2通り/);
assert.match(text,/相手が一手.*自分の成績.*2勝 1敗.*3\/3通り/);
assert.equal(text.match(/勝ち筋.*ありません/g)?.length,1);
assert.doesNotMatch(text,/標準以外|逆転は見つかりません/);
assert.equal(descendants(report,e=>e.tagName==='button'&&e.textContent.includes('練習')).length,1);
assert.equal(descendants(root,e=>e.tagName==='button'&&e.textContent.includes('練習')).length,0);
assert.deepEqual(descendants(report,e=>e.tagName==='progress').map(e=>e.attrs['aria-label']),
 ['a','b','c'].flatMap(id=>['HP','ゲージ'].map(label=>'自分の名前-'+id+' '+label)));
const limited=displayProbes({...noWin,wins:1,losses:1},{...counter,expected:8},true);
assert.match(limited,/1勝 1敗.*2\/2通り/);
assert.match(limited,/相手が一手.*3\/8通り/);
assert.match(limited,/別の勝ち筋は見つかりましたが、再生できません/);
assert.doesNotMatch(limited,/勝ち筋.*ありません|見つかりません/);
const unresolved=displayProbes({...noWin,losses:1,unresolved:1},{...counter,wins:3,losses:0});
assert.match(unresolved,/未決着 1/);
assert.doesNotMatch(unresolved,/勝ち筋.*ありません/);
assert.match(unresolved,/逆転は見つかりません/);
console.log('PASS standard win, two probe summaries, self perspective, one practice action, named meters and limits');
