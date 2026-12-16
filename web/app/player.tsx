"use client";

import {useEffect, useRef, useState, type ReactNode} from "react";
import {send,errorMessage} from "./client-api";
import {Frame} from "./frame";
import {ShareButton} from "./sharing";
import {Feedback,usePlaySession} from "./activity";
import {controlTypes,enterGame,firstMove} from "./discovery";
import type {Game} from "./catalog";
import {Credit, Icon} from "./shared";

export function Player({game, favorite, owner, signedIn, signIn, next}: {
  game: Game; owner:string; favorite: ReactNode; signedIn:boolean; signIn:()=>void; next?:Game
}) {
  const session=usePlaySession(game,owner);
  const report=useRef<HTMLDialogElement>(null);
  const [reported,setReported]=useState(false);
  const [busy,setBusy]=useState(false);
  const [message,setMessage]=useState("");
  const [attempt, setAttempt] = useState(0);
  const [large, setLarge] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const replay = () => {
    if(session.ready)session.signal("replay");
    setAttempt(v => v + 1);
  };
  useEffect(()=>{
    const sync=()=>setLarge(document.fullscreenElement===stage.current);
    const esc=(e:KeyboardEvent)=>{if(e.key==="Escape"&&!document.fullscreenElement)setLarge(false);};
    document.addEventListener("fullscreenchange",sync);
    document.addEventListener("keydown",esc);
    return ()=>{
      document.removeEventListener("fullscreenchange",sync);
      document.removeEventListener("keydown",esc);
    };
  },[]);
  async function fullscreen() {
    const element = stage.current;
    if (!element) return;
    if (large) {
      if(document.fullscreenElement===element)await document.exitFullscreen().catch(()=>{});
      setLarge(false);
      return;
    }
    try {
      await element.requestFullscreen();
      if(session.touch){
        const orientation=screen.orientation as ScreenOrientation & {lock?:(o:string)=>Promise<void>};
        await orientation?.lock?.("landscape").catch(()=>{});
      }
    } catch { setLarge(true); }
    element.querySelector("iframe")?.focus();
  }
  return <>
    <div className="between subhead"><div className="row grow">
      <a href={session.back} className="back" aria-label="返回发现"><Icon name="back"/><span>返回发现</span></a>
      <h2 className="ellipsis">{game.title}</h2></div>
      <div className="row">
        <button className="icon" aria-label="重新开始" title="重新开始" onClick={replay}><Icon name="restart"/></button>
        <button className="playExpand" aria-label="全屏" title="全屏" onClick={fullscreen}><Icon name="expand" size={17}/>{session.touch?"横屏全屏":"全屏"}</button>
      </div>
    </div>
    <div className="playlayout">
      <div className="playPanel">
        <div className="playTip"><span>{session.touch?"触屏":"操作"}</span>
          <p>{firstMove(game,session.touch)}</p></div>
        <div className={"stage"+(large?" large":"")} ref={stage}>
          <Frame key={attempt} game={game} replay={replay} onSignal={session.signal}/>
          {large && <button onClick={fullscreen} className="glass exit" aria-label="退出全屏"><Icon name="close"/></button>}
          {large && session.touch && <small className="rotateHint">旋转手机可放大画面</small>}
        </div>
        {session.finished && next && <a href={"/play/"+next.id} className="afterPlay"
            onClick={()=>{session.signal("next");enterGame(next,"next",session.back);}}>
          <img src={next.cover} alt="" width={82} height={46}/>
          <span className="grow"><small>试试下一款</small><b className="ellipsis">{next.title}</b></span><Icon name="right"/>
        </a>}
        {!session.touch && controlTypes(game).includes("键盘") && <small className="keyHint">点一下游戏画面即可使用键盘操作。</small>}
        <Feedback session={session}/>
      </div>
      <aside className="sideinfo vstack">
        <Credit game={game} full/><p>{game.description}</p><hr/>
        <h3>怎么玩</h3><p>{game.controls}</p>
        <div className="row">{!game.access&&favorite}<ShareButton id={game.id} name={game.title} restricted={!!game.access}/></div>
        <button className="back" disabled={reported} onClick={()=>signedIn?report.current?.showModal():signIn()}>
          <Icon name="info" size={15}/>{reported?"举报已提交":"举报此版本"}</button>
        <dialog className="access" ref={report} aria-label="举报此版本">
          <form className="accessBody vstack" onSubmit={async e=>{
            e.preventDefault();
            if(busy)return;
            setBusy(true);
            const reason=new FormData(e.currentTarget).get("reason");
            try{
              await send("reports",{game_id:game.id,version:game.version,access:game.access,reason});
              setReported(true);
              report.current?.close();
            }catch(err){setMessage(errorMessage(err));}
            finally{setBusy(false);}
          }}>
            <div className="between"><h2>举报此版本</h2><button className="icon" type="button" aria-label="关闭" onClick={()=>report.current?.close()}><Icon name="close"/></button></div>
            <label className="field">问题说明<textarea className="entry" rows={4} name="reason" required minLength={2} maxLength={240} placeholder="请说明异常或不合适的内容，勿填写个人信息。"/></label>
            {message&&<small className="formError">{message}</small>}
            <button disabled={busy} className="primary">提交举报</button>
          </form>
        </dialog>
      </aside>
    </div>
  </>;
}
