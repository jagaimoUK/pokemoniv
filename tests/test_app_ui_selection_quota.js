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
