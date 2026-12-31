import { readFileSync } from "node:fs"
import { createHash } from "node:crypto"
import { jwtVerify } from "jose"
import { isHttps } from "./connection"

/**
 * Request gate for the app, in one of two ways (FINANCE_AUTH):
 *
 * password: people sign in here. The browser keeps a random token in a cookie, and the database says whose session
 * it is (finance_session), so signing out and pausing count at once.
 *
 * authentik: a private reverse proxy runs Authentik forward auth and
 * passes `X-authentik-jwt` on every allowed request; this module verifies that token, so a
 * request that reaches the app any other way gets nothing. Plain identity headers
 * (X-authentik-username, …) are never trusted.
 *
 * Authentik decides who may open the app; the ledger decides what they see. A valid sign-in without an active
 * person in the ledger gets nothing but the "ask to join" page (row-level security, finance_viewer()).
 *
 * Authentik signs proxy-provider tokens with HS256 using the provider's client secret
 * (it resets proxy providers to no asymmetric signing key on every start), so the app
 * holds that secret, delivered as a Docker secret file.
 */

export type AuthConfig =
  | { mode: "off" }
  /** allowedHosts: served Host values; empty serves any. */
  | { mode: "password"; allowedHosts: string[] }
  | {
      mode: "authentik"
      /** The provider's client secret (HS256 key). */
      secret: Uint8Array
      issuer: string
      audience: string
      /** Exact Host header values served, e.g. "finance.example.dev". */
      allowedHosts: string[]
    }

type Env = Readonly<Record<string, string | undefined>>

export class AuthConfigError extends Error {}

export type AuthResult = { ok: true; subject?: string; username?: string } | { ok: false; status: 401 | 421; reason: string }

/** Who the session with this token hash belongs to (sessions.ts). */
export type SessionLookup = (tokenHash: string) => Promise<{ subject: string; username: string } | null>

/** The subject of a password sign-in is "login:<person id>" (schema 33); no other sign-in may use one. */
const LOGIN = "login:"

/** Over HTTPS a __Host- cookie, which nothing served over plain HTTP can set or overwrite. */
export const sessionCookie = (https: boolean) => (https ? "__Host-housebooks" : "housebooks")

export function sessionToken(headers: Headers): string | undefined {
  const name = `${sessionCookie(isHttps(headers))}=`
  const value = headers.get("cookie")?.split(";").map((part) => part.trim()).find((part) => part.startsWith(name))?.slice(name.length)
  return value && /^[\w-]{20,100}$/.test(value) ? value : undefined
}

function required(env: Env, name: string): string {
  const value = env[name]?.trim()
  if (!value) throw new AuthConfigError(`${name} is required when FINANCE_AUTH=authentik`)
  return value
}

function list(value: string): string[] {
  return value
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean)
}

/**
 * Read the gate from the environment. It fails closed: anything other than an explicit,
 * non-production `FINANCE_AUTH=off` or `password` requires the full Authentik configuration.
 */
export function authConfigFromEnv(env: Env = process.env, readSecret: (file: string) => string = (file) => readFileSync(file, "utf8")): AuthConfig {
  const mode = env.FINANCE_AUTH?.trim() || "authentik"
  if (mode === "off") {
    if (env.NODE_ENV === "production") throw new AuthConfigError("FINANCE_AUTH=off is refused in production")
    return { mode: "off" }
  }
  if (mode === "password") return { mode, allowedHosts: list(env.FINANCE_ALLOWED_HOSTS ?? "").map((host) => host.toLowerCase()) }
  if (mode !== "authentik") throw new AuthConfigError(`Unknown FINANCE_AUTH mode ${JSON.stringify(mode)}`)
  const secretFile = required(env, "AUTHENTIK_CLIENT_SECRET_FILE")
  let secret: string
  try {
    secret = readSecret(secretFile).trim()
  } catch {
    throw new AuthConfigError("AUTHENTIK_CLIENT_SECRET_FILE is not readable")
  }
  if (secret.length < 32) throw new AuthConfigError("Authentik client secret is missing or too short")
  const allowedHosts = list(required(env, "FINANCE_ALLOWED_HOSTS")).map((host) => host.toLowerCase())
  if (!allowedHosts.length) throw new AuthConfigError("FINANCE_ALLOWED_HOSTS is empty")
  return {
    mode: "authentik",
    secret: new TextEncoder().encode(secret),
    issuer: required(env, "AUTHENTIK_ISSUER"),
    audience: required(env, "AUTHENTIK_AUDIENCE"),
    allowedHosts,
  }
}

/** Where Authentik ends a person's whole session, and with it this app's. The issuer is under Authentik's own address. */
export function authentikSignOutUrl(issuer: string): string {
  const at = issuer.indexOf("/application/o/")
  return `${at < 0 ? new URL(issuer).origin : issuer.slice(0, at)}/flows/-/default/invalidation/`
}

export function hostAllowed(headers: Headers, config: AuthConfig): boolean {
  if (config.mode === "off" || (config.mode === "password" && !config.allowedHosts.length)) return true
  const host = headers.get("host")?.trim().toLowerCase()
  return Boolean(host && config.allowedHosts.includes(host))
}

export async function verifyRequest(headers: Headers, config: AuthConfig, lookup?: SessionLookup): Promise<AuthResult> {
  if (config.mode === "off") return { ok: true }
  if (!hostAllowed(headers, config)) return { ok: false, status: 421, reason: "Unknown host" }
  if (config.mode === "password") {
    const token = sessionToken(headers)
    const owner = token && lookup ? await lookup(createHash("sha256").update(token).digest("hex")) : null
    return owner ? { ok: true, ...owner } : { ok: false, status: 401, reason: "Not signed in" }
  }
  const token = headers.get("x-authentik-jwt")?.trim()
  if (!token) return { ok: false, status: 401, reason: "Missing Authentik token" }
  try {
    const { payload } = await jwtVerify(token, config.secret, {
      issuer: config.issuer,
      audience: config.audience,
      algorithms: ["HS256"],
      requiredClaims: ["exp", "sub"],
      clockTolerance: 30,
    })
    if (!payload.sub || payload.sub.startsWith(LOGIN)) return { ok: false, status: 401, reason: "Invalid Authentik token" }
    const username = typeof payload.preferred_username === "string" ? payload.preferred_username : undefined
    return { ok: true, subject: payload.sub, username }
  } catch {
    return { ok: false, status: 401, reason: "Invalid Authentik token" }
  }
}
