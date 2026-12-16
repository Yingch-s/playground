import type {Game} from "./catalog";
import {Avatar} from "./avatar";
export {Icon} from "./glyph";

export function Credit({game, full = false}: {game: Game; full?: boolean}) {
  const size = full ? 25 : 19;
  const date = new Intl.DateTimeFormat("zh-CN",{
    year:"numeric", month:"numeric", day:"numeric", timeZone:"Asia/Hong_Kong"
  }).format(new Date(game.published_at));
  return <div className="credit">
    <Avatar index={game.author_avatar??0} name={game.author} size={size}/>
    {game.portfolio?<a className="ellipsis authorLink" href={"/creator/"+game.portfolio}
      title={"查看 "+game.author+" 的作品集"}>{game.author}</a>:<span className="ellipsis">{game.author}</span>}<i className="dot"/>
    <time dateTime={game.published_at}>{date}</time>
    {full && <><i className="dot"/><span>{game.tags[0]}</span></>}
  </div>;
}
