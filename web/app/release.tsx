"use client";

import {useState,useRef,useEffect,type FormEvent} from "react";
import {send,errorMessage} from "./client-api";
import {AuthorShare} from "./sharing";
import {Icon} from "./shared";
import type {Job,ReleaseInfo} from "./job";

export const releaseLabels:Record<string,string>={
  pending:"等待审核",approved:"已通过",rejected:"退回修改",cancelled:"已撤回",outdated:"需重新送审"
};

export function Publish({job,cover,close}:{job:Job;cover:string;close:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const id=useRef("");
  const old=job.review?.snapshot;
  const [small,setSmall]=useState(false);
  const [form,setForm]=useState<ReleaseInfo["snapshot"]>({
    title:old?.title||job.title.slice(0,40),description:old?.description||job.description.slice(0,200),
    controls:old?.controls||job.controls,author:old?.author||job.nickname,tag:old?.tag||job.tag||"休闲",
    visibility:old?.visibility||job.visibility||"public"
  });
  function field(key:keyof typeof form,value:string){
    setForm(f=>({...f,[key]:value}));id.current="";setError("");
  }
  useEffect(()=>{
    const dialog=ref.current!;
    dialog.showModal();
    return ()=>dialog.close();
  },[]);
  async function submit(e:FormEvent){
    e.preventDefault();
    if(busy)return;
    setBusy(true);
    try {
      id.current ||= crypto.randomUUID();
      await send("jobs/"+job.id+"/review",{...form,request_id:id.current,version:job.version_id,revision:job.revision});
      location.reload();
    }catch(err){setBusy(false);setError(errorMessage(err));}
  }
  return <dialog ref={ref} className="access submission" aria-labelledby="publish-heading"
    onCancel={e=>{e.preventDefault();if(!busy)close();}}>
    <div className="accessBody">
      <header className="between"><h2 id="publish-heading">提交发布审核</h2>
        <button className="icon" aria-label="关闭" disabled={busy} onClick={close}><Icon name="close"/></button></header>
      <form className="submitGrid" onSubmit={submit}>
        <section className="vstack">
          <div className="scopeTabs cropChoice" aria-label="预览裁切">
            <button type="button" aria-pressed={!small} onClick={()=>setSmall(false)}>分享横幅</button>
            <button type="button" aria-pressed={small} onClick={()=>setSmall(true)}>小卡片</button>
          </div>
          <div className={"releaseCard"+(small?" smallCard":"")}>
            <img src={cover} alt="候选封面"/>
            <div><span className="genre">{form.tag||"标签"}</span><h3>{form.title||"游戏名"}</h3>
            <small>创作者 · {form.author||"公开署名"}</small><p>{form.description}</p></div>
          </div>
          <div className="scopeTabs" aria-label="可见范围">
            <button type="button" aria-pressed={form.visibility==="public"} onClick={()=>field("visibility","public")}>公开展示</button>
            <button type="button" aria-pressed={form.visibility==="link"} onClick={()=>field("visibility","link")}>仅持链接</button>
          </div>
          <small>{form.visibility==="public"?"审核通过后会出现在发现页。":"审核通过后可生成专用链接，不出现在发现页。"}
            {job.published_version_id?"当前版本在审批期间保持原状。":"审批前仅你和审核人员可见。"}
            {job.asset_id?"游玩时可看到你上传的图片。":""}</small>
        </section>
        <div className="vstack">
          <label className="field">游戏名<input className="entry" required value={form.title} maxLength={40} onChange={e=>field("title",e.target.value)}/></label>
          <div className="row"><label className="field grow">公开署名<input className="entry" required value={form.author} minLength={2} maxLength={24} onChange={e=>field("author",e.target.value)}/></label>
          <label className="field grow">标签<input className="entry" required value={form.tag} maxLength={12} onChange={e=>field("tag",e.target.value)}/></label></div>
          <label className="field">简介<textarea className="entry" rows={3} required value={form.description} maxLength={200} onChange={e=>field("description",e.target.value)}/></label>
          <label className="field">操作提示<textarea className="entry" rows={2} required minLength={2} value={form.controls} maxLength={240} onChange={e=>field("controls",e.target.value)}/></label>
          {error&&<p role="alert" className="formError">{error}</p>}
          <button className="primary" disabled={busy}>{busy?"正在提交…":"确认送审"}</button>
        </div>
      </form>
    </div>
  </dialog>;
}

export function ReleaseStatus({job}:{job:Job}) {
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const r=job.review;
  return <>
    {r&&<section className={"releaseStatus "+r.status}>
      <div className="between wrap"><b>{r.legacy?"存量作品补审 · ":""}{releaseLabels[r.status]} · {r.snapshot.title}</b>
        <small>{new Date(r.decided_at||r.created_at).toLocaleString("zh-CN")}</small></div>
      <small>{r.snapshot.author} · {r.snapshot.visibility==="public"?"公开展示":"仅持链接"}</small>
      {r.reason&&<p>{r.reason}</p>}
      {r.status==="pending"&&<div className="between wrap"><p>可以继续做新草稿，已提交的版本不会改变。</p>
        {!r.legacy&&<button className="linebtn" disabled={busy} onClick={async()=>{
          if(!window.confirm("撤回这次送审？已有公开版本不会改变。"))return;
          setBusy(true);
          try{await send("reviews/"+r.id+"/withdraw",{});location.reload();}
          catch(err){setBusy(false);setError(errorMessage(err));}
        }}>撤回送审</button>}</div>}
      {error&&<p role="alert" className="formError">{error}</p>}
    </section>}
    {job.pending_job&&job.pending_job!==job.id&&<a className="back" href={"/create?job="+job.pending_job}>已有其他版本待审，查看审核进度 →</a>}
    {!job.can_submit&&!job.pending_job&&<p className="dim">草稿已保存。暂无可独立审核的管理员，请联系平台负责人后再提交。</p>}
    <AuthorShare job={job}/>
  </>;
}

type Notice=Pick<ReleaseInfo,"id"|"status"|"reason"> & {job_id:string;title:string};
export function Inbox(){
  const [items,setItems]=useState<Notice[]>([]);
  const [error,setError]=useState("");
  useEffect(()=>{
    let alive=true;
    const update=()=>send<Notice[]>("inbox",{},"GET").then(list=>{if(alive)setItems(list);}).catch(()=>{});
    update();
    const timer=window.setInterval(update,30000);
    return ()=>{alive=false;clearInterval(timer);};
  },[]);
  if(!items.length)return null;
  return <section className="noticeList vstack">
    <b>审核通知 · {items.length}</b>
    {items.map(item=><div key={item.id} className="between">
      <a className="grow" href={"/create?job="+item.job_id}>{releaseLabels[item.status]} · {item.title}{item.reason?" · "+item.reason:""}</a>
      <button className="back" onClick={async()=>{
        try{await send("inbox/"+item.id+"/read",{});setItems(rows=>rows.filter(r=>r.id!==item.id));}
        catch(err){setError(errorMessage(err));}
      }}>标为已读</button>
    </div>)}
    {error&&<p role="alert">{error}</p>}
  </section>;
}
