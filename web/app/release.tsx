"use client";

import {useState,useRef,useEffect,useContext,type FormEvent} from "react";
import {send,errorMessage} from "./client-api";
import {AuthorShare} from "./sharing";
import {Icon} from "./shared";
import type {Job} from "./job";
import {Viewer} from "./account";
import {cropStyle,frameNames,frameURL,releaseLabels,type ReleaseInfo,type Artwork,type Scene} from "./labels";

function publicStatus(r:Pick<ReleaseInfo,"auto_revision"|"status">){
  return r.status==="approved"?"已发布":releaseLabels[r.status];
}

function CoverEditor({cover,frames,value,onChange,privateLink}:{
  cover:string;frames:Scene[];value:Artwork;onChange:(art:Artwork)=>void;privateLink:boolean;
}){
  const [failed,setFailed]=useState("");
  const src=frameURL(cover,value.frame);
  const image=src===failed?<span>封面暂不可用</span>:<img src={src} alt="" onError={()=>setFailed(src)}
    style={cropStyle(value)}/>;
  return <div className="coverEditor">
    <div className="between"><b>游戏封面</b>
      <button type="button" className="helpLink" onClick={()=>onChange({...value,x:50,y:50,zoom:100})}>重置裁切</button></div>
    {frames.length>1&&<div className="scopeTabs cropChoice" aria-label="选择画面">
      {frames.map(frame=><button type="button" key={frame} aria-pressed={frame===value.frame}
        onClick={()=>onChange({...value,frame})}>{frameNames[frame]}</button>)}
    </div>}
    <button type="button" className="focusPicker" aria-label="点击画面设置焦点"
      onClick={e=>{
        if(!e.detail)return;
        const box=e.currentTarget.getBoundingClientRect();
        const pct=(n:number)=>Math.min(100,Math.max(0,Math.round(100*n)));
        onChange({...value,x:pct((e.clientX-box.x)/box.width),y:pct((e.clientY-box.y)/box.height)});
      }}>
      {src!==failed?<img src={src} alt="游戏原画" onError={()=>setFailed(src)}/>:<span>封面暂不可用，请重试</span>}
      <i style={{left:value.x+"%",top:value.y+"%"}}/>
    </button>
    <small>点击画面选择焦点，或调整下方滑块。</small>
    {(["x","y","zoom"] as const).map((k,i)=>
      <label className="focusControl" key={k}>{["水平","垂直","缩放"][i]}
        <input type="range" aria-label={["水平焦点","垂直焦点","封面缩放"][i]}
          min={k==="zoom"?100:0} max={k==="zoom"?180:100} value={value[k]}
          onChange={e=>onChange({...value,[k]:Number(e.target.value)})}/>
        <output>{value[k]}%</output></label>)}
    <div className="cropPreviews">
      <figure><div>{image}</div><figcaption>桌面卡片</figcaption></figure>
      <figure><div>{image}</div><figcaption>竖屏</figcaption></figure>
      <figure><div>{privateLink?<img src="/icon.svg" className="generic" alt="Playground"/>:image}</div>
        <figcaption>{privateLink?"通用分享图":"分享图"}</figcaption></figure>
    </div>
  </div>;
}

export function Publish({job,cover,close}:{job:Job;cover:string;close:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const id=useRef("");
  const old=job.review?.snapshot;
  const viewer=useContext(Viewer);
  const [art,setArt]=useState<Artwork>(old?.artwork??job.artwork??{frame:"live",x:50,y:50,zoom:100});
  const [linkAuthor,setLinkAuthor]=useState(!!old?.portfolio);
  const [form,setForm]=useState<ReleaseInfo["snapshot"]>({
    title:old?.title||job.title.slice(0,40),description:old?.description||job.description.slice(0,200),
    controls:old?.controls||job.controls,author:old?.author||job.version_author||viewer?.display_name||job.nickname,tag:old?.tag||job.tag||"休闲",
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
      await send("jobs/"+job.id+"/review",{...form,artwork:art,
        portfolio:!!viewer?.portfolio_enabled&&form.visibility==="public"&&linkAuthor,request_id:id.current,version:job.version_id,
        revision:job.revision,policy_revision:job.policy_revision});
      location.reload();
    }catch(err){setBusy(false);setError(errorMessage(err));}
  }
  return <dialog ref={ref} className="access submission" aria-labelledby="publish-heading"
    onCancel={e=>{e.preventDefault();if(!busy)close();}}>
    <div className="accessBody">
      <header className="between"><h2 id="publish-heading">{job.auto_approval?job.published_version_id?"发布更新":"发布游戏":"提交发布审核"}</h2>
        <button className="icon" aria-label="关闭" disabled={busy} onClick={close}><Icon name="close"/></button></header>
      <form className="submitGrid" onSubmit={submit}>
        <section className="vstack">
          <CoverEditor cover={cover} value={art} frames={job.covers} privateLink={form.visibility==="link"}
            onChange={next=>{setArt(next);id.current="";setError("");}}/>
          <div className="releaseSummary">
            <span className="genre">{form.tag||"标签"}</span><b>{form.title||"游戏名"}</b>
            <small>{form.author||"作品署名"}</small>
          </div>
        </section>
        <div className="vstack">
          <div className="scopeTabs" aria-label="可见范围">
            <button type="button" aria-pressed={form.visibility==="public"} onClick={()=>field("visibility","public")}>公开展示</button>
            <button type="button" aria-pressed={form.visibility==="link"} onClick={()=>field("visibility","link")}>仅凭链接游玩</button>
          </div>
          {viewer?.portfolio_enabled&&form.visibility==="public"&&<label className="linkIdentity row">
            <input type="checkbox" checked={linkAuthor} onChange={e=>{setLinkAuthor(e.target.checked);id.current="";}}/>
            <span>关联我的作品集<small>点击署名可看到你的昵称、头像和其他已关联的作品。</small></span></label>}
          <small className={job.auto_approval?"autoHint":undefined}>
            {job.auto_approval?<><b>{form.visibility==="public"?"确认后对所有人公开":"只有获得链接的人能游玩"}</b>
              {form.visibility==="public"?"作品将出现在发现页，可被搜索和分享。":"不会出现在发现页、搜索结果或作品集。可随时撤销链接。"}
              {job.published_version_id&&"本次发布将替换当前版本。"}</>:<>
              {form.visibility==="public"?"审核通过后会出现在发现页。":"审核通过后可生成专用链接，不出现在发现页。"}
              {job.published_version_id?"当前版本在审批期间保持原状。":"审批前仅你和审核人员可见。"}</>}
            {job.asset_id?"游玩时可看到你上传的图片。":""}</small>
          <label className="field">游戏名<input className="entry" required value={form.title} maxLength={40} onChange={e=>field("title",e.target.value)}/></label>
          <div className="row"><label className="field grow">作品署名<input className="entry" name="author" required value={form.author} minLength={2} maxLength={24} onChange={e=>field("author",e.target.value)}/></label>
          <label className="field grow">标签<input className="entry" required value={form.tag} maxLength={12} onChange={e=>field("tag",e.target.value)}/></label></div>
          <label className="field">简介<textarea className="entry" rows={3} required value={form.description} maxLength={200} onChange={e=>field("description",e.target.value)}/></label>
          <label className="field">操作提示<textarea className="entry" rows={2} required minLength={2} value={form.controls} maxLength={240} onChange={e=>field("controls",e.target.value)}/></label>
          {error&&<p role="alert" className="formError">{error}</p>}
          <button className="primary" disabled={busy}>{busy?"正在提交…":job.auto_approval?
            (form.visibility==="public"?"确认公开发布":"确认仅凭链接游玩"):"确认送审"}</button>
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
      <div className="between wrap"><b>{r.status==="approved"&&job.publication!=="published"?"此前发布":publicStatus(r)} · {r.snapshot.title}</b>
        <small>{new Date(r.decided_at||r.created_at).toLocaleString("zh-CN")}</small></div>
      <small>{r.snapshot.author} · {r.snapshot.visibility==="public"?"公开展示":"仅凭链接游玩"}</small>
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
    {!job.can_submit&&!job.pending_job&&<p className="dim">发布服务暂不可用。请稍后重试或<a className="helpLink" href="/help#feedback">联系平台</a>。</p>}
    <AuthorShare job={job}/>
  </>;
}

type Notice=Pick<ReleaseInfo,"id"|"status"|"reason"|"auto_revision"> & {job_id:string;title:string};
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
    <b>发布通知 · {items.length}</b>
    {items.map(item=><div key={item.id} className="between">
      <a className="grow" href={"/create?job="+item.job_id}>{publicStatus(item)} · {item.title}{item.reason?" · "+item.reason:""}</a>
      <button className="back" onClick={async()=>{
        try{await send("inbox/"+item.id+"/read",{});setItems(rows=>rows.filter(r=>r.id!==item.id));}
        catch(err){setError(errorMessage(err));}
      }}>标为已读</button>
    </div>)}
    {error&&<p role="alert">{error}</p>}
  </section>;
}
