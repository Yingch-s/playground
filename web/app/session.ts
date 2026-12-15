import {cookies} from "next/headers";
import {redirect} from "next/navigation";

export type User = {
  id: string;
  email: string;
  display_name: string;
  role: "creator" | "maintainer";
};
export type Workspace = {user: User; draft: {prompt: string; updated_at: string} | null};
export type Overview = {user: User; stats: {accounts: number; published: number; versions: number}};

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

export async function protectedData(page: "create"): Promise<Workspace>;
export async function protectedData(page: "admin"): Promise<Overview>;
export async function protectedData(page: "create" | "admin") {
  const response = await privateGet(page === "create" ? "create" : "admin/overview")
    .catch(() => undefined);
  if (response === undefined) redirect("/?notice=offline");
  if (!response || response.status === 401) redirect("/?auth=" + page);
  if (response.status === 403) redirect("/?notice=denied");
  if (!response.ok) redirect("/?notice=offline");
  return response.json();
}
