import {backend, sessionCookie} from "../../session";

const allowed: Record<string, string> = {
  "auth/login": "POST",
  "auth/register": "POST",
  "auth/logout": "POST",
  "auth/me": "GET",
  "create": "GET",
  "create/draft": "PUT",
  "admin/overview": "GET",
  "assets": "POST",
  "reports": "POST",
  "play/events": "POST",
  "audience": "POST",
  "admin/feature": "POST",
  "shares/manage": "POST",
  "shares/resolve": "POST",
  "admin/desk": "GET",
  "admin/inspect": "POST",
  "admin/candidate": "POST",
  "admin/actions": "POST",
  "admin/retry": "POST",
  "admin/role": "POST",
  "admin/reviews": "GET",
  "quota": "GET",
  "admin/budget": "GET",
  "admin/statement": "POST",
  "admin/limits": "POST",
  "admin/policy": "POST",
  "profile": "PUT",
  "inbox": "GET",
};

const noStore = {"Cache-Control": "private, no-store"};
function error(status: number, detail: string) {
  return Response.json({detail}, {status, headers: noStore});
}

async function proxy(request: Request, {params}: {params: Promise<{path: string[]}>}) {
  const path = (await params).path.join("/");
  const jobs = (request.method === "GET" && /^jobs(?:\/[a-f0-9-]{36}(?:\/cover)?)?$/.test(path))
    || (request.method === "POST" && (
      /^jobs(?:\/[a-f0-9-]{36}\/(?:preview|publish|review|cancel))?$/.test(path) ||
      /^reviews\/[a-f0-9-]{36}\/withdraw$/.test(path) ||
      /^inbox\/[a-f0-9-]{36}\/read$/.test(path) ||
      /^admin\/reviews\/[a-f0-9-]{36}\/(?:preview|decision)$/.test(path)));
  if (!jobs && allowed[path] !== request.method) return error(404, "接口不存在。");

  const headers = new Headers();
  const cookie = await sessionCookie();
  if (cookie) headers.set("Cookie", cookie);
  let body: ArrayBuffer | undefined;
  if (request.method !== "GET") {
    const origin = request.headers.get("origin");
    if (!origin || !URL.canParse(origin) || new URL(origin).host !== request.headers.get("host") ||
        request.headers.get("x-playground-request") !== "1") {
      return error(403, "请从 Playground 页面重新提交。");
    }
    const length = Number(request.headers.get("content-length"));
    const upload = path === "assets";
    if (!(length > 0 && length <= (upload ? 5 * 1024 * 1024 : 8192))) return error(413, "请检查提交内容的长度。");
    headers.set("Origin", origin);
    headers.set("Content-Type", upload ? request.headers.get("content-type") ?? "" : "application/json");
    headers.set("X-Playground-Request", "1");
    body = await request.arrayBuffer();
    if (body.byteLength !== length) return error(400, "数据不完整，请重新提交。");
  }
  try {
    const response = await fetch(backend + "/api/" + path, {
      method: request.method, body, headers, cache: "no-store", redirect: "error",
      signal: AbortSignal.timeout(10000),
    });
    const output = new Headers(noStore);
    output.set("Content-Type", response.ok&&path.endsWith("/cover")?"image/webp":"application/json");
    output.set("X-Content-Type-Options","nosniff");
    const cookieHeader = response.headers.get("set-cookie");
    if (cookieHeader) output.set("Set-Cookie", cookieHeader);
    return new Response(response.status === 204 ? null : response.body,
      {status: response.status, headers: output});
  } catch {
    return error(503, "服务暂时不可用，请稍后重试。");
  }
}

export {proxy as GET, proxy as POST, proxy as PUT};
