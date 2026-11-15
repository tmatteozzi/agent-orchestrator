"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { apiFetch } from "@/lib/api";
import { SESSION_COOKIE, getSessionToken } from "@/lib/session";

export async function signOut() {
  const token = await getSessionToken();
  // Best-effort: the backend logout is a stateless no-op.
  if (token) await apiFetch("/auth/logout", { method: "POST", token }).catch(() => {});
  (await cookies()).delete(SESSION_COOKIE);
  revalidatePath("/", "layout");
  redirect("/login");
}
