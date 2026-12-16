"use client";

import {useContext,useEffect,useRef,useState} from "react";
import {Viewer} from "./account";
import {send,RequestError} from "./client-api";
import {signInPath} from "./destination";
import type {Workspace} from "./session";

type Copy={text:string;image:boolean;base:string|null};
type State="idle"|"pending"|"saving"|"saved"|"offline"|"expired"|"conflict";
type Remote=NonNullable<Workspace["draft"]>;

// The initial idea has an account copy. Per-version edits stay in this tab.
// Never restore a File, an upload id, a previous request id or a submission.
export function useTextDraft(scope:string,initial:string,updated?:string|null){
  const user=useContext(Viewer)!;
  const key="playground.text.v1."+user.id+"."+scope;
  const remote=updated!==undefined;
  const [text,setText]=useState(initial);
  const [state,setState]=useState<State>(remote&&updated?"saved":"idle");
  const [local,setLocal]=useState(true);
  const [missing,setMissing]=useState(false);
  const [recovered,setRecovered]=useState(false);
  const [ready,setReady]=useState(false);
  const draft=useRef<Copy>({text:initial,image:false,base:updated??null});
  const version=useRef(initial);
  const saving=useRef(false);
  const cleared=useRef(false);
  const changed=useRef(false);

  function cache(){
    try{
      if(!draft.current.image&&((remote&&draft.current.text===version.current)||(!remote&&!draft.current.text))){
        sessionStorage.removeItem(key);
      }else sessionStorage.setItem(key,JSON.stringify(draft.current));
      setLocal(true);
    }catch{setLocal(false);}
  }
  useEffect(()=>{
    try{
      const raw=sessionStorage.getItem(key);
      const saved:Copy|null=raw?JSON.parse(raw):null;
      if(saved&&typeof saved.text==="string"&&saved.text.length<=600&&typeof saved.image==="boolean"){
        draft.current=saved;
        setText(saved.text);setMissing(saved.image);setRecovered(true);
        if(remote&&saved.text!==initial){
          setState(saved.base===(updated??null)?"pending":"conflict");
        }else {
          draft.current.base=updated??null;
          setState("saved");
        }
      }
    }catch{setLocal(false);}
    setReady(true);
  },[key,initial,updated,remote]);

  function change(value:string){
    changed.current=true;
    draft.current.text=value;setText(value);setRecovered(false);cache();
    setState(prev=>prev==="conflict"||prev==="expired"?prev:
      remote?(value===version.current&&!saving.current?"saved":"pending"):"saved");
  }
  function image(selected:boolean){
    draft.current.image=selected;setMissing(false);cache();
  }
  function clear(){
    cleared.current=true;
    try{sessionStorage.removeItem(key);}catch{}
  }
  function discard(){
    clear();
    location.reload();
  }
  async function persist(overwrite=false){
    if(!remote||saving.current||cleared.current)return;
    saving.current=true;setState("saving");
    const prompt=draft.current.text;
    try{
      if(overwrite){
        const latest=await send<Workspace>("create",{},"GET");
        draft.current.base=latest.draft?.updated_at??null;
      }
      const saved=await send<Remote>("create/draft",{prompt,base_updated_at:draft.current.base},"PUT");
      if(cleared.current)return;
      draft.current.base=saved.updated_at;
      version.current=saved.prompt;
      cache();
      setState(draft.current.text===saved.prompt?"saved":"pending");
    }catch(e){
      if(!cleared.current)setState(e instanceof RequestError&&e.status===409?"conflict":
        e instanceof RequestError&&e.status===401?"expired":"offline");
    }finally{saving.current=false;}
  }
  useEffect(()=>{
    if(!ready||state!=="pending"||!remote)return;
    const t=setTimeout(()=>void persist(),1200);
    return ()=>clearTimeout(t);
  },[text,state,ready,remote]);
  useEffect(()=>{
    if(local||(!changed.current&&state==="idle")||(remote&&state==="saved"&&!draft.current.image))return;
    function warn(e:BeforeUnloadEvent){if(!cleared.current){e.preventDefault();e.returnValue=true;}}
    window.addEventListener("beforeunload",warn);
    return ()=>window.removeEventListener("beforeunload",warn);
  },[state,local,text,missing,remote]);

  const status={
    idle:remote?"文字自动保存到账号。图片在生成时上传。":"未提交的文字会保留在本标签页。",
    pending:"文字保存中…",saving:"文字保存中…",saved:remote?"文字已保存到账号，仅你可见。":"文字已保存在本标签页。",
    offline:"暂时无法保存到账号。",expired:"登录已过期。",conflict:"另一页面保存了不同的创意。"
  }[state];
  const unsafe=!local&&!(remote&&state==="saved");
  const notice=<div className="draftNotice" role="status">
    <small className={unsafe||["offline","conflict","expired"].includes(state)?"formError":""}>
      {recovered&&"已恢复本页文字。"}{unsafe?"本机保存失败，离开前请先复制文字。":status}
      {local&&["offline","expired","conflict"].includes(state)&&"你的输入保留在本标签页。"}
    </small>
    {state==="offline"&&<button type="button" onClick={()=>persist()}>重试保存</button>}
    {state==="expired"&&<button type="button" onClick={()=>location.replace(signInPath(location.href))}>重新登录</button>}
    {state==="conflict"&&<>
      <button type="button" onClick={()=>{if(confirm("用本页文字覆盖账号中的最新草稿？"))persist(true);}}>使用本页文字</button>
      <button type="button" onClick={()=>{if(confirm("舍弃本页文字并加载账号草稿？"))discard();}}>读取账号草稿</button>
    </>}
    {missing&&<small className="missingImage">图片未保留，请重新选择或
      <button type="button" onClick={()=>image(false)}>不使用这张图</button></small>}
  </div>;
  return {text,change,ready,missing,image,clear,notice,save:()=>persist(),
          saveable:state==="pending"||state==="offline",recovered};
}
