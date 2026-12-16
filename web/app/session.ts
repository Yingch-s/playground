import {cookies} from "next/headers";
import {signInPath} from "./destination";
import {redirect} from "next/navigation";

export type User = {
  id: string;
  email: string;
  display_name: string;
  avatar:number;
  portfolio_enabled:boolean;
  portfolio_id:string;
  role: "creator" | "maintainer";
};
export type Workspace = {user: User; draft: {prompt: string; updated_at: string} | null};

export const backend = process.env.INTERNAL_API ?? "http://127.0.0.1:3410";

export async function sessionCookie() {
  const token = (await cookies()).get("pg_session")?.value;
  return token && /^[A-Za-z0-9_-]{43}$/.test(token) ? "pg_session=" + token : "";
}

async function privateGet(path: string) {
  const cookie = await sessionCookie();
  if (!cookie) return null;
  return fetch(backend + "/api/" + path, {
    headers: {cookie}, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(5000),
  });
}

export async function currentUser(): Promise<User | null> {
  try {
    const response = await privateGet("auth/me");
    return response?.ok ? (await response.json()).user : null;
  } catch {
    return null;
  }
}

export async function protectedData(target="/create"):Promise<Workspace> {
  const response = await privateGet("create").catch(() => undefined);
  if (response === undefined) redirect("/?notice=offline");
  if (!response || [401,403].includes(response.status)) redirect(signInPath(target));
  if (!response.ok) redirect("/?notice=offline");
  return response.json();
}
