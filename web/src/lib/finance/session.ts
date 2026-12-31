import "server-only"
import { cache } from "react"
import { headers } from "next/headers"
import { AuthConfigError, authConfigFromEnv, authentikSignOutUrl, verifyRequest, type AuthConfig } from "./auth"
import { sessionOwner } from "./sessions"

export type CurrentUser = { subject?: string; name: string }

function gateConfig(): AuthConfig {
  try {
    return authConfigFromEnv()
  } catch (error) {
    throw new Error(error instanceof AuthConfigError ? "Authentication is not configured" : String(error))
  }
}

/** Once per page: the proxy already checked, but pages and Server Actions must not rely on it alone. */
const check = cache(async () => verifyRequest(await headers(), gateConfig(), sessionOwner))

/** The signed-in viewer for scoping reads (see scope.ts). With auth explicitly off (local dev only) the actor is "local". */
export async function currentViewer(): Promise<{ subject?: string; authOff: boolean; name: string }> {
  const result = await check()
  if (!result.ok) throw new Error("Not authorized")
  return { subject: result.subject, authOff: gateConfig().mode === "off", name: result.username ?? result.subject ?? "local" }
}

export async function currentUser(): Promise<CurrentUser> {
  const { subject, name } = await currentViewer()
  return { subject, name }
}

/** How people sign in: with a password, through Authentik, or not at all (local dev only). */
export function signInMode(): AuthConfig["mode"] {
  return gateConfig().mode
}

/** Where Sign out leads with Authentik: its sign-out for this app, on the app's own address (docs/deployment.md), or for everything. */
export function authentikSignOut(everything: boolean): string {
  const config = gateConfig()
  return everything && config.mode === "authentik" ? authentikSignOutUrl(config.issuer) : "/outpost.goauthentik.io/sign_out"
}

/** Whether people sign in here with a password, rather than through Authentik. */
export function passwordSignIn(): boolean {
  return signInMode() === "password"
}

/** A page anyone may open (sign-in, an invite, the connection guide), seen by someone who isn't signed in. */
export async function signedOut(): Promise<boolean> {
  return passwordSignIn() && !(await check()).ok
}
