import {currentUser} from "../session";
import {SharedPlay} from "./shared-play";

export const dynamic="force-dynamic";
export const metadata={
  title:"受限分享 · Playground",description:"使用作者提供的链接进入游戏",
  robots:{index:false,follow:false,noarchive:true},referrer:"no-referrer"
};

export default async function Share(){
  return <SharedPlay user={await currentUser()}/>;
}
