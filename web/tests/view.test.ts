import { describe, expect, it } from "vitest"
import { rankedChartRows, seriesFor, type ChartRow } from "@/lib/finance/view"
import { CATEGORIES } from "./categories"

const series = seriesFor(["C0005", "C0002", "C0003"], CATEGORIES)
const row = (month: string, values: number[]): ChartRow => ({
  month, label: month, total: values.reduce((a, b) => a + b, 0), quality: "full",
  ...Object.fromEntries(series.map((s, i) => [s.key, values[i]])),
})

describe("monthly category stacks", () => {
  it("ranks each month independently while retaining category colors, labels and refunds", () => {
    const rows = [row("2026-01", [100, 300, -50]), row("2026-02", [500, 0, 200])]
    const ranked = rankedChartRows(rows, series)
    expect(ranked.map((r) => r.segments.map((s) => s.label))).toEqual([
      ["Food & Drink", "Fun", "Shopping"], ["Fun", "Shopping", "Food & Drink"],
    ])
    expect(ranked[0].segments[0]).toEqual({ key: series[1].key, label: series[1].label, color: series[1].color, value: 300 })
    expect(ranked[0].segments.map((s) => s.value)).toEqual([300, 100, -50])
    expect(ranked.map((r) => r.total)).toEqual([350, 700])
    expect(rows[0][series[0].key]).toBe(100)
  })

  it("sorts shares using positive spending and handles empty months", () => {
    const ranked = rankedChartRows([row("2026-01", [100, 300, -50]), row("2026-02", [0, 0, 0])], series, true)
    expect(ranked[0].segments.map((s) => [s.label, s.value])).toEqual([
      ["Food & Drink", 75], ["Fun", 25], ["Shopping", 0],
    ])
    expect(ranked[1].segments.map((s) => s.value)).toEqual([0, 0, 0])
  })
})
