"use client";

import {useEffect, useId, useState, type FormEvent} from "react";
import {errorMessage} from "./client-api";

// Preview grants belong to the old session even when another tab shares
// the newly rotated cookie. Send a timestamp only, never a credential.
const rotation="playground.session.rotated";
export function useSessionRotation(refresh:()=>void){
  useEffect(()=>{
    const receive=(e:StorageEvent)=>{if(e.key===rotation)refresh();};
    window.addEventListener(rotation,refresh);
    window.addEventListener("storage",receive);
    return ()=>{
      window.removeEventListener(rotation,refresh);
      window.removeEventListener("storage",receive);
    };
  },[refresh]);
}

type Props={
  submit:(path:string,body:object)=>Promise<unknown>;
  busy:boolean;
  setBusy:(busy:boolean)=>void;
};

function Secret({title,name,auto,disabled}:{title:string;name:string;auto:string;disabled:boolean}){
  const [visible,setVisible]=useState(false);
  const id=useId();
  return <div className="field">
    <label htmlFor={id}>{title}</label>
    <div className="row entry">
      <input id={id} name={name} autoComplete={auto} required disabled={disabled}
        type={visible?"text":"password"} maxLength={128}
        minLength={auto==="new-password"?8:1} placeholder={auto==="current-password"?"请输入当前密码":"8 至 128 个字符"}/>
      <button type="button" className="reveal" disabled={disabled} aria-label={(visible?"隐藏":"显示")+title}
        onClick={()=>setVisible(!visible)}>{visible?"隐藏":"显示"}</button>
    </div>
  </div>;
}

export function SecurityForm({submit,busy,setBusy}:Props){
  const [change,setChange]=useState(true);
  const [error,setError]=useState("");
  const [saved,setSaved]=useState("");
  const [generation,setGeneration]=useState(0);
  async function apply(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(busy)return;
    const fields=new FormData(e.currentTarget);
    const current_password=String(fields.get("current_password")??"");
    const new_password=String(fields.get("new_password")??"");
    const confirm_password=String(fields.get("confirm_password")??"");
    setError("");setSaved("");
    if(change && new_password!==confirm_password){setError("两次输入的新密码不一致。");return;}
    if(change && current_password===new_password){setError("新密码需与当前密码不同。");return;}
    setBusy(true);
    try{
      await submit(change?"password":"logout-others",change?{current_password,new_password,confirm_password}:{current_password});
      window.dispatchEvent(new Event(rotation));
      try {localStorage.setItem(rotation,String(Date.now()));} catch {}
      setSaved(change?"密码已更新，其他设备已退出。":"其他设备已退出。");
      setGeneration(n=>n+1);
    }catch(e){setError(errorMessage(e));}
    finally{setBusy(false);}
  }
  const action=change?"修改密码":"退出其他设备";
  return <form method="post" className="vstack safetyForm" key={String(change)+generation} onSubmit={apply}>
    <small>{change?"修改密码后，其他设备需要重新登录。":"保留当前浏览器的登录状态，其他设备将立即退出。"}</small>
    <Secret title="当前密码" name="current_password" auto="current-password" disabled={busy}/>
    {change&&<>
      <Secret title="新密码" name="new_password" auto="new-password" disabled={busy}/>
      <Secret title="确认新密码" name="confirm_password" auto="new-password" disabled={busy}/>
    </>}
    {error&&<p role="alert" className="formError">{error}</p>}
    {saved&&<p role="status" className="cyan">{saved}</p>}
    <button className="primary" disabled={busy} type="submit">{busy?"正在保存…":action}</button>
    <button className="cyan" disabled={busy} type="button" onClick={()=>{setChange(!change);setError("");setSaved("");}}>
      {change?"退出其他设备":"返回修改密码"}</button>
  </form>;
}
