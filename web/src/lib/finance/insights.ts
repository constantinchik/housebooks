// Pure, exact-cent breakdowns over ledger rows. No new entities: every figure is a grouping
// or comparison of the same spending rows the monthly totals are made of.
import type { Bucket } from "./categories"
import type { Coverage, LedgerTransaction } from "./ledger"
import { businessOf, merchantLabel } from "./merchants"
import type { MonthSummary } from "./summary"
import { isPartialMonth, monthLabel } from "./view"

/** Months a "typical month" is averaged over (trailing, full months only). */
export const BASELINE_MONTHS = 6

export type MonthQuality = "full" | "partial" | "limited"

export function daysInMonth(month: string): number {
  const [year, m] = month.split("-").map(Number)
  return new Date(Date.UTC(year, m, 0)).getUTCDate()
}

/**
 * partial: the ledger starts or stops inside the month.
 * limited: fewer than half as many accounts as the best-covered month (statements not imported yet).
 * Only full months feed averages, so thin early months don't drag "typical" down.
 */
export function monthQuality(month: string, coverage: Coverage): MonthQuality {
  const startsInside = coverage.earliest?.slice(0, 7) === month && Number(coverage.earliest.slice(8, 10)) > 1
  if (startsInside || isPartialMonth(month, coverage.latest)) return "partial"
  const best = Math.max(0, ...Object.values(coverage.accounts))
  return (coverage.accounts[month] ?? 0) * 2 < best ? "limited" : "full"
}

/** The `count` newest full months of a currency, optionally only those before `before`; newest first. */
export function fullMonths(summaries: readonly MonthSummary[], currency: string, coverage: Coverage, before?: string, count = BASELINE_MONTHS): string[] {
  return summaries
    .filter((s) => s.currency === currency && (!before || s.month < before) && monthQuality(s.month, coverage) === "full")
    .slice(0, count)
    .map((s) => s.month)
}

export type Baseline = { months: string[]; total: number; buckets: Record<Bucket, number> }

/** Average month over `months` (rounded to the cent); undefined when there is nothing to compare with. */
export function baseline(summaries: readonly MonthSummary[], months: readonly string[], currency: string): Baseline | undefined {
  const chosen = summaries.filter((s) => s.currency === currency && months.includes(s.month))
  if (!chosen.length) return undefined
  const avg = (pick: (s: MonthSummary) => number) => Math.round(chosen.reduce((sum, s) => sum + pick(s), 0) / chosen.length)
  return {
    months: chosen.map((s) => s.month),
    total: avg((s) => s.total),
    buckets: Object.fromEntries(Object.keys(chosen[0].buckets).map((b) => [b, avg((s) => s.buckets[b])])),
  }
}

export function baselineLabel(months: readonly string[]): string {
  if (!months.length) return ""
  const sorted = [...months].sort()
  return sorted.length === 1 ? monthLabel(sorted[0], "short") : `${monthLabel(sorted[0], "short")} – ${monthLabel(sorted.at(-1)!, "short")}`
}

export function groupByMonth(rows: readonly LedgerTransaction[]): Map<string, LedgerTransaction[]> {
  const byMonth = new Map<string, LedgerTransaction[]>()
  for (const row of rows) {
    const month = row.date.slice(0, 7)
    byMonth.set(month, [...(byMonth.get(month) ?? []), row])
  }
  return byMonth
}

/** Running total by day: index 0 is the end of day 1. */
export function cumulativeByDay(rows: readonly LedgerTransaction[], month: string): number[] {
  const days = new Array<number>(daysInMonth(month)).fill(0)
  for (const row of rows) days[Number(row.date.slice(8, 10)) - 1] += row.amount
  for (let i = 1; i < days.length; i++) days[i] += days[i - 1]
  return days
}

export type PacePoint = { day: number; current?: number; previous?: number; typical?: number }

/**
 * Cumulative spending through the month for the month in view, the month before and the
 * typical month (mean of the baseline months' running totals). Shorter months hold their final total.
 */
export function paceSeries(
  month: string,
  byMonth: ReadonlyMap<string, readonly LedgerTransaction[]>,
  previous: string | undefined,
  typicalMonths: readonly string[],
  lastDay?: number,
): PacePoint[] {
  const at = (series: number[], day: number) => series[Math.min(day, series.length) - 1]
  const current = cumulativeByDay(byMonth.get(month) ?? [], month)
  const before = previous ? cumulativeByDay(byMonth.get(previous) ?? [], previous) : undefined
  const typical = typicalMonths.map((m) => cumulativeByDay(byMonth.get(m) ?? [], m))
  return current.map((_, i) => {
    const day = i + 1
    return {
      day,
      current: lastDay !== undefined && day > lastDay ? undefined : current[i],
      previous: before ? at(before, day) : undefined,
      typical: typical.length ? Math.round(typical.reduce((sum, s) => sum + at(s, day), 0) / typical.length) : undefined,
    }
  })
}

export type CategoryDelta = { bucket: Bucket; amount: number; typical: number; delta: number }

/** Each category's distance from its typical month, largest overspend first. */
export function categoryDeltas(summary: MonthSummary, typical: Baseline): CategoryDelta[] {
  return Object.keys(summary.buckets).filter((b) => summary.buckets[b] !== 0 || typical.buckets[b] !== 0)
    .map((bucket) => ({ bucket, amount: summary.buckets[bucket], typical: typical.buckets[bucket], delta: summary.buckets[bucket] - typical.buckets[bucket] }))
    .sort((a, b) => b.delta - a.delta)
}

const mostOf = (totals: ReadonlyMap<Bucket, number>) => [...totals].sort((a, b) => b[1] - a[1])[0][0]

export type Ranked = { key: string; label: string; total: number; count: number }

function rank(rows: readonly LedgerTransaction[], keyOf: (row: LedgerTransaction) => string, labelOf: (row: LedgerTransaction) => string): Ranked[] {
  const groups = new Map<string, Ranked>()
  for (const row of rows) {
    const key = keyOf(row)
    const entry = groups.get(key) ?? { key, label: labelOf(row), total: 0, count: 0 }
    entry.total += row.amount
    entry.count += 1
    groups.set(key, entry)
  }
  // Net refunds stay inside their group; groups that net to a credit are not "where money went".
  return [...groups.values()].filter((g) => g.total > 0).sort((a, b) => b.total - a.total || a.label.localeCompare(b.label))
}

/** Each with the category most of its money went to. */
export function byMerchant(rows: readonly LedgerTransaction[]): (Ranked & { bucket: Bucket })[] {
  const buckets = new Map<string, Map<Bucket, number>>()
  for (const row of rows) {
    const totals = buckets.get(businessOf(row)) ?? new Map<Bucket, number>()
    totals.set(row.bucket, (totals.get(row.bucket) ?? 0) + row.amount)
    buckets.set(businessOf(row), totals)
  }
  return rank(rows, businessOf, (r) => r.merchantName ?? merchantLabel(r.merchant))
    .map((ranked) => ({ ...ranked, bucket: mostOf(buckets.get(ranked.key)!) }))
}
export const byAccount = (rows: readonly LedgerTransaction[]) => rank(rows, (r) => r.accountId, (r) => r.account)

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

export type DayTotal = { key: string; label: string; total: number; count: number }

export function byDay(rows: readonly LedgerTransaction[], month: string): DayTotal[] {
  const days = Array.from({ length: daysInMonth(month) }, (_, i) => ({ key: String(i + 1), label: String(i + 1), total: 0, count: 0 }))
  for (const row of rows) {
    const day = days[Number(row.date.slice(8, 10)) - 1]
    day.total += row.amount
    day.count += 1
  }
  return days
}

/** Totals by weekday, Monday first (dates are calendar dates, read as UTC). */
export function byWeekday(rows: readonly LedgerTransaction[]): DayTotal[] {
  const days = WEEKDAYS.map((label) => ({ key: label, label, total: 0, count: 0 }))
  for (const row of rows) {
    const [y, m, d] = row.date.split("-").map(Number)
    const day = days[(new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7]
    day.total += row.amount
    day.count += 1
  }
  return days
}

export type Regular = { key: string; label: string; bucket: Bucket; seen: boolean[]; typical: number; total: number }

/**
 * Merchants charged in at least `minMonths` of `months` (newest first): rent, subscriptions,
 * groceries. `typical` is the median monthly amount over the months it appeared in.
 */
export function regularMerchants(byMonth: ReadonlyMap<string, readonly LedgerTransaction[]>, months: readonly string[], minMonths: number): Regular[] {
  const totals = new Map<string, { label: string; perMonth: number[]; buckets: Map<Bucket, number> }>()
  months.forEach((month, i) => {
    for (const row of byMonth.get(month) ?? []) {
      const entry = totals.get(businessOf(row)) ?? { label: row.merchantName ?? merchantLabel(row.merchant), perMonth: new Array<number>(months.length).fill(0), buckets: new Map() }
      entry.perMonth[i] += row.amount
      entry.buckets.set(row.bucket, (entry.buckets.get(row.bucket) ?? 0) + row.amount)
      totals.set(businessOf(row), entry)
    }
  })
  const median = (values: number[]) => {
    const sorted = [...values].sort((a, b) => a - b)
    const mid = sorted.length >> 1
    return sorted.length % 2 ? sorted[mid] : Math.round((sorted[mid - 1] + sorted[mid]) / 2)
  }
  return [...totals.entries()]
    .map(([key, { label, perMonth, buckets }]) => {
      const seen = perMonth.map((v) => v > 0)
      const bucket = mostOf(buckets)
      return { key, label, bucket, seen, typical: median(perMonth.filter((v) => v > 0)), total: perMonth.reduce((a, b) => a + b, 0) }
    })
    .filter((r) => r.seen.filter(Boolean).length >= minMonths)
    .sort((a, b) => b.typical - a.typical || a.label.localeCompare(b.label))
}

export type HistoryPoint = { month: string; label: string; amount: number; quality: MonthQuality }

/** One bucket's monthly amount over the newest `count` months, oldest → newest. */
export function bucketHistory(summaries: readonly MonthSummary[], bucket: Bucket | "total", currency: string, coverage: Coverage, count = 12): HistoryPoint[] {
  return summaries
    .filter((s) => s.currency === currency)
    .slice(0, count)
    .reverse()
    .map((s) => ({ month: s.month, label: monthLabel(s.month, "short"), amount: bucket === "total" ? s.total : s.buckets[bucket], quality: monthQuality(s.month, coverage) }))
}
