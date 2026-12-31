const fs=require('fs'),vm=require('vm'),crypto=require('crypto'),assert=require('assert'),path=require('path');
const src=fs.readFileSync(path.join(__dirname,'../pvpoke_battle_video_mp4.js'),'utf8');
let fakeNow=0;
const context=vm.createContext({crypto:crypto.webcrypto,TextEncoder,Uint8Array,Uint32Array,DataView,ArrayBuffer,URL,Blob,console,setTimeout,clearTimeout,performance:{now:()=>fakeNow}});
// Virtual large-file tests shrink only branch threshold. Block size remains actual 4 MiB.
// No >128 MiB source or allocation produced; no actual Web/network API.
assert(src.includes('const videoAutoBytes=128*1024*1024;'));
vm.runInContext(src.replace('const videoAutoBytes=128*1024*1024;','const videoAutoBytes=128;'),context);
const C=vm.runInContext('VideoLegacySHA256',context);
const hash=b=>crypto.createHash('sha256').update(b).digest('hex'),salt='a'.repeat(32);
const key=raw=>salt+hash(Buffer.from(salt+raw)).slice(0,32);
const records=[];
function passed(name){records.push({name,pass:true});}
for(const n of [0,1,55,56,63,64,65,127,128,129,1024,1_000_000]){
 const input=Buffer.alloc(n);for(let i=0;i<n;i++)input[i]=(i*17+31)%256;
 for(const chunk of [1,7,63,64,65,4096]){
  if(n===1e6&&chunk===1)continue;
  const s=new C();for(let i=0;i<n;i+=chunk)s.update(new Uint8Array(input.subarray(i,i+chunk)));
  assert.equal(s.hex(),hash(input));
 }
}
const abc=new C();abc.update(new Uint8Array(Buffer.from('abc')));assert.equal(abc.hex(),'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad');
passed('NIST abc and 12 boundary lengths/chunkings match Node SHA256');
function virtual(buf,onRead=()=>{}){
 return {size:buf.length,reads:[],arrayBuffer(){throw Error('whole file arrayBuffer forbidden on virtual-large');},slice(a,b){this.reads.push([a,b]);onRead(this.reads.length);const z=buf.subarray(a,b);return {arrayBuffer:async()=>z.buffer.slice(z.byteOffset,z.byteOffset+z.byteLength)};}};
}
const data=Buffer.alloc(4*1024*1024+137);for(let i=0;i<data.length;i++)data[i]=(i*29+7)%256;
const block=4*1024*1024,chunks=[];for(let i=0;i<data.length;i+=block)chunks.push(hash(data.subarray(i,i+block)));
const current=key('mp4-block-sha256-v1:'+hash(Buffer.from('pokemoniv-mp4-block-sha256-v1:'+data.length+':'+chunks.join(''))));
const legacy=key(hash(data));
async function match(file,k,active=()=>true){context.file=file;context.k=k;context.active=active;return await vm.runInContext('matchingStreamAsset(file,k,active)',context);}
(async()=>{
 const currentFile=virtual(data);assert.equal(await match(currentFile,current),current);assert.equal(currentFile.reads.length,2);passed('current large block asset unchanged, no second pass');
 const android=virtual(data);assert.equal(await match(android,legacy),legacy);assert.equal(android.reads.length,4);assert(Math.max(...android.reads.map(([a,b])=>b-a))<=block);passed('legacy Android whole SHA matches with bounded second pass and exact salted key');
 assert.equal(await match(android,legacy),legacy);assert.equal(android.reads.length,4);passed('per-File legacy cache avoids repeat reads');
 assert.equal(await match(android,current),current);assert.equal(android.reads.length,4);passed('current block format still matches after legacy cached');
 const wrong=virtual(Buffer.from(data));wrong.slice=(function(fn){return function(a,b){const x=fn.call(this,a,b);return{arrayBuffer:async()=>{const raw=await x.arrayBuffer();new Uint8Array(raw)[0]^=1;return raw;}}}})(wrong.slice);
 assert.equal(await match(wrong,legacy),null);passed('different source never accepted');
 const small=new Blob(['abc']);assert.equal(await match(small,key(hash(Buffer.from('abc')))),key(hash(Buffer.from('abc'))));passed('old small-file whole SHA unchanged');
 const huge={size:2*1024*1024*1024+1,slice(){throw Error('must not read oversized input')}};await assert.rejects(match(huge,legacy),/range_file/);passed('2 GiB existing Web cap enforced before reading');
 let active=true;const cancelled=virtual(data,n=>{if(n===3)active=false;});await assert.rejects(match(cancelled,legacy,()=>active),/cancel/);passed('cancel during legacy second pass stops');
 fakeNow=0;const expired=virtual(data,n=>{if(n===3)fakeNow=180001;});await assert.rejects(match(expired,legacy),/match_timeout/);passed('legacy fallback shares original total matching deadline');
 fakeNow=0;const invalid=virtual(data);assert.equal(await match(invalid,'invalid-asset'),null);assert.equal(invalid.reads.length,0);passed('malformed asset rejected before reads');
 const result={tests:records,pass:records.length,total:records.length,actual_big_files_created:0,largest_synthetic_bytes:data.length,max_read_bytes:block,fixture_threshold_bytes:128,production_threshold_unchanged:128*1024*1024,actual_API_calls:0,notes:'Node VM actual asset-match functions; synthetic threshold override only. Actual Android >128MiB media/phone performance/browser R01 not tested. No network.'};
 console.log(JSON.stringify(result,null,2));
})().catch(e=>{console.error(e);process.exit(1)});
