/* Isolated protocol adapter. The host must supply an independently verified
 * owner transport closure. No credential discovery, network default, or mount. */
const DV_PATH='/app-api/dracoviz-preview';
const DV_MAX_RESPONSE=8*1024*1024;
function createDracovizActions(ownerTransport, {isCurrent=()=>true, close, openPgtm}={}) {
  if(typeof ownerTransport!=='function')return {};
  let generation=0, active=new Set();
  const current=()=>isCurrent()===true;
  function abortAll(){generation++;for(const controller of active)controller.abort();active.clear();}
  function abortable(promise,signal){
    return new Promise((resolve,reject)=>{
      const aborted=()=>{signal.removeEventListener('abort',aborted);reject(Error('request expired'));};
      if(signal.aborted){reject(Error('request expired'));return;}
      signal.addEventListener('abort',aborted,{once:true});
      Promise.resolve(promise).then(v=>{signal.removeEventListener('abort',aborted);resolve(v);},e=>{signal.removeEventListener('abort',aborted);reject(e);});
    });
  }
  async function call(payload){
    if(!current())throw Error('owner unavailable');
    const at=generation, ctl=new AbortController();active.add(ctl);
    const timer=setTimeout(()=>ctl.abort(),30000);
    try{
      const resp=await abortable(ownerTransport(DV_PATH,payload,ctl.signal),ctl.signal);
      if(!current()||at!==generation||ctl.signal.aborted)throw Error('stale response');
      if(!resp||resp.redirected||!resp.ok||!resp.body)throw Error('request failed');
      const type=resp.headers.get('content-type')||'', len=resp.headers.get('content-length'), encoding=resp.headers.get('content-encoding');
      if(type.split(';')[0].trim().toLowerCase()!=='application/json'||len!==null&&(!/^\d+$/.test(len)||Number(len)>DV_MAX_RESPONSE))throw Error('invalid response');
      const reader=resp.body.getReader();let size=0;const chunks=[];
      try{
        const abort=()=>{void reader.cancel().catch(()=>{});};ctl.signal.addEventListener('abort',abort,{once:true});
        try{while(true){const part=await abortable(reader.read(),ctl.signal);if(ctl.signal.aborted)throw Error('request expired');if(part.done)break;size+=part.value.byteLength;if(size>DV_MAX_RESPONSE){void reader.cancel().catch(()=>{});throw Error('response too large');}chunks.push(part.value);}}
        finally{ctl.signal.removeEventListener('abort',abort);}
      }finally{reader.releaseLock();}
      if(size===0||len!==null&&(!encoding||encoding==='identity')&&size!==Number(len)||!current()||at!==generation||ctl.signal.aborted)throw Error('invalid response');
      const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.byteLength;}
      const value=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));
      if(!value||typeof value!=='object'||Array.isArray(value))throw Error('invalid response');
      return value;
    }finally{clearTimeout(timer);active.delete(ctl);}
  }
  const id=n=>Number.isSafeInteger(n)&&n>0;
  const ref=s=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
  const index=n=>Number.isSafeInteger(n)&&n>=0&&n<2048;
  const validate=(ok)=>{if(!ok)throw Error('invalid request');};
  const actions={
    isCurrent:current,
    listSaved:async x=>{validate(x&&Object.keys(x).every(k=>['page_size','before_snapshot_id'].includes(k))&&Number.isInteger(x.page_size)&&x.page_size>=1&&x.page_size<=8&&(!('before_snapshot_id'in x)||id(x.before_snapshot_id)));return call({operation:'list-dracoviz-saved',...x});},
    readSaved:async snapshot_id=>{validate(id(snapshot_id));return call({operation:'read-dracoviz-saved',snapshot_id});},
    previewPublic:async url=>{validate(typeof url==='string'&&/^https:\/\/www\.dracoviz\.gg\/en\/tournament\/[0-9a-f]{12}$/.test(url));return call({operation:'stage-dracoviz-public',url});},
    saveEvent:async x=>{validate(x&&Object.keys(x).length===2&&ref(x.candidate_ref)&&(x.own_participant_index===null||index(x.own_participant_index)));return call({operation:'save-dracoviz-candidate',candidate_ref:x.candidate_ref,own_participant_index:x.own_participant_index});},
    previewRoster:async x=>{validate(x&&Object.keys(x).length===5&&x.operation==='preview-dracoviz-reviewed-roster'&&id(x.snapshot_id)&&index(x.participant_index)&&ref(x.participant_token)&&ref(x.reviewed_roster_token));return call({operation:x.operation,snapshot_id:x.snapshot_id,participant_index:x.participant_index,participant_token:x.participant_token,reviewed_roster_token:x.reviewed_roster_token});},
    abortAll
  };
  if(typeof close==='function')actions.close=()=>{abortAll();close();};
  if(typeof openPgtm==='function')actions.openPgtm=()=>{abortAll();openPgtm();};
  // No useRoster by default: an actual narrow reviewed analysis transition is separate.
  // The downstream callback is not wired in this prototype.
  return actions;
}
if(typeof module!=='undefined')module.exports={createDracovizActions,DV_PATH,DV_MAX_RESPONSE};
