"use client";

import {useContext,useEffect,useRef,useState,type FormEvent} from "react";
import {Viewer} from "../account";
import {topics,type Ticket,type Topic} from "../labels";
import {send,errorMessage} from "../client-api";
import {Icon} from "../shared";
import {hasLegacy,removeLegacy} from "../discovery";

const help=[
  ["怎么获得邀请码？","游玩公开游戏无需注册。创作账号目前由平台邀请开放，请联系邀请你体验 Playground 的人获取邀请码。没有邀请人也可在下方选择「登录与邀请」咨询。"],
  ["如何改名或修改密码？","点击头像进入「账号设置」。在「个人资料」中修改昵称和头像，新昵称用作新作品的默认署名。历史署名不会变化。在「账号安全」中输入当前密码即可修改密码或退出其他设备。"],
  ["忘记密码怎么办？","目前不提供邮件找回。若无法登录，请在下方提交游客反馈，保存查询码并回到此页查看答复。反馈不能直接重置密码，请勿提交密码、邀请码或证件。"],
  ["创作次数怎么算？","新建、修改或重新生成会占用一次，失败或取消后退回提交当天的额度。自动修复、单独重传、从旧版创建草稿和发布不额外扣次。每天北京时间零点重置，实际余额以工作室的「额度明细」为准。若有疑问，请提供操作时间和作品名。"],
  ["谁能看到我的作品？","草稿不会出现在发现页。提交审核后，审核人员可以查看送审版本。公开作品可被任何人发现和游玩。仅凭链接游玩的作品不会列在发现页，得到链接的人可以继续转发。开启作品集后，只有发布时明确关联的公开作品会展示在你的作品集。"],
  ["如何停止分享？","在作品页找到已发布版本，选择「停止发布」并确认。原链接失效，作品仍归你所有。仅想让旧的受限链接失效，可在作品中撤销或更换链接。归档只会整理自己的列表，不改变公开范围。"],
  ["遇到不合适的游戏怎么办？","请使用游戏游玩页里的举报入口，让管理员直接定位对应版本。账号、额度、创作和发布问题可以在这里提交。"],
];
function Thread({ticket}:{ticket:Ticket}){
  return <article className="helpThread">
    <div className="between wrap"><b>{topics[ticket.category]}</b>
      <small>{new Date(ticket.created_at).toLocaleString("zh-CN")}</small></div>
    <p>{ticket.message}</p>
    {ticket.reply?<div><strong>平台回复</strong><p>{ticket.reply}</p></div>:<small>等待回复</small>}
  </article>;
}

function Support({signed}:{signed:boolean}){
  const [history,setHistory]=useState<Ticket[]>([]);
  const [refresh,update]=useState(0);
  const [receipt,setReceipt]=useState("");
  const [found,setFound]=useState<Ticket>();
  const [error,setError]=useState("");
  const [lookupError,setLookupError]=useState("");
  const [historyError,setHistoryError]=useState("");
  const [notice,setNotice]=useState("");
  const [busy,setBusy]=useState(false);
  const code=useRef("");
  const receiptField=useRef<HTMLInputElement>(null);
  useEffect(()=>{
    if(!signed)return;
    let active=true;
    send<Ticket[]>("support/mine",{},"GET").then(list=>{
      if(active){setHistory(list);setHistoryError("");}
    }).catch(e=>{if(active)setHistoryError(errorMessage(e));});
    return ()=>{active=false;};
  },[refresh,signed]);
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(busy)return;
    const el=e.currentTarget,body=new FormData(el);
    setBusy(true);setError("");setNotice("");
    try{
      code.current ||= Array.from(crypto.getRandomValues(new Uint8Array(24)),n=>n.toString(16).padStart(2,"0")).join("");
      await send("support/send",{receipt:code.current,category:body.get("category"),message:body.get("message")});
      if(!signed)setReceipt(code.current);
      setNotice(signed?"已提交，可在下方查看回复。":"已提交，请保存下方的游客查询码。");
      el.reset();code.current="";update(n=>n+1);
    }catch(e){setError(errorMessage(e));}
    finally{setBusy(false);}
  }
  async function check(e:FormEvent<HTMLFormElement>){
    e.preventDefault();if(busy)return;
    const input=String(new FormData(e.currentTarget).get("receipt")||"").trim();
    setLookupError("");setFound(undefined);
    if(!/^[a-f0-9]{48}$/.test(input)){setLookupError("请粘贴完整的游客查询码。");return;}
    setBusy(true);
    try{setFound(await send<Ticket>("support/status",{receipt:input}));}
    catch(e){setLookupError(errorMessage(e));}
    finally{setBusy(false);}
  }
  return <section className="helpPanel vstack" id="feedback">
    <h2>联系平台</h2>
    <p>{signed?"平台回复会显示在本页。":"不用登录也能反馈。提交后，请保存查询码以便回来查看回复。"}</p>
    <form className="vstack" method="post" onSubmit={submit} onChange={()=>{code.current="";setNotice("");}}>
      <label>问题类型<select name="category" disabled={busy}>
        {(Object.keys(topics) as Topic[]).filter(k=>signed||k!=="closure").map(k=>
          <option key={k} value={k}>{topics[k]}</option>)}</select></label>
      <label>问题描述<textarea name="message" minLength={4} maxLength={800} rows={5} required disabled={busy}
        placeholder="简单描述发生了什么，以及希望获得什么帮助。"/></label>
      <small>请勿填写密码、邀请码、查询码或其他敏感信息。</small>
      {error&&<p role="alert" className="formError">{error}</p>}
      <button className="primary" disabled={busy}>{busy?"处理中…":"提交反馈"}</button>
    </form>
    {notice&&<span className="cyan" role="status">{notice}</span>}
    {receipt&&<div className="guestReceipt"><label>游客查询码<input ref={receiptField} value={receipt}
      onFocus={e=>e.currentTarget.select()} readOnly/></label>
      <small>持有此码的人可以查看反馈和回复。请妥善保存，离开页面后无法重新获取。</small>
      <button className="linebtn" onClick={async()=>{
        try{await navigator.clipboard.writeText(receipt);setNotice("查询码已复制。");}
        catch{receiptField.current?.select();setNotice("已选中查询码，请手动复制。");}
      }}>复制查询码</button></div>}
    {signed&&<>
      <div className="between"><h3>我的反馈</h3><button className="cyan" onClick={()=>update(n=>n+1)}>刷新</button></div>
      {historyError?<small role="alert">{historyError}</small>:!history.length&&<small>目前没有反馈。</small>}
      {history.map(t=><Thread key={t.id} ticket={t}/>)}
    </>}
    <details open={!signed}><summary>查询游客反馈</summary>
      <form className="vstack" method="post" onSubmit={check}>
        <input name="receipt" type="password" maxLength={64} autoComplete="off" required
          placeholder="粘贴游客查询码" aria-label="粘贴游客查询码"/>
        <button className="linebtn" disabled={busy}>查询回复</button>
      </form>
      {lookupError&&<span role="alert" className="formError">{lookupError}</span>}
      {found&&<Thread ticket={found}/>}
    </details>
  </section>;
}

export function Help(){
  const user=useContext(Viewer);
  const [legacy,setLegacy]=useState(false);
  useEffect(()=>setLegacy(hasLegacy()),[]);
  return <div className="page helpPage">
    <a className="back" href="/"><Icon name="back" size={17}/>返回发现</a>
    <header><h1>帮助与隐私</h1><a className="linebtn" href="#feedback">联系平台</a></header>
    <div className="helpGrid">
      <div className="vstack">
        <section className="helpPanel"><h2>常见问题</h2>
          {help.map(([q,a])=><details key={q}><summary>{q}</summary><p>{a}</p></details>)}</section>
        <section className="helpPanel vstack" id="privacy"><h2>隐私与数据</h2>
          <p>登录邮箱不会展示给玩家。公开作品会显示你填写的作品署名，主动关联作品集时也会显示昵称和头像。</p>
          <p>创意文字会自动保存到账号。提交创作后，创意、修改要求和相关游戏内容会交给生成服务。当前模型连接使用明文 HTTP，请勿提交敏感内容。上传的图片会保存在平台并用于游戏，发布后有权游玩的人可查看游戏资源。</p>
          <p>收藏和最近玩过保存在本浏览器，游客和账号分开记录。在发现页可清除最近记录，点亮的心形按钮可取消收藏。未提交的修改文字仅保留在当前标签页。共用设备上请退出登录并清除浏览器的站点数据。</p>
          {legacy&&<button className="helpLink" onClick={()=>{if(confirm("只清除旧版没有归属的收藏和最近玩过？")&&removeLegacy())setLegacy(false);}}>清除旧版记录</button>}
          <p>平台记录游玩进度与反馈用于统计，并保存创作和审核记录以处理故障与举报。求助内容由管理员查看。若要申请注销，请登录后在「联系平台」中选择「注销申请」。提交申请不会自动删除账号或作品。</p>
        </section>
      </div>
      <Support signed={!!user} key={user?.id??"guest"}/>
    </div>
  </div>;
}
