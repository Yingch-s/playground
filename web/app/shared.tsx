import type {Game} from "./catalog";
import icons from "./icons";

export function Icon({name, size = 20}: {name: keyof typeof icons; size?: number}) {
  return <svg width={size} height={size} aria-hidden="true" viewBox="0 0 24 24"
    stroke="currentColor" strokeWidth={1.85} strokeLinecap="round" strokeLinejoin="round"
    fill={name === "play" ? "currentColor" : "none"}><path d={icons[name]}/></svg>;
}

export function Credit({game, full = false}: {game: Game; full?: boolean}) {
  const size = full ? 25 : 19;
  const date = new Intl.DateTimeFormat("zh-CN",{
    year:"numeric", month:"numeric", day:"numeric", timeZone:"Asia/Hong_Kong"
  }).format(new Date(game.published_at));
  return <div className="credit">
    <span className="avatar" aria-hidden="true"><svg width={size} height={size} viewBox="0 0 32 32">
      <rect width="32" height="32" fill="#8c88ff"/><path fill="#13152f" d="M4 32V21A12 12 0 0 1 28 21V32"/>
      <ellipse fill="#fff" cx="12" cy="19" rx="2" ry="3"/><ellipse fill="#fff" cx="20" cy="19" rx="2" ry="3"/>
      <path d="M14 24q2 2 4 0" stroke="#8c88ff" strokeWidth="1.4" fill="none" strokeLinecap="round"/>
    </svg></span>
    <span className="ellipsis">{game.author}</span><i className="dot"/>
    <time dateTime={game.published_at}>{date}</time>
    {full && <><i className="dot"/><span>{game.tags[0]}</span></>}
  </div>;
}
