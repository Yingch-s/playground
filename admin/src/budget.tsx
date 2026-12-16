"use client";

import {useEffect,useRef,useState,type FormEvent} from "react";
import {send,errorMessage} from "./client";
import {Entries,type AccountBalance,type Statement} from "../../web/app/entries";
import {Icon} from "../../web/app/glyph";

type Account=AccountBalance & {hint:string;own:boolean};
type Settings={default_daily:number|null;model_limit:number|null;paused:boolean;revision:number;day:string;
  azure_usd:number|null;azure_expiry:string|null;azure_checked_at:string|null};
type Change={actor:string;owner_id:string|null;reason:string;created_at:string;delta:number;
  previous:Partial<Settings&Account>;updated:Partial<Settings&Account>};
type Data={health:{modes:string[];workers:number;checked_at:string|null};settings:Settings;accounts:Account[];recent:Change[];usage:{requests:number;running:number;failed:number;
  unconfirmed:number;unknown_tokens:number;tokens:number|null;support:number;stale_holds:number}};
type OnDone=(message:string)=>void;
const number=(form:FormData,key:string)=>form.get(key)?Number(form.get(key)):null;
const date=(ts:string)=>new Date(ts).toLocaleString("zh-CN",{hour12:false});
const limit=(n?:number|null)=>n??"未设限";

function useSubmit(done:OnDone){
  const [busy,setBusy]=useState(false);
  const [failure,setFailure]=useState("");
  const op=useRef({key:"",id:""});
  async function post(path:string,body:object,success:string){
    if(busy)return;
    setBusy(true);setFailure("");
    const key=JSON.stringify({path,body});
    if(op.current.key!==key)op.current={key,id:crypto.randomUUID()};
    try{
      await send("admin/"+path,path==="role"?body:{...body,request_id:op.current.id});
      done(success);
    }catch(e){setFailure(errorMessage(e));}
    finally{setBusy(false);}
  }
  return {busy,post,failure};
}

function Rules({data,done}:{data:Data;done:OnDone}){
  const {settings:s,usage:u,health}=data;
  const transports:Record<string,string>={https:"HTTPS",demo_http:"HTTP · 未加密",unconfigured:"配置不完整",blocked:"已阻止明文传输"};
  const {busy,post,failure}=useSubmit(done);
  const [cloud,setCloud]=useState(false);
  const cap=s.model_limit;
  const percent=cap===null?null:cap===0?100:Math.round(u.requests/cap*100);
  const completed=u.requests-u.unconfirmed-u.running;
  const days=s.azure_expiry?Math.ceil((Date.parse(s.azure_expiry)-Date.parse(s.day))/86400000):null;
  function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    const f=new FormData(e.currentTarget);
    post("policy",{default_daily:number(f,"daily"),model_limit:number(f,"cap"),paused:f.has("paused"),
      revision:s.revision,reason:f.get("reason"),...(cloud?{azure_usd:number(f,"azure"),azure_expiry:f.get("expiry")||null}:{})},"平台设置已更新");
  }
  return <div className="budgetCols">
    <div className="deskPanel budgetInfo vstack">
      <div className="between"><h3>全站模型请求</h3><small>{s.day} · 北京时间</small></div>
      <div className="budgetAmount">{u.requests} <small>/ {limit(cap)} 次</small></div>
      {percent!==null&&<div className={"budgetTrack"+(percent>=80?" warning":"")}><i style={{width:Math.min(100,percent)+"%"}}/></div>}
      <strong className={s.paused||percent!==null&&percent>=80?"budgetAlert":"cyan"}>
        {s.paused?"已手动暂停生成":cap===null?"不设全站每日请求上限":u.requests>=cap?"已达到请求上限":percent!>=80?"已使用 "+percent+"%，请留意剩余额度":"按量记录中 · 每日 00:00 重置"}</strong>
      <div className="budgetFacts">{[
        ["请求中",u.running],["结果未确认",u.unconfirmed],["代排障请求",u.support],
        ["已报告 Tokens",u.tokens?.toLocaleString()??"未知"],["缺用量数据",u.unknown_tokens],
        ["已完成请求失败率",completed?(u.failed/completed*100).toFixed(1)+"%":"—"]
      ].map(([k,v])=><div key={k}><small>{k}</small><b>{v}</b></div>)}</div>
      <small>按发起时间统计，含自动修复和重试。中断后结果未知的请求保留在总数中。服务器未返回的 Token 数量不计入合计。</small>
      {!!u.stale_holds&&<p className="budgetAlert">有 {u.stale_holds} 条预占需要检查，请核对队列与 Worker 租约。</p>}
      <h3>生成服务</h3>
      {health.workers&&health.checked_at?<><b>{health.workers} 个 Worker 在线 · {health.modes.map(m=>transports[m]).join("、")}</b>
        <small>最近心跳 {date(health.checked_at)}。此处显示连接配置，不代表服务可用。</small>
        {health.modes.includes("demo_http")&&<p className="budgetAlert">生成请求使用明文 HTTP。请保留邀请注册和创作提示，避免提交敏感内容。</p>}
        {health.modes.some(m=>["unconfigured","blocked"].includes(m))&&<p className="budgetAlert">部分 Worker 无法请求模型，请检查部署配置。</p>}
      </>:<p className="budgetAlert">过去 75 秒未收到 Worker 心跳，请检查生成服务。</p>}
      <h3>Azure 学生额度</h3>
      {s.azure_usd!=null&&s.azure_checked_at?<><b>US$ {Number(s.azure_usd).toFixed(2)} · {s.azure_expiry} 到期</b>
        <small>管理员手动核对于 {date(s.azure_checked_at)}。不含模型服务费用。</small>
        {days!==null&&days<=30&&<p className="budgetAlert">{days<0?"已过登记到期日":"距离到期还有 "+days+" 天"}</p>}</>:
        <small>尚未手动登记。未接通云账单，无法自动获取余额。</small>}
    </div>
    <form className="deskPanel budgetForm vstack" onSubmit={submit}>
      <h3>每日上限</h3>
      <label className="field">每人可交付草稿数<input className="entry" type="number" name="daily" min="0" max="10000" placeholder="留空表示不限" defaultValue={s.default_daily??""}/></label>
      <label className="field">全站模型请求数<input className="entry" type="number" name="cap" min="0" max="1000000" placeholder="未设限" defaultValue={cap??""}/></label>
      <small>留空取消对应上限，填 0 停止新增。全站上限对所有账号、排障和重试生效。</small>
      <label className="row"><input type="checkbox" name="paused" defaultChecked={s.paused}/>暂停新增模型请求</label>
      <label className="row"><input type="checkbox" checked={cloud} onChange={e=>setCloud(e.target.checked)}/>登记 Azure 学生额度</label>
      {cloud&&<div className="budgetPair">
        <label className="field">余额（美元）<input className="entry" name="azure" type="number" step="0.01" min="0" required defaultValue={s.azure_usd??""}/></label>
        <label className="field">到期日期<input className="entry" name="expiry" type="date" required defaultValue={s.azure_expiry??""}/></label>
      </div>}
      <Reason/><button className="primary" disabled={busy}>保存平台设置</button>
      {failure&&<p role="alert" className="formError">{failure}</p>}
    </form>
  </div>;
}

function Reason(){
  return <label className="field">操作原因<input className="entry" name="reason" required minLength={2} maxLength={160} placeholder="将写入管理员操作记录"/></label>;
}

function Manage({user:u,done}:{user:Account;done:OnDone}){
  const [detail,setDetail]=useState<Statement>();
  const [error,setError]=useState("");
  const {busy,post,failure}=useSubmit(done);
  const [copied,setCopied]=useState("");
  const action=u.role==="maintainer"?"撤销管理员":"授予管理员";
  useEffect(()=>{
    let live=true;
    if(u.role==="maintainer")return;
    send<Statement>("admin/statement",{target:u.id}).then(r=>{if(live)setDetail(r);}).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[u.id,u.role,u.revision]);
  function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();const f=new FormData(e.currentTarget);
    post("limits",{target:u.id,daily_limit:number(f,"daily"),delta:number(f,"delta")||0,paused:f.has("paused"),
      revision:u.revision,reason:f.get("reason")},"账号额度已更新");
  }
  return <section className="deskPanel budgetInfo vstack">
    <div className="between"><h3>{u.display_name}</h3><span className="genre">{u.role==="maintainer"?"管理员":"创作者"}</span></div>
    <small>{u.hint} · {u.id}</small>
    <button type="button" className="cyan" onClick={async()=>{
      try{await navigator.clipboard.writeText(u.id);setCopied("账号编号已复制");}
      catch{setCopied("请手动复制上方账号编号");}
    }}>{copied||"复制账号编号"}</button>
    {u.role==="maintainer"?<div className="operatorInfo">
      <h3>管理权限</h3>
      <p>可审核发布、管理内容、处理生成故障、调整额度和授权其他账号。</p>
      <p>{u.own?"这是当前登录的管理员账号，不能修改自己的权限。":"撤销后，此账号只能登录玩家站。"}</p>
    </div>:<form className="budgetForm vstack" onSubmit={submit}>
      <div className="budgetPair">
        <label className="field">个人每日上限<input type="number" className="entry" name="daily" min="0" max="10000" defaultValue={u.daily_limit??""} placeholder="跟随平台"/></label>
        <label className="field">今日增减<input type="number" className="entry" name="delta" min="-10000" max="10000" placeholder="例如 2 或 -1"/></label>
      </div>
      <label className="row"><input type="checkbox" name="paused" defaultChecked={u.paused}/>暂停此账号新增生成任务</label>
      <Reason/><button className="primary" disabled={busy}>更新账号额度</button>
    </form>}
    {!u.own&&<details className="roleGuard"><summary>管理权限</summary><form className="budgetForm vstack" onSubmit={e=>{
      e.preventDefault();const f=new FormData(e.currentTarget);
      if(window.confirm(action+" · "+u.display_name+"（"+u.id.slice(0,8)+"）？账号将退出登录，之后只能在"+(u.role==="maintainer"?"玩家站":"管理后台")+"登录。"))
        post("role",{target:u.id,role:u.role==="maintainer"?"creator":"maintainer",reason:f.get("reason")},"权限已变更，原会话已注销");
    }}><p>请核对账号编号。管理员只能登录管理后台，有审核、调额和授权权限。变更角色会立即注销此账号的全部会话。</p><Reason/>
      <button className="linebtn" disabled={busy}>{action}</button></form></details>}
    {(failure||error)&&<p role="alert" className="formError">{failure||error}</p>}
    {detail&&<Entries statement={detail} admin/>}
  </section>;
}

function Accounts({data,done}:{data:Data;done:OnDone}){
  const [query,setQuery]=useState("");
  const target=new URLSearchParams(location.search).get("target");
  const [selected,select]=useState(target??"");
  const [role,switchRole]=useState<Account["role"]>(data.accounts.find(a=>a.id===target)?.role??"creator");
  const rows=data.accounts.filter(a=>a.role===role&&[a.id,a.hint,a.display_name].join(" ").toLowerCase().includes(query.toLowerCase().trim()));
  const active=rows.find(a=>a.id===selected)??rows[0];
  return <div className="deskGrid">
    <div className="deskPanel">
      <div className="scopeTabs accountTabs" aria-label="账号类型">
        {(["creator","maintainer"] as const).map(key=><button key={key} aria-pressed={role===key}
          onClick={()=>{switchRole(key);select("");setQuery("");}}>
          {key==="creator"?"创作者":"管理员"} · {data.accounts.filter(a=>a.role===key).length}</button>)}
      </div>
      <div className="deskSearch row"><Icon name="search" size={17}/><input placeholder="昵称、编号或脱敏邮箱" aria-label="查找账号" value={query} onChange={e=>setQuery(e.target.value)}/></div>
      <div className="deskRows">{rows.map(u=><button className={active===u?"chosen":""} key={u.id} onClick={()=>select(u.id)}>
        <div className="grow"><b className="ellipsis">{u.display_name}{u.own?"（我）":""}</b><small>{u.id.slice(0,8)} · {u.hint}</small></div>
        <span className="genre">{u.role==="maintainer"?"管理员":u.paused?"暂停":"余 "+limit(u.remaining)}</span></button>)}
        {!rows.length&&<small>没有匹配的账号</small>}
      </div>
    </div>
    {active?<Manage key={active.id+active.revision+active.role} user={active} done={done}/>:
      <section className="deskPanel empty">请选择需要管理的账号</section>}
  </div>;
}

export function Budget({view,refresh,done}:{view:"budget"|"accounts"|"changes";refresh:number;done:OnDone}){
  const [data,setData]=useState<Data>();
  const [error,setError]=useState("");
  useEffect(()=>{
    let live=true;
    send<Data>("admin/budget",{},"GET").then(r=>{if(live){setData(r);setError("");}}).catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[refresh,view]);
  return <section className="budget">
    {error&&<p className="formError" role="alert">{error}</p>}
    {data?view==="budget"?<Rules data={data} done={done} key={data.settings.revision}/>:view==="accounts"?<Accounts data={data} done={done}/>:
      <section className="deskPanel budgetInfo">{!data.recent.length&&<p>暂无额度变动</p>}{data.recent.map((c,i)=><div className="creditRow" key={i}>
        <div><b>{c.owner_id?"账号 "+c.owner_id.slice(0,8):"平台预算"}</b><p>{c.reason}</p>
          <small>{date(c.created_at)} · 操作人 {c.actor.slice(0,8)}</small></div>
        <div>{c.owner_id?"余额 "+limit(c.previous.remaining)+" → "+limit(c.updated.remaining):
          "调用上限 "+limit(c.previous.model_limit)+" → "+limit(c.updated.model_limit)}
          <small>每日分配 {limit(c.previous.allocation??c.previous.default_daily)} → {limit(c.updated.allocation??c.updated.default_daily)} · {c.previous.paused?"暂停":"启用"} → {c.updated.paused?"暂停":"启用"}</small>
        </div></div>)}</section>:!error&&<p>获取用量中…</p>}
  </section>;
}
