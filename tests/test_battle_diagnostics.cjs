const {test, before} = require('node:test');
const assert = require('node:assert/strict');
let createBattleDiagnostics;
before(async () => {
  ({createBattleDiagnostics} = await import('../practice/battle-diagnostics.mjs'));
});

function fixture(capacity = 80) {
  let time = 50000;
  const d = createBattleDiagnostics({capacity, now: () => time,
    publicMoveIds: ['FIRE_SPIN', 'POWDER_SNOW', 'WATER_GUN', 'WEATHER_BALL_FIRE', 'NIGHT_SLASH']});
  const match = d.begin();
  return {d, match, tick: (ms=500) => { time += ms; }};
}
const N = (revision, turn, ownEnergy, settledAttacks = [], ownSlot = 0) =>
  ({revision, turn, ownEnergy, ownSlot, settledAttacks});
const F = (seq, turn, actor='self', moveId='FIRE_SPIN', kind='fast') =>
  ({seq, turn, actor, moveId, kind});
const ownMoves = d => d.snapshot().rows.filter(r => r.type === 'own_move');
const enemyMoves = d => d.snapshot().rows.filter(r => r.type === 'opponent_move');

test('Ninetales zero baseline; accepted/cancelled inputs, sent waits and 2 own/4 public attacks are distinguishable', () => {
  const {d, match, tick} = fixture();
  assert.equal(d.observe(match, N(0,1,0)),true);
  assert(d.touch(match, 'start', 'battle_field', 'touch'));
  assert(d.touch(match, 'cancel', 'battle_field', 'touch'));
  assert.deepEqual(d.snapshot().rows.map(r=>r.type), ['own_energy','touch_start','touch_cancel']);
  // Sanitized turn/cooldown chronology verified by a local native practice
  // fixture. There is no account, real roster, server access or data dependency.
  const published = [
    F(1,2,'opponent','POWDER_SNOW'),F(2,3),F(3,4,'opponent','POWDER_SNOW'),
    F(4,6),F(5,6,'opponent','POWDER_SNOW'),F(6,8,'opponent','POWDER_SNOW'),
  ];
  const actions=['fast','wait','wait','fast','wait','wait','wait','wait'];
  const energies=[0,0,10,10,10,20,20,20];
  assert(d.beginStep(match,'charge_1:25')===null);
  for(const [i,action] of actions.entries()){
    if(action==='fast')assert(d.acceptInput(match,action));
    const receipt=d.beginStep(match,action);
    tick();
    assert(d.finishStep(match,receipt,'ok',N(i+1,i+2,energies[i],published.filter(e=>e.turn<i+2))));
  }
  assert.deepEqual(d.snapshot().initial,{turn:1,own_energy:0});
  assert.deepEqual(d.snapshot().rows.filter(r=>r.type==='send').map(x=>x.action),actions);
  assert.deepEqual(ownMoves(d).map(({kind,move,turn})=>[kind,move,turn]),
    [3,6].map(turn=>['fast','FIRE_SPIN',turn]));
  assert.deepEqual(enemyMoves(d), [2,4,6,8].map(turn=>({type:'opponent_move',turn,move:'POWDER_SNOW'})));
  assert.deepEqual(d.snapshot().rows.filter(r=>r.type==='own_energy'&&'delta' in r).map(r=>r.delta),[10,10]);
});

test('charged selection, one timed charge submission and resolved confirmation are different evidence', () => {
  const {d, match, tick}=fixture();
  d.observe(match,N(10,13,44));
  d.acceptInput(match,'charge_1');
  d.touch(match,'start','swipe_board','touch');
  d.touch(match,'cancel','swipe_board','touch');
  assert.deepEqual(d.snapshot().rows.filter(r=>r.type==='send'),[]);
  const send=d.beginStep(match,'charge_1:24');
  assert(send);
  assert.equal(d.beginStep(match,'wait'),null,'one request in flight');
  tick();
  d.finishStep(match,send,'ok',N(11,14,9,[
    F(55,13,'self','WEATHER_BALL_FIRE','charge_announced'),
    F(56,14,'self','WEATHER_BALL_FIRE','charged'),
  ]));
  assert.deepEqual(d.snapshot().rows.find(r=>r.type==='send'),{type:'send',at_ms:0,action:'charge',slot:1});
  assert.deepEqual(ownMoves(d).map(r=>[r.kind,r.turn]),[['charged',14]]);
  assert.equal(d.snapshot().rows.find(r=>r.delta<0)?.delta,-35);
  assert(!d.copyText().includes('charge_1:24'));
});

test('known events are not repeated by recovered state, stale updates or duplicate seq',()=>{
  const {d,match}=fixture();
  d.observe(match,N(0,0,0));
  const first=d.beginStep(match,'wait');
  const disclosed=F(2,1,'opponent','WATER_GUN');
  d.finishStep(match,first,'ok',N(1,1,0,[disclosed]));
  const unconfirmed=d.beginStep(match,'fast');
  d.finishStep(match,unconfirmed,'transport_error');
  const recovered=d.beginRecovery(match,'transport_error');
  assert.equal(d.observe(match,N(99,99,50)),false,'no arbitrary observation applies while recovering');
  d.finishRecovery(match,recovered,'ok',N(2,2,0,[disclosed,disclosed, F(3,2,'opponent','WATER_GUN')]));
  assert.equal(enemyMoves(d).length,2);
  const same=d.beginRecovery(match,'manual');
  d.finishRecovery(match,same,'ok',N(2,2,0,[disclosed,F(3,2,'opponent','WATER_GUN')]));
  const stale=d.beginRecovery(match,'manual');
  d.finishRecovery(match,stale,'ok',N(1,1,100,[F(91,1,'opponent','NIGHT_SLASH')]));
  const older=d.beginStep(match,'wait');
  d.finishStep(match,older,'ok',N(1,1,100,[F(92,1,'opponent','NIGHT_SLASH')]));
  assert.deepEqual(d.snapshot().rows.filter(r=>r.type==='network').map(r=>r.state),
    ['recovering','advanced','recovering','unchanged','recovering','stale']);
  assert.equal(enemyMoves(d).length,2);
  assert.equal(ownMoves(d).length,0);
  const accepted=d.beginStep(match,'wait');
  d.finishStep(match,accepted,'ok',N(3,3,0,[F(4,3,'opponent','WATER_GUN'),F(4,3,'opponent','NIGHT_SLASH')]));
  assert.equal(enemyMoves(d).length,2,'conflicting duplicate is omitted');
});

test('rematch and recovery invalidate old receipts rather than inheriting a response',()=>{
  const {d,match:old}=fixture();
  d.observe(old,N(0,0,0));
  const inflight=d.beginStep(old,'fast');
  const syncing=d.beginRecovery(old,'conflict');
  assert.equal(d.finishStep(old,inflight,'ok',N(99,99,80,[F(99,99)])),false);
  assert(d.end(old));
  assert.equal(d.finishRecovery(old,syncing,'ok',N(100,100,80,[F(100,100)])),false);
  const fresh=d.begin();
  d.observe(fresh,N(0,0,0));
  const current=d.beginStep(fresh,'wait');
  assert.equal(d.finishStep(fresh,inflight,'ok',N(99,99,80)),false);
  assert.equal(d.finishStep(old,current,'ok',N(99,99,80)),false);
  assert.equal(d.finishRecovery(fresh,syncing,'ok',N(99,99,80)),false);
  assert(d.finishStep(fresh,current,'ok',N(1,1,0)));
  assert.equal(ownMoves(d).length,0);
  assert.deepEqual(d.snapshot().initial,{turn:0,own_energy:0});
  assert(!d.copyText().includes('superseded'));
});

test('only safelisted public moves, narrow UI/state values and explicitly accepted wire actions survive export',()=>{
  const {d,match}=fixture();
  const secret='private_Auth_SeED_xxyy';
  const classified=F(2,0,'opponent','WATER_GUN');
  const forged=F(3,0,'opponent','PRIVATE_AUTH_TOKEN');
  const future=F(4,2,'opponent','NIGHT_SLASH');
  const notResolved=F(5,0,'opponent','NIGHT_SLASH','charge_announced');
  const raw={
    ...N(0,0,0,[{...classified, energy:87, species:secret, seed:secret},forged,future,notResolved]),
    battle_id:secret,seed:secret,URL:'https://test.invalid/'+secret,account:secret,
    opponent:{id:secret,bench:[secret],energy:88}, unrecognized:{key:secret},
  };
  Object.defineProperty(raw,'hidden',{get(){throw new Error(secret);},enumerable:true});
  assert(d.observe(match,raw));
  assert(!d.touch(match,'start','battle_field',secret));
  assert(!d.acceptInput(match,'wait\n'+secret));
  assert(!d.state(match,'fullscreen',secret));
  assert.equal(d.beginStep(match,'charge_1:01'),null);
  const wait=d.beginStep(match,'wait');
  d.finishStep(match,wait,'rejected',{status:secret,headers:{authorization:secret}});
  const copy=JSON.parse(d.copyText());
  assert.equal(d.copyText(),JSON.stringify(copy,null,2));
  assert.equal(d.copyText().includes(secret),false);
  assert(!/seed|battle_id|account|authorization|opponent_energy|PRIVATE_AUTH|NIGHT_SLASH|https:/i.test(d.copyText()));
  assert.deepEqual(enemyMoves(d),[{type:'opponent_move',turn:0,move:'WATER_GUN'}]);
  assert.equal(Object.keys(copy).sort().join(','),'dropped,initial,rows,schema');
  assert(!d.copyText().includes('revision'));
  assert.equal(d.beginRecovery(match,'https://test.invalid/'+secret),null);
});

test('volatile ring remains bounded and keeps its independent proven zero even after wrap',()=>{
  const {d,match,tick}=fixture(4);
  d.observe(match,N(0,0,0));
  for(let i=0;i<55;i++){tick(40);d.touch(match,'start','battle_field','touch');}
  const s=d.snapshot();
  assert.equal(s.rows.length,4);assert.equal(s.dropped,52);
  assert.equal(s.initial.own_energy,0);
  assert.deepEqual(s.rows.map(r=>r.at_ms),[2080,2120,2160,2200]);
  s.rows[0].surface='untrusted';s.initial.own_energy=99;
  assert(!d.copyText().includes('untrusted'));
  assert.equal(d.snapshot().initial.own_energy,0);
  d.clear();
  assert.deepEqual(d.snapshot(),{schema:1,dropped:0,initial:null,rows:[]});
  assert(!d.touch(match,'start','battle_field','touch'));
  assert.throws(()=>createBattleDiagnostics({capacity:5000}));
});

test('visibility, fullscreen, pause and network states are separate; rendering does not repeat them',()=>{
  const {d,match,tick}=fixture();
  tick(15); assert(d.state(match,'visibility','hidden'));
  assert(!d.state(match,'visibility','hidden'));
  assert(d.state(match,'fullscreen','expanded'));
  tick(11); d.state(match,'fullscreen','native');
  d.state(match,'pause','settings');
  d.state(match,'visibility','visible');
  d.state(match,'pause','running');
  const s=d.beginRecovery(match,'manual');
  d.finishRecovery(match,s,'failed');
  assert.deepEqual(d.snapshot().rows.map(x=>x.type),
    ['visibility','fullscreen','fullscreen','pause','visibility','pause','network','network']);
  assert(d.snapshot().rows.every(x=>x.at_ms%10===0));
});

test('switch and revision gaps establish a new observed energy baseline, not fake gains/costs',()=>{
  const {d,match}=fixture();
  d.observe(match,N(0,0,0));
  let token=d.beginStep(match,'wait');
  d.finishStep(match,token,'ok',N(1,1,18,[],1));
  token=d.beginRecovery(match,'manual');
  d.finishRecovery(match,token,'ok',N(4,4,27,[],1));
  token=d.beginStep(match,'wait');
  d.finishStep(match,token,'ok',N(5,5,30,[],1));
  assert.deepEqual(d.snapshot().rows.filter(r=>r.type==='own_energy').map(r=>[r.value,r.delta,r.baseline]),
    [[0,undefined,true],[18,undefined,true],[27,undefined,true],[30,3,undefined]]);
  assert(d.copyText().indexOf('ownSlot')===-1);
});
