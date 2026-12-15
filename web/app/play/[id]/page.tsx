import { published } from "../../catalog";
import { Playground } from "../../playground";
import { currentUser } from "../../session";

export const dynamic = "force-dynamic";
export const metadata = { title: "游玩 · Playground" };

export default async function Play({params}: {params: Promise<{id:string}>}) {
  const {id} = await params;
  const [games, user] = await Promise.all([
    /^[a-z0-9-]{1,64}$/.test(id) ? published(id) : [], currentUser(),
  ]);
  return <Playground games={games} initialUser={user} playing/>;
}
