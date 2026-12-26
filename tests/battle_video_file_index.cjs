const assert=require('node:assert/strict');
const {openAsBlob}=require('node:fs');
const {readVideoFileIndex}=require('../pvpoke_battle_video_mp4.js');

const containers=new Set(['moov','trak','mdia','minf','stbl']);
function extendedOffsets(box,shift){
 const type=box.toString('ascii',4,8);
 if(type==='stco'){
  const count=box.readUInt32BE(12),out=Buffer.alloc(16+count*8);
  out.writeUInt32BE(out.length);out.write('co64',4);box.copy(out,8,8,16);
  for(let i=0;i<count;i++)out.writeBigUInt64BE(BigInt(box.readUInt32BE(16+i*4)+shift),16+i*8);
  return out;
 }
 if(!containers.has(type))return box;
 const items=[Buffer.from(box.subarray(0,8))];
 for(let i=8;i<box.length;){
  const size=box.readUInt32BE(i);
  assert.ok(size>=8&&i+size<=box.length);
  items.push(extendedOffsets(box.subarray(i,i+size),shift));i+=size;
 }
 const out=Buffer.concat(items);out.writeUInt32BE(out.length);
 return out;
}
(async()=>{
 const file=await openAsBlob(process.argv[2]);
 const original=await readVideoFileIndex(file,()=>true);
 let at=0,moov;
 while(at<file.size){
  const head=Buffer.from(await file.slice(at,at+8).arrayBuffer());
  const size=head.readUInt32BE(0);
  if(head.toString('ascii',4)==='moov'){
   assert.equal(at+size,file.size);
   moov=Buffer.from(await file.slice(at).arrayBuffer());break;
  }
  assert.ok(size>=8);at+=size;
 }
 assert.ok(moov);
 const free=Buffer.alloc(16);
 free.writeUInt32BE(1);free.write('free',4);free.writeBigUInt64BE(16n,8);
 const shift=extendedOffsets(moov,0).length+free.length;
 const front=new Blob([free,extendedOffsets(moov,shift),file.slice(0,at)]);
 const indexed=await readVideoFileIndex(front,()=>true);
 assert.equal(indexed.end,original.end);
 assert.deepEqual(indexed.samples.map(sample=>[sample.pos-shift,sample.pts,sample.size,sample.key]),
  original.samples.map(sample=>[sample.pos,sample.pts,sample.size,sample.key]));
 await assert.rejects(readVideoFileIndex(file.slice(0,file.size-1),()=>true),/unsupported_mp4/);
 await assert.rejects(readVideoFileIndex(front,()=>false),/cancel/);
 console.log('PASS tail and leading moov, extended atom size, co64, truncated file and cancellation');
})().catch(e=>{console.error(e);process.exitCode=1;});
