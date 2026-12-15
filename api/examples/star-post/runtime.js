"use strict";
(() => {
  const notify = type => parent.postMessage({channel:"playground-v1", type}, "*");
  const W=960, H=540;
  const clock=window.__labClock;
  let game, ctx, tex, frame=0, remainder=0, last, sent=false;
  const reset = () => {
    game=createGame(document.getElementById("art"));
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
        input({type:key,x:(e.clientX-r.left)*W/r.width,y:(e.clientY-r.top)*H/r.height});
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
  function boot(){ new Phaser.Game({type:Phaser.CANVAS,width:W,height:H,parent:"game",backgroundColor:"#070f22",
    banner:false,audio:{noAudio:true},input:{keyboard:false,mouse:false,touch:false},
    scene:{create:init,update}}); }
  document.getElementById("art").decode().then(boot,()=>notify("error"));
})();
