"use client";
import {useEffect,useState} from "react";
import {reactions} from "./labels";
import {send,errorMessage} from "./client-api";

type Reaction=keyof typeof reactions;
type Metrics=Record<Reaction,number>&{
  version:string;version_number:number;created_at:string;released_at:string|null;live:boolean;
  opened:number;loaded:number;ready:number;failed:number;started:number|null;
  completed:number;replayed:number;continued:number;
  touch:number;desktop:number;discover:number;recent:number;direct:number;recommended:number;link:number;
};
const suggestions={
  hard:"保留目标和操作方式，降低首局难度，给第一次尝试留出更宽的容错空间。",
  unclear:"保留玩法和计分，开场在目标旁提示第一步操作，让新玩家一眼能看懂。",
  stuck:"检查输入、结束和重玩流程，修复可能卡住的状态，保持现有规则和画面。",
};
export function editSuggestion(value:string|null){
  return value&&Object.hasOwn(suggestions,value)?suggestions[value as keyof typeof suggestions]:"";
}
function rate(n:number|null,denominator:number){
  if(n===null)return "未采集";
  return denominator<10?String(n):n+" · "+Math.round(100*n/denominator)+"%";
}

function Comparison({game,jobs,endpoint}:{endpoint:string;game:string;jobs?:Record<string,string>}){
  const [rows,setRows]=useState<Metrics[]>();
  const [error,setError]=useState("");
  const [attempt,reload]=useState(0);
  useEffect(()=>{
    let live=true;
    setError("");
    send<Metrics[]>(endpoint,{game_id:game}).then(rows=>{if(live)setRows(rows);})
      .catch(e=>{if(live)setError(errorMessage(e));});
    return ()=>{live=false;};
  },[game,attempt,endpoint]);
  return <div className="comparison">
    <div className="between">
      <small>同一标签页按版本去重。每项分母少于 10 时仅显示次数。</small>
      <button className="back" onClick={()=>reload(i=>i+1)}>刷新</button>
    </div>
    {error?<p role="alert" className="formError">{error}</p>:!rows?<small>读取游玩数据…</small>:
      rows.length===0?<small>作品首次发布后可查看数据。</small>:<>
      <div className="audienceScroll" tabIndex={0} aria-label="游玩数据对比表">
        <table>
          <thead><tr><th>版本</th><th>打开</th><th>加载</th><th>就绪</th><th>开玩</th><th>结束</th>
            <th>重玩</th><th>下一款</th><th>异常</th></tr></thead>
          <tbody>{rows.map(r=><tr key={r.version}>
            <th>{r.live&&<span className="cyan">线上 · </span>}{jobs?"第 "+r.version_number+" 版":r.version.slice(0,8)}</th>
            <td>{r.opened}</td><td>{rate(r.loaded,r.opened)}</td><td>{rate(r.ready,r.opened)}</td>
            <td>{rate(r.started,r.ready)}</td><td>{rate(r.completed,r.ready)}</td>
            <td>{rate(r.replayed,r.ready)}</td><td>{rate(r.continued,r.completed)}</td><td>{r.failed}</td>
          </tr>)}</tbody>
        </table>
      </div>
      <small>加载和就绪按打开次数计算，开玩、结束和重玩按就绪次数计算，下一款按结束次数计算。旧版本可能未采集开玩信号。</small>
      {rows.map(r=><section className="audienceRow" key={r.version}>
        <div className="row wrap"><b>{jobs?"第 "+r.version_number+" 版":r.version.slice(0,8)}</b>
          <small>{new Date(r.released_at||r.created_at).toLocaleDateString("zh-CN")}</small>
          <small>触屏 {r.touch} · 桌面 {r.desktop}</small></div>
        <small>发现 {r.discover} · 最近 {r.recent} · 推荐 {r.recommended} · 直达 {r.direct} · 受限链接 {r.link}</small>
        <div className="row wrap">{(Object.keys(reactions) as Reaction[]).map(k=>{
          const text=reactions[k]+" "+r[k];
          const job=jobs?.[r.version];
          return k!=="fun"&&r[k]>0&&job?
            <a key={k} href={"/create?job="+job+"&suggest="+k+"#change"}>{text} · 起草修改</a>:<span key={k}>{text}</span>;
        })}</div>
      </section>)}
      {jobs&&<small>选择反馈可在对应版本中起草修改建议，确认提交后才会占用次数。</small>}
    </>}
  </div>;
}
export function Audience({game,jobs,count,endpoint="audience"}:{endpoint?:string;game:string;jobs?:Record<string,string>;count?:number}){
  const [open,setOpen]=useState(false);
  return <details className="audience" onToggle={e=>setOpen(e.currentTarget.open)}>
    <summary>游玩数据与反馈{count!==undefined?" · "+count+" 条":""}</summary>
    {open&&<Comparison endpoint={endpoint} key={game} game={game} jobs={jobs}/>}
  </details>;
}
