import "server-only"
import { readFileSync } from "node:fs"
import { currentViewer } from "./session"

/**
 * Calls to finance-api, the ledger's only writer, over the internal Docker network.
 * The bearer token is a Docker secret shared by both containers.
 */

export type ApiResult<T> = { ok: true; data: T } | { ok: false; status: number; error: string }

function token(): string | undefined {
  const file = process.env.FINANCE_API_TOKEN_FILE?.trim()
  if (!file) return undefined
  try {
    return readFileSync(/*turbopackIgnore: true*/ file, "utf8").trim()
  } catch {
    return undefined
  }
}

/** Every call carries the signed-in viewer; finance-api checks they may edit what they change. */
export async function financeApi<T>(route: string, body: Record<string, unknown>, timeout?: number): Promise<ApiResult<T>> {
  let viewer
  try {
    viewer = await currentViewer()
  } catch {
    return { ok: false, status: 401, error: "Not signed in." }
  }
  return post(route, { ...body, subject: viewer.subject, auth_off: viewer.authOff || undefined }, timeout)
}

/** Signing in and using a one-time code: the calls made before anyone is signed in. */
export async function signInApi<T>(route: "/login/sign-in" | "/login/sign-out" | "/login/look-up" | "/login/accept", body: Record<string, string | undefined>): Promise<ApiResult<T>> {
  return post(route, body)
}

async function post<T>(route: string, body: Record<string, unknown>, timeout = 30_000): Promise<ApiResult<T>> {
  const base = process.env.FINANCE_API_URL?.trim()
  const secret = token()
  if (!base || !secret) return { ok: false, status: 503, error: "Editing is not configured (finance-api URL or token missing)." }
  try {
    const response = await fetch(new URL(route, base), {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${secret}` },
      body: JSON.stringify(body),
      cache: "no-store",
      signal: AbortSignal.timeout(timeout),
    })
    const data = (await response.json().catch(() => ({}))) as T & { error?: string }
    if (!response.ok) return { ok: false, status: response.status, error: data.error ?? `finance-api returned ${response.status}` }
    return { ok: true, data }
  } catch {
    return { ok: false, status: 503, error: "finance-api is unreachable; try again." }
  }
}
