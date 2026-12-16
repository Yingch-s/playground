import {notFound} from "next/navigation";
import {portfolio} from "../../catalog";
import {currentUser} from "../../session";
import {Playground} from "../../playground";

export const metadata={title:"创作者作品集 · Playground"};
export default async function CreatorPage({params}:{params:Promise<{id:string}>}){
  const {id}=await params;
  const [profile,user]=await Promise.all([portfolio(id), currentUser()]);
  if(!profile)notFound();
  return <Playground games={profile.games} creator={profile.creator} initialUser={user}/>;
}
