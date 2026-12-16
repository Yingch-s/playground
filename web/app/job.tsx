"use client";

import {useEffect, useRef, useState, type FormEvent} from "react";
import {CreditLine,useCredits,creditLabel,type State} from "./credits";
import {Frame, type Playable} from "./frame";
import {send, RequestError, errorMessage} from "./client-api";
import {Icon} from "./shared";
import {Audience,editSuggestion} from "./audience";
import {Publish,ReleaseStatus,Inbox} from "./release";

import {useTextDraft} from "./draft";
import {useSessionRotation} from "./security-form";
import {signInPath} from "./destination";
import {creatorSteps as steps,duration,type ReleaseInfo,type Scene,type Artwork} from "./labels";
export type Item = {
  credit_state:State|null;credit_day:string|null;retry_upload:boolean;
  link_id:string|null;live_title:string|null;live_version:string|null;released_at:string|null;
  feedback_count:number;version_number:number;archived:boolean;revision:number;base_job_id:string|null;
  work_id:string|null;review:ReleaseInfo|null;pending_job:string|null;visibility:"public"|"link";
  id:string; prompt:string; created_at:string; queue_position:number|null; status:"cancelled"|"pending"|"running"|"failed"|"succeeded";
  step:string; game_id:string; title:string; publication:"draft"|"history"|"quarantined"|"published"|"withdrawn"|null;
  version_id:string|null; duration:number;
};
type VisualReport = {has_text:boolean; findings:{kind:string;frame:string;message:string}[]};
export type Job = Item & {
  covers:Scene[];version_author:string|null;artwork:Artwork|null;
  nickname:string;can_submit:boolean;auto_approval:boolean;policy_revision:number;
  visual:VisualReport|null;
  is_edit:boolean; conversation:Pick<Item,"id"|"prompt"|"version_id"|"status">[];
  history:Item[]; base_job_id:string|null; published_version_id:string|null;
  tag:string; asset_id:string|null; retry_of:string|null; version_id:string; description:string; controls:string;
  error:string|null; events:{step:string;message:string;revision:number;ms:number;state:string}[];
};
const running = (item:Item)=>item.status==="running" || item.status==="pending";
const label = (item:Item)=>item.status==="pending"&&item.queue_position?"排队第 "+item.queue_position+" 位":
  item.status==="cancelled"?"已取消":running(item)?steps[item.step]||"创作中":item.status==="failed"?"生成失败":
  item.review?.status==="pending"?"待审核":item.review?.status==="rejected"?"已退回":
  item.publication==="published"?(item.visibility==="link"?"仅凭链接游玩":"已发布"):item.publication==="withdrawn"?"已下架":
    item.publication==="quarantined"?"已隔离":item.publication==="history"?"历史版本":"私有草稿";
const versionName=(item:Item)=>item.version_number?"第 "+item.version_number+" 版":"";
function publishText(job:Job){
  if(!job.auto_approval)return job.review?.status==="rejected"?"修改后再送审":"提交审核";
  return job.published_version_id?"发布更新":"发布游戏";
}
function resultText(job:Job){
  if(job.publication==="published")return job.visibility==="link"?"已发布，仅凭链接游玩。":"已发布，可在发现页游玩。";
  if(job.review?.status==="pending")return "已提交审核，等待审核结果。";
  if(job.publication==="history")return "这是之前发布过的版本。";
  return "已保存为草稿，仅你可见。"+(job.published_version_id?"当前发布版本保持不变。":"");
}
const jobUrl = (id:string)=>"/create?job="+id;
function explain(err:unknown) {
  if (err instanceof RequestError && err.status===401) location.replace(signInPath(location.href));
  return errorMessage(err);
}

function useJobs<T extends Job|Item[]>(path:string, refreshKey=0) {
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
        const rows=Array.isArray(next)?next:[next];
        const interval=rows.some(running)?2000:rows.some(row=>row.pending_job)?7000:0;
        if (interval) timer=window.setTimeout(refresh,interval);
      } catch(err) {
        if (!active) return;
        setError(explain(err));
        if (!(err instanceof RequestError && err.status<500)) timer=window.setTimeout(refresh,5000);
      }
    }
    refresh();
    return ()=>{active=false; window.clearTimeout(timer);};
  },[path,refreshKey]);
  return {data,error};
}

function Wait({error}:{error:string}) {
  return <div className="empty">{error?<><p role="alert">{error}</p>
    <div className="row center"><button className="linebtn" onClick={()=>location.reload()}>重新加载</button><a className="return" href="/create?library=1">返回作品</a></div></>: "正在读取作品…"}</div>;
}

function Attempt({item}:{item:Item}){
  return <a className="attempt" href={jobUrl(item.id)}>
    <div className="grow">
      <b className="ellipsis">{item.title||item.prompt}</b>
      <small>{new Date(item.created_at).toLocaleString("zh-CN")} · {duration(item.duration)}</small>
      <small>{steps[item.step]||"创作进度"}{item.retry_upload?" · 可重试上传":""}
        {item.credit_state?" · "+creditLabel[item.credit_state]:""}
        {item.version_id?" · "+versionName(item):""}</small>
      {item.review?.status==="rejected"&&<small className="returnNote">退回建议 · {item.review.reason}</small>}
    </div>
    <span className={item.status==="failed"?"formError":"cyan"}>{label(item)}</span>
    <Icon name="right" size={17}/>
  </a>;
}

type Operation="archive"|"unarchive"|"restore"|"unpublish";
const actions:Record<Operation,[string,string,string]>={
  archive:["归档","归档后可在「已归档」中找回。不会影响已发布版本或分享链接。","作品已归档"],
  unarchive:["移出归档","这款作品将重新出现在你的作品列表。","作品已移出归档"],
  restore:["从此版本创建草稿","将另存为一个独立草稿。当前发布版本不会改变，也不会扣除创作次数。","草稿已保存"],
  unpublish:["停止发布","作品将从发现页和作品集移除，原游玩链接和分享链接立即失效。若有待审更新也会一并撤回。你仍可继续创作。","已停止发布，作品仍保存在你的账号下"]
};

function Manage({item,action,done}:{item:Item;action:Operation;done?:(message:string)=>void}){
  const ref=useRef<HTMLDialogElement>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const request=useRef("");
  const [title,note,success]=actions[action];
  async function apply(){
    if(busy)return;
    setBusy(true);setError("");
    request.current ||= crypto.randomUUID();
    try{
      const result=await send<{id?:string}>("jobs/"+item.id+"/manage",
        {action,revision:item.revision,request_id:request.current});
      ref.current?.close();
      if(result.id)location.assign(jobUrl(result.id));
      else if(done)done(success);
      else location.reload();
    }catch(e){setError(explain(e));}
    finally{setBusy(false);}
  }
  return <>
    <button className={"manageBtn "+action} onClick={()=>{setError("");ref.current?.showModal();}}>{title}</button>
    <dialog ref={ref} className="access confirmWork" aria-label={title} onCancel={e=>{if(busy)e.preventDefault();}}>
      <div className="accessBody vstack"><h2>{title}</h2>
        <b>{item.live_title||item.title} · {versionName(item)}</b>
        <p>{note}</p>
        {error&&<p className="formError" role="alert">{error}</p>}
        <div className="profileActions"><button className="linebtn" disabled={busy} onClick={()=>ref.current?.close()}>取消</button>
          <button className={action==="unpublish"?"primary danger":"primary"} disabled={busy} onClick={apply}>
            {busy?"处理中…":action==="restore"?"确认创建草稿":"确认"+title}</button></div></div>
    </dialog>
  </>;
}

function WorkCard({game,items,done}:{game:string;items:Item[];done:(message:string)=>void}){
  const [failed,setFailed]=useState("");
  const successful=items.filter(i=>i.status==="succeeded"&&i.version_id);
  const latest=successful.find(i=>i.publication!=="quarantined"&&i.publication!=="withdrawn");
  const head=latest??successful[0]??items[0];
  const pending=successful.find(i=>i.review?.status==="pending");
  const live=successful.find(i=>i.publication==="published");
  const draft=successful.find(i=>i.publication==="draft"&&i!==pending);
  const note=successful.find(i=>i.review?.status==="rejected");
  const jobs=Object.fromEntries(successful.filter(i=>i.publication!=="quarantined"&&i.publication!=="withdrawn")
    .map(i=>[i.version_id!,i.id]));
  const feedback=[...new Map(items.filter(i=>i.version_id).map(i=>[i.version_id,i.feedback_count])).values()].reduce((a,b)=>a+b,0);
  const title=live?.live_title||head.title||head.prompt;
  const latestAttempt=items[0];
  return <article className="workCard">
    <div className="workMain">
      <a className="workCover" href={jobUrl(head.id)} aria-label={"打开 "+title}>
        {latest&&failed!==latest.id?<img loading="lazy" src={"/api/jobs/"+latest.id+"/cover"} alt=""
          onError={()=>setFailed(latest.id)}/>:<Icon name="folder" size={38}/>}
      </a>
      <div className="grow">
        <a className="workTitle" href={jobUrl(head.id)}><h3 className="ellipsis">{title}</h3></a>
        <small>{successful.length} 个版本 · 最近更新 {new Date(latestAttempt.created_at).toLocaleString("zh-CN")}</small>
        <div className="versionChips">
          {live&&<a href={jobUrl(live.id)} className="live">{versionName(live)} · {label(live)}</a>}
          {pending&&<a href={jobUrl(pending.id)} className="pending">{versionName(pending)} · 待审核</a>}
          {draft&&<a href={jobUrl(draft.id)}>{versionName(draft)} · 草稿</a>}
          {!live&&!pending&&!draft&&<a href={jobUrl(head.id)}>{label(head)}</a>}
        </div>
        {latestAttempt.status!=="succeeded"&&<a className="attemptLink" href={jobUrl(latestAttempt.id)}>
          {label(latestAttempt)} · {running(latestAttempt)?"查看进度":"查看这次尝试"} <Icon name="right" size={14}/></a>}
        {note&&note===head&&<a className="returnNote" href={jobUrl(note.id)}>退回建议 · {note.review?.reason}</a>}
      </div>
      <a className="linebtn" href={jobUrl(head.id)}>{latest?"继续创作":"查看详情"}<Icon name="right" size={15}/></a>
    </div>
    <div className="manageRow">
      <Manage item={head} action={head.archived?"unarchive":"archive"} done={done}/>
      {live&&<Manage item={live} action="unpublish" done={done}/>}
    </div>
    <details className="attempts"><summary>版本与尝试 · {items.length} 次</summary>
      {items.map(item=><Attempt key={item.id} item={item}/>)}</details>
    {successful.some(i=>i.released_at||i===live)&&<Audience game={game} count={feedback} jobs={jobs}/>}
  </article>;
}

export function Library() {
  const [filter,setFilter]=useState("全部");
  const [query,setQuery]=useState("");
  const [notice,setNotice]=useState("");
  const [refresh,update]=useState(0);
  const {data,error}=useJobs<Item[]>("jobs",refresh);
  function changed(message:string){setNotice(message);update(n=>n+1);}
  if (!data) return <Wait error={error}/>;
  const groups=new Map<string,Item[]>();
  const independent:Item[]=[];
  for(const item of data){
    if(!item.work_id){independent.push(item);continue;}
    if(!groups.has(item.work_id))groups.set(item.work_id,[]);
    groups.get(item.work_id)!.push(item);
  }
  const needle=query.trim().toLocaleLowerCase();
  const matches=(item:Item)=>[item.title,item.prompt,item.live_title,item.review?.snapshot.title]
    .some(text=>text?.toLocaleLowerCase().includes(needle));
  const found=Array.from(groups).filter(([,items])=>{
    const archived=items.some(i=>i.archived);
    if((filter==="已归档")!==archived||!items.some(matches))return false;
    if(filter==="草稿")return items.some(i=>i.publication==="draft"&&i.review?.status!=="pending");
    if(filter==="已发布")return items.some(i=>i.publication==="published");
    if(filter==="待审核")return items.some(i=>i.review?.status==="pending");
    if(filter==="进行中")return items.some(running);
    if(filter==="需处理")return items.some(i=>i.status==="failed"||i.review?.status==="rejected"||i.publication==="withdrawn");
    return true;
  });
  const other=independent.filter(item=>matches(item)&&(filter==="全部"||filter==="进行中"&&running(item)
    ||filter==="需处理"&&item.status==="failed"));
  const filters=["全部","草稿","已发布","进行中",...(data.some(i=>i.pending_job)?["待审核"]:[]),"需处理","已归档"];
  return <section className="page works">
    <div className="between subhead"><h1>我的作品</h1>
      <a className="linebtn" href="/create"><Icon name="plus" size={16}/>新游戏</a></div>
    {error && <p className="formError">{error}</p>}
    <Inbox/>
    {!!data.length&&<div className="libraryTools">
      <label><Icon name="search" size={18}/><input type="search" aria-label="搜索我的作品"
        value={query} placeholder="搜索作品名称或创意" onChange={e=>setQuery(e.target.value)}/></label>
      <div className="tabs" role="group" aria-label="作品状态">{filters.map(name=>
        <button key={name} aria-pressed={name===filter} className={name===filter?"current":""}
          onClick={()=>{setFilter(name);setNotice("");}}>{name}</button>)}</div>
    </div>}
    {notice&&<p role="status" className="cyan workNotice">{notice}</p>}
    {other.length>0&&<details className="independent" open={other.some(running)||!found.length}>
      <summary>其他创作记录 · {other.length} 次</summary>
      <small>还未生成作品的尝试，包括已取消的任务。</small>
      {other.map(item=><Attempt key={item.id} item={item}/>)}
    </details>}
    {found.map(([game,items])=><WorkCard game={game} items={items} key={game} done={changed}/>)}
    {!!data.length&&!found.length&&!other.length&&<div className="empty">
      <h3>{filter==="已归档"&&!needle?"还没有已归档的作品":"没有符合条件的作品"}</h3>
      <button className="return" onClick={()=>{setFilter("全部");setQuery("");}}>查看全部作品</button>
    </div>}
    {!data.length&&<div className="empty"><Icon name="stack" size={38}/><h3>还没有作品</h3>
      <a className="return" href="/create">开始创作</a></div>}
  </section>;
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
    setReady(false);
    setOpen(false);
    setError("");
    setGame(undefined);
    send<{manifest:string}>("jobs/"+job.id+"/preview",{}).then(({manifest})=>{
      if (active) setGame({id:job.game_id,title:job.title,version:job.version_id,manifest});
    }).catch(err=>{if(active) setError(explain(err));});
    return ()=>{active=false;};
  },[job.id,job.revision,attempt]);
  useSessionRotation(replay);
  return <>
    <div className="stage">{game ? <Frame game={game} replay={replay} onReady={setReady}/>
      : <div className="over">{error||"正在获取预览…"}</div>}</div>
    <div className="between wrap previewBar">
      <div className="row"><button className="linebtn" onClick={replay}><Icon name="restart" size={17}/>重新试玩</button>
        <small>{ready?"已就绪":error?"预览不可用":"加载中"}</small></div>
      {prior ? <a className="back" href={jobUrl(job.id)}>查看原版本</a> :
        !job.pending_job && <button className="primary" disabled={!ready||!job.can_submit} onClick={()=>setOpen(true)}>
          {publishText(job)}</button>}
    </div>
    {!prior&&<>
      <ReleaseStatus job={job}/>
      <div className="manageRow">
        <Manage item={job} action="restore"/>
        {job.publication==="published"&&<Manage item={job} action="unpublish"/>}
      </div>
    </>}
    <h3>怎么玩</h3><p className="dim">{job.controls}</p>
    {open && ready && game && <Publish job={job} cover={new URL("cover.png",game.manifest).href} close={()=>setOpen(false)}/>}
  </>;
}

type WithCredits={job:Job;credits:ReturnType<typeof useCredits>};
function Regenerate({job,credits}:WithCredits) {
  const dialog=useRef<HTMLDialogElement>(null);
  const entry=useTextDraft("rewrite."+job.id,job.conversation[0]?.prompt??job.prompt);
  const {text:prompt,change:setPrompt}=entry;
  const [file,setFile]=useState<File>();
  const [reuse,setReuse]=useState(!!job.asset_id);
  const [error,setError]=useState("");
  const [busy,setBusy]=useState(false);
  const request=useRef("");
  const uploaded=useRef<string|null>(null);
  useEffect(()=>{request.current="";},[prompt,file,reuse]);
  async function submit(e:FormEvent) {
    e.preventDefault();
    if(busy||credits.blocked||entry.missing||!entry.ready)return;
    if(file&&file.size>5242880)return setError("图片不能超过 5 MB。");
    setBusy(true);
    setError("");
    try {
      request.current ||= crypto.randomUUID();
      if(file&&!uploaded.current) uploaded.current=(await send<{id:string}>("assets",file)).id;
      const next=await send<{id:string}>("jobs",{prompt,base_job_id:job.id,
        asset_id:file?uploaded.current:reuse?job.asset_id:null,request_id:request.current});
      entry.clear();
      location.assign(jobUrl(next.id));
    } catch(err){credits.refresh();setBusy(false); setError(explain(err));}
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
           onChange={e=>{uploaded.current=null;setFile(e.target.files?.[0]);entry.image(!!e.target.files?.[0]);}}/></label>
        {job.asset_id&&!file&&<label className="row"><input type="checkbox" checked={reuse} disabled={busy}
          onChange={e=>setReuse(e.target.checked)}/>沿用此版本的图片</label>}
        {entry.notice}
        {file&&<small>更换页面或刷新后，需要重新选择图片。</small>}
        <small>这会按完整创意重新制作游戏，另存为新草稿。已发布版本保持不变。</small>
        {error&&<p className="formError">{error}</p>}
        <CreditLine credits={credits} compact/>
        <button disabled={!prompt.trim()||busy||!!credits.blocked||entry.missing||!entry.ready} className="primary">{busy?"正在提交…":"生成新版本"}</button>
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

function ContinueEdit({job,credits}:WithCredits) {
  const entry=useTextDraft("edit."+job.id,"");
  const {text:prompt,change:setPrompt}=entry;
  const suggested=useRef(false);
  useEffect(()=>{
    if(!entry.ready||suggested.current)return;
    suggested.current=true;
    const suggestion=editSuggestion(new URLSearchParams(location.search).get("suggest"));
    if(suggestion&&!entry.recovered){
      setPrompt(suggestion);
      document.getElementById("change")?.focus();
    }
  },[job.id,entry.ready]);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const request=useRef("");
  async function submit(e:FormEvent) {
    e.preventDefault();
    if(busy||credits.blocked||!prompt.trim())return;
    setBusy(true);
    setError("");
    try {
      request.current ||= crypto.randomUUID();
      const next=await send<{id:string}>("jobs",{prompt:prompt.trim(),is_edit:true,
        base_job_id:job.id,request_id:request.current});
      entry.clear();
      location.assign(jobUrl(next.id));
    } catch(err){ credits.refresh(); setBusy(false); setError(explain(err)); }
  }
  return <form onSubmit={submit} className="continueEdit">
    <label htmlFor="change">继续修改</label>
    <div className="changeBox">
      <textarea id="change" placeholder="只描述改动，比如把目标区加宽，其他保持不变…" rows={3}
        disabled={busy} maxLength={600} value={prompt}
        onChange={e=>{request.current="";setPrompt(e.target.value);}}/>
      <div className="between"><small>{prompt.length} / 600</small>
        <button className="primary" disabled={busy||!prompt.trim()||!!credits.blocked}>
          <Icon name="sparkle" size={16}/>{busy?"提交中…":"修改并试玩"}</button>
      </div>
    </div>
    <CreditLine credits={credits} compact/>
    {entry.notice}
    <small>将原版游戏和修改要求交给生成服务，结果另存为草稿。</small>
    {error&&<p className="formError" role="alert">{error}</p>}
  </form>;
}

function Review({report}:{report:VisualReport}) {
  const labels:Record<string,string>={live:"实时试玩",start:"开场",win:"通关",loss:"失败",reset:"重玩",
    touch:"触屏通关",touch_loss:"触屏失败",touch_start:"触屏开场",touch_reset:"触屏重玩"};
  const count=report.findings.length;
  return <details className="visualReview" open={count>0}>
    <summary>画面建议 · {count?count+" 项提醒":report.has_text?"文字显示正常":"建议手动检查"}</summary>
    {report.findings.map(({kind,message,frame},i)=>
      <p key={kind+i}>{labels[frame]||"游戏中"} · {message}</p>)}
    <small>建议在手机上试玩一次，确认文字清晰、操作顺手。</small>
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
  return <div className="cancelJob">{confirming?<><p>取消后不会保存新版本，本次占用的次数会退回。</p>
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
  const credits=useCredits(job?.status);
  if (!job) return <Wait error={error}/>;
  const playable=job.status==="succeeded" && !["quarantined","withdrawn"].includes(job.publication??"");
  async function retry(previous:Job) {
    setBusy(true);
    try {
      retryId.current ||= crypto.randomUUID();
      const result=await send<{id:string}>("jobs",{prompt:previous.prompt,asset_id:previous.asset_id,
        retry_of:id,request_id:retryId.current});
      location.assign(jobUrl(result.id));
    } catch(err) { credits.refresh();setFailure(explain(err)); setBusy(false); }
  }
  return <section className="page creation">
    <div className="between subhead"><div className="row grow">
      <a className="back" href="/create?library=1" aria-label="返回作品"><Icon name="back"/><span>我的作品</span></a>
      <h2 className="ellipsis">{job.title||"创作工作室"}</h2></div>
      {playable? <Regenerate job={job} credits={credits}/>:
        <a className="linebtn" href="/create"><Icon name="plus" size={16}/>新游戏</a>}</div>
    <div className="jobGrid">
      <aside className="journal">
        <div className="between"><h3>创作对话</h3><span className="genre">{label(job)}</span></div>
        <small className="jobTotals">{running(job)?"已用时":"总耗时"} {duration(job.duration)}{job.version_id?" · "+versionName(job):""}</small>
        {job.credit_state&&<small className="creditStamp">{job.credit_day} · {creditLabel[job.credit_state]}</small>}
        {["failed","cancelled"].includes(job.status)&&<CreditLine credits={credits} free={job.retry_upload} compact/>}
        {job.conversation.length>0&&<details className="pastTurns">
          <summary>之前的对话 · {job.conversation.length} 轮</summary>
          {job.conversation.map(turn=><div key={turn.id}><p className="brief">{turn.prompt}</p>
            <a className="back" href={jobUrl(turn.id)}>{versionName(job.history.find(v=>v.id===turn.id)??job)||"查看来源"} <Icon name="right" size={14}/></a>
          </div>)}
        </details>}
        <p className="brief">{job.prompt}</p>
        {playable && <div className="reply">
          <Icon name="sparkle" size={16}/> {resultText(job)}
        </div>}
        {running(job)&&<Cancel id={id}/>}
        {playable && job.visual && <Review report={job.visual}/>}
        {playable && <ContinueEdit job={job} credits={credits}/>}
        {job.base_job_id && <a className="back" href={jobUrl(job.base_job_id)}>来源版本 <Icon name="right" size={14}/></a>}
        {job.retry_of && <a className="back" href={jobUrl(job.retry_of)}>查看上次任务</a>}
        {error && <p className="formError">{error}</p>}
        <details className="agentLog" open={!playable}>
        <summary>创作进度 · {job.events.length} 条记录</summary>
        <ol aria-live="polite">
          {job.events.map((e,i)=><li key={i} className={e.step==="verify"&&e.state==="done"?"verified":e.state}>
            <strong>{e.step==="verify"&&e.revision>0?"再次试玩":steps[e.step]||"创作进度"}{e.step==="repair"?" · 第 "+(e.revision+1)+" 轮":""}</strong>
            <small>{e.ms>=1000 ? (e.ms/1000).toFixed(1)+" 秒":e.ms>0 ? e.ms+" 毫秒":""}</small>
            <p>{e.message}</p>
          </li>)}
          {running(job) && <li className="current">{steps[job.step]||"正在创作"}…</li>}
          {job.status==="failed" && <li className="failed">{steps[job.step]||"创作"}未完成</li>}
        </ol></details>
      </aside>
      <div className="tryGame vstack">
        {playable ? <Compare job={job}/> : running(job) && job.is_edit && job.base_job_id ? <><small role="status">修改期间可继续试玩原版 · {steps[job.step]||"创作中"}</small><EarlierPreview id={job.base_job_id}/></> :
          <div className="stage waiting"><div className="over">
            {running(job) ? <><div className="spinner"/><h3>{job.status==="pending"?label(job):"正在"+(steps[job.step]||"创作")}</h3>
              <small>可以离开页面，稍后从「作品」继续查看。</small></>
            : job.status==="cancelled" ? <><h3>已取消生成</h3><p>{failure||"本次任务没有保存新版本。"}</p>
              <button className="primary" disabled={busy||(!job.retry_upload&&!!credits.blocked)} onClick={()=>retry(job)}>重新开始</button></>
            : job.status==="failed" ? <><h3>生成失败</h3><p role="alert">{failure || job.error}</p>
              {job.base_job_id&&<a className="cyan" href={jobUrl(job.base_job_id)}>旧版已保留，返回修改</a>}
              <a className="helpLink" href="/help#feedback">遇到问题？联系平台</a>
              <button className="primary" disabled={busy||(!job.retry_upload&&!!credits.blocked)} onClick={()=>retry(job)}>{job.retry_upload?"重试上传":job.is_edit?"重试修改":"重新生成"}</button></>
            : <h3>{job.publication==="quarantined"?"此版本已隔离":"作品已下架"}</h3>}
          </div></div>}
        {job.game_id&&job.history.some(v=>v.released_at||v.publication==="published")&&
          <Audience game={job.game_id} jobs={Object.fromEntries(job.history.filter(v=>v.version_id&&v.publication!=="quarantined"&&v.publication!=="withdrawn").map(v=>[v.version_id!,v.id]))}/>}
        {!!job.history.length && <details className="history" open={job.history.length>1 && window.matchMedia("(min-width: 961px)").matches}>
          <summary>版本历史 · {job.history.length}</summary>
          {job.history.map(v=><a className="versionRow" href={jobUrl(v.id)} key={v.id} aria-current={v.id===job.id?"page":undefined}>
            <div className="grow"><b className="ellipsis">{v.title}</b>
              <small>{new Date(v.created_at).toLocaleString("zh-CN")} · {duration(v.duration)}</small>
              <small>{versionName(v)}</small></div>
            <span className="genre">{label(v)}</span><Icon name="right" size={15}/></a>)}
          <small>{job.auto_approval?"试玩并确认发布后，才会切换到所选版本。":"试玩后可提交审核，审核通过后才会切换版本。"}</small>
        </details>}
      </div>
    </div>
  </section>;
}
