"use client";

import {createContext, useContext, useEffect, useRef, useState, type FormEvent, type ReactNode} from "react";
import {send, errorMessage} from "./client-api";
import {Icon} from "./shared";
import type {User} from "./session";

const InviteMode = createContext(false);

export function RegistrationMode({inviteOnly, children}: {inviteOnly: boolean; children: ReactNode}) {
  return <InviteMode.Provider value={inviteOnly}>{children}</InviteMode.Provider>;
}

type Destination = "create" | "admin" | "login" | "library";
type Props = {
  user: User | null;
  setUser: (user: User | null) => void;
  destination: Destination | null;
  setDestination: (dest: Destination | null) => void;
  protectedPage: boolean;
};

function notifyTabs() {
  if (!("BroadcastChannel" in window)) return;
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
    const invite = register && inviteOnly ? String(form.get("invite") ?? "").trim() : undefined;
    if (register && (!password.trim() || [...password].length < 8)) {
      setError("密码至少需要 8 个字符，不能全为空格。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await send<{user:User}>(register ? "auth/register" : "auth/login",
                                               {email:email.trim(), password, invite});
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
        {destination === "admin" && <small>请使用平台维护者账号登录。</small>}
        {inviteOnly && register && <label className="field">演示邀请码
          <input name="invite" type="password" className="entry" autoComplete="off" required
            maxLength={80} placeholder="请输入演示者提供的邀请码" disabled={busy}/>
          <small>游客可直接游玩。请使用专用测试邮箱和密码。</small>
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
      </form>
    </div>
  </dialog>;
}

export function Account({user, setUser, destination, setDestination, protectedPage}: Props) {
  const box = useRef<HTMLDivElement>(null);
  const profile = useRef<HTMLDialogElement>(null);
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
    async function sync() {
      try {
        const r = await fetch("/api/auth/me", {cache:"no-store", signal:controller.signal});
        if (!r.ok) return;
        const active: User | null = (await r.json()).user;
        if (active?.id !== user?.id || active?.role !== user?.role) {
          if (protectedPage) location.replace(location.pathname);
          else { setOpen(false); setDestination(null); setUser(active); }
        }
      } catch { /* A transient network failure does not invalidate the session. */ }
    }
    const restore = (event: PageTransitionEvent) => {if (event.persisted) sync();};
    channel?.addEventListener("message", sync);
    window.addEventListener("pageshow", restore);
    window.addEventListener("focus", sync);
    return () => {
      controller.abort();
      channel?.close();
      window.removeEventListener("pageshow", restore);
      window.removeEventListener("focus", sync);
    };
  }, [protectedPage, user, setUser, setDestination]);

  function signedIn(account: User) {
    notifyTabs();
    setDestination(null);
    setUser(account);
    if (destination === "create" || destination === "admin") location.assign("/" + destination);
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
    <button onClick={()=>setDestination("login")} className="linebtn">登录</button>
    {destination && <AccessDialog destination={destination} done={signedIn} close={()=>setDestination(null)}/>}
  </>;

  return <div className="account" ref={box}>
    <button aria-label="个人账户" aria-expanded={open} onClick={()=>setOpen(!open)}>
      <span className="avatar accountBadge">{user.display_name[0].toUpperCase()}</span>
      <Icon name="down" size={15}/>
    </button>
    {open && <section className="accountMenu" aria-label="账户菜单">
      <strong>{user.display_name}</strong><small>{user.email}</small><hr/>
      <button onClick={()=>{setOpen(false);setError("");profile.current?.showModal();}}><Icon name="edit" size={17}/>公开署名</button>
      <a href="/create"><Icon name="wand" size={17}/>创作工作室</a>
      {user.role === "maintainer" && <a href="/admin"><Icon name="grid" size={17}/>平台维护</a>}
      <button disabled={busy} onClick={signOut}><Icon name="back" size={17}/>{busy?"正在退出…":"退出登录"}</button>
      {error && <p role="alert" className="formError">{error}</p>}
    </section>}
    <dialog ref={profile} className="access" aria-label="公开署名">
      <form className="accessBody vstack" onSubmit={async e=>{
        e.preventDefault();
        if (busy) return;
        const author=new FormData(e.currentTarget).get("author");
        setBusy(true);setError("");
        try {
          const result=await send<{display_name:string}>("profile",{author},"PUT");
          setUser({...user,display_name:result.display_name});
          notifyTabs();profile.current?.close();
        }catch(err){setError(errorMessage(err));}finally{setBusy(false);}
      }}>
        <div className="between"><h2>公开署名</h2><button type="button" className="icon" aria-label="关闭" onClick={()=>profile.current?.close()}><Icon name="close"/></button></div>
        <label className="field">默认署名<input className="entry" name="author" minLength={2} maxLength={24} defaultValue={user.display_name} required/></label>
        <small>使用 2 至 24 个文字、数字、空格或连接符。你也可以为每款作品单独署名。已送审和已发布作品不受影响。</small>
        {error&&<p role="alert" className="formError">{error}</p>}
        <button className="primary" disabled={busy}>保存署名</button>
      </form>
    </dialog>
  </div>;
}
