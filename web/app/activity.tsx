"use client";

import {useEffect,useRef,useState} from "react";
import {errorMessage,send} from "./client-api";
import {remember,returnPath,type NavSource} from "./discovery";
import type {Game} from "./catalog";

export type PlaySignal="open"|"loaded"|"ready"|"start"|"complete"|"replay"|"next"|"failed";
export const reactions = {fun:"好玩",unclear:"没看懂",hard:"太难",stuck:"卡住了"} as const;
type Reaction=keyof typeof reactions;
type Visit={game_id:string;version:string;visit:string;access?:string;source:NavSource;device:"touch"|"desktop";events:PlaySignal[]};
const tabId=(game:Game)=>{
  const key="playground.visit."+game.id+"."+game.version;
  const at=Date.now();
  const visit=crypto.randomUUID();
  try{
    const old=JSON.parse(sessionStorage.getItem(key)||"{}");
    if(old.at>at-30*60*1000&&old.at<=at&&typeof old.visit==="string"&&old.visit.length===36)return old.visit;
    sessionStorage.setItem(key,JSON.stringify({at,visit}));
  }catch{}
  return visit;
};

export function usePlaySession(game:Game) {
  const [ready,setReady]=useState(false);
  const [failed,setFailed]=useState(false);
  const [finished,setFinished]=useState(false);
  const [touch,setTouch]=useState(false);
  const [back,setBack]=useState("/");
  const action=useRef<(s:PlaySignal)=>void>(()=>{});
  const visit=useRef<Visit|undefined>(undefined);
  useEffect(()=>{
    const nav=returnPath(game);
    const mobile=matchMedia("(pointer:coarse)").matches;
    setBack(nav.back);
    setTouch(mobile);
    const data:Visit={game_id:game.id,version:game.version,access:game.access,source:nav.source,
      device:mobile?"touch":"desktop",visit:window.isSecureContext?tabId(game):"",events:["open"]};
    if(!navigator.webdriver && data.visit)visit.current=data;
    let timer=0,dirty=true;
    const flush=()=>{
      window.clearTimeout(timer);
      if(!dirty||!visit.current)return;
      dirty=false;
      // Cumulative flags make out-of-order delivery safe. Counters never block the game.
      void fetch("/api/play/events",{method:"POST",credentials:"same-origin",keepalive:true,cache:"no-store",
        headers:{"Content-Type":"application/json","X-Playground-Request":"1"},
        body:JSON.stringify(data)}).catch(()=>{dirty=true;});
    };
    const schedule=()=>{window.clearTimeout(timer);timer=window.setTimeout(flush,180);};
    action.current=(event:PlaySignal)=>{
      if(event==="ready"){setReady(true);setFailed(false);}
      if(event==="failed")setFailed(true);
      if(event==="complete")setFinished(true);
      if(event==="start"||event==="replay")setFinished(false);
      if(data.events.includes(event))return;
      if(event==="start"||event==="complete")remember(game);
      data.events.push(event);
      dirty=true;
      if(event==="next")flush();else schedule();
    };
    schedule();
    window.addEventListener("pagehide",flush);
    return ()=>{
      window.clearTimeout(timer);
      window.removeEventListener("pagehide",flush);
      action.current=()=>{};
      visit.current=undefined;
    };
  },[game]);
  return {signal:(s:PlaySignal)=>action.current(s),finished,ready,failed,touch,back,visit};
}

export function Feedback({session}:{session:ReturnType<typeof usePlaySession>}){
  const [busy,setBusy]=useState(false);
  const [sent,setSent]=useState<Reaction>();
  const [message,setMessage]=useState("");
  if(!session.ready&&!session.failed)return null;
  async function react(feedback:Reaction){
    if(busy||sent)return;
    const visit=session.visit.current;
    if(!visit){setMessage("当前浏览器未开启反馈统计。");return;}
    setBusy(true);
    try{
      const result=await send<{recorded:boolean}>("play/events",{...visit,feedback});
      if(result.recorded){setSent(feedback);setMessage("谢谢，作者会看到这条反馈。");}
      else setMessage("作者和管理员的试玩不计入反馈。");
    }catch(e){setMessage(errorMessage(e));}
    finally{setBusy(false);}
  }
  return <section className="reactions">
    <h3>这一局怎么样？</h3>
    <div>{(Object.keys(reactions) as Reaction[]).map(key=>
      <button key={key} disabled={busy||!!sent} type="button" aria-pressed={sent===key}
        onClick={()=>react(key)}>{reactions[key]}</button>)}</div>
    {message&&<small role="status">{message}</small>}
  </section>;
}
