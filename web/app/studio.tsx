"use client";

import {useEffect, useRef, useState} from "react";
import {CreditLine,useCredits} from "./credits";
import {Icon} from "./shared";
import {send, RequestError, errorMessage} from "./client-api";
import type {Workspace} from "./session";

const ideas = [
  ["夜市灯笼","夜市里挂着五盏灯笼，按上面的编号从小到大点亮它们，点错会惊醒小猫。"],
  ["蓄力靠岸","月夜海湾，按住画面或空格蓄力，松手让帆船靠岸。蓄力 0.8 至 1.2 秒成功得 1 分，过短或过长都失败。用浮标标出目标区。"],
  ["拖动星星","把星星从森林拖到月亮上，拖到目标区域后松手通关得 1 分，在其他位置松手失败。"],
  ["风铃轨道","用方向键或左右滑动切换三条轨道，让纸鹤接住依次飞来的三只风铃，每只 1 分，漏接就失败。"],
];

export function Studio({draft}: Pick<Workspace, "draft">) {
  const credits=useCredits();
  const [prompt, setPrompt] = useState(draft?.prompt ?? "");
  const [saved, setSaved] = useState(prompt);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [file, setFile] = useState<File>();
  const [thumb, setThumb] = useState("");
  const picker = useRef<HTMLInputElement>(null);
  const request = useRef("");
  const uploaded = useRef<string | undefined>(undefined);
  useEffect(()=>{
    request.current = "";
  },[prompt,file]);
  useEffect(()=>{
    uploaded.current = undefined;
    if (!file) return setThumb("");
    const url = URL.createObjectURL(file);
    setThumb(url);
    return ()=>URL.revokeObjectURL(url);
  },[file]);

  async function generate() {
    if (busy||credits.blocked) return;
    setBusy(true);
    setError("");
    try {
      request.current ||= crypto.randomUUID();
      if (file && !uploaded.current) uploaded.current = (await send<{id:string}>("assets",file)).id;
      const {id} = await send<{id:string}>("jobs", {prompt, request_id:request.current, asset_id:uploaded.current});
      location.assign("/create?job="+id);
    } catch (err) {
      if (err instanceof RequestError && err.status === 401) location.replace("/?auth=create");
      else setError(errorMessage(err));
      credits.refresh();
      setBusy(false);
    }
  }

  async function save() {
    setBusy(true);
    setError("");
    try {
      const data = await send<{prompt:string}>("create/draft", {prompt}, "PUT");
      setSaved(data.prompt);
    } catch (err) {
      if (err instanceof RequestError && err.status === 401) location.replace("/?auth=create");
      else setError(errorMessage(err));
    } finally {setBusy(false);}
  }

  return <section className="workshop">
    <div className="promptArea grow">
      <img className="mascot" src="/icon.svg" alt="" width="94" height="77"/>
      <h1>今天想做什么游戏？</h1>
      <p className="muted">说说玩法和画面，支持点按、蓄力、拖动、滑动和键盘。也可以上传主角图片。</p>
      <div className="composer">
        <textarea aria-label="游戏创意" placeholder="描述游戏玩法、角色和画面风格…" maxLength={600} rows={4}
          value={prompt} disabled={busy} onChange={e=>setPrompt(e.target.value)}/>
        <input type="file" ref={picker} hidden accept="image/png,image/jpeg,image/webp" disabled={busy}
          onChange={e=>{
            const image=e.target.files?.[0];
            e.target.value="";
            if (!image) return;
            if (image.size > 5242880 || !["image/png","image/jpeg","image/webp"].includes(image.type))
              return setError("请选择 5 MB 以内的 PNG、JPEG 或 WebP 图片。");
            setFile(image);
            setError("");
          }}/>
        {file && thumb && <div className="attachment row">
          <img alt="已选图片" src={thumb}/><small className="ellipsis">{file.name}</small>
          <button disabled={busy} aria-label="移除图片" onClick={()=>setFile(undefined)}><Icon name="close" size={16}/></button>
        </div>}
        <CreditLine credits={credits}/>
        <div className="between bottomRow wrap">
          <div className="row">
          <button disabled={busy} onClick={()=>picker.current?.click()}><Icon name="image" size={17}/>{file?"更换图片":"添加图片"}</button>
          <button disabled={busy} onClick={()=>{
            const choices = ideas.filter(([,idea])=>idea!==prompt);
            setPrompt(choices[Math.floor(Math.random()*choices.length)][1]);
          }}><Icon name="dice" size={17}/>随机灵感</button></div>
          <div className="row launch"><small>{prompt.length}/600</small>
            <button disabled={busy || prompt===saved || !prompt.trim()} onClick={save}>保存草稿</button>
            <button className="primary" disabled={busy || !prompt.trim() || !!credits.blocked} onClick={generate}>
              <Icon name="sparkle" size={17}/>{busy?"提交中…":"生成游戏"}</button>
          </div>
        </div>
      </div>
      <small role="status" className={error?"formError":""}>
        {error || (prompt!==saved?"文字尚未保存":saved?"文字草稿已保存，仅你可见":"草稿只保存文字，生成游戏时上传图片")}
      </small>
      <div><small>创意文字会发送至模型服务，请勿填写敏感信息。</small></div>
      <div className="row inspiration wrap">{ideas.map(([name,idea])=>
        <button disabled={busy} key={name} className="linebtn" onClick={()=>setPrompt(idea)}>{name}</button>)}</div>
      <a className="back" href="/create?library=1"><Icon name="stack" size={17}/>查看我的作品</a>
    </div>
  </section>;
}
