import { execFileSync } from "node:child_process"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { afterAll, beforeAll, describe, expect, it } from "vitest"
import { EXCLUDED_KINDS, UNCATEGORIZED, categoryIndex } from "@/lib/finance/categories"
import { readCategories } from "@/lib/finance/category-list"
import { LedgerError, bucketTransactions, closeLedgerPools, monthlySummaries, notSpendingTransactions, withLedger } from "@/lib/finance/ledger"
import type { MonthSummary } from "@/lib/finance/summary"
import { PYTHON, REPO, fixtureLedger, scratch } from "./pg"

function python(args: string[]): string {
  return execFileSync(PYTHON, args, { cwd: REPO, encoding: "utf8" })
}

/** finance ledger monthly as integer cents, keyed for comparison with MonthSummary. */
function pythonMonthly(db: string): Map<string, { buckets: Record<string, number>; total: number; notSpending: Record<string, number>; rowCount: number }> {
  const cents = (value: string) => {
    const [whole, fraction = ""] = value.replace("-", "").split(".")
    const abs = Number(whole) * 100 + Number(fraction.padEnd(2, "0"))
    return value.startsWith("-") ? -abs : abs
  }
  const monthly = JSON.parse(python(["-m", "finance", "ledger", "--db", db, "monthly"])) as {
    month: string; currency: string; categories: Record<string, string>; unclassified: string
    settlement: string; spending: string; excluded_kinds?: Record<string, string>; row_count: number
  }[]
  return new Map(monthly.map((m) => {
    const notSpending: Record<string, number> = Object.fromEntries(Object.entries(m.excluded_kinds ?? {}).map(([k, v]) => [k, cents(v)]))
    if (cents(m.settlement) !== 0) notSpending.card_settlement = cents(m.settlement)
    return [`${m.month}|${m.currency}`, {
      buckets: { ...Object.fromEntries(Object.entries(m.categories).map(([k, v]) => [k, cents(v)])), [UNCATEGORIZED]: cents(m.unclassified) },
      total: cents(m.spending), notSpending, rowCount: m.row_count,
    }]
  }))
}

const categoriesOf = async (url: string) => categoryIndex(await withLedger(readCategories, url))

async function expectParity(db: string, url: string, summaries: MonthSummary[]) {
  const categories = await categoriesOf(url)
  // finance ledger takes the ledger path; the test server maps it to the same database.
  const expected = pythonMonthly(db)
  expect(summaries.map((s) => `${s.month}|${s.currency}`).sort()).toEqual([...expected.keys()].sort())
  for (const s of summaries) {
    const e = expected.get(`${s.month}|${s.currency}`)!
    // Python names them, because its output is for people.
    expect(Object.fromEntries(Object.entries(s.buckets).map(([b, v]) => [b === UNCATEGORIZED ? b : categories.name(b), v])), `${s.month} ${s.currency}`).toEqual(e.buckets)
    expect(s.total).toBe(e.total)
    const nonzero = (o: Record<string, number>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== 0))
    expect(nonzero(s.notSpending)).toEqual(nonzero(e.notSpending))
    expect(s.rowCount).toBe(e.rowCount)
  }
}

let dir: string
let ledgerPath: string
let fixture: string

beforeAll(() => {
  dir = mkdtempSync(path.join(realpathSync(tmpdir()), "finance-web-"))
  ledgerPath = path.join(dir, "ledger")
  fixture = fixtureLedger("make_ledger.py", ledgerPath)
})
afterAll(async () => {
  await closeLedgerPools()
  rmSync(dir, { recursive: true, force: true })
})

describe("parity with the Python ledger", () => {
  it("uses the same excluded kinds as finance/sorting/transactions.py", () => {
    expect([...EXCLUDED_KINDS]).toEqual(JSON.parse(python(["-c", "import json; from finance.sorting.transactions import EXCLUDED_KINDS; print(json.dumps(EXCLUDED_KINDS))"])))
  })

  it("matches finance ledger monthly to the cent, newest month first", async () => {
    const summaries = await withLedger(monthlySummaries, fixture)
    await expectParity(ledgerPath, fixture, summaries)
    expect(summaries.map((s) => `${s.month} ${s.currency}`)).toEqual(["2030-01 CAD", "2030-01 USD", "2029-12 CAD", "2029-11 CAD"])
    const jan = summaries[0]
    expect(jan.buckets.C0002).toBe(1034) // refund stays inside its category
    expect(jan.buckets[UNCATEGORIZED]).toBe(789)
    expect(jan.notSpending).toMatchObject({ card_settlement: -90000, internal_transfer: 50000, income: -522746 })
    expect(Object.values(jan.buckets).reduce((a, b) => a + b, 0)).toBe(jan.total)
  })

  it("lists exactly the rows behind every bucket total", async () => {
    const { buckets } = await categoriesOf(fixture)
    await withLedger(async (db) => {
      for (const summary of await monthlySummaries(db)) {
        for (const bucket of buckets) {
          const rows = (await bucketTransactions(db, summary.month, bucket)).filter((r) => r.currency === summary.currency)
          expect(rows.reduce((sum, r) => sum + r.amount, 0), `${summary.month} ${bucket}`).toBe(summary.buckets[bucket])
        }
        const excluded = (await notSpendingTransactions(db, summary.month)).filter((r) => r.currency === summary.currency)
        expect(excluded.reduce((sum, r) => sum + r.amount, 0)).toBe(Object.values(summary.notSpending).reduce((a, b) => a + b, 0))
      }
      const rows = await bucketTransactions(db, "2030-01", "C0002")
      expect(rows.map((r) => [r.date, r.description, r.account])).toEqual([
        ["2030-01-03", "SYNTHETIC MERCHANT 0", "Synthetic Visa"],
        ["2030-01-04", "SYNTHETIC MERCHANT 1", "Synthetic Visa"],
      ])
      expect((await bucketTransactions(db, "2030-01", "C0013"))[0].account).toBe("SyntheticBank")
    }, fixture)
  })

  it.runIf(process.env.FINANCE_LIVE_CHECK === "1")("matches the live ledger (opt-in)", async () => {
    const live = process.env.FINANCE_DATABASE_URL!
    await expectParity(live, live, await withLedger(monthlySummaries, live))
  })
})

describe("viewer", () => {
  it("tells the database who is viewing, for row-level security", async () => {
    const seen = await withLedger((db) => db.prepare("SELECT current_setting('finance.subject', true) AS s, current_setting('finance.person', true) AS p").get(), fixture, { subject: "sub-x" })
    expect(seen).toEqual({ s: "sub-x", p: "" })
    const local = await withLedger((db) => db.prepare("SELECT current_setting('finance.person', true) AS p").get(), fixture, { authOff: true })
    expect(local).toEqual({ p: "first" })
  })
})

describe("read-only and fail-closed access", () => {
  it("refuses writes", async () => {
    await expect(withLedger((db) => db.prepare("UPDATE transactions SET description='x'").all(), fixture)).rejects.toThrow(/read-only/i)
  })

  it("refuses an unreachable database, a wrong schema version and a missing view", async () => {
    await expect(withLedger(async () => 1, "postgresql://test:test@127.0.0.1:1/none")).rejects.toThrow(LedgerError)
    const old = await scratch()
    try {
      await old.exec("CREATE TABLE schema_migrations(version BIGINT, applied_at TEXT); INSERT INTO schema_migrations VALUES(1, 'x')")
      await expect(withLedger(async () => 1, old.url)).rejects.toThrow(/schema 1/)
      await old.exec("INSERT INTO schema_migrations VALUES(34, 'x')")
      await expect(withLedger(async () => 1, old.url)).rejects.toThrow(/monthly_transactions/)
    } finally {
      await closeLedgerPools()
      await old.close()
    }
  })
})

describe("slugs", () => {
  it("round-trips every bucket", async () => {
    const { buckets, slug, fromSlug } = await categoriesOf(fixture)
    expect(buckets).toHaveLength(14)
    for (const bucket of buckets) expect(fromSlug(slug(bucket))).toBe(bucket)
    expect(slug("C0001")).toBe("housing-utilities")
    expect(fromSlug("nope")).toBeUndefined()
  })
})
