// Original vector/text motifs retained from the reviewed #206/#249 drafts.
// Select these only for a confirmed public fast hit. This module owns no
// event filtering, combat clock, input, audio, timers, or replay behavior.
const motifs = {
  SHADOW_CLAW:['╱╱╱','✦','ghost','claw'], HEX:['◈','◇','ghost','orbit'], ASTONISH:['✧','✷','ghost','burst'],
  MUD_SHOT:['●','••','ground','shot'], MUD_SLAP:['◕','◔','ground','burst'],
  WATER_GUN:['≋','·','water','shot'], BUBBLE:['◯°','◦','water','orbit'], WATERFALL:['≋','⋮','water','drop'],
  DRAGON_BREATH:['≋','✦','dragon','wave'], DRAGON_TAIL:['⌁','◆','dragon','sweep'],
  COUNTER:['✊','✧','fighting','strike'], KARATE_CHOP:['✋','╱','fighting','claw'],
  FORCE_PALM:['◉','✧','fighting','pulse'], INFESTATION:['∴','∵','bug','swarm'],
  CHARM:['♥','♡','fairy','orbit'], FAIRY_WIND:['❋','✦','fairy','wave'],
  PECK:['››','·','flying','strike'], WING_ATTACK:['⌢⌢','✶','flying','sweep'],
  THUNDER_SHOCK:['ϟ','✦','electric','shot'], VOLT_SWITCH:['ϟϟ','◇','electric','burst'],
  BULLET_SEED:['•••','·','grass','shot'], VINE_WHIP:['⌁','❋','grass','sweep'],
  INCINERATE:['▲','✺','fire','burst'], FIRE_SPIN:['✺','·','fire','orbit'],
  POWDER_SNOW:['❄','❅','ice','drop'], ICE_SHARD:['◆','◇','ice','shot'],
  LICK:['◑','~','ghost','sweep'], QUICK_ATTACK:['»','›','normal','strike'],
};
const tints={ghost:'#ddafff',ground:'#edc282',water:'#8bdbff',dragon:'#a5b7ff',
  fighting:'#ffc28c',fairy:'#ffafe1',flying:'#c6edff',electric:'#ffe985',
  grass:'#a6f197',fire:'#ffa97d',ice:'#c5f7ff',normal:'#fff2ce',bug:'#d6ee78'};
const vectors={
  claw:[-28,16,24,1.52],orbit:[-13,-19,65,1.45],burst:[-5,0,12,1.75],
  shot:[-34,11,0,1.32],drop:[0,-30,-6,1.35],wave:[-22,-9,18,1.46],
  sweep:[-30,-4,52,1.58],strike:[-34,10,-10,1.48],
  pulse:[0,0,0,1.72],swarm:[-16,13,72,1.55],
};
// Keep the high-contrast moment distinct from the tail on these two cues.
// Neither the visual lifetime nor the battle's hit timing changes.
const shortPeakMoves = new Set(['COUNTER','FORCE_PALM']);
const fallback = ['•','✴','◆','▲','✦','✺'];
const pin = 'translate(-50%,50%)';
function framesFor(style,actor,softTail) {
  if (style==='default') return [
    {opacity:1,transform:pin+' scale(.72)'},
    {opacity:0,transform:pin+' scale(1.45)'},
  ];
  const [dx,dy,rotation,scale]=vectors[style];
  const toward = actor==='self' ? -1 : 1;
  const at=(x,y,r,s)=>pin+' translate('+x+'px,'+y+'px) rotate('+r+'deg) scale('+s+')';
  return [
    {opacity:.75,transform:at(-toward*dx,-toward*dy,0,.65)},
    {opacity:1,transform:at(0,0,toward*rotation/3,scale),offset:.28},
    {opacity:softTail ? .72 : .90,transform:at(0,0,0,1),offset:.74},
    {opacity:0,transform:at(toward*7,toward*5,0,1.08)},
  ];
}
export function selectFastHitVisual(input) {
  if (!input||typeof input!=='object') return null;
  const {kind,actor,moveId,turns,reducedMotion=false}=input;
  if (kind!=='fast'||(actor!=='self'&&actor!=='opponent')) return null;
  const bounded=Number.isInteger(turns)&&turns>=1&&turns<=5 ? turns : 0;
  const profile=bounded!==0&&typeof moveId==='string'&&Object.hasOwn(motifs,moveId) ? motifs[moveId] : null;
  const [symbol,trail,type,style]=profile||[fallback[bounded],'',null,'default'];
  return {symbol,trail,color:type===null?null:tints[type],style,
    // Same display/clear interval as current main. Nothing schedules an attack.
    durationMs:bounded===1?180:240,
    frames:reducedMotion ? [] : framesFor(style,actor,shortPeakMoves.has(moveId))};
}
