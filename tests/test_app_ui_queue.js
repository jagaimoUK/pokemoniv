const fs=require('fs'),vm=require('vm'),assert=require('assert');
const script=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
function element(){const e={children:[],value:'',textContent:'',disabled:false,hidden:false,append(x){this.children.push(x);},replaceChildren(){this.children=[];}};Object.defineProperty(e,'id',{set(v){els[v]=e;}});return e;}
const els={},storage=new Map(),calls=[],copied=[];
const job=(species,name,ivs)=>({candidate:{species,fast:'FAST',charged1:'CHARGE1',charged2:'CHARGE2'},name,ivs,candidate_count:1,warnings:[]});
const jobs=[job('swadloon','クルマユ','1,2,3'),job('leavanny','ハハコモリ','1,2,3')];
const result=j=>({state:'done',complete:true,meta_sha256:'a'.repeat(64),candidate:j.candidate,batch_mode:'simple',selection:{english_name:j.name,recommendations:[{ivs:'1/2/3',rank:1,grade:'A候補',role:'対応型',reason:'測定済み',search_string:j.candidate.species+'&1attack&1defense&1hp',equivalent_candidates:[],evidence_count:1,evidence:[{opponent:'Other',mode:'default',shield:'s1',rating:510,next_best:490}]}],unmatched_focus:[],review_candidates:[],dominated_by:{},excluded:0}});
const context={document:{getElementById(id){return els[id]??=element();},createElement:element},navigator:{clipboard:{async writeText(t){copied.push(t);}}},URLSearchParams,location:{hash:''},sessionStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},fetch:async(path,options)=>{if(path==='/app-api/catalog')return {ok:false,status:401,json:async()=>({error:'not logged in'})};const data=JSON.parse(options.body);calls.push({path,data});const index=calls.filter(c=>c.path.endsWith('/run')).length-1;return {ok:true,json:async()=>path.endsWith('/run')?{state:'running',run_ref:'ref-'+index}:result(jobs[index])};}};
vm.createContext(context);vm.runInContext(script,context);context.jobs=jobs;
vm.runInContext("catalog={swadloon:{name:'Swadloon',name_ja:'クルマユ',nickname_code:'Swd'},leavanny:{name:'Leavanny',name_ja:'ハハコモリ',nickname_code:'Lea'},other:{name:'Other',name_ja:'相手',nickname_code:'Oth'}};prepareLabels();batchState={jobs,index:0,results:[],run_ref:null,meta_preset_id:'pvpoke:fantasy',meta_sha256:'a'.repeat(64),batch_mode:'simple',focus:[],report_format:'app',policy:{meaningful_win_lead:20}};setImportedJobs(jobs)",context);
(async()=>{
 await vm.runInContext('executeBatch()',context);
 assert.deepEqual(calls.map(c=>c.path),['/app-api/run','/app-api/result','/app-api/run','/app-api/result']);
 assert.deepEqual(calls.filter(c=>c.path.endsWith('/run')).map(c=>c.data.candidate.species),['swadloon','leavanny']);
 assert.equal(calls[2].data.expected_meta_sha256,'a'.repeat(64));
 for(const c of calls.filter(c=>c.path.endsWith('/run'))){assert.equal(c.data.meta_preset_id,'pvpoke:fantasy');assert.equal(c.data.expected_meta_sha256,'a'.repeat(64));}
 function flat(x){return [x,...x.children.flatMap(flat)];}let nodes=flat(els.results);assert(nodes.some(x=>x.textContent==='クルマユ'));assert(nodes.some(x=>x.textContent==='ハハコモリ'));
 assert.equal(nodes.filter(x=>x.textContent==='検索式とニックネームをすべてコピー').length,2);
 assert(!nodes.some(x=>/重要個体値（コピペ用）|この個体値をコピー/.test(x.textContent)));
 assert.equal(els.allCopyActions.hidden,false);
 for(const b of nodes.filter(x=>x.textContent==='検索式とニックネームをすべてコピー'))await b.onclick();
 assert.equal(copied[0],'swadloon&1attack&1defense&1hp\nSwd123');assert.equal(copied[1],'leavanny&1attack&1defense&1hp\nLea123');
 assert.equal(nodes.filter(x=>x.textContent==='検索式をコピー').length,2);
 await els.allCopyActions.children[0].onclick();assert.equal(copied[2],copied[0]+'\n'+copied[1]);
 for(const b of nodes.filter(x=>x.textContent==='ニックネームをコピー'))await b.onclick();
 assert.deepEqual(copied.slice(3),['Swd123','Lea123']);
 assert(!storage.has('pvpoke-app-batch'));assert(els.resume.hidden);
 console.log('Sequential grouped execution, retained per-species results, frozen meta and copies: OK');
 // Force choice is frozen for every queued job; reused results remain explicit.
 vm.runInContext("el('forceRecalculate').checked=true",context);
 calls.length=0;
 context.fetch=async(path,options)=>{const data=JSON.parse(options.body);calls.push({path,data});els.forceRecalculate.checked=false;return {ok:true,json:async()=>({...result(jobs[calls.length-1]),result_cache:{reused:true}})};};
 vm.runInContext("batchState={jobs,index:0,results:[],run_ref:null,batch_mode:'simple',focus:[],report_format:'app',policy:{},force_recalculate:true}",context);
 await vm.runInContext('executeBatch()',context);
 assert(calls.every(c=>c.data.force_recalculate===true));
 assert(flat(els.results).some(x=>x.textContent.includes('過去の対戦結果を再利用')));
 console.log('Force recalculation stays frozen across queued jobs; reuse notice preserved: OK');
 // Resume after the first completed species; do not restart it.
 calls.length=0;context.saved=result(jobs[0]);context.saved.display_name='クルマユ';
 vm.runInContext("render(saved);batchState={jobs,index:1,results:[saved],run_ref:'resumed-ref',meta_sha256:'a'.repeat(64),batch_mode:'simple',focus:[],report_format:'app',policy:{}}",context);
 context.fetch=async(path,options)=>{calls.push({path,data:JSON.parse(options.body)});return {ok:true,json:async()=>result(jobs[1])};};
 await vm.runInContext('executeBatch()',context);
 assert.equal(calls.length,1);assert.equal(calls[0].path,'/app-api/result');assert.equal(calls[0].data.run_ref,'resumed-ref');
 console.log('Resume polls existing job without recalculating completed species: OK');
 // A failure on the second species must preserve the first result.
 let starts=0;context.fetch=async(path,options)=>{if(path.endsWith('/run')&&++starts===2)throw Error('test failure');return {ok:true,json:async()=>path.endsWith('/run')?{state:'running',run_ref:'once'}:result(jobs[0])};};
 vm.runInContext("batchState={jobs,index:0,results:[],run_ref:null,batch_mode:'simple',focus:[],report_format:'app',policy:{}}",context);
 await assert.rejects(vm.runInContext('executeBatch()',context),/test failure/);
 assert.equal(vm.runInContext('batchState.results.length',context),1);assert.equal(vm.runInContext('batchState.index',context),1);
 console.log('Partial failure keeps completed result and stops subsequent work: OK');

 // Two names in one imported section share the same exact physical IV.
 // Preserve both stages while using the winning matchup with the highest Rating.
 vm.runInContext("catalog.naclstack={name:'Naclstack',name_ja:'ジオヅム',nickname_code:'Nal'};"+
  "catalog.garganacl={name:'Garganacl',name_ja:'キョジオーン',nickname_code:'Gag'};"+
  "catalog.winner={name:'Winner',name_ja:'高レート対面',nickname_code:'Win'};prepareLabels()",context);
 const staged=(sid,ivs,rating,op,shield,section,grade='A候補')=>({
  state:'done',complete:true,candidate:{species:sid,fast:'FAST',charged1:'C1',charged2:'C2'},
  source_sections:[section],selection:{english_name:sid,unmatched_focus:[],excluded:0,
  review_candidates:[],dominated_by:{},
  recommendations:[{ivs,search_string:sid+'&1attack&1defense&1hp',rank:1,grade,
    role:'対応',equivalent_candidates:[],evidence_count:1,
    evidence:[{opponent:op,mode:'default',shield,rating,next_best:490}]}]}})
 context.stageA=staged('naclstack','1/2/3',540,'Other','s1',99);
 context.stageB=staged('garganacl','1/2/3',680,'Winner','s2',99,'S候補');
 vm.runInContext('render(stageA)',context);
 assert(!/anal/i.test(vm.runInContext('nicknameFor(stageA,stageA.selection.recommendations[0]).text',context)));
 vm.runInContext("render(stageB,true);el('nicknameIncludeOpponent').checked=true;el('nicknameIncludeOpponent').onchange()",context);
 const bothA=vm.runInContext('nicknameFor(stageA,stageA.selection.recommendations[0])',context);
 const bothB=vm.runInContext('nicknameFor(stageB,stageB.selection.recommendations[0])',context);
 assert.equal(bothA.text,bothB.text,'One physical IV must have one shared nickname');
 assert(bothA.text.endsWith('>Win'),'Use the higher actual winning Rating (680)');
 assert(bothA.text.length<=12&&!/anal|ass|sex|fuck/i.test(bothA.text));
 assert(bothA.description.includes('高レート対面'));
 assert(bothA.description.includes('680'));
 let buttons=flat(els.results).filter(x=>x.textContent==='ニックネームをコピー');
 assert.equal(buttons.length,2);
 await buttons[0].onclick();await buttons[1].onclick();
 assert.deepEqual(copied.slice(-2),[bothA.text,bothA.text],'Existing buttons must refresh when next stage finishes');
 const joined=vm.runInContext('displayedResults.map(recommendationExport).join("\\n")',context);
 assert.equal((joined.match(new RegExp(bothA.text,'g'))||[]).length,2,'All-copy uses the same resolved nickname');
 context.stageC=staged('garganacl','1/2/4',900,'Winner','s2',99,'S候補');
 vm.runInContext('render(stageC,true)',context);
 const still=vm.runInContext('nicknameFor(stageA,stageA.selection.recommendations[0])',context);
 assert.equal(still.text,bothA.text,'Different exact IVs must never be merged');
 assert.equal(vm.runInContext("validNickname('ANal>Oth11')",context),false);

 // Four-letter opponent codes also have to fit inside the 12-character limit.
 vm.runInContext("catalog.quagsire={name:'Quagsire',name_ja:'ヌオー',nickname_code:'Quag'};prepareLabels()",context);
 context.stageB.selection.recommendations[0].evidence[0].opponent='Quagsire';
 context.stageB.selection.recommendations[0].evidence[0].rating=710;
 vm.runInContext('refreshNicknames()',context);
 const four=vm.runInContext('nicknameFor(stageA,stageA.selection.recommendations[0])',context);
 assert(four&&four.text.endsWith('>Qua')&&four.text.length<=12);
 assert(four.description.includes('ヌオー'));

 console.log('Safe nicknames, shared stages, strongest Rating, precise IV and refreshed copies: OK');

 // Four sizes share one shortlist. A lower-average priority matchup is kept
 // ahead of a high-average redundant result; same IVs in different sizes stay distinct.
 const sizeIds=['gourgeist_small','gourgeist_average','gourgeist_large','gourgeist_super'];
 const sizeTerms=['xs','!xxs&!xs&!xl&!xxl','xl','xxl'];
 const patterns=['220000','220000','002000','000200','000020','000002','200000','020000'];
 context.sizeResults=sizeIds.map((sid,i)=>{
  const r=staged(sid,'0/11/12',540,'Other','s1',i);
  r.selection.mode_count=i%2?4:1;
  r.selection.size_comparison={axis:'common',focus:'001000',opponents:['Other'],rows:{}};
  const seed=r.selection.recommendations[0];
  r.selection.recommendations=['0/11/12','1/12/13'].map((iv,j)=>{
   const n=i*2+j;
   r.selection.size_comparison.rows[iv]={outcomes:patterns[n],mean:600-n};
   return {...seed,ivs:iv,search_string:'Gourgeist&'+sizeTerms[i]+'&'+j+'attack&3defense&3hp',
    equivalent_candidates:j?[]:[{ivs:'0/12/12',search_string:'Gourgeist&'+sizeTerms[i]}]};
  });
  r.source_records=[400+i,500+i].map(cp=>({ivs:'0/11/12',cp,species:sid,
   search_string:'Gourgeist&'+sizeTerms[i]+'&0attack&3defense&3hp&cp'+cp}));
  return r;
 });
 context.sizeIds=sizeIds;
 vm.runInContext(`for(const [i,sid] of sizeIds.entries())catalog[sid]={name:'Gourgeist',name_ja:'パンプジン '+i,nickname_code:'Gou'+i};prepareLabels();`,context);
 vm.runInContext(`batchState={jobs:sizeResults,results:sizeResults,index:sizeResults.length};renderBatchResults()`,context);
 const group=vm.runInContext('displayedResults',context);
 const savedSizes=Array.from(group.flatMap(r=>r.selection.recommendations.map(row=>[row.rank,r.candidate.species,row.ivs])));
 assert.deepEqual(Array.from(savedSizes,a=>Array.from(a)),[
  [1,'gourgeist_small','0/11/12'],[2,'gourgeist_average','0/11/12'],
  [3,'gourgeist_average','1/12/13'],[4,'gourgeist_large','0/11/12'],[5,'gourgeist_large','1/12/13'],
 ]);
 assert.equal(group[0].selection.recommendations[0].equivalent_candidates.length,0);
 const sizeExport=JSON.parse(vm.runInContext('overlayExport(displayedResults)',context));
 assert.equal(sizeExport.items.length,5);
 assert(sizeExport.items.some(row=>row.search.includes('&xs&')&&row.cp===400));
 assert(!sizeExport.items.some(row=>row.cp===500));
 const groupButtons=flat(els.results).filter(x=>x.textContent==='検索式とニックネームをすべてコピー');
 assert.equal(groupButtons.length,1);
 await groupButtons[0].onclick();
 assert.equal(copied.at(-1).split('\n').length,10);
 assert.equal(flat(els.results).filter(x=>x.textContent==='パンプジン｜全サイズまとめ').length,1);
 assert.equal(els.allCopyActions.hidden,true,'Only one family-wide set of actions');
 assert.equal(context.sizeResults.reduce((n,r)=>n+r.selection.recommendations.length,0),8,'Saved raw results remain intact');
 vm.runInContext(`batchState={jobs:sizeResults,results:sizeResults.slice(0,2),index:2};renderBatchResults()`,context);
 assert(flat(els.results).some(x=>x.textContent.includes('完了後にまとめて保存候補')));
 assert.equal(vm.runInContext('displayedResults.length',context),0);
 assert.equal(flat(els.results).filter(x=>x.textContent==='検索式とニックネームをすべてコピー').length,0);
 const legacy=vm.runInContext(`curateGourgeist(sizeResults.map(r=>({...r,selection:{...r.selection,size_comparison:null}})))`,context);
 assert.equal(legacy.selected.length,4);

 // Four local candidates per size, two movesets, and a specialist outside both local shortlists.
 const dense=[];
 for(const [i,source] of context.sizeResults.entries())for(const m of [0,1]){
  const r={...source,candidate:{...source.candidate,fast:m?'ALT':'FAST'},moveset_group:i};
  const selection=r.selection={...source.selection,recommendations:[],candidate_ivs:[],
   size_comparison:{axis:'dense',focus:'0'.repeat(16)+'1'+'0'.repeat(7),opponents:['Other','Quagsire','Feraligatr','Swadloon'],rows:{}}};
  for(let n=0;n<=4;n++){
   const iv=n+'/14/15',search='Gourgeist&'+sizeTerms[i]+'&'+n+'attack&3defense&4hp';
   const cell=n===4?(m?16+i:i):i*4+n;
   selection.candidate_ivs.push(iv);
   selection.size_comparison.rows[iv]={outcomes:'0'.repeat(cell)+'2'+'0'.repeat(23-cell),mean:610-n*10-m,search_string:search};
   if(n<4)selection.recommendations.push({...source.selection.recommendations[0],ivs:iv,search_string:search});
  }
  dense.push(r);
 }
 context.dense=dense;
 vm.runInContext(`batchState={jobs:dense,results:dense,index:dense.length,compare_moves:true};renderBatchResults()`,context);
 const capped=JSON.parse(vm.runInContext('overlayExport(displayedResults)',context)).items;
 assert.equal(capped.length,8);
 assert.equal(new Set(capped.map(item=>[item.species,item.ivs].join('/'))).size,8);
 assert.equal(capped[1].ivs,'4/14/15','Focus win outside both size-local shortlists survives');
 assert.equal(vm.runInContext('displayedResults[1].candidate.fast',context),'ALT');
 assert(flat(els.results).some(x=>x.textContent.includes('保存候補外の個体（12）')));
 const redundant=vm.runInContext(`curateGourgeist(dense.map(r=>({...r,selection:{...r.selection,
  size_comparison:{...r.selection.size_comparison,rows:Object.fromEntries(
   Object.entries(r.selection.size_comparison.rows).map(([iv,data])=>[iv,{...data,outcomes:'2'+'0'.repeat(23)}]))}}})))`,context);
 assert.equal(redundant.selected.length,1,'Do not fill a fixed quota for equivalent roles');
 console.log('Gourgeist: one family shortlist, no interim copies, useful extra roles, no filler, exact eight-copy ceiling: OK');

 // Saving is explicit and includes equivalent builds plus a confirmed linkage.
 context.document.querySelector=()=>({});
 context.crypto=require('crypto').webcrypto;
 context.saved.selection.recommendations[0].equivalent_candidates=[{ivs:'0/12/11'}];
 const queuedHints=[];
 context.fetch=async(path,options)=>{
  const data=JSON.parse(options.body);
  if(data.action==='selection_party_hint'){
   queuedHints.push({path,data});
   return {ok:true,json:async()=>({status:'no_matching_current_parties'})};
  }
  calls.push({path,data});
  return {ok:true,json:async()=>({revision:1})};
 };
 calls.length=0;
 const target=element();
 context.savePanel=target;
 vm.runInContext('renderSaveSelection(saved,savePanel)',context);
 const fields=target.children[0].children.filter(n=>n.children.length===2);
 fields[0].children[0].children[0].value='confirmed-individual';
 fields[0].children[1].children[0].value='PL 29.5';
 const save=flat(target).find(n=>n.textContent==='最新結果として保存');
 await save.onclick();
 await save.onclick();
 assert.equal(calls[0].path,'/app-api/missing-analysis');
 assert.equal(calls[0].data.action,'selection_save');
 assert.deepEqual(calls[0].data.candidates.map(r=>[r.role,r.instance_id,r.goal]),
  [['important','confirmed-individual','PL 29.5'],['alternative',null,'']]);
 assert.equal(calls[0].data.request_id,calls[1].data.request_id);
 assert.equal(queuedHints.length,2);
 for(const h of queuedHints){assert.equal(h.path,'/app-api/missing-analysis');assert.equal(h.data.revision,1);assert(!('candidates' in h.data));}
 assert.deepEqual(calls[0].data.candidates[0].nickname_options,{grade:false,opponent:true});
 vm.runInContext('setNicknameSettings({grade:true,opponent:false})',context);
 await save.onclick();
 assert.equal(calls[2].data.candidates[0].nickname,calls[0].data.candidates[0].nickname);
 assert.deepEqual(calls[2].data.candidates[0].nickname_options,{grade:false,opponent:true});
 assert.deepEqual(calls[2].data.candidates[1].nickname_options,{grade:true,opponent:false});
 assert.equal('disguise_model' in calls[0].data,false);

 // Mimikyu (or provisional Disguise opponent) selection_save wires disguise_model from result or activeSelectionContext.
 calls.length=0;
 context.activeSelectionContext={ranking_source_date:'2026-12-01',rules_digest:'r'.repeat(64),disguise_model:'provisional-v1'};
 const mimResult={...context.saved,candidate:{...context.saved.candidate,species:'mimikyu'},disguise_model:'provisional-v1',
  selection:{...context.saved.selection,disguise_model:'provisional-v1'}};
 const mimTarget=element();context.mimPanel=mimTarget;context.mimResult=mimResult;
 vm.runInContext('renderSaveSelection(mimResult,mimPanel)',context);
 const mimSave=flat(mimTarget).find(n=>n.textContent==='最新結果として保存');
 await mimSave.onclick();
 assert.equal(calls[0].data.disguise_model,'provisional-v1');
 console.log('Explicit important/alternative save, individual goal and retry ID: OK');

 // The standard run freezes the merged pool before planning, and force only disables the cache.
 calls.length=0;
 context.fetch=async(path,options)=>{
  const data=JSON.parse(options.body);
  calls.push({path,data});
  if(data.action==='selection_pool')return {ok:true,json:async()=>({snapshots:{
   swadloon:{revision:3,ivs:['1/2/3','0/12/11'],
    links:[{ivs:'0/12/11',instance_id:'saved-alternative',goal:'PL 31'}]},
   leavanny:{revision:9,ivs:['15/15/15'],links:[]},
  }})};
  return {ok:true,json:async()=>({...context.saved,run_ref:'diff-run'})};
 };
 vm.runInContext(`
  catalog.swadloon.fastMoves=['FAST'];catalog.swadloon.chargedMoves=['CHARGE1','CHARGE2'];
  selectedMetaId='fixture-meta';metaState={items:[{id:'fixture-meta',sha256:'a'.repeat(64)}]};
  readerAutomation=null;importedJobs=null;batchState=null;runRef=null;
  el('species').value='swadloon';el('fast').value='FAST';
  el('charged1').value='CHARGE1';el('charged2').value='CHARGE2';
  el('ivs').value='01、2、3';el('autoMoves').checked=false;
  el('includeSaved').checked=true;el('forceRecalculate').checked=true;
 `,context);
 await vm.runInContext('startSelection()',context);
 assert.deepEqual(calls.map(call=>call.path),['/app-api/missing-analysis','/app-api/run']);
 assert.deepEqual(calls[0].data.species_ids,['swadloon']);
 assert.equal(calls[1].data.ivs,'1,2,3\n0,12,11');
 assert.equal(calls[1].data.force_recalculate,true);
 assert.equal(vm.runInContext('lastResult.saved_selection.revision',context),3);
 assert.deepEqual(JSON.parse(vm.runInContext('overlayExport([lastResult])',context)).items.map(item=>item.ivs),['1/2/3']);
 const preserved=flat(els.results).filter(n=>n.value==='saved-alternative'||n.value==='PL 31');
 assert.equal(preserved.length,2,'Previously confirmed ID and goal stay attached to the saved candidate');
 console.log('Saved-and-new IV union, full recalculation toggle, preserved goal and safe export: OK');

 // Web retains a contested draft while allowing another field to be saved.
 const syncPanel=element(), instanceInput=element();
 instanceInput.value='confirmed-individual';
 context.syncPanel=syncPanel;context.syncInput=instanceInput;
 const server={individual:{instance_id:'confirmed-individual',species_id:'quagsire',
  current_cp:1498,ivs:{attack:0,defense:11,hp:12}},
  fields:{nickname:{revision:0,value:''},memo:{revision:0,value:''}}};
 calls.length=0;
 let writes=0;
 context.fetch=async(path,options)=>{
  const data=JSON.parse(options.body);
  calls.push({path,data});
  if(data.action==='individual_get')return {ok:true,json:async()=>server};
  if(++writes===1)throw Error('synthetic lost reply');
  const first=writes===2;
  return {ok:true,json:async()=>({...server,fields:{
   nickname:{revision:1,value:'Phone'},memo:{revision:first?1:2,value:data.changes.memo.value}},
   outcomes:first?{nickname:'conflict',memo:'applied'}:{memo:'applied'}})};
 };
 vm.runInContext('renderIndividualSync(syncPanel,syncInput)',context);
 const control=text=>flat(syncPanel).find(n=>n.textContent===text);
 await control('登録個体を読み込む').onclick();
 control('希望ニックネーム').children[0].value='Browser';
 control('個体の育成メモ').children[0].value='Target 1';
 await control('個体の項目を保存').onclick();
 await control('個体の項目を保存').onclick();
 assert.equal(calls[1].data.request_id,calls[2].data.request_id);
 assert.equal(calls[2].data.changes.nickname.revision,0);
 assert(control('希望ニックネーム｜未適用の入力 Browser'));
 assert(control('希望ニックネーム').children[0].disabled);
 control('個体の育成メモ').children[0].value='Target 2';
 await control('個体の項目を保存').onclick();
 assert.deepEqual(Object.keys(calls[3].data.changes),['memo']);
 assert.equal(calls[3].data.changes.memo.revision,1);
 assert(control('希望ニックネーム｜未適用の入力 Browser'));
 console.log('Web retry preserves request ID and only holds the contested field: OK');

})();
