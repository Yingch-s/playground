"use strict";
// Injected only in the isolated browser. Return geometry, never text or images from the game.
module.exports=function observeText() {
  if(window===window.top)return;
  const proto=CanvasRenderingContext2D.prototype;
  const draw=proto.fillText,clear=proto.clearRect,measure=proto.measureText;
  // Phaser clears its display canvas after rendering the offscreen board.
  // Clear our observations only when the context that drew the text starts a new frame.
  let boxes=[],board=null;
  Object.defineProperty(window,"__layoutSample",{value:()=>boxes.slice(0,80)});
  proto.clearRect=function(x,y,w,h){
    if(this===board && x===0 && y===0 && w===960 && h===540)boxes=[];
    return clear.apply(this,arguments);
  };
  proto.fillText=function(text,x,y,maxWidth){
    const result=draw.apply(this,arguments);
    if(this.canvas.width!==960||this.canvas.height!==540||this.globalAlpha<.55||boxes.length>=80)return result;
    board=this;
    const value=String(text);
    if(!value.trim()||value.length>240)return result;
    const m=measure.call(this,value), t=this.getTransform();
    if(!m.width || Math.abs(t.b)>.001 || Math.abs(t.c)>.001 || t.a<=0 || t.d<=0)return result;
    const scale=maxWidth>0?Math.min(1,maxWidth/m.width):1;
    const font=Number(this.font.match(/([\d.]+)px/)?.[1]||0)*t.d;
    const box=[(+x-m.actualBoundingBoxLeft*scale)*t.a+t.e,
      (+y-m.actualBoundingBoxAscent)*t.d+t.f,
      (+x+m.actualBoundingBoxRight*scale)*t.a+t.e,
      (+y+m.actualBoundingBoxDescent)*t.d+t.f,font,value.trim().length];
    if(box.every(Number.isFinite))boxes.push(box.map(Math.round));
    return result;
  };
};
