const fs=require('fs'),vm=require('vm'),assert=require('assert');
const script=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0],els={},calls=[],store={};
function element(tag='div'){
 const e={
  tag,children:[],value:'',textContent:'',hidden:false,disabled:false,open:false,className:'',style:{},attrs:{},dataset:{},
  setAttribute(k,v){this.attrs[k]=String(v);},
  getAttribute(k){return this.attrs[k];},
  append(...xs){for(const x of xs)this.children.push(x);},
  replaceChildren(...xs){this.children=[];for(const x of xs)this.children.push(x);},
  scrollIntoView(){},focus(){},
  querySelector(sel){return findAll(this,sel)[0]||null;},
  querySelectorAll(sel){return findAll(this,sel);},
 };
 Object.defineProperty(e,'id',{set(v){this._id=v;els[v]=e;},get(){return this._id||'';}});
 return e;
}
function matches(n,sel){
 if(!n||typeof n!=='object')return false;
 if(sel.startsWith('.'))return String(n.className||'').split(/\s+/).includes(sel.slice(1));
 const m=sel.match(/^\[data-([a-z0-9-]+)="([^"]+)"\]$/);
 if(m){const key=m[1].replace(/-([a-z])/g,(_,c)=>c.toUpperCase());return String(n.dataset?.[key]||'')===m[2];}
 return n.tag===sel;
}
function findAll(root,sel,out=[]){
 for(const c of root.children||[]){
  if(matches(c,sel))out.push(c);
  findAll(c,sel,out);
 }
 return out;
}
const get=id=>els[id]??=element();
const ctx={
 document:{getElementById:get,createElement:element},
 localStorage:{getItem:k=>Object.hasOwn(store,k)?store[k]:null,setItem:(k,v)=>{store[k]=String(v);},removeItem:k=>{delete store[k];}},
 URLSearchParams,location:{hash:''},
 sessionStorage:{getItem(){return null;},setItem(){},removeItem(){}},
 fetch:async()=>({status:401}),
};
vm.createContext(ctx);vm.runInContext(script,ctx);
vm.runInContext(`
catalog={
 corviknight:{name:'Corviknight',name_ja:'アーマーガア',fastMoves:['SAND_ATTACK','STEEL_WING'],chargedMoves:['IRON_HEAD','AIR_CUTTER'],default_moves:{fast:'SAND_ATTACK',charged1:'IRON_HEAD',charged2:'AIR_CUTTER'}},
 corsola_galarian:{name:'Corsola (Galarian)',name_ja:'サニーゴ（ガラル）',aliases:['サニーゴ(ガラル)'],fastMoves:['ASTONISH'],chargedMoves:['NIGHT_SHADE','POWER_GEM'],default_moves:{fast:'ASTONISH',charged1:'NIGHT_SHADE',charged2:'POWER_GEM'}},
 clefable:{name:'Clefable',name_ja:'ピクシー',aliases:['ピクシー'],fastMoves:['FAIRY_WIND','CHARM'],chargedMoves:['MYSTICAL_FIRE','MOONBLAST','METEOR_MASH'],default_moves:{fast:'FAIRY_WIND',charged1:'MYSTICAL_FIRE',charged2:'MOONBLAST'}},
};
moveCatalog={
 SAND_ATTACK:{name:'Sand Attack',name_ja:'すなかけ'},
 STEEL_WING:{name:'Steel Wing',name_ja:'はがねのつばさ'},
 IRON_HEAD:{name:'Iron Head',name_ja:'アイアンヘッド'},
 AIR_CUTTER:{name:'Air Cutter',name_ja:'エアカッター'},
 ASTONISH:{name:'Astonish',name_ja:'おどろかす'},
 NIGHT_SHADE:{name:'Night Shade',name_ja:'ナイトヘッド'},
 POWER_GEM:{name:'Power Gem',name_ja:'パワージェム'},
 FAIRY_WIND:{name:'Fairy Wind',name_ja:'ようせいのかぜ'},
 CHARM:{name:'Charm',name_ja:'あまえる'},
 MYSTICAL_FIRE:{name:'Mystical Fire',name_ja:'マジカルフレイム'},
 MOONBLAST:{name:'Moonblast',name_ja:'ムーンフォース'},
 METEOR_MASH:{name:'Meteor Mash',name_ja:'コメットパンチ'},
};
metaState={revision:3,items:[{id:'official',name:'テストメタ',source:'pvpoke',sha256:'a'.repeat(64),rows:60}],default_id:'official'};
selectedMetaId='official';
`,ctx);

const extraRows=Array.from({length:58},()=>'corsola_galarian,ASTONISH,NIGHT_SHADE,POWER_GEM');
const csv=['corviknight,SAND_ATTACK,IRON_HEAD,AIR_CUTTER',...extraRows,'corsola_galarian,ASTONISH,NIGHT_SHADE,POWER_GEM'].join('\n')+'\n';
let conflict=true;
ctx.fetch=async(path,opts)=>{
 const data=JSON.parse(opts.body);calls.push({path,data});let out;
 if(path.endsWith('/meta-preset-export'))out={id:'official',sha256:'a'.repeat(64),csv};
 else if(path.endsWith('/meta-preview'))out={rows:data.csv.trim().split('\n').length,sha256:'b'.repeat(64)};
 else if(path.endsWith('/meta-preset-save')){
  if(conflict)return {status:400,ok:false,json:async()=>({error:'競合'})};
  out={revision:4,saved_id:'custom:edited',items:[{id:'official',name:'テストメタ',source:'pvpoke',rows:60,sha256:'a'.repeat(64)},{id:'custom:edited',name:data.name,source:'custom',rows:data.csv.trim().split('\n').length,sha256:'b'.repeat(64)}]};
 }else throw Error(path);
 return {ok:true,json:async()=>out};
};

(async()=>{
 await ctx.openMetaEditor();
 assert.equal(get('metaEditorRows').children.length,50,'initially renders first 50 of 60 rows');
 assert.equal(ctx.metaResolveSpecies('サニーゴ(ガラル)'),'corsola_galarian');

 // 1) Collapsed card shows species name only (single language) and no move body initially
 const initialFirst=get('metaEditorRows').children[0];
 assert.equal(initialFirst.querySelector('.meta-edit-name').textContent,'アーマーガア');
 assert.equal(initialFirst.querySelector('.meta-edit-body'),null,'collapsed card hides move body');

 // 2) Search Clefable and click result -> inserted at index 0 with standard moves (including MYSTICAL_FIRE)
 get('metaEditorAddSearch').value='ピクシー';
 get('metaEditorAddSearch').oninput();
 assert.equal(get('metaEditorAddResults').hidden,false);
 assert.equal(get('metaEditorAddResults').children[0].textContent,'ピクシー');
 get('metaEditorAddResults').children[0].onclick();
 assert.equal(vm.runInContext('metaDraft.rows[0].species',ctx),'clefable');
 assert.equal(vm.runInContext('metaDraft.rows[0].charged1',ctx),'MYSTICAL_FIRE');
 assert.equal(get('metaEditorRows').children[0].querySelector('.meta-edit-name').textContent,'ピクシー');
 assert.equal(get('metaEditorRows').children[0].querySelector('.meta-edit-body'),null,'newly added card stays collapsed until tapped');

 // 3) Tap card to expand, one-tap clear leaves no old move, save blocked while empty, replace leaves no old move
 get('metaEditorRows').children[0].querySelector('.meta-edit-toggle').onclick();
 let clefCard=get('metaEditorRows').children[0];
 assert.ok(clefCard.querySelector('.meta-edit-body'),'tapping expands moves');
 const c2Trigger=clefCard.querySelector('[data-move-slot="charged2"]');
 assert.equal(c2Trigger.querySelector('.meta-move-trigger-text').textContent,'ムーンフォース');
 clefCard.querySelector('[data-move-clear="charged2"]').onclick();
 assert.equal(vm.runInContext('metaDraft.rows[0].charged2',ctx),'','clear removes old move completely');
 await ctx.saveMetaEditor('create');
 assert(get('metaEditorStatus').textContent.includes('確認してください'),'empty cleared slot cannot be saved');
 // Candidate picker is open right after clear -> pick METEOR_MASH
 clefCard=get('metaEditorRows').children[0];
 const meteorBtn=clefCard.querySelector('[data-move-id="METEOR_MASH"]');
 assert.ok(meteorBtn,'replacement candidate visible in one tap');
 meteorBtn.onclick();
 assert.equal(vm.runInContext('metaDraft.rows[0].charged2',ctx),'METEOR_MASH');
 clefCard=get('metaEditorRows').children[0];
 const replacedText=clefCard.querySelector('[data-move-slot="charged2"]').querySelector('.meta-move-trigger-text').textContent;
 assert.equal(replacedText,'コメットパンチ');
 assert(!replacedText.includes('ムーンフォース'),'old move must not remain after replacement');

 // 4) Independent species & move language toggles (single language only!)
 get('metaEditorLangMoveEn').onclick();
 clefCard=get('metaEditorRows').children[0];
 assert.equal(clefCard.querySelector('.meta-edit-name').textContent,'ピクシー','species remains Japanese only');
 assert.equal(clefCard.querySelector('[data-move-slot="charged1"]').querySelector('.meta-move-trigger-text').textContent,'Mystical Fire','move becomes English only');
 assert(!clefCard.querySelector('[data-move-slot="charged1"]').querySelector('.meta-move-trigger-text').textContent.includes('マジカル'));

 get('metaEditorLangSpeciesEn').onclick();
 get('metaEditorLangMoveJa').onclick();
 clefCard=get('metaEditorRows').children[0];
 assert.equal(clefCard.querySelector('.meta-edit-name').textContent,'Clefable','species becomes English only');
 assert.equal(clefCard.querySelector('[data-move-slot="charged1"]').querySelector('.meta-move-trigger-text').textContent,'マジカルフレイム','move becomes Japanese only');

 // 5) Jump to 50+ (item #58)
 get('metaEditorJumpInput').value='58';
 get('metaEditorJumpGo').onclick();
 assert(get('metaEditorRows').children.length>=58,'jump expands beyond first 50');
 assert(get('metaEditorStatus').textContent.includes('58件目'));

 // 6) Delete & undo
 const countBefore=vm.runInContext('metaDraft.rows.length',ctx);
 get('metaEditorRows').children[1].querySelector('.meta-edit-remove').onclick();
 assert.equal(vm.runInContext('metaDraft.rows.length',ctx),countBefore-1);
 get('metaEditorUndo').onclick();
 assert.equal(vm.runInContext('metaDraft.rows.length',ctx),countBefore);

 // 7) Official preset disables Overwrite and uses Save As; conflict retains draft
 assert.equal(get('metaEditorSave').disabled,true,'official preset cannot overwrite');
 assert.equal(get('metaEditorSaveAs').disabled,false,'official preset can save-as');
 await get('metaEditorSaveAs').onclick();
 assert(get('metaEditorStatus').textContent.includes('編集内容は残っています'));
 assert.equal(get('metaEditor').hidden,false);

 conflict=false;
 await get('metaEditorSaveAs').onclick();
 assert.equal(get('metaEditor').hidden,true);
 const saved=calls.filter(c=>c.path.endsWith('/meta-preset-save')).at(-1).data;
 assert.equal(saved.action,'create');
 assert.equal(saved.exact_rows,true);
 assert(saved.csv.startsWith('clefable,FAIRY_WIND,MYSTICAL_FIRE,METEOR_MASH\n'),'saved CSV starts with added Clefable and replaced move');
 assert(!saved.csv.startsWith('clefable,FAIRY_WIND,MYSTICAL_FIRE,MOONBLAST'),'old move absent from saved CSV');
 assert(!calls.some(c=>c.path.endsWith('/run')));
 console.log('Shared meta editor unit: search-add top, collapsed card, expand, 1-tap picker/clear, independent JA/EN, 50+ jump, undo, conflict, save-as OK');
})().catch(e=>{console.error(e);process.exitCode=1;});
