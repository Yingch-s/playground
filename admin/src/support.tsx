import {useEffect,useState,type FormEvent} from "react";
import {topics,type Ticket} from "../../web/app/labels";
import {send,errorMessage} from "./client";

type Entry=Ticket&{owner_id:string|null;author:string|null};
const date=(stamp:string)=>new Date(stamp).toLocaleString("zh-CN",{hour12:false});

function Reply({item,done}:{item:Entry;done:()=>void}){
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  async function answer(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(busy)return;
    const reply=String(new FormData(e.currentTarget).get("reply")||"").trim();
    if(!window.confirm("确认向这位"+(item.owner_id?"用户":"游客")+"回复并标记为已处理？"))return;
    setBusy(true);setError("");
    try{await send("admin/support/"+item.id+"/answer",{reply});done();}
    catch(e){setError(errorMessage(e));setBusy(false);}
  }
  return <section className="deskPanel detail vstack contact">
    <div className="between wrap"><h2>{topics[item.category]}</h2><small>{date(item.created_at)}</small></div>
    {item.owner_id?<a className="cyan" href={"/accounts?target="+item.owner_id}>{item.author} · {item.owner_id}</a>:<small>游客 · 凭查询码查看回复</small>}
    <p className="complaint">{item.message}</p>
    {item.reply?<><b>已回复 · {date(item.answered_at!)}</b><p>{item.reply}</p></>:
    <form className="vstack" onSubmit={answer}>
      <label>站内回复<textarea className="entry" name="reply" minLength={2} maxLength={800} required rows={6} disabled={busy}
          placeholder="说明处理结果或下一步。请勿索要密码、邀请码或查询码。"/></label>
      <small>此操作仅发送站内答复，不会更改凭据或删除账号。处理账号问题前需核实身份。</small>
      {error&&<p role="alert" className="formError">{error}</p>}
      <button className="primary" disabled={busy}>{busy?"提交中…":"回复并完成"}</button>
    </form>}
  </section>;
}

export function Support({refresh,done}:{refresh:number;done:(s:string)=>void}){
  const [rows,setRows]=useState<Entry[]>();
  const [selected,select]=useState("");
  const [past,setPast]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{
    let active=true;
    function update(){send<Entry[]>("admin/support",{},"GET").then(list=>{
      if(active){setRows(list);setError("");}
    }).catch(e=>{if(active)setError(errorMessage(e));});}
    update();
    const t=setInterval(update,30000);
    return ()=>{active=false;clearInterval(t);};
  },[refresh]);
  const items=rows?.filter(i=>!!i.answered_at===past);
  const item=items?.find(i=>i.id===selected)??items?.[0];
  return <div className="deskGrid">
    <section className="deskPanel contactList">
      <div className="scopeTabs">{["待处理","已回复"].map((title,i)=>
        <button key={title} aria-pressed={!!i===past} onClick={()=>{setPast(!!i);select("");}}>{title}</button>)}</div>
      {error&&<p role="alert" className="formError">{error}</p>}
      {items?.map(entry=><button key={entry.id} className="feedbackEntry" aria-pressed={entry.id===item?.id} onClick={()=>select(entry.id)}>
        <b>{topics[entry.category]} · {entry.author||"游客"}</b>
        <span className="ellipsis">{entry.message}</span><small>{date(entry.created_at)}</small></button>)}
      <small>最多展示 150 条反馈，优先显示较早提交的待处理反馈。</small>
    </section>
    {item?<Reply key={item.id} item={item} done={()=>{select("");done("站内回复已发送");}}/>:
      <section className="deskPanel empty">{!rows?"正在获取反馈…":past?"暂无已处理的反馈":"暂无待处理的反馈"}</section>}
  </div>;
}
