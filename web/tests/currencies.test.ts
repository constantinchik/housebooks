import { execFileSync } from "node:child_process"
import { mkdtempSync, realpathSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import path from "node:path"
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest"
import { parseAmount } from "@/lib/finance/amount"
import { currencyOfZone, MONEY } from "@/lib/finance/currencies"
import { currencyOptions, home, homeFrom, otherCode, planChoices, setHome, spelled } from "@/lib/finance/home"
import { allSpendingTransactions, closeLedgerPools, monthlySummaries, withLedger } from "@/lib/finance/ledger"
import { workAsyncStorage } from "next/dist/server/app-render/work-async-storage.external"
import { readNetWorth, readRates } from "@/lib/finance/networth"
import { bucketTotals, compactMoney, money } from "@/lib/finance/networth-values"
import { scopeFor } from "@/lib/finance/scope"
import { guidePending } from "@/lib/finance/setup"
import { primaryCurrency, type MonthSummary } from "@/lib/finance/summary"
import { fixtureLedger, open, PYTHON, REPO, type Opened } from "./pg"

// Next puts this in place before it starts.
vi.hoisted(async () => Object.assign(globalThis, { AsyncLocalStorage: (await import("node:async_hooks")).AsyncLocalStorage }))

const euro = () => setHome(homeFrom(new Map([["currency", "EUR"], ["currencies", "USD,EUR"]])))
afterEach(() => setHome(undefined))

describe("currencies", () => {
  it("are the same ones the ledger keeps, each with two decimals", () => {
    const python = execFileSync(PYTHON, ["-c", "from finance.ledger.currencies import MONEY; print(' '.join(MONEY))"], { cwd: REPO, encoding: "utf8" }).trim().split(" ")
    expect([...MONEY]).toEqual(python)
  })

  it("start the guide with the one of the time zone", () => {
    expect(["America/Toronto", "America/New_York", "Europe/Berlin", "Europe/Kyiv", "Europe/London", "Australia/Perth", "UTC", "Asia/Tokyo", "Europe/Minsk"].map(currencyOfZone))
      .toEqual(["CAD", "USD", "EUR", "UAH", "GBP", "AUD", undefined, undefined, undefined])
  })

  it("read amounts as people write them, and never by a guess of a hundred times more", () => {
    expect(["1,234.56", "1.234,56", "1 234,56 €", "$2,500", "12,5", "0.05", "−40", "1.234", "1,234,567"].map(parseAmount)).toEqual([123456, 123456, 123456, 250000, 1250, 5, -4000, 123400, 123456700])
    expect(["", "abc", "1.2.3", "1,23,456", "12.345,6.7", "1,234,56"].map(parseAmount)).toEqual(Array(6).fill(undefined))
  })
})

describe("the household's main currency", () => {
  it("leads, and only the others are named", () => {
    euro()
    expect([otherCode("EUR"), otherCode("CAD")]).toEqual(["", " CAD"])
    expect(currencyOptions("CAD").map(([c]) => c)).toEqual(["EUR", "USD", "CAD"])
    expect([money(123456), money(-5000, { currency: "CAD" }), compactMoney(1234500)]).toEqual(["€1,235", "−$50", "€12.3k"])
    const months = [["CAD", "2030-01"], ["CAD", "2030-02"], ["EUR", "2030-02"]].map(([currency, month]) => ({ currency, month }) as MonthSummary)
    expect(primaryCurrency(months)).toBe("EUR")
    expect(primaryCurrency(months.slice(0, 2))).toBe("CAD")
  })

  it("decides whether Canadian accounts are offered until someone says", () => {
    const plans = [["CASH", "Chequing"], ["TFSA", "TFSA"], ["NONREG", "Non-registered investments"]] as const
    expect(planChoices(plans)).toEqual(plans)
    euro()
    expect(planChoices(plans)).toEqual([["CASH", "Checking"], ["NONREG", "Investments"]])
    expect(planChoices(plans, "TFSA")).toHaveLength(3) // what an account already is stays a choice
    expect(spelled("Chequing")).toBe("Checking")
    expect(homeFrom(new Map([["currency", "EUR"], ["canadian_accounts", "on"]])).canadian).toBe(true)
  })
})

describe("net worth in another main currency", () => {
  let dir: string, url: string, opened: Opened
  beforeAll(async () => {
    dir = realpathSync(mkdtempSync(path.join(tmpdir(), "currencies-")))
    url = fixtureLedger("make_currency_ledger.py", path.join(dir, "ledger"))
    opened = await open(url)
  })
  afterAll(async () => {
    await opened?.close()
    await closeLedgerPools()
    rmSync(dir, { recursive: true, force: true })
  })

  it("converts every account by the latest rate, and the past by its own", async () => {
    euro()
    const model = await readNetWorth(opened.db, await scopeFor(opened.db, { subject: "sub-alex" }), "2030-03-10")
    expect(model.cash).toEqual([expect.objectContaining({ accountId: "giro", closingMinor: 100000 })])
    const held = (id: string) => model.holdings.find((h) => h.accountId === id)!
    expect(held("bank")).toMatchObject({ symbol: "CAD-EUR", units: 200000, unitLabel: "CAD", valueMinor: 140000, bucket: "cash" })
    expect(held("fund")).toMatchObject({ valueMinor: 70000, bucket: "registered" })
    expect(held("lost")).toMatchObject({ symbol: "PLN-EUR", units: 5000, valueMinor: 0 }) // no rate: shown, never guessed
    expect(model.owed).toEqual([expect.objectContaining({ accountId: "card", owedMinor: 35000, foreign: { currency: "CAD", minor: 50000, rated: true } })])
    expect(model.unrated).toEqual(["PLN"])
    expect(model.emergencyTargetMinor).toBe(70000) // entered when the household counted in Canadian dollars
    expect(bucketTotals(model.holdings, model.quotes, 100000)).toMatchObject({ cash: 240000, registered: 70000 })
    expect(model.history.at(-1)).toMatchObject({ month: "2030-02", cashMinor: 100000 + 120000 }) // at that month's 0.60
    expect(await readRates(opened.db)).toEqual({ CAD: 0.7 })
  })

  it("adds up spending in one currency, each row at the rate of its day, and never guesses an older one", async () => {
    euro()
    const rows = await allSpendingTransactions(opened.db)
    expect(rows.filter((r) => r.original).map((r) => [r.amount, r.currency, r.original])).toEqual(Array(2).fill([601, "EUR", { amount: 1001, currency: "CAD" }]))
    expect(rows.filter((r) => !r.original).map((r) => [r.date, r.currency, r.amount])).toEqual([["2030-01-05", "CAD", 700], ["2030-02-03", "EUR", 1000], ["2030-02-04", "PLN", 500]])
    const totals = (await monthlySummaries(opened.db)).map((s) => [s.month, s.currency, s.total, s.rowCount])
    expect(totals).toEqual([["2030-02", "EUR", 1000 + 2 * 601, 3], ["2030-02", "PLN", 500, 1], ["2030-01", "CAD", 700, 1]])
  })

  it("is each person's own, also while others are answered at the same time", async () => {
    await opened.client.query("INSERT INTO person_settings VALUES('P0002','currency','USD','x')")
    const ask = (subject: string) => workAsyncStorage.run({} as never, async () => {
      const seen = []
      for (let i = 0; i < 5; i++) {
        await withLedger(async (db) => { await db.prepare("SELECT pg_sleep(0.01)").get(); seen.push(home().currency) }, url, { subject })
        seen.push(home().currency)
      }
      return [...new Set(seen)]
    })
    expect(await Promise.all([ask("sub-alex"), ask("sub-sam"), ask("sub-alex"), ask("sub-sam")])).toEqual([["EUR"], ["USD"], ["EUR"], ["USD"]])
    const sam = homeFrom(new Map([["currency", "CAD"], ["currencies", "GBP"]]), "USD")
    expect(sam).toEqual({ currency: "USD", others: ["CAD", "GBP"], canadian: true }) // the household's accounts stay what they are
  })

  it("is the guide's business only until the person finished it", async () => {
    const as = async (subject: string) => {
      await opened.db.prepare("SELECT set_config('finance.subject', ?, false)").get(subject)
      return guidePending(opened.db)
    }
    expect([await as("sub-alex"), await as("sub-sam"), await as("stranger")]).toEqual([true, false, false])
  })
})
