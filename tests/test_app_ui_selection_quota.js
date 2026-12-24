const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm');
const html=fs.readFileSync('pvpoke_app_ui.py','utf8');
const context=vm.createContext({heldForCp:r=>r.cp_review===true, xxlProtectedSearch:x=>x,statusSearch:x=>x});
const body=(start,end)=>html.slice(html.indexOf(start),html.indexOf(end));
vm.runInContext(body('function individualSearches(','function quotaExportRows(')+
  body('function applySharedRankingQuota(','function renderSelectionResults(')+
  body('function uniqueQuotaExports(','function overlayExport('),context);
const apply=(...args)=>context.applySharedRankingQuota(...args);
const a='0/15/15', b='1/14/15', c='2/13/15';
const record=(ivs,cp,pokemon_status)=>({ivs,cp,species:'base',pokemon_status,search_string:'base&cp'+cp});
const row=(ivs,rank=1)=>({ivs,grade:rank===1?'S':'A',evidence:[{opponent:'case-'+ivs,mode:'default',shield:'s1',rating:580}]});
const result=(form,q,records,rows)=>({candidate:{species:form},source_records:records,selection:{ranking_quota:q,recommendations:rows}});
const normal={source:'ranking',score:70,limit:1,league:'normal_gl'},mega={source:'ranking',score:80,limit:2,league:'mega_gl'};
const items=[record(a,500,'normal'),record(b,501,'normal'),record(c,502,'normal')];
const aResult=result('stage',normal,items,[row(a)]),bResult=result('stage_mega',mega,items,[row(b),row(c,2)]);
const output=apply([aResult,bResult]);
const all=output.flatMap(r=>r.selection.recommendations.flatMap(row=>context.individualSearches(r,row)));
assert.equal(new Set(all.map(value=>value.search)).size,2);
assert.equal(bResult.selection.recommendations.length,2,'historical input unchanged');
assert.equal(apply([aResult,bResult],true)[1],bResult,'do not choose on partial input');
const missing=result('future',{source:'unavailable',limit:4},items,[row(c)]);
assert.equal(apply([aResult,missing])[0],aResult,'missing data does not trim pool');
const shadow=[record(a,500,'shadow')];
const mixed=result('stage',normal,[...items,...shadow],[row(a)]);
const mixedOutput=apply([mixed,bResult])[0];
assert(mixedOutput.selection.recommendations.some(row=>row.ivs===a),'shadow remains outside normal scope');
const duplicateIv=result('stage',normal,[record(a,500,'normal'),record(a,530,'normal')],[row(a)]);
assert.equal(context.individualSearches(duplicateIv,row(a)).length,1,'one build uses one keep slot');
const dup={search:'base&cp500',nickname:'One'};
assert.equal(context.uniqueQuotaExports([dup,dup]).length,1);
assert.throws(()=>context.uniqueQuotaExports([dup,{...dup,nickname:'Two'}]));
console.log('Cross-target quota, distinct status, staged results, missing rankings and export deduplication: PASS');

const visual=vm.createContext({
 node(tag,text,parent,cls){const n={tag,text,cls,dataset:{},children:[]};parent.children.push(n);return n;}
});
vm.runInContext(body('function rankingScoreBand(','function resetResults('),visual);
for(const [score,band] of [[0,'under70'],[69.99,'under70'],[70,'70'],[79.99,'70'],
 [80,'80'],[89.99,'80'],[90,'90'],[94.99,'90'],[95,'95'],[100,'95'],
 [null,'unknown'],[undefined,'unknown'],['0','unknown'],[false,'unknown'],[-1,'unknown'],[101,'unknown'],[NaN,'unknown']]){
 assert.equal(visual.rankingScoreBand(score),band);
}
function note(input){
 const parent={children:[]},before=JSON.stringify(input);
 visual.renderRankingQuotaNote(input,parent);
 assert.equal(JSON.stringify(input),before,'presenting scores cannot change the quota or result');
 return parent.children[0].children.map(e=>[e.text,e.dataset.band]);
}
assert.deepEqual(note({source:'ranking',score:0,limit:0}),[['PvPoke 0点','under70'],['新規確保の上限 0体',undefined]]);
assert.deepEqual(note({source:'unavailable',score:null,limit:4}),[['PvPokeスコア未取得','unknown'],['従来の最大4体',undefined]]);
assert.deepEqual(note({source:'override',score:95,limit:0}),[['PvPoke 95点','95'],['ポケモン別設定：新規確保の上限 0体',undefined]]);
assert.deepEqual(note({source:'override',score:null,limit:0}),[['PvPokeスコア未取得','unknown'],['ポケモン別設定：新規確保の上限 0体',undefined]]);
console.log('PvPoke score bands, missing scores and independent quota override labels: PASS');

const clipboard=[], shared=[], notices=[];
const controls=vm.createContext({
 heldForCp:r=>r.cp_review===true, xxlProtectedSearch:x=>x, statusSearch:x=>x,
 catalog:{stage:{name_ja:'ヌオー'},stage_mega:{name_ja:'メガヌオー（合成）'}},
 nicknameFor:(_,row,ivs)=>row.badNickname?null:{text:'N'+ivs.replaceAll('/','')},
 copy:async text=>clipboard.push(text),message:(label,error)=>notices.push([label,error]),
 launchAndroidOverlay:()=>false,navigator:{share:async value=>shared.push(value.text)},
 el:()=>controls.allCopyActions,
 node:(tag,text,parent,cls)=>{const entry={tag,text,cls,children:[]};parent.children.push(entry);return entry;},
});
vm.runInContext(body('function individualSearches(','// Chrome on Android can open')+
 body('async function shareRecommendations(','function renderSearch(')+
 body('function hasBulkExportableRecommendations(','function savedSelectionsEnabled('),controls);
const q0={source:'ranking',score:0,limit:0,league:'normal_gl'};
const q95={source:'ranking',score:95,limit:4,league:'normal_gl'};
const scoreMissing={source:'unavailable',score:null,limit:4,league:'normal_gl'};
const first={...row(a),search_string:'base&cp500',equivalent_candidates:[{ivs:b,search_string:'base&cp501'}]};
const protectedResult={...result('stage',q95,items,[first]),saved_selection:{added_ivs:[a],needs_reevaluation:true}};
const zero=result('stage',q0,items,[]);
const high=result('stage',q95,items,[first]);
const unknown=result('stage',scoreMissing,items,[first]);
const disabled=result('stage',undefined,items,[first]);
const onlyHeld=result('stage',q95,[{...record(a,500,'normal'),cp_review:true}],[first]);
assert.equal(controls.hasExportableRecommendations(protectedResult),false);
assert.equal(controls.hasExportableRecommendations(zero),false);
assert.equal(controls.hasExportableRecommendations(onlyHeld),false);
assert.equal(controls.individualSearches(protectedResult,first.equivalent_candidates[0]).length,1,
 'a fresh equivalent remains available manually but does not fill a quota bulk slot');
assert.throws(()=>controls.recommendationExportText([protectedResult]),/共有する推薦個体がありません/);
assert.throws(()=>controls.overlayExport([protectedResult]),/共有する推薦個体がありません/);
for(const [r,count] of [[disabled,2],[unknown,2],[high,1]]){
 assert.equal(controls.hasExportableRecommendations(r),true);
 const text=controls.recommendationExportText([r]), lines=text.split('\n'), pairs=JSON.parse(controls.overlayExport([r])).items;
 assert.equal(lines.length,count*2);
 assert.equal(pairs.length,count);
 assert.equal(pairs[0].target_name,'ヌオー','Japanese JSON output survives UTF-8');
 assert.equal(Buffer.from(pairs[0].target_name,'utf8').toString('utf8'),'ヌオー');
 assert.deepEqual(lines,pairs.flatMap(p=>[p.search,p.nickname]),'text and JSON list precisely the same targets');
}
assert.equal(controls.recommendationExportText([protectedResult,high]),controls.recommendationExportText([high]),
 'an empty protected result cannot add an undefined or blank row to another species/target');
assert.deepEqual(JSON.parse(controls.overlayExport([protectedResult,high])).items,
                 JSON.parse(controls.overlayExport([high])).items);
const invalid=result('stage',q95,items,[{...first,badNickname:true}]);
assert.equal(controls.hasExportableRecommendations(invalid),false);
assert.throws(()=>controls.overlayExport([invalid]),/ニックネーム/);
const conflicted=result('stage_mega',q95,items,[{...row(b),search_string:'base&cp500'}]);
const nonOverlap=result('stage_mega',q95,[record(b,500,'normal')],[{...row(b),search_string:'base&cp500'}]);
assert.equal(controls.hasBulkExportableRecommendations([high,nonOverlap]),false,'conflicting names must not expose aggregate actions');
assert.throws(()=>controls.recommendationExportText([high,nonOverlap]),/同じ検索条件/);
controls.allCopyActions={hidden:true};
controls.displayedResults=[high,protectedResult];
controls.updateAllCopy();
assert.equal(controls.allCopyActions.hidden,true);
controls.displayedResults=[high,conflicted];
controls.updateAllCopy();
assert.equal(controls.allCopyActions.hidden,false);
controls.displayedResults=[high,nonOverlap];
controls.updateAllCopy();
assert.equal(controls.allCopyActions.hidden,true);

(async()=>{
 await controls.copyRecommendations([protectedResult],{});
 await controls.copyOverlay([protectedResult],{});
 await controls.shareRecommendations([protectedResult],{});
 assert.deepEqual(clipboard,[]);
 assert.deepEqual(shared,[]);
 assert.equal(notices.filter(([,error])=>error).length,3);
 const panel={children:[]};
 const actions=controls.renderCopyActions(panel,[high]);
 await Promise.all(actions.children.map(button=>button.onclick()));
 assert.deepEqual(clipboard,[controls.recommendationExportText([high]),controls.overlayExport([high])]);
 assert.deepEqual(shared,[controls.overlayExport([high])]);
 console.log('Protected equivalent / zero / unknown / disabled bulk controls and UTF-8 payload parity: PASS');

 // Full UI script: changing an optional nickname part can change aggregate eligibility.
 const elements={}, nicknameCopies=[], assigned=[];
 function uiNode(){
  const e={children:[],textContent:'',hidden:false,append(v){this.children.push(v)},replaceChildren(){this.children=[]}};
  Object.defineProperty(e,'id',{set(v){elements[v]=e;}});
  return e;
 }
 const ui=vm.createContext({
  document:{getElementById:k=>k==='allCopyActions'?elements[k]:(elements[k]??=uiNode()),createElement:uiNode},
  navigator:{clipboard:{async writeText(text){nicknameCopies.push(text);}}},
  location:{hash:''},URLSearchParams,TextEncoder,btoa:s=>Buffer.from(s,'binary').toString('base64'),
  window:{addEventListener(){},location:{assign:url=>assigned.push(url)}},sessionStorage:{removeItem(){}},
 });
 vm.runInContext(html.split('<script>')[1].split('</script>')[0],ui);
 assert.doesNotThrow(()=>ui.setNicknameSettings({grade:true}),'settings work before first result');
 vm.runInContext(`
  setNicknameSettings({grade:false});
  catalog={quagsire:{name:'Quagsire',name_ja:'ヌオー',nickname_code:'Quag'}};prepareLabels();
  const makeResult=grade=>({candidate:{species:'quagsire'},selection:{ranking_quota:{source:'ranking',limit:4},
   recommendations:[{ivs:'0/11/12',search_string:'Quagsire&cp1500',grade}]}});
  resetResults();displayedResults.push(makeResult('A候補'),makeResult('S候補'));updateAllCopy();
 `,ui);
 const aggregate=elements.allCopyActions;
 assert.equal(aggregate.hidden,false);
 ui.setNicknameSettings({grade:true});
 assert.equal(aggregate.hidden,true);
 await aggregate.children[0].onclick();
 assert.deepEqual(nicknameCopies,[],'even stale programmatic clicks cannot export a conflict');
 ui.setNicknameSettings({grade:false});
 assert.equal(aggregate.hidden,false,'removing the conflicting nickname option restores aggregate export without rerender');
 await aggregate.children[0].onclick();
 await aggregate.children[1].onclick();
 assert.equal(nicknameCopies[0],'Quagsire&cp1500\nQuag0BC');
 assert.deepEqual(JSON.parse(nicknameCopies[1]).items.map(e=>e.search+'\n'+e.nickname),nicknameCopies.slice(0,1));
 console.log('Nickname setting reversibly refreshes actual bulk visibility; both format guards hold: PASS');

 const discardQuery='Stunky&0attack&3defense&3hp&cp131';
 ui.existingDominated={candidate:{species:'stunky'},source_records:[
  {species:'stunky',cp:131,ivs:'0/15/15',search_string:discardQuery}],
  selection:{complete:true,dominated_by:{'0/15/15':['1/15/15']},recommendations:[]}};
 ui.nominalOnly={candidate:{species:'quagsire'},saved_selection:{added_ivs:['0/11/12'],needs_reevaluation:true},
  selection:{complete:true,ranking_quota:{source:'ranking',limit:1},
   recommendations:[{ivs:'0/11/12',search_string:'Quagsire&cp1500'}]}};
 await assert.rejects(()=>vm.runInContext(`
  readerAutomation={nonce:'a'.repeat(64),digest:'b'.repeat(64)};
  displayedResults=[nominalOnly,existingDominated];returnReaderAutomation(displayedResults);
 `,ui),/共有する推薦個体がありません/);
 assert.deepEqual(assigned,[],'a nominal shortlist filtered to empty cannot enable an unrelated discard intent');
 ui.api=async(path,args)=>{
  assert.equal(path,'party/list');
  assert.deepEqual(JSON.parse(JSON.stringify(args)),{include_cleanup_protection:true});
  return {ledger_revision:0,party_revisions:[],protected_groups:[],cleanup_authorized:false};
 };
 await vm.runInContext('displayedResults=[existingDominated];returnReaderAutomation(displayedResults);',ui);
 assert.equal(assigned.length,1);
 const envelope=JSON.parse(Buffer.from(assigned[0].split('payload=')[1].split('#')[0],'base64url'));
 assert.deepEqual(envelope,{format:'pokemoniv-automation-v1',nonce:'a'.repeat(64),digest:'b'.repeat(64),
  keep:{format:'pokemoniv-overlay-v2',items:[]},discard:[discardQuery]},
  'the legacy correlated genuinely-empty result retains existing discard eligibility');
 console.log('Reader nominal-but-excluded result stays closed; genuinely empty result preserves protocol: PASS');
})().catch(error=>{console.error(error);process.exitCode=1;});
