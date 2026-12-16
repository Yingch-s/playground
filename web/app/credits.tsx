"use client";

import {useEffect,useRef,useState} from "react";
import {send,errorMessage} from "./client-api";
import {Icon} from "./shared";

import {Entries,bj,type Statement} from "./entries";
export {creditLabel,type State} from "./entries";
type Summary=Statement & {reset_at:string;block:string;unencrypted:boolean};
export function useCredits(trigger?:string){
  const [info,setInfo]=useState<Summary>();
  const [error,setError]=useState("");
  const [check,setCheck]=useState(0);
  useEffect(()=>{
    let live=true;
    async function load(){
      try{
        const data=await send<Summary>("quota",{},"GET");
        if(live){setInfo(data);setError("");}
      }catch(e){if(live)setError(errorMessage(e));}
    }
    const refresh=()=>{if(!document.hidden)load();};
    load();
    window.addEventListener("focus",refresh);
    const timer=window.setInterval(refresh,60000);
    return ()=>{live=false;window.removeEventListener("focus",refresh);window.clearInterval(timer);};
  },[trigger,check]);
  const blocked=(!info||error)?"暂时无法确认余额":info.block||(info?.account.paused?"账号已暂停生成":info?.account.remaining===0?"今日可用次数不足":"");
  return {info,error,refresh:()=>setCheck(n=>n+1),blocked};
}

export function CreditLine({credits,free=false,compact=false}:{credits:ReturnType<typeof useCredits>;free?:boolean;compact?:boolean}){
  const {info,error,blocked,refresh}=credits;
  const dialog=useRef<HTMLDialogElement>(null);
  const a=info?.account;
  return <div className="creditWrap"><div className="creditLine">
    <span>{free?"仅重传文件，不扣次数。":"本次占用 1 次，失败或取消会退回。"}</span>
    {a?<><span>今日剩余 <b>{a.remaining??"不限"}</b>{a.held>0&&" · 使用中 "+a.held+" 次"}</span>
      <span>{compact?"北京时间零点重置":"每天北京时间 00:00 重置"}</span>
      <button type="button" className="cyan" onClick={()=>{refresh();dialog.current?.showModal();}}>额度明细</button></>:
       <small>{error||"正在核对余额…"}</small>}
  </div>
  {!free&&info?.unencrypted&&<small className="creditWarning">当前生成请求未经加密传输，请勿提交敏感内容。</small>}
  {!free&&((info&&blocked)||error)&&<div className="creditWarning" role="status">{error||blocked}
    <button type="button" onClick={refresh}>重新查询</button></div>}
  <dialog className="access creditSheet" ref={dialog} aria-label="创作额度">
    <div className="accessBody"><div className="between"><h2>创作额度</h2><button type="button" className="icon"
      onClick={()=>dialog.current?.close()} aria-label="关闭额度明细"><Icon name="close"/></button></div>
    {info&&<><p className="muted">下次重置 {bj(info.reset_at)}（北京时间）</p><Entries statement={info}/></>}
    </div>
  </dialog></div>;
}
