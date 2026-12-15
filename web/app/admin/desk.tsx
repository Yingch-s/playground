"use client";

import {useEffect,useState,useRef,useMemo, type FormEvent} from "react";
import {send,RequestError,errorMessage} from "../client-api";
import {duration,steps} from "../job";
import {Budget} from "./budget";
import {Reviews} from "./reviews";
import {Icon} from "../shared";
import {Audience} from "../audience";

type Version={owned:boolean;visibility:string;featured_rank:number|null;game_id:string;version:string;title:string;description:string;tag:string;author:string;revision:number;
  status:string;published_version_id:string;quarantined:boolean;prefix:string;objects:number;created_at:string;released_at:string};
type Job={id:string;status:string;step:string;duration:number;tokens:number;title:string;error:string;error_code:string;candidate:boolean;
  retry_of:string;retried:string;game_id:string;version_id:string;base_job_id:string;prefix:string;created_at:string;repairs:number;
  events:{step:string;ms:number;tokens:number}[]|null};
type Report={id:string;game_id:string;version:string;reason:string;title:string;created_at:string;resolution:string};
type Entry={actor:string;reason:string;action:string;game_id:string;version_id:string;report_id:string;
  job_id:string;new_job_id:string;created_at:string};
type Featured={id:string;title:string;featured_rank:number};
type Data={featured:Featured[];stats:Record<string,number>;jobs:Job[];versions:Version[];reports:Report[];logs:Entry[]};
type FileCheck={files:{name:string;size:number;hash:string;state:string}[];cover:string;healthy:boolean};
const tabs=["生成任务","游戏与文件","内容举报","操作记录","发布审核","额度管理"];
const actions:Record<string,string>={feature:"调整精选",share:"管理分享",quota:"账号额度",budget:"平台预算",submit:"提交审核",approved:"审核通过",rejected:"审核退回",cancel_review:"撤回审核",retry:"重试任务",keep:"核实后保留",quarantine:"隔离版本",release:"解除隔离",
  withdraw:"下架游戏",redraft:"退至草稿",restore:"重新上架",metadata:"编辑信息",role:"角色变更"};
const states:Record<string,string>={running:"生成中",pending:"排队中",succeeded:"已完成",failed:"失败",cancelled:"已取消",
  ok:"正常",missing:"缺失",damaged:"损坏",unavailable:"读取失败"};
const date=(s:string)=>new Date(s).toLocaleString("zh-CN",{hour12:false});
const short=(s?:string)=>s?.slice(0,8)??"—";
const keyOf=(game:string,version:string)=>game+"/"+version;
const current=(v:Version)=>v.published_version_id===v.version;
const status=(v:Version)=>v.quarantined?"已隔离":current(v)?v.status==="published"?"已发布":"已下架":v.released_at?"历史版本":"草稿";
const warn=(state:string)=>["失败","待处理","已下架","已隔离","读取失败","缺失","损坏"].includes(state);
type Operation={action:string;version?:Version;report?:Report;job?:Job};

function Decision({op,close,done}:{op:Operation;close:()=>void;done:(id?:string)=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const {action,version:v,report,job}=op;
  useEffect(()=>{const el=dialog.current!;el.showModal();return ()=>el.close();},[]);
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(busy)return;
    const fields=Object.fromEntries(new FormData(e.currentTarget));
    setBusy(true);
    try{
      const data=job?await send<{id:string}>("admin/retry",{job_id:job.id,...fields}):
        await send<{id?:string}>("admin/actions",{action,game_id:v!.game_id,version:v!.version,
          revision:v!.revision,report_id:report?.id,...fields});
      done(data.id);
    }catch(err){setError(errorMessage(err));setBusy(false);}
  }
  return <dialog className="access" ref={dialog} aria-label={actions[action]} onCancel={e=>{e.preventDefault();if(!busy)close();}}>
    <form className="accessBody vstack" onSubmit={submit}>
      <div className="between"><h2>{actions[action]}</h2><button className="icon" type="button" aria-label="关闭" disabled={busy} onClick={close}><Icon name="close"/></button></div>
      <p>{v?v.title+" · "+short(v.version):"任务 "+short(job?.id)}</p>
      {action==="metadata"&&v&&<>
        <label className="field">标题<input className="entry" name="title" required maxLength={40} defaultValue={v.title}/></label>
        <label className="field">简介<textarea className="entry" name="description" required rows={3} maxLength={200} defaultValue={v.description}/></label>
        <label className="field">主标签<input className="entry" name="tag" required maxLength={12} defaultValue={v.tag}/></label>
      </>}
      {job&&<small>保留原任务，以作者身份创建关联任务。重新生成可能产生模型费用。</small>}
      {action==="quarantine"&&v&&<small>{current(v)?"当前公开版本将同时下架。":"当前公开版本不变。"}隔离后不能预览或发布，文件保留。</small>}
      {action==="redraft"&&<small>不恢复公开访问。作者需要重新试玩和送审，批准后才能上线。</small>}
      {action==="release"&&<small>通过完整性检查后解除隔离。已下架的游戏仍需单独上架。</small>}
      <label className="field">处理原因<textarea className="entry" name="reason" rows={3} minLength={2} maxLength={240} required placeholder="请说明判断依据，不填个人信息。"/></label>
      {error&&<p role="alert" className="formError">{error}</p>}
      <button className="primary" disabled={busy}>{busy?"处理中…":"确认"+actions[action]}</button>
    </form>
  </dialog>;
}

function Files({version:v,job}:{version?:Version;job?:Job}){
  const [result,setResult]=useState<FileCheck>();
  const [error,setError]=useState("");
  const [count,setCount]=useState(0);
  useEffect(()=>{
    let alive=true;
    setResult(undefined); setError("");
    send<FileCheck>(v?"admin/inspect":"admin/candidate",v?{game_id:v.game_id,version:v.version}:{job_id:job!.id}).then(r=>{if(alive)setResult(r);})
      .catch(e=>{if(alive)setError(errorMessage(e));});
    return ()=>{alive=false;};
  },[v?.game_id,v?.version,job?.id,count]);
  return <section className="fileCheck">
    <div className="between"><b>存储文件 · {v?.objects??result?.files.length??"…"}</b>
      <button className="back" onClick={()=>setCount(c=>c+1)}><Icon name="restart" size={15}/>重新校验</button></div>
    <code>{v?.prefix??job?.prefix}</code>
    {!result?<small>{error||"正在回读文件并核对 SHA-256…"}</small>:<>
      {result.cover&&<img src={"data:image/png;base64,"+result.cover} alt="版本封面"/>}
      <p className={result.healthy?"cyan":"formError"}>{result.healthy?"全部文件与版本记录一致":"文件异常，请检查后再开放访问"}</p>
      {result.files.map(f=><details key={f.name}><summary>
        <span className={f.state==="ok"?"cyan":"formError"}>{states[f.state]}</span> {f.name} <small>{(f.size/1024).toFixed(1)} KB</small>
      </summary><code>SHA-256 {f.hash}</code></details>)}
    </>}
  </section>;
}

function Spotlight({version:v,selected,done}:{version:Version;selected:Featured[];done:()=>void}){
  const [rank,setRank]=useState("");
  const [reason,setReason]=useState("");
  const [expected,setExpected]=useState<string|null>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const occupant=(n:string)=>selected.find(row=>String(row.featured_rank)===n);
  const stale=(occupant(rank)?.id??null)!==expected;
  async function save(e:FormEvent){
    e.preventDefault();
    if(busy||!rank||stale)return;
    setBusy(true);setError("");
    try{
      await send("admin/feature",{game_id:v.game_id,version:v.version,rank:Number(rank)||null,expected,reason});
      setRank("");setExpected(null);setReason("");done();
    }catch(e){setError(errorMessage(e));}
    finally{setBusy(false);}
  }
  return <details className="spotlight"><summary>首页精选{v.featured_rank?" · 第 "+v.featured_rank+" 位":""}</summary>
    <form className="vstack" onSubmit={save}>
      <label className="field">精选位置
        <select className="entry" required value={rank}
          onChange={e=>{setRank(e.target.value);setExpected(occupant(e.target.value)?.id??null);}}>
          <option value="">选择位置</option>
          {[1,2,3].map(n=><option key={n} value={n} disabled={n===v.featured_rank}>
            第 {n} 位 · {occupant(String(n))?.title??"空位"}</option>)}
          {v.featured_rank&&<option value="0">移出精选</option>}
        </select>
      </label>
      {stale?<small role="alert">此位置已变化，请重新选择。</small>:expected&&<small>将替换《{occupant(rank)?.title}》，原作品仍可正常游玩。</small>}
      <label className="field">调整原因<input className="entry" minLength={2} maxLength={180} required
        value={reason} onChange={e=>setReason(e.target.value)}/></label>
      {error&&<small role="alert" className="formError">{error}</small>}
      <button className="linebtn" disabled={!rank||stale||busy||reason.trim().length<2}>确认调整精选</button>
    </form>
  </details>;
}

export function Desk(){
  const [data,setData]=useState<Data>();
  const [refresh,setRefresh]=useState(0);
  const [error,setError]=useState("");
  const [message,setMessage]=useState("");
  const [tab,setTab]=useState(4);
  const [query,setQuery]=useState("");
  const [filter,setFilter]=useState("所有状态");
  const [selected,setSelected]=useState("");
  const [op,setOp]=useState<Operation>();
  useEffect(()=>{
    let active=true,timer:number;
    async function load(){
      try{
        const next=await send<Data>("admin/desk",{},"GET");
        if(active){setData(next);setError("");}
      }catch(e){
        if(!active)return;
        if(e instanceof RequestError&&[401,403].includes(e.status)){location.replace("/admin");return;}
        setError(errorMessage(e));
      }
      if(active)timer=window.setTimeout(load,6000);
    }
    load();
    return ()=>{active=false;window.clearTimeout(timer);};
  },[refresh]);
  function jump(i:number,id=""){
    setTab(i);setQuery("");setFilter("所有状态");setSelected(id);
  }
  const rows=useMemo(()=>{
    if(!data)return [];
    if(tab===0)return data.jobs.map((j,i)=>({i,id:j.id,title:j.title||"任务 "+short(j.id),meta:steps[j.step]+" · "+date(j.created_at),state:states[j.status]}));
    if(tab===1)return data.versions.map((v,i)=>({i,id:keyOf(v.game_id,v.version),title:v.title,meta:(current(v)&&v.featured_rank?"精选 "+v.featured_rank+" · ":"")+v.author+" · "+short(v.version),state:status(v)}));
    if(tab===2)return data.reports.map((r,i)=>({i,id:r.id,title:r.title,meta:r.reason,state:r.resolution?"已处理":"待处理"}));
    return data.logs.map((l,i)=>({i,id:l.created_at+l.action,title:actions[l.action]||"维护操作",meta:date(l.created_at)+" · "+l.reason,state:short(l.actor)}));
  },[tab,data]);
  const filtered=rows.filter(r=>(filter==="所有状态"||filter===r.state)&&
    [r.id,r.title,r.meta,r.state].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  const row=filtered.find(r=>r.id===selected)??filtered[0];
  const j=data&&tab===0&&row?data.jobs[row.i]:undefined;
  const r=data&&tab===2&&row?data.reports[row.i]:undefined;
  const l=data&&tab===3&&row?data.logs[row.i]:undefined;
  const v=data&&row?(tab===1?data.versions[row.i]:r?data.versions.find(v=>v.game_id===r.game_id&&v.version===r.version):undefined):undefined;
  const command=(action:string)=><button className={["withdraw","quarantine"].includes(action)?"danger linebtn":"linebtn"}
    onClick={()=>setOp({action,version:v,job:j,report:r})}>{actions[action]}</button>;
  if(!data)return <div className="empty">{error||"加载维护台…"}</div>;
  const s=data.stats;
  return <>
    <div className="deskStats">{[
      ["生成任务",s.total,"排队或运行 "+s.active+" · 失败 "+s.failed],
      ["生成成功率",s.success+s.failed?(s.success*100/(s.success+s.failed)).toFixed(1)+"%":"—","成功平均耗时 "+(s.seconds==null?"—":duration(s.seconds))],
      ["已报告 tokens",s.tokens?.toLocaleString()??"—","按模型返回用量合计"],
      ["已发布游戏",s.published,"隔离版本 "+s.isolated+" · 待处理 "+s.open]
    ].map(([label,n,note])=><div key={label}><span>{label}</span><b>{n}</b><small>{note}</small></div>)}</div>
    <div className="between deskTabs"><div className="tabs">{tabs.map((t,i)=>
      <button key={t} aria-pressed={i===tab} className={i===tab?"current":""} onClick={()=>{jump(i);setMessage("");}}>{t}{i===4&&s.awaiting>0?" · "+s.awaiting:""}{i===2&&s.open>0?" · "+s.open:""}</button>)}</div>
      <button className="icon" aria-label="刷新维护台" onClick={()=>setRefresh(n=>n+1)}><Icon name="restart"/></button></div>
    {error&&<p role="alert" className="formError">{error}</p>}
    {message&&<p className="cyan" role="status">{message}</p>}
    {tab===5?<Budget refresh={refresh} done={msg=>{setMessage(msg);setRefresh(n=>n+1);}}/>:tab===4?<Reviews refresh={refresh} done={msg=>{setMessage(msg);setRefresh(n=>n+1);}}/>:
    <div className="deskGrid"><section className="deskPanel">
      <div className="deskSearch row"><Icon name="search" size={17}/><input value={query} onChange={e=>setQuery(e.target.value)} aria-label="搜索记录" placeholder="搜索名称或编号"/>
      {tab!==3&&<select aria-label="状态筛选" value={filter} onChange={e=>setFilter(e.target.value)}>
        {["所有状态",...new Set(rows.map(t=>t.state)),...(filter==="所有状态"||rows.some(t=>t.state===filter)?[]:[filter])].map(t=><option key={t}>{t}</option>)}</select>}</div>
      <div className="deskRows">{filtered.map(t=><button key={t.id} className={row===t?"chosen":""} onClick={()=>setSelected(t.id)}>
        <div className="grow"><b className="ellipsis">{t.title}</b><small className="ellipsis">{t.meta}</small></div>
        <span className={warn(t.state)?"genre alertTag":"genre"}>{t.state}</span>
      </button>)}
      {!row&&<p className="empty">没有符合条件的记录</p>}</div>
      <small className="deskCount">{filtered.length} 条记录 {tab===0||tab===3?" · 最近 200 条内筛选":""}</small>
    </section>
    <section className="deskPanel detail vstack">
      {!row?<div className="empty">暂无详情</div>:<>
        <div className="between"><h2>{row.title}</h2><span className="genre">{row.state}</span></div>
        {j&&<>
          <code>{j.id}</code>
          <p>{steps[j.step]} · {duration(j.duration)} · {j.tokens?j.tokens.toLocaleString()+" tokens":"暂无用量"}</p>
          {j.error&&<p className="formError">{j.error} {j.error_code}</p>}
          {j.candidate&&j.status==="failed"&&j.step==="upload"?<Files job={j}/>:j.prefix&&<code>{j.prefix}</code>}
          {j.base_job_id&&<button className="back" onClick={()=>jump(0,j.base_job_id)}>来源任务 {short(j.base_job_id)}</button>}
          <div className="row wrap">
            {j.status==="failed"&&!j.retried&&command("retry")}
            {j.retry_of&&<button className="linebtn" onClick={()=>jump(0,j.retry_of)}>原任务 {short(j.retry_of)}</button>}
            {j.retried&&<button className="linebtn" onClick={()=>jump(0,j.retried)}>查看重试 {short(j.retried)}</button>}
            {j.game_id&&<button className="primary" onClick={()=>jump(1,keyOf(j.game_id,j.version_id))}>查看版本与文件</button>}
          </div>
          <hr/><h3>步骤记录</h3>
          {!j.events?.length&&<small>暂无已完成步骤</small>}
          {j.events?.map((ev,i)=><div className="between stepLine" key={i}><span>{steps[ev.step]}</span>
            <small>{ev.ms<1000?ev.ms+" ms":(ev.ms/1000).toFixed(1)+" 秒"} {ev.tokens>0?" · "+ev.tokens.toLocaleString()+" tokens":""}</small></div>)}
        </>}
        {r&&<><p className="complaint">{r.reason}</p><small>{date(r.created_at)} · {r.resolution?actions[r.resolution]:"等待核实"}</small></>}
        {v&&<>
          <p>{v.description}</p><small>{v.author} · {v.tag} · {status(v)} · {date(v.created_at)}</small>
          <div className="row wrap">
            {r?!r.resolution&&<>{command("keep")}{!v.quarantined&&command("quarantine")}{current(v)&&v.status==="published"&&command("withdraw")}</>:<>
              {!v.owned&&command("metadata")}{command(v.quarantined?"release":"quarantine")}
              {current(v)&&!v.quarantined&&command(v.status==="withdrawn"?"restore":"withdraw")}
              {v.owned&&current(v)&&!v.quarantined&&v.status==="withdrawn"&&command("redraft")}
            </>}
            {current(v)&&v.status==="published"&&v.visibility==="public"&&<a className="back" href={"/play/"+v.game_id}>游玩页 <Icon name="right" size={15}/></a>}
          </div>
          {!r&&current(v)&&!v.quarantined&&v.status==="published"&&v.visibility==="public"&&
            <Spotlight key={keyOf(v.game_id,v.version)} version={v} selected={data.featured}
              done={()=>{setRefresh(n=>n+1);setMessage("首页精选已更新。");}}/>}
          {!r&&<Audience key={v.game_id} game={v.game_id}/>}
          <Files version={v}/>
        </>}
        {l&&<>
          <small>{date(l.created_at)} · {l.action==="role"?"目标账号":"维护者"} {l.actor}</small>
          <p className="complaint">{l.reason}</p>
          {l.game_id&&<><code>{l.game_id}/{l.version_id}</code><button className="linebtn" onClick={()=>jump(1,keyOf(l.game_id,l.version_id))}>查看版本</button></>}
          {l.report_id&&<button className="linebtn" onClick={()=>jump(2,l.report_id)}>查看举报</button>}
          {l.job_id&&<button className="linebtn" onClick={()=>jump(0,l.job_id)}>原任务 {short(l.job_id)}</button>}
          {l.new_job_id&&<button className="linebtn" onClick={()=>jump(0,l.new_job_id)}>新任务 {short(l.new_job_id)}</button>}
        </>}
      </>}
    </section></div>}
    {op&&<Decision op={op} close={()=>setOp(undefined)} done={id=>{
      setMessage(actions[op.action]+"已记录"+(id?" · 新任务 "+short(id):""));
      if(id)jump(0,id);
      setOp(undefined);setRefresh(n=>n+1);
    }}/>}
  </>;
}
