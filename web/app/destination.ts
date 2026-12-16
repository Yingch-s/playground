// Rebuild a destination from known fields. No caller-supplied path or host is accepted.
export function creationPath(job?:string|null,suggest?:string|null){
  if(typeof job!=="string"||!/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(job))return "/create";
  const edit=typeof suggest==="string"&&/^[a-z_]{1,30}$/.test(suggest)?"&suggest="+suggest+"#change":"";
  return "/create?job="+job+edit;
}

export function signInPath(target:string){
  const url=new URL(target,"https://playground.invalid");
  if(url.pathname!=="/create")return "/?auth=login";
  if(url.searchParams.get("library")==="1")return "/?auth=library";
  const next=creationPath(url.searchParams.get("job"),url.searchParams.get("suggest"));
  return "/?auth=create"+(next.includes("?")?"&"+next.split("?")[1]:"");
}
