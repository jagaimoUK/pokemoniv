const fs=require('fs'),vm=require('vm'),assert=require('assert');
const script=fs.readFileSync('pvpoke_app_ui.py','utf8').split('<script>')[1].split('</script>')[0];
const els={};function element(){return {value:'',textContent:'',hidden:false,disabled:false,children:[],append(x){this.children.push(x)},replaceChildren(){this.children=[]}}}
const c={document:{getElementById(k){return els[k]??=element()},createElement:element},location:{hash:''},URLSearchParams};vm.createContext(c);vm.runInContext(script,c);
vm.runInContext(`catalog={};for(const id of ['wooper','wooper_shadow','quagsire','quagsire_shadow','mew'])catalog[id]={name:id,fastMoves:['FAST'],chargedMoves:['C1','C2'],default_moves:{fast:'FAST',charged1:'C1',charged2:'C2'}};`,c);
const job=(id,cp)=>({candidate:{species:id,fast:'FAST',charged1:'C1',charged2:'C2'},name:id,ivs:'0,11,12',candidate_count:1,warnings:[],source_sections:[1],source_records:[{species:'wooper_shadow',ivs:'0/11/12',cp,search_string:'Wooper&shadow&0attack&3defense&3hp&cp'+cp}]});
c.jobs=[job('wooper_shadow',451),job('quagsire_shadow',451)];
vm.runInContext('setImportedJobs(jobs);applyBulkStatus("normal")',c);
assert.deepEqual(Array.from(vm.runInContext('importedJobs.map(j=>j.candidate.species)',c)),['wooper','quagsire']);
assert(vm.runInContext('importedJobs.every(j=>j.ivs==="0,11,12"&&j.source_records[0].cp===451)',c));
assert(vm.runInContext('importedJobs.every(j=>j.source_records[0].search_string.endsWith("&!shadow&!purified"))',c));
els.bulkStatusUndo.onclick();assert.equal(vm.runInContext('importedJobs[0].candidate.species',c),'wooper_shadow');
vm.runInContext('applyBulkStatus("purified")',c);assert.equal(vm.runInContext('importedJobs[1].pokemon_status',c),'purified');
assert(vm.runInContext('importedJobs[0].source_records[0].search_string.includes("&purified")',c));
vm.runInContext('applyBulkStatus("shadow");applyBulkStatus("shadow")',c);assert.equal(vm.runInContext('importedJobs[0].source_records[0].search_string.match(/&shadow/g).length',c),1);
// Unsupported variants must leave ALL jobs unchanged.
c.bad=[job('wooper',451),job('mew',450)];vm.runInContext('setImportedJobs(bad);applyBulkStatus("shadow")',c);
assert.equal(vm.runInContext('importedJobs[0].candidate.species',c),'wooper');assert(els.message.textContent.includes('全体の変更を中止'));
vm.runInContext('applyBulkStatus("purified")',c);assert.equal(vm.runInContext('importedJobs[0].candidate.species',c),'wooper');assert(els.message.textContent.includes('リトレーン可能'));
// Source species also require a valid variant, even when a final evolution exists.
vm.runInContext('const shadowWooper=catalog.wooper_shadow;delete catalog.wooper_shadow;setImportedJobs([jobs[1]]);applyBulkStatus("shadow")',c);assert.equal(vm.runInContext('importedSingle.candidate.species',c),'quagsire_shadow');
// Single-form data and copied searches preserve IV and CP; status survives the run job.
vm.runInContext('catalog.wooper_shadow=shadowWooper;setImportedJobs(null);setCandidate({species:"wooper",fast:"FAST",charged1:"C1",charged2:"C2"});el("ivs").value="1,2,3";applyBulkStatus("purified")',c);
assert.equal(vm.runInContext('inputPokemonStatus',c),'purified');assert.equal(els.ivs.value,'1,2,3');
c.result={pokemon_status:'purified',source_records:[{species:'wooper',ivs:'1/2/3',cp:500,search_string:'Wooper&shadow&1attack&1defense&1hp&cp500'}]};c.iv={ivs:'1/2/3',search_string:'Quagsire&shadow&1attack&1defense&1hp'};
assert.equal(vm.runInContext('individualSearches(result,iv)[0].search',c),'Wooper&1attack&1defense&1hp&cp500&purified');
assert.equal(vm.runInContext('individualSearches({pokemon_status:"normal"},iv)[0].search',c),'Quagsire&1attack&1defense&1hp&!shadow&!purified');
vm.runInContext('active=true;applyBulkStatus("normal")',c);assert.equal(vm.runInContext('inputPokemonStatus',c),'purified');
console.log('Bulk status: normal/shadow/purified, undo, atomic failure, source CP, exports, busy guard: PASS');


c.result={source_records:[
 {species:'wooper',ivs:'1/2/3',cp:500,pokemon_status:'normal',search_string:'Wooper&cp500&!shadow&!purified'},
 {species:'wooper',ivs:'1/2/3',cp:500,pokemon_status:'purified',search_string:'Wooper&cp500&purified'}]};
assert.deepEqual(Array.from(vm.runInContext('individualSearches(result,iv).map(x=>x.search)',c)),
 ['Wooper&cp500&!shadow&!purified','Wooper&cp500&purified']);

const execute=code=>vm.runInContext(code,c);
const observed=(cp,tallest=false)=>({species:'wooper',ivs:'1/2/3',cp,tallest,
 search_string:'Wooper&1attack&1defense&1hp&cp'+cp});
c.boundary=[observed(1500,true),observed(1501,true)];
c.keepRow={ivs:'1/2/3',search_string:'Wooper&1attack&1defense&1hp',grade:'A候補',evidence:[]};
execute(`
 catalog.wooper.baseStats={atk:100,def:100,hp:100};
 catalog.quagsire.baseStats={atk:202,def:100,hp:100};
 catalog.wooper_mega={tags:['mega']};
 cpms=[Math.sqrt(600.1/(101*Math.sqrt(102*103)/10)),
       Math.sqrt(751.1/(101*Math.sqrt(102*103)/10))];
 const regular={cp_cap:1500,cup_id:'all',max_level:50};
 const mega={...regular,cup_id:'great_mega',allow_cp_downscaling:true};
 const mixed={candidate:{species:'wooper'},ivs:'1,2,3',source_records:boundary,rules:regular,
              selection:{recommendations:[keepRow]}};
`);
assert.deepEqual(Array.from(execute('readerEligibleJob(mixed,regular).source_records.map(r=>r.cp)')),[1500]);
assert.deepEqual(Array.from(execute('individualSearches(mixed,keepRow).map(r=>r.cp)')),[1500]);
const sharedBoundary=JSON.parse(execute('overlayExport([mixed])')).items;
assert.equal(sharedBoundary.length,1);
assert.equal(sharedBoundary[0].cp,1500);
assert.equal(sharedBoundary[0].tallest,true,'An independently recommended individual retains its height observation');
assert.deepEqual(Array.from(execute('individualSearches({...mixed,source_records:[boundary[1]]},keepRow)')),[]);
assert.equal(execute('eligibleReaderRecommendations({...mixed,source_records:[boundary[1]]}).selection.recommendations.length'),0);
assert(!execute('readerSourceEligible(boundary[1],"wooper",mega)'));
assert(execute('readerSourceEligible(boundary[1],"wooper_mega",mega)'));
assert(!execute('readerSourceEligible(boundary[1],"wooper_mega",regular)'));
c.evolution=[observed(600),observed(751)];
assert.deepEqual(Array.from(execute('readerEligibleJob({...mixed,candidate:{species:"quagsire"},source_records:evolution},regular).source_records.map(r=>r.cp)')),[600]);
assert.deepEqual(Array.from(execute('individualSearches({...mixed,candidate:{species:"quagsire"},source_records:evolution},keepRow).map(r=>r.cp)')),[600]);
assert.equal(execute('individualSearches({...mixed,source_records:[{...boundary[0],cp:undefined}]},keepRow)[0].cp'),1500);
assert.equal(execute('readerEligibleJob({...mixed,source_records:[]},regular).ivs'),'1,2,3');
console.log('Measured CP 1500/1501, same IV, evolved CP, Mega downscaling, TALLEST overlap, legacy data: PASS');
