"use client";
import {useEffect,useState} from "react";
import {send,errorMessage} from "./client";
import {useSessionRotation} from "../../web/app/security-form";
import {Frame,type Playable} from "../../web/app/frame";
import {releaseLabel,frameNames,frameURL,cropStyle} from "../../web/app/labels";
import type {ReleaseInfo} from "../../web/app/labels";

type Review=ReleaseInfo & {game_id:string;version_id:string;own:boolean;has_asset:boolean;
  live:ReleaseInfo["snapshot"]|null;live_version:string|null;internal_note:string;visual:string|null;verdict:string};
const date=(s:string)=>new Date(s).toLocaleString("zh-CN",{hour12:false});
const fields={title:"游戏名",author:"公开署名",tag:"主标签",description:"简介",controls:"操作提示",visibility:"可见范围"};
function display(key:string,value:string){return key==="visibility"?(value==="public"?"公开展示":"仅持链接"):value;}

function Examine({r,done}:{r:Review;done:(msg:string)=>void}){
  const [game,setGame]=useState<Playable>();
  const [busy,setBusy]=useState(false);
  const [ready,setReady]=useState(false);
  const [error,setError]=useState("");
  const [note,setNote]=useState("");
  const [reason,setReason]=useState("");
  const [confirm,setConfirm]=useState(false);
  const path="admin/reviews/"+r.id;
  useSessionRotation(()=>{
    if(!game)return;
    setReady(false);setGame(undefined);setConfirm(false);
    setError("登录状态已更新，请重新校验文件并试玩。");
  });
  async function preview(){
    setReady(false);setGame(undefined);setBusy(true);setError("");setConfirm(false);
    try{
      const {manifest}=await send<{manifest:string}>(path+"/preview",{});
      setGame({id:r.game_id,version:r.version_id,title:r.snapshot.title,manifest});
    }catch(err){setError(errorMessage(err));}finally{setBusy(false);}
  }
  async function decide(action:"approve"|"reject"){
    if(busy)return;
    if(action==="reject"&&reason.trim().length<2){setError("请写明作者可以据此修改的退回原因。");return;}
    if(!window.confirm(action==="approve"?"确定发布已试玩的这个版本？":
      r.legacy?"退回补审会停止该作品的公开展示，确定继续？":"将意见发给作者并退回本次提交？"))return;
    setBusy(true);setError("");
    try{
      await send(path+"/decision",{action,reason,note});
      done(action==="approve"?"审核通过，已发布指定版本。":"已退回，作者可在作品页查看意见。");
    }catch(err){setError(errorMessage(err));}finally{setBusy(false);}
  }
  return <section className="deskPanel detail vstack">
    <div className="between"><h2>{r.snapshot.title}</h2><span className="genre">{releaseLabel(r)}</span></div>
    <small>提交于 {date(r.created_at)} · {r.legacy?"存量补审":r.live_version?"更新":"首次发布"} · {r.version_id.slice(0,8)}</small>
    <div className="reviewDiff">
      {(Object.keys(fields) as (keyof typeof fields)[]).map(key=><div key={key}><small>{fields[key]}</small>
        <span>{r.live&&r.live[key]!==r.snapshot[key]&&<del>{display(key,r.live[key])}</del>}
          {display(key,r.snapshot[key])}</span></div>)}
    </div>
    <small>作品集 · {r.snapshot.portfolio?"作者选择关联":"不关联"}
      {r.snapshot.artwork&&" · 封面 "+frameNames[r.snapshot.artwork.frame]+" · 缩放 "+r.snapshot.artwork.zoom+"%"}</small>
    {r.status!=="pending"?<>
      <p>{r.auto_revision!=null?"系统自动审批 · 规则 "+r.auto_revision:"已处理"} · {r.decided_at&&date(r.decided_at)}</p>
      {r.reason&&<p>给作者的意见　{r.reason}</p>}{r.internal_note&&<small>内部备注　{r.internal_note}</small>}
    </>:r.own?<p>自己的作品需由另一位管理员处理。</p>:<>
      <small>自动试玩{r.verdict==="pass"?"已通过":"需复核"} · {r.visual==="clear"?"文字布局无告警":"请复核画面布局"}
        {r.has_asset?" · 含用户上传图片":""}</small>
      <button className="linebtn" disabled={busy} onClick={preview}>{game?"重新校验与试玩":"校验文件并试玩"}</button>
      {game&&<>
        <div className="stage"><Frame showHome={false} game={game} replay={preview} onReady={setReady}/></div>
        <div className="row"><div className="reviewCover"><img alt="送审封面" style={cropStyle(r.snapshot.artwork)}
          src={frameURL(game.manifest,r.snapshot.artwork?.frame??"live")}/></div>
          <small>封面与包内文件已核验。请复核署名、画面、素材和实际玩法。</small></div>
      </>}
      <label className="field">给作者的意见<textarea className="entry" value={reason} maxLength={240} rows={2}
        placeholder="退回时必填，说明具体问题和修改建议" onChange={e=>setReason(e.target.value)}/></label>
      <label className="field">内部备注<input className="entry" value={note} onChange={e=>setNote(e.target.value)} maxLength={240} placeholder="仅管理员可见"/></label>
      <label className="row"><input type="checkbox" checked={confirm} disabled={!ready} onChange={e=>setConfirm(e.target.checked)}/>已试玩并确认公开资料与游戏内容一致</label>
      <div className="row wrap"><button className="linebtn danger" disabled={busy} onClick={()=>decide("reject")}>退回修改</button>
      <button className="primary grow" disabled={!ready||!confirm||busy} onClick={()=>decide("approve")}>通过并发布</button></div>
    </>}
    {error&&<p className="formError" role="alert">{error}</p>}
  </section>;
}

export type ReviewPolicy={automatic:boolean;revision:number};
type PolicyProps={policy:ReviewPolicy;done:(s:string)=>void};

function ApprovalMode({policy,done}:PolicyProps){
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [reason,setReason]=useState("");
  const [applied,setApplied]=useState<ReviewPolicy>();
  const current=applied&&applied.revision>policy.revision?applied:policy;
  const {automatic,revision}=current;
  async function toggle(){
    if(busy)return;
    if(!automatic&&!window.confirm("开启自动审批后，创作者新提交的作品通过校验就会立即发布，无需管理员逐个试玩。已有待审单仍需处理。确认开启？"))return;
    setBusy(true);setError("");
    try{
      const result=await send<ReviewPolicy>("admin/review-policy",{automatic:!automatic,revision,reason:reason.trim()});
      setApplied(result);setReason("");
      done(result.automatic?"自动审批已开启":"已恢复人工审核");
    }catch(e){setError(errorMessage(e));}
    finally{setBusy(false);}
  }
  return <section className="deskPanel approvalMode" aria-label="审批方式">
    <div><b>自动审批</b><span className={automatic?"cyan":"dim"}>{automatic?"已开启":"已关闭"}</span>
      <p>{automatic?"新提交通过校验后按作者选择的范围立即发布。已有待审单仍需处理。":
        "新提交须由其他管理员试玩并批准，才会发布。"}</p>
      {error&&<small className="formError" role="alert">{error}</small>}
    </div>
    <label className="modeReason">调整原因<input className="entry" disabled={busy} value={reason}
      onChange={e=>setReason(e.target.value)} maxLength={160} placeholder="可选，写入操作记录"/></label>
    <button type="button" className="linebtn" disabled={busy} onClick={toggle}>
      {busy?"正在更新…":automatic?"恢复人工审核":"开启自动审批"}</button>
  </section>;
}

export function Reviews({policy,refresh,done}:PolicyProps&{refresh:number}){
  const [items,setItems]=useState<Review[]>();
  const [id,setId]=useState("");
  const [past,setPast]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{
    let alive=true;
    const load=()=>send<Review[]>("admin/reviews",{},"GET").then(data=>{
      if(alive){setItems(data);setError("");}
    }).catch(e=>{if(alive)setError(errorMessage(e));});
    load();
    const timer=window.setInterval(load,10000);
    return ()=>{alive=false;clearInterval(timer);};
  },[refresh]);
  const rows=(items||[]).filter(r=>(r.status!=="pending")===past);
  const selected=rows.find(r=>r.id===id)??rows[0];
  return <><ApprovalMode policy={policy} done={done}/>
  <div className="deskGrid reviewGrid">
    <section className="deskPanel">
      <div className="scopeTabs"><button aria-pressed={!past} onClick={()=>setPast(false)}>待审核</button>
        <button aria-pressed={past} onClick={()=>setPast(true)}>处理历史</button></div>
      <div className="deskRows">{rows.map(r=><button key={r.id} className={selected===r?"chosen":""} onClick={()=>setId(r.id)}>
        <div className="grow"><b className="ellipsis">{r.snapshot.title}</b><small className="ellipsis">
          {r.snapshot.author} · {past?date(r.created_at):"已等 "+Math.max(0,Math.floor((Date.now()-Date.parse(r.created_at))/60000))+" 分钟"}</small></div>
        <span className="genre">{past?releaseLabel(r):r.legacy?"补审":r.live_version?"更新":"新作"}</span></button>)}</div>
      {error&&<p role="alert" className="formError">{error}</p>}
    </section>
    {selected?<Examine r={selected} key={selected.id+selected.status} done={done}/>:
      <section className="deskPanel empty"><h3>{!items?"正在读取…":past?"暂无审核历史":"待审作品已处理完毕"}</h3>
        <small>新作、改版和公开资料变更都会在这里送审。</small></section>}
  </div></>;
}
