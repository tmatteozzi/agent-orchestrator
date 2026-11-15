import { cache } from "react";
import { cookies } from "next/headers";
import { connection } from "next/server";
import { ApiUnavailableError, apiFetch } from "@/lib/api";

export const SESSION_COOKIE = "session";

export type User = { id: string; email: string; created_at: string };

export async function getSessionToken(): Promise<string | undefined> {
  return (await cookies()).get(SESSION_COOKIE)?.value || undefined;
}

// Per-request dedupe only (React cache); never cached across requests.
// If the backend is down we report `unavailable` instead of throwing, so the
// guard can redirect to the login page with a clear message.
export const getSession = cache(
  async (): Promise<{ user: User | null; unavailable: boolean }> => {
    const token = await getSessionToken();
    if (!token) return { user: null, unavailable: false };
    // Node's fetch calls Date.now() while reading the body; keep it request-time.
    await connection();
    try {
      const res = await apiFetch("/auth/me", { token });
      if (!res.ok) return { user: null, unavailable: false };
      return { user: (await res.json()) as User, unavailable: false };
    } catch (e) {
      if (e instanceof ApiUnavailableError) return { user: null, unavailable: true };
      throw e;
    }
  },
);

export async function getCurrentUser(): Promise<User | null> {
  return (await getSession()).user;
}
