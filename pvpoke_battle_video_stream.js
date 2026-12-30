// Local-only stream routing. Used in both the phone UI and the offline CLI.
// Timestamps below are actual presentation times (microseconds); ranges are
// half-open. These are candidate boundaries, never recognized wins or owners.
// Only the canonical ID and an explicit viewing position survive a paste.
// Missing time leaves the current scene usable. Ambiguous time needs editing.
function videoStreamBookmark(value) {
  try {
    const raw=value.trim();
    if(raw.length>2048||/[\s\\]/.test(raw))return null;
    const x=new URL(raw.replace(/&amp;/gi,'&'));
    if(x.protocol!=='https:'||x.port||x.username||x.password)return null;
    const id=x.hostname==='youtu.be'?x.pathname.slice(1):
      ['youtube.com','www.youtube.com','m.youtube.com'].includes(x.hostname)?
        (x.pathname==='/watch'?x.searchParams.get('v'):x.pathname.match(/^\/(?:live|embed)\/([\w-]{11})\/?$/)?.[1]):null;
    if(!id||!/^[-_a-zA-Z0-9]{11}$/.test(id)||x.searchParams.getAll('v').length!==(x.pathname==='/watch'?1:0))return null;
    const url='https://www.youtube.com/watch?v='+id;
    const stamps=[...x.searchParams.getAll('t'),...x.searchParams.getAll('start'),
      ...new URLSearchParams(x.hash.slice(1)).getAll('t')];
    if(!stamps.length)return {url,seconds:null};
    const m=stamps.length===1&&/^(?:(\d{1,2})h)?(?:(\d{1,4})m)?(?:(\d{1,5})s)?$/.exec(stamps[0]);
    const n=stamps.length===1&&/^\d{1,5}$/.test(stamps[0])?Number(stamps[0]):
      m&&m[0]?Number(m[1]||0)*3600+Number(m[2]||0)*60+Number(m[3]||0):NaN;
    return {url,seconds:n<86400?n:NaN};
  } catch{return null;}
}
function videoStreamUrl(value) {
  return videoStreamBookmark(value)?.url||null;
}

function videoSourceUs(doc,i) {
  return (doc.stream?.offset_us||0)+doc.clock[3]+doc.points[i][2];
}

function videoValidateStream(doc,{check,int}) {
  const s=doc.stream;
  check(s&&Object.keys(s).sort().join()==='boundary,end_us,offset_us,schema'&&
    s.schema==='battle_video_stream_position_v1'&&['auto','manual'].includes(s.boundary));
  check(int(s.offset_us,864e8)&&int(s.end_us,864e8-s.offset_us,doc.clock[3]+doc.points.at(-1)[2]+1));
}

// Same stable_hp_rise_v1 rule as the offline scorer, on the observations
// actually present in this review. Never produce a replay action from HP.
function videoSwitchCandidates(points) {
  const matches=[];
  for(let i=2;i+1<points.length;i++){
    const rows=points.slice(i-2,i+2);
    if(rows.some((r,j)=>['gap','excluded'].includes(r[7])||
      (j&&(r[2]<=rows[j-1][2]||r[2]-rows[j-1][2]>750000))))continue;
    const [a,b,c,d]=rows;
    const rising=[3,4].filter(k=>b[k]!=null&&c[k]!=null&&c[k]-b[k]>=150);
    if(rising.length!==1)continue;
    const k=rising[0];
    if(a[k]!=null&&d[k]!=null&&Math.abs(a[k]-b[k])<=30&&Math.abs(c[k]-d[k])<=30)
      matches.push({index:i,side:k===3?'self':'opponent'});
  }
  return matches;
}

function detectVideoSegments(samples,startUs,endUs) {
  // A single bright frame or a static menu is insufficient evidence.
  const check=ok=>{if(!ok)throw Error('stream_clock');};
  const seen=row=>row[1]!==null&&row[2]!==null&&!row[3];
  const span=samples.length;
  check(span>0&&span<=250000&&Number.isSafeInteger(startUs)&&startUs>=0&&
    Number.isSafeInteger(endUs)&&endUs<=864e8);
  const groups=[];
  let group=null,previous=startUs-1;
  for(const [i,row] of samples.entries()){
    const [t,a,b,broken]=row;
    check(Number.isSafeInteger(t)&&previous<t&&t<endUs&&typeof broken==='boolean'&&
      [a,b].every(h=>h===null||(Number.isInteger(h)&&h>=0&&h<=1000)));
    if(broken||t-previous>1500000)group=null;
    previous=t;
    if(!seen(row))continue;
    let uncertain=false;
    if(group){
      const last=samples[group.last],gap=t-last[0];
      // Brief occlusion and charge animation may hide the bars. Restart only
      // on a sustained disappearance with an opening-like reset or a long gap.
      const opening=Math.min(a,b)>=940;
      const reset=opening&&Math.min(last[1],last[2])<840;
      // The next opener can already be damaged by the time it is visible.
      // Separate a recovery after prolonged occlusion from an uninterrupted
      // charge animation. This can also be a switch, so retain the ambiguity.
      const recovered=Math.max(a-last[1],b-last[2])>=30;
      uncertain=!reset&&((gap>=8000000&&(opening||recovered))||
        (gap>=3000000&&opening&&recovered));
      if(gap>15000000||(gap>=3000000&&reset)||uncertain)group=null;
    }
    if(!group){
      group={first:i,last:i,n:1,peaks:[a,b],drop:0,uncertain};
      groups.push(group);
    }else{
      group.last=i;
      group.n++;
      for(const [side,v] of [a,b].entries()){
        group.drop=Math.max(group.drop,group.peaks[side]-v);
        group.peaks[side]=Math.max(group.peaks[side],v);
      }
    }
  }
  const out=[];
  let cursor=startUs,offset=0;
  function outside(until,uncertain=false) {
    if(until<=cursor)return;
    let evidence=false,breaks=false,total=0,prior=cursor;
    for(;offset<span&&samples[offset][0]<until;offset++){
      const row=samples[offset];
      if(row[0]<cursor)continue;
      total++;breaks||=row[3]||row[0]-prior>1500000;prior=row[0];
      evidence||=row[1]!==null||row[2]!==null;
    }
    const blank=!uncertain&&!evidence&&!breaks&&total>=3&&until-cursor>=1500000&&until-prior<=1500000;
    out.push([blank?'non_battle':'unknown',cursor,until]);
    cursor=until;
  }
  for(const g of groups){
    const first=samples[g.first][0],last=samples[g.last][0];
    if(g.n<4||last-first<1500000||g.drop<30)continue;
    outside(first,g.uncertain);
    const stop=Math.min(samples[g.last+1]?.[0]??endUs,last+1000000);
    out.push(['match',first,stop]);
    cursor=stop;offset=g.last+1;
  }
  // With no verified bar movement the crop itself may be wrong.
  outside(endUs,!out.length);
  check(out.length<=100);
  return out;
}

if(typeof module!=='undefined'&&module.exports){
  module.exports={detectVideoSegments,videoSourceUs,videoStreamBookmark,videoStreamUrl,videoValidateStream,videoSwitchCandidates};
  if(require.main===module){
    const input=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
    process.stdout.write(JSON.stringify(detectVideoSegments(input.samples,input.start,input.end)));
  }
}
