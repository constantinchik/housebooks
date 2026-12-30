/** How this request reached the app, for the cookie and for the warning about unprotected connections. */

type Headers_ = Pick<Headers, "get">

/**
 * - https: encrypted up to the reverse proxy
 * - computer: on this computer only
 * - vpn: plain HTTP, but inside Tailscale, which encrypts it
 * - open: plain HTTP over a network, where others can read passwords and finances
 */
export type Connection = "https" | "computer" | "vpn" | "open"

/** Next fills in x-forwarded-proto when no proxy did. A client that lies about it only spoils its own cookie. */
export function isHttps(headers: Headers_): boolean {
  return headers.get("x-forwarded-proto")?.split(",")[0].trim().toLowerCase() === "https"
}

export function hostOf(headers: Headers_): string {
  return headers.get("host")?.trim().toLowerCase() ?? ""
}

export function originOf(headers: Headers_): string {
  return `${isHttps(headers) ? "https" : "http"}://${hostOf(headers) || "localhost"}`
}

export function connectionOf(headers: Headers_): Connection {
  if (isHttps(headers)) return "https"
  const name = hostOf(headers).replace(/:\d+$/, "")
  if (name === "localhost" || name.endsWith(".localhost") || /^127(\.\d{1,3}){3}$/.test(name) || name === "[::1]") return "computer"
  const parts = /^100\.(\d{1,3})\.\d{1,3}\.\d{1,3}$/.exec(name)
  if (name.endsWith(".ts.net") || name.startsWith("[fd7a:115c:a1e0:") || (parts && Number(parts[1]) >= 64 && Number(parts[1]) <= 127)) return "vpn"
  return "open"
}

/** Why Google's sign-in can't come back to the address the app is opened by; null when it can. */
export function googleProblem(headers: Headers_): string | null {
  const name = hostOf(headers).replace(/:\d+$/, "")
  if (!isHttps(headers)) return connectionOf(headers) === "computer" ? null : "Google only works with an address that starts with https://, or on the computer itself (http://localhost). Set up Tailscale or your own domain first, then open this page there."
  const plain = !name.includes(".") || /^[\d.]+$|^\[|\.(local|lan|home|internal|localdomain|home\.arpa)$/.test(name)
  return plain && !/^localhost$/.test(name) ? "Google only accepts a public domain name, not a home network name or a number. Set up Tailscale or your own domain first, then open this page there." : null
}

/** Where to go after signing in: a path of this app, never another site. */
export function insidePath(value: unknown): string {
  if (typeof value !== "string" || !value.startsWith("/") || /[\\\u0000-\u001f]/.test(value)) return "/"
  const url = new URL(value, "http://inside.invalid")
  return url.origin === "http://inside.invalid" && url.pathname !== "/sign-in" && !url.pathname.startsWith("//") ? url.pathname + url.search : "/"
}
