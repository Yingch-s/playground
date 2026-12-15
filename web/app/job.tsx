"use client";

import {useEffect, useRef, useState, type FormEvent} from "react";
import {Frame, type Playable} from "./player";
import {send, RequestError, errorMessage} from "./client-api";
import {Icon} from "./shared";

export const steps:Record<string,string> = {
  cancelled:"任务已取消",visual:"视觉评审",resume:"恢复进度",review:"确定验收规则",edit:"修改游戏代码",
  backoff:"自动重试",reuse:"复用游戏包",queued:"等待开始",asset:"读取图片",planner:"策划玩法",implement:"编写游戏",package:"组装游戏包",
  verify:"浏览器试玩",repair:"修复游戏",accept:"确认结果",fail:"检查结果",upload:"保存版本",done:"生成完成"
};
type Item = {
  id:string; prompt:string; created_at:string; queue_position:number|null; status:"cancelled"|"pending"|"running"|"failed"|"succeeded";
  step:string; game_id:string; title:string; publication:"draft"|"history"|"quarantined"|"published"|"withdrawn"|null;
  version_id:string|null; duration:number; tokens:number|null;
};
type VisualReport = {status:"clear"|"review"|"unmeasured";frames:number;texts:number;
  findings:{kind:string;frame:string;message:string;bounds:number[]}[]};
type Job = Item & {
  visual:VisualReport|null;
  is_edit:boolean; conversation:Pick<Item,"id"|"prompt"|"version_id"|"status">[];
  history:Item[]; base_job_id:string|null; published_version_id:string|null; prefix:string;
  revision:number; tag:string; asset_id:string|null; retry_of:string|null; version_id:string; description:string; controls:string;
  error:string|null; error_code:string|null; events:{step:string;message:string;revision:number;ms:number;tokens:number}[];
};
const running = (item:Item)=>item.status==="running" || item.status==="pending";
const label = (item:Item)=>item.status==="pending"&&item.queue_position?"排队第 "+item.queue_position+" 位":
  item.status==="cancelled"?"已取消":running(item)?steps[item.step]:item.status==="failed"?"生成失败":
  item.publication==="published"?"已发布":item.publication==="withdrawn"?"已下架":
    item.publication==="quarantined"?"已隔离":item.publication==="history"?"历史版本":"待发布";
export const duration=(seconds:number)=>seconds>=60?Math.floor(seconds/60)+" 分 "+seconds%60+" 秒":seconds+" 秒";
const cost=(i:Item)=>duration(i.duration)+(i.tokens?" · "+i.tokens.toLocaleString()+" tokens":"");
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
  const recent=data.filter((item,index)=>!item.game_id||data.findIndex(j=>j.game_id===item.game_id)===index);
  return <section className="page works">
    <div className="between subhead"><h1>我的作品</h1>
      <a className="linebtn" href="/create"><Icon name="plus" size={16}/>新游戏</a></div>
    {error && <p className="formError">{error}</p>}
    {recent.length ? recent.map(item=><a className="work" key={item.id} href={jobUrl(item.id)}>
      <span className="workIcon"><Icon name={running(item)?"clock":item.publication==="published"?"play":"folder"}/></span>
      <div className="grow"><h3 className="ellipsis">{item.title||item.prompt}</h3>
        <small>{new Date(item.created_at).toLocaleString("zh-CN")} · {cost(item)}</small></div>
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
      const result=await send<{game_id:string}>("jobs/"+job.id+"/publish",{...fields,version:job.version_id,revision:job.revision});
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
        <label className="field">标签<input className="entry" name="tag" required defaultValue={job.tag||"休闲"} maxLength={12}/></label>
        {job.published_version_id && <p className="dim">将替换当前公开版本。原版本仍可在历史中查看。</p>}
        <small>发布后，所有人都能在发现页游玩此版本{job.asset_id?"，并看到游戏中使用的图片":""}。</small>
        {error && <p role="alert" className="formError">{error}</p>}
        <button className="primary" disabled={busy}>{busy?"正在发布…":"确认发布"}</button>
      </form>
    </div>
  </dialog>;
}

function Preview({job,prior=false}:{job:Job;prior?:boolean}) {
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
      {prior ? <a className="back" href={jobUrl(job.id)}>查看原版本</a> :
        job.publication==="published" ? <a href={"/play/"+job.game_id} className="primary">打开游玩页</a> :
        <button className="primary" disabled={!ready} onClick={()=>setOpen(true)}>发布游戏</button>}
    </div>
    <h3>怎么玩</h3><p className="dim">{job.controls}</p>
    <small>产物路径 <code>{job.prefix}manifest.json</code></small>
    {open && ready && <Publish job={job} close={()=>setOpen(false)}/>}
  </>;
}

function Regenerate({job}:{job:Job}) {
  const dialog=useRef<HTMLDialogElement>(null);
  const [prompt,setPrompt]=useState(job.conversation[0]?.prompt??job.prompt);
  const [file,setFile]=useState<File>();
  const [reuse,setReuse]=useState(!!job.asset_id);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const request=useRef("");
  const uploaded=useRef<string|null>(null);
  useEffect(()=>{request.current="";},[prompt,file,reuse]);
  async function submit(e:FormEvent) {
    e.preventDefault();
    if(busy)return;
    if(file&&file.size>5242880)return setError("图片不能超过 5 MB。");
    setBusy(true);
    setError("");
    try {
      request.current ||= crypto.randomUUID();
      if(file&&!uploaded.current) uploaded.current=(await send<{id:string}>("assets",file)).id;
      const next=await send<{id:string}>("jobs",{prompt,base_job_id:job.id,
        asset_id:file?uploaded.current:reuse?job.asset_id:null,request_id:request.current});
      location.assign(jobUrl(next.id));
    } catch(err){setBusy(false); setError(explain(err));}
  }
  return <>
    <button className="linebtn" onClick={()=>dialog.current?.showModal()}><Icon name="wand" size={16}/>重新生成</button>
    <dialog ref={dialog} className="access revisionDialog" aria-labelledby="rev-title" onCancel={e=>{if(busy)e.preventDefault();}}>
      <form className="accessBody vstack" onSubmit={submit}>
        <div className="between"><h2 id="rev-title">生成新版本</h2>
          <button className="icon" disabled={busy} type="button" aria-label="关闭" onClick={()=>dialog.current?.close()}><Icon name="close"/></button></div>
        <label className="field">完整创意<textarea className="entry" rows={5} maxLength={600} value={prompt}
          disabled={busy} onChange={e=>setPrompt(e.target.value)}/></label>
        <label className="field">{job.asset_id?"更换图片":"添加图片"}（可选）
          <input className="entry" disabled={busy} type="file" accept="image/png,image/jpeg,image/webp"
           onChange={e=>{uploaded.current=null;setFile(e.target.files?.[0]);}}/></label>
        {job.asset_id&&!file&&<label className="row"><input type="checkbox" checked={reuse} disabled={busy}
          onChange={e=>setReuse(e.target.checked)}/>沿用此版本的图片</label>}
        <small>根据这段文字重新设计游戏，可能产生模型费用。新版本先存为草稿，当前公开版本保持不变。</small>
        {error&&<p className="formError">{error}</p>}
        <button disabled={!prompt.trim()||busy} className="primary">{busy?"正在提交…":"生成新版本"}</button>
      </form>
    </dialog>
  </>;
}

function EarlierPreview({id}:{id:string}) {
  const {data,error}=useJobs<Job>("jobs/"+id);
  if (!data) return <Wait error={error}/>;
  return <Preview job={data} prior/>;
}

function Compare({job}:{job:Job}) {
  const [prior,setPrior]=useState(false);
  if (!job.is_edit||!job.base_job_id) return <Preview job={job}/>;
  return <>
    <div className="switchVersion row" aria-label="对比试玩">
      <button aria-pressed={!prior} onClick={()=>setPrior(false)}>本次修改</button>
      <button aria-pressed={prior} onClick={()=>setPrior(true)}>修改前</button>
    </div>
    {prior?<EarlierPreview id={job.base_job_id}/>:<Preview job={job}/>}
  </>;
}

function ContinueEdit({job}:{job:Job}) {
  const [prompt,setPrompt]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const request=useRef("");
  async function submit(e:FormEvent) {
    e.preventDefault();
    if(busy||!prompt.trim())return;
    setBusy(true);
    setError("");
    try {
      request.current ||= crypto.randomUUID();
      const next=await send<{id:string}>("jobs",{prompt:prompt.trim(),is_edit:true,
        base_job_id:job.id,request_id:request.current});
      location.assign(jobUrl(next.id));
    } catch(err){ setBusy(false); setError(explain(err)); }
  }
  return <form onSubmit={submit} className="continueEdit">
    <label htmlFor="change">继续修改</label>
    <div className="changeBox">
      <textarea id="change" placeholder="只描述改动，比如把目标区加宽，其他保持不变…" rows={3}
        disabled={busy} maxLength={600} value={prompt}
        onChange={e=>{request.current="";setPrompt(e.target.value);}}/>
      <div className="between"><small>{prompt.length} / 600</small>
        <button className="primary" disabled={busy||!prompt.trim()}>
          <Icon name="sparkle" size={16}/>{busy?"提交中…":"修改并试玩"}</button>
      </div>
    </div>
    <small>模型将读取此版本的代码和规则，可能产生费用。修改另存为草稿。</small>
    {error&&<p className="formError" role="alert">{error}</p>}
  </form>;
}

function Review({report}:{report:VisualReport}) {
  const labels:Record<string,string>={live:"实时试玩",start:"开场",win:"通关",loss:"失败",reset:"重玩",
    touch:"触屏通关",touch_loss:"触屏失败",touch_start:"触屏开场",touch_reset:"触屏重玩"};
  const count=report.findings.length;
  return <details className="visualReview" open={count>0}>
    <summary>视觉评审 · {count?count+" 项建议":report.texts?"未发现文字问题":"未检测到文字"}</summary>
    {report.findings.map(({kind,message,frame,bounds})=>
      <p key={kind}>{message}<small>{labels[frame]||frame} · 左上角 ({bounds[0]}, {bounds[1]})</small></p>)}
    <small>已抽查 {report.frames} 帧，坐标基于 960 × 540 画布。仅检查文字显示，建议在手机上再试玩一次。</small>
  </details>;
}

function Cancel({id}:{id:string}) {
  const [confirming,confirm]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function stop() {
    setBusy(true);
    try {
      await send("jobs/"+id+"/cancel",{});
      location.reload();
    } catch(err) {
      if (err instanceof RequestError && err.status===409) location.reload();
      else {setError(explain(err)); setBusy(false);}
    }
  }
  return <div className="cancelJob">{confirming?<><p>取消后不会保存新版本。已发出的模型请求仍可能产生用量。</p>
    <div className="row"><button className="linebtn" disabled={busy} onClick={()=>confirm(false)}>继续等待</button>
      <button className="linebtn" disabled={busy} onClick={stop}>{busy?"取消中…":"确认取消"}</button></div></>:
    <button className="linebtn" onClick={()=>confirm(true)}>取消任务</button>}
    {error&&<p className="formError" role="alert">{error}</p>}</div>;
}

export function JobView({id}:{id:string}) {
  const {data:job,error}=useJobs<Job>("jobs/"+id);
  const [busy,setBusy]=useState(false);
  const [failure,setFailure]=useState("");
  const retryId=useRef("");
  if (!job) return <Wait error={error}/>;
  const playable=job.status==="succeeded" && !["quarantined","withdrawn"].includes(job.publication??"");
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
      {playable? <Regenerate job={job}/>:
        <a className="linebtn" href="/create"><Icon name="plus" size={16}/>新游戏</a>}</div>
    <div className="jobGrid">
      <aside className="journal">
        <div className="between"><h3>创作对话</h3><span className="genre">{label(job)}</span></div>
        <small className="jobTotals">{running(job)?"已用时":"总耗时"} {cost(job)}{!job.tokens?" · 暂无用量":""}</small>
        {job.conversation.length>0&&<details className="pastTurns">
          <summary>之前的对话 · {job.conversation.length} 轮</summary>
          {job.conversation.map(turn=><div key={turn.id}><p className="brief">{turn.prompt}</p>
            <a className="back" href={jobUrl(turn.id)}>已生成 · {turn.version_id?.slice(0,8)} <Icon name="right" size={14}/></a>
          </div>)}
        </details>}
        <p className="brief">{job.prompt}</p>
        {playable && <div className="reply">
          <Icon name="sparkle" size={16}/> {job.is_edit?job.events.find(e=>e.step==="edit")?.message||"修改已完成":"游戏已生成"}，已通过试玩验证。
        </div>}
        {running(job)&&<Cancel id={id}/>}
        {playable && job.visual && <Review report={job.visual}/>}
        {playable && <ContinueEdit job={job}/>}
        {job.base_job_id && <a className="back" href={jobUrl(job.base_job_id)}>来源版本 <Icon name="right" size={14}/></a>}
        {job.retry_of && <a className="back" href={jobUrl(job.retry_of)}>查看上次任务</a>}
        {error && <p className="formError">{error}</p>}
        <details className="agentLog" open={!playable}>
        <summary>执行记录 · {job.events.length} 条</summary>
        <ol aria-live="polite">
          {job.events.map((e,i)=><li key={i}>
            <strong>{steps[e.step]}{e.step==="repair"?" · 第 "+(e.revision+1)+" 轮":""}</strong>
            <small>{e.ms>=1000 ? (e.ms/1000).toFixed(1)+" 秒":e.ms>0 ? e.ms+" 毫秒":""}</small>
            <p>{e.message}</p>
            {e.tokens>0 && <small>{e.tokens.toLocaleString()} tokens</small>}
          </li>)}
          {running(job) && <li className="current">{steps[job.step]}…</li>}
          {job.status==="failed" && <li className="failed">{steps[job.step]}未完成</li>}
        </ol></details>
      </aside>
      <div className="tryGame vstack">
        {playable ? <Compare job={job}/> : running(job) && job.is_edit && job.base_job_id ? <><small role="status">修改期间可继续试玩原版 · {steps[job.step]}</small><EarlierPreview id={job.base_job_id}/></> :
          <div className="stage waiting"><div className="over">
            {running(job) ? <><div className="spinner"/><h3>{job.status==="pending"?label(job):"正在"+steps[job.step]}</h3>
              <small>可以离开页面，稍后从「作品」继续查看。</small></>
            : job.status==="cancelled" ? <><h3>已取消生成</h3><p>{failure||"本次任务没有保存新版本。"}</p>
              <button className="primary" disabled={busy} onClick={()=>retry(job)}>重新开始</button></>
            : job.status==="failed" ? <><h3>生成失败</h3><p role="alert">{failure || job.error}</p>
              <button className="primary" disabled={busy} onClick={()=>retry(job)}>{job.error_code==="upload_failed"?"重试上传":job.is_edit?"重试修改":"重新生成"}</button></>
            : <h3>{job.publication==="quarantined"?"此版本已隔离":"作品已下架"}</h3>}
          </div></div>}
        {!!job.history.length && <details className="history" open={job.history.length>1 && window.matchMedia("(min-width: 961px)").matches}>
          <summary>版本历史 · {job.history.length}</summary>
          {job.history.map(v=><a className="versionRow" href={jobUrl(v.id)} key={v.id} aria-current={v.id===job.id?"page":undefined}>
            <div className="grow"><b className="ellipsis">{v.title}</b>
              <small>{new Date(v.created_at).toLocaleString("zh-CN")} · {cost(v)}</small>
              <code>{v.version_id}</code></div>
            <span className="genre">{label(v)}</span><Icon name="right" size={15}/></a>)}
          <small>打开任意可用版本，试玩后可以发布为当前版本。</small>
        </details>}
      </div>
    </div>
  </section>;
}
