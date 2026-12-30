import { SignJWT, generateKeyPair } from "jose"
import { describe, expect, it } from "vitest"
import { AuthConfigError, authConfigFromEnv, verifyRequest, type AuthConfig } from "@/lib/finance/auth"

const ISSUER = "https://auth.example.test/application/o/finance/"
const AUDIENCE = "finance-client-id"
const OWNER = "00000000-0000-4000-8000-000000000001"
const SECRET = "s".repeat(64)
const KEY = new TextEncoder().encode(SECRET)
const CONFIG: AuthConfig = {
  mode: "authentik",
  secret: KEY,
  issuer: ISSUER,
  audience: AUDIENCE,
  allowedHosts: ["finance.example.test"],
}

type Overrides = { sub?: string; iss?: string; aud?: string; exp?: number | string; key?: Uint8Array }

async function token(overrides: Overrides = {}) {
  return new SignJWT({ preferred_username: "owner" })
    .setProtectedHeader({ alg: "HS256" })
    .setIssuer(overrides.iss ?? ISSUER)
    .setAudience(overrides.aud ?? AUDIENCE)
    .setSubject(overrides.sub ?? OWNER)
    .setIssuedAt()
    .setExpirationTime(overrides.exp ?? "5m")
    .sign(overrides.key ?? KEY)
}

function headers(values: Record<string, string>): Headers {
  return new Headers({ host: "finance.example.test", ...values })
}

function unsigned(alg: string): string {
  const part = (value: object) => Buffer.from(JSON.stringify(value)).toString("base64url")
  return `${part({ alg })}.${part({ iss: ISSUER, aud: AUDIENCE, sub: OWNER, exp: Math.floor(Date.now() / 1000) + 300 })}.`
}

describe("verifyRequest", () => {
  it("accepts the owner's valid token", async () => {
    expect(await verifyRequest(headers({ "x-authentik-jwt": await token() }), CONFIG)).toEqual({ ok: true, subject: OWNER, username: "owner" })
  })

  it("accepts anyone Authentik let in; the ledger decides what they see", async () => {
    expect(await verifyRequest(headers({ "x-authentik-jwt": await token({ sub: "member-uuid" }) }), CONFIG)).toEqual({ ok: true, subject: "member-uuid", username: "owner" })
  })

  it.each<[string, () => Promise<Headers>, number]>([
    ["missing token", async () => headers({}), 401],
    ["unknown host", async () => new Headers({ host: "evil.example.test", "x-authentik-jwt": await token() }), 421],
    ["missing host", async () => new Headers({ "x-authentik-jwt": await token() }), 421],
    ["wrong secret", async () => headers({ "x-authentik-jwt": await token({ key: new TextEncoder().encode("x".repeat(64)) }) }), 401],
    ["wrong issuer", async () => headers({ "x-authentik-jwt": await token({ iss: "https://auth.example.test/application/o/other/" }) }), 401],
    ["wrong audience", async () => headers({ "x-authentik-jwt": await token({ aud: "other-client" }) }), 401],
    ["expired", async () => headers({ "x-authentik-jwt": await token({ exp: Math.floor(Date.now() / 1000) - 120 }) }), 401],
    ["a name kept for password sign-ins", async () => headers({ "x-authentik-jwt": await token({ sub: "login:P0001" }) }), 401],
    ["garbage token", async () => headers({ "x-authentik-jwt": "not.a.jwt" }), 401],
    ["unsigned token", async () => headers({ "x-authentik-jwt": unsigned("none") }), 401],
    ["plain identity headers only", async () => headers({ "x-authentik-username": "alex", "x-authentik-uid": OWNER }), 401],
  ])("refuses %s", async (_label, build, status) => {
    const result = await verifyRequest(await build(), CONFIG)
    expect(result.ok).toBe(false)
    expect(result.ok ? undefined : result.status).toBe(status)
  })

  it("refuses an asymmetric token even if otherwise valid", async () => {
    const { privateKey } = await generateKeyPair("RS256")
    const rs = await new SignJWT({}).setProtectedHeader({ alg: "RS256" }).setIssuer(ISSUER).setAudience(AUDIENCE).setSubject(OWNER).setExpirationTime("5m").sign(privateKey)
    expect(await verifyRequest(headers({ "x-authentik-jwt": rs }), CONFIG)).toMatchObject({ ok: false, status: 401 })
  })

  it("lets everything through only when auth is explicitly off", async () => {
    expect(await verifyRequest(new Headers(), { mode: "off" })).toEqual({ ok: true })
  })
})

describe("authConfigFromEnv", () => {
  const full = {
    FINANCE_AUTH: "authentik",
    AUTHENTIK_CLIENT_SECRET_FILE: "/run/secrets/authentik_client_secret",
    AUTHENTIK_ISSUER: ISSUER,
    AUTHENTIK_AUDIENCE: AUDIENCE,
    FINANCE_ALLOWED_HOSTS: "Finance.Example.Test, ",
  }
  const read = (file: string) => {
    if (file !== full.AUTHENTIK_CLIENT_SECRET_FILE) throw new Error("ENOENT")
    return `${SECRET}\n`
  }

  it("reads the full configuration", () => {
    expect(authConfigFromEnv(full, read)).toEqual(CONFIG)
  })

  it("defaults to authentik and fails closed when anything is missing", () => {
    expect(() => authConfigFromEnv({}, read)).toThrow(AuthConfigError)
    for (const name of Object.keys(full).filter((key) => key !== "FINANCE_AUTH")) {
      expect(() => authConfigFromEnv({ ...full, [name]: " " }, read)).toThrow(AuthConfigError)
    }
  })

  it("fails closed on an unreadable or short secret", () => {
    expect(() => authConfigFromEnv({ ...full, AUTHENTIK_CLIENT_SECRET_FILE: "/missing" }, read)).toThrow("not readable")
    expect(() => authConfigFromEnv(full, () => "short")).toThrow("too short")
  })

  it("allows off only outside production", () => {
    expect(authConfigFromEnv({ FINANCE_AUTH: "off", NODE_ENV: "development" })).toEqual({ mode: "off" })
    expect(() => authConfigFromEnv({ FINANCE_AUTH: "off", NODE_ENV: "production" })).toThrow(AuthConfigError)
    expect(() => authConfigFromEnv({ FINANCE_AUTH: "basic" })).toThrow(AuthConfigError)
  })
})
