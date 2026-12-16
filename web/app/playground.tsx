"use client";

import {useEffect, useRef, useState, type CSSProperties, type ReactNode} from "react";
import {Avatar} from "./avatar";
import type {Game, Creator} from "./catalog";
import {Credit, Icon} from "./shared";
import {Player} from "./player";
import {controls,controlTypes,listKey,enterGame,readList,touchFriendly} from "./discovery";
import {Account,Viewer,accessAction} from "./account";
import {creationPath} from "./destination";
import type {User} from "./session";

const cover = (g: Game) => ({"--cover": 'url("' + g.cover + '")',
  "--focus":g.artwork?.x!==undefined?g.artwork.x+"% "+g.artwork.y+"%":undefined} as CSSProperties);

type Props = {
  games: Game[] | null;
  creator?:Creator;
  playing?: boolean;
  next?: Game;
  initialUser: User | null;
  area?: "create" | "library" | "help";
  children?: ReactNode;
};

export function Playground({games, creator, playing = false, initialUser, area, next, children}: Props) {
  const [user, setUser] = useState(initialUser);
  const [destination, setDestination] = useState<"create" | "login" | "library" | null>(null);
  const [notice, setNotice] = useState("");
  const create=user?{form:"access-intent",formAction:"/create"}:accessAction("create",setDestination);
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState("全部");
  const [mode, setMode] = useState("");
  const [sort, setSort] = useState("");
  const owner=user?.id??"guest";
  const favoritesKey=listKey("favorites",owner), recentKey=listKey("recent",owner);
  const [lists,setLists]=useState({owner:"",recent:[] as string[],saved:[] as string[]});
  const recent=lists.owner===owner?lists.recent:[];
  const saved=lists.owner===owner?lists.saved:[];
  const [returnTo,setReturnTo]=useState("");
  const [touch,setTouch] = useState(false);
  const [synced,setSynced]=useState(false);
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
    if (!initialUser && (auth==="create"||auth==="library"||auth==="login")){
      setDestination(auth);
      if(auth==="create"){
        setReturnTo(creationPath(url.searchParams.get("job"),url.searchParams.get("suggest")));
      }
    }
    if (reason === "offline") setNotice("账号服务暂时不可用，请稍后再试。");
    if (auth || reason) {
      if(auth){url.searchParams.delete("job");url.searchParams.delete("suggest");url.hash="";}
      url.searchParams.delete("auth");
      url.searchParams.delete("notice");
      history.replaceState(history.state, "", url);
    }
  }, [initialUser]);

  useEffect(() => {
    function loadLists(){
      setLists({owner,saved:readList(favoritesKey),recent:readList(recentKey)});
    }
    function update(e:StorageEvent){
      if(!e.key || e.key===favoritesKey||e.key===recentKey)loadLists();
    }
    loadLists();
    window.addEventListener("pageshow",loadLists);
    window.addEventListener("storage",update);
    return ()=>{
      window.removeEventListener("pageshow",loadLists);
      window.removeEventListener("storage",update);
    };
  },[owner,favoritesKey,recentKey]);

  useEffect(() => {
    const sync = () => {
      const params=new URLSearchParams(location.search);
      setCollection(location.hash === "#saved");
      setQuery((params.get("q")??"").slice(0,160));
      const category=params.get("tag");
      setTag(category && games?.some(g=>g.tags.includes(category)) ? category : "全部");
      setMode(controls.find(c=>c===params.get("mode"))??"");
      setSort(params.get("sort")==="latest"?"latest":"");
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
        setLists({owner,saved:next,recent});
        try { localStorage.setItem(favoritesKey, JSON.stringify(next)); }
        catch {setNotice("此浏览器无法保存收藏，刷新后可能丢失。");}
      }}><Icon name="heart" size={18}/></button>;
  }

  const all = games ?? [];
  const controlTags:Set<string>=new Set([...controls,"拖拽","点击","触屏","按住","滑屏","触控"]);
  const tags = ["全部", ...new Set(all.flatMap(g => g.tags).filter(t=>!controlTags.has(t)&&t!=="全部"))];
  const term = query.trim().toLowerCase();
  const browse=!creator&&!term&&!collection&&!mode&&tag==="全部"&&!sort;
  const picks=all.filter(g=>g.featured_rank!==null&&g.featured_rank>0)
    .sort((a,b)=>a.featured_rank!-b.featured_rank!);
  const hero = browse?picks[featured]??picks[0]:undefined;
  const recentGames = browse
    ? recent.map(id => all.find(g => g.id === id)).filter(g => g !== undefined).slice(0, 3)
    : [];
  // Featured and recently played games are shortcuts into the full catalog.
  const list = all.filter(g =>
    (!collection || saved.includes(g.id)) && (tag === "全部" || g.tags.includes(tag))
    && (!mode||controlTypes(g).includes(mode))
    && [g.title,g.author,g.description,...g.tags].some(s => s.toLowerCase().includes(term)));
  if(touch&&!sort&&!collection)list.sort((a,b)=>Number(touchFriendly(b))-Number(touchFriendly(a)));

  return <>
    <form id="access-intent" method="get" hidden/>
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
        {area!=="create" && <button {...create} className="primary"><Icon name="plus"/>开始创作</button>}
        <Account user={user} setUser={setUser} returnTo={returnTo} clearReturn={()=>setReturnTo("")} destination={destination} setDestination={setDestination} protectedPage={area==="library"||area==="create"}/>
      </div>
    </header>
    <nav className="rail" aria-label="主导航">
      <a href="/" className={!collection && !area?"active":""}><Icon name="explore" size={23}/>发现</a>
      {user ? <a href="/create" className={area==="create"?"active":""}><Icon name="wand" size={23}/>创作</a>
        : <button {...create}><Icon name="wand" size={23}/>创作</button>}
      {user ? <a href="/create?library=1" className={area==="library"?"active":""}><Icon name="stack" size={23}/>作品</a>
        : <button {...accessAction("library",setDestination)}><Icon name="stack" size={23}/>作品</button>}
      <a href="/#saved" className={collection?"active":""}><Icon name="heart" size={23}/>收藏</a>
    </nav>
    {notice && <div role="alert" className="notice row">{notice}
      <button className="icon" aria-label="关闭提示" onClick={()=>setNotice("")}><Icon name="close" size={17}/></button></div>}
    <main className="main">{area ? (user||area==="help" ? <Viewer.Provider value={user}>{children}</Viewer.Provider> : null) : <div className="page">
      {!games ? <div className="empty" role="alert"><h2>暂时无法获取游戏</h2>
        <button className="primary" onClick={() => location.reload()}>重新加载</button>
        {playing && <a className="return" href="/">返回发现</a>}</div>
      : playing ? all[0] ? <Player key={all[0].id+all[0].version+owner} owner={owner} next={next} game={all[0]} favorite={heart(all[0])} signedIn={!!user} signIn={()=>setDestination("login")}/>
        : <div className="empty"><h2>游戏尚未发布或已下架</h2><a className="return" href="/">返回发现</a></div>
      : <>
        {creator&&<section className="creatorShelf">
          <Avatar name={creator.display_name} index={creator.avatar} size={70}/>
          <div className="grow"><small>创作者作品集 · {all.length} 款公开游戏</small>
            <h1>{creator.display_name}</h1></div>
          <a className="linebtn" href="/">返回发现</a>
        </section>}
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
        {recentGames.length > 0 && <section className="recent">
          <div className="between"><h2>最近玩过</h2>
            <button onClick={()=>{try{localStorage.removeItem(recentKey);setLists({owner,saved,recent:[]});}catch{setNotice("未能清除记录，请检查浏览器的存储权限。");}}}>清除本机记录</button></div>
          <div className="recentLinks">{recentGames.map(g=>
            <a key={g.id} href={"/play/"+g.id} onClick={()=>enterGame(g,"recent")}>
              <img src={g.cover} alt="" loading="lazy" onError={e=>{e.currentTarget.src="/icon.svg";}}/>
              <div className="grow"><b className="ellipsis">{g.title}</b><small>{g.tags[0]}</small></div>
              <Icon name="play" size={16}/>
            </a>)}
          </div>
        </section>}
        <div className="between catalog">
          <h2 className="row"><span className="cyan"><Icon name={collection?"heart":"grid"} size={22}/></span>
            {collection?"我的收藏":term?"搜索结果":creator?"公开作品":sort==="latest"?"最新发布":"探索游戏"}</h2>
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
              <p className="desc" title={g.description}>{g.description}</p>
            </div>
          </a>
          <div className="cardInfo byline"><Credit game={g}/></div>{heart(g)}
        </article>)}</div> : <div className="empty"><Icon name="grid" size={38}/>
          <h3>{!all.length?"还没有已发布的游戏":collection && !saved.length?"还没有收藏的游戏":"没有找到匹配的游戏"}</h3>
          <a className="return" href="/">浏览全部游戏</a></div>}
        <div className="center homeHelp"><a className="helpLink" href="/help"><Icon name="info" size={16}/>帮助与隐私</a></div>
      </>}
    </div>}</main>
  </>;
}
