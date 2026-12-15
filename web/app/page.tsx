import { published } from "./catalog";
import { Playground } from "./playground";
import { currentUser } from "./session";

export const dynamic = "force-dynamic";
export const metadata = { title: "发现 · Playground" };

export default async function Home() {
  const [games, user] = await Promise.all([published(), currentUser()]);
  return <Playground games={games} initialUser={user}/>;
}
