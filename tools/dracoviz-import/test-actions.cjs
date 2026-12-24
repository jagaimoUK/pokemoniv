const {test}=require('node:test'),assert=require('node:assert/strict');
const {createDracovizActions,DV_PATH,DV_MAX_RESPONSE}=require('./dracoviz_actions.js');
const url='https://www.dracoviz.gg/en/tournament/abcdef123456', token='a'.repeat(64);
const json=x=>new Response(JSON.stringify(x),{headers:{'content-type':'application/json'}});
test('no implicit transport and exact owner-only command envelopes',async()=>{
 assert.deepEqual(createDracovizActions(null),{});
 let calls=[];const a=createDracovizActions(async(path,payload,signal)=>{calls.push([path,payload,signal instanceof AbortSignal]);return json({ok:true});});
 await a.previewPublic(url);await a.saveEvent({candidate_ref:token,own_participant_index:2});await a.listSaved({page_size:8,before_snapshot_id:9});await a.readSaved(8);
 await a.previewRoster({operation:'preview-dracoviz-reviewed-roster',snapshot_id:8,participant_index:2,participant_token:token,reviewed_roster_token:token});
 assert.deepEqual(calls.map(x=>x[0]),Array(5).fill(DV_PATH));assert(calls.every(x=>x[2]));
 assert.deepEqual(calls[0][1],{operation:'stage-dracoviz-public',url});assert.deepEqual(calls[1][1],{operation:'save-dracoviz-candidate',candidate_ref:token,own_participant_index:2});assert.equal(a.useRoster,undefined);
});
test('reject invalid source/ref/IDs without transport',async()=>{
 let calls=0;const a=createDracovizActions(async()=>{calls++;return json({});});
 for(const value of [url+'?q=1',url+'/', 'https://evil.invalid/en/tournament/abcdef123456'])await assert.rejects(a.previewPublic(value));
 for(const x of [{candidate_ref:'bad',own_participant_index:null},{candidate_ref:token,own_participant_index:0,owner:'bad'},{candidate_ref:token,own_participant_index:2048}])await assert.rejects(a.saveEvent(x));
 await assert.rejects(a.listSaved({page_size:9}));await assert.rejects(a.readSaved(0));assert.equal(calls,0);
});
test('bounded and typed response; failure never retries',async()=>{
 const bad=[()=>new Response('{}',{status:401,headers:{'content-type':'application/json'}}),()=>new Response('{}',{headers:{'content-type':'text/html'}}),()=>new Response(JSON.stringify([]),{headers:{'content-type':'application/json'}}),()=>new Response('{}',{headers:{'content-type':'application/json','content-length':String(DV_MAX_RESPONSE+1)}}),()=>new Response('{}',{headers:{'content-type':'application/json','content-length':'3'}}),()=>new Response(new Uint8Array(DV_MAX_RESPONSE+1),{headers:{'content-type':'application/json'}})];
 let calls=0;
 for(const make of bad){const a=createDracovizActions(async()=>{calls++;return make();});await assert.rejects(a.readSaved(1));}
 assert.equal(calls,bad.length);
});
test('close cancels a stale response, including an ignored signal; no later request replay',async()=>{
 let resolve, calls=0,alive=true;const a=createDracovizActions(()=>{calls++;return new Promise(r=>{resolve=r;});},{isCurrent:()=>alive});
 const pending=a.previewPublic(url);a.abortAll();await assert.rejects(pending);resolve(json({ignored:true}));alive=false;await assert.rejects(a.readSaved(1));assert.equal(calls,1);
});
