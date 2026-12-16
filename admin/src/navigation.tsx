import {useEffect,useRef,useState,type ReactNode} from "react";
import {SecurityForm} from "../../web/app/security-form";
import {send,errorMessage,lockScreen} from "./client";

const paths={
 support:"M3 4h18v13H9l-6 4V4Zm5 5h8M8 13h5",
 overview:"M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
 jobs:"M3 12h4l3-9 4 18 3-9h4",
 reviews:"M8 5H5v16h14V5h-3M9 3h6v4H9zM8 14l3 3 5-6",
 games:"M8 6h8q4 0 5 5l1 6q-1 6-6-1H8q-5 7-6 1l1-6q1-5 5-5M6 11h4m-2-2v4m7-1h.1M18 10h.1",
 reports:"M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18M12 7v6m0 3v.4",
 accounts:"M9.5 3a4 4 0 1 1 0 8 4 4 0 0 1 0-8M2 21v-1q0-5 7.5-5t7.5 5v1M16 4q5 3 0 6m2 5q4 1 4 6",
 budget:"M21 9V6H5Q2 6 4 3h14M3 5v13q0 2 2 2h16v-5m0-5h-5a2.5 2.5 0 0 0 0 5h5Z",
 changes:"M5 7h15l-4-4M19 17H4l4 4",
 logs:"M6 3h12a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1M9 8h6m-6 4h6m-6 4h3",
 logout:"M10 4H4v16h6m-1-8h12m-4-4 4 4-4 4",
 refresh:"M20 5v5h-5M4 19v-5h5m11-4A8.3 8.3 0 0 0 5 7m-1 7a8.3 8.3 0 0 0 15 3",
 eye:"M2 12Q12-3 22 12 12 27 2 12M15 12a3 3 0 1 0-6 0 3 3 0 1 0 6 0",
 hidden:"M3 3l18 18M5 6Q3 8 2 12q6 9 14 6M9 5q7-2 13 7l-3 4",
 arrow:"M4 12h16M14 6l6 6-6 6",right:"M9 6l6 6-6 6",menu:"M3 5h18M3 12h18M3 19h18",
 close:"M5 5l14 14M5 19 19 5",check:"M4 13l5 5 11-12",clock:"M3 12a9 9 0 1 1 18 0 9 9 0 1 1-18 0M12 7v5l3 2",
};
export function SymbolIcon({name,size=19}:{name:keyof typeof paths;size?:number}){
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]}/></svg>;
}
export const pages={
  overview:"运营概览",jobs:"生成任务",reviews:"发布审核",games:"游戏与文件",reports:"内容举报",support:"用户反馈",
  accounts:"账号与权限",budget:"全站预算",changes:"额度明细",logs:"操作记录",
};
export type Page=keyof typeof pages;
export function Brand(){
  return <div className="brand"><img src="/assets/logo.svg" width="33" height="28" alt=""/>Playground</div>;
}
const sections:[string,Page[]][]=[
  ["工作台",["overview","jobs"]],["内容管理",["reviews","games","reports","support"]],
  ["平台管理",["accounts","budget","changes","logs"]]
];

type Props={page:Page;operator:{id:string;name:string};stats:Record<string,number>;updated:number;
  refresh:()=>void;children:ReactNode;online:boolean};

export function Shell({page,operator,stats,updated,refresh,children,online}:Props){
  const [open,setOpen]=useState(false);
  const [leaving,setLeaving]=useState(false);
  const [notice,setNotice]=useState("");
  const [secure,setSecure]=useState(false);
  const [busy,setBusy]=useState(false);
  const security=useRef<HTMLDialogElement>(null);
  useEffect(()=>{if(secure)security.current?.showModal();},[secure]);
  const drawer=useRef<HTMLDialogElement>(null);
  const counts:Partial<Record<Page,number>>={reviews:stats.awaiting,reports:stats.open,support:stats.unanswered,jobs:stats.active};
  const section=sections.find(([,items])=>items.includes(page))![0];
  useEffect(()=>{
    document.title=pages[page]+" · Playground 管理后台";
    function onStorage(event:StorageEvent){if(event.key==="pg-admin.exit")lockScreen();}
    function onHide(){document.getElementById("root")!.hidden=true;}
    function onRestore(event:PageTransitionEvent){if(event.persisted)location.reload();}
    window.addEventListener("storage",onStorage);
    window.addEventListener("pageshow",onRestore);
    window.addEventListener("pagehide",onHide);
    return ()=>{
      window.removeEventListener("storage",onStorage);
      window.removeEventListener("pageshow",onRestore);
      window.removeEventListener("pagehide",onHide);
    };
  },[page]);
  useEffect(()=>{
    if(open)drawer.current?.showModal();
    else drawer.current?.close();
  },[open]);
  async function signOut(){
    setLeaving(true);setNotice("");
    try{
      await send("admin/auth/logout",{});
      try{localStorage.setItem("pg-admin.exit",String(Date.now()));}catch{}
      location.replace("/login");
    }catch(e){setNotice(errorMessage(e));setLeaving(false);setOpen(false);}
  }
  const links=<>
    <div className="brandBox"><a href="/overview" aria-label="Playground 管理后台"><Brand/></a>
      <button className="drawerClose icon" aria-label="关闭导航" onClick={()=>setOpen(false)}><SymbolIcon name="close"/></button>
    </div>
    <nav aria-label="管理导航">{sections.map(([group,items])=><section key={group}>
      <h2>{group}</h2>
      {items.map(key=><a key={key} href={"/"+key} aria-current={page===key?"page":undefined}>
        <SymbolIcon name={key}/><span>{pages[key]}</span>{!!counts[key]&&<small>{counts[key]}</small>}
      </a>)}
    </section>)}</nav>
    <div className="operator">
      <div className="avatar">{operator.name.slice(0,1)}</div>
      <button type="button" className="grow secureLink" aria-label="账号安全" onClick={()=>{setOpen(false);setSecure(true);}}>
        <b className="ellipsis">{operator.name}</b><small>账号安全 · {operator.id.slice(0,6)}</small></button>
      <button type="button" disabled={leaving} className="icon" title="退出登录" aria-label="退出登录" onClick={signOut}>
        <SymbolIcon name="logout"/></button>
    </div>
  </>;
  return <div className="consoleShell">
    <aside className="sidebar">{links}</aside>
    <dialog className="drawer" ref={drawer} aria-label="导航" onClose={()=>setOpen(false)}
      onClick={e=>{if(e.target===drawer.current)setOpen(false);}}><div className="sidebar">{links}</div></dialog>
    {secure&&<dialog ref={security} className="securityDialog" aria-label="账号安全"
      onCancel={e=>{e.preventDefault();if(!busy)setSecure(false);}}>
      <div className="between"><h2>账号安全</h2><button className="icon" aria-label="关闭" disabled={busy}
        onClick={()=>setSecure(false)}><SymbolIcon name="close"/></button></div>
      <SecurityForm busy={busy} setBusy={setBusy} submit={(path,body)=>send("admin/auth/"+path,body)}/>
    </dialog>}
    <main>
      <header className="topBar">
        <button className="mobileToggle icon" aria-label="打开导航" onClick={()=>setOpen(true)}><SymbolIcon name="menu"/></button>
        <div className="crumb"><b>管理后台</b><SymbolIcon size={14} name="right"/>{section}</div>
        <div className="topActions"><small className={online?"online":"offline"}>
          {online?"更新于 "+new Date(updated).toLocaleTimeString("zh-CN",{hour12:false}):"同步暂停"}</small>
          <button className="icon" onClick={refresh} title="刷新" aria-label="刷新后台"><SymbolIcon name="refresh"/></button>
        </div>
      </header>
      <div className="workspace">
        <div className="pageTitle"><h1>{pages[page]}</h1>
          {page==="overview"&&<span>{new Intl.DateTimeFormat("zh-CN",{timeZone:"Asia/Shanghai",year:"numeric",month:"long",day:"numeric",weekday:"short"}).format(updated)}</span>}
        </div>
        {notice&&<p className="formError" role="alert">{notice}</p>}{children}
      </div>
    </main>
  </div>;
}
