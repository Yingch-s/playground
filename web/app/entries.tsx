export type AccountBalance={id:string;allocation:number|null;adjustment:number;held:number;spent:number;
  paused:boolean;remaining:number|null;display_name:string;revision:number;role:"creator"|"maintainer";daily_limit:number|null};
export type State="held"|"spent"|"released"|"exempt";
export const creditLabel:Record<State,string>={held:"使用中 1 次",spent:"已用 1 次",released:"已退回 1 次",exempt:"不扣次"};
export type Statement={account:AccountBalance;tasks:{job_id:string;reserved_at:string;settled_at:string|null;
  day:string;title:string|null;state:State;is_edit:boolean;retry_of:string|null;billing_mode:string}[];
  changes:{created_at:string;delta:number;before:number|null;after:number|null;paused:boolean;allocation:number|null}[]};
export const bj=(ts:string)=>new Date(ts).toLocaleString("zh-CN",{month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit",timeZone:"Asia/Shanghai"});

export function Entries({statement,admin=false}:{statement:Statement;admin?:boolean}){
  const a=statement.account;
  return <div className="creditEntries">
    <div className="creditTally">{[["每日分配",a.allocation??"未设"],["今日调整",a.adjustment>0?"+"+a.adjustment:a.adjustment],
      ["已用",a.spent],["使用中",a.held],["可用",a.remaining??"未设限"]].map(([k,v])=><div key={k}><small>{k}</small><strong>{v}</strong></div>)}</div>
    <small>每天北京时间 00:00 重置。次数按提交当天计算，失败或取消后退回当天额度。自动修复、试玩和发布不额外计次。</small>
    <h3>近期创作</h3>
    {statement.tasks.length===0&&<small>还没有创作记录</small>}
    {statement.tasks.map(t=>{
      const label=t.title||(t.billing_mode==="upload"?"文件重传":t.billing_mode==="support"?"管理员排障":t.retry_of?"重新尝试":t.is_edit?"修改游戏":"新建游戏");
      return <div className="creditRow" key={t.job_id}><div className="grow">
        {admin?<b>{label}</b>:<a href={"/create?job="+t.job_id}>{label}</a>}
        <small>{bj(t.reserved_at)}{admin&&" · "+t.job_id.slice(0,8)}</small>
      </div><div><b>{creditLabel[t.state]}</b>{t.settled_at&&<small>{bj(t.settled_at)}</small>}</div></div>;
    })}
    {statement.changes.length>0&&<h3>额度调整</h3>}
    {statement.changes.map((t,i)=><div key={i} className="creditRow"><div>
      {t.paused?"暂停生成":t.delta?"当日调整 "+(t.delta>0?"+":"")+t.delta:"每日分配 "+(t.allocation??"未设限")}
      <small>{bj(t.created_at)}</small></div><span>{t.before??"未设限"} → {t.after??"未设限"}</span></div>)}
  </div>;
}
