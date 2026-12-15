function createGame(){
  let row=2,col=0,phase='ready',score=0,frame=0,swipe=null,impact=null,pulse=0;
  const held=new Set();
  const dirs={ArrowLeft:[0,-1],ArrowRight:[0,1],ArrowUp:[-1,0],ArrowDown:[1,0]};
  const bamboo=[
    [13,14,32,0],[67,-10,22,1],[134,26,14,2],[215,-13,12,3],[269,9,10,4],
    [704,-11,10,2],[755,18,14,4],[823,-14,18,1],[900,16,28,3],[950,-9,34,0]
  ];
  function terminal(){return phase==='won'||phase==='lost';}
  function walk(dr,dc){
    const r=row+dr,k=col+dc;
    if(r<0||r>2||k<0||k>2){
      impact={row:r,col:k};
      phase='lost';
      return;
    }
    row=r;col=k;pulse=1;
    if(r===1&&k===1){impact={row:r,col:k};phase='lost';}
    else if(r===0&&k===2){score=4;phase='won';}
  }
  function event(e){
    if(terminal())return;
    if(e.type==='keydown'){
      const d=dirs[e.code];
      if(!Array.isArray(d)||held.has(e.code)||e.repeat)return;
      held.add(e.code);
      phase='playing';
      walk(d[0],d[1]);
    }else if(e.type==='keyup'){
      held.delete(e.code);
    }else if(e.type==='down'){
      phase='playing';
      if(!swipe)swipe={x:e.x,y:e.y};
    }else if(e.type==='up'&&swipe){
      const dx=e.x-swipe.x,dy=e.y-swipe.y;
      swipe=null;
      if(dx*dx+dy*dy>=6400){
        if(Math.abs(dx)>=Math.abs(dy))walk(0,Math.sign(dx));
        else walk(Math.sign(dy),0);
      }
    }
  }
  function step(){
    if(terminal())return;
    frame=(frame+1)%120;
    pulse=Math.max(0,pulse-1/20);
  }
  function state(){return {phase,score,row,col};}
  function box(c,x,y,w,h,r,fill,stroke){
    c.beginPath();c.roundRect(x,y,w,h,r);
    if(fill){c.fillStyle=fill;c.fill();}
    if(stroke){c.strokeStyle=stroke;c.lineWidth=1;c.stroke();}
  }
  function oval(c,x,y,rx,ry,fill){
    c.beginPath();c.ellipse(x,y,rx,ry,0,0,Math.PI*2);
    c.fillStyle=fill;c.fill();
  }
  function line(c,x,y,a,b,color,width=1){
    c.beginPath();c.moveTo(x,y);c.lineTo(a,b);
    c.strokeStyle=color;c.lineWidth=width;c.stroke();
  }
  function label(c,text,x,y,size,color,align='left'){
    c.font=`bold ${size}px "PingFang SC","Microsoft YaHei",sans-serif`;
    c.textAlign=align;c.textBaseline='middle';c.fillStyle=color;c.fillText(text,x,y);
  }
  function leaf(c,x,y,length,angle,color){
    c.save();c.translate(x,y);c.rotate(angle);
    c.beginPath();c.moveTo(0,0);c.bezierCurveTo(length*.31,-length*.19,length*.74,-length*.12,length,0);
    c.bezierCurveTo(length*.74,length*.04,length*.34,length*.24,0,0);
    c.fillStyle=color;c.fill();c.restore();
  }
  function spray(c,x,y,scale,angle,color,sway){
    c.save();c.translate(x,y);c.rotate(angle+sway);c.scale(scale,scale);
    c.beginPath();c.moveTo(0,0);c.quadraticCurveTo(42,-9,94,17);
    c.strokeStyle=color;c.lineWidth=1.5;c.stroke();
    for(let i=0;i<5;i++){
      const a=12+i*16,b=i*i*.85;
      leaf(c,a,b,42-i*3,-.98+i*.13,color);
      leaf(c,a+6,b+2,38-i*2,.81+i*.08,color);
    }
    c.restore();
  }
  function grove(c,t){
    const sky=c.createLinearGradient(0,0,960,540);
    sky.addColorStop(0,'#102e2b');sky.addColorStop(.56,'#315e4e');sky.addColorStop(1,'#091f20');
    c.fillStyle=sky;c.fillRect(0,0,960,540);
    const fog=c.createRadialGradient(468,142,15,468,142,435);
    fog.addColorStop(0,'#c9d9a675');fog.addColorStop(1,'#8cb09c00');
    c.fillStyle=fog;c.fillRect(0,0,960,540);
    for(let i=0;i<32;i++){
      const x=i*33-30, bend=Math.sin(i*7)*43;
      c.beginPath();c.moveTo(x-bend,548);c.quadraticCurveTo(x+6,235,x+bend,-15);
      c.lineWidth=3+i%5*2;c.strokeStyle=i%3?'#153d3480':'#a2c39d40';c.stroke();
      spray(c,x+bend*.5,45+(i*61)%390,.52+(i%3)*.09,i%2?.28:2.78,'#537b625a',.07*Math.sin(t+i));
    }
    for(let i=0;i<4;i++){
      c.beginPath();c.moveTo(0,334+i*42);
      c.bezierCurveTo(236,284+i*53,661,437+i*13,960,303+i*56);
      c.lineTo(960,540);c.lineTo(0,540);c.closePath();
      c.fillStyle=['#416b545d','#234c4680','#173d39a0','#10332f'][i];c.fill();
    }
    for(let i=0;i<20;i++){
      const x=23+(i*173)%923,y=25+(i*89)%490+Math.sin(t+i)*3;
      oval(c,x,y,i%4?1:2,i%4?1:2,i%4?'#d9e6b555':'#efedb68a');
    }
    for(const [x,b,w,seed] of bamboo){
      const trunk=c.createLinearGradient(x-w,0,x+w,0);
      trunk.addColorStop(0,'#102c28');trunk.addColorStop(.47,'#315b42');trunk.addColorStop(1,'#102622');
      c.beginPath();c.moveTo(x-w*.56,550);c.quadraticCurveTo(x-w*.34,270,x+b-w*.32,-10);
      c.lineTo(x+b+w*.32,-10);c.quadraticCurveTo(x+w*.48,270,x+w*.56,550);c.closePath();
      c.fillStyle=trunk;c.fill();
      for(let j=0;j<5;j++){
        const y=49+j*112+(seed*17)%43, a=x+b*(1-y/550)**2, s=w*(.34+.2*y/550);
        c.beginPath();c.moveTo(a-s,y);c.quadraticCurveTo(a,y+6,a+s,y);
        c.lineWidth=2;c.strokeStyle='#83a27774';c.stroke();
        if(j!==2)spray(c,a,y,w>20?1.04:.74,x<480?(j%2?-.31:.27):(j%2?3.43:2.88),'#12372d',.09*Math.sin(t+seed+j));
      }
    }
    for(let i=0;i<17;i++){
      const x=i<9?i*29:735+(i-9)*31;
      leaf(c,x,550,42+(i*13)%61,-2.84+(i%8)*.36,i%3?'#091f1d':'#12392d');
    }
  }
  function board(c){
    oval(c,480,470,215,24,'#071c1c77');
    box(c,286,82,388,382,22,'#0a2628bb');
    const rim=c.createLinearGradient(298,82,656,463);
    rim.addColorStop(0,'#b0b78b');rim.addColorStop(.4,'#4c6a55');rim.addColorStop(1,'#182f2d');
    box(c,291,81,378,378,18,rim,'#a3b6947a');
    box(c,298,88,364,364,12,'#253e36');
    for(let r=0;r<3;r++)for(let k=0;k<3;k++){
      const x=300+k*120,y=90+r*120, cx=x+60,cy=y+60;
      const forbidden=r===1&&k===1, exit=r===0&&k===2;
      const stone=c.createLinearGradient(x,y,x+62,y+119);
      stone.addColorStop(0,forbidden?'#754638':exit?'#f6e6a9':(r+k)%2?'#dfd1a9':'#ede2bc');
      stone.addColorStop(1,forbidden?'#462d29':exit?'#b38b46':'#a89870');
      box(c,x+2,y+2,116,116,9,stone,'#fff1c16a');
      box(c,x+7,y+7,106,106,6,null,forbidden?'#d9826455':'#685b3c50');
      for(let j=0;j<3;j++){
        c.beginPath();c.moveTo(x+12+j*28,y+15+(j*37+r*13+k*21)%78);
        c.bezierCurveTo(x+23+j*28,y+27+(j*37+r*13+k*21)%78,x+27+j*28,y+12+(j*37+r*13+k*21)%78,x+39+j*23,y+20+(j*37+r*13+k*21)%78);
        c.strokeStyle=forbidden?'#e0a08022':'#fbf1ce51';c.lineWidth=1;c.stroke();
      }
      if(forbidden){
        c.save();c.translate(cx,cy);c.rotate(Math.PI/4);
        box(c,-31,-31,62,62,6,'#933d31','#ec9c78');c.restore();
        label(c,'禁',cx,cy+1,34,'#ffdfb9','center');
      }else if(exit){
        c.beginPath();c.moveTo(cx-40,cy+32);c.lineTo(cx-40,cy-11);
        c.bezierCurveTo(cx-40,cy-50,cx+40,cy-50,cx+40,cy-11);c.lineTo(cx+40,cy+32);
        c.lineWidth=2;c.strokeStyle='#73522e';c.stroke();
        line(c,cx-46,cy+32,cx+46,cy+32,'#73522e',2);
        label(c,'出口',cx,cy,28,'#594021','center');
      }else if(r===2&&k===0){
        c.beginPath();c.arc(cx,cy,40,0,Math.PI*2);c.strokeStyle='#546b5280';c.lineWidth=1;c.stroke();
      }else{
        leaf(c,cx-11,cy+5,24,-.6,'#777a5155');
        leaf(c,cx-9,cy+7,16,-1.5,'#777a5155');
      }
    }
  }
  function traveler(c){
    if(phase==='lost')return;
    const x=360+col*120,y=150+row*120;
    c.save();c.translate(x,y);
    if(pulse>0&&!terminal()){
      c.beginPath();c.ellipse(0,25,27+19*(1-pulse),10+11*(1-pulse),0,0,Math.PI*2);
      c.strokeStyle=`rgba(248,244,192,${pulse*.8})`;c.lineWidth=2;c.stroke();
    }
    if(phase==='won')c.translate(0,26);
    oval(c,4,27,30,10,'#3b412b54');
    line(c,24,-11,19,29,'#57422d',3);
    oval(c,-10,24,7,6,'#20362e');oval(c,10,25,7,6,'#20362e');
    const coat=c.createLinearGradient(-22,0,22,16);
    coat.addColorStop(0,'#53927e');coat.addColorStop(1,'#183e38');
    c.beginPath();c.moveTo(-11,-15);c.quadraticCurveTo(-21,-9,-24,17);
    c.quadraticCurveTo(-2,30,21,17);c.quadraticCurveTo(16,-8,9,-15);
    c.closePath();c.fillStyle=coat;c.fill();c.strokeStyle='#143b32';c.lineWidth=2;c.stroke();
    line(c,-9,-5,8,18,'#e2c08a',2);line(c,-19,13,17,15,'#d2b579',2);
    oval(c,2,-13,10,9,'#ab744a');
    c.beginPath();c.moveTo(-30,-16);c.quadraticCurveTo(-25,-22,-8,-33);
    c.quadraticCurveTo(0,-42,7,-35);c.quadraticCurveTo(24,-27,30,-17);
    c.quadraticCurveTo(7,-3,-30,-16);c.closePath();
    const straw=c.createLinearGradient(0,-37,0,-10);
    straw.addColorStop(0,'#fff0b5');straw.addColorStop(1,'#b27d41');
    c.fillStyle=straw;c.fill();c.strokeStyle='#67472b';c.lineWidth=2;c.stroke();
    for(let i=-2;i<=2;i++)line(c,i*1.8,-33,i*10,-15,'#78533266');
    c.restore();
  }
  function arrow(c,x,y,a){
    c.save();c.translate(x,y);c.rotate(a);
    box(c,-15,-15,30,30,6,'#53796976','#a5bf9b7c');
    c.beginPath();c.moveTo(-6,0);c.lineTo(7,0);c.moveTo(1,-5);c.lineTo(7,0);c.lineTo(1,5);
    c.strokeStyle='#f5e7bf';c.lineWidth=2;c.lineCap='round';c.lineJoin='round';c.stroke();c.restore();
  }
  function hud(c){
    box(c,35,53,223,200,16,'#102f2aee','#adc39c66');
    box(c,51,73,5,29,2,'#cb8058');
    label(c,'竹林小径',68,90,38,'#f3e5b8');
    line(c,55,123,237,123,'#a8c19a66');
    label(c,'绕开禁格',58,156,25,'#e0e7c9');
    label(c,'前往右上出口',58,192,25,'#e0e7c9');
    line(c,58,225,214,225,'#b1c99a48');
    leaf(c,190,230,38,-.46,'#8eac77');leaf(c,198,222,26,-1.04,'#628a68');
    box(c,718,53,207,79,16,'#102f2aee','#adc39c66');
    label(c,'得分',740,93,25,'#e0e7c9');
    label(c,String(score),898,93,38,'#f4dfa3','right');
    box(c,718,251,207,197,16,'#102f2af2','#adc39c66');
    label(c,'方向键',741,280,25,'#f3e5b8');
    arrow(c,821,318,-Math.PI/2);
    arrow(c,786,353,Math.PI);arrow(c,821,353,Math.PI/2);arrow(c,856,353,0);
    line(c,741,379,902,379,'#a8c19a66');
    label(c,'滑动 80 像素',741,401,24,'#e0e7c9');
    label(c,'松手走一格',741,428,24,'#e0e7c9');
  }
  function ending(c){
    if(impact){
      const x=Math.max(304,Math.min(656,360+impact.col*120));
      const y=Math.max(94,Math.min(446,150+impact.row*120));
      oval(c,x,y,17,17,'#963d33');line(c,x-6,y-6,x+6,y+6,'#ffe1b8',3);line(c,x+6,y-6,x-6,y+6,'#ffe1b8',3);
    }
    c.fillStyle='#081e1c32';c.fillRect(0,0,960,540);
    const won=phase==='won', x=35,y=272;
    box(c,x,y+6,223,177,16,'#081d1c90');
    const g=c.createLinearGradient(x,y,x+105,y+177);
    g.addColorStop(0,won?'#31574a':'#543831');g.addColorStop(1,'#102d28');
    box(c,x,y,223,177,16,g,won?'#d8c890':'#cd8d77');
    label(c,won?'顺利出林':'未能出林',146,y+30,32,'#f9e4ba','center');
    label(c,won?'抵达出口':row===1&&col===1?'踏入禁格':'走出小径',146,y+72,24,'#e3e5cc','center');
    box(c,59,y+104,175,49,10,won?'#e4d19c':'#f0c9a5');
    label(c,'点击重玩',146,y+129,24,'#263c31','center');
  }
  function draw(c){
    grove(c,frame*Math.PI/60);
    board(c);
    traveler(c);
    hud(c);
    if(terminal())ending(c);
  }
  return {step,draw,event,state};
}