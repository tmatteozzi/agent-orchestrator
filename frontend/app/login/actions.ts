"use server";

import { revalidatePath } from "next/cache";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import {
  ApiUnavailableError,
  UNAVAILABLE_ERROR,
  apiFetch,
  getErrorDetail,
} from "@/lib/api";
import { SESSION_COOKIE } from "@/lib/session";

function fail(message: string): never {
  redirect("/login?error=" + encodeURIComponent(message));
}

async function authenticate(
  path: "/auth/login" | "/auth/register",
  formData: FormData,
): Promise<never> {
  const email = String(formData.get("email") ?? "").trim();
  const password = String(formData.get("password") ?? "");
  if (!email || !email.includes("@")) fail("Ingresá un email válido");
  if (!password) fail("Ingresá una contraseña");

  let error: string | null = null;
  let session: { token: string; maxAge: number } | null = null;
  try {
    const res = await apiFetch(path, {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    if (res.ok) {
      const data = await res.json();
      session = { token: data.access_token, maxAge: data.expires_in };
    } else {
      error = await getErrorDetail(res);
    }
  } catch (e) {
    error = e instanceof ApiUnavailableError ? UNAVAILABLE_ERROR : "Ocurrió un error, intentá de nuevo";
  }
  if (!session) fail(error ?? "Ocurrió un error, intentá de nuevo");

  (await cookies()).set(SESSION_COOKIE, session.token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: session.maxAge,
  });

  revalidatePath("/", "layout");
  redirect("/dashboard");
}

export async function login(formData: FormData) {
  await authenticate("/auth/login", formData);
}

export async function signup(formData: FormData) {
  await authenticate("/auth/register", formData);
}
