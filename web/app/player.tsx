"use client";

import {useEffect, useRef, useState, type ReactNode} from "react";
import type {Game} from "./catalog";
import {Credit, Icon} from "./shared";

type State = "loading" | "ready" | "failed";

export type Playable = Pick<Game, "id" | "title" | "manifest" | "version">;
export function Frame({game, replay, onReady}: {game: Playable; replay: () => void; onReady?: (ready:boolean)=>void}) {
  const ref = useRef<HTMLIFrameElement>(null);
  const [entry, setEntry] = useState("");
  const [state, setState] = useState<State>("loading");
  const [reason, setReason] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    function fail(message: string) {
      if (!active) return;
      active = false;
      clearTimeout(timer);
      controller.abort();
      setReason(message);
      setState("failed");
      onReady?.(false);
    }
    const timer = window.setTimeout(() => fail("加载超时，请检查网络后重试。"), 15000);
    function receive(event: MessageEvent) {
      if (!active || !ref.current || event.source !== ref.current.contentWindow ||
          event.origin !== "null" || event.data?.channel !== "playground-v1") return;
      switch (event.data.type) {
        case "ready":
          window.clearTimeout(timer);
          setState("ready");
          onReady?.(true);
          ref.current.focus();
          break;
        case "error":
          fail("游戏资源缺失或初始化失败，请稍后重试。");
          break;
      }
    }
    window.addEventListener("message", receive);
    async function load() {
      try {
        const r = await fetch(game.manifest, {signal: controller.signal, credentials: "omit", redirect: "error"});
        if (!r.ok) return fail("无法读取这个版本的游戏清单。");
        const m = await r.json();
        if (m.schema !== 1 || m.entry !== "index.html" || m.game !== game.id ||
            m.version !== game.version || !m.files?.[m.entry] || !m.files["game.js"]) {
          return fail("游戏清单不完整或版本不一致。");
        }
        if (active) setEntry(new URL(m.entry, game.manifest).href);
      } catch {
        fail("无法连接游戏资源服务，请稍后重试。");
      }
    }
    load();
    return () => {
      active = false;
      clearTimeout(timer);
      controller.abort();
      window.removeEventListener("message", receive);
    };
  }, [game, onReady]);

  return <>
    {entry && state !== "failed" && <iframe ref={ref} src={entry} title={game.title}
      sandbox="allow-scripts" referrerPolicy="no-referrer" allow="camera 'none'; microphone 'none'; geolocation 'none'"/>}
    {state === "loading" && <div className="over" role="status"><div className="spinner"/>
      {entry?"正在初始化游戏…":"正在加载游戏文件…"}</div>}
    {state === "failed" && <div className="over" role="alert"><h3>游戏加载失败</h3><p>{reason}</p>
      <div className="row"><a href="/" className="linebtn">返回发现</a>
      <button className="primary" onClick={replay}>重试</button></div></div>}
  </>;
}

export function Player({game, favorite}: {game: Game; favorite: ReactNode}) {
  const [attempt, setAttempt] = useState(0);
  const [large, setLarge] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const replay = () => setAttempt(v => v + 1);
  async function fullscreen() {
    const element = stage.current;
    if (!element) return;
    if (large) {setLarge(false); return;}
    try { await element.requestFullscreen(); } catch { setLarge(true); }
    element.querySelector("iframe")?.focus();
  }
  return <>
    <div className="between subhead"><div className="row grow">
      <a href="/" className="back" aria-label="返回发现"><Icon name="back"/><span>返回发现</span></a>
      <h2 className="ellipsis">{game.title}</h2></div>
      <div className="row">
        <button className="icon" aria-label="重新开始" title="重新开始" onClick={replay}><Icon name="restart"/></button>
        <button className="icon" aria-label="全屏" title="全屏" onClick={fullscreen}><Icon name="expand"/></button>
      </div>
    </div>
    <div className="playlayout">
      <div className={"stage"+(large?" large":"")} ref={stage}>
        <Frame key={attempt} game={game} replay={replay}/>
        {large && <button onClick={fullscreen} className="glass exit" aria-label="退出全屏"><Icon name="close"/></button>}
      </div>
      <aside className="sideinfo vstack">
        <Credit game={game} full/><p>{game.description}</p><hr/>
        <h3>怎么玩</h3><p>{game.controls}</p>
        <div className="row">{favorite}<button className="linebtn grow" onClick={replay}><Icon name="restart" size={17}/>重新开始</button></div>
      </aside>
    </div>
  </>;
}
