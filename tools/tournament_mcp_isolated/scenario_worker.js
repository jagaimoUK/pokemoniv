"use strict";
// Offline adapter: same pinned internal construction engine and public-observation CPU.
const fs=require('node:fs'),path=require('node:path');
const root=process.env.TOURNAMENT_ENGINE_DIR;
const {createTeamSession}=require(path.join(root,'pvpoke_party_native.js'));
const {createPartyCpu}=require(path.join(root,'pvpoke_party_cpu.js'));
const {own,opp,groups,seed}=JSON.parse(fs.readFileSync(0,'utf8'));
const perm=([a,b,c])=>[[a,b,c],[a,c,b],[b,a,c],[b,c,a],[c,a,b],[c,b,a]];
const roster=(cards,ids,side)=>ids.map((i,k)=>({...cards[i],combatant_id:side+k,roster_clause_id:side+i}));
const choices=Array.from({length:6},(_,i)=>i).flatMap(a=>[0,1,2,3,4,5].filter(x=>x!==a).flatMap(b=>[0,1,2,3,4,5].filter(x=>x!==a&&x!==b).map(c=>[a,b,c])));
function battle(order,enemy){
 const h={schema:'rl-private-3v3-handoff-v1',ruleset_id:'cp1500-lv50-v1',own_team:roster(own,order,'self'),opponent_team:roster(opp,enemy,'opp')};
 const s=createTeamSession(h,{gamemasterPath:path.join(root,'gamemaster.json'),seed,shields:[2,2]});
 const cpus=[createPartyCpu(),createPartyCpu()];
 let r=s.response(), n=0;
 while(!r.terminated&&!r.truncated&&n++<1600)r=s.step([0,1].map(i=>cpus[i](s.observe(i))));
 return ({self_ko_win:'W',opponent_ko_win:'L',simultaneous_ko:'D'})[r.info.outcome]??'?';
}
const out=groups.map(group=>{
 const enemy=perm(group);
 return {group,orders:enemy,results:choices.map(order=>({order,outcomes:enemy.map(o=>battle(order,o)).join('')}))};
});
process.stdout.write(JSON.stringify(out));
