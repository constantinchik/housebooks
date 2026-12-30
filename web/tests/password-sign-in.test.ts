import { createHash } from "node:crypto"
import { NextRequest } from "next/server"
import { afterEach, describe, expect, it, vi } from "vitest"
import { AuthConfigError, authConfigFromEnv, verifyRequest, type AuthConfig, type SessionLookup } from "@/lib/finance/auth"
import { connectionOf, insidePath, originOf } from "@/lib/finance/connection"

const TOKEN = "t".repeat(43)
const OWNER = { subject: "login:P0001", username: "alex" }
const lookup: SessionLookup = async (hash) => (hash === createHash("sha256").update(TOKEN).digest("hex") ? OWNER : null)
const OPEN: AuthConfig = { mode: "password", allowedHosts: [] }
const headers = (values: Record<string, string>) => new Headers({ host: "home.test", ...values })

describe("a password session", () => {
  it("is found by the cookie's token", async () => {
    expect(await verifyRequest(headers({ cookie: `a=b; housebooks=${TOKEN}` }), OPEN, lookup)).toEqual({ ok: true, ...OWNER })
    expect(await verifyRequest(headers({ "x-forwarded-proto": "https", cookie: `__Host-housebooks=${TOKEN}` }), OPEN, lookup)).toEqual({ ok: true, ...OWNER })
  })

  it.each([
    ["no cookie", {}],
    ["another token", { cookie: `housebooks=${"x".repeat(43)}` }],
    ["a malformed token", { cookie: "housebooks=' OR 1=1" }],
    ["a plain cookie over HTTPS, which anything on the network could have set", { "x-forwarded-proto": "https", cookie: `housebooks=${TOKEN}` }],
    ["an Authentik header", { "x-authentik-jwt": TOKEN }],
  ] as [string, Record<string, string>][])("refuses %s", async (_label, values) => {
    expect(await verifyRequest(headers(values), OPEN, lookup)).toMatchObject({ ok: false, status: 401 })
  })

  it("serves only the listed hosts when there is a list", async () => {
    const config: AuthConfig = { mode: "password", allowedHosts: ["home.test"] }
    const cookie = `housebooks=${TOKEN}`
    expect(await verifyRequest(headers({ cookie }), config, lookup)).toMatchObject({ ok: true })
    expect(await verifyRequest(headers({ cookie, host: "evil.test" }), config, lookup)).toMatchObject({ ok: false, status: 421 })
  })

  it("is chosen only on purpose", () => {
    expect(authConfigFromEnv({ FINANCE_AUTH: "password", NODE_ENV: "production" })).toEqual(OPEN)
    expect(() => authConfigFromEnv({ NODE_ENV: "production" })).toThrow(AuthConfigError)
  })
})

describe("the gate", () => {
  afterEach(() => { vi.unstubAllEnvs(); vi.resetModules() })

  async function visit(path: string, init: { accept?: string; method?: string } = {}) {
    vi.stubEnv("FINANCE_AUTH", "password")
    vi.stubEnv("NODE_ENV", "production")
    vi.resetModules()
    const { proxy } = await import("@/proxy")
    return proxy(new NextRequest(`http://0.0.0.0:3000${path}`, { method: init.method, headers: { host: "home.test:4311", accept: init.accept ?? "text/html,*/*" } }))
  }

  it("leads a person to the sign-in and back", async () => {
    const response = await visit("/transactions?type=spending")
    expect(response.headers.get("location")).toBe("http://home.test:4311/sign-in?next=%2Ftransactions%3Ftype%3Dspending")
  })

  it.each(["/api/quotes", "/statements/1/file", "/_next/image?url=%2Fapi%2Fgroup-photo%2F1", "/sign-in/../api/quotes", "/brands/x.webp"])("refuses %s", async (path) => {
    expect((await visit(path, { accept: "*/*" })).status).toBe(401)
  })

  it("refuses a change", async () => {
    expect((await visit("/transactions", { method: "POST" })).status).toBe(401)
  })

  it.each(["/sign-in", "/join?code=x", "/connection", "/favicon.svg", "/_next/static/chunks/a.js"])("opens %s", async (path) => {
    expect((await visit(path)).headers.get("x-middleware-next")).toBe("1")
  })
})

describe("the connection", () => {
  it.each([
    ["localhost:4311", "computer"], ["127.0.0.1:4311", "computer"], ["[::1]:4311", "computer"],
    ["100.101.102.103:4311", "vpn"], ["home.tail1234.ts.net:4311", "vpn"], ["[fd7a:115c:a1e0::1]:4311", "vpn"],
    ["192.168.1.20:4311", "open"], ["100.20.1.1", "open"], ["home.local:4311", "open"], ["localhost.example.com", "open"], ["", "open"],
  ])("%s over plain HTTP is %s", (host, kind) => {
    expect(connectionOf(new Headers({ host }))).toBe(kind)
  })

  it("is encrypted behind an HTTPS proxy", () => {
    const behind = new Headers({ host: "home.test", "x-forwarded-proto": "https" })
    expect(connectionOf(behind)).toBe("https")
    expect(originOf(behind)).toBe("https://home.test")
    expect(originOf(new Headers({ host: "192.168.1.20:4311" }))).toBe("http://192.168.1.20:4311")
  })
})

describe("where a sign-in leads", () => {
  it.each([["/transactions?a=1", "/transactions?a=1"], ["//evil.test", "/"], ["/\\evil.test", "/"], ["https://evil.test", "/"], ["/\t/evil.test", "/"], ["/.//evil.test", "/"], ["/sign-in?next=/", "/"], [undefined, "/"], [["/a"], "/"]])("%s → %s", (given, to) => {
    expect(insidePath(given)).toBe(to)
  })
})
