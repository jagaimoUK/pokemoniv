"use strict";
// Offline-only guarded candidate. No engine import, endpoint, or default.
function integerPublicHpRange(bucket, possibleMaxHp){
 if(!Number.isInteger(bucket)||bucket<0||bucket>20||!Array.isArray(possibleMaxHp)||
    !possibleMaxHp.length||possibleMaxHp.length>1024||
    possibleMaxHp.some(x=>!Number.isInteger(x)||x<1||x>1024))return null;
 let low=Infinity,high=-Infinity;
 for(const max of new Set(possibleMaxHp)){
  // Native nonnegative Math.round(hp/max*20), including exact half boundaries.
  // Binary search exact integer cutoffs, preserving native rounding.
  const firstAtLeast=value=>{
   let l=1,r=max+1;
   while(l<r){
    const mid=Math.floor((l+r)/2);
    if(Math.round(mid/max*20)>=value)r=mid;else l=mid+1;
   }
   return l;
  };
  const first=firstAtLeast(bucket),last=firstAtLeast(bucket+1)-1;
  if(first<=last){low=Math.min(low,first);high=Math.max(high,last);}
 }
 return Number.isFinite(low)?[low,high]:null;
}
function publicStatEnvelope(baseSta,baseDef,legalCpms){
 if(!Number.isInteger(baseSta)||baseSta<=0||!Number.isInteger(baseDef)||baseDef<=0||
    !Array.isArray(legalCpms)||!legalCpms.length||legalCpms.length>110||
    legalCpms.some(c=>!Number.isFinite(c)||c<=0||c>1))return null;
 const possibleMaxHp=[...new Set(legalCpms.flatMap(cpm=>Array.from({length:16},(_,iv)=>Math.max(10,Math.floor((baseSta+iv)*cpm)))))];
 return {possibleMaxHp,baseDefense:[baseDef*Math.min(...legalCpms),(baseDef+15)*Math.max(...legalCpms)]};
}
function chargedDamageBounds({attack,ownAttackStage,defense,power,stab,effectiveness,
                              defenderStages=[-4,4],divisor=4,classic=true}={}){
 const pair=(x)=>Array.isArray(x)&&x.length===2&&x.every(Number.isFinite)&&x[0]<=x[1];
 const stage=(x)=>Number.isInteger(x)&&Math.abs(x)<=4;
 if(!classic||!Number.isFinite(attack)||attack<=0||!stage(ownAttackStage)||
    !pair(defense)||defense[0]<=0||!pair(defenderStages)||!defenderStages.every(stage)||
    ![power,stab,effectiveness,divisor].every(x=>Number.isFinite(x)&&x>0))return null;
 const scale=n=>n>=0?(divisor+n)/divisor:divisor/(divisor-n);
 const force=power*stab*attack*scale(ownAttackStage)*effectiveness*.5*1.2999999523162841796875;
 const lo=force/(defense[1]*scale(defenderStages[1])),hi=force/(defense[0]*scale(defenderStages[0]));
 if(!Number.isFinite(lo)||!Number.isFinite(hi))return null;
 // Bound away from floating-point breakpoints rather than claiming exact damage.
 return [Math.max(1,Math.floor(lo-1e-8)+1),Math.floor(hi+1e-8)+1];
}
function chooseGuaranteedCharge(view, {possibleMaxHp, assessDamage}={}){
 const legal=view.legal_actions.filter(a=>/^charge_[0-2]$/.test(a));
 const baseline=legal[0]??null;
 if(view.phase!=="turn"||legal.length<2||view.opponent?.shields!==0||
    typeof assessDamage!=="function")return baseline;
 const foe=view.opponent.active_species;
 const observed=view.opponent.revealed?.filter(r=>r.species===foe&&!r.fainted);
 if(observed?.length!==1)return baseline;
 const hp=integerPublicHpRange(observed[0].hp_bucket_5pct,possibleMaxHp);
 if(!hp)return baseline;
 const own=view.own?.team?.[view.own.active_slot];
 const valid=b=>Array.isArray(b)&&b.length===2&&b.every(Number.isSafeInteger)&&b[0]>=1&&b[0]<=b[1];
 const damage=(a)=>{
  const move=own?.charged_moves?.[Number(a.at(-1))]?.move_id;
  if(typeof move!=="string"||typeof own.species!=="string")return null;
  return assessDamage({ownSpecies:own.species,attackStage:own.buffs?.[0],
                       candidateMove:move,opponentSpecies:foe});
 };
 try{
  const first=damage(baseline);
  // Baseline must be conclusively non-KO, not merely missing a guarantee.
  if(!valid(first)||first[1]>=hp[0])return baseline;
  for(const alt of legal.slice(1)){
   const bound=damage(alt);
   if(valid(bound)&&bound[0]>=hp[1])return alt;
  }
 }catch(_){return baseline;}
 return baseline;
}
module.exports={integerPublicHpRange,publicStatEnvelope,chargedDamageBounds,chooseGuaranteedCharge};
