import { ApiUnavailableError, UNAVAILABLE_ERROR, apiFetch, getErrorDetail } from "@/lib/api";
import { getSessionToken } from "@/lib/session";

// No `dynamic` export: it's rejected under cacheComponents, and POST handlers are never cached.
/** Streams the backend's NDJSON run events straight through to the browser. */
export async function POST(request: Request) {
  const token = await getSessionToken();
  if (!token) return Response.json({ detail: "No autenticado" }, { status: 401 });

  let res: Response;
  try {
    res = await apiFetch("/orchestrator/run", {
      method: "POST",
      token,
      body: await request.text(),
      headers: { Accept: "application/x-ndjson" },
      signal: request.signal,
    });
  } catch (e) {
    if (e instanceof ApiUnavailableError) {
      return Response.json({ detail: UNAVAILABLE_ERROR }, { status: 503 });
    }
    throw e;
  }
  if (!res.ok) {
    return Response.json({ detail: await getErrorDetail(res) }, { status: res.status });
  }
  return new Response(res.body, {
    headers: {
      "Content-Type": "application/x-ndjson",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
