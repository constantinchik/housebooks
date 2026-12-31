import { afterEach, describe, expect, it, vi } from "vitest"

const state = vi.hoisted(() => ({ mode: "authentik", calls: [] as unknown[] }))
vi.mock("@/lib/finance/session", () => ({ signInMode: () => state.mode }))
vi.mock("@/lib/finance/finance-api", () => ({ signInApi: async (...call: unknown[]) => { state.calls.push(call); return { ok: true } } }))

import { POST } from "@/app/sign-out/route"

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
