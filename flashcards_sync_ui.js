/* Private study sync. Same persistent contract in Web and the bundled reader. */
(function (root) {
 'use strict';
 const S=root.FlashcardsSync,K='studySyncV1',RAND=()=>crypto.randomUUID();
 function setup(o){
  const el=id=>document.getElementById(id), native=root.FlashcardAndroid;
  const callbacks=new Map(); let serial=0, running=false, nativeLink=null;
  const scopeOK=x=>typeof x==='string'&&/^[a-f0-9]{64}$/.test(x);
  root.__readerFlashcardProgressResult=(id,json)=>{
   const p=callbacks.get(id);if(!p)return;callbacks.delete(id);clearTimeout(p.timer);
   try{const r=JSON.parse(json);if(!r?.ok){const e=Error(r?.status===401?'再接続してください。':'Androidとの接続に失敗しました。');e.status=r?.status;throw e;}p.ok(r.value);}
   catch(e){p.fail(e);}
  };
  function device(method,...args){
   return new Promise((ok,fail)=>{
    if(typeof native?.[method]!=='function')return fail(Error('このAPKは学習同期に未対応です。'));
    const id=++serial;
    const timer=setTimeout(()=>{callbacks.delete(id);fail(Error('応答を確認できません。端末に学習データは残っています。'));},17000);
    callbacks.set(id,{ok,fail,timer});
    try{native[method](id,...args);}catch(e){clearTimeout(timer);callbacks.delete(id);fail(Error('同期を開始できません。'));}
   });
  }
  async function request(b){
   if(native){if(b.op==='sync')return device('syncProgress',JSON.stringify(b));throw Error('この操作はWebで行います。');}
   const r=await fetch('/app-api/flashcards-progress-web',{method:'POST',credentials:'same-origin',
      headers:{'Content-Type':'application/json'},body:JSON.stringify(b),signal:AbortSignal.timeout(15000),cache:'no-store'});
   if(r.status===401)throw Error('厳選アプリに接続し直してください。学習データは残っています。');
   if(r.status===409)throw Error('同期の版・接続状態を確認してください。学習データは残っています。');
   if(!r.ok){const e=Error('学習データを同期できません。端末に記録は残っています。');e.status=r.status;throw e;}
   return r.json();
  }
  function info(t){if(el('progressSyncStatus'))el('progressSyncStatus').textContent=t;}
  function change(stores,fn){
   return new Promise((ok,fail)=>{
    const tx=o.db.transaction(stores,'readwrite');
    let outcome, error;
    tx.oncomplete=()=>ok(outcome);
    tx.onabort=()=>fail(error||tx.error||Error('学習データを保存できません。'));
    const kv=tx.objectStore('kv'), q=kv.get(K);
    q.onsuccess=()=>{try{outcome=fn(tx,kv,q.result);}catch(e){error=e;tx.abort();}};
   });
  }
  function queue(tx,items){
   if(!items.length)return;
   const kv=tx.objectStore('kv'), q=kv.get(K);
   q.onsuccess=()=>{
    try{
     const c=q.result;if(!c)return;
     c.state=S.enqueueMany(c.state,items,RAND);
     kv.put(c,K);
    }catch{tx.abort();}
   };
  }
  function guardWrite(tx,checks,apply){
   if(!checks.length){apply();return;}
   let left=checks.length;
   for(const [s,k,expected,compare] of checks){
    const req=tx.objectStore(s).get(k);
    req.onsuccess=()=>{
     try{
      const got=req.result??null;
      if(compare?!compare(got,expected??null):JSON.stringify(got)!==JSON.stringify(expected??null)){
       tx.abort();return;
      }
      if(--left===0)apply();
     }catch{try{tx.abort();}catch{}}
    };
   }
  }
  function writeRows(tx,kv,writes,storedDecks){
   const reviews=tx.objectStore('reviews'), decks=new Map(storedDecks.map(d=>[d.id,d]));
   let updated=false;
   for(const row of writes){
    if(row.kind==='review'){
     if(row.delete)reviews.delete(row.id);else reviews.put(row.value,row.id);
    }else{
     if(row.delete)decks.delete(row.id);else decks.set(row.id,row.value);
     updated=true;
    }
   }
   if(updated)kv.put([...decks.values()],'decks');
  }
  function withDecks(tx,kv,writes){
   if(!writes.length)return;
   const undo=kv.get('undo');undo.onsuccess=()=>{if(writes.some(row=>row.kind==='review'&&row.id===undo.result?.id))kv.put(null,'undo');};
   const req=kv.get('decks');req.onsuccess=()=>{try{writeRows(tx,kv,writes,req.result||[]);}catch{tx.abort();}};
  }
  async function refresh(){
   const c=await o.read('kv',K), on=c?.active===true;
   if(native&&nativeLink===null){try{nativeLink=await device('progressConnection');}catch{nativeLink={connected:false};}}
   const linkOK=!native||(nativeLink?.connected===true&&scopeOK(nativeLink.scope)&&nativeLink.scope===c?.scope);
   el('progressEnable').hidden=on||!!native;
   el('progressPairWeb').hidden=!!native;
   el('progressPairReader').hidden=!native||linkOK;
   el('progressDevices').hidden=!!native;
   el('progressSyncNow').hidden=!on||!linkOK;
   el('progressPause').hidden=!on;
   if(on&&!linkOK){info('学習記録は端末に保存しています。同じアカウントに再接続してください。');}
   else if(!on){info('端末に保存中。Webとアプリを接続すると、学習履歴と自作デッキが同期されます。');}
   else{
    const date=c.last?new Date(c.last).toLocaleString('ja-JP'):'まだ同期していません';
    info('最終同期：'+date+' ｜ 未送信 '+Object.keys(c.state.pending).length+'件'+(Object.keys(c.state.blocked||{}).length?' ｜ 端末に保留 '+Object.keys(c.state.blocked).length+'件':''));
   }
   const list=el('progressConflictList');list.replaceChildren();
   for(const entry of Object.values(c?.state?.blocked||{})){
    const notice=document.createElement('p');
    notice.textContent='端末に保存したまま保留：'+o.label(entry.local)+(entry.reason==='size'?'（容量上限）':'（形式を確認）');
    list.append(notice);
   }
   const summary=x=>{
    if(x?.delete)return '記録なし';
    const v=x?.value;
    if(!v)return '読み込み待ち';
    if(v.source==='custom')return v.name+'（登録 '+((v.rows?.length||0)+(v.extra?.length||0))+'行）';
    const grade=typeof v.lastCorrect==='boolean'?(v.lastCorrect?'直近は正解':'直近は見直し'):'直近の結果は不明';
    return grade+'、回答 '+v.seen+'回、次の復習 '+(v.due?new Date(v.due).toLocaleString('ja-JP'):'未設定');
   };
   for(const [k,conflict] of Object.entries(c?.state?.conflicts||{})){
    const remote=c.state.known[k];
    const row=document.createElement('div'),title=document.createElement('p');
    title.textContent='確認が必要：'+o.label(conflict.local);
    const detail=document.createElement('p');detail.textContent='この端末：'+summary(conflict.local)+' ／ 共有側：'+summary(remote);
    row.append(title,detail);
    if(remote&&remote.rev>=conflict.reported_rev){
     for(const [choice,label] of [['local','この端末の記録を使う'],['remote','共有側の記録を使う']]){
      const b=document.createElement('button');b.type='button';b.textContent=label;
      b.onclick=async()=>{
       if(running||!o.canApply()||(o.beginApply&&o.beginApply()!==true))return;
       let changed=false;
       try{
        await change(['kv','reviews'],(tx,kv,z)=>{
         if(!z?.active)throw Error('sync paused');
         const value=S.resolve(z.state,k,choice,remote.rev,RAND());
         kv.put({...z,state:value.state},K);withDecks(tx,kv,value.writes);
        });
        changed=true;await o.onApply();
       }catch{info('記録が更新されました。同期してから確認してください。');}
       finally{o.endApply?.();}
       if(changed){await refresh();await run(true);}
      };row.append(b);
     }
    }
    list.append(row);
   }
   return c;
  }
  async function enable(scope){
   if(!native)scope=(await request({op:'list'})).scope;
   if(!scopeOK(scope))throw Error('接続先を確認できません。学習データは残っています。');
   // Read the existing two stores in the same transaction as initial outbox;
   // no destructive migration and actor identification remains server-side.
   await change(['kv','reviews'],(tx,kv,c)=>{
    if(c){if(c.scope!==scope)throw Error('前回と異なる接続先です。学習データは送信していません。');kv.put({...c,active:true},K);return;}
    const reviews=tx.objectStore('reviews').getAll(),decks=kv.get('decks');
    const seed=()=>{
     if(reviews.readyState!=='done'||decks.readyState!=='done')return;
     try{
      let state=S.fresh();
      // A fresh seed can be large; mutate this brand-new state linearly.
      for(const r of (reviews.result||[]))state.pending['review:'+r.id]={wire:{kind:'review',id:r.id,base_rev:0,op_id:RAND(),value:r},sent:false};
      for(const d of (decks.result||[]))if(d.source==='custom')state.pending['deck:'+d.id]={wire:{kind:'deck',id:d.id,base_rev:0,op_id:RAND(),value:d},sent:false};
      kv.put({active:true,scope,state,last:null},K);
     }catch{tx.abort();}
    };
    reviews.onsuccess=decks.onsuccess=seed;
   });
   await refresh();await run(true);
  }
  async function run(explicit=false){
   if(running||!o.canApply())return;
   running=true;
   try{
    for(let pass=0;pass<(explicit?8:2);pass++){
     if(!o.canApply())break;
     if(native&&(!nativeLink?.connected||!scopeOK(nativeLink.scope)))break;
     const packet=await change(['kv'],(_tx,kv,c)=>{
      if(!c?.active)return null;
      if(!scopeOK(c.scope)||(native&&c.scope!==nativeLink.scope))throw Error('接続先が異なるため同期は停止しました。');
      const p=S.prepare(c.state,c.single?1:24);kv.put({...c,state:p.state},K);
      return {request:p.request,scope:c.scope};
     });
     if(!packet)break;
     const batch=packet.request;
     let result;
     try{result=await request({op:'sync',scope:packet.scope,...batch});}
     catch(e){
      // Server validation is atomic. Only a single rejected operation can be
      // quarantined, never an entire rejected batch or a rate/network error.
      if((e.status!==400&&e.status!==413)||!batch.changes.length||!o.canApply())throw e;
      await change(['kv'],(_tx,kv,c)=>{
       if(!c?.active||c.scope!==packet.scope)return;
       if(batch.changes.length===1)c.state=S.quarantine(c.state,batch.changes[0],e.status===413?'size':'shape');
       c.single=true;kv.put(c,K);
      });
      continue;
     }
     if(!o.canApply()||(o.beginApply&&o.beginApply()!==true))break; // Retry idempotently after study.
     let more;
     try{more=await change(['kv','reviews'],(tx,kv,c)=>{
      if(!c?.active||c.scope!==packet.scope)return false;
      const x=S.consume(c.state,result,batch);
      kv.put({...c,last:Date.now(),single:c.single&&Object.keys(x.state.pending).length>0,state:x.state},K);
      withDecks(tx,kv,x.writes);
      return result.more||Object.keys(x.state.pending).length>0;
     });
     await o.onApply();
     }finally{o.endApply?.();}
     if(!more)break;
    }
    await refresh();
   }catch(e){if(native){nativeLink=null;await refresh().catch(()=>{});}info(e.message||'同期に失敗しました。学習データは残っています。');}
   finally{running=false;}
  }
  function guard(fn){return async()=>{try{await fn();}catch(e){info(e.message||'接続できませんでした。学習データは残っています。');}};}
  el('progressEnable').onclick=guard(enable);
  el('progressSyncNow').onclick=()=>void run(true);
  el('progressPause').onclick=guard(async()=>{
   if(native){await device('disconnectProgress');nativeLink={connected:false};}
   await change(['kv'],(_tx,kv,c)=>{if(c)kv.put({...c,active:false},K);});await refresh();
  });
  el('progressPairWeb').onclick=guard(async()=>{
   const p=await request({op:'pair'});const box=el('progressPairOutput');
   if(!/^fc1p\.[A-Za-z0-9_-]{43}$/.test(p?.pairing_code))throw Error('接続コードを取得できません。');
   box.hidden=false;box.value=p.pairing_code;box.focus();box.select();
   info('5分以内に、このコードを読み取りアプリの技カードへ貼り付けてください。');
  });
  el('progressPairGo').onclick=guard(async()=>{
   const i=el('progressPairInput'), code=i.value.trim(); i.value='';
   nativeLink=await device('pairProgress',code);
   const old=await o.read('kv',K);
   if(old&&old.scope!==nativeLink.scope){await device('disconnectProgress');nativeLink={connected:false};await refresh();throw Error('前回と異なる接続先です。学習データは送信していません。');}
   await enable(nativeLink.scope);
  });
  el('progressDevices').onclick=guard(async()=>{
   const p=await request({op:'list'});const list=el('progressLinkedList');list.replaceChildren();
   for(const l of p.connections||[]){
    const b=document.createElement('button');b.type='button';
    b.textContent='Android接続を解除（期限：'+new Date(l.expires_at*1000).toLocaleDateString('ja-JP')+'）';
    b.onclick=guard(async()=>{if(confirm('この接続だけを解除します。学習データは消しません。')){await request({op:'revoke',id:l.id});el('progressDevices').click();}});
    list.append(b);
   }
   if(!list.children.length)list.textContent='接続済みのAndroidはありません。';
  });
  window.addEventListener('online',()=>void run(true));
  return {queue,guard:guardWrite,refresh,run};
 }
 root.setupFlashcardsProgress=setup;
})(globalThis);
