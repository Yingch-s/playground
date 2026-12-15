"use client";
import {useEffect,useState} from "react";
import {Playground} from "../playground";
import {send,errorMessage} from "../client-api";
import type {Game} from "../catalog";
import type {User} from "../session";

export function SharedPlay({user}:{user:User|null}){
  const [game,setGame]=useState<Game>();
  const [error,setError]=useState("");
  useEffect(()=>{
    let seq=0;
    async function load(){
      const n=++seq;
      const token=location.hash.slice(1);
      setGame(undefined);setError("");
      if(!/^[A-Za-z0-9_-]{43}$/.test(token)){setError("链接不完整，请向作者索取完整的分享链接。");return;}
      try{
        const item=await send<Game>("shares/resolve",{token});
        if(n===seq)setGame(item);
      }catch(e){if(n===seq)setError(errorMessage(e));}
    }
    load();
    window.addEventListener("hashchange",load);
    return ()=>{seq++;window.removeEventListener("hashchange",load);};
  },[]);
  if(game)return <Playground games={[game]} playing initialUser={user}/>;
  return <main className="empty shareEmpty"><h2>{error||"正在核对分享链接…"}</h2>
    {error&&<a href="/" className="primary">返回发现</a>}</main>;
}
