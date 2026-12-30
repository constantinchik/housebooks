import { describe, expect, it } from "vitest"
import type { Bucket } from "@/lib/finance/categories"
import {
  baseline,
  byMerchant,
  byWeekday,
  categoryDeltas,
  cumulativeByDay,
  fullMonths,
  groupByMonth,
  monthQuality,
  paceSeries,
  regularMerchants,
} from "@/lib/finance/insights"
import type { Coverage, LedgerTransaction } from "@/lib/finance/ledger"
import { summarize } from "@/lib/finance/summary"

let n = 0
function tx(date: string, amount: number, merchant = "SHOP", bucket: Bucket = "C0003"): LedgerTransaction {
  return { id: `t${n++}`, date, description: merchant, amount, currency: "CAD", kind: "spending", bucket, account: "Card", accountId: "card", institution: "Bank", merchant }
}

const coverage: Coverage = {
  earliest: "2030-01-10",
  latest: "2030-06-12",
  accounts: { "2030-01": 1, "2030-02": 1, "2030-03": 4, "2030-04": 4, "2030-05": 3, "2030-06": 4 },
}

const summaries = summarize([
  { month: "2030-06", currency: "CAD", kind: "spending", accepted_category: "C0003", n: 1, total: 500 },
  { month: "2030-05", currency: "CAD", kind: "spending", accepted_category: "C0003", n: 1, total: 3000 },
  { month: "2030-05", currency: "CAD", kind: "spending", accepted_category: "C0005", n: 1, total: 1000 },
  { month: "2030-04", currency: "CAD", kind: "spending", accepted_category: "C0003", n: 1, total: 1000 },
  { month: "2030-03", currency: "CAD", kind: "spending", accepted_category: "C0003", n: 1, total: 2001 },
  { month: "2030-02", currency: "CAD", kind: "spending", accepted_category: "C0003", n: 1, total: 10 },
  { month: "2030-01", currency: "CAD", kind: "spending", accepted_category: "C0003", n: 1, total: 10 },
], ["C0003", "C0005", "uncategorized"])

describe("month quality and the typical month", () => {
  it("flags edges as partial and thinly imported months as limited", () => {
    expect(monthQuality("2030-01", coverage)).toBe("partial") // ledger starts on the 10th
    expect(monthQuality("2030-02", coverage)).toBe("limited") // 1 of up to 4 accounts
    expect(monthQuality("2030-05", coverage)).toBe("full") // 3 of 4 is enough
    expect(monthQuality("2030-06", coverage)).toBe("partial") // ledger stops on the 12th
  })

  it("averages only full months before the month in view, to the cent", () => {
    expect(fullMonths(summaries, "CAD", coverage)).toEqual(["2030-05", "2030-04", "2030-03"])
    expect(fullMonths(summaries, "CAD", coverage, "2030-05")).toEqual(["2030-04", "2030-03"])
    const typical = baseline(summaries, ["2030-05", "2030-04", "2030-03"], "CAD")!
    expect(typical.total).toBe(Math.round((4000 + 1000 + 2001) / 3))
    expect(typical.buckets.C0005).toBe(333)
    expect(baseline(summaries, [], "CAD")).toBeUndefined()
  })

  it("ranks category deltas from the largest overspend", () => {
    const typical = baseline(summaries, ["2030-04", "2030-03"], "CAD")!
    const may = summaries.find((s) => s.month === "2030-05")!
    expect(categoryDeltas(may, typical).map((d) => [d.bucket, d.delta])).toEqual([["C0003", 3000 - 1501], ["C0005", 1000]])
  })
})

describe("pace", () => {
  const rows = [tx("2030-02-01", 100), tx("2030-02-28", 50), tx("2030-03-02", 200), tx("2030-03-31", 1), tx("2030-04-15", -20)]
  const byMonth = groupByMonth(rows)

  it("builds running totals that end at the month total", () => {
    const feb = cumulativeByDay(byMonth.get("2030-02")!, "2030-02")
    expect(feb).toHaveLength(28)
    expect(feb[0]).toBe(100)
    expect(feb.at(-1)).toBe(150)
  })

  it("holds shorter months' totals and stops the current line at the last statement day", () => {
    const pace = paceSeries("2030-03", byMonth, "2030-02", ["2030-02", "2030-03"], 30)
    expect(pace).toHaveLength(31)
    expect(pace[30]).toEqual({ day: 31, current: undefined, previous: 150, typical: Math.round((150 + 201) / 2) })
    expect(pace[1].current).toBe(200)
  })
})

describe("groupings", () => {
  it("nets refunds inside a merchant and drops net credits", () => {
    const ranked = byMerchant([tx("2030-01-01", 1000, "A"), tx("2030-01-02", -300, "A"), tx("2030-01-03", 900, "B"), tx("2030-01-04", -50, "C")])
    expect(ranked.map((r) => [r.label, r.total, r.count])).toEqual([["B", 900, 1], ["A", 700, 2]])
    // A shop has the category most of its money went to.
    expect(byMerchant([tx("2030-01-01", 500, "A", "C0005"), tx("2030-01-02", 900, "A", "C0006"), tx("2030-01-03", 100, "A", "C0005")])[0].bucket).toBe("C0006")
  })

  it("counts one business once when its branches have different statement texts", () => {
    const rows = [{ ...tx("2030-01-01", 1000, "CAFE A"), merchantName: "Cafe" }, { ...tx("2030-01-02", 500, "CAFE B"), merchantName: "Cafe" }]
    expect(byMerchant(rows).map((r) => [r.label, r.total, r.count])).toEqual([["Cafe", 1500, 2]])
  })

  it("puts dates on the right weekday, Monday first", () => {
    const week = byWeekday([tx("2030-01-07", 10), tx("2030-01-13", 5)]) // a Monday and a Sunday
    expect(week[0]).toMatchObject({ label: "Mon", total: 10 })
    expect(week[6]).toMatchObject({ label: "Sun", total: 5 })
  })

  it("finds merchants charged in most months with their median monthly amount", () => {
    const rows = [
      tx("2030-03-01", 1500, "RENT", "Housing & Utilities"), tx("2030-04-01", 1500, "RENT", "Housing & Utilities"), tx("2030-05-01", 1600, "RENT", "Housing & Utilities"),
      tx("2030-05-09", 999, "ONCE"),
      tx("2030-03-05", 1000, "STREAM", "Subscription"), tx("2030-05-05", 1000, "STREAM", "Subscription"),
    ]
    const regular = regularMerchants(groupByMonth(rows), ["2030-05", "2030-04", "2030-03"], 2)
    expect(regular.map((r) => [r.key, r.typical, r.seen])).toEqual([
      ["RENT", 1500, [true, true, true]],
      ["STREAM", 1000, [true, false, true]],
    ])
    expect(regular[0].bucket).toBe("Housing & Utilities")
  })
})
