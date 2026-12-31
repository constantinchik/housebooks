import { afterEach, describe, expect, it, vi } from "vitest"

const state = vi.hoisted(() => ({ mode: "authentik", calls: [] as unknown[], everything: false as boolean | null }))
vi.mock("@/lib/finance/session", () => ({ signInMode: () => state.mode, authentikSignOut: (everything: boolean) => (everything ? authentikSignOutUrl("https://auth.example.test/application/o/books/") : "/outpost.goauthentik.io/sign_out") }))
vi.mock("@/lib/finance/household", () => ({ readAuthentikSignOut: async () => state.everything }))
vi.mock("@/lib/finance/ledger", () => ({ withLedger: async (read: () => unknown) => { if (state.everything === null) throw new Error("down"); return read() } }))
vi.mock("@/lib/finance/finance-api", () => ({ signInApi: async (...call: unknown[]) => { state.calls.push(call); return { ok: true } } }))

import { POST } from "@/app/sign-out/route"
import { authentikSignOutUrl } from "@/lib/finance/auth"

const TOKEN = "t".repeat(43)
const post = () => POST(new Request("http://home.test/sign-out", { method: "POST", headers: { cookie: `housebooks=${TOKEN}` } }))

describe("signing out", () => {
  afterEach(() => { state.calls = [] })

  it("goes to Authentik's sign-out when Authentik signs people in", async () => {
    state.mode = "authentik"
    const response = await post()
    expect([response.status, response.headers.get("location")]).toEqual([303, "/outpost.goauthentik.io/sign_out"])
    expect(state.calls).toEqual([])
  })
  it("ends the whole Authentik session when the admin chose that", async () => {
    Object.assign(state, { mode: "authentik", everything: true })
    expect((await post()).headers.get("location")).toBe("https://auth.example.test/flows/-/default/invalidation/")
    expect(authentikSignOutUrl("https://example.test/login/application/o/books/")).toBe("https://example.test/login/flows/-/default/invalidation/")
    expect(authentikSignOutUrl("https://auth.example.test/")).toBe("https://auth.example.test/flows/-/default/invalidation/")
  })
  it("doesn't pretend when the choice can't be read", async () => {
    Object.assign(state, { mode: "authentik", everything: null })
    expect((await post()).status).toBe(503)
  })
  it("ends the session here with password sign-in", async () => {
    state.mode = "password"
    const response = await post()
    expect([response.status, response.headers.get("location")]).toEqual([303, "/sign-in"])
    expect(response.headers.get("set-cookie")).toContain("Max-Age=0")
    expect(state.calls).toEqual([["/login/sign-out", { token: TOKEN }]])
  })
  it("doesn't exist without a sign-in", async () => {
    state.mode = "off"
    expect((await post()).status).toBe(404)
  })
})
