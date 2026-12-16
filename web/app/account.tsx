"use client";

import {createContext, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode} from "react";
import {bindAccount, send, errorMessage} from "./client-api";
import {Icon} from "./shared";
import type {User} from "./session";

import {Avatar,portraits} from "./avatar";
import {SecurityForm} from "./security-form";
import {hasLegacy,removeLegacy} from "./discovery";
import {signInPath} from "./destination";

export const Viewer=createContext<User|null>(null);

const InviteMode = createContext(false);

export function RegistrationMode({inviteOnly, children}: {inviteOnly: boolean; children: ReactNode}) {
  return <InviteMode.Provider value={inviteOnly}>{children}</InviteMode.Provider>;
}

type Destination = "create" | "login" | "library";
// Before hydration the browser can submit the same intent as a GET.
// The form contains no login fields. Once interactive, keep the current page.
export function accessAction(destination:Destination,open:(dest:Destination)=>void){
  return {
    type:"submit" as const,form:"access-intent",name:"auth",value:destination,
    onClick:(event:React.MouseEvent<HTMLButtonElement>)=>{
      event.preventDefault();
      open(destination);
    },
  };
}

type Props = {
  user: User | null;
  setUser: (user: User | null) => void;
  destination: Destination | null;
  setDestination: (dest: Destination | null) => void;
  protectedPage: boolean;
  returnTo:string;
  clearReturn:()=>void;
};

function notifyTabs() {
  if (!("BroadcastChannel" in window)) {
    try{localStorage.setItem("playground.session.change",String(Date.now()));}catch{}
    return;
  }
  const channel = new BroadcastChannel("playground-account");
  channel.postMessage("changed");
  channel.close();
}

function AccessDialog({destination, done, close}: {
  destination: Destination; done: (user: User) => void; close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const inviteOnly = useContext(InviteMode);
  const [register, setRegister] = useState(false);
  const [busy, setBusy] = useState(false);
  const [visible, setVisible] = useState(false);
  const [error, setError] = useState("");
  const [email, setEmail] = useState("");

  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    el.querySelector("input")?.focus();
    return () => el.close();
  }, []);

  function switchTab(next: boolean) {
    setRegister(next);
    setError("");
    setVisible(false);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const form = new FormData(event.currentTarget);
    const password = String(form.get("password") ?? "");
    const nickname=register?String(form.get("nickname")??"").trim()||undefined:undefined;
    const invite = register && inviteOnly ? String(form.get("invite") ?? "").trim() : undefined;
    if (register && (!password.trim() || [...password].length < 8)) {
      setError("密码至少需要 8 个字符，不能全为空格。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await send<{user:User}>(register ? "auth/register" : "auth/login",
                                               {email:email.trim(), password, invite, nickname});
      done(result.user);
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return <dialog ref={dialog} aria-labelledby="welcome" className="access"
    onCancel={e=>{e.preventDefault(); if (!busy) close();}}
    onClick={e=>{if (!busy && e.target === dialog.current) close();}}>
    <div className="accessBody">
      <header className="between"><h2 id="welcome">欢迎来到 Playground</h2>
        <button className="icon" aria-label="关闭" disabled={busy} onClick={close}><Icon name="close"/></button>
      </header>
      <form method="post" className="vstack" onSubmit={submit}>
        <div className="formTabs">
          <button type="button" className={!register?"on":""} aria-pressed={!register} disabled={busy}
            onClick={()=>switchTab(false)}>登录</button>
          <button type="button" className={register?"on":""} aria-pressed={register} disabled={busy}
            onClick={()=>switchTab(true)}>注册</button>
        </div>
        {destination === "create" && <small>登录后即可进入创作工作室。</small>}
        {destination === "library" && <small>登录后即可查看你的作品。</small>}
        {inviteOnly && register && <label className="field">邀请码
          <input name="invite" type="password" className="entry" autoComplete="off" required
            maxLength={80} placeholder="请输入邀请码" disabled={busy}/>
          <small>游玩无需注册。创作需使用邀请码。</small>
        </label>}
        {register&&<label className="field">昵称（选填）
          <input name="nickname" className="entry" autoComplete="nickname" minLength={2} maxLength={24} placeholder="2 至 24 个字符，可稍后设置" disabled={busy}/>
        </label>}
        <label className="field">邮箱
          <input type="email" name="email" className="entry" value={email} onChange={e=>setEmail(e.target.value)}
            autoComplete="username" placeholder="name@example.com" maxLength={254} disabled={busy} required/>
        </label>
        <div className="field">
          <label htmlFor="password">密码</label>
          <div className="entry row">
            <input id="password" key={String(register)} name="password" type={visible?"text":"password"}
              autoComplete={register?"new-password":"current-password"} disabled={busy} required maxLength={128}
              placeholder={register?"至少 8 个字符":"请输入密码"}/>
            <button type="button" className="reveal" aria-label={visible?"隐藏密码":"显示密码"}
              onClick={()=>setVisible(!visible)}>{visible?"隐藏":"显示"}</button>
          </div>
        </div>
        {error && <p role="alert" className="formError">{error}</p>}
        <button className="primary" disabled={busy} type="submit">{busy?"正在提交…":register?"注册并进入":"登录"}</button>
        <a className="helpLink" href="/help">{register?"如何获得邀请码？":"遇到登录问题？"}</a>
      </form>
    </div>
  </dialog>;
}

function Settings({user,update,close}:{user:User;update:(user:User)=>void;close:()=>void}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [security,setSecurity]=useState(false);
  const [busy,setBusy]=useState(false);
  useEffect(()=>{
    const d=dialog.current!;
    d.showModal();
    return ()=>d.close();
  },[]);
  return <dialog className="access preferences" ref={dialog} aria-label="账号设置"
    onCancel={e=>{e.preventDefault();if(!busy)close();}}
    onClick={e=>{if(!busy&&e.target===dialog.current)close();}}>
    <div className="accessBody vstack">
      <div className="between"><h2>账号设置</h2>
        <button className="icon" aria-label="关闭" disabled={busy} onClick={close}><Icon name="close"/></button></div>
      <div className="formTabs">{["个人资料","账号安全"].map((label,i)=>
        <button key={label} className={security===!!i?"on":""} aria-pressed={security===!!i} disabled={busy}
          onClick={()=>setSecurity(!!i)}>{label}</button>)}</div>
      {security?<SecurityForm submit={async(path,data)=>{
        const result=await send<{user:User}>("auth/"+path,data);
        update(result.user);
      }} busy={busy} setBusy={setBusy}/>:
        <ProfileForm user={user} key={[user.id,user.display_name,user.avatar,user.portfolio_enabled].join(":")}
          save={u=>{update(u);close();}} busy={busy} setBusy={setBusy} close={close}/>}
      <a className="helpLink" href="/help">帮助与隐私</a>
    </div>
  </dialog>;
}

function ProfileForm({user,busy,setBusy,close,save}:{user:User;busy:boolean;setBusy:(b:boolean)=>void;close:()=>void;save:(u:User)=>void}){
  const [name,setName]=useState(user.display_name);
  const [avatar,setAvatar]=useState(user.avatar);
  const [portfolio,setPortfolio]=useState(user.portfolio_enabled);
  const [error,setError]=useState("");
  const [legacy,setLegacy]=useState(hasLegacy);
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(busy)return;
    setBusy(true);setError("");
    try{
      const result=await send<Pick<User,"display_name"|"avatar"|"portfolio_enabled">>
        ("profile",{author:name.trim(),avatar,portfolio_enabled:portfolio},"PUT");
      save({...user,...result});
    }catch(e){setError(errorMessage(e));}
    finally{setBusy(false);}
  }
  return <form method="post" className="vstack" onSubmit={submit}>
    <div className="row previewIdentity"><Avatar name={name||user.display_name} size={56} index={avatar}/>
      <div className="grow"><b>{name.trim()||user.display_name}</b><small>{user.email} · 仅自己可见</small></div>
    </div>
    <div className="portraits" role="group" aria-label="选择头像">
      {portraits.map((label,i)=><button type="button" key={label} aria-label={label} title={label}
        aria-pressed={i===avatar} onClick={()=>setAvatar(i)} disabled={busy}>
        <Avatar index={i} name={name||user.display_name} size={34}/></button>)}
    </div>
    <label className="field">昵称<input className="entry" name="author" minLength={2} maxLength={24} required
      autoComplete="nickname" value={name} onChange={e=>setName(e.target.value)} disabled={busy}/>
      <small>2 至 24 个文字、数字、空格或连接符。新作品默认使用此昵称，已提交和已发布的署名保持不变。</small>
    </label>
    <div className="portfolioChoice">
      <label className="row"><input type="checkbox" checked={portfolio} disabled={busy}
        onChange={e=>setPortfolio(e.target.checked)}/>公开作品集</label>
      <small>展示昵称、头像和发布时勾选关联的公开作品。关闭可隐藏作品集，再开启时恢复关联。</small>
      {user.portfolio_enabled&&<a className="helpLink" href={"/creator/"+user.portfolio_id}>查看作品集</a>}
    </div>
    {legacy&&<div className="legacy"><small>本机有旧版收藏或游玩记录，未关联到任何账号。</small>
      <button type="button" className="helpLink" onClick={()=>{
        if(confirm("清除旧版中没有归属的收藏和最近玩过？这不会删除当前记录。")){
          if(removeLegacy())setLegacy(false);else setError("无法清除旧记录，请检查浏览器权限。");
        }
      }}>清除旧版记录</button></div>}
    {error&&<p className="formError" role="alert">{error}</p>}
    <div className="profileActions"><button type="button" className="linebtn" onClick={close} disabled={busy}>取消</button>
      <button type="submit" className="primary" disabled={busy}>{busy?"正在保存…":"保存修改"}</button></div>
  </form>;
}

export function Account({user, setUser, destination, setDestination, protectedPage,returnTo,clearReturn}: Props) {
  const box = useRef<HTMLDivElement>(null);
  const [settings,setSettings]=useState(false);
  useEffect(()=>{bindAccount(user?.id??"");return ()=>bindAccount("");},[user?.id]);
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    function outside(event: PointerEvent) {
      if (!box.current?.contains(event.target as Node)) setOpen(false);
    }
    function escape(event: KeyboardEvent) {
      if (event.key === "Escape") setOpen(false);
    }
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape);
    };
  }, []);

  useEffect(() => {
    const channel = "BroadcastChannel" in window ? new BroadcastChannel("playground-account") : null;
    const controller = new AbortController();
    let sequence=0;
    async function sync() {
      const latest=++sequence;
      try {
        const r = await fetch("/api/auth/me", {cache:"no-store", signal:controller.signal});
        if (!r.ok) return;
        const active: User | null = (await r.json()).user;
        if(latest!==sequence||controller.signal.aborted)return;
        if (active?.id !== user?.id || active?.role !== user?.role) {
          setOpen(false);setSettings(false);setDestination(null);
          if (protectedPage) {
            setUser(null);
            location.replace(active?location.href:signInPath(location.href));
          } else setUser(active);
        } else if (active && (active.display_name!==user?.display_name||active.avatar!==user.avatar||
                            active.portfolio_enabled!==user.portfolio_enabled))setUser(active);
      } catch { /* A transient network failure does not invalidate the session. */ }
    }
    const restore = (event: PageTransitionEvent) => {if (event.persisted) sync();};
    const fallback=(e:StorageEvent)=>{if(e.key==="playground.session.change")sync();};
    channel?.addEventListener("message", sync);
    window.addEventListener("storage",fallback);
    window.addEventListener("pageshow", restore);
    window.addEventListener("focus", sync);
    return () => {
      controller.abort();
      channel?.close();
      window.removeEventListener("storage",fallback);
      window.removeEventListener("pageshow", restore);
      window.removeEventListener("focus", sync);
    };
  }, [protectedPage, user, setUser, setDestination]);

  function signedIn(account: User) {
    notifyTabs();
    setDestination(null);
    setUser(account);
    if (destination === "create") location.assign(returnTo||"/create");
    if (destination === "library") location.assign("/create?library=1");
  }

  async function signOut() {
    setBusy(true);
    setError("");
    try {
      await send("auth/logout", {});
      notifyTabs();
      setUser(null);
      setOpen(false);
      if (protectedPage) location.replace("/");
    } catch (err) {
      setError(errorMessage(err));
    } finally {setBusy(false);}
  }

  if (!user) return <>
    <button {...accessAction("login",setDestination)} className="linebtn">登录</button>
    {destination && <AccessDialog destination={destination} done={signedIn} close={()=>{setDestination(null);clearReturn();}}/>}
  </>;

  return <div className="account" ref={box}>
    <button aria-label="个人账户" aria-expanded={open} onClick={()=>setOpen(!open)}>
      <Avatar name={user.display_name} index={user.avatar}/>
      <Icon name="down" size={15}/>
    </button>
    {open && <section className="accountMenu" aria-label="账户菜单">
      <strong>{user.display_name}</strong><small>{user.email}</small><hr/>
      <button onClick={()=>{setOpen(false);setError("");setSettings(true);}}><Icon name="edit" size={17}/>账号设置</button>
      <a href="/create"><Icon name="wand" size={17}/>创作工作室</a>
      <a href="/help"><Icon name="info" size={17}/>帮助与隐私</a>
      <button disabled={busy} onClick={signOut}><Icon name="back" size={17}/>{busy?"正在退出…":"退出登录"}</button>
      {error && <p role="alert" className="formError">{error}</p>}
    </section>}
    {settings&&<Settings user={user} close={()=>setSettings(false)} update={next=>{setUser(next);notifyTabs();}}/>}
  </div>;
}
