import { published } from "../../catalog";
import { Playground } from "../../playground";

export const dynamic = "force-dynamic";
export const metadata = { title: "游玩 · Playground" };

export default async function Play({params}: {params: Promise<{id:string}>}) {
  const {id} = await params;
  const games = /^[a-z0-9-]{1,64}$/.test(id) ? await published(id) : [];
  return <Playground games={games} playing/>;
}
