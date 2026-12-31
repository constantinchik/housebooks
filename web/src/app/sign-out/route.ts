import { sessionCookie, sessionToken } from "@/lib/finance/auth"
import { isHttps } from "@/lib/finance/connection"
import { signInApi } from "@/lib/finance/finance-api"
import { readAuthentikSignOut } from "@/lib/finance/household"
import { withLedger } from "@/lib/finance/ledger"
import { authentikSignOut, signInMode } from "@/lib/finance/session"

const failed = () => new Response("Couldn't sign out: the server didn't answer. Go back and try again.", { status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" } })

/**
 * Ends this device's session. A plain form post, so the sign-in page loads in full and nothing of the app stays on
 * screen. Another site can't do it: its requests come without the cookie (SameSite), and then nothing changes.
 */
export async function POST(request: Request): Promise<Response> {
  const mode = signInMode()
  if (mode === "authentik") {
    try {
      return new Response(null, { status: 303, headers: { Location: authentikSignOut(await withLedger(readAuthentikSignOut)) } })
    } catch {
      return failed() // whether to leave Authentik too isn't known
    }
  }
  if (mode !== "password") return new Response("Not found.", { status: 404 })
  const token = sessionToken(request.headers)
  if (token) {
    const result = await signInApi("/login/sign-out", { token })
    // The session would live on, so don't pretend.
    if (!result.ok) return failed()
  }
  const secure = isHttps(request.headers)
  const headers = new Headers({ Location: "/sign-in" })
  if (token) headers.append("Set-Cookie", `${sessionCookie(secure)}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax${secure ? "; Secure" : ""}`)
  return new Response(null, { status: 303, headers })
}
