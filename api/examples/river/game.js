function createGame(){
  const W=960,H=540,rx=480,ry=270,rr=75,tx=820,ty=270,tr=55;
  let phase='ready',score=0,x=140,y=270,ox=0,oy=0,t=0,angle=0,reason='';
  const wake=[];
  function step(dt){
    t+=dt;
    while(wake.length && t-wake[0].t>1.15) wake.shift();
  }
  function travel(nx,ny){
    const dx=nx-x,dy=ny-y,len=Math.hypot(dx,dy);
    if(!len)return;
    const ux=dx/len,uy=dy/len,ax=rx-x,ay=ry-y;
    const along=ax*ux+ay*uy,side=ax*uy-ay*ux;
    angle=Math.atan2(dy,dx);
    let distance=len,hit=false;
    if(along>=0 && Math.abs(side)<=rr){
      const entry=along-Math.sqrt(Math.max(0,rr*rr-side*side));
      if(entry<=len){distance=Math.max(0,entry);hit=true;}
    }
    const n=Math.min(18,Math.ceil(distance/13));
    for(let i=0;i<n;i++){
      const d=i*distance/n;
      wake.push({x:x+ux*d,y:y+uy*d,a:angle,t});
    }
    if(wake.length>100)wake.splice(0,wake.length-100);
    x=hit?x+ux*distance:nx;
    y=hit?y+uy*distance:ny;
    if(hit){phase='lost';reason='触礁';}
  }
  function event(e){
    if(phase==='won'||phase==='lost')return;
    const valid=Number.isFinite(e.x)&&Number.isFinite(e.y);
    if(e.type==='down'&&phase==='ready'&&valid&&Math.hypot(e.x-x,e.y-y)<=24){
      ox=x-e.x;oy=y-e.y;phase='playing';
    }else if(phase==='playing'&&(e.type==='move'||e.type==='up')){
      if(valid)travel(e.x+ox,e.y+oy);
      if(e.type==='up'&&phase==='playing'){
        if(Math.hypot(x-tx,y-ty)<=tr){phase='won';score=3;}
        else{phase='lost';reason='未到靠泊圈';}
      }
    }
  }
  function state(){
    return {phase,score,boatX:x,boatY:y,dragging:phase==='playing',
      rockX:rx,rockY:ry,rockRadius:rr,targetX:tx,targetY:ty,targetRadius:tr,reason};
  }
  function draw(c){
    function fill(s){c.fillStyle=s;c.fill();}
    function stroke(s,w=1){c.strokeStyle=s;c.lineWidth=w;c.stroke();}
    function circle(a,b,r){c.beginPath();c.arc(a,b,r,0,Math.PI*2);}
    function oval(a,b,r,s){c.beginPath();c.ellipse(a,b,r,s,0,0,Math.PI*2);}
    function line(a,b,d,e,s,w){c.beginPath();c.moveTo(a,b);c.lineTo(d,e);stroke(s,w);}
    function text(str,a,b,size,color,align='left',weight=700){
      c.font=weight+' '+size+'px sans-serif';c.textAlign=align;
      c.textBaseline='middle';c.fillStyle=color;c.fillText(str,a,b);
    }
    function grad(a,b,d,e,stops){
      const g=c.createLinearGradient(a,b,d,e);
      for(const [v,s] of stops)g.addColorStop(v,s);
      return g;
    }
    function box(a,b,w,h,r,s){
      c.beginPath();c.roundRect(a,b,w,h,r);fill(s);
    }
    c.lineCap='round';c.lineJoin='round';
    c.fillStyle=grad(0,100,90,460,[[0,'#103f43'],[.5,'#22696a'],[1,'#123b43']]);
    c.fillRect(0,0,W,H);
    const glow=c.createRadialGradient(660,222,10,660,222,460);
    glow.addColorStop(0,'#83c8b62e');glow.addColorStop(1,'#83c8b600');
    c.fillStyle=glow;c.fillRect(0,105,W,345);

    for(let i=0;i<120;i++){
      const a=((i*137.61+t*(3+i%4))%1030)-40;
      const b=108+(i*61.73)%337+Math.sin(t*.9+i)*2;
      const l=9+(i*17)%57;
      c.beginPath();c.moveTo(a,b);
      c.bezierCurveTo(a+l*.32,b-3,a+l*.69,b+2,a+l,b-1);
      stroke(i%6===0?'#c0efce42':'#b0dfc51a',i%6===0?1.4:1);
    }
    function bank(top){
      c.save();
      if(!top){c.translate(W,H);c.rotate(Math.PI);}
      function edge(d){
        c.beginPath();c.moveTo(-12,0);c.lineTo(972,0);c.lineTo(972,104+d);
        c.bezierCurveTo(830,108+d,796,135+d,683,125+d);
        c.bezierCurveTo(562,112+d,496,104+d,373,118+d);
        c.bezierCurveTo(234,135+d,106,119+d,-12,127+d);
        c.closePath();
      }
      edge(13);fill('#092c37a6');
      edge(7);fill('#655f50');
      edge(2);fill('#a3997b');
      edge(-3);fill(grad(0,22,0,130,[[0,'#e6d7b8'],[1,'#fae8be']]));
      c.save();edge(-4);c.clip();
      for(let i=0;i<30;i++){
        const a=i*35-13,b=104+Math.sin(i*1.83)*7;
        line(a,b,a+5,137,'#ac9c7d88',1.2);
        line(a+7,117,a+27,116,'#fff2d1b0',1);
      }
      for(let i=0;i<160;i++){
        const a=(i*89.17)%960,b=(i*29.71)%125;
        line(a,b,a+2+i%7,b-.7,'#8e775319',1);
      }
      c.restore();
      c.beginPath();c.moveTo(0,93);c.bezierCurveTo(290,98,460,82,628,94);
      c.bezierCurveTo(784,106,878,88,960,84);stroke('#9b89675a');
      c.restore();
    }
    bank(true);bank(false);
    function reeds(a,b,sign){
      c.save();c.translate(a,b);c.scale(sign,1);
      oval(11,3,28,6);fill('#092f385d');
      for(let j=0;j<9;j++){
        const u=j*5-11,v=-13-(j*11)%25;
        c.beginPath();c.moveTo(j*3,0);
        c.quadraticCurveTo(u*.7,-12,u,v);
        c.quadraticCurveTo(u+9,v+7,j*3+2,0);
        fill(['#68857b','#3f6658','#9c9d69'][j%3]);
      }
      c.restore();
    }
    reeds(15,139,1);reeds(934,117,-1);reeds(24,432,1);reeds(939,420,-1);

    // A faint set of pilot marks suggests, but never constrains, a route.
    c.save();c.setLineDash([3,9]);c.beginPath();c.moveTo(175,254);
    c.bezierCurveTo(242,211,306,164,370,163);
    c.bezierCurveTo(492,154,567,154,639,175);
    c.quadraticCurveTo(711,196,764,240);stroke('#d6ead063',1.8);
    c.restore();

    const near=Math.hypot(x-tx,y-ty)<=tr;
    const pulse=.5+.5*Math.sin(t*2.8);
    circle(tx,ty,67+pulse*3);stroke(near?'#c3ffca90':'#9bedbc34',2);
    const mint=c.createRadialGradient(tx,ty,8,tx,ty,55);
    mint.addColorStop(0,near?'#b8ffc070':'#b8ffc012');
    mint.addColorStop(1,near?'#a3ffc481':'#a3ffc44c');
    circle(tx,ty,tr);fill(mint);stroke(near?'#e0ffdb':'#a9e9bb',2.5);
    c.save();c.setLineDash([3,7]);circle(tx,ty,46);stroke('#cdffda8c');c.restore();
    for(let i=0;i<4;i++){
      const a=Math.PI*i/2;
      line(tx+Math.cos(a)*50,ty+Math.sin(a)*50,tx+Math.cos(a)*59,ty+Math.sin(a)*59,'#c7f8cc',2);
    }
    c.beginPath();c.moveTo(805,266);c.lineTo(820,255);c.lineTo(835,266);
    c.moveTo(810,270);c.lineTo(810,282);c.lineTo(830,282);c.lineTo(830,270);
    stroke('#cff9d2b5',2);
    text('靠泊',820,350,25,'#dcffde','center');

    oval(486,304,85,48);fill('#082f3999');
    circle(rx,ry,rr);fill('#082c3290');stroke('#f3bd8b',2);
    c.save();c.setLineDash([2,7]);circle(rx,ry,69);stroke('#efbf9870');c.restore();
    c.beginPath();c.moveTo(422,288);c.lineTo(432,253);c.lineTo(455,231);
    c.lineTo(475,222);c.lineTo(507,231);c.lineTo(529,252);c.lineTo(539,291);
    c.lineTo(518,314);c.lineTo(471,323);c.lineTo(439,311);c.closePath();
    fill(grad(443,227,508,320,[[0,'#baaa8e'],[.52,'#776f60'],[1,'#414b47']]));
    c.beginPath();c.moveTo(432,253);c.lineTo(455,231);c.lineTo(475,222);
    c.lineTo(507,231);c.lineTo(490,253);c.lineTo(455,273);c.closePath();fill('#d7c6a2');
    c.beginPath();c.moveTo(490,253);c.lineTo(507,231);c.lineTo(529,252);
    c.lineTo(539,291);c.lineTo(517,284);c.closePath();fill('#62645a');
    c.beginPath();c.moveTo(422,288);c.lineTo(455,273);c.lineTo(463,301);
    c.lineTo(471,323);c.lineTo(439,311);c.closePath();fill('#5d5e52');
    c.beginPath();c.moveTo(444,253);c.lineTo(464,238);c.lineTo(482,235);stroke('#eee0b7',2);
    text('礁石',480,282,27,'#fff0ce','center');

    for(const p of wake){
      const age=t-p.t,r=5+age*20;
      c.save();c.translate(p.x,p.y);c.rotate(p.a);
      c.globalAlpha=.52*Math.max(0,1-age/1.15);
      c.beginPath();c.moveTo(-5,-r);c.quadraticCurveTo(-16,0,-5,r);
      stroke('#c0f3d9',1.35);c.restore();
    }
    if(phase==='ready'){
      const r=26+pulse*4;
      circle(x,y,r);stroke('#ffdfac85',1.5);
      text('按住拖船',140,323,24,'#ffe9be','center');
    }
    if(reason==='触礁'){
      circle(x,y,26+pulse*4);stroke('#ff9f78',2);
    }
    c.save();c.translate(x,y);c.rotate(angle);
    oval(-2,5,30,15);fill('#062d36a0');
    c.beginPath();c.moveTo(29,0);c.bezierCurveTo(16,-15,-6,-18,-23,-11);
    c.quadraticCurveTo(-28,0,-23,11);c.bezierCurveTo(-6,18,16,15,29,0);
    c.closePath();fill(grad(0,-15,0,15,[[0,'#ff865c'],[.52,'#c44836'],[1,'#852d29']]));
    stroke('#ffbe85',1.65);
    c.beginPath();c.moveTo(21,0);c.quadraticCurveTo(8,-10,-19,-8);
    c.lineTo(-19,8);c.quadraticCurveTo(8,10,21,0);fill('#693c33');
    box(-10,-9,17,18,4,grad(-10,-9,7,9,[[0,'#fff0bd'],[1,'#bd905c']]));
    for(let j=-7;j<7;j+=4)line(j,-7,j,7,'#8d5e4766');
    line(-20,-5,-20,5,'#f0b47b',2);
    line(11,0,19,0,'#ffd29d',2);
    c.restore();

    box(31,22,67,58,10,'#9f463a');
    c.beginPath();c.roundRect(37,28,55,46,6);stroke('#f8dbac99');
    for(let j=0;j<3;j++){
      c.beginPath();c.moveTo(46,41+j*9);c.bezierCurveTo(57,33+j*9,67,49+j*9,83,41+j*9);
      stroke('#fbe4b6',2.3);
    }
    text('运河',117,51,38,'#1e3f3e');
    line(224,34,224,69,'#a79574');
    text('绕礁靠泊',247,52,25,'#4f6256');
    box(780,22,148,59,12,'#1b4747');
    text('分数',798,52,24,'#e3ead0');
    line(855,35,855,68,'#85a797',1);
    text(String(score),892,53,34,'#ffe4ac','center');

    text('按住船身',111,483,24,'#344e47');
    line(223,483,254,483,'#85775f',1.5);
    line(249,477,255,483,'#85775f',1.5);
    line(255,483,249,489,'#85775f',1.5);
    text('拖行绕礁',277,483,24,'#344e47');
    line(389,483,420,483,'#85775f',1.5);
    line(415,477,421,483,'#85775f',1.5);
    line(421,483,415,489,'#85775f',1.5);
    text('圈内松手',443,483,24,'#344e47');
    line(633,466,633,499,'#a79574');
    text('靠泊得 3 分',731,483,24,'#775042','center');

    if(phase==='won'||phase==='lost'){
      const won=phase==='won',accent=won?'#b6edb9':'#ffc29a';
      box(258,362,444,87,16,'#092c36a0');
      box(258,355,444,87,16,grad(258,355,702,442,[[0,'#103238'],[1,'#205452']]));
      c.beginPath();c.roundRect(263,360,434,77,12);stroke(accent,1);
      circle(300,399,16);stroke(accent,1.5);
      c.beginPath();
      if(won){c.moveTo(292,399);c.lineTo(298,405);c.lineTo(309,392);}
      else{c.moveTo(294,393);c.lineTo(306,405);c.moveTo(306,393);c.lineTo(294,405);}
      stroke(accent,2);
      text(won?'靠泊成功':reason,329,399,30,'#fff1d5');
      box(548,377,128,43,9,accent);
      text('点击重玩',612,399,24,'#173e3d','center');
    }
  }
  return {step,draw,event,state};
}