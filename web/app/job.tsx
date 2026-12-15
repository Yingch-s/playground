"use client";

import {useEffect, useRef, useState, type FormEvent} from "react";
import {Frame, type Playable} from "./player";
import {send, RequestError, errorMessage} from "./client-api";
import {Icon} from "./shared";

const steps:Record<string,string> = {
  queued:"等待开始",asset:"读取图片",planner:"策划玩法",implement:"编写游戏",package:"组装游戏包",
  verify:"浏览器试玩",repair:"修复游戏",accept:"确认结果",fail:"检查结果",upload:"保存版本",done:"生成完成"
};
type Item = {
  id:string; prompt:string; created_at:string; status:"pending"|"running"|"failed"|"succeeded";
  step:string; game_id:string; title:string; publication:"draft"|"published"|"withdrawn"|null;
};
type Job = Item & {
  asset_id:string|null; retry_of:string|null; version_id:string; description:string; controls:string;
  error:string|null; events:{step:string;message:string;revision:number;ms:number;tokens:number}[];
};
const running = (item:Item)=>item.status==="running" || item.status==="pending";
const label = (item:Item)=>running(item)?steps[item.step]:item.status==="failed"?"生成失败":
  item.publication==="published"?"已发布":item.publication==="withdrawn"?"已下架":"待发布";
const jobUrl = (id:string)=>"/create?job="+id;
function explain(err:unknown) {
  if (err instanceof RequestError && err.status===401) location.replace("/?auth=create");
  return errorMessage(err);
}

function useJobs<T extends Job|Item[]>(path:string) {
  const [data,setData] = useState<T>();
  const [error,setError] = useState("");
  useEffect(()=>{
    let active=true;
    let timer:number;
    async function refresh() {
      try {
        const next=await send<T>(path,{},"GET");
        if (!active) return;
        setData(next);
        setError("");
        if (Array.isArray(next) ? next.some(running) : running(next)) timer=window.setTimeout(refresh,2000);
      } catch(err) {
        if (!active) return;
        setError(explain(err));
        if (!(err instanceof RequestError && err.status<500)) timer=window.setTimeout(refresh,5000);
      }
    }
    refresh();
    return ()=>{active=false; window.clearTimeout(timer);};
  },[path]);
  return {data,error};
}

function Wait({error}:{error:string}) {
  return <div className="empty">{error?<><p role="alert">{error}</p>
    <button className="linebtn" onClick={()=>location.reload()}>重新加载</button></>: "正在读取作品…"}</div>;
}

export function Library() {
  const {data,error}=useJobs<Item[]>("jobs");
  if (!data) return <Wait error={error}/>;
  return <section className="page works">
    <div className="between subhead"><h1>我的作品</h1>
      <a className="linebtn" href="/create"><Icon name="plus" size={16}/>新游戏</a></div>
    {error && <p className="formError">{error}</p>}
    {data.length ? data.map(item=><a className="work" key={item.id} href={jobUrl(item.id)}>
      <span className="workIcon"><Icon name={running(item)?"clock":item.publication==="published"?"play":"folder"}/></span>
      <div className="grow"><h3 className="ellipsis">{item.title||item.prompt}</h3>
        <small>{new Date(item.created_at).toLocaleString("zh-CN")}</small></div>
      <span className={item.status==="failed"?"formError":"cyan"}>{label(item)}</span>
      <Icon name="right" size={17}/>
    </a>): <div className="empty"><Icon name="stack" size={38}/><h3>还没有作品</h3>
      <a className="return" href="/create">开始创作</a></div>}
  </section>;
}

function Publish({job,close}:{job:Job;close:()=>void}) {
  const ref=useRef<HTMLDialogElement>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{
    const dialog=ref.current!;
    dialog.showModal();
    return ()=>dialog.close();
  },[]);
  async function publish(e:FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    const fields=Object.fromEntries(new FormData(e.currentTarget));
    try {
      const result=await send<{game_id:string}>("jobs/"+job.id+"/publish",{...fields,version:job.version_id});
      location.assign("/play/"+result.game_id);
    } catch(err) {
      setBusy(false);
      setError(explain(err));
    }
  }
  return <dialog ref={ref} className="access" aria-labelledby="publish-heading"
    onCancel={e=>{e.preventDefault(); if (!busy) close();}}>
    <div className="accessBody">
      <header className="between"><h2 id="publish-heading">发布游戏</h2>
        <button className="icon" aria-label="关闭" disabled={busy} onClick={close}><Icon name="close"/></button></header>
      <form className="vstack" onSubmit={publish}>
        <label className="field">游戏名<input className="entry" name="title" required defaultValue={job.title.slice(0,40)} maxLength={40}/></label>
        <label className="field">简介<textarea className="entry" rows={3} name="description" required defaultValue={job.description.slice(0,200)} maxLength={200}/></label>
        <label className="field">标签<input className="entry" name="tag" required defaultValue="休闲" maxLength={12}/></label>
        <small>发布后，所有人都能在发现页游玩此版本{job.asset_id?"，并看到游戏中使用的图片":""}。</small>
        {error && <p role="alert" className="formError">{error}</p>}
        <button className="primary" disabled={busy}>{busy?"正在发布…":"确认发布"}</button>
      </form>
    </div>
  </dialog>;
}

function Preview({job}:{job:Job}) {
  const [game,setGame]=useState<Playable>();
  const [ready,setReady]=useState(false);
  const [attempt,setAttempt]=useState(0);
  const [open,setOpen]=useState(false);
  const [error,setError]=useState("");
  function replay() {
    setReady(false);
    setGame(undefined);
    setError("");
    setAttempt(i=>i+1);
  }
  useEffect(()=>{
    let active=true;
    send<{manifest:string}>("jobs/"+job.id+"/preview",{}).then(({manifest})=>{
      if (active) setGame({id:job.game_id,title:job.title,version:job.version_id,manifest});
    }).catch(err=>{if(active) setError(explain(err));});
    return ()=>{active=false;};
  },[job,attempt]);
  return <>
    <div className="stage">{game ? <Frame game={game} replay={replay} onReady={setReady}/>
      : <div className="over">{error||"正在获取预览…"}</div>}</div>
    <div className="between wrap previewBar">
      <div className="row"><button className="linebtn" onClick={replay}><Icon name="restart" size={17}/>重新试玩</button>
        <small>{ready?"已就绪":error?"预览不可用":"加载中"}</small></div>
      {job.publication==="published" ? <a href={"/play/"+job.game_id} className="primary">打开游玩页</a> :
        <button className="primary" disabled={!ready} onClick={()=>setOpen(true)}>发布游戏</button>}
    </div>
    <h3>怎么玩</h3><p className="dim">{job.controls}</p>
    <small>版本 {job.version_id}</small>
    {open && ready && <Publish job={job} close={()=>setOpen(false)}/>}
  </>;
}

export function JobView({id}:{id:string}) {
  const {data:job,error}=useJobs<Job>("jobs/"+id);
  const [busy,setBusy]=useState(false);
  const [failure,setFailure]=useState("");
  const retryId=useRef("");
  if (!job) return <Wait error={error}/>;
  async function retry(previous:Job) {
    setBusy(true);
    try {
      retryId.current ||= crypto.randomUUID();
      const result=await send<{id:string}>("jobs",{prompt:previous.prompt,asset_id:previous.asset_id,
        retry_of:id,request_id:retryId.current});
      location.assign(jobUrl(result.id));
    } catch(err) { setFailure(explain(err)); setBusy(false); }
  }
  return <section className="page creation">
    <div className="between subhead"><div className="row grow">
      <a className="back" href="/create?library=1" aria-label="返回作品"><Icon name="back"/><span>我的作品</span></a>
      <h2 className="ellipsis">{job.title||"创作工作室"}</h2></div>
      <a className="linebtn" href="/create"><Icon name="plus" size={16}/>新游戏</a></div>
    <div className="jobGrid">
      <aside className="journal">
        <div className="between"><h3>创作记录</h3><span className="genre">{label(job)}</span></div>
        <p className="brief">{job.prompt}</p>
        {job.retry_of && <a className="back" href={jobUrl(job.retry_of)}>查看上次任务</a>}
        {error && <p className="formError">{error}</p>}
        <ol aria-live="polite">
          {job.events.map((e,i)=><li key={i}>
            <strong>{steps[e.step]}{e.step==="repair"?" · 第 "+(e.revision+1)+" 轮":""}</strong>
            <small>{e.ms>=1000 ? (e.ms/1000).toFixed(1)+" 秒":e.ms>0 ? e.ms+" 毫秒":""}</small>
            <p>{e.message}</p>
            {e.tokens>0 && <small>{e.tokens.toLocaleString()} tokens</small>}
          </li>)}
          {running(job) && <li className="current">{steps[job.step]}…</li>}
          {job.status==="failed" && <li className="failed">{steps[job.step]}未完成</li>}
        </ol>
      </aside>
      <div className="tryGame vstack">
        {job.status==="succeeded" && job.publication!=="withdrawn" ? <Preview job={job}/> :
          <div className="stage waiting"><div className="over">
            {running(job) ? <><div className="spinner"/><h3>{job.status==="pending"?"正在排队":"正在"+steps[job.step]}</h3>
              <small>可以离开页面，稍后从「作品」继续查看。</small></>
            : job.status==="failed" ? <><h3>生成失败</h3><p role="alert">{failure || job.error}</p>
              <button className="primary" disabled={busy} onClick={()=>retry(job)}>重新生成</button></>
            : <h3>作品已下架</h3>}
          </div></div>}
      </div>
    </div>
  </section>;
}
