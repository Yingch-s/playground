import type {Game} from "./catalog";

export const controls = ["点按","滑动","拖动","长按","键盘"] as const;
const legacyKeys = ["playground.recent.v1","playground.favorites.v1"];
export function hasLegacy(){
  try{return legacyKeys.some(key=>localStorage.getItem(key)!==null);}catch{return false;}
}
export function removeLegacy(){
  try{legacyKeys.forEach(key=>localStorage.removeItem(key));return true;}catch{return false;}
}
export function listKey(type:"recent"|"favorites",owner:string){
  return "playground."+type+".v2."+owner;
}
const returnKey = "playground.navigation.v1";

// Published instructions are the only consistent source across legacy and current packages.
export function controlTypes(game:Game): string[] {
  const text = [game.controls,...game.tags].join(" ");
  const drag = /拖|移动鼠标|随手指|drag/i.test(text);
  const swipe = /划|滑动|滑一|滑屏|swipe/i.test(text);
  const hold = /长按|蓄力|hold/i.test(text) || (!drag && !swipe && /按住/.test(text));
  const tap = /点击|点按|轻点|单击|点触|点选|点一下|连点|触碰|拍击|tap|click|(?:^|[，。；\s])点[^数]/i.test(text);
  const keys = /方向键|空格|按键|键盘|↑|↓|←|→|WASD|space|arrow/i.test(text);
  return controls.filter((_,i)=>[tap,swipe,drag,hold,keys][i]);
}
export const touchFriendly=(game:Game)=>controlTypes(game).some(c=>c!=="键盘");

export function firstMove(game:Game,touch:boolean){
  const sentences=game.controls.trim().split(/[。；！\n]/).filter(Boolean);
  const instruction=touch ? sentences.find(t=>/点|手指|滑|触屏|拖|按住|划/.test(t)) : sentences[0];
  return instruction || sentences[0] || game.description;
}

export function readList(key:string):string[]{
  try{
    const ids:unknown=JSON.parse(localStorage.getItem(key)||"[]");
    if(Array.isArray(ids))return [...new Set(ids.filter(x=>typeof x==="string"&&/^[a-z0-9-]{1,64}$/.test(x)))];
  }catch{}
  return [];
}

export function remember(game:Game,owner:string){
  if(game.access)return;
  const key=listKey("recent",owner);
  try{
    localStorage.setItem(key,JSON.stringify([game.id,...readList(key).filter(id=>id!==game.id)].slice(0,12)));
  }catch{}
}

export type NavSource="discover"|"recent"|"next"|"direct"|"link";
export function enterGame(game:Game, source:NavSource, target?:string){
  if(game.access)return;
  try{
    const back=target || "/"+location.search+(location.hash==="#saved"?"#saved":"");
    sessionStorage.setItem(returnKey,JSON.stringify({id:game.id,source,back,at:Date.now()}));
  }catch{}
}
export function returnPath(game:Game):{back:string;source:NavSource}{
  if(game.access)return {back:"/",source:"link"};
  try{
    const {id,source,back,at}=JSON.parse(sessionStorage.getItem(returnKey)||"{}");
    if(id===game.id && ["discover","recent","next"].includes(source) && Date.now()-at<60*60*1000 &&
       typeof back==="string" && /^\/([?#]|$)/.test(back)){
      const url=new URL(back,location.origin);
      const params=new URLSearchParams();
      for(const k of ["q","tag","mode","sort"]){
        const value=url.searchParams.get(k);
        if(value)params.set(k,value.slice(0,160));
      }
      return {source,back:"/"+(params.size?"?"+params:"")+(url.hash==="#saved"?"#saved":"")};
    }
  }catch{}
  return {back:"/",source:"direct"};
}
