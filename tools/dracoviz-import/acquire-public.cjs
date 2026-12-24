'use strict';
// Isolated experimental worker: normal static page resources only; no live route.
const https=require('node:https');
const {captureDracovizVisible}=require('./observed');
const SOURCE=captureDracovizVisible.toString();
const ORIGIN='https://www.dracoviz.gg';
const MAX_OUTPUT=6_000_000,MAX_TOTAL=24*1024*1024,MAX_DOC=8*1024*1024,MAX_ASSET=3*1024*1024,MAX_REQUESTS=512,DEADLINE_MS=20_000;
function publicURL(value){
  const m=typeof value==='string'&&/^https:\/\/www\.dracoviz\.gg\/en\/tournament\/([0-9a-f]{12})$/.exec(value);
  if(!m||m[0]!==value)throw new Error('URL_INVALID');
  return value;
}
function allowedAsset(value,type){
  try{
    const u=new URL(value);
    if(u.origin!==ORIGIN||u.username||u.password||u.hash||u.pathname.includes('%'))return false;
    if(!/^\/(?:_next\/static\/|assets\/|static\/|images\/|img\/|fonts\/|icons\/|pokemon\/)/.test(u.pathname))return false;
    const ext={script:/\.(?:js|mjs)$/i,stylesheet:/\.css$/i,image:/\.(?:png|svg|webp|jpg|jpeg|gif|ico|avif)$/i,font:/\.(?:woff2?|ttf|otf)$/i}[type];
    return Boolean(ext&&ext.test(u.pathname)&&!u.search);
  }catch{return false;}
}
function mimeOK(type,mime){
  const m=String(mime||'').split(';')[0].trim().toLowerCase();
  if(type==='document')return m==='text/html';
  if(type==='script')return ['text/javascript','application/javascript','application/ecmascript','text/ecmascript'].includes(m);
  if(type==='stylesheet')return m==='text/css';
  if(type==='image')return m.startsWith('image/');
  return type==='font'&&(m.startsWith('font/')||['application/font-woff','application/octet-stream'].includes(m));
}
async function readPublicResource(url,type,{signal,consume}){
  if(type==='document')publicURL(url);else if(!allowedAsset(url,type))throw new Error('RESOURCE_REJECTED');
  const limit=type==='document'?MAX_DOC:MAX_ASSET;
  return new Promise((resolve,reject)=>{
    const req=https.get(url,{signal,headers:{'Accept-Encoding':'identity','User-Agent':'PokemonIV public-page observation','Accept':type==='document'?'text/html':'*/*'}},res=>{
      let failed=false;const chunks=[];
      const fail=()=>{failed=true;chunks.length=0;res.destroy();reject(new Error('RESOURCE_REJECTED'));};
      const encoding=res.headers['content-encoding'];
      if(res.statusCode!==200||!mimeOK(type,res.headers['content-type'])||(encoding&&encoding!=='identity'))return fail();
      const n=res.headers['content-length'];
      if(n!==undefined&&(!/^\d+$/.test(n)||Number(n)>limit))return fail();
      let bytes=0;
      res.on('data',chunk=>{
        if(failed)return;
        bytes+=chunk.length;
        if(bytes>limit||!consume(chunk.length))return fail();
        chunks.push(chunk);
      });
      res.on('error',reject);
      res.on('aborted',()=>reject(new Error('RESOURCE_TRUNCATED')));
      res.on('end',()=>{
        if(failed||!res.complete||(n!==undefined&&Number(n)!==bytes))return reject(new Error('RESOURCE_TRUNCATED'));
        const headers={'content-type':res.headers['content-type']};
        if(res.headers['content-security-policy'])headers['content-security-policy']=res.headers['content-security-policy'];
        resolve({status:200,headers,body:Buffer.concat(chunks)});
      });
    });
    req.setTimeout(5000,()=>req.destroy(new Error('RESOURCE_TIMEOUT')));
    req.on('error',reject);
  });
}
async function acquirePublic(input,{launch=null,readResource=readPublicResource,deadlineMs=DEADLINE_MS}={}){
  const url=publicURL(input);
  let browser,context,page,finished=false,docSeen=false,docError=false,requests=0,total=0;
  const ctl=new AbortController();const timer=setTimeout(()=>{ctl.abort();void context?.close().catch(()=>{});},deadlineMs);
  const consume=n=>{total+=n;return total<=MAX_TOTAL&&!ctl.signal.aborted};
  try{
    const start=launch||(()=>require('playwright').chromium.launch({headless:true,chromiumSandbox:true,timeout:8000,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{})}));
    browser=await start();if(ctl.signal.aborted)throw new Error('TIMEOUT');
    context=await browser.newContext({serviceWorkers:'block',acceptDownloads:false,ignoreHTTPSErrors:false,javaScriptEnabled:true});
    page=await context.newPage();page.setDefaultTimeout(deadlineMs);page.setDefaultNavigationTimeout(deadlineMs);
    if(typeof context.routeWebSocket!=='function')throw new Error('BROWSER_POLICY_UNAVAILABLE');
    await context.routeWebSocket('**/*',ws=>ws.close());
    context.on('page',p=>{if(p!==page)void p.close().catch(()=>{});});
    await context.route('**/*',async route=>{
      const req=route.request(),type=req.resourceType(),target=req.url(),isDoc=type==='document';
      const abort=()=>route.abort('blockedbyclient').catch(()=>{});
      if(finished||ctl.signal.aborted||req.method()!=='GET')return abort();
      try{if(req.frame()!==page.mainFrame())return abort();}catch{return abort();}
      if(isDoc){if(docSeen||target!==url||!req.isNavigationRequest()){docError=true;return abort();}docSeen=true;}
      else if(!allowedAsset(target,type))return abort();
      if(++requests>MAX_REQUESTS){if(isDoc)docError=true;return abort();}
      try{
        const response=await readResource(target,type,{signal:ctl.signal,consume});
        if(response.status!==200||!Buffer.isBuffer(response.body)||response.body.length>(isDoc?MAX_DOC:MAX_ASSET)||!mimeOK(type,response.headers?.['content-type'])||ctl.signal.aborted)throw new Error('RESOURCE_REJECTED');
        const headers={'content-type':response.headers['content-type']};
        if(response.headers['content-security-policy'])headers['content-security-policy']=response.headers['content-security-policy'];
        await route.fulfill({status:200,headers,body:response.body});
      }catch{if(isDoc)docError=true;await abort();}
    });
    const nav=await page.goto(url,{waitUntil:'domcontentloaded'});
    if(!nav||nav.status()!==200||!docSeen||docError||page.url()!==url)throw new Error('DOCUMENT_REJECTED');
    await page.waitForFunction(()=>{
      const h=[...document.querySelectorAll('p')].map(e=>e.innerText.trim()).filter(t=>/^\d+ Players?$/.test(t));
      const visible=e=>e.getClientRects().length>0&&getComputedStyle(e).visibility==='visible'&&!e.closest('[hidden],[aria-hidden=true]');
      const heads=[...document.querySelectorAll('h4')].filter(visible),slots=[...document.querySelectorAll('h5')].filter(visible);
      return h.length===1&&heads.length===Number(h[0].split(' ')[0])&&(heads.length===0||slots.length>0)&&![...document.querySelectorAll('[aria-busy=true]')].some(visible);
    },null,{timeout:Math.min(deadlineMs,8000)});
    // The only code evaluated is the fixed repository extractor; no user code.
    const read=()=>page.evaluate('(()=>{if(document.querySelectorAll("*").length>150000)throw Error("DOM_LIMIT"); const result=('+SOURCE+')(document,location.href);const json=JSON.stringify(result);if(new TextEncoder().encode(json).length>'+MAX_OUTPUT+')throw Error("OUTPUT_LIMIT");return json;})()');
    const first=await read();
    await new Promise(resolve=>setTimeout(resolve,250));
    const raw=await read();
    if(first!==raw)throw new Error('OBSERVATION_CHANGED');
    if(ctl.signal.aborted||docError||page.url()!==url||total>MAX_TOTAL||requests>MAX_REQUESTS||typeof raw!=='string'||Buffer.byteLength(raw)>MAX_OUTPUT)throw new Error('ACQUISITION_REJECTED');
    const result=JSON.parse(raw);
    if(result.provider!=='dracoviz'||result.nativeTournamentId!==url.slice(-12))throw Error('IDENTITY_MISMATCH');
    return result;
  }finally{
    finished=true;clearTimeout(timer);ctl.abort();
    if(context)await context.close().catch(()=>{});
    if(browser)await browser.close().catch(()=>{});
  }
}
module.exports={acquirePublic,publicURL,allowedAsset,readPublicResource};
if(require.main===module){(async()=>{
  try{
    if(process.argv.length!==3)throw new Error('URL_INVALID');
    const snapshot=await acquirePublic(process.argv[2]);
    // Private IPC only, caller must capture bounded stdout, never log it.
    process.stdout.write(JSON.stringify(snapshot));
  }catch(e){process.stderr.write(e.message==='URL_INVALID'?'URL_INVALID\n':'ACQUISITION_UNAVAILABLE\n');process.exitCode=2;}
})();}
