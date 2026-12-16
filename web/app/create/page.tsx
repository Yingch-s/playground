import {creationPath} from "../destination";
import { Playground } from "../playground";
import { protectedData } from "../session";
import { Studio } from "../studio";
import { JobView, Library } from "../job";

export const metadata = {title: "创作 · Playground"};

export default async function CreatePage({searchParams}: {searchParams: Promise<{job?:string;library?:string;suggest?:string}>}) {
  const {job, library, suggest} = await searchParams;
  const {user, draft} = await protectedData(library==="1"?"/create?library=1":creationPath(job,suggest));
  return <Playground games={[]} initialUser={user} area={library==="1"?"library":"create"}>
    {process.env.PLAYGROUND_WALKTHROUGH==="1"&&<div className="walkthrough">
      离线演练 · 策划、代码和修复使用固定回包，按文档示例输入。试玩、审核和存储使用本地服务。
    </div>}
    {library==="1" ? <Library/> : typeof job==="string" && /^[a-f0-9-]{36}$/.test(job)
      ? <JobView id={job}/> : <Studio draft={draft}/>}
  </Playground>;
}
