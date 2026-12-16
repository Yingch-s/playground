import {send as request,RequestError} from "../../web/app/client-api";
export {RequestError,errorMessage} from "../../web/app/client-api";

export function lockScreen(){
  const path=location.pathname.slice(1);
  if(path==="login")return;
  document.getElementById("root")!.hidden=true;
  location.replace("/login?next="+encodeURIComponent(path));
}

export async function send<T>(path:string,payload:object,method="POST"):Promise<T>{
  try{return await request<T>(path,payload,method);}
  catch(e){
    if(e instanceof RequestError&&e.status===401&&path!=="admin/auth/login")lockScreen();
    throw e;
  }
}
