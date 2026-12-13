// Android Web Share bridge contract. Run: node tests/test_app_ui_share.js
const fs=require('fs'), vm=require('vm'), assert=require('assert');
const script=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
const elements={},copied=[],shared=[];
function node(){const e={children:[],textContent:'',hidden:false,value:'',disabled:false,append(v){this.children.push(v)},replaceChildren(){this.children=[]}};Object.defineProperty(e,'id',{set(v){elements[v]=e}});return e;}
const navigator={clipboard:{async writeText(value){copied.push(value)}},async share(payload){shared.push(payload)}};
const context={document:{getElementById(k){return elements[k]??=node()},createElement:node},navigator,URLSearchParams,location:{hash:''}};
vm.createContext(context);vm.runInContext(script,context);
vm.runInContext("catalog={quagsire:{name:'Quagsire',name_ja:'ヌオー',nickname_code:'Quag'},corviknight:{name:'Corviknight',name_ja:'アーマーガア',nickname_code:'Cor'}};prepareLabels()",context);
const row=(ivs,search)=>({ivs,rank:1,grade:'A候補',role:'対応型',search_string:search,evidence:[{opponent:'Corviknight',rating:515,mode:'default',shield:'i0y1',next_best:480}],equivalent_candidates:[]});
const result=(rows)=>({candidate:{species:'quagsire',fast:'MUD_SHOT',charged1:'AQUA_TAIL',charged2:'STONE_EDGE'},selection:{recommendations:rows,unmatched_focus:[],excluded:0,dominated_by:{},review_candidates:[]}});
const first=result([row('0/11/12','Quagsire&0attack&3defense&3hp'),row('1/11/12','Quagsire&1attack&3defense&3hp')]);
const second=result([row('0/11/12','Quagsire&0attack&3defense&3hp')]);
function flatten(e){return [e,...e.children.flatMap(flatten)];}
(async()=>{
 context.first=first; context.second=second;
 vm.runInContext('render(first);render(second,true)',context);
 const buttons=flatten(elements.results).filter(e=>e.textContent==='Androidへ送る');
 assert.equal(buttons.length,3, 'Two single-result buttons and one all-results button are present');
 await buttons[1].onclick();
 assert.equal(shared.length,1);
 const expected='Quagsire&0attack&3defense&3hp\nQuag0BC\nQuagsire&1attack&3defense&3hp\nQuag1BC';
 const payload=JSON.parse(shared[0].text);assert.equal(payload.format,'pokemoniv-overlay-v2');assert.equal(payload.items.length,2);assert.equal(payload.items[0].ivs,'0/11/12');assert.equal(payload.items.map(x=>x.search+'\n'+x.nickname).join('\n'),expected);
 assert.equal(shared[0].title,'厳選コピーリスト');
 assert.equal(copied.length,0);
 await elements.allCopyActions.children.find(x=>x.textContent==='Androidへ送る').onclick();
 assert.equal(shared.length,2);
 assert.equal(JSON.parse(shared[1].text).items.map(x=>x.search+'\n'+x.nickname).join('\n'),expected+'\nQuagsire&0attack&3defense&3hp\nQuag0BC');
 assert.equal(JSON.parse(shared[1].text).items.length,3);
 navigator.share=undefined;
 await buttons[1].onclick();
 assert.equal(copied.at(-1),shared[0].text,'Fallback preserves exact IV metadata');await vm.runInContext('copyRecommendations([first],{})',context);assert.equal(copied.at(-1),expected,'Legacy two-line copy is preserved');
 navigator.share=async()=>{let e=Error('user cancelled');e.name='AbortError';throw e};
 const beforeCount=copied.length;
 await buttons[1].onclick();
 assert.equal(copied.length,beforeCount,'Cancel must not silently replace clipboard');
 navigator.share=async()=>{throw Error('blocked')};
 await buttons[1].onclick();
 assert(elements.message.textContent.includes('共有を開始できません'));
 const bad=result([{...row('0/11/12',null)}]);
 context.bad=bad;
 await vm.runInContext('shareRecommendations([bad],{})',context);
 assert.equal(shared.length,2,'Invalid search must never be shared');
 assert(elements.message.textContent.includes('検索式'));
 first.source_records=[{ivs:'0/11/12',cp:717,species:'wooper',search_string:'Wooper&0attack&3defense&3hp&cp717'},{ivs:'0/11/12',cp:625,species:'wooper',search_string:'Wooper&0attack&3defense&3hp&cp625'}];const cp=JSON.parse(vm.runInContext('overlayExport([first])',context));assert.equal(cp.items.length,3);assert.equal(cp.items[0].species,'wooper');assert.equal(cp.items[0].target_species,'quagsire');assert.equal(cp.items[0].target_name,'ヌオー');assert.equal(cp.items[0].cp,717);assert(cp.items[0].search.startsWith('Wooper&'));assert.equal(cp.items[1].cp,625);assert.equal(cp.items[2].cp,null);assert(vm.runInContext('recommendationExport(first)',context).includes('&cp717'));
 const oldRegional=result([row('13/8/11','Wooper (Paldean)&3attack&2defense&3hp')]);
 oldRegional.source_records=[{ivs:'13/8/11',cp:458,species:'wooper_paldean',search_string:'Wooper (Paldean)&3attack&2defense&3hp&cp458'}];
 const migrated=JSON.parse(vm.runInContext('overlayExport([oldRegional])',Object.assign(context,{oldRegional})));
 assert.equal(migrated.items[0].search,'Wooper&paldea&3attack&2defense&3hp&cp458');
 assert(vm.runInContext('recommendationExport(oldRegional)',context).startsWith('Wooper&paldea&3attack&2defense&3hp&cp458'));
 assert.equal(vm.runInContext('xxlProtectedSearch("Pumpkaboo&xxl&cp100")',context),'Pumpkaboo&xxl&cp100');
 assert.equal(vm.runInContext('xxlProtectedSearch("Pumpkaboo&!xxl&cp100")',context),'Pumpkaboo&cp100');
 assert.equal(vm.runInContext('xxlProtectedSearch("Quagsire&cp500")',context),'Quagsire&cp500');
 for(const [name,region] of [['Raichu (Alolan)','alola'],['Zigzagoon (Galarian)','galar'],['Growlithe (Hisuian)','hisui']]){
  const fixed=vm.runInContext('normalizedRegionalSearch('+JSON.stringify(name+'&1attack')+')',context);
  assert.equal(fixed,name.split(' (')[0]+'&'+region+'&1attack');
 }
 context.evolved={...first,candidate:{...first.candidate,species:'clodsire'},source_sections:['same-source']};
 vm.runInContext("catalog.clodsire={name:'Clodsire',name_ja:'ドオー',nickname_code:'Clod'};first.source_sections=['same-source'];displayedResults=[first,evolved]",context);
 const branches=JSON.parse(vm.runInContext('overlayExport([first,evolved])',context));
 assert.deepEqual([...new Set(branches.items.map(x=>x.target_name))],['ヌオー','ドオー']);
 assert(branches.items.every(x=>x.ivs&&x.nickname&&x.search));
 assert.equal(branches.items[0].search,branches.items[3].search,'Source searches stay exact across target stages');
 assert.equal(branches.items[0].nickname,branches.items[3].nickname,'Shared multi-stage nickname stays identical');
 // A third stage and a four-letter opponent exceed the original 12-character layout.
 const third={...first,candidate:{species:'swampert'}};
 first.selection.recommendations[0].evidence=[{opponent:'Quagsire',rating:650,mode:'default',shield:'s1'}];
 context.third=third;
 vm.runInContext("catalog.swampert={name:'Swampert',nickname_code:'Swa'};prepareLabels();displayedResults=[first,evolved,third];setNicknameSettings({opponent:true})",context);
 const threeStage=JSON.parse(vm.runInContext('overlayExport(displayedResults)',context));
 const sharedNick=threeStage.items.filter(item=>item.ivs==='0/11/12').map(item=>item.nickname);
 assert.equal(new Set(sharedNick).size,1);
 assert(sharedNick[0].length<=12&&sharedNick[0].endsWith('>Qua'));
 // Old results may have no usable matchup or catalog abbreviation.
 const fallback=result([{...row('0/11/12','Quagsire&0attack&3defense&3hp'),evidence:[]},
  {...row('1/11/12','Quagsire&1attack&3defense&3hp'),evidence:[]}]);
 context.fallback=fallback;
 vm.runInContext("delete catalog.quagsire.nickname_code;prepareLabels();render(fallback)",context);
 const fallbackItems=JSON.parse(vm.runInContext('overlayExport([fallback])',context)).items;
 assert.equal(fallbackItems.length,2);
 assert.notEqual(fallbackItems[0].nickname,fallbackItems[1].nickname);
 assert(fallbackItems.every(item=>vm.runInContext('validNickname('+JSON.stringify(item.nickname)+')',context)));
 const fallbackCopy=flatten(elements.results).find(e=>e.textContent==='ニックネームをコピー');
 await fallbackCopy.onclick();
 assert.equal(copied.at(-1),fallbackItems[0].nickname);
 assert.equal(vm.runInContext('recommendationExport(fallback)',context),
  fallbackItems.map(item=>item.search+'\n'+item.nickname).join('\n'));

 // Old saved batches contain unfiltered observations. A stale recommendation
 // must not become a generic IV search, an Android operation, or a discard.
 const cpmText=fs.readFileSync('vendor/pvpoke/src/js/pokemon/Pokemon.js','utf8').match(/var\s+cpms\s*=\s*\[([^\]]+)\]/)[1];
 context.table=cpmText.split(',').map(Number);
 vm.runInContext("cpms=table;catalog.wooper={baseStats:{atk:75,def:66,hp:146}};catalog.quagsire.baseStats={atk:152,def:143,hp:216}",context);
 const observed=cp=>({species:'wooper',ivs:'0/15/15',cp,search_string:'Wooper&0attack&4defense&4hp&cp'+cp});
 const before=result([row('0/15/15','Quagsire&0attack&4defense&4hp')]);
 before.source_records=[observed(435),observed(443)];
 before.ivs='0,15,15';
 before.rules={cp_cap:1500,cup_id:'all',allow_cp_downscaling:false};
 const [screened]=context.cpEligibleJobs([before],before.rules);
 assert.deepEqual(Array.from(screened.source_records,x=>x.cp),[435]);
 assert.deepEqual(JSON.parse(context.overlayExport([screened])).items.map(x=>x.cp),[435]);
 assert.equal(before.source_records.length,2,'Do not mutate stored observations');
 const blocked={...before,source_records:[observed(443)]};
 assert.throws(()=>context.cpEligibleJobs([blocked],before.rules),/計算対象がありません/);
 assert.equal(context.individualSearches(blocked,blocked.selection.recommendations[0]).length,0);
 context.renderSelectionResults([blocked]);
 assert.equal(vm.runInContext('displayedResults.length',context),0);
 assert(flatten(elements.results).some(x=>x.textContent.includes('進化後CP')));
 const dominated={...before,candidate:{species:'wooper'},source_records:[{...observed(443),cp_review:true},observed(435)],
  selection:{complete:true,recommendations:[],dominated_by:{'0/15/15':['1/14/14']}}};
 assert.deepEqual(Array.from(context.readerDiscardQueries([dominated])),[observed(435).search_string]);
 assert.equal(context.readerDiscardQueries([dominated,blocked]).length,0);
 const scaled={...before.rules,cup_id:'great_mega',allow_cp_downscaling:true};
 assert.throws(()=>context.cpEligibleJobs([blocked],scaled),/計算対象がありません/,'Mega rules do not downscale ordinary forms');
 const mega={...blocked,candidate:{species:'altaria_mega'},source_records:[{...observed(443),target_cp_max:1900}]};
 assert.equal(context.cpEligibleJobs([mega],scaled).length,1);
 assert.throws(()=>context.cpEligibleJobs([mega],before.rules),/計算対象がありません/);
 assert.equal(context.cpEligibleJobs([{...mega,reader_mega:true}],before.rules).length,1);

 console.log('Android Web Share: exact pairs, multi-result, duplicate, fallback, cancel, error: PASS');
})().catch(e=>{console.error(e);process.exitCode=1});


