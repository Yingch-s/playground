"use client";

import {useEffect,useRef,useState} from "react";
import {send,errorMessage} from "./client-api";
import {Icon} from "./shared";

export type AccountBalance={id:string;allocation:number|null;adjustment:number;held:number;spent:number;
  paused:boolean;remaining:number|null;display_name:string;revision:number;role:"creator"|"maintainer";daily_limit:number|null};
export type State="held"|"spent"|"released"|"exempt";
export const creditLabel:Record<State,string>={held:"预占 1 次",spent:"已结算 1 次",released:"已退回 1 次",exempt:"不扣次"};
export type Statement={account:AccountBalance;tasks:{job_id:string;reserved_at:string;settled_at:string|null;
  day:string;title:string|null;state:State;is_edit:boolean;retry_of:string|null;billing_mode:string}[];
  changes:{created_at:string;delta:number;before:number|null;after:number|null;paused:boolean;allocation:number|null}[]};
type Summary=Statement & {reset_at:string;block:string;insecure_demo:boolean};
const bj=(ts:string)=>new Date(ts).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",timeZone:"Asia/Shanghai"});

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
  const blocked=info?.block||(info?.account.paused?"账号已暂停生成":info?.account.remaining===0?"今日可用次数不足":"");
  return {info,error,refresh:()=>setCheck(n=>n+1),blocked};
}

export function Entries({statement,admin=false}:{statement:Statement;admin?:boolean}){
  const a=statement.account;
  return <div className="creditEntries">
    <div className="creditTally">{[["每日分配",a.allocation??"未设"],["今日调整",a.adjustment>0?"+"+a.adjustment:a.adjustment],
      ["已结算",a.spent],["预占",a.held],["可用",a.remaining??"未设限"]].map(([k,v])=><div key={k}><small>{k}</small><strong>{v}</strong></div>)}</div>
    <small>每天北京时间 00:00 重置。预占计入提交当天，失败和取消自动退回。自动修复、试玩和送审不额外计次。</small>
    <h3>近期创作</h3>
    {statement.tasks.length===0&&<small>启用后还没有创作记录</small>}
    {statement.tasks.map(t=>{
      const label=t.title||(t.billing_mode==="upload"?"文件重传":t.billing_mode==="support"?"管理员排障":t.retry_of?"重新尝试":t.is_edit?"修改游戏":"新建游戏");
      return <div className="creditRow" key={t.job_id}><div className="grow">
        {admin?<b>{label}</b>:<a href={"/create?job="+t.job_id}>{label}</a>}
        <small>{bj(t.reserved_at)} · {t.job_id.slice(0,8)}</small>
      </div><div><b>{creditLabel[t.state]}</b>{t.settled_at&&<small>{bj(t.settled_at)}</small>}</div></div>;
    })}
    {statement.changes.length>0&&<h3>额度调整</h3>}
    {statement.changes.map((t,i)=><div key={i} className="creditRow"><div>
      {t.paused?"暂停生成":t.delta?"当日调整 "+(t.delta>0?"+":"")+t.delta:"每日分配 "+(t.allocation??"未设限")}
      <small>{bj(t.created_at)}</small></div><span>{t.before??"未设限"} → {t.after??"未设限"}</span></div>)}
  </div>;
}

export function CreditLine({credits,free=false,compact=false}:{credits:ReturnType<typeof useCredits>;free?:boolean;compact?:boolean}){
  const {info,error,blocked,refresh}=credits;
  const dialog=useRef<HTMLDialogElement>(null);
  const a=info?.account;
  return <div className="creditWrap"><div className="creditLine">
    <span>{free?"仅重传文件 · 0 次":"本次预占 1 次"}</span>
    {a?<><span>可用 <b>{a.remaining??"未设限"}</b> · 预占 {a.held}</span>
      {!compact&&<span>北京时间 00:00 重置</span>}
      <button type="button" className="cyan" onClick={()=>{refresh();dialog.current?.showModal();}}>额度明细</button></>:
       <small>{error||"正在核对余额…"}</small>}
  </div>
  {!free&&info?.insecure_demo&&<small className="creditWarning">邀请演示使用临时 HTTP 模型接口，请只提交可公开的创意和素材。</small>}
  {!free&&(blocked||error)&&<div className="creditWarning" role="status">{blocked||error}
    <button type="button" onClick={refresh}>重新查询</button></div>}
  <dialog className="access creditSheet" ref={dialog} aria-label="创作额度">
    <div className="accessBody"><div className="between"><h2>创作额度</h2><button type="button" className="icon"
      onClick={()=>dialog.current?.close()} aria-label="关闭额度明细"><Icon name="close"/></button></div>
    {info&&<><p className="muted">下次重置 {bj(info.reset_at)}（北京时间）</p><Entries statement={info}/></>}
    </div>
  </dialog></div>;
}
