// Restricted local MP4 reader for a single, unfragmented video track.
// Track edits, frame order or codecs we cannot verify use the FFmpeg route.
function readVideoSamples(buffer) {
  const bytes=new Uint8Array(buffer), view=new DataView(buffer);
  const check=ok=>{if(!ok)throw Error('unsupported_mp4');};
  check(bytes.length>8&&bytes.length<=128*1024*1024);
  const u32=p=>view.getUint32(p);
  const u64=p=>u32(p)*4294967296+u32(p+4);
  const tag=p=>String.fromCharCode(...bytes.subarray(p,p+4));
  function boxes(start,end){
    const items=[];
    while(start<end){
      check(start+8<=end&&items.length<10000);
      let length=u32(start),head=8;
      if(length===1){length=u64(start+8);head=16;}
      if(length===0)length=end-start;
      check(length>=head&&start+length<=end);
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
  const root=boxes(0,bytes.length),meta=inside(one(root,'moov')),media=root.filter(b=>b.name==='mdat');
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
  const desc=one(table,'stsd');
  check(u32(desc.pos+4)===1);
  const entry=one(inside(desc,8),'avc1'),config=one(inside(entry,78),'avcC');
  const width=view.getUint16(entry.pos+24),height=view.getUint16(entry.pos+26);
  check(width>=240&&height>=480&&width*height<=8294400);
  const description=bytes.slice(config.pos,config.end);
  check(description.length>=7&&description[0]===1);
  const codec='avc1.'+Array.from(description.slice(1,4),x=>x.toString(16).padStart(2,'0')).join('');
  function records(box,stride,read){
    const count=u32(box.pos+4);
    check(count>0&&count<=250000&&box.pos+8+count*stride===box.end);
    return Array.from({length:count},(_,i)=>read(box.pos+8+i*stride));
  }
  const sizes=one(table,'stsz'),fixed=u32(sizes.pos+4),n=u32(sizes.pos+8);
  check(n>0&&n<=250000&&sizes.pos+12+(fixed?0:4*n)===sizes.end);
  const offsets=table.some(b=>b.name==='co64')?
    records(one(table,'co64'),8,u64):records(one(table,'stco'),4,u32);
  const map=records(one(table,'stsc'),12,p=>[u32(p),u32(p+4),u32(p+8)]);
  check(map[0][0]===1&&map.every(([index,count,desc],i)=>desc===1&&index<=offsets.length&&
    count>0&&count<=n&&(!i||map[i-1][0]<index)));
  const sync=table.some(b=>b.name==='stss')?new Set(records(one(table,'stss'),4,u32)):null;
  const samples=[];
  let previousEnd=0,chunk=0;
  for(const [j,start] of offsets.entries()){
    if(map[chunk+1]?.[0]===j+1)chunk++;
    let pos=start;
    check(pos>=previousEnd);
    for(let k=0;k<map[chunk][1];k++){
      const i=samples.length;
      check(i<n);
      const size=fixed||u32(sizes.pos+12+i*4);
      check(size>0&&size<=16*1024*1024&&media.some(m=>m.pos<=pos&&pos+size<=m.end));
      samples.push({pos,size,key:!sync||sync.has(i+1)});pos+=size;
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
async function matchingStreamAsset(file,asset) {
  const key=await streamAssetKey(await videoFingerprint(await file.arrayBuffer()),asset.slice(0,32));
  return key===asset?asset:null;
}
async function streamAsset(buffer,knownAsset=null) {
  const raw=await videoFingerprint(buffer);
  if(typeof knownAsset==='string'&&/^[a-f0-9]{64}$/.test(knownAsset)&&
      await streamAssetKey(raw,knownAsset.slice(0,32))===knownAsset)return knownAsset;
  return streamAssetKey(raw,videoHex(crypto.getRandomValues(new Uint8Array(16))));
}

async function measureLocalStream(file,position,active,progress,knownAsset=null) {
  if(!window.VideoDecoder||!window.EncodedVideoChunk||!crypto.subtle)throw Error('decoder');
  if(!file.size||file.size>128*1024*1024)throw Error('large');
  const buffer=await file.arrayBuffer();
  if(!active())throw Error('cancel');
  const info=readVideoSamples(buffer);
  const {width,height,denom,samples,ordered,end,codec,description}=info;
  const config={codec,description,codedWidth:width,codedHeight:height};
  if(!(await VideoDecoder.isConfigSupported(config)).supported)throw Error('decoder');
  const cropWidth=Math.round(height*9/20);
  if(cropWidth>width+2||!Number.isFinite(position)||position<0||position>100)throw Error('layout');
  const left=Math.round(Math.max(0,width-cropWidth)*position/100);
  const canvas=document.createElement('canvas');canvas.width=360;canvas.height=800;
  const ctx=canvas.getContext('2d',{willReadFrequently:true});
  const frames=[];
  let sent=0,seen=0,issue=null,next=0,gap=false;
  const decoder=new VideoDecoder({error:e=>{issue=e;},output:frame=>{
    try{
      if(issue||!active())return;
      const s=ordered[seen++];
      if(!s||frame.timestamp!==s.time||frame.displayWidth!==width||frame.displayHeight!==height)throw Error('clock');
      if(s.index&&s.time-ordered[s.index-1].time>150000)gap=true;
      if(s.time<next)return;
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
      decoder.decode(new EncodedVideoChunk({type:s.key?'key':'delta',timestamp:s.time,
        data:new Uint8Array(buffer,s.pos,s.size)}));
      if(++sent%30===0){
        await progress(Math.floor(100*sent/samples.length));
        while(decoder.decodeQueueSize>16&&active()&&!issue)await new Promise(resolve=>setTimeout(resolve,8));
        await new Promise(resolve=>setTimeout(resolve,0));
      }
    }
    await decoder.flush();
    if(issue||seen!==ordered.length)throw Error('clock');
  }finally{if(decoder.state!=='closed')decoder.close();}
  const asset=await streamAsset(buffer,knownAsset);
  return {frames,denom,asset,end};
}

if(typeof module!=='undefined'&&module.exports)module.exports={readVideoSamples,videoBar,videoGauge,streamAsset};
