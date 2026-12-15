"use client";

import {useEffect, useRef, useState, type CSSProperties, type ReactNode} from "react";
import type {Game} from "./catalog";
import {Credit, Icon} from "./shared";
import {Player} from "./player";
import {controls,controlTypes,clearRecent,enterGame,recentIds,touchFriendly} from "./discovery";
import {Account} from "./account";
import type {User} from "./session";

const key = "playground.favorites.v1";
const cover = (g: Game) => ({"--cover": 'url("' + g.cover + '")'} as CSSProperties);

type Props = {
  games: Game[] | null;
  playing?: boolean;
  next?: Game;
  initialUser: User | null;
  area?: "create" | "admin" | "library";
  children?: ReactNode;
};

export function Playground({games, playing = false, initialUser, area, next, children}: Props) {
  const [user, setUser] = useState(initialUser);
  const [destination, setDestination] = useState<"create" | "admin" | "login" | "library" | null>(null);
  const [notice, setNotice] = useState("");
  function create() {
    if (user) location.assign("/create");
    else setDestination("create");
  }
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState("全部");
  const [mode, setMode] = useState("");
  const [sort, setSort] = useState("");
  const [recent,setRecent] = useState<string[]>([]);
  const [touch,setTouch] = useState(false);
  const [synced,setSynced]=useState(false);
  const [saved, setSaved] = useState<string[]>([]);
  const [collection, setCollection] = useState(false);
  const [featured, setFeatured] = useState(0);
  const [mobile, setMobile] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  function showSearch() {
    setMobile(true);
    requestAnimationFrame(() => input.current?.focus());
  }

  useEffect(() => {
    const url = new URL(location.href);
    const auth = url.searchParams.get("auth");
    const reason = url.searchParams.get("notice");
    if (!initialUser && (auth === "create" || auth === "admin")) setDestination(auth);
    if (reason === "denied") setNotice("仅平台维护者可以访问该页面。");
    if (reason === "offline") setNotice("账号服务暂时不可用，请稍后再试。");
    if (auth || reason) {
      url.searchParams.delete("auth");
      url.searchParams.delete("notice");
      history.replaceState(history.state, "", url);
    }
  }, [initialUser]);

  useEffect(() => {
    try {
      const ids: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
      if (Array.isArray(ids)) setSaved(ids.filter(id => typeof id === "string"));
    } catch { /* In private mode favorites can remain in memory. */ }
    const sync = () => {
      const params=new URLSearchParams(location.search);
      setCollection(location.hash === "#saved");
      setQuery((params.get("q")??"").slice(0,160));
      const category=params.get("tag");
      setTag(category && games?.some(g=>g.tags.includes(category)) ? category : "全部");
      setMode(controls.find(c=>c===params.get("mode"))??"");
      setSort(params.get("sort")==="latest"?"latest":"");
      setRecent(recentIds());
      setTouch(matchMedia("(pointer:coarse)").matches);
      setSynced(true);
    };
    const shortcut = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        showSearch();
      }
    };
    sync();
    window.addEventListener("hashchange", sync);
    window.addEventListener("pageshow",sync);
    window.addEventListener("popstate",sync);
    window.addEventListener("keydown", shortcut);
    return () => {
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("pageshow",sync);
      window.removeEventListener("popstate",sync);
      window.removeEventListener("keydown", shortcut);
    };
  }, [games]);

  useEffect(()=>{
    if(!synced||playing||area)return;
    const url=new URL(location.href);
    for(const [k,value] of [["q",query],["tag",tag==="全部"?"":tag],["mode",mode],["sort",sort]]){
      if(value)url.searchParams.set(k,value);
      else url.searchParams.delete(k);
    }
    if(location.href!==url.href)history.replaceState(history.state,"",url);
  },[area,playing,synced,query,tag,mode,sort]);

  function heart(game: Game) {
    const liked = saved.includes(game.id);
    const label = liked ? "取消收藏" : "收藏游戏";
    return <button aria-label={label} title={label} aria-pressed={liked}
      className={"glass heart" + (liked ? " liked" : "")} onClick={() => {
        const next = liked ? saved.filter(id => id !== game.id) : [...saved, game.id];
        setSaved(next);
        try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* session only */ }
      }}><Icon name="heart" size={18}/></button>;
  }

  const all = games ?? [];
  const controlTags:Set<string>=new Set([...controls,"拖拽","点击","触屏","按住","滑屏","触控"]);
  const tags = ["全部", ...new Set(all.flatMap(g => g.tags).filter(t=>!controlTags.has(t)&&t!=="全部"))];
  const term = query.trim().toLowerCase();
  const browse=!term&&!collection&&!mode&&tag==="全部"&&!sort;
  const picks=all.filter(g=>g.featured_rank!==null&&g.featured_rank>0)
    .sort((a,b)=>a.featured_rank!-b.featured_rank!);
  const hero = browse?picks[featured]??picks[0]:undefined;
  const last=browse?recent.flatMap(id=>all.filter(g=>g.id===id&&id!==hero?.id)).slice(0,3):[];
  const list = all.filter(g =>
    g.id!==hero?.id && !last.includes(g) &&
    (!collection || saved.includes(g.id)) && (tag === "全部" || g.tags.includes(tag))
    && (!mode||controlTypes(g).includes(mode))
    && [g.title,g.author,g.description,...g.tags].some(s => s.toLowerCase().includes(term)));
  if(touch&&!sort&&!collection)list.sort((a,b)=>Number(touchFriendly(b))-Number(touchFriendly(a)));

  return <>
    <header className={"top" + (mobile ? " mob" : "")}>
      <a className="logo" href="/"><img src="/icon.svg" alt="" width="41" height="35"/>Playground</a>
      <form className="search" action="/" role="search" onSubmit={e => {
        if (!playing && !area) { e.preventDefault(); input.current?.blur(); }
      }}>
        <Icon name="search" size={18}/>
        <input type="search" name="q" ref={input} placeholder="搜索游戏、标签或创作者"
          aria-label="搜索游戏、标签或创作者" maxLength={160} value={query} onBlur={() => setMobile(false)}
          onChange={e => {setQuery(e.target.value); setTag("全部");}}
          onKeyDown={e => {if (e.key === "Escape") { setQuery(""); input.current?.blur(); }}}/>
        <kbd>Ctrl K</kbd>
      </form>
      <div className="row topActions">
        <button className="icon mobileSearch" aria-label="搜索" onClick={showSearch}><Icon name="search"/></button>
        {area!=="create" && <button onClick={create} className="primary"><Icon name="plus"/>开始创作</button>}
        <Account user={user} setUser={setUser} destination={destination} setDestination={setDestination} protectedPage={!!area}/>
      </div>
    </header>
    <nav className="rail" aria-label="主导航">
      <a href="/" className={!collection && !area?"active":""}><Icon name="explore" size={23}/>发现</a>
      {user ? <a href="/create" className={area==="create"?"active":""}><Icon name="wand" size={23}/>创作</a>
        : <button onClick={create}><Icon name="wand" size={23}/>创作</button>}
      {user ? <a href="/create?library=1" className={area==="library"?"active":""}><Icon name="stack" size={23}/>作品</a>
        : <button onClick={()=>setDestination("library")}><Icon name="stack" size={23}/>作品</button>}
      <a href="/#saved" className={collection?"active":""}><Icon name="heart" size={23}/>收藏</a>
    </nav>
    {notice && <div role="alert" className="notice row">{notice}
      <button className="icon" aria-label="关闭提示" onClick={()=>setNotice("")}><Icon name="close" size={17}/></button></div>}
    <main className="main">{area ? (user ? children : null) : <div className="page">
      {!games ? <div className="empty" role="alert"><h2>暂时无法获取游戏</h2>
        <button className="primary" onClick={() => location.reload()}>重新加载</button>
        {playing && <a className="return" href="/">返回发现</a>}</div>
      : playing ? all[0] ? <Player key={all[0].id+all[0].version} next={next} game={all[0]} favorite={heart(all[0])} signedIn={!!user} signIn={()=>setDestination("login")}/>
        : <div className="empty"><h2>游戏尚未发布或已下架</h2><a className="return" href="/">返回发现</a></div>
      : <>
        {hero && <section className="art feature" style={cover(hero)}>
          <div><div className="tagline"><Icon name="sparkle" size={18}/>今日精选</div>
            <h1>{hero.title}</h1><Credit game={hero} full/><p>{hero.description}</p>
            <div className="row"><a className="white" href={"/play/"+hero.id} onClick={()=>enterGame(hero,"discover")}><Icon name="play" size={18}/>立即游玩</a>{heart(hero)}</div>
          </div>
          {picks.length > 1 && <div className="featureNext row">
            <div className="dots">{picks.map((g,i) => <button key={g.id} aria-label={g.title}
              className={featured===i?"selected":""} onClick={() => setFeatured(i)}/>)}</div>
            <button className="glass" aria-label="上一张" onClick={() => setFeatured((featured+picks.length-1)%picks.length)}><Icon name="left"/></button>
            <button className="glass" aria-label="下一张" onClick={() => setFeatured((featured+1)%picks.length)}><Icon name="right"/></button>
          </div>}
        </section>}
        {browse&&recent.some(id=>all.some(g=>g.id===id))&&<section className="recent">
          <div className="between"><h2>最近玩过</h2>
            <button onClick={()=>{clearRecent();setRecent([]);}}>清除本机记录</button></div>
          <div className="recentLinks">{last.length?last.map(g=>
            <a key={g.id} href={"/play/"+g.id} onClick={()=>enterGame(g,"recent")}>
              <img src={g.cover} alt="" loading="lazy"/>
              <div className="grow"><b className="ellipsis">{g.title}</b><small>{g.tags[0]}</small></div>
              <Icon name="play" size={16}/>
            </a>):<small>最近玩过的作品正在上方精选展示。</small>}
          </div>
        </section>}
        <div className="between catalog">
          <h2 className="row"><span className="cyan"><Icon name={collection?"heart":"grid"} size={22}/></span>
            {collection?"我的收藏":term?"搜索结果":sort==="latest"?"最新发布":"探索游戏"}</h2>
          <div className="tabs">{tags.map(t => <button key={t} aria-pressed={tag===t}
            className={tag===t?"current":""} onClick={() => setTag(t)}>{t}</button>)}</div>
        </div>
        <div className="between inputModes">
          <div className="tabs" role="group" aria-label="操作方式">
            {["",...controls].map(c=><button key={c} aria-pressed={mode===c} onClick={()=>setMode(c)}>{c||"所有操作"}</button>)}
          </div>
          {!collection&&<select aria-label="排列顺序" value={sort} onChange={e=>setSort(e.target.value)}>
            <option value="">{touch?"触屏优先":"推荐"}</option>
            <option value="latest">最新发布</option>
          </select>}
        </div>
        {list.length ? <div className="grid">{list.map(g => <article className="card" key={g.id}>
          <a href={"/play/"+g.id} onClick={()=>enterGame(g,"discover")}>
            <div className="art cardArt" style={cover(g)} role="img" aria-label={g.title+"封面"}/>
            <div className="cardInfo">
              <div className="between"><h3>{g.title}</h3><span className="genre">{controlTypes(g)[0]||g.tags[0]}</span></div>
              <p className="desc" title={g.description}>{g.description}</p><Credit game={g}/>
            </div>
          </a>{heart(g)}
        </article>)}</div> : browse&&(hero||last.length) ? null : <div className="empty"><Icon name="grid" size={38}/>
          <h3>{!all.length?"还没有已发布的游戏":collection && !saved.length?"还没有收藏的游戏":"没有找到匹配的游戏"}</h3>
          <a className="return" href="/">浏览全部游戏</a></div>}
      </>}
    </div>}</main>
  </>;
}
