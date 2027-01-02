const formatters = new Map<string, Intl.NumberFormat>()

function formatter(currency: string, compact: boolean): Intl.NumberFormat {
  const key = `${currency}:${compact}`
  let value = formatters.get(key)
  if (!value) {
    value = new Intl.NumberFormat("en-CA", {
      style: "currency",
      currency,
      currencyDisplay: "narrowSymbol",
      ...(compact
        ? { notation: "compact", minimumFractionDigits: 0, maximumFractionDigits: 1 }
        : { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
    })
    formatters.set(key, value)
  }
  return value
}

/**
 * Exact money from integer cents. Integer division keeps the value exact
 * (no float cents); only the final, already-exact two-decimal number is formatted.
 */
export function formatCents(cents: number, currency: string): string {
  if (!Number.isSafeInteger(cents)) throw new Error("Money must be integer cents")
  const sign = cents < 0 ? "-" : ""
  const abs = Math.abs(cents)
  const whole = Math.trunc(abs / 100)
  const fraction = abs % 100
  // Format a value with exactly two decimals that came from integers.
  const text = formatter(currency, false).format(Number(`${whole}.${String(fraction).padStart(2, "0")}`))
  return sign + text
}

/** Short axis labels ($1.2K). Display only; never used for totals. */
export function formatCompact(cents: number, currency: string): string {
  return formatter(currency, true).format(cents / 100)
}

export function formatChange(current: number, previous: number | undefined): string | null {
  if (previous === undefined || previous === 0) return null
  const pct = Math.round(((current - previous) / Math.abs(previous)) * 100)
  return `${pct > 0 ? "+" : ""}${pct}%`
}
