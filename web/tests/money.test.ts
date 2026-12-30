import { describe, expect, it } from "vitest"
import { UNCATEGORIZED } from "@/lib/finance/categories"
import { formatCents, formatChange } from "@/lib/finance/money"
import { isMonth, primaryCurrency, rankBuckets, summarize } from "@/lib/finance/summary"

describe("formatCents", () => {
  it("formats exact cents, including negatives and other currencies", () => {
    expect(formatCents(123456, "CAD")).toBe("$1,234.56")
    expect(formatCents(-4000, "CAD")).toBe("-$40.00")
    expect(formatCents(5, "CAD")).toBe("$0.05")
    expect(formatCents(-1, "CAD")).toBe("-$0.01")
    expect(formatCents(999, "USD")).toBe("$9.99")
    expect(formatCents(900719925474099, "CAD")).toBe("$9,007,199,254,740.99")
  })

  it("rejects non-integer money", () => {
    expect(() => formatCents(1.5, "CAD")).toThrow()
  })
})

describe("summary helpers", () => {
  const rows = [
    { month: "2030-02", currency: "CAD", kind: "spending", accepted_category: "C0005", n: 1, total: 500 },
    { month: "2030-01", currency: "CAD", kind: "spending", accepted_category: "C0002", n: 2, total: 900 },
    { month: "2030-01", currency: "CAD", kind: "spending", accepted_category: "C0099", n: 1, total: 100 },
    { month: "2030-01", currency: "USD", kind: "spending", accepted_category: "C0005", n: 1, total: 50 },
  ]
  it("treats unknown categories as Uncategorized and ranks by total", () => {
    const summaries = summarize(rows, ["C0002", "C0005", UNCATEGORIZED])
    expect(summaries.map((s) => s.month)).toEqual(["2030-02", "2030-01", "2030-01"])
    expect(summaries[1].buckets[UNCATEGORIZED]).toBe(100)
    expect(rankBuckets(summaries, "CAD")).toEqual(["C0002", "C0005", UNCATEGORIZED])
    expect(primaryCurrency(summaries)).toBe("CAD")
  })

  it("validates months and month-over-month change", () => {
    expect(isMonth("2026-10")).toBe(true)
    expect(isMonth("2026-13")).toBe(false)
    expect(isMonth("../etc")).toBe(false)
    expect(formatChange(1100, 1000)).toBe("+10%")
    expect(formatChange(900, 1000)).toBe("-10%")
    expect(formatChange(100, undefined)).toBeNull()
  })
})

describe("partial months", () => {
  it("flags only the newest month when the ledger stops before its end", async () => {
    const { isPartialMonth } = await import("@/lib/finance/view")
    expect(isPartialMonth("2026-11", "2026-11-05")).toBe(true)
    expect(isPartialMonth("2026-10", "2026-11-05")).toBe(false)
    expect(isPartialMonth("2026-02", "2026-02-28")).toBe(false)
    expect(isPartialMonth("2028-02", "2028-02-28")).toBe(true) // leap year
    expect(isPartialMonth("2026-11", undefined)).toBe(false)
  })
})
