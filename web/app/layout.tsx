import type { ReactNode } from "react";
import { RegistrationMode } from "./account";
import "./base.css";
import "./layout.css";
import "./account.css";
import "./creation.css";
import "./release.css";
import "./credits.css";
import "./play.css";
import "./library.css";

export const metadata = { title: "Playground", description: "发现和游玩独立小游戏" };

export default function Layout({children}: {children: ReactNode}) {
  return <html lang="zh-CN"><body>
    <RegistrationMode inviteOnly={process.env.PLAYGROUND_INVITE_ONLY==="1"}>{children}</RegistrationMode>
  </body></html>;
}
