import { describe, expect, it } from "vitest"
import { googleProblem } from "@/lib/finance/connection"
import { readClientFile } from "@/lib/finance/google-client-file"

const URI = "https://books.example.test/settings/connections/google"

describe("the JSON file from Google", () => {
  const web = { client_id: "1.apps.googleusercontent.com", client_secret: "s", redirect_uris: [URI] }

  it("fills in both values", () => {
    expect(readClientFile(JSON.stringify({ web }), URI)).toEqual({ id: web.client_id, secret: "s" })
  })

  it.each([
    ["a missing redirect URI", JSON.stringify({ web: { ...web, redirect_uris: ["https://other.test/"] } }), /redirect URI/],
    ["a desktop client", JSON.stringify({ installed: web }), /Web application/],
    ["no secret", JSON.stringify({ web: { client_id: "x" } }), /no client ID/],
    ["another file", "hello", /isn’t the JSON/],
    ["null", "null", /no client ID/],
  ])("explains %s", (_label, text, problem) => {
    expect(readClientFile(text, URI).problem).toMatch(problem)
  })
})

describe("where Google can send people back to", () => {
  const at = (host: string, proto = "https") => googleProblem(new Headers({ host, "x-forwarded-proto": proto }))

  it.each([["books.example.com", "https"], ["home.tail1.ts.net", "https"], ["localhost:4311", "http"], ["127.0.0.1:4311", "http"]])("%s over %s works", (host, proto) => {
    expect(at(host, proto)).toBeNull()
  })

  it.each([["192.168.1.20:4311", "http"], ["100.101.102.103:4311", "http"], ["books.example.com", "http"], ["192.168.1.20", "https"], ["home.local", "https"], ["server", "https"]])("%s over %s doesn't", (host, proto) => {
    expect(at(host, proto)).toBeTruthy()
  })
})
