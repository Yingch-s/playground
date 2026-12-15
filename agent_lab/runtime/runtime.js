"use strict";
(() => {
  const notify = type => parent.postMessage({channel:"playground-v1", type}, "*");
  const W=960, H=540;
  // Chromium reports float32 CSS coordinates on touch devices. Preserve fractional
  // motion, removing only sub-0.0001px noise close to a logical pixel boundary.
  function logical(v) {
    const nearest=Math.round(v);
    return Math.abs(v-nearest)<0.0001 ? nearest : v;
  }
  const clock=window.__labClock;
  let game, ctx, tex, frame=0, remainder=0, last, sent=false, started=false;
  const reset = () => {
    if(started)notify("replay");
    started=false;
    game=createGame();
    remainder=0; last=null;
  };
  function input(e) {
    if ((e.type==="keydown" && e.code==="KeyR") ||
        (["won","lost"].includes(game.state().phase) &&
          (e.type==="down" || (e.type==="keydown" && e.code==="Space")))) {
      reset();
      return;
    }
    game.event(e);
    if(!started && e.type!=="move" && game.state().phase!=="ready"){
      started=true;
      notify("start");
    }
  }
  function draw(){
    ctx.save();
    ctx.clearRect(0,0,W,H);
    game.draw(ctx);
    ctx.restore();
    tex.refresh();
    const state=game.state();
    if (!["ready","playing","won","lost"].includes(state.phase) || !Number.isFinite(state.score)) {
      throw Error("state must include phase and numeric score");
    }
    if (!sent) { notify("ready"); sent=true; }
    if(last!==state.phase && ["won","lost"].includes(state.phase)) notify("complete");
    last=state.phase;
    frame++;
  }
  function init(){
    reset();
    tex=this.textures.createCanvas("board",W,H);
    ctx=tex.getContext();
    this.add.image(0,0,"board").setOrigin(0);
    const el=this.game.canvas;
    el.tabIndex=0;
    for(const [type,key] of [["pointerdown","down"],["pointermove","move"],["pointerup","up"],["pointercancel","up"]]){
      el.addEventListener(type,e=>{
        if(!e.isPrimary) return;
        if(key==="down") {el.focus();el.setPointerCapture(e.pointerId);}
        const r=el.getBoundingClientRect();
        const x=logical((e.clientX-r.left)*W/r.width);
        const y=logical((e.clientY-r.top)*H/r.height);
        if(clock)clock.pointer={type:key,x,y};
        input({type:key,x,y});
      });
    }
    for(const type of ["keydown","keyup"]) window.addEventListener(type,e=>{
      if(e.repeat||e.metaKey||e.ctrlKey||e.altKey) return;
      if(["Space","ArrowRight","ArrowLeft","ArrowDown","ArrowUp"].includes(e.code))e.preventDefault();
      input({type,code:e.code});
    });
    if(clock){
      clock.state=()=>game.state();
      clock.frame=()=>frame;
      clock.advance=n=>{for(let i=0;i<n;i++) game.step(1/60);};
    }
    draw();
  }
  function update(t,ms){
    if(!clock){
      remainder+=Math.min(ms,100);
      while(remainder>=1000/60){game.step(1/60);remainder-=1000/60;}
    }
    draw();
  }
  window.addEventListener("error",()=>notify("error"));
  window.addEventListener("unhandledrejection",()=>notify("error"));
  function engine(){
    return new Promise((resolve,reject)=>{
      const expected="6S3e8RG6QuktMWl5xzIxF1cJNojqGBBZHLeqKFjrp6c=";
      let done=false;
      const close=()=>{done=true;clearTimeout(timeout);removeEventListener("message",receive);};
      function fallback(){
        if(done)return;
        close();
        const el=document.createElement("script");
        el.onload=()=>resolve();el.onerror=reject;
        el.src="phaser.min.js";
        document.head.append(el);
      }
      async function receive(e){
        if(done||e.source!==parent||e.data?.channel!=="playground-engine-v1")return;
        if(e.data.type==="loading"){
          clearTimeout(timeout);
          timeout=setTimeout(fallback,12000);
          return;
        }
        const text=e.data.source;
        if(typeof text!=="string"||text.length>1500000||!crypto.subtle)return fallback();
        try{
          const hash=await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text));
          if(btoa(String.fromCharCode(...new Uint8Array(hash)))!==expected)return fallback();
          if(done)return;
          const el=document.createElement("script");
          el.textContent=text;
          document.head.append(el);
          if(!window.Phaser)return fallback();
          close();resolve();
        }catch{fallback();}
      }
      addEventListener("message",receive);
      let timeout=setTimeout(fallback,180);
      notify("engine");
    });
  }
  async function boot(){
    const art=document.getElementById("art");
    await Promise.all([engine(),art?.decode()]);
    new Phaser.Game({type:Phaser.CANVAS,width:W,height:H,parent:"game",backgroundColor:"#070f22",
    autoFocus:false,banner:false,audio:{noAudio:true},input:{keyboard:false,mouse:false,touch:false},
    scene:{create:init,update}});
  }
  boot().catch(()=>notify("error"));
})();
