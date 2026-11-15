import { NextResponse, type NextRequest } from "next/server";
import { SESSION_COOKIE } from "@/lib/session";

// Clears an invalid/expired session cookie and sends the user to /login.
// Needed because the proxy bounces /login -> /dashboard while a cookie exists.
export function GET(request: NextRequest) {
  const url = new URL("/login", request.url);
  const error = request.nextUrl.searchParams.get("error");
  if (error) url.searchParams.set("error", error);
  const response = NextResponse.redirect(url);
  response.cookies.delete(SESSION_COOKIE);
  return response;
}
