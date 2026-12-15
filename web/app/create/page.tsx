import { Playground } from "../playground";
import { protectedData } from "../session";
import { Studio } from "../studio";
import { JobView, Library } from "../job";

export const metadata = {title: "创作 · Playground"};

export default async function CreatePage({searchParams}: {searchParams: Promise<{job?:string;library?:string}>}) {
  const {user, draft} = await protectedData("create");
  const {job, library} = await searchParams;
  return <Playground games={[]} initialUser={user} area={library==="1"?"library":"create"}>
    {library==="1" ? <Library/> : typeof job==="string" && /^[a-f0-9-]{36}$/.test(job)
      ? <JobView id={job}/> : <Studio draft={draft}/>}
  </Playground>;
}
