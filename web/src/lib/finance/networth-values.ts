/**
 * Pure valuation for the Net Worth page (runs on server and client): confirmed quantity ×
 * latest quote, with staleness rules. Kept free of database code so client components can use it.
 */

import { homeCurrency } from "./home"
import { isCoin } from "./currencies"

export type Bucket = "cash" | "registered" | "equity" | "crypto"
export type QuoteLite = { priceMicros: number; currency: string; fetchedAt: string; source: string }
export type HoldingLite = { key: string; bucket: Bucket; kind: string; symbol?: string; units?: number; valueMinor: number; status: string }

/** Crypto trades 24/7; ETFs and FX only on trading days (a long weekend is fine). */
export function isStale(symbol: string, quote: QuoteLite | undefined, now: number): boolean {
  if (!quote) return true
  const age = now - Date.parse(quote.fetchedAt)
  return isCoin(symbol.split("-")[0]) ? age > 30 * 60_000 : age > 4 * 86_400_000
}

/** Value in cents of the household's main currency. Live when a quote exists for a confirmed quantity; otherwise the stored value. */
export function holdingValue(h: HoldingLite, quotes: Record<string, QuoteLite>): { minor: number; live: boolean } {
  const quote = h.symbol ? quotes[h.symbol] : undefined
  if (!quote || h.units === undefined || h.status === "pending") return { minor: h.valueMinor, live: false }
  if (h.kind === "coin") return { minor: Math.round((h.units / 1e8) * (quote.priceMicros / 1e6) * 100), live: true }
  if (h.kind === "cash") return { minor: Math.round(h.units * (quote.priceMicros / 1e6)), live: true }
  return { minor: h.valueMinor, live: false }
}

export function bucketTotals(holdings: HoldingLite[], quotes: Record<string, QuoteLite>, cashMinor: number): Record<Bucket, number> {
  const totals: Record<Bucket, number> = { cash: cashMinor, registered: 0, equity: 0, crypto: 0 }
  for (const h of holdings) totals[h.bucket] += holdingValue(h, quotes).minor
  return totals
}

export function money(minor: number, opts: { cents?: boolean; sign?: boolean; /** Else the household's main one. */ currency?: string } = {}): string {
  const sign = minor < 0 ? "−" : opts.sign && minor > 0 ? "+" : ""
  const abs = Math.abs(minor) / 100
  const digits = opts.cents ? 2 : 0
  return sign + new Intl.NumberFormat("en-CA", { style: "currency", currency: opts.currency ?? homeCurrency(), currencyDisplay: "narrowSymbol", minimumFractionDigits: digits, maximumFractionDigits: digits }).format(abs)
}

/** What stands before an amount: "$", "€", "PLN ". */
const sign = (currency: string) => new Intl.NumberFormat("en-CA", { style: "currency", currency, currencyDisplay: "narrowSymbol", maximumFractionDigits: 0 }).format(0).replace("0", "")

export function compactMoney(minor: number, currency = homeCurrency()): string {
  const abs = Math.abs(minor) / 100
  const text = abs >= 1000 ? `${(abs / 1000).toFixed(abs >= 100000 ? 0 : 1)}k` : `${Math.round(abs)}`
  return (minor < 0 ? "−" : "") + sign(currency) + text
}

export function pct(part: number, whole: number, digits = 0): string {
  return whole ? `${((part / whole) * 100).toFixed(digits)}%` : "—"
}

export function units(value: number, decimals = 8): string {
  return (value / 1e8).toFixed(decimals)
}

/** Days from `today` to `date` (both YYYY-MM-DD). */
export function daysUntil(date: string, today: string): number {
  return Math.round((Date.parse(date) - Date.parse(today)) / 86_400_000)
}
