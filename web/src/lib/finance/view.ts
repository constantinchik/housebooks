import type { Bucket, Categories } from "./categories"
import { type MonthSummary } from "./summary"

export type Series = { key: string; label: string; color: string; buckets: Bucket[] }

/** A category keeps its colour across months, currencies and views. CategoriesProvider sets the variables. */
export function colorOf(bucket: Bucket): string {
  return `var(--category-${bucket})`
}

export function seriesFor(buckets: readonly Bucket[], categories: Pick<Categories, "name">): Series[] {
  return [...new Set(buckets)].map((bucket) => ({
    key: bucket, label: categories.name(bucket), color: colorOf(bucket), buckets: [bucket],
  }))
}

export type ChartRow = { month: string; label: string; total: number; quality: string } & Record<string, number | string>

/** Rank each month's stack independently, keeping category identity with its value. */
export function rankedChartRows(rows: readonly ChartRow[], series: readonly Series[], share = false) {
  return rows.map((row) => {
    const positive = series.reduce((sum, s) => sum + Math.max(0, Number(row[s.key])), 0)
    const segments = series.map((s) => ({
      key: s.key,
      label: s.label,
      color: s.color,
      value: share
        ? (positive ? Math.round((Math.max(0, Number(row[s.key])) / positive) * 1000) / 10 : 0)
        : Number(row[s.key]),
    })).sort((a, b) => b.value - a.value)
    return { ...row, segments }
  })
}

/** The last `count` months of one currency, oldest → newest (left → right on the chart). */
export function chartRows(summaries: readonly MonthSummary[], currency: string, series: readonly Series[], count = 12, qualityOf: (month: string) => string = () => "full"): ChartRow[] {
  return summaries
    .filter((s) => s.currency === currency)
    .slice(0, count)
    .reverse()
    .map((s) => {
      const row: ChartRow = { month: s.month, label: monthLabel(s.month, "short"), total: s.total, quality: qualityOf(s.month) }
      for (const item of series) row[item.key] = item.buckets.reduce((sum, b) => sum + (s.buckets[b] ?? 0), 0)
      return row
    })
}

/** The newest month is partial when the ledger's latest transaction is before that month's last day. */
export function isPartialMonth(month: string, latest: string | undefined): boolean {
  if (!latest || latest.slice(0, 7) !== month) return false
  const [year, m] = month.split("-").map(Number)
  const lastDay = new Date(Date.UTC(year, m, 0)).getUTCDate()
  return Number(latest.slice(8, 10)) < lastDay
}

export function dayLabel(date: string): string {
  const [year, m, d] = date.split("-").map(Number)
  return new Intl.DateTimeFormat("en-CA", { month: "short", day: "numeric", timeZone: "UTC" }).format(Date.UTC(year, m - 1, d))
}

export function monthLabel(month: string, style: "long" | "short" = "long"): string {
  const [year, m] = month.split("-").map(Number)
  return new Intl.DateTimeFormat("en-CA", { month: style, year: "numeric", timeZone: "UTC" }).format(Date.UTC(year, m - 1, 1))
}

/** Previous/next months that exist in the ledger for a currency (summaries are newest first). */
export function neighbours(summaries: readonly MonthSummary[], month: string, currency: string) {
  const months = summaries.filter((s) => s.currency === currency).map((s) => s.month)
  const i = months.indexOf(month)
  return { newer: i > 0 ? months[i - 1] : undefined, older: i >= 0 && i < months.length - 1 ? months[i + 1] : undefined }
}

export function topBuckets(summary: MonthSummary, count = 3): Bucket[] {
  return Object.keys(summary.buckets)
    .filter((b) => summary.buckets[b] > 0)
    .sort((a, b) => summary.buckets[b] - summary.buckets[a])
    .slice(0, count)
}

/** Spending page URLs: the overview lives at "/", months and categories under /spending. */
export function spendingHref(month?: string, categorySlug?: string): string {
  if (!month) return "/"
  return categorySlug ? `/spending/${month}/${categorySlug}` : `/spending/${month}`
}

/** "Tue, Dec 22, 2026": the heading over one day's transactions; the year goes where the page doesn't say it. */
export function dayHeading(date: string, year = true): string {
  const [y, m, d] = date.split("-").map(Number)
  return new Intl.DateTimeFormat("en-CA", { weekday: "short", month: "short", day: "numeric", year: year ? "numeric" : undefined, timeZone: "UTC" }).format(Date.UTC(y, m - 1, d))
}
