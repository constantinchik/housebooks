import type { NextRequest } from "next/server"
import { NextResponse } from "next/server"
import { AuthConfigError, authConfigFromEnv, hostAllowed, verifyRequest, type AuthConfig } from "@/lib/finance/auth"
import { originOf } from "@/lib/finance/connection"
import { sessionOwner } from "@/lib/finance/sessions"

/** Every request (pages, data, static assets) passes this gate first. */
export const config = { matcher: "/:path*" }

/** With password sign-in: what someone needs before they are signed in. None of it holds anyone's data. */
const OPEN_PAGES = new Set(["/sign-in", "/join", "/connection", "/sign-out", "/favicon.svg"])
const OPEN_FILES = process.env.NODE_ENV === "production" ? "/_next/static/" : "/_next/"

let cached: AuthConfig | AuthConfigError | undefined

function gate(): AuthConfig | AuthConfigError {
  if (cached === undefined) {
    try {
      cached = authConfigFromEnv()
    } catch (error) {
      cached = error instanceof AuthConfigError ? error : new AuthConfigError(String(error))
    }
  }
  return cached
}

function refuse(status: number, message: string): Response {
  return new Response(message, {
    status,
    headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "private, no-store", "X-Robots-Tag": "noindex, nofollow" },
  })
}

export async function proxy(request: NextRequest) {
  const auth = gate()
  if (auth instanceof AuthConfigError) {
    console.error(`[finance] authentication is misconfigured: ${auth.message}`)
    return refuse(503, "Authentication is not configured.")
  }
  const { pathname, search } = request.nextUrl
  if (auth.mode === "password" && hostAllowed(request.headers, auth) && (OPEN_PAGES.has(pathname) || pathname.startsWith(OPEN_FILES))) return NextResponse.next()
  let result
  try {
    result = await verifyRequest(request.headers, auth, sessionOwner)
  } catch {
    return refuse(503, "The ledger database is unreachable. Check finance-db.")
  }
  if (result.ok) return NextResponse.next()
  // A page opened by a person leads to the sign-in; anything else, such as a link followed inside the app, is refused,
  // and Next then opens that page in full.
  if (auth.mode === "password" && result.status === 401 && request.method === "GET" && request.headers.get("accept")?.includes("text/html")) {
    const to = new URL("/sign-in", originOf(request.headers))
    if (pathname !== "/") to.searchParams.set("next", pathname + search)
    return NextResponse.redirect(to)
  }
  return refuse(result.status, "Not authorized.")
}
