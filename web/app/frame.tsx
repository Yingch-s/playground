"use client";

import {useEffect,useRef,useState} from "react";
import {supportsEngine,provideEngine} from "./engine";
import type {PlaySignal} from "./labels";

type State = "loading" | "ready" | "failed";

export type Playable = {id:string;title:string;manifest:string;version:string};
export function Frame({game, replay, onReady, onSignal, showHome=true}: {
  game: Playable; replay: () => void; showHome?:boolean; onReady?: (ready:boolean)=>void; onSignal?: (s:PlaySignal)=>void
}) {
  const signal=useRef(onSignal);
  useEffect(()=>{signal.current=onSignal;},[onSignal]);
  const ref = useRef<HTMLIFrameElement>(null);
  const [entry, setEntry] = useState("");
  const [state, setState] = useState<State>("loading");
  const [reason, setReason] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let active = true, engine=false, provided=false, ready=false;

    function fail(message: string) {
      if (!active) return;
      active = false;
      clearTimeout(timer);
      controller.abort();
      setReason(message);
      setState("failed");
      onReady?.(false);
      signal.current?.("failed");
    }
    const timeout = game.manifest.startsWith("https://") ? 45000 : 15000;
    const timer = window.setTimeout(() => fail("加载超时，请检查网络后重试。"), timeout);
    function receive(event: MessageEvent) {
      if (!active || !ref.current || event.source !== ref.current.contentWindow ||
          event.origin !== "null" || event.data?.channel !== "playground-v1") return;
      switch (event.data.type) {
        case "engine":
          if(engine&&!provided){
            provided=true;
            void provideEngine(ref.current.contentWindow!,game.manifest);
          }
          break;
        case "ready":
          if(ready)return;
          ready=true;
          window.clearTimeout(timer);
          signal.current?.("ready");
          setState("ready");
          onReady?.(true);
          break;
        case "complete":
        case "start":
        case "replay":
          if(ready) signal.current?.(event.data.type);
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
        if (!r.ok) return fail("暂时无法打开这个版本，它可能已更新或停止分享。");
        const m = await r.json();
        if (m.schema !== 1 || m.entry !== "index.html" || m.game !== game.id ||
            m.version !== game.version || !m.files?.[m.entry] || !m.files["game.js"]) {
          return fail("游戏文件不完整，刷新页面后再试。");
        }
        engine=supportsEngine(m);
        if (active){
          signal.current?.("loaded");
          setEntry(new URL(m.entry, game.manifest).href);
        }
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
      <div className="row">{showHome&&<a href="/" className="linebtn">返回发现</a>}
      <button className="primary" onClick={replay}>重试</button></div></div>}
  </>;
}
