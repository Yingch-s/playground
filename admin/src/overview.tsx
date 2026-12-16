import {useState} from "react";
import {duration} from "../../web/app/labels";
import {SymbolIcon,type Page} from "./navigation";
import type {Data} from "./desk";

type Point={bucket:string;total:number;succeeded:number;failed:number};
const number=(n:number)=>n.toLocaleString("zh-CN");
const statuses:Record<string,string>={succeeded:"已完成",running:"生成中",failed:"失败",pending:"排队中",cancelled:"已取消"};
export type Series={today:Point[];week:Point[]};
function Trend({series}:{series:Series}){
  const [today,showToday]=useState(series.week.at(-1)!.total>0);
  const points=today?series.today:series.week;
  const peak=Math.max(4,...points.map(p=>p.total));
  const unit=Math.ceil(peak/4);
  const total=points.reduce((s,p)=>s+p.total,0);
  return <section className="deskPanel trend">
    <div className="between wrap"><h2>生成趋势</h2><div className="range" aria-label="统计周期">
      <button aria-pressed={today} onClick={()=>showToday(true)}>今日</button>
      <button aria-pressed={!today} onClick={()=>showToday(false)}>近 7 天</button>
    </div></div>
    <div className="legend"><span>已完成</span><span>失败</span><span>其他状态</span><small>共 {number(total)} 次</small></div>
    <div className="chart">
      {[4,3,2,1,0].map(i=><div className="tick" key={i}><small>{number(i*unit)}</small></div>)}
      <div className="bars">{points.map((p,i)=>{
        const other=p.total-p.succeeded-p.failed;
        const label=today?p.bucket.slice(6)+"–"+String((i+1)*2).padStart(2,"0")+":00":p.bucket.slice(0,5);
        const info=label+" 共 "+p.total+" 次，已完成 "+p.succeeded+"，失败 "+p.failed+"，其他 "+other;
        return <div key={p.bucket} aria-label={info} title={info} className="barColumn" tabIndex={0}>
          <svg width="100%" height="100%" viewBox={"0 0 40 "+unit*4} preserveAspectRatio="none" aria-hidden="true">
            <rect y={unit*4-p.succeeded} width="40" height={p.succeeded} fill="currentColor"/>
            <rect y={unit*4-p.succeeded-p.failed} width="40" height={p.failed} fill="#ff9984"/>
            <rect y={unit*4-p.total} width="40" height={other} fill="#607497"/>
          </svg>
          <small>{today?(i%2===0?p.bucket.slice(6,8)+"时":""):i===points.length-1?"今天":label.replace("-","/")}</small>
          <span className="tip">{label} · {p.total} 次<br/>已完成 {p.succeeded}　失败 {p.failed}</span>
        </div>;
      })}</div>
    </div>
  </section>;
}

export function Overview({data}:{data:Data}){
  const s=data.stats;
  const decided=s.success+s.failed;
  const cards:[Page,string,string,string][]=[
    ["accounts","创作者",number(s.creators),"管理员 "+s.maintainers+" 人"],
    ["games","公开游戏",number(s.published),"共 "+number(s.versions)+" 个版本"],
    ["jobs","生成任务",number(s.total),"今日提交 "+data.trend.week.at(-1)!.total+" 次"],
    ["jobs","生成成功率",decided?(s.success*100/decided).toFixed(1)+"%":"—","成功 "+s.success+" 次 · 失败 "+s.failed+" 次"],
  ];
  const queues:[Page,string,string,number][]=[
    ["reviews","等待审核",data.review_policy.automatic?"自动审批已开启":"人工审核中",s.awaiting],
    ["reports","未处理举报","核实游戏内容",s.open],
    ["support","用户反馈","处理账号与创作问题",s.unanswered],
    ["jobs","排队与运行中","查看任务进度",s.active],
    ["games","已隔离版本","查看文件状态",s.isolated]
  ];
  return <div className="overview">
    <div className="kpis">{cards.map(([key,label,value,sub],i)=>
      <a className="deskPanel kpi" key={label} href={"/"+key}>
        <div className="between"><span>{label}</span><i><SymbolIcon name={i===3?"check":key}/></i></div>
        <strong>{value}</strong><small>{sub}</small>
      </a>)}</div>
    <div className="overviewPair">
      <Trend series={data.trend}/>
      <section className="deskPanel queues"><h2>处理队列</h2>
        {queues.map(([key,label,sub,n])=><a key={key} href={"/"+key+(key==="games"?"?filter=已隔离":key==="reports"?"?filter=待处理":key==="jobs"?"?filter=进行中":"")}>
          <SymbolIcon name={key}/><div className="grow"><b>{label}</b><small>{sub}</small></div>
          <strong className={n>0?"cyan":"dim"}>{n}</strong><SymbolIcon name="right" size={16}/>
        </a>)}
      </section>
    </div>
    <section className="deskPanel latest">
      <div className="between"><h2>最近任务</h2><a href="/jobs" className="back">全部任务<SymbolIcon name="right" size={15}/></a></div>
      {data.jobs.length===0?<div className="empty">还没有生成任务</div>:<div className="table">
        <div className="tableHead"><span>任务</span><span>状态</span><span>耗时</span><span>Tokens</span><span>提交时间</span></div>
        {data.jobs.slice(0,5).map(j=><a key={j.id} href={"/jobs?item="+j.id}>
          <span className="ellipsis">{j.title||"任务 "+j.id.slice(0,8)}</span><span className={"state "+j.status}>{statuses[j.status]}</span>
          <span>{j.duration==null?"—":duration(j.duration)}</span><span>{j.tokens==null?"—":number(j.tokens)}</span>
          <span>{new Date(j.created_at).toLocaleString("zh-CN",{hour12:false,timeZone:"Asia/Shanghai",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"})}</span>
        </a>)}
      </div>}
    </section>
  </div>;
}
