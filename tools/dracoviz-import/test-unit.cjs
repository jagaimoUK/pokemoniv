const {test}=require('node:test'),assert=require('node:assert/strict');
const {captureDracovizVisible:read}=require('./observed');
const route='https://www.dracoviz.gg/en/tournament/123456789abc';
// Minimal DOM-shaped fixture for the selectors and visible text used by the
// adapter. This is not a real browser test.
class E{
 constructor(tag,text=''){this.tagName=this.nodeName=tag.toUpperCase();this.nodeType=1;this.textContent=text;this.children=[];this.childNodes=[];this.hidden=false;this.alt=''}
 append(e){if(typeof e==='string') e={nodeType:3,nodeName:'#text',textContent:e};else{e.parentElement=this;this.children.push(e)}this.childNodes.push(e);return e}
 get innerText(){return [this.textContent,...this.childNodes.map(n=>n.nodeType===1?n.innerText:n.textContent)].filter(Boolean).join('\n')}
 getClientRects(){return this.closest('[hidden],[aria-hidden=true]')?[]:[{}]}
 closest(){return this.hidden?this:this.parentElement?.closest()}
 querySelectorAll(selector){let direct=selector.startsWith(':scope > ');let name=selector.replace(':scope > ','').replace('[alt]','').toUpperCase();let nodes=direct?this.children:this.children.flatMap(c=>[c,...c.querySelectorAll('*')]);return nodes.filter(e=>name==='*'||e.tagName===name)}
 querySelector(s){return this.querySelectorAll(s)[0]??null}
}
global.getComputedStyle=()=>({visibility:'visible'});
const add=(p,t,v)=>p.append(new E(t,v));
const image=(p,alt)=>{const e=add(p,'img');e.alt=alt}
function fixture(o={}){
 const root=new E('document');add(root,'h1','Example tournament');const n=o.n??2;add(root,'p',(o.declared??n)+' Players');const list=add(root,'div');
 for(let i=0;i<n;i++){
  const card=add(add(list,'div'),'div'),header=add(card,'div');add(add(header,'div'),'h4',o.sameName?'Same':'Player '+i);add(header,'button','View Profile');
  if(i>=(o.empty??n))continue;
  const grid=add(card,'div');
  for(let j=0;j<(o.badSlots&&i===0?5:6);j++){
   const slot=add(grid,'div'),icon=add(slot,'div');if(o.purified&&j===0)image(icon,'purified');
   const d=add(slot,'div');add(d,'h5','Species '+j);const p=add(d,'p');
   if(!o.noCp)add(p,'div','CP: '+(o.cp1&&j===0?1:1500));
   const fast=add(p,'div');image(fast,'fighting');fast.append(' Low Kick');
   const charge=add(p,'div');if(o.noIcon&&j===0)charge.append(' RAW_MOVE');else{image(charge,'fire');charge.append(' Weather Ball')}
   add(charge,'br');if(o.single&&j===0)charge.append(' None');else{image(charge,'steel');charge.append(' Iron Head')}
  }
  if(o.hidden){add(grid,'h5','Hidden slot').hidden=true}
 }
 if(o.rounds){const section=add(root,'section');add(section,'h3','Round 1');const row=add(section,'div');['1','First','2','Second','1'].forEach(x=>add(row,'div',x));const bye=add(section,'div');['2','Third','1','Bye','0','*Host has edited this outcome'].forEach(x=>add(bye,'div',x))}
 return root;
}
const cap=(o={},url=route)=>read(fixture(o),url)
test('110 complete + 3 unavailable roster boundaries',()=>{const x=cap({n:113,empty:110});assert.equal(x.players.length,113);assert.equal(x.players.flatMap(p=>p.slots).length,660);assert.equal(x.players.filter(p=>!p.slots.length).length,3);assert.equal(x.rounds.length,0);assert.equal(x.nativeTournamentId,'123456789abc')});
test('same name distinguished in snapshot, deterministic replay',()=>{const root=fixture({sameName:true});const x=read(root,route);assert.deepEqual(x.players.map(p=>p.snapshotParticipantIndex),[0,1]);assert.deepEqual(x,read(root,route))});
test('CP1, missing type, explicit None and purified',()=>{const x=cap({cp1:true,single:true,noIcon:true,purified:true}).players[0].slots[0];assert.equal(x.cp,1);assert.deepEqual(x.moves[1],{raw:'RAW_MOVE',label:'RAW_MOVE',type:null});assert.deepEqual(x.moves[2],{raw:'None',label:null,type:null});assert.deepEqual(x.marks,['purified'])});
test('hidden slots excluded',()=>assert.equal(cap({hidden:true}).players[0].slots.length,6));
test('missing CP, set and bye raw; never fabricate games or picks',()=>{const x=cap({noCp:true,rounds:true,n:3});assert.equal(x.players[0].slots[0].cp,null);assert.deepEqual(x.rounds[0].rows[1],['2','Third','1','Bye','0','*Host has edited this outcome']);assert.equal(x.games,undefined);assert.equal(x.players[0].selected,undefined)});
test('wrong origin rejected',()=>assert.throws(()=>cap({},'https://invalid.example/en/tournament/123456789abc'),/Dracoviz route/));
test('wrong id rejected',()=>assert.throws(()=>cap({},'https://www.dracoviz.gg/en/tournament/01234567-abcd-1234-abcd-123456789abc'),/Dracoviz route/));
test('incomplete participant list rejected',()=>assert.throws(()=>cap({declared:3}),/count incomplete/));
test('partial roster rejected',()=>assert.throws(()=>cap({badSlots:true}),/roster boundary/));
test('typed Weather Ball preserved',()=>assert.deepEqual(cap().players[0].slots[0].moves[1],{raw:'Weather Ball',label:'Weather Ball',type:'fire'}));
function detach(e){let p=e.parentElement;p.children=p.children.filter(x=>x!==e);p.childNodes=p.childNodes.filter(x=>x!==e);return e}
test('duplicate names within one detail cannot pass six slot count',()=>{const root=fixture({n:1});const [a,b]=root.querySelectorAll('h5');detach(b.parentElement.parentElement);add(a.parentElement,'h5','Other species');assert.equal(root.querySelectorAll('h5').length,6);assert.throws(()=>read(root,route),/slot boundary/)});
test('two details within one card cannot share a purified marker',()=>{const root=fixture({n:1,purified:true});const [a,b]=root.querySelectorAll('h5');const card=b.parentElement.parentElement;const detail=detach(b.parentElement);detach(card);a.parentElement.parentElement.append(detail);assert.equal(root.querySelectorAll('h5').length,6);assert.throws(()=>read(root,route),/slot boundary/)});
test('two move containers are ambiguous',()=>{const root=fixture({n:1});add(root.querySelector('h5').parentElement,'p','CP: 1300');assert.throws(()=>read(root,route),/slot boundary/)});
test('empty bracket is not observed, not zero matches',()=>{const root=fixture({n:3,rounds:true});assert.equal(read(root,route).bracketCoverage,'visible_rows');root.querySelector('section').hidden=true;assert.equal(read(root,route).bracketCoverage,'not_observed');assert.equal(read(fixture({n:3}),route).bracketCoverage,'not_observed')});
test('round header with no rows is not observed',()=>{const root=fixture({n:3,rounds:true});const section=root.querySelector('section');for(const child of section.children.slice(1))detach(child);const result=read(root,route);assert.equal(result.rounds.length,1);assert.deepEqual(result.rounds[0].rows,[]);assert.equal(result.bracketCoverage,'not_observed')});
