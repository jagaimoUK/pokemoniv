const fs=require('node:fs'), A=require('node:assert/strict'), vm=require('node:vm');
const ui=fs.readFileSync('pvpoke_app_ui.py','utf8');
const code=ui.slice(ui.indexOf('const batchNotifyPref'),ui.indexOf('async function restoreServerBatch'));
const first='web-abcdefgh-xyzqrstuvw', second='web-abcdefgh-zyxqrstuvw', bid='d'.repeat(32);
const d=new Map(); let seed=0, shown=0, tail=Promise.resolve();
let showStarted, finishShow;
const entered=new Promise(r=>{showStarted=r});
const display=new Promise(r=>{finishShow=r});
const N={permission:'granted',requestPermission:async()=>N.permission};
const sw={active:true,showNotification:async()=>{shown++;showStarted();await display;}};
function tab(){
  const dom=new Map();
  const c={isSecureContext:true, Notification:N, document:{}, window:{}, setTimeout,clearTimeout,
    navigator:{locks:{request:(key,callback)=>{const result=tail.then(callback);tail=result.catch(()=>{});return result;}},
      serviceWorker:{register:async()=>sw,getRegistration:async()=>sw}},
    el:k=>dom.get(k)||dom.set(k,{}).get(k),
    localStorage:{getItem:k=>d.get(k),setItem:(k,v)=>d.set(k,v),removeItem:k=>d.delete(k)},
    calculationRequestId:()=>first+(++seed)};
  vm.createContext(c);vm.runInContext(code,c);return c;
}
(async()=>{
  const a=tab(),b=tab();
  await a.enableBatchNotifications();
  await a.armBatchNotification(first);
  const pending=a.maybeNotifyBatchDone(first,bid);
  await entered;
  // A second manual calculation must arm and start even if the OS display is
  // still pending. A bounded test timer detects a held notification lock.
  let timer;
  try{
    const result=await Promise.race([
      b.armBatchNotification(second).then(()=>true),
      new Promise(resolve=>{timer=setTimeout(()=>resolve(false),250);})
    ]);
    A.equal(result,true,'unrelated manual calculation must not wait for notification display');
    A.ok(JSON.parse(d.get('iv-selection-notify-intents-v3')).some(x=>x.requestId===second));
    await b.maybeNotifyBatchDone(first,bid);A.equal(shown,1,'claim prevents duplicate display while pending');
  }finally{clearTimeout(timer);finishShow();await pending;}
  // A rejected display permits a later explicit completion retry (no auto-retry).
  sw.showNotification=async()=>{shown++;throw Error('synthetic display failure');};
  await a.maybeNotifyBatchDone(second,bid);A.equal(shown,2);
  const pendingIntent=JSON.parse(d.get('iv-selection-notify-intents-v3')).find(x=>x.requestId===second);
  A.ok(pendingIntent&&!pendingIntent.claim,'failure releases only its own claim');
  sw.showNotification=async()=>{shown++;};
  await b.maybeNotifyBatchDone(second,bid);await a.maybeNotifyBatchDone(second,bid);A.equal(shown,3);
  A.ok(!d.has('iv-selection-notify-intents-v3'));
  // Old rejected completion never touches a new generation's same request.
  await a.armBatchNotification(first);
  let rejectOld, oldStarted;
  const oldEntered=new Promise(r=>{oldStarted=r;});
  sw.showNotification=async()=>{shown++;oldStarted();return new Promise((_,reject)=>{rejectOld=reject;});};
  const old=a.maybeNotifyBatchDone(first,bid);await oldEntered;
  b.disableBatchNotifications();await b.enableBatchNotifications();await b.armBatchNotification(first);
  const newIntentBefore=JSON.parse(d.get('iv-selection-notify-intents-v3'))[0];
  rejectOld(Error('old synthetic failure'));await old;
  A.deepEqual(JSON.parse(d.get('iv-selection-notify-intents-v3'))[0],newIntentBefore);
  sw.showNotification=async()=>{shown++;};
  await b.maybeNotifyBatchDone(first,bid);A.equal(shown,5);
  A.ok(!d.has('iv-selection-notify-intents-v3'));
  console.log('PASS: pending display does not block next calculation; unique claim; explicit retry; old generation isolated');
})().catch(e=>{console.error(e);process.exitCode=1;});
