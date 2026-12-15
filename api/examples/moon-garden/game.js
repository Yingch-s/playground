function createGame(){
  const W=960,H=540,TAU=Math.PI*2;
  let phase='ready',score=0,next=1,frame=0,wonAt=-1;
  const opened=Array(5).fill(-1);
  const noise=n=>{const v=Math.sin(n*127.1+311.7)*43758.5453;return v-Math.floor(v);};
  const stars=Array.from({length:96},(_,i)=>[24+912*noise(i+9),17+247*noise(i+120),.5+1.25*noise(i+332)]);
  const city=Array.from({length:39},(_,i)=>[25*i-8,12+22*noise(i+520),16+92*noise(i+810)]);
  const colors=[
    ['#fff0c9','#ef9fbc','#a94780'],
    ['#ffe0fa','#dc96dc','#72499c'],
    ['#fff0dc','#f4a4a6','#b74872'],
    ['#eadeff','#ada5ee','#5f53a1'],
    ['#ffe8ef','#eb9fcd','#a24687']
  ];
  function step(dt){frame++;}
  function event(e){
    if(e.type!=='down'||phase==='won'||phase==='lost')return;
    phase='playing';
    const dx=e.x-160*next,dy=e.y-350;
    if(!(dx*dx+dy*dy<=44*44)){phase='lost';return;}
    opened[next-1]=frame;
    score++;
    next++;
    if(score===5){phase='won';wonAt=frame;}
  }
  function age(i){return opened[i]<0?null:frame-opened[i];}
  function radius(i){return 18+18*Math.min(age(i)??0,24)/24;}
  function state(){
    return {phase,score,next,frame,winFrame:wonAt<0?null:frame-wonAt,
      flowers:opened.map((f,i)=>({x:160*(i+1),y:350,open:f>=0,age:age(i),radius:radius(i)}))};
  }
  function grad(c,x,y,xx,yy,stops){
    const g=c.createLinearGradient(x,y,xx,yy);
    stops.forEach(([p,s])=>g.addColorStop(p,s));return g;
  }
  function halo(c,x,y,r,a,b='transparent'){
    const g=c.createRadialGradient(x,y,0,x,y,r);g.addColorStop(0,a);g.addColorStop(1,b);
    c.fillStyle=g;c.fillRect(x-r,y-r,2*r,2*r);
  }
  function shape(c,points,fill,stroke,width=1){
    c.beginPath();c.moveTo(points[0],points[1]);
    for(let i=2;i<points.length;i+=2)c.lineTo(points[i],points[i+1]);
    c.closePath();
    if(fill){c.fillStyle=fill;c.fill();}
    if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke();}
  }
  function line(c,points,stroke,width=1){
    c.beginPath();c.moveTo(points[0],points[1]);
    for(let i=2;i<points.length;i+=2)c.lineTo(points[i],points[i+1]);
    c.strokeStyle=stroke;c.lineWidth=width;c.stroke();
  }
  function dot(c,x,y,r,color){
    c.beginPath();c.arc(x,y,r,0,TAU);c.fillStyle=color;c.fill();
  }
  function oval(c,x,y,rx,ry,color){
    c.beginPath();c.ellipse(x,y,rx,ry,0,0,TAU);c.fillStyle=color;c.fill();
  }
  function type(c,text,x,y,size,color,align='left'){
    c.font=`bold ${size}px sans-serif`;c.textAlign=align;c.textBaseline='middle';
    c.fillStyle=color;c.fillText(text,x,y);
  }
  function spark(c,x,y,r,color){
    shape(c,[x,y-r,x+r*.19,y-r*.19,x+r*.72,y,x+r*.19,y+r*.19,x,y+r,x-r*.19,y+r*.19,x-r*.72,y,x-r*.19,y-r*.19],color);
  }
  function sky(c){
    c.fillStyle=grad(c,0,0,0,340,[[0,'#10152e'],[.49,'#252749'],[.82,'#4c526b'],[1,'#79758b']]);
    c.fillRect(0,0,W,H);
    halo(c,755,150,232,'#a694ab29');
    for(let i=0;i<stars.length;i++){
      const [x,y,r]=stars[i];c.globalAlpha=.38+.27*Math.sin(i*4.1+frame*.032);
      if(i%11===0)spark(c,x,y,r*2.9,'#f6e6d6');else dot(c,x,y,r,'#d9e6ff');
    }
    c.globalAlpha=1;
    halo(c,814,138,93,'#ffe4a13b');
    c.beginPath();c.moveTo(830,104);c.bezierCurveTo(780,97,768,163,809,175);
    c.bezierCurveTo(827,180,844,173,853,157);
    c.bezierCurveTo(820,169,799,129,830,104);c.closePath();
    c.fillStyle=grad(c,800,104,835,174,[[0,'#fff8d6'],[1,'#efca91']]);c.fill();
    spark(c,861,121,7,'#fff1c7');spark(c,768,158,4,'#ddd2df');
    for(let i=0;i<city.length;i++){
      const [x,w,h]=city[i],y=316-h;
      c.fillStyle=i%2?'#353c59':'#3c455f';c.fillRect(x,y,w,h);
      if(i%4===0){
        c.fillRect(x+w*.22,y-7,w*.57,7);
        line(c,[x+w*.54,y-7,x+w*.54,y-20],'#444a65');
      }
      for(let a=0;a<3;a++)for(let b=0;b<5;b++){
        if(noise(i*33+a*5+b)<.64&&y+9+b*10<302&&7+a*7<w)
          c.fillStyle=(a+b+i)%4?'#7e8297':'#d4af91',c.fillRect(x+4+a*7,y+8+b*10,2,3);
      }
    }
    c.fillStyle=grad(c,0,242,0,319,[[0,'#a09aaf00'],[1,'#9294ad55']]);c.fillRect(0,242,W,78);
  }
  function meteors(c){
    if(wonAt<0)return;
    const f=frame-wonAt;
    if(f>=165)return;
    for(let j=0;j<36;j++){
      const u=f-3*j;
      if(u<0||u>=60)continue;
      const x=60+120*(j%8)+4*u,y=40+36*Math.floor(j/8)+2*u;
      c.globalAlpha=Math.min(1,(60-u)/12);
      halo(c,x,y,13,'#e0efff57');
      line(c,[x-32,y-16,x,y],grad(c,x-32,y-16,x,y,[[0,'#b7ccff00'],[.76,'#c9d8ff9c'],[1,'#fff8ec']]),2);
      dot(c,x,y,1.8,'#fffaf0');
    }
    c.globalAlpha=1;
  }
  function greenhouse(c){
    const glass=grad(c,75,166,322,329,[[0,'#7398a978'],[.48,'#3f6f839c'],[1,'#25475c']]);
    shape(c,[50,237,133,167,293,167,365,237,365,337,50,337],glass,'#a9c4c9',2);
    shape(c,[50,237,133,167,293,167,365,237], '#9abcc437','#a2c0c7',1.5);
    shape(c,[50,237,133,167,171,237,171,337,50,337],'#47708670','#769ba6');
    shape(c,[171,237,133,167,146,167,190,237,171,285],'#d4eee523');
    shape(c,[209,237,176,167,205,167,245,237,222,337,196,337],'#b8e5e316');
    shape(c,[288,237,254,167,272,167,317,237,289,337,276,337],'#d1eee01e');
    halo(c,261,281,89,'#ead6a331');
    for(let i=0;i<9;i++){
      const x=64+i*35,y=320-(i%3)*6;
      c.beginPath();c.moveTo(x-12,334);c.quadraticCurveTo(x-20,y-34,x+1,y-12);
      c.quadraticCurveTo(x+15,y-32,x+17,334);c.fillStyle='#213e4cbb';c.fill();
    }
    for(let i=0;i<4;i++){
      const x=171+i*48;
      line(c,[133+i*40,167,x,237,x,337],'#9ebbc0',1.4);
    }
    line(c,[50,237,365,237],'#bbd4d2',2);
    line(c,[52,282,364,282],'#799aa6',1.1);
    line(c,[61,328,354,328],'#7598a2',2);
    c.strokeStyle='#abc6c5';c.lineWidth=1.5;c.strokeRect(231,247,40,87);
    dot(c,262,286,2.3,'#e4d4a4');
    line(c,[119,168,302,168],'#c5d4d0',2);
  }
  function terrace(c){
    for(let i=0;i<17;i++){
      const x=i*62-15;
      line(c,[x,289,x,361],'#192d45',4);
      dot(c,x,289,3,'#7f8a9e');
    }
    line(c,[0,292,960,292],'#1d3048',6);
    line(c,[0,289,960,289],'#8190a2',1);
    line(c,[0,322,960,322],'#233852',3);
    shape(c,[0,331,960,331,960,540,0,540],grad(c,0,331,0,540,[[0,'#273c52'],[.55,'#202b47'],[1,'#141b32']]));
    line(c,[0,335,960,335],'#7b8599',1);
    for(let i=-2;i<=10;i++)line(c,[480+(i-4)*84,336,480+(i-4)*177,540],'#71809626');
    for(const y of [363,395,439,491,535])line(c,[0,y,960,y],'#8690a523');
    for(let i=0;i<75;i++){
      const x=noise(900+i)*960,y=343+noise(800+i)*182;
      line(c,[x,y,x+4+noise(100+i)*19,y],'#a6b2c00f');
    }
    for(let side=0;side<2;side++){
      c.save();c.translate(side?960:0,489);c.scale(side?-1:1,1);
      for(let i=0;i<8;i++){
        const x=20+noise(i+side*23)*101,y=-13-noise(i+36+side*4)*101;
        c.beginPath();c.moveTo(-11,62);c.quadraticCurveTo(10,y+49,x,y);
        c.strokeStyle='#0b1429';c.lineWidth=2.6;c.stroke();
        leaf(c,x-14,y+22,15,-33,'#0d182c','#162a3b');
        leaf(c,x-23,y+36,29,-17,'#0b1529','#142536');
      }
      c.restore();
    }
  }
  function leaf(c,x,y,dx,dy,dark,light){
    c.beginPath();c.moveTo(x,y);
    c.bezierCurveTo(x+dx*.18+dy*.33,y+dy*.18-dx*.33,x+dx*.7+dy*.26,y+dy*.7-dx*.26,x+dx,y+dy);
    c.bezierCurveTo(x+dx*.77-dy*.33,y+dy*.77+dx*.33,x+dx*.37-dy*.23,y+dy*.37+dx*.23,x,y);
    c.fillStyle=grad(c,x,y,x+dx,y+dy,[[0,dark],[1,light]]);c.fill();
    c.beginPath();c.moveTo(x,y);c.quadraticCurveTo(x+dx*.52+dy*.07,y+dy*.52-dx*.07,x+dx*.85,y+dy*.85);
    c.strokeStyle='#a8d6bd3f';c.lineWidth=.7;c.stroke();
  }
  function flower(c,i){
    const x=160*(i+1),a=age(i),r=radius(i),p=(r-18)/18;
    const active=(phase==='ready'||phase==='playing')&&next===i+1;
    const [light,mid,dark]=colors[i];
    c.save();c.translate(x,350);
    if(active){
      halo(c,0,0,63,'#ffd49443');
      const rr=38+1.7*Math.sin(frame*.075);
      c.beginPath();c.arc(0,0,rr,0,TAU);c.strokeStyle='#ffe7aa';c.lineWidth=1.4;c.stroke();
      for(let j=0;j<4;j++){
        const s=j*TAU/4+frame*.008+.79;
        spark(c,Math.cos(s)*(rr+4),Math.sin(s)*(rr+4),4,'#ffe9b7');
      }
    }else if(a!==null)halo(c,0,0,53,'#fcbada31');
    oval(c,3,99,57,10,'#0a1024a0');
    shape(c,[-39,55,39,55,29,94,20,99,-20,99,-29,94],
      grad(c,-40,59,42,81,[[0,'#5c394c'],[.25,'#ac6c6d'],[.54,'#c68577'],[1,'#633e54']]),'#d69783',1);
    for(let j=-3;j<=3;j++)line(c,[j*9,66,j*7,93],'#ffdcaa24');
    line(c,[-27,91,27,91],'#653b4d',2);
    oval(c,0,55,42,11,'#d89481');
    oval(c,0,54,36,6.7,'#352b39');
    for(let j=0;j<11;j++)dot(c,-28+j*5.5,53+2*noise(i*20+j),1,'#b58f74');
    c.beginPath();c.moveTo(0,55);c.bezierCurveTo(-5,36,4,16,0,0);
    c.strokeStyle='#80ae9c';c.lineWidth=4;c.stroke();
    const sway=2*Math.sin(frame*.034+i*1.3);
    leaf(c,-1,45,-34+sway,-19,'#244958','#7baca1');
    leaf(c,0,37,36+sway,-21,'#284c58','#a0c3a6');
    leaf(c,0,23,-20+sway,-18,'#305960','#7fadab');
    c.save();c.scale(r/18,r/18);
    c.beginPath();c.moveTo(0,18);c.bezierCurveTo(-17,18,-23,-3,-12,-13);
    c.quadraticCurveTo(-6,-16,0,-18);c.quadraticCurveTo(6,-16,12,-13);
    c.bezierCurveTo(23,-3,17,18,0,18);
    c.fillStyle=grad(c,-10,-17,11,18,[[0,light],[.45,mid],[1,dark]]);c.fill();
    if(p>0){
      for(let j=0;j<7;j++){
        c.save();c.rotate(j*TAU/7+p*.18);
        c.beginPath();c.moveTo(0,4);c.bezierCurveTo(-9,-1,-8,-15,0,-18);
        c.bezierCurveTo(7,-17,10,-3,0,4);
        c.fillStyle=grad(c,0,-18,0,4,[[0,light],[.36,mid],[1,dark]]);c.fill();
        c.beginPath();c.moveTo(0,-16);c.quadraticCurveTo(-4,-11,-3,-8);
        c.strokeStyle='#fff7e681';c.lineWidth=.55;c.stroke();c.restore();
      }
    }else{
      c.beginPath();c.moveTo(-11,-12);c.quadraticCurveTo(-14,7,2,16);
      c.moveTo(11,-12);c.quadraticCurveTo(13,5,2,16);
      c.strokeStyle='#fff4eb8c';c.lineWidth=.85;c.stroke();
    }
    c.restore();
    if(a!==null&&a<30){
      c.globalAlpha=1-a/30;
      for(let j=0;j<7;j++){
        const s=j*TAU/7+i;
        spark(c,Math.cos(s)*(21+a*1.19),Math.sin(s)*(21+a*1.1),3.3,'#fff0cb');
      }
      c.globalAlpha=1;
    }
    dot(c,0,0,12,'#362744db');
    c.shadowBlur=8;c.shadowColor=active?'#ffc96c':'#eea1ee';
    type(c,String(i+1),0,1,24,active?'#fff0bc':'#fff3fb','center');c.shadowBlur=0;
    c.restore();
  }
  function hud(c){
    line(c,[34,34,34,99],'#e8c995',2);
    type(c,'月光花匠',49,53,38,'#fff0d7');
    type(c,'从左到右，点亮五朵花',50,93,24,'#d2d9ee');
    shape(c,[754,33,929,33,929,89,754,89,744,61],'#151a32e6','#868399');
    type(c,`得分 ${score} / 5`,839,62,27,'#fff0d7','center');
    if(phase==='playing'||phase==='ready'){
      line(c,[316,496,369,496],'#9aa5bb6a');
      line(c,[591,496,644,496],'#9aa5bb6a');
      type(c,`点按发光花朵  ${next}`,480,497,25,'#ffe7bb','center');
    }
  }
  function result(c){
    const good=phase==='won',accent=good?'#f8dfab':'#f1b8d0';
    shape(c,[323,126,637,126,660,149,660,261,637,282,323,282,300,261,300,149],'#0d142a60');
    shape(c,[323,119,637,119,660,142,660,254,637,275,323,275,300,254,300,142],
      grad(c,300,119,660,275,[[0,'#212544fa'],[1,'#34334dfa']]),accent,1.3);
    line(c,[331,128,629,128],'#f4d9be45');
    spark(c,337,159,9,accent);spark(c,623,159,9,accent);
    type(c,good?'流星满园':'顺序错了',480,159,36,accent,'center');
    type(c,`得分 ${score} / 5`,480,202,24,'#e4e2ee','center');
    shape(c,[404,223,556,223,572,241,556,259,404,259,388,241],accent);
    type(c,'点击重玩',480,242,24,'#28243c','center');
  }
  function draw(c){
    c.lineJoin='round';c.lineCap='round';
    sky(c);meteors(c);greenhouse(c);terrace(c);
    for(let i=0;i<5;i++)flower(c,i);
    hud(c);
    if(phase==='lost'||phase==='won')result(c);
  }
  return {step,draw,event,state};
}