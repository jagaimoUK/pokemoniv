/* Transport-independent, persisted flashcard outbox. No device-clock ordering. */
(function(root,factory){
 const api=factory(); if(typeof module==='object'&&module.exports)module.exports=api;else root.FlashcardsSync=api;
})(globalThis,()=>{
 'use strict';
 const copy=x=>structuredClone(x), rev=x=>Number.isSafeInteger(x)&&x>=0;
 const bytesOf=x=>new TextEncoder().encode(JSON.stringify(x)).byteLength;
 const atom='[A-Za-z0-9_-]{1,100}', cardID=new RegExp('^'+atom+'\\|'+atom+'\\|(?:'+atom+'|sequence:'+atom+'(?:>'+atom+'){3})$'), deckID=/^custom:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
 const data=x=>x.delete===true?{delete:true}:{value:copy(x.value)};
 function key(x){
  if(!['review','deck'].includes(x?.kind)||typeof x.id!=='string'||!x.id||x.id.length>768||/[\x00-\x1f]/.test(x.id))throw Error('invalid entity');
  return x.kind+':'+x.id;
 }
 function wire(x,base_rev,op_id){return {kind:x.kind,id:x.id,base_rev,op_id,...data(x)};}
 function fresh(){return {cursor:0,known:{},pending:{},conflicts:{},blocked:{}};}
 function put(next,item,opId){
  const k=key(item),local={kind:item.kind,id:item.id,...data(item)},p=next.pending[k];
  if(next.blocked?.[k])delete next.blocked[k];
  if(next.conflicts[k])next.conflicts[k].local=local;
  else if(p){
   if(!p.sent){
    if(local.delete&&!p.wire.base_rev)delete next.pending[k];
    else next.pending[k]={wire:wire(local,p.wire.base_rev,opId),sent:false};
   }else next.pending[k]={...p,next:{local,opId}};
  }else if(!local.delete||next.known[k]?.rev)next.pending[k]={wire:wire(local,next.known[k]?.rev||0,opId),sent:false};
  return next;
 }
 function enqueue(state,item,opId){return put(copy(state),item,opId);}
 function enqueueMany(state,items,nextId){
  const next=copy(state);for(const item of items)put(next,item,nextId());return next;
 }
 function block(next,item,reason){
  const k=key(item),p=next.pending[k];
  if(!p||p.wire.op_id!==item.op_id)return next;
  (next.blocked ||= {})[k]={local:p.next?.local||{kind:item.kind,id:item.id,...data(item)},reason};
  delete next.pending[k];
  return next;
 }
 function quarantine(state,item,reason){return block(copy(state),item,reason);}
 function prepare(state,limit=24){
  let next=copy(state),changes=[],bytes=160;
  const candidates=Object.keys(next.pending);
  for(const k of candidates){
   const p=next.pending[k],w=p.wire;
   const badId=!(w.kind==='deck'?deckID:cardID).test(w.id);
   const tooLarge=!w.delete&&bytesOf(w.value)>512*1024;
   if(badId||tooLarge){
    // A sent receipt must still be retried unchanged; the server adjudicates.
    if(!p.sent){block(next,w,tooLarge?'size':'shape');continue;}
   }
   const n=bytesOf(w)+1;
   if(changes.length>=limit||bytes+n>2000000)break;
   changes.push(copy(w));bytes+=n;p.sent=true;
  }
  return {state:next,request:{since:state.cursor,changes}};
 }
 function consume(state,result,request){
  if(result.cursor<state.cursor)return {state,writes:[]};
  if(!rev(result.cursor)||!rev(result.revision)||result.cursor>result.revision||typeof result.more!=='boolean'||
     ![result.changes,result.accepted,result.conflicts].every(Array.isArray))throw Error('invalid response');
  const next=copy(state),current=new Map(),sent=new Set(request.changes.map(x=>x.op_id)),writes=new Map();
  for(const [k,p] of Object.entries(next.pending))current.set(p.wire.op_id,k);
  let previous=request.since;
  for(const row of result.changes){
   const k=key(row);
   if(!rev(row.rev)||row.rev<=previous||row.rev>result.cursor||((row.delete===true)===Object.hasOwn(row,'value')))throw Error('invalid delta');
   previous=row.rev;
   if((next.known[k]?.rev||0)>=row.rev)continue;
   next.known[k]={rev:row.rev,...data(row)};
   if(!next.pending[k]&&!next.conflicts[k]&&!next.blocked?.[k])writes.set(k,copy(row));
  }
  const seen=new Set();
  const validate=(r,n)=>{
   if(!sent.has(r.op_id)||seen.has(r.op_id)||!rev(n)||n>result.revision)throw Error('invalid receipt');
   seen.add(r.op_id);return current.get(r.op_id);
  };
  for(const a of result.accepted){
   const k=validate(a,a.rev);if(!k)continue;
   const p=next.pending[k], remote=next.known[k];
   if(!remote||remote.rev<a.rev)next.known[k]={rev:a.rev,...data(p.wire)};
   delete next.pending[k];
   if(p.next) next.pending[k]={wire:wire(p.next.local,a.rev,p.next.opId),sent:false};
   else if(remote?.rev>a.rev)writes.set(k,{kind:p.wire.kind,id:p.wire.id,...copy(remote)});
  }
  for(const c of result.conflicts){
   const k=validate(c,c.current_rev);if(!k)continue;
   const p=next.pending[k];
   if(k!==key(c))throw Error('invalid conflict');
   next.conflicts[k]={local:p.next?.local||{kind:c.kind,id:c.id,...data(p.wire)},reported_rev:c.current_rev};
   delete next.pending[k];
  }
  if(seen.size!==sent.size)throw Error('incomplete receipts');
  next.cursor=result.cursor;
  return {state:next,writes:[...writes.values()]};
 }
 function resolve(state,k,choice,knownRev,opId){
  const next=copy(state), c=next.conflicts[k], known=next.known[k];
  if(!c||!known||known.rev!==knownRev||known.rev<c.reported_rev)throw Error('refresh first');
  const {kind,id}=c.local;
  delete next.conflicts[k];
  if(choice==='remote')return {state:next,writes:[{kind,id,...copy(known)}]};
  if(choice!=='local')throw Error('unknown choice');
  next.pending[k]={wire:wire(c.local,knownRev,opId),sent:false};
  return {state:next,writes:[]};
 }
 return {fresh,enqueue,enqueueMany,prepare,consume,resolve,quarantine};
});
