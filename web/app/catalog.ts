export type Creator = {id:string;display_name:string;avatar:number};
export type Game = {
  portfolio?:string|null;
  author_avatar?:number|null;
  artwork?:{x?:number;y?:number};
  share_cover?:string;
  id: string;
  site_origin?: string;
  access?: string;
  featured_rank: number|null;
  title: string;
  author: string;
  tags: string[];
  description: string;
  controls: string;
  published_at: string;
  cover: string;
  version: string;
  manifest: string;
};

function resolve(game:Game,origin:string):Game {
  return {...game,cover:origin+game.cover, manifest:origin+game.manifest,
    share_cover:game.share_cover?origin+game.share_cover:undefined};
}

export async function portfolio(id:string):Promise<{creator:Creator;games:Game[]}|null>{
  if(!/^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/.test(id))return null;
  const response=await fetch((process.env.INTERNAL_API??"http://127.0.0.1:3410")+"/creators/"+id,
    {cache:"no-store",signal:AbortSignal.timeout(5000),redirect:"error"});
  if(response.status===404)return null;
  if(!response.ok)throw Error("无法打开作品集");
  const data=await response.json();
  return {creator:data.creator,games:data.games.map((g:Game)=>resolve(g,data.content_origin))};
}

export async function published(id?: string): Promise<Game[] | null> {
  const url = (process.env.INTERNAL_API ?? "http://127.0.0.1:3410") + "/games";
  try {
    const response = await fetch(id ? url + "/" + encodeURIComponent(id) : url,
      { cache: "no-store", signal: AbortSignal.timeout(6000) });
    if (response.status === 404) return [];
    if (!response.ok) throw Error("HTTP " + response.status);
    const data = await response.json();
    const origin = data.content_origin;
    return (id ? [data.game] : data.games).map((g:Game)=>resolve(g,origin));
  } catch (error) {
    console.error("Catalog unavailable", error instanceof Error ? error.message : "");
    return null;
  }
}
