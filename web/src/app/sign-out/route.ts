import { sessionCookie, sessionToken } from "@/lib/finance/auth"
import { isHttps } from "@/lib/finance/connection"
import { signInApi } from "@/lib/finance/finance-api"
import { signInMode } from "@/lib/finance/session"

/** Where Authentik forward auth ends its session for this app, on the app's own address (docs/deployment.md). */
const AUTHENTIK_SIGN_OUT = "/outpost.goauthentik.io/sign_out"

/**
 * Ends this device's session. A plain form post, so the sign-in page loads in full and nothing of the app stays on
 * screen. Another site can't do it: its requests come without the cookie (SameSite), and then nothing changes.
 */
export async function POST(request: Request): Promise<Response> {
  const mode = signInMode()
  if (mode === "authentik") return new Response(null, { status: 303, headers: { Location: AUTHENTIK_SIGN_OUT } })
  if (mode !== "password") return new Response("Not found.", { status: 404 })
  const token = sessionToken(request.headers)
  if (token) {
    const result = await signInApi("/login/sign-out", { token })
    // The session would live on, so don't pretend.
    if (!result.ok) return new Response("Couldn't sign out: the server didn't answer. Go back and try again.", { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" } })
  }
  const secure = isHttps(request.headers)
  const headers = new Headers({ Location: "/sign-in" })
  if (token) headers.append("Set-Cookie", `${sessionCookie(secure)}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax${secure ? "; Secure" : ""}`)
  return new Response(null, { status: 303, headers })
}
