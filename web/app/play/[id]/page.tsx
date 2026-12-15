import type { Metadata } from "next";
import { cache } from "react";
import { published } from "../../catalog";
import { Playground } from "../../playground";
import { currentUser } from "../../session";

export const dynamic = "force-dynamic";
const getGame=cache((id:string)=>/^[a-z0-9-]{1,64}$/.test(id)?published(id):Promise.resolve([]));
export async function generateMetadata({params}:{params:Promise<{id:string}>}):Promise<Metadata>{
  const game=(await getGame((await params).id))?.[0];
  if(!game)return {title:"游戏暂不可用 · Playground",robots:{index:false,follow:false}};
  const title=game.title+" · Playground";
  const description=game.author+" 创作 · "+game.description;
  const url=game.site_origin+"/play/"+game.id;
  const image=new URL("cover.png",game.manifest).href;
  return {title,description,alternates:{canonical:url},
    openGraph:{type:"website",siteName:"Playground",title,url,description,images:[{url:image,alt:game.title}]},
    twitter:{card:"summary_large_image",title,description,images:[image]}};
}

export default async function Play({params}: {params: Promise<{id:string}>}) {
  const {id} = await params;
  const [games, user, publicGames] = await Promise.all([
    getGame(id), currentUser(), published(),
  ]);
  const list=publicGames??[];
  const index=list.findIndex(g=>g.id===id);
  const next=index>=0 && list.length>1 ? list[(index+1)%list.length] : undefined;
  return <Playground games={games} next={next} initialUser={user} playing/>;
}
