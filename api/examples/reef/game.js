function createGame(){
  let phase='ready',score=0,redFed=0,yellowFed=0,frame=0,redBeat=-100,yellowBeat=-100,failed=-1;
  const W=960,H=540,tau=Math.PI*2;
  const motes=Array.from({length:46},(_,i)=>[
    (i*173.53+25)%960,(i*113.71+30)%445,0.7+(i%5)*0.35,0.25+(i%6)*0.09
  ]);
  const bubbles=Array.from({length:21},(_,i)=>[
    (i*193.17+52)%960,(i*71.3)%420,1.7+(i%5)*1.08
  ]);
  const corals=[
    [33,471,1.24,-1,'#882f59','#ee8192'],[121,459,.66,1,'#a94c70','#ff9c9e'],
    [815,448,.66,-1,'#875278','#f0a0a9'],[937,466,1.25,1,'#a13d65','#fd9e9c'],
    [884,475,.88,-1,'#903960','#ff928e'],[65,489,.86,1,'#a44d6b','#ffaca7']
  ];
  function step(dt){frame+=1;}
  function state(){return {phase,score,redFed,yellowFed};}
  function event(e){
    if(e.type!=='down'||phase==='won'||phase==='lost')return;
    if(!Number.isFinite(e.x)||!Number.isFinite(e.y)||e.x<0||e.x>=W||e.y<0||e.y>=H)return;
    const red=e.x<480;
    phase='playing';
    if(red)redBeat=frame;
    else yellowBeat=frame;
    if(red?redFed===1:yellowFed===2){
      failed=red?0:1;
      phase='lost';
      return;
    }
    if(red)redFed++;
    else yellowFed++;
    score++;
    if(score===3)phase='won';
  }
  function gradient(c,x,y,xx,yy,...colors){
    const g=c.createLinearGradient(x,y,xx,yy);
    colors.forEach((color,i)=>g.addColorStop(i/(colors.length-1),color));
    return g;
  }
  function ellipse(c,x,y,rx,ry,color){
    c.fillStyle=color;
    c.beginPath();c.ellipse(x,y,rx,ry,0,0,tau);c.fill();
  }
  function line(c,x,y,xx,yy,color,w=1){
    c.strokeStyle=color;c.lineWidth=w;
    c.beginPath();c.moveTo(x,y);c.lineTo(xx,yy);c.stroke();
  }
  function caption(c,s,x,y,size,color='#f9f5ea',align='center',weight=750){
    c.font=weight+' '+size+'px sans-serif';c.textAlign=align;c.textBaseline='middle';
    c.fillStyle=color;c.fillText(s,x,y);
  }
  function panel(c,x,y,w,h,r,fill,stroke){
    c.beginPath();c.roundRect(x,y,w,h,r);c.fillStyle=fill;c.fill();
    if(stroke){c.strokeStyle=stroke;c.lineWidth=1;c.stroke();}
  }
  function sand(c){
    c.beginPath();c.moveTo(0,449);
    c.bezierCurveTo(185,460,304,397,493,416);
    c.bezierCurveTo(657,430,800,409,960,434);
    c.lineTo(960,540);c.lineTo(0,540);c.closePath();
    c.fillStyle=gradient(c,0,415,0,540,'#e1d5ad','#9caa96','#557d76');c.fill();
    c.beginPath();c.moveTo(0,471);
    c.bezierCurveTo(235,476,335,420,551,440);
    c.bezierCurveTo(736,463,827,432,960,445);
    c.lineTo(960,540);c.lineTo(0,540);c.closePath();
    c.fillStyle=gradient(c,0,435,0,540,'#f6e7c3','#d4c5a4','#71948a');c.fill();
    for(let i=0;i<8;i++){
      const x=(i*139+81)%950,y=460+(i*17)%76;
      c.beginPath();c.moveTo(x-45,y);c.quadraticCurveTo(x,y-13,x+53,y-8);
      c.strokeStyle='#ffedc447';c.lineWidth=1.5;c.stroke();
    }
    for(let i=0;i<76;i++){
      const x=(i*99.73)%960,y=462+(i*32.87)%77;
      ellipse(c,x,y,1+i%4,.65+i%3*.28,i%2?'#fff4cf65':'#46717243');
    }
  }
  function weeds(c,x,y,s,t){
    c.save();c.translate(x,y);c.scale(s,s);
    for(let j=0;j<7;j++){
      const d=j-3,h=46+(j*17)%58,b=d*17+Math.sin(t*.9+j)*5;
      c.beginPath();c.moveTo(d*4,0);
      c.bezierCurveTo(d*7,-h*.32,b-17,-h*.77,b,-h);
      c.bezierCurveTo(b+14,-h*.74,d*7+12,-h*.25,d*4+5,0);
      c.fillStyle=j%2?'#246e68':'#1b5658';c.fill();
    }
    c.restore();
  }
  function coral(c,x,y,s,dir,dark,light){
    c.save();c.translate(x,y);c.scale(s*dir,s);c.lineCap='round';
    const g=gradient(c,0,-122,0,5,light,dark,'#502b48');
    const branch=(w,x0,y0,a,b,d,e,x1,y1)=>{
      c.beginPath();c.moveTo(x0,y0);c.bezierCurveTo(a,b,d,e,x1,y1);
      c.strokeStyle=g;c.lineWidth=w;c.stroke();
      ellipse(c,x1,y1,w*.19,w*.12,light);
    };
    branch(16,0,0,10,-34,-14,-75,-2,-121);
    branch(11,2,-34,-21,-43,-38,-63,-45,-88);
    branch(7,-29,-58,-43,-61,-57,-69,-61,-79);
    branch(7,-38,-72,-34,-84,-37,-94,-40,-100);
    branch(12,3,-51,24,-58,35,-75,35,-101);
    branch(7,29,-78,44,-81,52,-91,55,-102);
    branch(8,-5,-79,-20,-90,-24,-105,-20,-117);
    branch(7,-7,-96,9,-107,11,-120,10,-131);
    branch(9,4,-17,25,-23,48,-38,52,-55);
    branch(6,30,-30,33,-44,32,-52,29,-62);
    for(let i=0;i<10;i++)ellipse(c,Math.sin(i*2.2)*4,-8-i*10,1.4,1.1,'#ffd0bd70');
    c.restore();
  }
  function rock(c,x,y,s){
    c.save();c.translate(x,y);c.scale(s,s);
    c.beginPath();c.moveTo(-64,10);c.quadraticCurveTo(-63,-10,-42,-21);
    c.lineTo(-18,-26);c.quadraticCurveTo(8,-46,23,-35);c.lineTo(49,-26);
    c.quadraticCurveTo(68,-16,77,12);c.closePath();
    c.fillStyle=gradient(c,0,-40,0,14,'#4b7d76','#153b46');c.fill();
    c.beginPath();c.moveTo(-54,-5);c.quadraticCurveTo(-24,-18,-17,-13);
    c.quadraticCurveTo(12,-33,31,-22);c.quadraticCurveTo(9,-23,-11,-6);
    c.quadraticCurveTo(-31,-11,-54,-5);c.fillStyle='#93ab8e66';c.fill();
    c.restore();
  }
  function minnow(c,x,y,s,flip,t){
    c.save();c.translate(x,y);c.scale(s*flip,s);c.fillStyle='#9ee0ce';
    c.beginPath();c.moveTo(-11,0);c.quadraticCurveTo(2,-11,14,0);c.quadraticCurveTo(2,10,-11,0);
    c.lineTo(-20,-5+Math.sin(t)*2);c.lineTo(-18,5);c.closePath();c.fill();c.restore();
  }
  function water(c,t){
    c.fillStyle=gradient(c,0,0,80,475,'#0c3446','#176876','#073847');c.fillRect(0,0,W,H);
    const glow=c.createRadialGradient(488,0,12,488,52,550);
    glow.addColorStop(0,'#a6ffe875');glow.addColorStop(.45,'#53d9c42d');glow.addColorStop(1,'#53d9c400');
    c.fillStyle=glow;c.fillRect(0,0,W,H);
    for(let i=0;i<7;i++){
      const x=34+i*145+Math.sin(t*.42+i)*13;
      c.beginPath();c.moveTo(x,-12);c.lineTo(x+17+i%3*11,-12);c.lineTo(x+175,417);c.lineTo(x+91,417);
      c.fillStyle=gradient(c,x,0,x+80,411,'#c7ffe330','#adffe40c','#adffe400');c.fill();
    }
    for(let j=0;j<5;j++){
      c.beginPath();c.moveTo(0,356+j*18);
      c.bezierCurveTo(262,285+j*24,655,456-j*10,960,319+j*24);
      c.lineTo(960,H);c.lineTo(0,H);
      c.fillStyle=j%2?'#092c381f':'#0b354326';c.fill();
    }
    for(const [x,y,r,a] of motes){
      c.globalAlpha=a;ellipse(c,x+Math.sin(t*.65+y)*8,y+Math.cos(t*.45+x)*4,r,r,'#bbf0cd');
    }
    c.globalAlpha=.28;
    for(let i=0;i<9;i++)minnow(c,305+i*25+Math.sin(t*.41+i*.17)*37,199+(i*19)%47,.42+(i%4)*.13,1,t*5+i);
    for(let i=0;i<6;i++)minnow(c,585+i*26+Math.cos(t*.37+i*.31)*29,352+(i*13)%38,.48+(i%3)*.14,-1,t*5+i);
    c.globalAlpha=1;
    weeds(c,151,446,.75,t);weeds(c,802,442,.67,t);weeds(c,20,455,1.12,t);weeds(c,955,449,1.06,t);
    sand(c);
    for(const [x,y,s,dir,dark,light] of corals)coral(c,x,y,s,dir,dark,light);
    rock(c,41,505,1.25);rock(c,106,517,.64);rock(c,930,504,1.21);rock(c,868,521,.62);
    for(const [x,start,r] of bubbles){
      const y=452-((start+t*(12+r*2))%437),xx=x+Math.sin(y*.034+x)*7;
      c.beginPath();c.arc(xx,y,r,0,tau);c.lineWidth=1;c.strokeStyle='#befff263';c.stroke();
      ellipse(c,xx-r*.32,y-r*.43,r*.2,r*.14,'#edffed9c');
    }
  }
  function fish(c,x,y,red,t,age){
    const lift=age<12?12*(1-Math.abs(age-6)/6):0;
    const dir=red?1:-1,sway=Math.sin(t*3.6+(red?0:1.8));
    c.save();c.translate(x,y-lift);c.scale(dir,1);
    const fin=gradient(c,0,-60,0,49,...(red?['#ffa89a','#e4636a','#9c3257']:['#fff19c','#efa73b','#ba6228']));
    c.save();c.translate(-57,1);c.scale(1+sway*.08,1);c.rotate(sway*.075);
    c.beginPath();c.moveTo(8,0);
    if(red){
      c.bezierCurveTo(-13,-9,-29,-38,-48,-32);c.bezierCurveTo(-69,-26,-66,34,-44,35);
      c.bezierCurveTo(-28,35,-15,13,8,6);
    }else{
      c.bezierCurveTo(-12,-7,-36,-34,-59,-34);c.quadraticCurveTo(-57,-18,-43,0);
      c.quadraticCurveTo(-57,20,-60,35);c.bezierCurveTo(-32,31,-16,9,8,6);
    }
    c.closePath();c.fillStyle=fin;c.fill();
    for(let j=-2;j<=2;j++){
      c.beginPath();c.moveTo(1,3);c.quadraticCurveTo(-25,j*8,-48,j*12);
      c.strokeStyle='#fff1b650';c.lineWidth=1.3;c.stroke();
    }
    c.restore();
    c.beginPath();c.moveTo(-46,-24);c.bezierCurveTo(-37,-52,-7,-68,13,-58);
    c.quadraticCurveTo(5,-44,23,-30);c.lineTo(-46,-24);c.fillStyle=fin;c.fill();
    c.beginPath();c.moveTo(-27,25);c.quadraticCurveTo(-29,52,-8,57);
    c.quadraticCurveTo(1,42,20,29);c.fill();
    c.beginPath();c.moveTo(-66,1);c.bezierCurveTo(-50,-22,-27,-44,5,-43);
    c.bezierCurveTo(42,-43,72,-23,77,-2);c.bezierCurveTo(80,20,55,39,14,42);
    c.bezierCurveTo(-22,46,-52,24,-66,1);c.closePath();
    c.fillStyle=gradient(c,0,-43,0,43,...(red?['#ffd0a8','#f47b71','#c74563','#973a5b']:['#fff7bd','#ffd263','#eda83d','#cb742e']));c.fill();
    c.save();c.clip();
    c.beginPath();c.moveTo(-74,17);c.bezierCurveTo(-22,44,37,12,83,10);c.lineTo(83,54);c.lineTo(-74,54);
    c.fillStyle=red?'#ffb5a044':'#fff1b167';c.fill();
    c.strokeStyle=red?'#ffe1be64':'#fffce288';c.lineWidth=1.4;
    for(let i=0;i<4;i++)for(let j=0;j<3;j++){
      const sx=-43+i*15+(j%2)*5,sy=-13+j*11;
      c.beginPath();c.moveTo(sx,sy-4);c.quadraticCurveTo(sx+9,sy,sx,sy+4);c.stroke();
    }
    c.restore();
    c.beginPath();c.moveTo(27,-19);c.quadraticCurveTo(12,0,25,19);
    c.strokeStyle=red?'#9a3c5d78':'#a65e2780';c.lineWidth=2;c.stroke();
    c.beginPath();c.moveTo(16,3);c.quadraticCurveTo(-5,3,-20,27);
    c.quadraticCurveTo(4,32,16,3);c.fillStyle=fin;c.fill();
    ellipse(c,48,-9,11,12,'#fffae8');ellipse(c,51,-9,6.7,8.3,'#162c3d');
    ellipse(c,53,-12,2.5,2.6,'#fff');ellipse(c,48,-6,1.1,1.2,'#91b2bc');
    ellipse(c,47,9,9,4.2,red?'#ffbda396':'#ff996699');
    c.beginPath();c.moveTo(62,5);c.quadraticCurveTo(68,11,75,5);c.strokeStyle='#713b45';c.lineWidth=1.8;c.stroke();
    c.restore();
    if(age<25){
      c.save();c.globalAlpha=1-age/25;
      for(let i=0;i<7;i++){
        const a=i*tau/7+.22,r=15+age*1.22;
        ellipse(c,x+dir*74+Math.cos(a)*r,y-11+Math.sin(a)*r,2.7-i%3*.35,2.7-i%3*.35,red?'#ffcfb1':'#fff1a2');
      }
      c.restore();
    }
  }
  function lane(c,x,red,n,max){
    const accent=red?'#ffac9e':'#ffe19a';
    panel(c,x-126,112,252,58,29,'#07313edb',red?'#eea2957d':'#ffe4a17d');
    caption(c,(red?'红鱼 ':'黄鱼 ')+n+'/'+max,x,142,30,accent);
    for(let i=0;i<max;i++){
      const xx=x+(i-(max-1)/2)*23;
      c.save();c.translate(xx,187);c.rotate(Math.PI/4);
      panel(c,-4.5,-4.5,9,9,2,i<n?accent:'#154e59',accent);
      c.restore();
    }
    panel(c,x-83,352,166,43,21,'#0b3545d9','#d2f4df4f');
    const a=x-53;
    line(c,a-7,374,a+7,374,accent,2);
    c.beginPath();c.moveTo(a+(red?-1:1)*2,369);c.lineTo(a+(red?-1:1)*7,374);c.lineTo(a+(red?-1:1)*2,379);
    c.strokeStyle=accent;c.lineWidth=2;c.stroke();
    caption(c,red?'点左侧':'点右侧',x+12,374,24);
  }
  function result(c){
    const won=phase==='won',accent=won?'#ffdf99':'#ffacaa';
    c.fillStyle='#041d2ab2';c.fillRect(0,0,W,H);
    c.save();c.shadowColor='#031924b0';c.shadowBlur=28;c.shadowOffsetY=10;
    panel(c,256,132,448,278,28,gradient(c,270,143,677,409,'#1b5d64','#0d3447'),accent);
    c.restore();
    panel(c,265,141,430,260,22,'#113d4a00','#e8ffd12e');
    ellipse(c,480,179,19,19,accent);
    c.strokeStyle='#153d49';c.lineWidth=3;c.lineCap='round';c.lineJoin='round';
    c.beginPath();
    if(won){c.moveTo(472,179);c.lineTo(478,185);c.lineTo(489,172);}
    else {c.moveTo(476,174);c.lineTo(484,184);c.moveTo(484,174);c.lineTo(476,184);}
    c.stroke();
    caption(c,won?'通关':'投喂过量',480,226,38,accent);
    caption(c,won?'两条鱼都恰好吃饱了':(failed===0?'红鱼':'黄鱼')+'已经吃饱了',480,267,24);
    caption(c,'得分 '+score+' / 3',480,307,25,'#c7ece3');
    panel(c,389,339,182,46,23,accent);
    caption(c,'点击重玩',480,363,24,'#163947');
  }
  function draw(c){
    const t=frame/60;
    c.save();
    water(c,t);
    c.setLineDash([3,9]);line(c,480,111,480,397,'#d0ffee60');c.setLineDash([]);
    fish(c,249,272,true,t,frame-redBeat);
    fish(c,711,272,false,t,frame-yellowBeat);
    lane(c,240,true,redFed,1);lane(c,720,false,yellowFed,2);
    panel(c,32,24,896,64,21,'#082e3ecd','#cbf8e254');
    c.beginPath();c.moveTo(58,68);c.quadraticCurveTo(67,56,65,43);
    c.moveTo(63,62);c.quadraticCurveTo(54,59,53,50);
    c.moveTo(65,56);c.quadraticCurveTo(75,53,76,45);
    c.strokeStyle='#f9a598';c.lineWidth=3;c.lineCap='round';c.stroke();
    caption(c,'珊瑚礁',87,57,36,'#fff2cf','left',850);
    caption(c,'红鱼喂一次 · 黄鱼喂两次',494,57,24,'#e0f5eb');
    panel(c,774,35,140,42,15,'#144e5b','#caefda51');
    caption(c,'得分 '+score+' / 3',844,57,24,'#ffe8ad');
    panel(c,290,471,380,43,21,'#0c3748eb','#f9ebc68a');
    caption(c,'顺序不限，恰好喂满就通关',480,493,24);
    if(phase==='won'||phase==='lost')result(c);
    c.restore();
  }
  return {step,draw,event,state};
}