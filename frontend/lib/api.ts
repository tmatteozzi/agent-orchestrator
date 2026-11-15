// Server-only helper (the `server-only` package isn't installed). Only import
// this from Server Components, Server Functions, route handlers or the proxy.

const API_URL = process.env.API_URL ?? "http://localhost:8000";

export const GENERIC_ERROR = "Ocurrió un error, intentá de nuevo";
export const UNAVAILABLE_ERROR = "No se pudo conectar con el servidor";

/** Thrown when the backend can't be reached (network failure). */
export class ApiUnavailableError extends Error {
  constructor() {
    super(UNAVAILABLE_ERROR);
    this.name = "ApiUnavailableError";
  }
}

export async function apiFetch(
  path: string,
  init: RequestInit & { token?: string } = {},
): Promise<Response> {
  const { token, headers, ...rest } = init;
  try {
    return await fetch(API_URL + path, {
      cache: "no-store",
      ...rest,
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...headers,
      },
    });
  } catch {
    throw new ApiUnavailableError();
  }
}

/** Extracts the `detail` string from an error response. */
export async function getErrorDetail(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body?.detail === "string" && body.detail) return body.detail;
  } catch {}
  return GENERIC_ERROR;
}
