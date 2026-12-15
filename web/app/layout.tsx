import type { ReactNode } from "react";
import "./base.css";
import "./layout.css";
import "./account.css";
import "./creation.css";

export const metadata = { title: "Playground", description: "发现和游玩独立小游戏" };

export default function Layout({children}: {children: ReactNode}) {
  return <html lang="zh-CN"><body>{children}</body></html>;
}
