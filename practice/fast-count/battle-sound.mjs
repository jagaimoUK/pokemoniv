// Original, short oscillator cues. No samples, network access, or AudioContext
// creation here. The UI owns gesture unlock, event validity, and mute settings.
const battleSoundNotes={
 countdown:[[0,540,540,.075,.26]],go:[[0,540,660,.08,.22],[.088,690,780,.10,.22]],
 swipe:[[0,670,930,.062,.26]],charged:[[0,325,210,.14,.32],[.024,610,360,.13,.19]],
 shield:[[0,690,560,.10,.23],[.025,990,790,.11,.16]],
 switch:[[0,410,680,.115,.24]],faint:[[0,360,325,.10,.22],[.104,288,220,.10,.22]],
 win:[[0,420,420,.098,.21],[.108,530,530,.10,.23],[.211,640,650,.125,.24]],
 loss:[[0,440,425,.10,.21],[.105,348,331,.10,.23],[.210,260,246,.115,.23]],
 draw:[[0,420,420,.10,.22],[.105,419,419,.10,.22]]
};
// Original pitch contours for the reference moves. Keep one onset, the
// same duration and the same gain, so a hit still counts once.
const hitEndRatio={COUNTER:[.53,.43],FORCE_PALM:[.77,.67],INFESTATION:[.90,.83],CHARM:[.64,.49]};
function battleToneShape(kind,actor,turns,move){
 const enemy=actor==='opponent';
 if(kind==='fast'||kind==='windup'){
  if(!Number.isInteger(turns)||turns<1||turns>5)return null;
  let hash=0;
  if(typeof move==='string'){
   for(let i=0;i<Math.min(64,move.length);i++)hash=(hash*31+move.charCodeAt(i))>>>0;
  }
  const accent=move==='WATER_GUN' ? 1.16 : move==='LICK' ? .98 :
    move==='DRAGON_BREATH' ? .83 : 1+(hash%23-11)*.014;
  const pitch=(1-(turns-1)*.092)*accent;
  // A quiet rising triangle precedes the single descending hit. The move
  // can still be unknown for a public, in-progress opponent action.
  if(kind==='windup'){
   const start=(enemy?195:375)*pitch;
   return [[0,start,start*(enemy?1.45:1.8),.085,.23]];
  }
  const start=(enemy?340:510)*pitch;
  const duration=.062+turns*.013;
  // Every confirmed fast hit has one onset; distinguish move/cadence without
  // suggesting multiple counts via multiple notes.
  const ratio=Object.hasOwn(hitEndRatio,move)?hitEndRatio[move][enemy?1:0]:(enemy?.56:.69);
  return [[0,start,start*ratio,duration,enemy?.34:.40]];
 }
 if(!Object.hasOwn(battleSoundNotes,kind))return null;
 const notes=battleSoundNotes[kind];
 if(!enemy||!['charged','shield','switch','faint'].includes(kind))return notes;
 return notes.map(([delay,start,end,duration,gain])=>[delay,start*.77,end*.77,duration,gain*.85]);
}
export function createBattleSound(){
 const played=new Set(),active=new Set();
 function stop(){
  for(const tone of active){
   try{tone.stop();}catch{}
  }
 }
 function play(context,kind,{actor,turns,move,volume=.65,key}={}){
  if(!context||context.state!=='running'||!Number.isFinite(volume)||volume<=0)return false;
  if(typeof key==='string'&&key.length<=180&&played.has(key))return false;
  const notes=battleToneShape(kind,actor,turns,move);
  if(!notes||active.size+notes.length>12)return false;
  try{
   const now=context.currentTime;
   const peak=Math.min(1,volume);
   for(const [delay,start,end,duration,gain] of notes){
    const tone=context.createOscillator(),amp=context.createGain(),at=now+delay;
    tone.type=kind==='windup'?'triangle':'sine';
    tone.frequency.setValueAtTime(start,at);
    tone.frequency.exponentialRampToValueAtTime(end,at+duration);
    amp.gain.setValueAtTime(0,at);
    amp.gain.linearRampToValueAtTime(gain*peak,at+.009);
    amp.gain.exponentialRampToValueAtTime(Math.min(.0002,gain*peak/16),at+duration);
    amp.gain.linearRampToValueAtTime(0,at+duration+.006);
    tone.connect(amp);amp.connect(context.destination);
    tone.onended=()=>{
     active.delete(tone);
     try{tone.disconnect();amp.disconnect();}catch{}
    };
    tone.start(at);tone.stop(at+duration+.009);active.add(tone);
   }
  }catch{return false;}
  if(typeof key==='string'&&key.length<=180){
   played.add(key);
   if(played.size>256)played.delete(played.values().next().value);
  }
  return true;
 }
 return {play,stop};
}
