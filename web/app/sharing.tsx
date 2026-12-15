"use client";

import {useEffect,useRef,useState} from "react";
import {QRCodeSVG} from "qrcode.react";
import {Icon} from "./shared";
import {send,errorMessage} from "./client-api";
import type {Job} from "./job";

export function ShareButton({name,id,token,restricted=false}:{name:string;id:string;token?:string;restricted?:boolean}){
  const ref=useRef<HTMLDialogElement>(null);
  const [url,setUrl]=useState("");
  const [result,setResult]=useState("");
  const [native,setNative]=useState(false);
  const input=useRef<HTMLInputElement>(null);
  function open(){
    const secret=token||location.hash.slice(1);
    if(restricted&&!/^[A-Za-z0-9_-]{43}$/.test(secret))return;
    setUrl(location.origin+(restricted?"/s#"+secret:"/play/"+id));
    setNative(typeof navigator.share==="function");
    setResult("");
    ref.current?.showModal();
  }
  return <>
    <button type="button" className="linebtn shareButton" onClick={open}>
      <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        <circle cx="6" cy="12" r="3"/><circle cx="18" cy="5" r="3"/><circle cx="18" cy="19" r="3"/><path d="m9 10.5 6-4M9 13.5l6 4"/>
      </svg>分享游戏</button>
    <dialog className="access shareDialog" ref={ref} aria-label="分享游戏" onClose={()=>setUrl("")}>
      <div className="accessBody vstack">
        <div className="between"><h2 className="ellipsis">{name}</h2>
          <button type="button" className="icon" aria-label="关闭分享" onClick={()=>ref.current?.close()}><Icon name="close"/></button></div>
        <p className="dim">{restricted?"仅持链接可玩。收到链接的人也可转发，请只分享给信任的人。":"扫码打开，无需登录。更新通过审核后，这个链接会打开新版。"}</p>
        {url&&<QRCodeSVG className="shareQR" value={url} size={192} level="M" marginSize={4} title="游戏二维码"/>}
        <input className="entry" ref={input} aria-label="游戏链接" value={url} onFocus={e=>e.currentTarget.select()} readOnly/>
        <div className="row"><button className="primary grow" type="button" onClick={async()=>{
          try{await navigator.clipboard.writeText(url);setResult("已复制链接");}
          catch{input.current?.select();setResult("已选中链接，请复制后分享。");}
        }}>复制链接</button>
        {native&&<button type="button" className="linebtn grow" onClick={async()=>{
          try{await navigator.share({title:name,url});}
          catch(e){if((e as Error).name!=="AbortError")setResult("这台设备暂时无法调用系统分享，可直接复制链接。");}
        }}>系统分享</button>}</div>
        {result&&<small role="status" className="cyan">{result}</small>}
      </div>
    </dialog>
  </>;
}

export function AuthorShare({job}:{job:Job}){
  const [link,update]=useState<{link_id:string|null;token?:string}>({link_id:job.link_id});
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{update({link_id:job.link_id});setError("");},[job.id,job.version_id,job.link_id]);
  if(job.publication!=="published")return null;
  const name=job.live_title||job.title;
  if(job.visibility==="public")return <div className="row wrap"><a className="primary" href={"/play/"+job.game_id}>打开游玩页</a>
    <ShareButton name={name} id={job.game_id}/></div>;
  async function change(action:"create"|"rotate"|"revoke"){
    if(action!=="create"&&!window.confirm("之前的链接和授权将立即失效，确定"+(action==="rotate"?"更换":"撤销")+"？"))return;
    setBusy(true);setError("");
    try{update(await send("shares/manage",{job_id:job.id,observed:link.link_id,action}));}
    catch(e){setError(errorMessage(e));}
    finally{setBusy(false);}
  }
  return <section className="linkManager vstack">
    <b>仅持链接可玩 · {link.link_id?"链接有效":"尚未分享"}</b>
    <small>{link.token?"请立即复制并妥善保存。离开当前页面后无法再查看这条链接。":
      link.link_id?"之前的链接仍然有效。若忘记地址，可以更换链接。":"生成后可发给朋友。不会出现在公开列表中。"}</small>
    <div className="row wrap">
      {link.token&&<ShareButton name={name} id={job.game_id} restricted token={link.token}/>}
      {link.link_id?<><button className="linebtn" disabled={busy} onClick={()=>change("rotate")}>更换链接</button>
        <button className="back" disabled={busy} onClick={()=>change("revoke")}>撤销链接</button></>:
        <button className="primary" disabled={busy} onClick={()=>change("create")}>生成分享链接</button>}
    </div>
    {error&&<p className="formError" role="alert">{error}</p>}
  </section>;
}
