'use strict';
const assert=require('node:assert/strict');
(async()=>{
 const {createBattleSound}=await import('../practice/fast-count/battle-sound.mjs');
 const audio=createBattleSound();
 const record=[];
 const context={state:'running',currentTime:2,destination:{},
  createOscillator(){
   const r={frequency:[],gain:[],starts:[],stops:[]};record.push(r);
   return {frequency:{setValueAtTime:(...x)=>r.frequency.push(x),exponentialRampToValueAtTime:(...x)=>r.frequency.push(x)},
    connect(){},disconnect(){r.disconnected=true;},start(x){r.starts.push(x);},stop(x){r.stops.push(x);},set onended(fn){r.end=fn;}};
  },
  createGain(){
   const r=record.at(-1),set=(...x)=>r.gain.push(x);
   return {gain:{setValueAtTime:set,linearRampToValueAtTime:set,exponentialRampToValueAtTime:set},connect(){},disconnect(){}};
  }};
 assert.equal(audio.play(context,'swipe',{volume:0,key:'silence'}),false);
 context.state='suspended';
 assert.equal(audio.play(context,'swipe',{key:'swipe-1'}),false);
 context.state='running';
 assert.equal(record.length,0);
 assert.equal(audio.play(context,'swipe',{key:'swipe-1'}),true);
 assert.equal(audio.play(context,'swipe',{key:'swipe-1'}),false);
 assert.equal(record.length,1);
 audio.stop();assert.equal(record[0].stops.length,2);
 record[0].end();assert.equal(record[0].disconnected,true);
 const starts=new Set();
 for(const actor of ['self','opponent'])for(let turns=1;turns<=5;turns++){
  const before=record.length;
  assert(audio.play(context,'fast',{turns,actor,move:'TACKLE'}));
  assert.equal(record.length,before+1,'One confirmed fast hit has one onset');
  starts.add(record.at(-1).frequency[0][0]);
  record.at(-1).end();
 }
 assert.equal(starts.size,10);
 assert.equal(audio.play(context,'fast',{turns:0}),false);
 assert.equal(audio.play(context,'fast'),false);
 assert.equal(audio.play(context,'non-event'),false);
 const patterns=new Set();
 for(const kind of ['charged','shield','switch','faint','swipe','countdown','go','win','loss','draw']){
  const before=record.length;
  assert(audio.play(context,kind,{volume:1}));
  const frames=record.slice(before);
  patterns.add(JSON.stringify(frames.map(x=>x.frequency)));
  for(const r of frames){
   assert(r.gain.every(([gain])=>gain>=0&&gain<=.4));
   assert(r.starts[0]>=2&&r.stops[0]>r.starts[0]);
   r.end();
  }
 }
 assert.equal(patterns.size,10);
 for(let i=0;i<12;i++)assert(audio.play(context,'swipe',{key:'rate-'+i}));
 assert.equal(audio.play(context,'swipe',{key:'voice budget'}),false);
 console.log('Battle synth cues, mute, suspension, one note per confirmed fast hit, dedupe and polyphony limit passed');
})().catch(error=>{console.error(error);process.exitCode=1;});
