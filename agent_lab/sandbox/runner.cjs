"use strict";
// This process only receives the candidate, public engine and a fixed test script, over stdin.
const {chromium}=require("playwright-core");
const http=require("node:http");
const fs=require("node:fs");
const crypto=require("node:crypto");
const observeText=require("./observe.cjs");
const request=JSON.parse(fs.readFileSync(0,"utf8"));
if(typeof request.scan==="string"){
  // Parse only. The original candidate is never evaluated here or rewritten for the browser.
  const {parse}=require("acorn");
  const source=request.scan, parts=[];
  let pos=0,code=null;
  try{
    parse(source,{ecmaVersion:"latest",sourceType:"script",onComment:(_block,_text,start,end)=>{
      parts.push(source.slice(pos,start)," ");
      pos=end;
    }});
    code=parts.join("")+source.slice(pos);
  }catch(e){ /* On a parse error the existing block stands. */ }
  process.stdout.write(JSON.stringify({code,source_hash:crypto.createHash("sha256").update(source).digest("hex")}));
  return;
}
const {files,desktop,touch}=request;
const out={issues:[], observations:[], shots:{}, ready:0, resources:[], textBoxes:{}, driverErrors:[]};
function issue(msg){
  if(out.issues.length<12) out.issues.push(String(msg).replace(/http:\/\/127\.0\.0\.1:\d+/g,"").slice(0,230));
}
let origin;
const host='<style>*{margin:0}iframe{display:block;width:100vw;height:100vh;border:none}</style>'+
  '<script>window.events=[];addEventListener("message",e=>{if(e.source===frames[0]&&e.origin==="null"&&e.data?.channel==="playground-v1") events.push(e.data.type)})</script>'+
  '<iframe sandbox="allow-scripts" src="/index.html"></iframe>';
const server=http.createServer((req,res)=>{
  const name=req.url.slice(1);
  if(!name){res.writeHead(200,{"Content-Type":"text/html"});res.end(host);return;}
  if(!Object.hasOwn(files,name)){res.writeHead(404);res.end();return;}
  if(!out.resources.includes(name))out.resources.push(name);
  res.writeHead(200,{
    "Access-Control-Allow-Origin":"*",
    "Content-Type":name.endsWith(".png")?"image/png":name.endsWith("js")?"application/javascript;charset=utf-8":"text/html;charset=utf-8",
    "Content-Security-Policy":"default-src 'none'; sandbox allow-scripts; base-uri 'none'; form-action 'none'; script-src "+origin+"; img-src "+origin+" data: blob:; style-src 'unsafe-inline'",
    "X-Content-Type-Options":"nosniff","Cache-Control":"no-store"
  });
  res.end(name.endsWith(".png")?Buffer.from(files[name],"base64"):files[name]);
});
function same(actual,expected){
  if(Array.isArray(expected))return Number.isFinite(actual)&&actual>=expected[0]&&actual<=expected[1];
  return expected===actual;
}
async function test(browser, mode, actions){
  const mobile=mode==="touch", fixed=mode!=="live";
  const size=mobile?{width:640,height:360}:{width:960,height:540};
  const context=await browser.newContext({viewport:size,hasTouch:mobile,serviceWorkers:"block"});
  await context.addInitScript(observeText);
  if(fixed)await context.addInitScript(()=>{
    if(window===window.top)return;
    window.__labClock={};
    const proto=CanvasRenderingContext2D.prototype,orig=proto.drawImage;
    proto.drawImage=function(img,...args){
      const ret=orig.call(this,img,...args);
      if(img?.id==="art" && this.globalAlpha>0.1 && img.naturalWidth>0){
        const [x,y,w,h]=args.slice(-4);
        if(w>=16&&h>=16&&x<960&&y<540&&x+w>0&&y+h>0) window.__labClock.used=true;
      }
      return ret;
    };
  });
  const page=await context.newPage();
  page.setDefaultTimeout(5000);
  page.on("pageerror",e=>issue(mode+" JS "+e.message));
  page.on("console",e=>{if(e.type()==="error")issue(mode+" console "+e.text())});
  page.on("response",r=>{if(!r.ok())issue(mode+" resource "+r.status())});
  await context.route("**/*",route=>{
    if(!route.request().url().startsWith(origin+"/")){issue("forbidden network");return route.abort();}
    return route.continue();
  });
  const loadStart=performance.now();
  await page.goto(origin+"/");
  await page.waitForFunction(()=>events.includes("ready")||events.includes("error"));
  const frame=page.frames()[1];
  if (!frame || !await page.evaluate(()=>events.includes("ready")))throw Error("no ready");
  out.ready++;
  (out.readyMs??={})[mode]=Math.round(performance.now()-loadStart);
  if(mode==="desktop")out.spriteDrawn=await frame.evaluate(()=>!!window.__labClock.used);
  const capture=async label=>{
    await frame.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r(1)))));
    out.textBoxes[label]=await frame.evaluate(()=>window.__layoutSample?.()??[]);
    const bytes=await page.screenshot({type:"png",timeout:3500});
    out.shots[label]=bytes.toString("base64");
  };
  if(!fixed){
    await page.waitForTimeout(400);
    await capture("live");
    await context.close();
    return;
  }
  const cdp=mobile?await context.newCDPSession(page):null;
  const send=(type,points)=>cdp.send("Input.dispatchTouchEvent",{type,touchPoints:points});
  const advance=n=>frame.evaluate(t=>window.__labClock.advance(t),n);
  let endpoint;
  const ptr=async(type,x,y)=>{
    if(type!=="up")endpoint={x,y};
    const p={x:x*size.width/960,y:y*size.height/540};
    if(type==="move"){
      if(mobile)await send("touchMove",[p]);
      else await page.mouse.move(p.x,p.y);
      return;
    }
    if(type!=="up"){
      if(mobile)await send("touchStart",[p]);
      else{await page.mouse.move(p.x,p.y);await page.mouse.down();}
    }
    if(type!=="down"){
      if(mobile)await send("touchEnd",[]);
      else await page.mouse.up();
    }
    await frame.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>r(1))));
    const observed=await frame.evaluate(()=>window.__labClock.pointer);
    if(!observed || observed.type!==(type==="down"?"down":"up") ||
       Math.abs(observed.x-endpoint.x)>.001 || Math.abs(observed.y-endpoint.y)>.001){
      out.driverErrors.push(mode+" pointer delivery mismatch");
      throw Error("input calibration");
    }
  };
  // Route the first intentional keystroke into the iframe, like focusing a game before play.
  // Never click the board for focus, as the first click may already decide the game.
  let checkedFocus=false;
  for(const [op,a,b,x,y,n] of actions){
    if(!checkedFocus&&["hold","press","release"].includes(op)){
      checkedFocus=true;
      if(!await frame.evaluate(()=>document.hasFocus())){
        await page.locator("iframe").first().focus();
        if(!await frame.evaluate(()=>document.hasFocus())){
          out.driverErrors.push(mode+" keyboard focus mismatch");
          throw Error("input calibration");
        }
      }
    }
    if(op==="wait")await advance(a);
    if(op==="hold"||op==="press")await page.keyboard.down(a);
    if(op==="release"||op==="press")await page.keyboard.up(a);
    if(["click","up","down","move"].includes(op))await ptr(op,a,b);
    if(op==="drag"||op==="swipe"){
      await ptr("down",a,b);
      const steps=Math.min(n,24);
      let t=0;
      for(let i=1;i<=steps;i++){
        const next=Math.round(n*i/steps);
        await advance(next-t);
        await ptr("move",a+(x-a)*next/n,b+(y-b)*next/n);
        t=next;
      }
      await ptr("up");
    }
    if(op==="check"){
      const state=await frame.evaluate(()=>JSON.parse(JSON.stringify(window.__labClock.state()).slice(0,1600)));
      const sample={};
      for(const key of ["phase","score","power","boatX","lane","lights","moves"]){
        if(["number","boolean","string"].includes(typeof state[key]))sample[key]=typeof state[key]==="string"?state[key].slice(0,32):state[key];
      }
      out.observations.push({label:a,...sample});
      for(const [key,expect] of Object.entries(b))if(!same(sample[key],expect)){
        issue(a+" "+key+" expected "+JSON.stringify(expect)+" observed "+JSON.stringify(sample[key]));
      }
      await capture(a);
    }
  }
  if(await page.evaluate(()=>events.includes("error")||!events.includes("complete")))issue(mode+" completion protocol");
  await context.close();
}
(async()=>{
  await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
  origin="http://127.0.0.1:"+server.address().port;
  const browser=await chromium.launch({executablePath:"/usr/bin/chromium-headless-shell",chromiumSandbox:true,
    args:["--disable-gpu"],timeout:12000});
  out.chromium=browser.version();
  try{
    for(const [mode,actions] of [["desktop",desktop],["touch",touch],["live",[]]]){
      try{await test(browser,mode,actions);}catch(e){
        if(!out.issues.some(s=>s.startsWith(mode+" JS ")) &&
           (e.name==="TimeoutError"||/Target closed|browser has been closed|context was destroyed|Protocol error/.test(e.message))){
          out.driverErrors.push(mode+" browser unavailable");
        }
        issue(mode+" "+e.message);break;
      }
    }
  }finally{await browser.close();}
  out.source_hash=crypto.createHash("sha256").update(files["game.js"]).digest("hex");
  process.stdout.write(JSON.stringify(out));
})().catch(e=>{console.error(e.name);process.exitCode=1;}).finally(()=>server.close());
