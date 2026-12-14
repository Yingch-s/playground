import { published } from "./catalog";
import { Playground } from "./playground";

export const dynamic = "force-dynamic";
export const metadata = { title: "发现 · Playground" };

export default async function Home() {
  return <Playground games={await published()}/>;
}
