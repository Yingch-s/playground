import { Desk } from "./desk";
import "./desk.css";
import { Playground } from "../playground";
import { protectedData } from "../session";

export const metadata = {title: "平台维护 · Playground"};

export default async function AdminPage() {
  const {user, stats} = await protectedData("admin");
  return <Playground games={[]} initialUser={user} area="admin">
    <section className="page adminPage">
      <div className="between"><h1>平台维护</h1><small>注册账号 {stats.accounts} · 游戏版本 {stats.versions}</small></div>
      <Desk/>
    </section>
  </Playground>;
}
