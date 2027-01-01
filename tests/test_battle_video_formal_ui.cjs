const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),path=require('path');
const base=path.resolve(__dirname,'..');
// Same synthetic review shape as test_battle_video_archive.review; no real recording.
const doc={schema:'battle_video_review_v2',asset:'f'.repeat(64),method:'portrait',sampled:true,clock:[1,1000,0,0],engine:null,windows:[],events:[],points:Array.from({length:8},(_,i)=>[i,i*500,i*500000,700,900,300,200,'ok'])};
const wrap={schema:'battle_video_batch_import_v1',artifact_class:'approved_formal_observations',formal_receipt_sha256:'d'.repeat(64),record_ref:'ownerA-m1',source_sha256:'a'.repeat(64),candidate_sha256:'c'.repeat(64),review:doc};
function search(e,p){return p(e)?e:e.children.map(x=>search(x,p)).find(Boolean)}
class E{
 constructor(tag,text=''){this.tagName=tag.toUpperCase();this.textContent=text;this.style={};this.children=[];this.dataset={};this.attributes={};this.classList={add(){},remove(){},toggle(){},contains(){return false}};this._value='';this._selected=0;this.hidden=false;this.ownerDocument=document;this.readyState=0;this.paused=true;}
 add(e){this.append(e)} get options(){return this.children} after(){} before(){} remove(){if(this.parent)this.parent.children=this.parent.children.filter(e=>e!==this)} appendChild(e){this.append(e);return e}
 append(...els){for(let e of els){if(typeof e==='string')e=n('text',e);if(e){e.parent=this;this.children.push(e)}}}
 prepend(...els){this.children.unshift(...els)}
 replaceChildren(...els){this.children=[];this._selected=0;this.append(...els)}
 setAttribute(k,v){this.attributes[k]=String(v)} getAttribute(k){return this.attributes[k]??null}
 toggleAttribute(k,b){if(b)this.setAttribute(k,'');else this.removeAttribute(k)}
 removeAttribute(k){delete this.attributes[k]} addEventListener(){} removeEventListener(){}
 querySelectorAll(){return []} querySelector(s){return s.startsWith('#')?search(this,e=>e.id===s.slice(1)):null}
 pause(){} load(){} focus(){} scrollIntoView(){} getBoundingClientRect(){return {width:390,height:40,left:0,top:0}}
 get childNodes(){return this.children} get firstChild(){return this.children[0]??null}
 get selectedIndex(){return this._selected} set selectedIndex(i){this._selected=i}
 get value(){return this.tagName==='SELECT'?(this.children[this._selected]?._value??''):this._value}
 set value(v){this._value=v;if(this.tagName==='SELECT'){let i=this.children.findIndex(e=>e._value===v);if(i>=0)this._selected=i;}}
}
const n=(t,v)=>new E(t,v),document={createElement:n,createTextNode:v=>n('text',v),createElementNS:(_,t)=>n(t),addEventListener(){}};
const find=(host,id)=>search(host,e=>e.id===id);
const scripts=['pvpoke_battle_video_stream.js','pvpoke_battle_video_mp4.js','pvpoke_battle_video_stream_ui.js','pvpoke_battle_video_team_ui.js','pvpoke_battle_video_consult_ui.js','pvpoke_battle_video_projection.js','pvpoke_battle_video_timeline.js','pvpoke_battle_video_local.js'];
const code=f=>fs.readFileSync(path.join(base,f),'utf8'),tick=()=>new Promise(r=>setImmediate(r));
const tests=[];function ok(t,v){assert(v,t);tests.push(t)}
(async()=>{
 const host=n('div'),calls=[];let rejectFormal=true,formalError={status:503};
 const call=async(op,args)=>{calls.push({op,args:structuredClone(args)});if(op==='read-video-review')return {version:null,saved:null};if(op==='save-formal-video-review'&&rejectFormal)throw formalError;return {version:'fixture-version',saved:{review:args.import?.review??args.review,focus:args.focus,topic:args.topic,visual:args.visual??[],viewer:args.viewer}}};
 const context=vm.createContext({console,URL,CSS:{escape:v=>String(v)},setTimeout,clearTimeout,WeakMap,Set,Map,structuredClone,Option:function(v,k){let e=n('option',v);e.value=k;return e;},document,node:n,partyDisplay:id=>id,host,call,fail:e=>{find(host,'tourVideoMessage').textContent='fixture denied '+e.status}});
 vm.runInContext('const battleVideoVisual = '+code('pvpoke_battle_video_visual.js')+';\n'+scripts.map(code).join('\n')+'\n'+fs.readFileSync(path.join(base,'pvpoke_battle_video_review_ui.js'),'utf8'),context);
 vm.runInContext('const choose=battleVideoReview({host,call,valid:()=>true,caption:r=>"fixture",fail});choose({ref:"ownerA-m1",picks:[]});',context);
 const get=id=>find(host,'tourVideo'+id);
 get('Open').onclick();await tick();ok('explicit read',calls.length===1&&calls[0].op==='read-video-review');
 async function load(value){const raw=JSON.stringify(value);get('Import').files=[{size:Buffer.byteLength(raw),text:async()=>raw}];await get('Import').onchange()}
 await load(wrap);ok('formal import creates preview only',calls.length===1&&get('Message').textContent.includes('正式取込候補'));
 ok('ordinary observation still rendered',get('Focus').textContent.includes('観測'));
 get('Save').onclick();await tick();let x=calls.at(-1);
 ok('formal save contains exact wrapper, not raw duplicate',x.op==='save-formal-video-review'&&!('review'in x.args)&&JSON.stringify(x.args.import)===JSON.stringify(wrap));
 ok('disabled response never falls back',calls.length===2&&get('Message').textContent.includes('自動保存しません'));
 get('Save').onclick();await tick();ok('explicit retry retains wrapper',calls.length===3&&JSON.stringify(calls.at(-1).args.import)===JSON.stringify(wrap));
 formalError={status:403,code:'formal_receipt_invalid'};get('Save').onclick();await tick();
 ok('receipt denial distinct from session auth error',get('Message').textContent.includes('証明を確認できません')&&get('Message').textContent.includes('自動保存しません'));
 formalError={status:403,code:'origin_not_allowed'};get('Save').onclick();await tick();
 ok('unrelated 403 retains existing auth handler',get('Message').textContent==='fixture denied 403');
 rejectFormal=false;get('Save').onclick();await tick();ok('formal success displays distinct state',get('Message').textContent.includes('正式な録画資料を保存'));
 await load(wrap.review);ok('raw input remains raw preview',get('Message').textContent==='未保存です。試合と時刻を確認してください。');
 get('Save').onclick();await tick();x=calls.at(-1);ok('raw save remains existing operation without wrapper',x.op==='save-video-review'&&!('import'in x.args));
 const withCaption=structuredClone(wrap);withCaption.review.caption_candidates=[[withCaption.review.windows[0]?.[1]??0,'entry_candidate','synthetic_mon',null]];
 await load(withCaption);ok('actual caption remains uncertain and visible',get('Focus').textContent.includes('映像文字の候補')&&get('Focus').textContent.includes('側・実行は未確定'));
 get('Save').onclick();await tick();ok('formal caption candidate preserved in exact wrapper',JSON.stringify(calls.at(-1).args.import.review.caption_candidates)===JSON.stringify(withCaption.review.caption_candidates));
 await load(wrap);vm.runInContext('choose({ref:"ownerB-m1",picks:[]})',context);
 get('Open').onclick();await tick();let before=calls.length;
 await load(wrap);ok('different record wrapper rejected before any request',calls.length===before&&get('Message').textContent.includes('形式を確認'));
 await load(wrap.review);get('Save').onclick();await tick();ok('record change clears retained formal wrapper',calls.at(-1).op==='save-video-review'&&calls.at(-1).args.ref==='ownerB-m1');
 console.log(JSON.stringify({passes:tests.length,tests,actual_UI_function:true,synthetic_DOM:true,real_browser:false,actual_server_bridge:false}));
})().catch(e=>{console.error(e);process.exit(1)});
