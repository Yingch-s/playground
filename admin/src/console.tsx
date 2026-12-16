import {useEffect,useState,type FormEvent} from "react";
import {createRoot} from "react-dom/client";
import {Desk} from "./desk";
import {Brand,SymbolIcon,pages,type Page} from "./navigation";
import {errorMessage,send} from "./client";
import "./console.css";
import "./desk.css";
import "./forms.css";

function Login(){
  const [show,setShow]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  useEffect(()=>{document.title="管理员登录 · Playground";},[]);
  async function submit(e:FormEvent<HTMLFormElement>){
    e.preventDefault();
    if(busy)return;
    setBusy(true);setError("");
    const data=new FormData(e.currentTarget);
    try{
      await send("admin/auth/login",{email:data.get("email"),password:data.get("password")});
      const next=new URLSearchParams(location.search).get("next")||"";
      location.replace("/"+(Object.hasOwn(pages,next)?next:"overview"));
    }catch(e){
      setError(errorMessage(e));setBusy(false);
    }
  }
  return <main className="loginPage">
    <section className="loginCard">
      <div className="loginArt">
        <Brand/>
        <svg viewBox="0 0 380 298" className="loginMark" aria-hidden="true">
          <defs>
            <pattern id="grid" width="50" height="28" patternUnits="userSpaceOnUse">
              <path d="M0 14 25 0 50 14 25 28Z" fill="none" stroke="#56b4f7" strokeOpacity=".21"/>
            </pattern>
            <linearGradient id="tile" x2=".85" y2="1">
              <stop stopColor="#14788a"/><stop offset="1" stopColor="#112c57"/>
            </linearGradient>
            <linearGradient id="guard" x2=".55" y2="1">
              <stop stopColor="#9bffeb"/><stop offset="1" stopColor="#14bfda"/>
            </linearGradient>
            <radialGradient id="fade"><stop offset="0" stopColor="white"/><stop offset="1"/></radialGradient>
            <mask id="gridmask"><rect width="380" height="298" fill="url(#fade)"/></mask>
          </defs>
          <rect width="380" height="298" fill="url(#grid)" mask="url(#gridmask)"/>
          {[198,174,150].map((y,i)=><g key={i} transform={"translate(190 "+y+")"}>
            <path d="M-101 0 0 53 101 0V10L0 63-101 10Z" stroke="#337da3" fill="#0d2752"/>
            <path d="M-101 0 0-53 101 0 0 53Z" fill={i===2?"url(#tile)":"#154068"} stroke={i===2?"#5ff0de":"#30779e"}/>
            <path d="M9 52 32 40M39 36 44 33" stroke="#7bffee" strokeWidth="2" strokeLinecap="round"/>
          </g>)}
          <ellipse cx="190" cy="154" rx="34" ry="9" fill="#072844" opacity=".7"/>
          <path d="M190 44Q204 55 230 59V88Q230 124 190 143Q150 124 150 88V59Q176 55 190 44Z" fill="url(#guard)" stroke="#c1fff5" strokeWidth="2"/>
          <path d="m172 91 12 12 24-27" fill="none" stroke="#094258" strokeWidth="8" strokeLinecap="round" strokeLinejoin="round"/>
          <path d="M91 158v-39m198 39V95M244 108v-26M126 177v21" stroke="#5894c9" strokeDasharray="3 4"/>
          {[[91,117],[289,92],[244,78],[126,201]].map(([x,y])=><circle key={x} cx={x} cy={y} r="3" fill="#6bffea"/>)}
        </svg>
        <div className="loginCaption"><b>平台管理中心</b><p>审核游戏发布，跟踪生成任务，管理账号权限。</p></div>
      </div>
      <form className="loginForm" method="post" onSubmit={submit}>
        <div className="compactBrand"><Brand/></div>
        <h1>管理员登录</h1><p>请使用已授权的管理员账号。</p>
        <label className="field">管理员邮箱<input name="email" className="entry" type="email" required autoComplete="username" autoCapitalize="none" spellCheck={false} placeholder="输入邮箱地址" maxLength={320}/></label>
        <label className="field">密码
          <span className="password">
            <input className="entry" required type={show?"text":"password"} name="password" maxLength={128} autoComplete="current-password" placeholder="输入密码"/>
            <button type="button" className="icon" aria-label={show?"隐藏密码":"显示密码"} onClick={()=>setShow(!show)}><SymbolIcon name={show?"hidden":"eye"}/></button>
          </span>
        </label>
        {error&&<p role="alert" className="formError">{error}</p>}
        <button className="primary" type="submit" disabled={busy}>{busy?"正在登录…":"登录管理后台"}<SymbolIcon name="arrow"/></button>
      </form>
    </section>
  </main>;
}

const page=location.pathname.slice(1) as Page;
createRoot(document.getElementById("root")!).render(
  Object.hasOwn(pages,page)?<Desk page={page}/>:<Login/>
);
