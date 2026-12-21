"use strict";
const fs = require("node:fs");
const {compareFixedSwitch}=require("./pvpoke_b06_switch_comparison.js");
try {
  // Local stdin only. The HTTP gateway supplies a normalized trusted fixture.
  const input=Buffer.alloc(8193); let size=0, n;
  while(size<input.length && (n=fs.readSync(0,input,size,input.length-size))>0)size+=n;
  if(size===input.length)throw Error("input too large");
  const {handoff,gamemasterPath,stage,selected}=JSON.parse(input.subarray(0,size));
  process.stdout.write(JSON.stringify(compareFixedSwitch({handoff,gamemasterPath,stage,selected})));
} catch {
  process.exitCode=1;
}
