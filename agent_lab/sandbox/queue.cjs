"use strict";
const fs = require("node:fs");
const {spawnSync}=require("node:child_process");
const path="/exchange/";
function poll(){
  for(const name of fs.readdirSync(path)){
    if(!/^[a-f0-9]{32}\.request$/.test(name)) continue;
    const base=path+name.slice(0,32);
    try{
      fs.renameSync(path+name,base+".run");
      if(fs.statSync(base+".run").size>10000000) throw Error("payload limit");
      const result=spawnSync(process.execPath,["/lab/runner.cjs"],{
        input:fs.readFileSync(base+".run"),maxBuffer:28000000,timeout:38000,killSignal:"SIGKILL"
      });
      fs.writeFileSync(base+".tmp",result.status===0?result.stdout:"{}");
      fs.renameSync(base+".tmp",base+".result");
      if(result.status!==0) process.exit(1);
    }catch(e){console.error("browser check unavailable");}
    finally{fs.rmSync(base+".run",{force:true});}
  }
}
setInterval(poll,350);
