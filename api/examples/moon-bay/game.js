function createGame(){
  const W=960,H=540,Y=350,START=180,MAX=120,LO=45,HI=75,LEFT=405,RIGHT=555,DURATION=60;
  let phase='ready',score=0,owner=null,held=false,chargeFrames=0,slideFrames=0,boatX=START,time=0;
  const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
  function step(dt){
    time=(time+dt)%600;
    if(phase!=='playing')return;
    if(held){
      chargeFrames=Math.min(MAX,chargeFrames+1);
      return;
    }
    slideFrames++;
    const u=slideFrames/DURATION;
    boatX=START+5*chargeFrames*u*u*(3-2*u);
    if(slideFrames===DURATION){
      boatX=START+5*chargeFrames;
      const docked=chargeFrames>=LO&&chargeFrames<=HI;
      score=docked?3:0;
      phase=docked?'won':'lost';
    }
  }
  function event(e){
    const space=e.code==='Space';
    const pointer=e.pointerId??e.id??null;
    if(phase==='ready'){
      if(e.type==='keydown'&&space&&!e.repeat){
        owner={type:'key'};
      }else if(e.type==='down'&&e.x>=0&&e.x<=959&&e.y>=0&&e.y<=539){
        owner={type:'pointer',id:pointer};
      }else return;
      phase='playing';
      held=true;
    }else if(phase==='playing'&&held){
      if((owner.type==='key'&&e.type==='keyup'&&space)||
         (owner.type==='pointer'&&e.type==='up'&&owner.id===pointer)){
        held=false;
        owner=null;
      }
    }
  }
  function state(){
    return {phase,score,chargeFrames,slideFrames,boatX,boatY:Y,held,
      maxChargeFrames:MAX,targetMin:LO,targetMax:HI,dockLeft:LEFT,dockRight:RIGHT};
  }
  function grad(c,x,y,x2,y2,a,b,d){
    const g=c.createLinearGradient(x,y,x2,y2);
    g.addColorStop(0,a);g.addColorStop(d?.[0]??1,b);
    if(d)g.addColorStop(1,d[1]);
    return g;
  }
  function oval(c,x,y,rx,ry,color){
    c.fillStyle=color;c.beginPath();c.ellipse(x,y,rx,ry,0,0,Math.PI*2);c.fill();
  }
  function box(c,x,y,w,h,r,fill,stroke){
    c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=fill;c.fill();
    if(stroke){c.strokeStyle=stroke;c.lineWidth=1;c.stroke();}
  }
  function text(c,s,x,y,size,color,align='left',weight=750){
    c.font=`${weight} ${size}px system-ui, sans-serif`;
    c.textAlign=align;c.textBaseline='middle';c.fillStyle=color;c.fillText(s,x,y);
  }
  function sky(c){
    c.fillStyle=grad(c,0,0,0,294,'#090e26','#172b50',[.65,'#354669']);
    c.fillRect(0,0,W,300);
    const halo=c.createRadialGradient(754,106,4,754,106,110);
    halo.addColorStop(0,'#fff0bf2b');halo.addColorStop(1,'#fff0bf00');
    oval(c,754,106,110,110,halo);
    for(let i=0;i<105;i++){
      const x=(i*193+47)%953,y=(i*i*41+i*7+13)%237;
      c.globalAlpha=.23+.37*(.5+.5*Math.sin(i*7+time*(i%3+1)*.52));
      oval(c,x,y,i%13===0?1.65:.8,i%13===0?1.65:.8,'#d7fcff');
    }
    c.globalAlpha=1;
    for(let i=0;i<5;i++){
      const y=135+i*10,w=Math.sin(time*.44+i*.63)*13;
      const g=grad(c,0,y-63,0,y+71,'#296a9800','#5fffc252',[.66,'#49f5ae00']);
      c.beginPath();c.moveTo(-40,y+49);
      c.bezierCurveTo(130,y+14+w,236,y-98+w,407,y-21);
      c.bezierCurveTo(550,y+56-w,695,y+21,987,y-91+w);
      c.bezierCurveTo(744,y+66,590,y+91,409,y+4);
      c.bezierCurveTo(244,y-49+w,146,y+63,-40,y+64);
      c.fillStyle=g;c.fill();
    }
    c.beginPath();
    c.moveTo(769,71);c.bezierCurveTo(729,68,710,120,742,141);
    c.bezierCurveTo(761,153,784,143,793,127);
    c.bezierCurveTo(759,139,738,101,769,71);
    c.fillStyle=grad(c,730,76,774,145,'#fff9d9','#f6d3a0');c.fill();
    c.beginPath();c.moveTo(802,81);c.quadraticCurveTo(803,87,810,89);
    c.quadraticCurveTo(803,90,802,97);c.quadraticCurveTo(801,90,794,89);
    c.quadraticCurveTo(801,87,802,81);c.fillStyle='#fff4d0';c.fill();

    c.beginPath();c.moveTo(0,249);
    c.bezierCurveTo(60,227,114,217,160,230);
    c.bezierCurveTo(202,222,226,187,277,202);
    c.bezierCurveTo(318,181,331,205,372,225);
    c.bezierCurveTo(430,252,486,242,531,236);
    c.bezierCurveTo(603,219,646,187,701,211);
    c.bezierCurveTo(762,204,796,244,842,225);
    c.bezierCurveTo(884,214,905,193,960,204);
    c.lineTo(960,285);c.lineTo(0,285);c.closePath();
    c.fillStyle=grad(c,0,188,0,284,'#263858','#111f38');c.fill();
    c.beginPath();c.moveTo(0,222);c.bezierCurveTo(64,214,85,247,141,251);
    c.bezierCurveTo(177,251,210,265,268,270);
    c.bezierCurveTo(148,279,70,281,0,282);c.closePath();
    c.moveTo(960,227);c.bezierCurveTo(917,221,893,247,854,248);
    c.bezierCurveTo(823,248,802,264,778,269);
    c.bezierCurveTo(852,276,921,270,960,281);c.closePath();
    c.fillStyle='#111d34';c.fill();
    for(let i=0;i<16;i++){
      const x=i<9?16+i*21:812+(i-9)*22;
      const y=i<9?257+i*1.19:267-(i-9)*1.46;
      oval(c,x,y,1.4,1.2,i%3?'#cf9b70':'#ffde9e');
    }
  }
  function water(c){
    c.fillStyle=grad(c,0,278,0,H,'#263e61','#081326',[.46,'#142d49']);
    c.fillRect(0,278,W,H-278);
    c.fillStyle='#7ba6bd39';c.fillRect(0,278,W,1);
    for(let i=0;i<116;i++){
      const p=((i*67)%113)/113,y=281+p*p*251;
      const x=(i*149+17)%1004-22+Math.sin(time*.75+i)*7*p;
      const w=4+(i%11)*1.7+p*31;
      c.fillStyle=i%7===0?'#72dec52d':i%3===0?'#9abbd22e':'#7197ba21';
      c.fillRect(x,y,w,1+p*.5);
    }
    for(let i=0;i<33;i++){
      const p=i/32,y=282+p*141,w=7+(i%7)*3+p*40;
      const x=752+Math.sin(i*2.8+time*1.3)*(12+p*41)+p*10;
      c.globalAlpha=(1-p*.83)*(.27+.25*Math.sin(i*4+time*1.5)**2);
      oval(c,x,y,w/2,.65+p*.63,'#ffe4aa');
    }
    c.globalAlpha=1;
  }
  function berth(c){
    const won=phase==='won', edge=won?'#9fffd4':'#ffcf8d';
    box(c,LEFT,338,RIGHT-LEFT,24,7,won?'#6dfcc324':'#efc47c20');
    c.strokeStyle=edge;c.globalAlpha=.64;c.lineWidth=1.5;
    c.setLineDash([4,6]);c.beginPath();c.moveTo(LEFT,357);c.lineTo(RIGHT,357);c.stroke();
    c.setLineDash([]);c.globalAlpha=1;
    for(let i=0;i<2;i++){
      const x=i?RIGHT:LEFT,y=327+Math.sin(time*2+i*1.6)*1.8;
      oval(c,x,y+18,15,3.3,'#edb96826');
      oval(c,x,y+19,8,1.2,'#ffe8ad70');
      const glow=c.createRadialGradient(x,y-11,1,x,y-11,24);
      glow.addColorStop(0,'#ffd48a7a');glow.addColorStop(1,'#ffd48a00');
      oval(c,x,y-11,24,24,glow);
      c.beginPath();c.moveTo(x-9,y+5);c.quadraticCurveTo(x,y,x+9,y+5);
      c.lineTo(x+6,y+11);c.quadraticCurveTo(x,y+14,x-6,y+11);c.closePath();
      c.fillStyle=grad(c,x,y+3,x,y+13,'#ffdc93','#b96335');c.fill();
      c.fillStyle='#de9250';c.fillRect(x-2,y-12,4,17);
      box(c,x-4,y-15,8,6,2,'#fff1b2');
      c.strokeStyle=edge;c.lineWidth=1;c.beginPath();c.moveTo(x,343);c.lineTo(x,362);c.stroke();
    }
  }
  function boat(c){
    const moving=phase==='playing'&&!held;
    const wake=moving?Math.sin(Math.PI*slideFrames/60)*chargeFrames/120:0;
    const bob=(phase==='ready'||held)?Math.sin(time*2.1)*1.3:0;
    c.save();c.translate(boatX,Y+bob);
    if(wake>0){
      c.strokeStyle=`rgba(153,237,230,${.18+wake*.55})`;
      c.lineWidth=1.3;
      for(let i=0;i<3;i++){
        const w=26+wake*(101-i*19);
        c.beginPath();c.moveTo(-12,5+i*3);c.quadraticCurveTo(-w*.52,4+i*5,-w,9+i*4);c.stroke();
      }
    }
    oval(c,0,8,33,4,'#060e1d87');
    oval(c,5,12,23,1.1,'#96d1d78c');
    c.lineCap='round';
    c.strokeStyle='#c59a74';c.lineWidth=2.5;
    c.beginPath();c.moveTo(-3,-63);c.lineTo(-3,-3);c.stroke();
    c.beginPath();c.moveTo(-1,-64);c.quadraticCurveTo(7,-69,18,-65);
    c.quadraticCurveTo(11,-60,-1,-60);c.closePath();c.fillStyle='#ffb67c';c.fill();
    c.beginPath();c.moveTo(-6,-58);c.quadraticCurveTo(-17,-28,-32,-13);
    c.quadraticCurveTo(-17,-9,-6,-12);c.closePath();
    c.fillStyle=grad(c,-32,-20,-6,-25,'#e2ffff','#92bcbf');c.fill();
    c.beginPath();c.moveTo(0,-58);c.quadraticCurveTo(24,-41,28,-13);
    c.quadraticCurveTo(14,-7,0,-10);c.closePath();
    c.fillStyle=grad(c,1,-39,28,-9,'#fffae7','#c5b18c');c.fill();
    c.beginPath();c.moveTo(3,-47);c.quadraticCurveTo(13,-30,16,-12);
    c.strokeStyle='#a8885d60';c.lineWidth=1;c.stroke();
    c.beginPath();c.moveTo(-32,-6);c.quadraticCurveTo(-1,-2,34,-9);
    c.quadraticCurveTo(28,0,18,5);c.quadraticCurveTo(-1,9,-24,4);c.closePath();
    c.fillStyle=grad(c,0,-8,0,7,'#e8ac76','#85463c');c.fill();
    c.beginPath();c.moveTo(-30,-5);c.quadraticCurveTo(-1,0,32,-8);
    c.strokeStyle='#ffe8ad';c.lineWidth=1.6;c.stroke();
    c.restore();
  }
  function foreground(c){
    c.beginPath();c.moveTo(0,402);c.bezierCurveTo(23,398,31,423,46,426);
    c.bezierCurveTo(83,427,106,477,171,491);c.quadraticCurveTo(207,502,228,540);
    c.lineTo(0,540);c.closePath();
    c.moveTo(960,386);c.bezierCurveTo(924,391,932,424,904,432);
    c.bezierCurveTo(867,440,877,470,830,485);c.quadraticCurveTo(797,501,778,540);
    c.lineTo(960,540);c.closePath();
    c.fillStyle=grad(c,0,398,0,540,'#101f33','#060c1b');c.fill();
    for(let i=0;i<22;i++){
      const side=i<11?1:-1,j=i%11,b=side===1?13+j*9:947-j*9,y=438+j*4.7;
      const h=22+(i*17)%43,bend=side*(5+(i%5)*4)+Math.sin(time*1.6+i)*3;
      c.beginPath();c.moveTo(b-2,y);
      c.quadraticCurveTo(b+bend*.26,y-h*.65,b+bend,y-h);
      c.quadraticCurveTo(b+bend*.48+4,y-h*.53,b+2,y);c.closePath();
      c.fillStyle=i%3?'#091425':'#192a3c';c.fill();
    }
  }
  function hud(c){
    text(c,'月湾靠岸',44,48,38,'#fff3d8');
    c.fillStyle='#83e1bd';c.fillRect(45,78,30,2);
    text(c,'停在两只浮标之间',86,80,24,'#cde3e7');
    box(c,803,29,113,43,13,'#0a152bdc','#8caec05c');
    text(c,'得分 '+score,859,51,24,'#fff3d8','center');
    box(c,110,407,740,111,18,'#0a162a','#425e72');
    const ending=phase==='won'||phase==='lost';
    const label=phase==='ready'?'按住蓄力 · 仅一次':held?'松手滑行':ending?'本次蓄力':'滑行中';
    text(c,label,134,434,24,'#f0f6f4');
    text(c,chargeFrames+' / 120 帧',826,434,24,'#f0f6f4','right');
    const x=134,y=455,w=692,h=14,a=x+w*LO/MAX,b=x+w*HI/MAX,f=x+w*chargeFrames/MAX;
    box(c,x,y,w,h,7,'#263b52');
    box(c,a,y-2,b-a,h+4,4,'#2c685e');
    if(chargeFrames>0)box(c,x,y,f-x,h,Math.min(7,(f-x)/2),
      grad(c,x,0,x+w,0,'#90e1eb','#ffd29b',[.51,'#aaffd1']));
    c.fillStyle='#acffdb';c.fillRect(a,y-3,2,h+6);c.fillRect(b-1,y-3,2,h+6);
    const marker=clamp(f,x+2,x+w-2);
    box(c,marker-2,y-3,4,h+6,2,'#fff7dd');
    text(c,'鼠标 / 触屏 / 空格',134,493,24,'#a9c2d2');
    text(c,`目标：${LO}–${HI}帧`,826,493,24,'#aaffd1','right');
  }
  function result(c){
    const win=phase==='won',accent=win?'#aaffd1':'#ffd1a0';
    box(c,285,116,390,151,20,'#0a152bed',win?'#79dfb9':'#d8a17e');
    c.fillStyle=accent;c.fillRect(457,126,46,2);
    text(c,win?'靠岸成功':'靠岸失败',480,155,36,accent,'center');
    text(c,win?'船已停在两只浮标之间':chargeFrames<LO?'蓄力太短，未到泊位':'蓄力太长，越过泊位',480,197,24,'#eaf3f1','center');
    box(c,399,218,162,36,12,win?'#20483f':'#493230');
    text(c,'点击重玩',480,237,24,'#fff3d8','center');
  }
  function draw(c){
    sky(c);water(c);berth(c);boat(c);foreground(c);hud(c);
    if(phase==='won'||phase==='lost')result(c);
  }
  return {step,draw,event,state};
}