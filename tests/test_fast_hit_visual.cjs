const test=require('node:test');
const assert=require('node:assert/strict');
const modulePromise=import('../practice/fast-count/fast-hit-visual.mjs');
const move=(moveId,turns,extra={})=>({kind:'fast',actor:'self',moveId,turns,...extra});
const oldProfiles=('SHADOW_CLAW HEX ASTONISH MUD_SHOT MUD_SLAP WATER_GUN BUBBLE WATERFALL DRAGON_BREATH DRAGON_TAIL COUNTER KARATE_CHOP CHARM FAIRY_WIND PECK WING_ATTACK THUNDER_SHOCK VOLT_SWITCH BULLET_SEED VINE_WHIP INCINERATE FIRE_SPIN POWDER_SNOW ICE_SHARD LICK QUICK_ATTACK').split(' ');

test('preserves all 26 allowlisted motifs and does not treat fallback as bespoke',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  assert.equal(oldProfiles.length,26);
  const known=oldProfiles.map(id=>choose(move(id,2)));
  assert.equal(new Set(known.map(x=>[x.symbol,x.trail,x.color,x.style].join('/'))).size,26);
  assert.ok(known.every(x=>x.style!=='default'&&x.color?.startsWith('#')&&x.frames.length===4));
  assert.equal(choose(move('UNKNOWN',3)).symbol,'▲');
});
test('palm pulse and bug swarm stay distinct even as static shapes',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  for(const actor of ['self','opponent'])for(const reducedMotion of [true,false]){
    for(const [id,symbol,style] of [['FORCE_PALM','◉','pulse'],['INFESTATION','∴','swarm']]){
      const v=choose(move(id,3,{actor,reducedMotion}));
      assert.deepEqual([v.symbol,v.style,v.durationMs,v.frames.length],[symbol,style,240,reducedMotion?0:4]);
      assert.equal(choose(move(id,3,{actor,kind:'fast_timing'})),null);
      assert.equal(choose(move(id,3,{actor,kind:'tap'})),null);
    }
  }
});
test('distinguishes same-turn confirmed hits without changing their lifetime',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  for(const pair of [
    [['SHADOW_CLAW',2],['MUD_SHOT',2]],
    [['CHARM',3],['BUBBLE',3]],
    [['FORCE_PALM',3],['INFESTATION',3]],
  ]){
    const [a,b]=pair.map(x=>choose(move(...x)));
    assert.notEqual(a.symbol,b.symbol);assert.notEqual(a.color,b.color);
    assert.equal(a.durationMs,b.durationMs);
  }
});
test('reduced motion keeps static semantic shape but creates no animation',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  const a=choose(move('CHARM',3)), b=choose(move('CHARM',3,{reducedMotion:true}));
  assert.deepEqual(b,{...a,frames:[]});assert.equal(b.symbol,'♥');
  assert.deepEqual(choose(move('UNKNOWN',3,{reducedMotion:true})).frames,[]);
});
test('mirror each side only around existing hit anchor',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  const a=choose(move('SHADOW_CLAW',2)), b=choose(move('SHADOW_CLAW',2,{actor:'opponent'}));
  assert.deepEqual({...a,frames:[]},{...b,frames:[]});
  assert.deepEqual(a.frames[2],b.frames[2]);
  assert.match(a.frames[0].transform,/translate\(-28px,16px\)/);
  assert.match(b.frames[0].transform,/translate\(28px,-16px\)/);
});
test('exact current fallback for absent, malformed or unknown input',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  for(const x of ['UNKNOWN','force_palm','__proto__','constructor','<script>',null,42]){
    const fallback=[1,2,3,4,5].map(n=>choose(move(x,n)));
    assert.deepEqual(fallback.map(v=>v.symbol),['✴','◆','▲','✦','✺']);
    assert.deepEqual(fallback.map(v=>v.durationMs),[180,240,240,240,240]);
    assert.ok(fallback.every(v=>v.trail===''&&v.style==='default'&&v.color===null));
  }
  for(const n of [0,6,NaN,'2',undefined]){
    const f=choose(move('SHADOW_CLAW',n));
    assert.equal(f.symbol,'•');assert.equal(f.durationMs,240);
  }
});
test('only resolved-fast caller can select a profile; surface has no reused mutation',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  for(const kind of ['fast_timing','tap','charge_announced','charged','switch','shield','passive']){
    assert.equal(choose(move('CHARM',3,{kind})),null);
  }
  assert.equal(choose(move('CHARM',3,{actor:'private'})),null);
  for(const bad of [null,undefined,5,'fast',[]]) assert.equal(choose(bad),null);
  const x=choose(move('CHARM',3));
  x.frames[0].transform='modified';
  assert.notEqual(choose(move('CHARM',3)).frames[0].transform,'modified');
});

test('only the two measured cues separate the bright hit from its tail',async()=>{
  const {selectFastHitVisual:choose}=await modulePromise;
  const short=new Set(['COUNTER','FORCE_PALM']);
  for(const actor of ['self','opponent'])for(const id of [...new Set([...oldProfiles,'FORCE_PALM','INFESTATION'])]){
    const result=choose(move(id,3,{actor}));
    assert.equal(result.durationMs,240);
    assert.equal(result.frames[1].opacity,1);
    assert.equal(result.frames[2].offset,.74);
    assert.equal(result.frames[2].opacity,short.has(id)?.72:.90);
    assert.equal(choose(move(id,3,{actor,reducedMotion:true})).frames.length,0);
  }
});
