"use client";

import {useEffect,useState,useRef,useMemo, type FormEvent} from "react";
import {Shell,type Page} from "./navigation";
import {Overview,type Series} from "./overview";
import {send,errorMessage} from "./client";
import {bindAccount} from "../../web/app/client-api";
import {duration,steps} from "../../web/app/labels";
import {Budget} from "./budget";
import {Reviews,type ReviewPolicy} from "./reviews";
import {Icon} from "../../web/app/glyph";
import {Audience} from "../../web/app/audience";

import {Support} from "./support";

type Version={owned:boolean;visibility:string;featured_rank:number|null;game_id:string;version:string;title:string;description:string;tag:string;author:string;revision:number;
  status:string;published_version_id:string;quarantined:boolean;prefix:string;objects:number;created_at:string;released_at:string};
type Trace={node?:string;before?:number;after?:number;mode?:string;blocks?:number;limit?:number;reserved?:number;
  name?:string;ok?:boolean;size?:number;protected?:number;palette?:boolean;visible?:boolean;toward_color?:number;checked_frames?:number;folded?:boolean};
type EventLine={step:string;ms:number;tokens:number;metrics?:Trace};

function stepDetail(ev:EventLine){
  const m=ev.metrics;
  if(m){
    const role=({plan:"策划",implement:"实现",edit:"修改",edit_source:"完整脚本",repair:"修复"} as Record<string,string>)[m.node||""]||"";
    if(ev.step==="context"&&m.before&&m.after&&m.limit){
      const percent=Math.max(0,Math.round((1-m.after/m.before)*100));
      const kb=(bytes:number)=>(bytes/1024).toFixed(1);
      return role+" · "+kb(m.after)+" / "+kb(m.limit)+" KiB"+
        (m.mode==="blocks"?" · "+m.blocks+" 段":"")+(percent?" · 压缩 "+percent+"%":"")+
        (m.folded?" · 已归纳工具结果":"")+" · 预留输出 "+m.reserved;
    }
    if(ev.step==="tool")return role+" · "+m.name+" · "+(m.ok?"已读取":"请求被拒绝")+" · "+m.size+" B";
    if(ev.step==="overflow")return role+" · 输入上限 "+m.limit+" B";
    if(ev.step==="tool_fallback")return role+" · 本轮停用工具";
    if(ev.step==="constraints")return (m.palette?"保留原版玩法 · ":"")+"校正 "+m.protected+" 项";
    if(ev.step==="palette")return (m.visible?"检测到变色":"未确认变色")+" · "+m.checked_frames+" 组画面";
  }
  return (ev.ms<1000?ev.ms+" ms":(ev.ms/1000).toFixed(1)+" 秒")+
    (ev.tokens>0?" · "+ev.tokens.toLocaleString()+" tokens":"");
}

type Job={id:string;status:string;step:string;duration:number;tokens:number;title:string;error:string;error_code:string;candidate:boolean;
  retry_of:string;retried:string;game_id:string;version_id:string;base_job_id:string;prefix:string;created_at:string;repairs:number;
  events:EventLine[]|null};
type Report={id:string;game_id:string;version:string;reason:string;title:string;created_at:string;resolution:string};
type Entry={actor:string;target_user_id:string|null;reason:string;action:string;game_id:string;version_id:string;report_id:string;
  job_id:string;new_job_id:string;created_at:string};
type Featured={id:string;title:string;featured_rank:number};
export type Data={operator:{id:string;name:string};site:string;trend:Series;review_policy:ReviewPolicy;featured:Featured[];stats:Record<string,number>;jobs:Job[];versions:Version[];reports:Report[];logs:Entry[]};
type FileCheck={files:{name:string;size:number;hash:string;state:string}[];cover:string;healthy:boolean};
const actions:Record<string,string>={archive:"归档作品",unarchive:"移出归档",copy_version:"恢复草稿",unpublish:"停止发布",support:"答复反馈",review_policy:"修改审批方式",auto_approved:"自动审批通过",feature:"调整精选",share:"管理分享",quota:"账号额度",budget:"平台预算",submit:"提交审核",approved:"审核通过",rejected:"审核退回",cancel_review:"撤回审核",retry:"重试任务",keep:"核实后保留",quarantine:"隔离版本",release:"解除隔离",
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

export function Desk({page:tab}:{page:Page}){
  const [data,setData]=useState<Data>();
  const [refresh,setRefresh]=useState(0);
  const [error,setError]=useState("");
  const [message,setMessage]=useState("");
  const [updated,setUpdated]=useState(Date.now());
  const params=new URLSearchParams(location.search);
  const [query,setQuery]=useState("");
  const [filter,setFilter]=useState(params.get("filter")||"所有状态");
  const [selected,setSelected]=useState(params.get("item")||"");
  const [op,setOp]=useState<Operation>();
  useEffect(()=>{
    let active=true,timer:number,loading=false;
    async function load(){
      if(loading)return;
      clearTimeout(timer);
      loading=true;
      try{
        const next=await send<Data>("admin/desk",{},"GET");
        if(active){bindAccount(next.operator.id);setData(next);setUpdated(Date.now());setError("");}
      }catch(e){
        if(!active)return;
        setError(errorMessage(e));
      }
      loading=false;
      if(active)timer=window.setTimeout(load,15000);
    }
    load();
    window.addEventListener("focus",load);
    return ()=>{active=false;window.clearTimeout(timer);window.removeEventListener("focus",load);};
  },[refresh]);
  function jump(page:Page,id:string){
    if(page!==tab){location.assign("/"+page+"?item="+encodeURIComponent(id));return;}
    setQuery("");setFilter("所有状态");setSelected(id);
  }
  const rows=useMemo(()=>{
    if(!data)return [];
    if(tab==="jobs")return data.jobs.map((j,i)=>({i,id:j.id,title:j.title||"任务 "+short(j.id),meta:steps[j.step]+" · "+date(j.created_at),state:states[j.status]}));
    if(tab==="games")return data.versions.map((v,i)=>({i,id:keyOf(v.game_id,v.version),title:v.title,meta:(current(v)&&v.featured_rank?"精选 "+v.featured_rank+" · ":"")+v.author+" · "+short(v.version),state:status(v)}));
    if(tab==="reports")return data.reports.map((r,i)=>({i,id:r.id,title:r.title,meta:r.reason,state:r.resolution?"已处理":"待处理"}));
    if(tab!=="logs")return [];
    return data.logs.map((l,i)=>({i,id:l.created_at+l.action+i,title:actions[l.action]||"维护操作",meta:date(l.created_at)+" · "+l.reason,state:l.action==="auto_approved"?"系统":short(l.actor)}));
  },[tab,data]);
  const filtered=rows.filter(r=>(filter==="所有状态"||filter===r.state||(filter==="进行中"&&["排队中","生成中"].includes(r.state)))&&
    [r.id,r.title,r.meta,r.state].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  const row=filtered.find(r=>r.id===selected)??(selected&&!query&&filter==="所有状态"?undefined:filtered[0]);
  const j=data&&tab==="jobs"&&row?data.jobs[row.i]:undefined;
  const r=data&&tab==="reports"&&row?data.reports[row.i]:undefined;
  const l=data&&tab==="logs"&&row?data.logs[row.i]:undefined;
  const v=data&&row?(tab==="games"?data.versions[row.i]:r?data.versions.find(v=>v.game_id===r.game_id&&v.version===r.version):undefined):undefined;
  const command=(action:string)=><button className={["withdraw","quarantine"].includes(action)?"danger linebtn":"linebtn"}
    onClick={()=>setOp({action,version:v,job:j,report:r})}>{actions[action]}</button>;
  if(!data)return <main className="initial"><div role="status">{error||"正在读取管理数据…"}</div>
    {error&&<button className="linebtn" onClick={()=>setRefresh(n=>n+1)}>重试</button>}</main>;
  return <Shell page={tab} operator={data.operator} stats={data.stats} online={!error}
      updated={updated} refresh={()=>setRefresh(n=>n+1)}>
    {error&&<p role="alert" className="formError">{error}</p>}
    {message&&<p className="cyan" role="status">{message}</p>}
    {tab==="overview"?<Overview data={data}/>:tab==="support"?<Support refresh={refresh} done={msg=>{setMessage(msg);setRefresh(n=>n+1);}}/>:tab==="budget"||tab==="accounts"||tab==="changes"?<Budget view={tab} refresh={refresh} done={msg=>{setMessage(msg);setRefresh(n=>n+1);}}/>:tab==="reviews"?<Reviews policy={data.review_policy} refresh={refresh} done={msg=>{setMessage(msg);setRefresh(n=>n+1);}}/>:
    <div className="deskGrid"><section className="deskPanel">
      <div className="deskSearch row"><Icon name="search" size={17}/><input value={query} onChange={e=>{setQuery(e.target.value);setSelected("");}} aria-label="搜索记录" placeholder="搜索名称或编号"/>
      {tab!=="logs"&&<select aria-label="状态筛选" value={filter} onChange={e=>{setFilter(e.target.value);setSelected("");}}>
        {["所有状态",...(tab==="jobs"?["进行中"]:[]),...new Set(rows.map(t=>t.state)),...(filter==="所有状态"||filter==="进行中"||rows.some(t=>t.state===filter)?[]:[filter])].map(t=><option key={t}>{t}</option>)}</select>}</div>
      <div className="deskRows">{filtered.map(t=><button key={t.id} className={row===t?"chosen":""} onClick={()=>setSelected(t.id)}>
        <div className="grow"><b className="ellipsis">{t.title}</b><small className="ellipsis">{t.meta}</small></div>
        <span className={warn(t.state)?"genre alertTag":"genre"}>{t.state}</span>
      </button>)}
      {!filtered.length&&<p className="empty">没有符合条件的记录</p>}</div>
      <small className="deskCount">{filtered.length} 条记录 {tab==="jobs"||tab==="logs"?" · 最近 200 条内筛选":""}</small>
    </section>
    <section className="deskPanel detail vstack">
      {!row?<div className="empty">{selected?"这条记录已不在当前列表，请重新选择。":"暂无详情"}</div>:<>
        <div className="between"><h2>{row.title}</h2><span className="genre">{row.state}</span></div>
        {j&&<>
          <code>{j.id}</code>
          <p>{steps[j.step]} · {duration(j.duration)} · {j.tokens?j.tokens.toLocaleString()+" tokens":"暂无用量"}</p>
          {j.error&&<p className="formError">{j.error} {j.error_code}</p>}
          {j.candidate&&j.status==="failed"&&j.step==="upload"?<Files job={j}/>:j.prefix&&<code>{j.prefix}</code>}
          {j.base_job_id&&<button className="back" onClick={()=>jump("jobs",j.base_job_id)}>来源任务 {short(j.base_job_id)}</button>}
          <div className="row wrap">
            {j.status==="failed"&&!j.retried&&command("retry")}
            {j.retry_of&&<button className="linebtn" onClick={()=>jump("jobs",j.retry_of)}>原任务 {short(j.retry_of)}</button>}
            {j.retried&&<button className="linebtn" onClick={()=>jump("jobs",j.retried)}>查看重试 {short(j.retried)}</button>}
            {j.game_id&&<button className="primary" onClick={()=>jump("games",keyOf(j.game_id,j.version_id))}>查看版本与文件</button>}
          </div>
          <hr/><h3>步骤记录</h3>
          {!j.events?.length&&<small>暂无已完成步骤</small>}
          {j.events?.map((ev,i)=><div className="between stepLine" key={i}><span>{steps[ev.step]}</span>
            <small>{stepDetail(ev)}</small></div>)}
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
            {current(v)&&v.status==="published"&&v.visibility==="public"&&<a className="back" href={data.site+"/play/"+v.game_id} target="_blank" rel="noopener noreferrer">游玩页 <Icon name="right" size={15}/></a>}
          </div>
          {!r&&current(v)&&!v.quarantined&&v.status==="published"&&v.visibility==="public"&&
            <Spotlight key={keyOf(v.game_id,v.version)} version={v} selected={data.featured}
              done={()=>{setRefresh(n=>n+1);setMessage("首页精选已更新。");}}/>}
          {!r&&<Audience endpoint="admin/audience" key={v.game_id} game={v.game_id}/>}
          <Files version={v}/>
        </>}
        {l&&<>
          <small>{date(l.created_at)} · {l.action==="auto_approved"?"自动审批设置人":"操作人"} {l.actor}</small>
          {l.target_user_id&&<a className="cyan" href={"/accounts?target="+l.target_user_id}>目标账号 · {l.target_user_id}</a>}
          <p className="complaint">{l.reason}</p>
          {l.game_id&&<><code>{l.game_id}/{l.version_id}</code><button className="linebtn" onClick={()=>jump("games",keyOf(l.game_id,l.version_id))}>查看版本</button></>}
          {l.report_id&&<button className="linebtn" onClick={()=>jump("reports",l.report_id)}>查看举报</button>}
          {l.job_id&&<button className="linebtn" onClick={()=>jump("jobs",l.job_id)}>原任务 {short(l.job_id)}</button>}
          {l.new_job_id&&<button className="linebtn" onClick={()=>jump("jobs",l.new_job_id)}>新任务 {short(l.new_job_id)}</button>}
        </>}
      </>}
    </section></div>}
    {op&&<Decision op={op} close={()=>setOp(undefined)} done={id=>{
      setMessage(actions[op.action]+"已记录"+(id?" · 新任务 "+short(id):""));
      if(id)jump("jobs",id);
      setOp(undefined);setRefresh(n=>n+1);
    }}/>}
  </Shell>;
}
