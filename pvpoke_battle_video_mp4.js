// Restricted local MP4 reader for a single, unfragmented video track.
// Track edits, frame order or codecs we cannot verify use the FFmpeg route.
const videoAutoBytes=128*1024*1024;
const videoRangeBytes=2*1024*1024*1024;
const videoRangeUs=300000000;
const videoRangeDecodeMs=60000;
const videoFileMatchMs=180000;

function readVideoSamples(buffer, externalMedia=null) {
  const bytes=new Uint8Array(buffer), view=new DataView(buffer);
  const check=ok=>{if(!ok)throw Error('unsupported_mp4');};
  check(bytes.length>8&&bytes.length<=(externalMedia?8*1024*1024:videoAutoBytes));
  const u32=p=>view.getUint32(p);
  const u64=p=>u32(p)*4294967296+u32(p+4);
  const tag=p=>String.fromCharCode(...bytes.subarray(p,p+4));
  function boxes(start,end){
    const items=[];
    while(start<end){
      check(start+8<=end&&items.length<10000);
      let length=u32(start),head=8;
      if(length===1){check(start+16<=end);length=u64(start+8);head=16;}
      if(length===0)length=end-start;
      check(Number.isSafeInteger(length)&&length>=head&&start+length<=end);
      items.push({name:tag(start+4),pos:start+head,end:start+length});
      start+=length;
    }
    return items;
  }
  function one(list,name) {
    const rows=list.filter(b=>b.name===name);check(rows.length===1);return rows[0];
  }
  function inside(box,skip=0){
    check(box.pos+skip<=box.end);
    return boxes(box.pos+skip,box.end);
  }
  const root=boxes(0,bytes.length),meta=inside(one(root,'moov')),media=externalMedia??root.filter(b=>b.name==='mdat');
  check(media.length>0&&media.length<=8&&!root.some(b=>b.name==='moof'));
  const tracks=meta.filter(b=>b.name==='trak').map(t=>inside(t))
    .map(t=>[t,inside(one(t,'mdia'))]).filter(([,m])=>tag(one(m,'hdlr').pos+8)==='vide');
  check(tracks.length===1);
  const [track,stream]=tracks[0],mdhd=one(stream,'mdhd'),mvhd=one(meta,'mvhd'),tkhd=one(track,'tkhd');
  // We only accept a single full-duration presentation. An edit can hide
  // material after its end even when the first PTS is exactly zero.
  for(const box of [mdhd,mvhd,tkhd])check(bytes[box.pos]===0&&box.end>=box.pos+20);
  check(tkhd.end>=tkhd.pos+84&&u32(tkhd.pos+40)===65536&&u32(tkhd.pos+44)===0&&
    u32(tkhd.pos+52)===0&&u32(tkhd.pos+56)===65536);
  const denom=u32(mdhd.pos+12),movieScale=u32(mvhd.pos+12),trackTicks=u32(tkhd.pos+20);
  check(denom>0&&denom<=1e9&&movieScale>0&&trackTicks>0&&trackTicks<=u32(mvhd.pos+16));
  let edit=0;
  if(track.some(b=>b.name==='edts')){
    const el=one(inside(one(track,'edts')),'elst'),p=el.pos;
    check(bytes[p]===0&&el.end-p===20&&u32(p+4)===1&&u32(p+16)===65536);
    edit=view.getInt32(p+12);check(edit>=0&&u32(p+8)===trackTicks);
  }
  const table=inside(one(inside(one(stream,'minf')),'stbl'));
  check(table.filter(b=>b.name==='stco'||b.name==='co64').length===1);
  const desc=one(table,'stsd');
  check(u32(desc.pos+4)===1);
  const entry=one(inside(desc,8),'avc1'),config=one(inside(entry,78),'avcC');
  const width=view.getUint16(entry.pos+24),height=view.getUint16(entry.pos+26);
  check(width>=240&&height>=480&&width*height<=8294400);
  const description=bytes.slice(config.pos,config.end);
  check(description.length>=7&&description[0]===1);
  const codec='avc1.'+Array.from(description.slice(1,4),x=>x.toString(16).padStart(2,'0')).join('');
  function records(box,stride,read){
    check(box.end>=box.pos+8);
    const count=u32(box.pos+4);
    check(count>0&&count<=250000&&box.pos+8+count*stride===box.end);
    return Array.from({length:count},(_,i)=>read(box.pos+8+i*stride));
  }
  const sizes=one(table,'stsz');
  check(sizes.end>=sizes.pos+12);
  const fixed=u32(sizes.pos+4),n=u32(sizes.pos+8);
  check(n>0&&n<=250000&&sizes.pos+12+(fixed?0:4*n)===sizes.end);
  const offsets=table.some(b=>b.name==='co64')?
    records(one(table,'co64'),8,u64):records(one(table,'stco'),4,u32);
  const map=records(one(table,'stsc'),12,p=>[u32(p),u32(p+4),u32(p+8)]);
  check(map[0][0]===1&&map.every(([index,count,desc],i)=>desc===1&&index<=offsets.length&&
    count>0&&count<=n&&(!i||map[i-1][0]<index)));
  const sync=table.some(b=>b.name==='stss')?records(one(table,'stss'),4,u32):null;
  if(sync)check(sync.every((value,i)=>value>=1&&value<=n&&(!i||sync[i-1]<value)));
  const keys=sync&&new Set(sync);
  const samples=[];
  let previousEnd=0,chunk=0;
  for(const [j,start] of offsets.entries()){
    if(map[chunk+1]?.[0]===j+1)chunk++;
    let pos=start;
    check(Number.isSafeInteger(pos)&&pos>=previousEnd);
    for(let k=0;k<map[chunk][1];k++){
      const i=samples.length;
      check(i<n);
      const size=fixed||u32(sizes.pos+12+i*4);
      check(size>0&&size<=16*1024*1024&&media.some(m=>m.pos<=pos&&pos+size<=m.end));
      samples.push({pos,size,key:!keys||keys.has(i+1)});pos+=size;
    }
    previousEnd=pos;
  }
  check(samples.length===n&&samples[0].key);
  function timing(name,write){
    const box=one(table,name);
    const rows=records(box,8,p=>[u32(p),bytes[box.pos]===1?view.getInt32(p+4):u32(p+4)]);
    let i=0;
    for(const [count,value] of rows){
      check(count>0&&i+count<=n);
      for(let k=0;k<count;k++)write(samples[i++],value);
    }
    check(i===n);
  }
  let dts=0;
  timing('stts',(s,delta)=>{check(delta>0);s.pts=dts-edit;dts+=delta;});
  check(u32(mdhd.pos+16)===dts&&Math.abs(dts/denom*movieScale-trackTicks)<1);
  if(table.some(b=>b.name==='ctts'))timing('ctts',(s,delta)=>{s.pts+=delta;});
  const ordered=samples.slice().sort((a,b)=>a.pts-b.pts);
  // Match round(Fraction(...)) in the Python review validator, including ties.
  function us(ticks){
    check(Number.isSafeInteger(ticks)&&ticks>=0&&ticks<=denom*86400);
    const v=BigInt(ticks)*1000000n, d=BigInt(denom), q=v/d, r=v%d;
    return Number(q+(2n*r>d||(2n*r===d&&q%2n)?1n:0n));
  }
  const end=us(dts);
  check(ordered[0].pts===0);
  for(const [i,s] of ordered.entries()){
    s.index=i;s.time=us(s.pts);
    check(s.time<end&&(!i||s.time>ordered[i-1].time));
  }
  return {codec,width,height,description,samples,ordered,denom,end};
}

// Read headers without materializing mdat. Offsets in moov still address the
// original file, including when moov is last or a top-level box uses largesize.
async function readVideoFileIndex(file,active) {
  if(!file.size||file.size>videoRangeBytes)throw Error('range_file');
  const media=[];
  let moov=null,at=0;
  for(let count=0;at<file.size;count++){
    if(!active())throw Error('cancel');
    if(count>=256||file.size-at<8)throw Error('unsupported_mp4');
    const bytes=await file.slice(at,Math.min(at+16,file.size)).arrayBuffer();
    const view=new DataView(bytes);
    const type=String.fromCharCode(...new Uint8Array(bytes,4,4));
    const short=view.getUint32(0),head=short===1?16:8;
    if(bytes.byteLength<head)throw Error('unsupported_mp4');
    const size=short===1?Number(view.getBigUint64(8)):short||file.size-at;
    if(!Number.isSafeInteger(size)||size<head||size>file.size-at||type==='moof')throw Error('unsupported_mp4');
    if(type==='moov'){
      if(moov||size>8*1024*1024)throw Error('unsupported_mp4');
      moov=[at,at+size];
    }else if(type==='mdat'){
      media.push({pos:at+head,end:at+size});
      if(media.length>8)throw Error('unsupported_mp4');
    }
    at+=size;
  }
  if(!moov||!media.length)throw Error('unsupported_mp4');
  if(!active())throw Error('cancel');
  const buffer=await file.slice(...moov).arrayBuffer();
  if(!active())throw Error('cancel');
  return readVideoSamples(buffer,media);
}

// Verify the horizontal outline as well as a consistent color run. Return
// unknown on occlusion or competing outlines. No inferred gauge or actor.
function videoBar(image,y0,y1,x0,x1) {
  const luma=(x,y)=>{
    const i=4*(y*360+x);
    return (image[i]+2*image[i+1]+image[i+2])/4;
  };
  const filled=(x,y)=>{
    const i=4*(y*360+x),r=image[i],g=image[i+1],b=image[i+2];
    return (g>142&&g-r>66&&b>95&&g-b>18)||(g>165&&r>172&&g-b>45&&r-b>42)||
      (r>175&&g<94&&b<110&&r-g>95);
  };
  let answer=null;
  for(let y=y0;y<y1;y++)for(let x=x0;x<=x1;x++){
    if(filled(x-1,y)||!filled(x,y)||!filled(x+3,y)||!filled(x,y+2)||!filled(x+3,y+2))continue;
    for(let top=y-5;top<=y-2;top++)for(const h of [9,10,8]){
      let upper=0,lower=0;
      for(let k=2;k<=95;k+=2){
        upper+=Math.abs(luma(x+k,top)-luma(x+k,top+1))>19;
        lower+=Math.abs(luma(x+k,top+h)-luma(x+k,top+h-1))>19;
      }
      if(Math.min(upper,lower)<27)continue;
      let size=0,tail=0,obscured=0;
      for(let k=0;k<98;k++){
        let n=0;
        for(let a=3;a<=6;a++)n+=filled(x+k,top+a);
        if(n>=3){
          if(tail)obscured++;
          else size++;
        }else tail++;
      }
      if(size<4||obscured>1)continue;
      let bright=0;
      for(let k=size+2;k<98;k++)bright+=luma(x+k,top+4)>155;
      if(bright>Math.max(1,(96-size)*.2))continue;
      if(answer&&(Math.abs(x-answer.x)+Math.abs(top-answer.y)>7||Math.abs(size-answer.size)>4))return null;
      answer={x,y:top,size};
    }
  }
  return answer?Math.round(1000*answer.size/98):null;
}

// Match tools/battle_video_portrait.py's visible button depth at 360 × 800.
// This is a display measurement only. A missing boundary is not zero energy.
function videoGauge(image,cx) {
  const cy=716;
  let bright=0,contour=0;
  for(let i=0;i<96;i++){
    const angle=i*Math.PI/48,dx=Math.cos(angle),dy=Math.sin(angle);
    const pos=r=>4*(360*Math.round(cy+r*dy)+Math.round(cx+r*dx));
    const outer=pos(33);
    if(Math.min(image[outer],image[outer+1],image[outer+2])>202)bright++;
    for(let r=25;r<=29;r++){
      const a=pos(r-1),b=pos(r+1);
      if(Math.max(Math.abs(image[a]-image[b]),Math.abs(image[a+1]-image[b+1]),
          Math.abs(image[a+2]-image[b+2]))>14){contour++;break;}
    }
  }
  if(bright>96*.45||contour<96*.51)return null;
  const candidates=[];
  for(let d=-25;d<=25;d++){
    const half=Math.floor(Math.sqrt(27**2-(Math.abs(d)+1)**2))-2;
    if(half<5)continue;
    const delta=[],sum=[0,0,0],squares=[0,0,0];
    let left=0,right=0;
    for(let x=-half;x<half;x++){
      const base=4*((cy+d+1)*360+cx+x);
      let rise=-255;
      for(let c=0;c<3;c++){
        const v=image[base+c];
        sum[c]+=v;squares[c]+=v*v;
        rise=Math.max(rise,v-image[base+c-2*360*4]);
      }
      delta.push(rise);
      if(rise>=29){if(x<0)left++;else right++;}
    }
    const agreement=Math.min(left,right)/half,n=delta.length;
    if(agreement<.57)continue;
    const deviation=sum.reduce((v,s,i)=>v+Math.sqrt(Math.max(0,squares[i]/n-(s/n)**2)),0)/3;
    if(deviation>=46)continue;
    delta.sort((a,b)=>a-b);
    candidates.push({depth:d,strength:agreement*(delta[half-1]+delta[half])/2});
  }
  candidates.sort((a,b)=>b.strength-a.strength||b.depth-a.depth);
  const best=candidates[0];
  if(!best||Math.abs(best.depth)>24||
      candidates.some(c=>Math.abs(c.depth-best.depth)>3&&c.strength>=.65*best.strength))return null;
  return Math.round(1000*(28-best.depth)/56);
}

// A fresh salt keeps unrelated imports separate. Reuse only a verified asset
// from the selected record so rescanning its MP4 can recover its annotations.
const videoHex=bytes=>Array.from(new Uint8Array(bytes),x=>x.toString(16).padStart(2,'0')).join('');
const videoFingerprint=async buffer=>videoHex(await crypto.subtle.digest('SHA-256',buffer));
async function streamAssetKey(raw,salt) {
  return salt+(await videoFingerprint(new TextEncoder().encode(salt+raw))).slice(0,32);
}
// A domain-separated, ordered digest of every 4 MiB block for large files.
// The unsalted digest never leaves the tab. Small-file keys keep the original
// whole-file SHA-256 contract, including for previously saved reviews.
const videoFileDigests=new WeakMap();
let videoMatchBusy=false;
// SHA-256 is used only for legacy asset fingerprint compatibility, not authentication.
// WebCrypto digest is intentionally not called with the entire large file. Keep 64-byte
// incremental state plus the existing bounded 4 MiB read buffer. No raw digest is sent.
const videoLegacyFileDigests=new WeakMap();
const videoSHA256K=new Uint32Array([
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
const videoRot=(v,n)=>(v>>>n)|(v<<(32-n));
class VideoLegacySHA256 {
  constructor(){
    this.h=new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]);
    this.w=new Uint32Array(64);this.pending=new Uint8Array(64);this.used=0;this.bytes=0;this.finished=false;
  }
  block(data,o){
    const w=this.w,H=this.h;
    for(let i=0;i<16;i++){const j=o+4*i;w[i]=((data[j]<<24)|(data[j+1]<<16)|(data[j+2]<<8)|data[j+3])>>>0;}
    for(let i=16;i<64;i++){
      const x=w[i-15],y=w[i-2],a=videoRot(x,7)^videoRot(x,18)^(x>>>3),b=videoRot(y,17)^videoRot(y,19)^(y>>>10);
      w[i]=(w[i-16]+a+w[i-7]+b)>>>0;
    }
    let [a,b,c,d,e,f,g,h]=H;
    for(let i=0;i<64;i++){
      const S1=videoRot(e,6)^videoRot(e,11)^videoRot(e,25),ch=(e&f)^(~e&g);
      const t1=(h+S1+ch+videoSHA256K[i]+w[i])>>>0;
      const S0=videoRot(a,2)^videoRot(a,13)^videoRot(a,22),maj=(a&b)^(a&c)^(b&c);
      const t2=(S0+maj)>>>0;
      h=g;g=f;f=e;e=(d+t1)>>>0;d=c;c=b;b=a;a=(t1+t2)>>>0;
    }
    const v=[a,b,c,d,e,f,g,h];for(let i=0;i<8;i++)H[i]=(H[i]+v[i])>>>0;
  }
  update(data){
    if(this.finished)throw Error('hash_state');
    this.bytes+=data.length;let pos=0;
    if(this.used){
      const n=Math.min(64-this.used,data.length);this.pending.set(data.subarray(0,n),this.used);this.used+=n;pos=n;
      if(this.used===64){this.block(this.pending,0);this.used=0;}
    }
    for(;pos+64<=data.length;pos+=64)this.block(data,pos);
    if(pos<data.length){this.pending.set(data.subarray(pos),0);this.used=data.length-pos;}
  }
  hex(){
    if(this.finished)throw Error('hash_state');
    this.finished=true;
    this.pending[this.used++]=0x80;
    if(this.used>56){this.pending.fill(0,this.used);this.block(this.pending,0);this.used=0;}
    this.pending.fill(0,this.used,56);
    const bits=this.bytes*8,view=new DataView(this.pending.buffer);
    view.setUint32(56,Math.floor(bits/0x100000000));view.setUint32(60,bits>>>0);
    this.block(this.pending,0);
    return Array.from(this.h,x=>x.toString(16).padStart(8,'0')).join('');
  }
}
// Existing Android legacy exports use whole-file SHA even at >128 MiB.
// Try only after the current domain-separated block key failed to match.
// Respect the existing match deadline, file cap and cancellation; use a bounded
// second pass, cached per File object, and keep only the salted result outside.
async function videoLegacyFileDigest(file,active,progress,deadline){
  if(!file.size||file.size>videoRangeBytes)throw Error('range_file');
  if(!active())throw Error('cancel');
  const prior=videoLegacyFileDigests.get(file);if(prior)return prior;
  if(videoMatchBusy)throw Error('match_busy');
  const check=()=>{
    if(!active())throw Error('cancel');
    if(performance.now()>=deadline)throw Error('match_timeout');
  };
  videoMatchBusy=true;
  try{
    const digest=new VideoLegacySHA256(),block=4*1024*1024;
    progress?.(0);
    let reported=0;
    for(let i=0;i<file.size;i+=block){
      check();
      const end=Math.min(i+block,file.size),buf=await file.slice(i,end).arrayBuffer();
      check();if(buf.byteLength!==end-i)throw Error('range_file');
      const bytes=new Uint8Array(buf);
      for(let j=0;j<bytes.length;j+=256*1024){digest.update(bytes.subarray(j,j+256*1024));check();}
      const pct=Math.floor(20*end/file.size)*5;
      if(pct>reported&&pct<100){reported=pct;progress?.(pct);}
      await new Promise(resolve=>setTimeout(resolve,0));
    }
    check();const raw=digest.hex();videoLegacyFileDigests.set(file,raw);return raw;
  }finally{videoMatchBusy=false;}
}

async function videoFileDigest(file,active,progress) {
  if(!file.size||file.size>videoRangeBytes)throw Error('range_file');
  if(!active())throw Error('cancel');
  const previous=videoFileDigests.get(file);
  if(previous)return previous;
  if(videoMatchBusy)throw Error('match_busy');
  const deadline=performance.now()+videoFileMatchMs;
  const check=()=>{
    if(!active())throw Error('cancel');
    if(performance.now()>=deadline)throw Error('match_timeout');
  };
  videoMatchBusy=true;
  try{
    progress?.(0);
    let raw;
    if(file.size<=videoAutoBytes){
      const buffer=await file.arrayBuffer();
      check();
      raw=await videoFingerprint(buffer);
    }else{
      const chunks=[],block=4*1024*1024;
      let reported=0;
      for(let i=0;i<file.size;i+=block){
        check();
        const end=Math.min(i+block,file.size);
        const buffer=await file.slice(i,end).arrayBuffer();
        check();
        chunks.push(await videoFingerprint(buffer));
        check();
        const pct=Math.floor(20*end/file.size)*5;
        if(pct>reported&&pct<100){reported=pct;progress?.(pct);}
      }
      raw='mp4-block-sha256-v1:'+await videoFingerprint(new TextEncoder().encode(
        'pokemoniv-mp4-block-sha256-v1:'+file.size+':'+chunks.join('')));
    }
    check();
    videoFileDigests.set(file,raw);
    return raw;
  }catch(e){
    check();
    throw e;
  }finally{videoMatchBusy=false;}
}
async function matchingStreamAsset(file,asset,active=()=>true,progress) {
  if(typeof asset!=='string'||!/^[a-f0-9]{64}$/.test(asset))return null;
  const deadline=performance.now()+videoFileMatchMs;
  const key=await streamAssetKey(await videoFileDigest(file,active,progress),asset.slice(0,32));
  if(!active())return null;
  if(key===asset)return asset;
  // Small files already use the legacy whole hash. New large records keep the
  // block-key contract; only an exact salted legacy match may recover old JSON.
  if(file.size<=videoAutoBytes)return null;
  const legacyKey=await streamAssetKey(await videoLegacyFileDigest(file,active,progress,deadline),asset.slice(0,32));
  return active()&&legacyKey===asset?asset:null;
}
async function streamAssetFromDigest(raw,knownAsset) {
  if(typeof knownAsset==='string'&&/^[a-f0-9]{64}$/.test(knownAsset)&&
      await streamAssetKey(raw,knownAsset.slice(0,32))===knownAsset)return knownAsset;
  return streamAssetKey(raw,videoHex(crypto.getRandomValues(new Uint8Array(16))));
}
async function streamAsset(buffer,knownAsset=null) {
  return streamAssetFromDigest(await videoFingerprint(buffer),knownAsset);
}

async function decodeVideoFrames(info,position,active,progress,read,range=null) {
  if(!window.VideoDecoder||!window.EncodedVideoChunk||!crypto.subtle)throw Error('decoder');
  const {width,height,samples,ordered,codec,description}=info;
  const [from,to]=range??[0,info.end];
  const config={codec,description,codedWidth:width,codedHeight:height};
  if(!(await VideoDecoder.isConfigSupported(config)).supported)throw Error('decoder');
  const cropWidth=Math.round(height*9/20);
  if(cropWidth>width+2||!Number.isFinite(position)||position<0||position>100)throw Error('layout');
  const left=Math.round(Math.max(0,width-cropWidth)*position/100);
  const canvas=document.createElement('canvas');canvas.width=360;canvas.height=800;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  const frames=[];
  let sent=0,seen=0,issue=null,next=from,gap=false;
  const decoder=new VideoDecoder({error:e=>{issue=e;},output:frame=>{
    try{
      if(issue||!active())return;
      const previous=ordered[seen-1],s=ordered[seen++];
      if(!s||frame.timestamp!==s.time||frame.displayWidth!==width||frame.displayHeight!==height)throw Error('clock');
      if(previous&&previous.time>=from&&s.time-previous.time>150000)gap=true;
      if(s.time<next||s.time>=to)return;
      ctx.drawImage(frame,left,0,cropWidth,height,0,0,360,800);
      const pixels=ctx.getImageData(0,0,360,800).data;
      frames.push([s.time,videoBar(pixels,310,542,14,149),videoBar(pixels,175,398,160,250),gap,s.index,s.pts,
        videoGauge(pixels,111),videoGauge(pixels,248)]);
      next=(Math.floor(s.time/500000)+1)*500000;
      gap=false;
    }catch(e){issue=e;}
    finally{frame.close();}
  }});
  try{
    decoder.configure(config);
    for(const s of samples){
      if(!active())throw Error('cancel');
      if(issue)throw issue;
      const data=await read(s);
      if(!active())throw Error('cancel');
      decoder.decode(new EncodedVideoChunk({type:s.key?'key':'delta',timestamp:s.time,data}));
      if(range)while(decoder.decodeQueueSize>4&&active()&&!issue)await new Promise(resolve=>setTimeout(resolve,8));
      if(++sent%30===0){
        await progress(Math.floor(100*sent/samples.length));
        while(decoder.decodeQueueSize>16&&active()&&!issue)await new Promise(resolve=>setTimeout(resolve,8));
        await new Promise(resolve=>setTimeout(resolve,0));
      }
    }
    if(!range)await decoder.flush();
    else{
      let finished=false;
      const flushed=decoder.flush().then(()=>{finished=true;},e=>{issue=e;finished=true;});
      while(!finished&&active())await new Promise(resolve=>setTimeout(resolve,8));
      if(!active())throw Error('cancel');
      await flushed;
    }
    if(issue||seen!==ordered.length)throw Error('clock');
  }finally{if(decoder.state!=='closed')decoder.close();}
  return frames;
}

async function measureLocalStream(file,position,active,progress,knownAsset=null) {
  if(!file.size||file.size>videoAutoBytes)throw Error('large');
  const buffer=await file.arrayBuffer();
  if(!active())throw Error('cancel');
  const info=readVideoSamples(buffer);
  const frames=await decodeVideoFrames(info,position,active,progress,s=>new Uint8Array(buffer,s.pos,s.size));
  const raw=await videoFingerprint(buffer);
  if(!active())throw Error('cancel');
  videoFileDigests.set(file,raw);
  return {frames,denom:info.denom,asset:await streamAssetFromDigest(raw,knownAsset),end:info.end};
}

function videoMatchProgress(pct){
  return pct?'元動画全体を端末内で照合中　'+pct+'%':'元動画全体を端末内で照合中…';
}
function videoMatchMessage(error){
  return ({
    match_timeout:'元動画全体の照合が制限時間内に終わりませんでした。元動画を端末本体に保存してから再試行できます。',
    match_busy:'直前の照合を終了しています。少し待ってから再試行してください。'
  })[error.message];
}
function videoRangeMessage(error){
  if(error.message==='match_timeout')return videoMatchMessage(error)+' 動画を見ながら手動でも記録できます。';
  if(error.message==='match_busy')return videoMatchMessage(error);
  return ({
    range_file:'区間解析に使える録画は2 GiBまでです。',
    range_length:'動画内で開始と終了を指定してください。解析は1回に5分までです。',
    range_budget:'この端末で処理できる量を超えました。区間を短くするか、時系列を手動で確認してください。',
    range_timeout:'区間の解析が制限時間内に終わりませんでした。短い区間で再試行するか、動画を見ながら手動で記録してください。',
    range_busy:'直前の解析を終了しています。少し待ってから選び直してください。',
    decoder:'この端末では復号できません。',
    layout:'対戦画面の横位置か動画の向きを確認してください。',
    clock:'元の時刻を照合できません。',
    empty:'この区間に観測できる映像フレームがありません。'
  })[error.message]||'このMP4を区間解析できません。動画を見ながら手動で記録できます。';
}

let videoRangeBusy=false;
async function measureLocalRange(file,from,to,position,active,progress,knownAsset=null) {
  if(videoRangeBusy)throw Error('range_busy');
  if(!Number.isSafeInteger(from)||!Number.isSafeInteger(to)||from<0||from>=to||to-from>videoRangeUs)throw Error('range_length');
  if(!window.VideoDecoder||!window.EncodedVideoChunk||!crypto.subtle)throw Error('decoder');
  videoRangeBusy=true;
  try{
    const result=await decodeLocalRange(file,from,to,position,active,pct=>progress(pct,'range'));
    const raw=await videoFileDigest(file,active,pct=>progress(pct,'match'));
    const asset=await streamAssetFromDigest(raw,knownAsset);
    if(!active())throw Error('cancel');
    return {...result,asset};
  }finally{videoRangeBusy=false;}
}
async function decodeLocalRange(file,from,to,position,active,progress) {
  const deadline=performance.now()+videoRangeDecodeMs;
  const running=()=>active()&&performance.now()<deadline;
  try{
    const info=await readVideoFileIndex(file,running);
    if(to>info.end)throw Error('range_length');
    if(info.width*info.height>3700000)throw Error('range_budget');
    let first=info.samples.length,last=-1;
    for(const [i,s] of info.samples.entries()){
      if(s.time>=from&&s.time<to){if(first>i)first=i;last=i;}
    }
    if(last<0)throw Error('empty');
    while(first>0&&!info.samples[first].key)first--;
    if(from-info.samples[first].time>20000000||last-first>=20000)throw Error('range_budget');
    const samples=info.samples.slice(first,last+1);
    let bytes=0;
    for(const s of samples){
      bytes+=s.size;
      if(s.size>4*1024*1024||bytes>videoAutoBytes)throw Error('range_budget');
    }
    const ordered=samples.slice().sort((a,b)=>a.time-b.time);
    const frames=await decodeVideoFrames({...info,samples,ordered},position,running,progress,
      s=>file.slice(s.pos,s.pos+s.size).arrayBuffer(),[from,to]);
    if(!running())throw Error('cancel');
    if(!frames.length)throw Error('empty');
    return {frames,denom:info.denom,end:info.end};
  }catch(e){
    if(!active())throw Error('cancel');
    if(!running())throw Error('range_timeout');
    throw e;
  }
}

if(typeof module!=='undefined'&&module.exports)module.exports={
  readVideoSamples,readVideoFileIndex,videoBar,videoGauge,streamAsset,matchingStreamAsset,measureLocalRange
};
