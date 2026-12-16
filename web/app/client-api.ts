export class RequestError extends Error {
  constructor(message: string, public status: number) {super(message);}
}

let account="";
export function bindAccount(id:string){account=id;}

export async function send<T>(path: string, payload: object, method = "POST"): Promise<T> {
  const response = await fetch("/api/" + path, {
    method, credentials: "same-origin", cache: "no-store",
    headers: {...(account?{"X-Playground-Account":account}:{}),"Content-Type": payload instanceof Blob ? payload.type : "application/json", "X-Playground-Request": "1"},
    body: method === "GET" ? undefined : payload instanceof Blob ? payload : JSON.stringify(payload),
  });
  const result = response.status === 204 ? null : await response.json();
  if (!response.ok) throw new RequestError(typeof result?.detail === "string" ? result.detail : "请检查提交的内容。", response.status);
  return result;
}

export function errorMessage(err: unknown) {
  return err instanceof RequestError ? err.message : "暂时无法连接服务，请稍后重试。";
}
