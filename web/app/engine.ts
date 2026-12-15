// Only the fixed engine is fetched by the site. It executes exclusively inside the opaque iframe.
const digest="e92ddef111ba42e92d316979c732311757093688ea1810591cb7aa2858eba7a7";
const integrity="sha256-6S3e8RG6QuktMWl5xzIxF1cJNojqGBBZHLeqKFjrp6c=";
const channel="playground-engine-v1";

export function supportsEngine(m:{engine?:{sha256?:string;path?:string};files:Record<string,{sha256?:string}>}){
  return m.engine?.path==="phaser.min.js"&&m.engine.sha256===digest&&m.files["phaser.min.js"]?.sha256===digest;
}

export async function provideEngine(frame:Window,manifest:string){
  frame.postMessage({channel,type:"loading"},"*");
  try{
    const url=new URL("/engine/"+digest+"/phaser.min.js",manifest);
    const r=await fetch(url,{cache:"force-cache",credentials:"omit",redirect:"error",integrity,
      referrerPolicy:"no-referrer",signal:AbortSignal.timeout(10000)});
    if(!r.ok)throw Error("engine unavailable");
    const source=await r.text();
    frame.postMessage({channel,source},"*");
  }catch{
    frame.postMessage({channel,type:"fallback"},"*");
  }
}
