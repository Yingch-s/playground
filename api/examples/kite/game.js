function createGame(){
  let phase='ready', score=0, dragging=false, startY=0, shift=0, time=0, endTime=0;
  const baseY=263, kx=652;
  function step(dt){time+=dt;}
  function event(e){
    if(phase==='won'||phase==='lost')return;
    if(e.type==='down'){
      if(dragging||!(e.x>=0&&e.x<960&&e.y>=0&&e.y<540))return;
      dragging=true;
      startY=e.y;
      shift=0;
      phase='playing';
    }else if(dragging&&e.type==='move'){
      if(Number.isFinite(e.y))shift=e.y-startY;
    }else if(dragging&&e.type==='up'){
      dragging=false;
      if(Number.isFinite(e.y)){
        shift=e.y-startY;
        if(shift < -100){
          phase='won';
          score=1;
          endTime=time;
          return;
        }
        if(shift > 100){
          phase='lost';
          endTime=time;
          return;
        }
      }
      shift=0;
    }
  }
  function state(){
    return {phase,score,wind:'向右',dragging,kiteY:baseY+shift};
  }
  function fill(c,color,shape){
    c.beginPath();shape(c);c.fillStyle=color;c.fill();
  }
  function line(c,color,width,shape){
    c.beginPath();shape(c);c.strokeStyle=color;c.lineWidth=width;c.stroke();
  }
  function box(c,x,y,w,h,r,color){
    fill(c,color,p=>p.roundRect(x,y,w,h,r));
  }
  function text(c,s,x,y,size,color){
    c.fillStyle=color;c.font=`700 ${size}px sans-serif`;
    c.textBaseline='middle';c.fillText(s,x,y);
  }
  function cloud(c,x,y,s,a){
    c.save();c.translate(x,y);c.scale(s,s);c.globalAlpha=a;
    fill(c,'#fff8e3',p=>{
      p.moveTo(-90,12);p.bezierCurveTo(-120,9,-108,-6,-85,-7);
      p.bezierCurveTo(-78,-29,-40,-36,-18,-22);
      p.bezierCurveTo(0,-61,64,-55,73,-22);
      p.bezierCurveTo(116,-24,142,4,111,12);
      p.bezierCurveTo(68,19,-51,18,-90,12);
    });
    line(c,'#fffbef',2,p=>{p.moveTo(-59,23);p.quadraticCurveTo(11,31,96,22);});
    c.restore();
  }
  function field(c){
    const sky=c.createLinearGradient(0,0,82,494);
    sky.addColorStop(0,'#247e9e');sky.addColorStop(.55,'#78c9cd');sky.addColorStop(1,'#f6e7bc');
    c.fillStyle=sky;c.fillRect(0,0,960,540);
    const halo=c.createRadialGradient(796,157,15,796,157,138);
    halo.addColorStop(0,'rgba(255,244,203,.75)');halo.addColorStop(1,'rgba(255,244,203,0)');
    fill(c,halo,p=>p.arc(796,157,138,0,Math.PI*2));
    fill(c,'#fff1c5',p=>p.arc(796,157,33,0,Math.PI*2));
    cloud(c,196+Math.sin(time*.20)*12,149,.71,.50);
    cloud(c,470+Math.sin(time*.15)*14,221,.53,.49);
    cloud(c,847+Math.sin(time*.18)*15,254,.82,.61);
    cloud(c,75+Math.sin(time*.14)*9,274,.49,.37);
    for(let i=0;i<6;i++){
      const x=425+i*87+Math.sin(time*.6+i*.8)*24;
      const y=119+(i*47)%206;
      line(c,'rgba(255,252,229,.43)',1.4,p=>{
        p.moveTo(x,y);p.bezierCurveTo(x+17,y-5,x+30,y+3,x+50,y-1);
      });
    }
    fill(c,'#81aca5',p=>{
      p.moveTo(0,351);p.bezierCurveTo(121,337,192,252,270,286);
      p.bezierCurveTo(324,309,345,326,404,307);
      p.bezierCurveTo(467,283,494,260,548,285);
      p.bezierCurveTo(661,355,704,285,776,285);
      p.bezierCurveTo(835,282,910,318,960,303);
      p.lineTo(960,540);p.lineTo(0,540);
    });
    fill(c,'#b0bf9b',p=>{
      p.moveTo(0,374);p.bezierCurveTo(173,396,206,303,339,333);
      p.bezierCurveTo(466,365,537,358,644,318);
      p.bezierCurveTo(767,279,852,374,960,331);
      p.lineTo(960,540);p.lineTo(0,540);
    });
    const meadow=c.createLinearGradient(0,345,0,540);
    meadow.addColorStop(0,'#f4e4ba');meadow.addColorStop(1,'#b8b681');
    fill(c,meadow,p=>{
      p.moveTo(0,397);p.bezierCurveTo(162,346,233,355,374,392);
      p.bezierCurveTo(563,447,710,317,960,367);
      p.lineTo(960,540);p.lineTo(0,540);
    });
    fill(c,'#e9d2a1',p=>{
      p.moveTo(379,540);p.bezierCurveTo(419,493,554,472,612,440);
      p.bezierCurveTo(665,410,620,402,577,401);
      p.bezierCurveTo(648,396,707,412,651,448);
      p.bezierCurveTo(605,478,533,512,523,540);
    });
    for(let i=0;i<65;i++){
      const x=(i*137)%960, y=396+(i*61)%126;
      line(c,i%4===0?'#fcf1cc':'rgba(86,112,72,.33)',1.6,p=>{
        p.moveTo(x,y);p.quadraticCurveTo(x+4,y-3,x+9+i%8,y-4);
      });
    }
    fill(c,'#436751',p=>{
      p.moveTo(0,490);p.bezierCurveTo(170,528,279,508,390,531);
      p.bezierCurveTo(531,557,688,503,960,471);
      p.lineTo(960,540);p.lineTo(0,540);
    });
    fill(c,'#244f47',p=>{
      p.moveTo(0,519);p.bezierCurveTo(148,507,204,548,411,537);
      p.bezierCurveTo(632,536,807,500,960,517);
      p.lineTo(960,540);p.lineTo(0,540);
    });
    for(let i=0;i<50;i++){
      const x=(i*157)%970-6, y=536-(x>775?i%4*8:i%3*5), h=12+(i*17)%45;
      const tilt=15+Math.sin(time*1.6+i*.33)*6;
      fill(c,i%3===0?'#53765c':'#315b4c',p=>{
        p.moveTo(x-3,y);p.quadraticCurveTo(x-4,y-h*.62,x+tilt,y-h);
        p.quadraticCurveTo(x+2,y-h*.43,x+4,y);
      });
      if(i%7===0)fill(c,'#f5d590',p=>p.ellipse(x+tilt,y-h,5,2.5,-.51,0,Math.PI*2));
    }
  }
  function kite(c){
    const terminal=phase==='won'||phase==='lost';
    const age=terminal?time-endTime:0;
    const ease=1-Math.exp(-age*2.3);
    const y0=baseY+shift;
    const x=kx+(phase==='won'?ease*35:phase==='lost'?ease*22:0);
    const y=phase==='won'?y0+(126-y0)*ease:phase==='lost'?y0+(451-y0)*ease:y0;
    const angle=.13+Math.sin(time*2)*.042+(phase==='lost'?ease*.96:0);
    const anchorX=485,anchorY=533;
    line(c,'rgba(49,75,66,.65)',1.5,p=>{
      p.moveTo(anchorX,anchorY);
      p.bezierCurveTo(anchorX+66,anchorY-62,x-106,y+39,x,y+9);
    });
    c.save();c.translate(x,y);c.rotate(angle);
    const t=time*4;
    const tailColor=c.createLinearGradient(0,0,189,0);
    tailColor.addColorStop(0,'#a93439');tailColor.addColorStop(.47,'#d4614b');tailColor.addColorStop(1,'#f7c27c');
    const wave=u=>12*Math.sin(t-u*.049)*(u/190);
    fill(c,tailColor,p=>{
      p.moveTo(5,78);
      for(let u=10;u<=190;u+=10)p.lineTo(5+u,78-u*.28+wave(u)-u*.031);
      p.lineTo(182,78-177*.28+wave(177));
      for(let u=190;u>=0;u-=10)p.lineTo(5+u,78-u*.28+wave(u)+u*.031+3);
    });
    for(let i=0;i<3;i++){
      const u=46+i*45, yy=78-u*.28+wave(u);
      fill(c,'#f5d796',p=>{
        p.moveTo(u+7,yy);p.quadraticCurveTo(u-9,yy-19,u+1,yy-16);
        p.quadraticCurveTo(u+10,yy-12,u+7,yy);
        p.quadraticCurveTo(u+24,yy+9,u+17,yy+13);
        p.quadraticCurveTo(u+9,yy+15,u+7,yy);
      });
    }
    const paper=c.createLinearGradient(-70,-52,64,45);
    paper.addColorStop(0,'#ff9565');paper.addColorStop(.58,'#e44a3e');paper.addColorStop(1,'#982f3c');
    fill(c,paper,p=>{
      p.moveTo(0,-65);p.quadraticCurveTo(37,-48,71,-9);
      p.quadraticCurveTo(34,17,5,82);p.quadraticCurveTo(-28,26,-70,-2);
      p.quadraticCurveTo(-40,-41,0,-65);
    });
    fill(c,'rgba(106,27,54,.28)',p=>{
      p.moveTo(0,-65);p.quadraticCurveTo(14,0,5,82);
      p.quadraticCurveTo(34,17,71,-9);p.quadraticCurveTo(37,-48,0,-65);
    });
    line(c,'#ffcf92',2,p=>{
      p.moveTo(0,-58);p.quadraticCurveTo(34,-41,62,-9);
      p.quadraticCurveTo(29,17,5,69);p.quadraticCurveTo(-25,23,-61,-3);
      p.quadraticCurveTo(-32,-39,0,-58);p.closePath();
    });
    line(c,'rgba(255,221,169,.64)',1.3,p=>{
      p.moveTo(-61,-3);p.quadraticCurveTo(-2,-41,62,-9);
      p.moveTo(0,-58);p.quadraticCurveTo(8,1,5,69);
    });
    fill(c,'#ffe0a1',p=>{
      p.moveTo(1,-25);p.quadraticCurveTo(8,-8,25,0);
      p.quadraticCurveTo(8,7,2,25);p.quadraticCurveTo(-6,8,-25,1);
      p.quadraticCurveTo(-8,-6,1,-25);
    });
    fill(c,'#c74442',p=>p.arc(1,0,5,0,Math.PI*2));
    c.restore();
    fill(c,'#66493a',p=>p.ellipse(anchorX,anchorY-3,14,7,-.35,0,Math.PI*2));
    line(c,'#e3ae75',2,p=>{p.moveTo(478,531);p.lineTo(491,527);p.moveTo(481,534);p.lineTo(493,530);});
    if(phase==='won'&&age<1.15){
      c.save();c.globalAlpha=1-age/1.15;
      for(let i=0;i<12;i++){
        const a=i*Math.PI/6, r=84+age*(35+i%3*22);
        const sx=x+Math.cos(a)*r, sy=y+Math.sin(a)*r*.78;
        fill(c,i%3===0?'#ffd380':'#fff4cf',p=>{
          p.moveTo(sx,sy-6);p.lineTo(sx+3,sy);p.lineTo(sx,sy+6);p.lineTo(sx-3,sy);
        });
      }
      c.restore();
    }
  }
  function arrow(c,x,y,dir,color){
    c.save();c.translate(x,y);c.rotate(dir);
    line(c,color,2.8,p=>{p.moveTo(-14,0);p.lineTo(13,0);p.moveTo(4,-8);p.lineTo(13,0);p.lineTo(4,8);});
    c.restore();
  }
  function ui(c){
    c.lineCap='round';c.lineJoin='round';
    box(c,30,23,211,63,19,'#124852');
    fill(c,'#ffbf83',p=>{
      p.moveTo(61,36);p.lineTo(75,50);p.lineTo(60,69);p.lineTo(48,51);
    });
    line(c,'#fff0c9',1.2,p=>{p.moveTo(61,37);p.lineTo(60,68);p.quadraticCurveTo(65,73,72,69);});
    text(c,'放风筝',88,55,36,'#fff3d4');
    box(c,607,23,123,60,19,'#124852');
    text(c,score+' 分',635,54,30,'#fff3d4');
    box(c,742,23,188,60,19,'#124852');
    text(c,'风向：向右',756,54,24,'#fff3d4');
    arrow(c,901,54,0,'#ffc17e');
    const terminal=phase==='won'||phase==='lost';
    if(terminal){
      const win=phase==='won';
      box(c,36,190,348,239,29,'rgba(19,65,64,.26)');
      box(c,30,181,348,239,29,'#fff2d4');
      line(c,win?'#6e9f87':'#cb8b64',2,p=>p.roundRect(39,190,330,221,22));
      text(c,win?'风筝飞起来了！':'风筝落下来了',58,234,34,'#184e50');
      text(c,win?'放飞成功，得 1 分':'本局得 0 分',60,285,25,'#785444');
      box(c,58,324,222,57,15,'#20555b');
      text(c,'点击重玩',78,353,26,'#fff2d4');
      arrow(c,252,353,0,'#ffc17e');
    }else{
      box(c,34,210,336,181,23,'rgba(30,69,62,.16)');
      box(c,30,204,336,181,23,'#fff2d4');
      box(c,48,224,48,48,14,'#dce9cf');
      arrow(c,72,248,-Math.PI/2,'#20555b');
      text(c,'上滑放飞',108,249,34,'#184e50');
      text(c,'上滑超过100像素松手',49,299,24,'#184e50');
      text(c,'下滑超过100像素坠落',49,348,24,'#785444');
      if(dragging){
        const good=shift < -100, bad=shift > 100;
        const color=good?'#175d53':bad?'#923e38':'#20555b';
        box(c,30,397,336,52,16,color);
        const label=good?'松手即可放飞':bad?'松手将会坠落':'拖动中 · 松手判定';
        text(c,label,48,423,24,'#fff2d4');
        const progress=Math.min(1,Math.abs(shift)/101);
        if(progress>0)box(c,48,443,300*progress,3,1.5,'#ffc17e');
      }else{
        box(c,30,397,336,52,16,'#20555b');
        text(c,'任意处触滑或鼠标拖动',48,423,24,'#fff2d4');
      }
    }
  }
  function draw(c){
    c.save();
    c.lineCap='round';c.lineJoin='round';
    field(c);kite(c);ui(c);
    c.restore();
  }
  return {step,draw,event,state};
}