"use client";

import {useEffect, useRef, useState, type CSSProperties} from "react";
import type {Game} from "./catalog";
import {Credit, Icon} from "./shared";
import {Player} from "./player";

const key = "playground.favorites.v1";
const cover = (g: Game) => ({"--cover": 'url("' + g.cover + '")'} as CSSProperties);

export function Playground({games, playing = false}: {games: Game[] | null; playing?: boolean}) {
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState("全部");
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
    try {
      const ids: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
      if (Array.isArray(ids)) setSaved(ids.filter(id => typeof id === "string"));
    } catch { /* In private mode favorites can remain in memory. */ }
    const sync = () => {
      setCollection(location.hash === "#saved");
      setQuery(new URLSearchParams(location.search).get("q") ?? "");
      setTag("全部");
    };
    const shortcut = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        showSearch();
      }
    };
    sync();
    window.addEventListener("hashchange", sync);
    window.addEventListener("keydown", shortcut);
    return () => {
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("keydown", shortcut);
    };
  }, []);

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
  const tags = ["全部", ...new Set(all.flatMap(g => g.tags))];
  const term = query.trim().toLowerCase();
  const list = all.filter(g =>
    (!collection || saved.includes(g.id)) && (tag === "全部" || g.tags.includes(tag))
    && [g.title,g.author,g.description,...g.tags].some(s => s.toLowerCase().includes(term)));
  const picks = all.slice(0,3);
  const hero = picks[featured];

  return <>
    <header className={"top" + (mobile ? " mob" : "")}>
      <a className="logo" href="/"><img src="/icon.svg" alt="" width="41" height="35"/>Playground</a>
      <form className="search" action="/" role="search" onSubmit={e => {
        if (!playing) { e.preventDefault(); input.current?.blur(); }
      }}>
        <Icon name="search" size={18}/>
        <input type="search" name="q" ref={input} placeholder="搜索游戏、标签或创作者"
          aria-label="搜索游戏、标签或创作者" value={query} onBlur={() => setMobile(false)}
          onChange={e => {setQuery(e.target.value); setTag("全部");}}
          onKeyDown={e => {if (e.key === "Escape") { setQuery(""); input.current?.blur(); }}}/>
        <kbd>Ctrl K</kbd>
      </form>
      <div className="row topActions">
        <button className="icon mobileSearch" aria-label="搜索" onClick={showSearch}><Icon name="search"/></button>
        <button disabled title="创作功能即将开放" className="primary"><Icon name="plus"/>开始创作</button>
        <button disabled title="账号功能即将开放" className="linebtn">登录</button>
      </div>
    </header>
    <nav className="rail" aria-label="主导航">
      <a href="/" className={!collection?"active":""}><Icon name="explore" size={23}/>发现</a>
      <button disabled title="创作功能即将开放"><Icon name="wand" size={23}/>创作</button>
      <button disabled title="作品管理即将开放"><Icon name="stack" size={23}/>作品</button>
      <a href="/#saved" className={collection?"active":""}><Icon name="heart" size={23}/>收藏</a>
    </nav>
    <main className="main"><div className="page">
      {!games ? <div className="empty" role="alert"><h2>暂时无法获取游戏</h2>
        <button className="primary" onClick={() => location.reload()}>重新加载</button>
        {playing && <a className="return" href="/">返回发现</a>}</div>
      : playing ? all[0] ? <Player game={all[0]} favorite={heart(all[0])}/>
        : <div className="empty"><h2>游戏尚未发布或已下架</h2><a className="return" href="/">返回发现</a></div>
      : <>
        {!term && !collection && hero && <section className="art feature" style={cover(hero)}>
          <div><div className="tagline"><Icon name="sparkle" size={18}/>今日精选</div>
            <h1>{hero.title}</h1><Credit game={hero} full/><p>{hero.description}</p>
            <div className="row"><a className="white" href={"/play/"+hero.id}><Icon name="play" size={18}/>立即游玩</a>{heart(hero)}</div>
          </div>
          {picks.length > 1 && <div className="featureNext row">
            <div className="dots">{picks.map((g,i) => <button key={g.id} aria-label={g.title}
              className={featured===i?"selected":""} onClick={() => setFeatured(i)}/>)}</div>
            <button className="glass" aria-label="上一张" onClick={() => setFeatured((featured+picks.length-1)%picks.length)}><Icon name="left"/></button>
            <button className="glass" aria-label="下一张" onClick={() => setFeatured((featured+1)%picks.length)}><Icon name="right"/></button>
          </div>}
        </section>}
        <div className="between catalog">
          <h2 className="row"><span className="cyan"><Icon name={collection?"heart":"grid"} size={22}/></span>
            {collection?"我的收藏":term?"搜索结果":"探索游戏"}</h2>
          <div className="tabs">{tags.map(t => <button key={t} aria-pressed={tag===t}
            className={tag===t?"current":""} onClick={() => setTag(t)}>{t}</button>)}</div>
        </div>
        {list.length ? <div className="grid">{list.map(g => <article className="card" key={g.id}>
          <a href={"/play/"+g.id}>
            <div className="art cardArt" style={cover(g)} role="img" aria-label={g.title+"封面"}/>
            <div className="cardInfo">
              <div className="between"><h3>{g.title}</h3><span className="genre">{g.tags[0]}</span></div>
              <p className="desc" title={g.description}>{g.description}</p><Credit game={g}/>
            </div>
          </a>{heart(g)}
        </article>)}</div> : <div className="empty"><Icon name="grid" size={38}/>
          <h3>{!all.length?"还没有已发布的游戏":collection && !saved.length?"还没有收藏的游戏":"没有找到匹配的游戏"}</h3>
          <a className="return" href="/">浏览全部游戏</a></div>}
      </>}
    </div></main>
  </>;
}
