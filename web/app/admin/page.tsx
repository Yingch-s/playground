import { Playground } from "../playground";
import { protectedData } from "../session";

export const metadata = {title: "平台维护 · Playground"};

export default async function AdminPage() {
  const {user, stats} = await protectedData("admin");
  return <Playground games={[]} initialUser={user} area="admin">
    <section className="page"><h1>平台维护</h1>
      <dl className="overview">{[["注册账号",stats.accounts],["已发布游戏",stats.published],["游戏版本",stats.versions]]
        .map(([label,value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    </section>
  </Playground>;
}
