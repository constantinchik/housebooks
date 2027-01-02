import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { afterAll, beforeAll, describe, expect, it } from "vitest"
import type { Db } from "@/lib/finance/ledger"
import { readNetWorth } from "@/lib/finance/networth"
import { bucketTotals, holdingValue, isStale } from "@/lib/finance/networth-values"
import { assertCanEdit, scopeFor } from "@/lib/finance/scope"
import { readRules } from "@/lib/finance/rules"
import { withLedger, closeLedgerPools } from "@/lib/finance/ledger"
import { execFileSync } from "node:child_process"
import { PYTHON, REPO } from "./pg"
import { fixtureLedger, open, type Opened } from "./pg"

let dir: string
let url: string
let opened: Opened
let db: Db

beforeAll(async () => {
  dir = realpathSync(mkdtempSync(path.join(tmpdir(), "networth-")))
  url = fixtureLedger("make_networth_ledger.py", path.join(dir, "ledger"))
  opened = await open(url)
  db = opened.db
})
afterAll(async () => {
  await opened?.close()
  await closeLedgerPools()
  rmSync(dir, { recursive: true, force: true })
})

describe("scopeFor", () => {
  it("an unknown sub sees nothing", async () => {
    const scope = (await scopeFor(db, { subject: "stranger" }))
    expect(scope.viewer).toBeNull()
    expect(scope.shares.size).toBe(0)
    const model = (await readNetWorth(db, scope, "2030-03-10"))
    expect(model.holdings).toEqual([])
    expect(model.cash).toEqual([])
    expect(model.actions).toEqual([])
  })

  it("a viewer without a grant never sees another person's data", async () => {
    const alex = (await scopeFor(db, { subject: "sub-alex" }))
    expect([...alex.shares.keys()].sort()).toEqual(["bank", "card", "cash-on-hand-cad-p0001", "cash-on-hand-usd-p0001", "tfsa", "wallet"])
    const model = (await readNetWorth(db, alex, "2030-03-10"))
    expect(model.cash.map((c) => c.accountId)).not.toContain("sam-bank")
    expect(model.actions.map((a) => a.title)).not.toContain("Sam private action")
    expect((await scopeFor(db, { subject: "sub-alex" }, "P0002")).people).toEqual([])
    expect((await scopeFor(db, { subject: "sub-alex" }, "household")).people.map((p) => p.id)).toEqual(["P0001"])
    await expect(assertCanEdit(db, { subject: "sub-alex" }, "P0002")).rejects.toThrow()
    await expect(assertCanEdit(db, { subject: "stranger" }, "P0001")).rejects.toThrow()
  })
})

describe("what is owed", () => {
  it("lists cards even before they have a balance, and never adds debt as money", async () => {
    const model = await readNetWorth(db, await scopeFor(db, { subject: "sub-alex" }), "2030-03-10")
    expect(model.owed).toEqual([{ accountId: "card", name: "Syn Card", plan: "CARD", owedMinor: 0, asOf: null }])
    expect(model.cash.map((c) => c.accountId)).not.toContain("card")
  })
  it("takes the newest hand-entered amount on or before the day", async () => {
    await opened.client.query("INSERT INTO account_balances(account_id,as_of,currency,amount_minor,created_at) VALUES('card','2030-02-10','CAD',5000,'x'),('card','2030-03-05','CAD',7500,'x')")
    try {
      const model = await readNetWorth(db, await scopeFor(db, { subject: "sub-alex" }), "2030-03-10")
      expect(model.owed[0]).toMatchObject({ owedMinor: 7500, asOf: "2030-03-05" })
      expect(model.history.at(-1)).toMatchObject({ month: "2030-02", owedMinor: 5000 })
    } finally {
      await opened.client.query("DELETE FROM account_balances WHERE account_id='card'")
    }
  })
})

describe("readNetWorth", () => {
  const model = async () => readNetWorth(db, await scopeFor(db, { subject: "sub-alex" }), "2030-03-10")

  it("cash is the statement closing minus pending transfers after it", async () => {
    const bank = (await model()).cash.find((c) => c.accountId === "bank")!
    expect(bank.closingMinor).toBe(150000)
    expect(bank.pendingOutMinor).toBe(50000)
    expect(bank.asOf).toBe("2030-02-28")
  })

  it("a pending contribution never becomes a confirmed quantity", async () => {
    const tfsa = (await model()).holdings.find((h) => h.accountId === "tfsa")!
    expect(tfsa.status).toBe("pending")
    expect(tfsa.units).toBeUndefined()
    expect(tfsa.valueMinor).toBe(50000)
  })

  it("coins use confirmed units × live quote, with cost from the opening position", async () => {
    const m = (await model())
    const btc = m.holdings.find((h) => h.unitLabel === "BTC")!
    expect(btc.units).toBe(50000000 + 100000) // statement closing + export-only buy after it
    expect(btc.costMinor).toBe(4000000 + 5000)
    expect(btc.statusLabel).toContain("export")
    expect(holdingValue(btc, m.quotes)).toEqual({ minor: 5010000, live: true })
    const wallet = m.cash.find((c) => c.accountId === "wallet")!
    expect(wallet.closingMinor).toBe(10000 - 5000)
    const usd = m.holdings.find((h) => h.unitLabel === "USD")!
    expect(holdingValue(usd, m.quotes).minor).toBe(14000)
  })

  it("total is the sum of buckets", async () => {
    const m = (await model())
    const cash = m.cash.reduce((s, c) => s + c.closingMinor - c.pendingOutMinor, 0)
    const totals = bucketTotals(m.holdings, m.quotes, cash)
    expect(totals.cash).toBe(100000 + 5000 + 14000 + 3000)
    expect(totals.registered).toBe(50000)
    expect(totals.crypto).toBe(5010000)
  })

  it("history uses month-end statement balances and month-end prices", async () => {
    const feb = (await model()).history.find((p) => p.month === "2030-02")!
    expect(feb.cashMinor).toBe(150000 + 2000) // bank statement + January's hand-entered cash, carried forward
    expect(feb.carried).toContain("Cash on hand (CAD)")
    expect(feb.cryptoMinor).toBe(4500000)
  })
})

describe("cash on hand (schema 13)", () => {
  it("is an account per currency with its latest dated balance, and only its owner sees it", async () => {
    const m = (await readNetWorth(db, (await scopeFor(db, { subject: "sub-alex" })), "2030-03-10"))
    const cad = m.holdings.find((h) => h.key === "balance:cash-on-hand-cad-p0001:CAD")!
    expect(cad).toMatchObject({ accountId: "cash-on-hand-cad-p0001", bucket: "cash", units: 3000, valueMinor: 3000, status: "manual", statusLabel: "confirmed 2030-03-01" })
    expect(m.cashOnHand).toEqual([{ currency: "CAD", amountMinor: 3000, asOf: "2030-03-01" }, { currency: "USD", amountMinor: 10000, asOf: "2030-03-01" }])
    const sam = (await readNetWorth(db, (await scopeFor(db, { subject: "sub-sam" })), "2030-03-10"))
    expect(sam.holdings.some((h) => h.accountId.startsWith("cash-on-hand"))).toBe(false)
  })
})

describe("private holdings (schema 15)", () => {
  it("adds each person's vested values (USD at the live rate) to the bucket, and only theirs", async () => {
    const m = await readNetWorth(db, await scopeFor(db, { subject: "sub-alex" }), "2030-03-10")
    expect(m.privateHoldings.map((h) => h.name)).toEqual(["Synthetic Co RSUs", "Other Startup"])
    const values = m.holdings.filter((h) => h.bucket === "equity").map((h) => [h.name, h.valueMinor])
    expect(values).toEqual([["Synthetic Co RSUs", 100000], ["Other Startup", 14000]])
    expect(m.employerEquity).toMatchObject({ vestedMinor: 114000, unvestedGrossMinor: 50000, taxRateBp: 5000, asOf: "2030-03-01", nextTender: "tender ~Apr", liquid: false })
    const sam = await readNetWorth(db, await scopeFor(db, { subject: "sub-sam" }), "2030-03-10")
    expect(sam.privateHoldings.map((h) => h.name)).toEqual(["Sam private shares"])
  })
})

describe("rules (schema 16)", () => {
  it("shows the viewer's own rules with the fingerprint finance-api checks before a removal", async () => {
    const alex = await withLedger((db) => readRules(db), url, { subject: "sub-alex" })
    expect(alex?.rules.map((r) => r.merchant)).toEqual(["SYN CAFE"])
    const pythonSha = execFileSync(PYTHON, ["-c", "import sys; from finance.ledger.database import LedgerDB; from finance.sorting.rules import DbRules\nwith LedgerDB(sys.argv[1], create=False) as db: print(DbRules(db, 'P0001').sha())", path.join(dir, "ledger")], { cwd: REPO, encoding: "utf8" }).trim()
    expect(alex?.sha256).toBe(pythonSha)
    const sam = await withLedger((db) => readRules(db), url, { subject: "sub-sam" })
    expect(sam).toMatchObject({ personId: "P0002", rules: [] })
    expect(await withLedger((db) => readRules(db), url, { subject: "stranger" })).toBeNull()
  })
})

describe("per-person settings", () => {
  it("labels and targets come from the person's settings, with defaults for others", async () => {
    const m = (await readNetWorth(db, (await scopeFor(db, { subject: "sub-alex" })), "2030-03-10"))
    expect(m.settings).toEqual({ timezone: "America/Vancouver", currency: null, employerName: "Example Co", equityPlanName: null, equityTargetBp: 3000 })
    expect(m.employer).toBe("Example Co")
    expect(m.holdings.find((h) => h.accountId === "tfsa")!.name).toBe("Synthetic ETF")
    const sam = (await readNetWorth(db, (await scopeFor(db, { subject: "sub-sam" })), "2030-03-10"))
    expect(sam.settings.equityTargetBp).toBe(2500)
    expect(sam.employer).toBeNull()
  })
})

describe("isStale", () => {
  it("crypto after 30 minutes, FX after a few days, missing always", async () => {
    const at = Date.parse("2030-03-10T12:00:00Z")
    const q = { priceMicros: 1, currency: "CAD", fetchedAt: "2030-03-10T11:00:00Z", source: "t" }
    expect(isStale("BTC-CAD", q, at)).toBe(true)
    expect(isStale("USD-CAD", q, at)).toBe(false)
    expect(isStale("XEQT.TO", undefined, at)).toBe(true)
  })
})
