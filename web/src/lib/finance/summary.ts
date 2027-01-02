import { UNCATEGORIZED, SETTLEMENT_KIND, bucketOf, isSpendingKind, type Bucket } from "./categories"
import { homeCurrency } from "./home"

/** One row of `SELECT month,currency,kind,accepted_category,COUNT(*),SUM(amount_minor) ... GROUP BY ...`. */
export type GroupRow = {
  month: string
  currency: string
  kind: string
  accepted_category: string | null
  n: number
  total: number
}

export type MonthSummary = {
  month: string
  currency: string
  /** Spending per bucket in integer cents (refunds negative). */
  buckets: Record<Bucket, number>
  /** Same as finance ledger monthly `spending`: categories + uncategorized. */
  total: number
  /** card_settlement and excluded kinds, never part of `total`. */
  notSpending: Record<string, number>
  rowCount: number
}

/**
 * Pure mirror of LedgerDB.monthly(); newest month first, then currency. Every month has every one of `buckets`
 * (in this order), so months can be compared.
 */
export function summarize(rows: readonly GroupRow[], buckets: readonly Bucket[]): MonthSummary[] {
  const known = new Set(buckets)
  const groups = new Map<string, MonthSummary>()
  for (const row of rows) {
    const key = `${row.month}|${row.currency}`
    let entry = groups.get(key)
    if (!entry) {
      entry = { month: row.month, currency: row.currency, buckets: Object.fromEntries(buckets.map((b) => [b, 0])), total: 0, notSpending: {}, rowCount: 0 }
      groups.set(key, entry)
    }
    entry.rowCount += row.n
    if (row.kind === SETTLEMENT_KIND || !isSpendingKind(row.kind)) {
      entry.notSpending[row.kind] = (entry.notSpending[row.kind] ?? 0) + row.total
    } else {
      const bucket = bucketOf(row.accepted_category)
      entry.buckets[known.has(bucket) ? bucket : UNCATEGORIZED] += row.total
    }
  }
  for (const entry of groups.values()) {
    entry.total = Object.values(entry.buckets).reduce((sum, value) => sum + value, 0)
    if (!Number.isSafeInteger(entry.total)) throw new Error("Monthly total exceeds exact integer range")
  }
  return [...groups.values()].sort((a, b) =>
    a.month === b.month ? a.currency.localeCompare(b.currency) : b.month.localeCompare(a.month),
  )
}

/** Buckets ranked by spending across all months of one currency (largest first). */
export function rankBuckets(summaries: readonly MonthSummary[], currency: string): Bucket[] {
  const totals: Record<Bucket, number> = {}
  for (const summary of summaries) {
    if (summary.currency !== currency) continue
    for (const [bucket, total] of Object.entries(summary.buckets)) totals[bucket] = (totals[bucket] ?? 0) + total
  }
  return Object.keys(totals).filter((b) => totals[b] !== 0).sort((a, b) => totals[b] - totals[a])
}

/** The household's main currency, or the one with the most months if nothing is in it; the overview chart is per currency, never mixed. */
export function primaryCurrency(summaries: readonly MonthSummary[], main = homeCurrency()): string | undefined {
  if (summaries.some((s) => s.currency === main)) return main
  const counts = new Map<string, number>()
  for (const s of summaries) counts.set(s.currency, (counts.get(s.currency) ?? 0) + 1)
  return [...counts.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))[0]?.[0]
}

export function isMonth(value: string): boolean {
  return /^\d{4}-(0[1-9]|1[0-2])$/.test(value)
}
