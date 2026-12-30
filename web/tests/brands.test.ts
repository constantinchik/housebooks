import { existsSync, readdirSync } from "node:fs"
import path from "node:path"
import { afterAll, describe, expect, it } from "vitest"
import { BRAND_DEFAULTS } from "@/lib/finance/brand-defaults"
import { readBrandUse } from "@/lib/finance/brand-settings"
import { brandIndex, brandList, findBrand, type BrandSetting } from "@/lib/finance/brands"
import { closeLedgerPools, withLedger } from "@/lib/finance/ledger"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { fixtureLedger, open } from "./pg"

const index = brandIndex()
const id = (...texts: (string | null)[]) => findBrand(index, ...texts)?.id
const setting = (value: Partial<BrandSetting> & { id: string }): BrandSetting => ({ name: null, match: null, color: null, logo: null, hidden: false, ...value })

describe("built-in brands", () => {
  it("have a logo file each, a colour, and names nobody else claims", () => {
    const folder = path.resolve(__dirname, "..", "public", "brands")
    expect(readdirSync(folder).sort()).toEqual(Object.keys(BRAND_DEFAULTS).map((key) => `${key}.webp`).sort())
    for (const [, color] of Object.values(BRAND_DEFAULTS)) expect(color).toMatch(/^#[0-9a-f]{6}$/)
    for (const entries of index.start.values()) expect(entries.map((e) => e.brand.id)).toHaveLength(1)
  })
})

describe("finding a brand", () => {
  it("matches whole words from the start, the longest first", () => {
    expect(id("Uber trip")).toBe("uber")
    expect(id("Uber Eats / Sample Diner")).toBe("uber-eats")
    expect(id("Uberto's")).toBeUndefined()
    expect(id("McDonald’s")).toBe("mcdonalds")
    expect(id("Żabka")).toBe("zabka")
    expect(id("The Home Depot")).toBe("home-depot")
    expect(id("H&M")).toBe("h-and-m")
  })
  it("takes a common word only as the whole name", () => {
    expect(id("Metro")).toBe("metro")
    expect(id("METRO 012")).toBe("metro")
    expect(id("Metropolitan Museum")).toBeUndefined()
    expect(id("Metro parking")).toBeUndefined()
    expect(id("Rogers' Farm")).toBeUndefined()
    expect(id("Sample Road Esso")).toBe("esso")
  })
  it("falls back to the statement text, past a payment service's prefix", () => {
    expect(id("Team lunch", "STARBUCKS #123 SAMPLEVILLE")).toBe("starbucks")
    expect(id("PAYPAL *HOMEDEPOTCA 123")).toBe("home-depot")
    expect(id(null, "Corner shop")).toBeUndefined()
  })
})

describe("the household's changes", () => {
  it("replace only what they set, and win over built-in names", () => {
    const list = brandList([setting({ id: "uber", color: "#123456" }), setting({ id: "corner-cafe", name: "Corner Cafe", match: ["corner cafe", "lime"], logo: `${"ab".repeat(32)}.png` })])
    expect(list.find((b) => b.id === "uber")).toMatchObject({ name: "Uber", color: "#123456", src: "/brands/uber.webp", builtIn: true, edited: true })
    expect(list.find((b) => b.id === "corner-cafe")).toMatchObject({ src: "/api/brand-logo/corner-cafe?v=abababab", builtIn: false })
    const own = brandIndex([setting({ id: "corner-cafe", name: "Corner Cafe", match: ["corner cafe", "lime"] })])
    expect(findBrand(own, "Lime")?.id).toBe("corner-cafe")
    expect(findBrand(own, "Lime ride")?.id).toBe("lime") // the longer name is still the scooter's
  })
  it("keep a hidden brand from falling to a shorter one", () => {
    expect(findBrand(brandIndex([setting({ id: "uber-eats", hidden: true })]), "Uber Eats")).toMatchObject({ id: "uber-eats", hidden: true })
  })
})

describe("the admin's list", () => {
  const dir = mkdtempSync(path.join(realpathSync(tmpdir()), "finance-brands-"))
  afterAll(async () => { await closeLedgerPools(); rmSync(dir, { recursive: true, force: true }) })
  it("has the brands in the ledger and every changed one, then the shops without a logo", async () => {
    expect(existsSync(dir)).toBe(true)
    const url = fixtureLedger("make_ledger.py", path.join(dir, "ledger"))
    const { client, close } = await open(url)
    await client.query("UPDATE transactions SET description = 'STARBUCKS #12' WHERE id IN (SELECT id FROM transactions WHERE kind = 'spending' ORDER BY id LIMIT 2)")
    await client.query("INSERT INTO brand_settings(id, name, match_json, updated_at) VALUES ('corner-cafe', 'Corner Cafe', '[\"corner cafe\"]', 'x')")
    await close()
    const use = await withLedger(readBrandUse, url)
    expect(use.used.map((u) => [u.brand.id, u.count, u.names])).toEqual([["starbucks", 2, ["STARBUCKS #12"]], ["corner-cafe", 0, []]])
    expect(use.unused).toBe(Object.keys(BRAND_DEFAULTS).length - 1)
    expect(use.without.length).toBeGreaterThan(0)
    expect(use.without.map((shop) => shop.type)).toContainEqual({ kind: "spending", category: "C0001" })
    expect(use.without.every((shop) => shop.name.startsWith("SYNTHETIC"))).toBe(true)
  })
})
