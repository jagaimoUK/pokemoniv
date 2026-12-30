'use strict';
// Executed from test_battle_video_stream.py on a newly encoded synthetic MP4.
const assert=require('node:assert/strict');
const path=require('node:path'),fs=require('node:fs'),vm=require('node:vm');
const {readVideoSamples}=require('../pvpoke_battle_video_mp4.js');
const {videoStreamBookmark,videoStreamUrl,videoSourceUs,detectVideoSegments}=require('../pvpoke_battle_video_stream.js');
const src=fs.readFileSync(process.argv[2]);
const report=JSON.parse(fs.readFileSync(process.argv[3]));
const scripts=['stream','stream_ui','team_ui','review_ui'].map(
  name=>fs.readFileSync(path.resolve(__dirname,'../pvpoke_battle_video_'+name+'.js'),'utf8'));
const {validateVideoPlaylist,videoStreamReview}=vm.runInNewContext(
  scripts.join('\n')+'\n;({validateVideoPlaylist,videoStreamReview})');
const parse=b=>readVideoSamples(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));
const info=parse(src);
assert.equal(info.end,20000000);
assert.equal(info.ordered[110].time,11000000);
assert.equal(info.ordered[110].pts,112640);
assert.equal(info.ordered.length,200);
const edited=Buffer.from(src);
for(const [name,index] of [['elst',8],['mvhd',16],['tkhd',20]]){
  const pos=edited.indexOf(name)+4+index;
  assert.equal(edited.readUInt32BE(pos),20000);
  edited.writeUInt32BE(7000,pos);
}
assert.throws(()=>parse(edited));
assert.throws(()=>parse(src.subarray(0,src.length-50)));
const rotated=Buffer.from(src);
rotated.writeUInt32BE(0,rotated.indexOf('tkhd')+44);
assert.throws(()=>parse(rotated));
assert.equal(videoStreamUrl('https://www.youtube.com/live/synthetic00?si=secret'),'https://www.youtube.com/watch?v=synthetic00');
assert.equal(videoStreamUrl('https://youtu.be/synthetic00?t=20'),'https://www.youtube.com/watch?v=synthetic00');
for(const v of ['https://www.youtube.com.example.org/watch?v=synthetic00','http://youtu.be/synthetic00',
                'https://a@youtu.be/synthetic00','file:///test','javascript:alert(0)','https://youtu.be/synthetic000']){
  assert.equal(videoStreamUrl(v),null);
}
for(const [link,time] of [
  ['https://youtu.be/synthetic00?t=1h10m34s',4234],
  ['https://www.youtube.com/watch?v=synthetic00&amp;t=4234s',4234],
  ['https://m.youtube.com/watch?t=70m34s&v=synthetic00',4234],
  ['https://www.youtube.com/embed/synthetic00?start=4234',4234],
  ['https://www.youtube.com/live/synthetic00#t=4234',4234],
  ['https://youtu.be/synthetic00?t=0s',0],
  ['https://youtu.be/synthetic00?si=discard',null],
]){
  assert.deepEqual(videoStreamBookmark(link),{url:'https://www.youtube.com/watch?v=synthetic00',seconds:time});
}
for(const q of ['t=','t=-1','start=1&t=2','t=1#t=2','t=24h','t=86400','t=3s2m','t=1e3'])
  assert.ok(Number.isNaN(videoStreamBookmark('https://youtu.be/synthetic00?'+q).seconds));
assert.equal(videoStreamUrl('https://www.youtube.com/watch?v=synthetic00&v=synthetic01'),null);
const micros=structuredClone(report);
micros.schema='battle_video_playlist_us_v1';
assert.throws(()=>validateVideoPlaylist(micros));
micros.segments=micros.segments.map(([k,a,b])=>[k,a*1000,b*1000]);
assert.equal(JSON.stringify(validateVideoPlaylist(micros)),JSON.stringify(validateVideoPlaylist(report)));
micros.segments[2][2]+=367;
micros.segments[3][1]+=367;
assert.throws(()=>validateVideoPlaylist(micros));
assert.equal(videoSourceUs(report.reviews[1],0),71000000);
for(const edit of [
  b=>b.reviews[1].asset='e'.repeat(64),
  b=>b.segments[0][2]--,
  b=>b.reviews[1].stream.url='example',
  b=>b.reviews[1].points[1][1]++,
  b=>b.reviews.reverse(),
  b=>b.reviews.push(b.reviews[1]),
  b=>b.reviews[0].stream.offset_us=0,
]){
  const b=structuredClone(report);edit(b);assert.throws(()=>validateVideoPlaylist(b));
}
const sample=(i,broken)=>[i*500000,800,900,broken,i,i*500];
const frames=Array.from({length:541},(_,i)=>sample(i,i===1));
const review=videoStreamReview({frames,denom:1000,asset:'e'.repeat(64)},0,271e6,123000,'manual');
assert.equal(review.schema,'battle_video_review_v2');
assert.equal(review.points.length,541);
assert.ok(review.points.some(r=>r[7]==='gap'));
assert.equal(videoSourceUs(review,540),270123000);
assert.throws(()=>detectVideoSegments([sample(0,false),sample(0,false)],0,1000));
console.log('PASS original PTS, edited MP4 rejection, link allowlist, mixed-source rejection and sampling');
