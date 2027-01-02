// Mirrors finance/sorting/merchants.py merchant_key(). tests/merchants.test.ts asserts identical keys
// to the Python function for sample and (opt-in) live descriptions.

const ISSUER_SUFFIXES = [
  "Restaurants", "Transportation", "Retail and Grocery", "Personal and Household Expenses",
  "Professional and Financial Services", "Hotel, Entertainment and Recreation",
  "Home and Office Improvement", "Health and Education", "Foreign Currency Transactions",
  "Other Transactions",
]
const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")
const SUFFIX = new RegExp(`\\s+(?:${ISSUER_SUFFIXES.map(escape).join("|")})$`, "i")
const PROVINCES = new Set(["AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT", "CO", "CA", "US", "INTEAB"])
const PLACES = ["SAN FRANCISCO", "MONT-ROYAL", "TORONTO", "VANCOUVER", "MONTREAL", "OTTAWA", "WINNIPEG",
  "MISSISSAUGA", "VAUGHAN", "BARRIE", "ETOBICOKE", "OAKVILLE", "HUNTSVILLE", "AMSTERDAM",
  "INDIANAPOLIS", "EDMONTON", "NORTH YORK", "SCARBOROUGH", "MARKHAM", "RICHMOND HILL",
  "BRAMPTON", "CALGARY", "NEW YORK", "SEATTLE", "LONDON"]
export const PREFIXES = /^(?:TST-|SQ \*|SP |LS |PAYPAL \*|N2P\*V |MERPAGO\*|OCT\*)\s*/

const words = (s: string) => s.split(/\s+/).filter(Boolean)

/** Uppercase grouping key; stable for one merchant across store/location/reference noise. */
export function merchantKey(description: string | null | undefined): string {
  const raw = description ?? ""
  let text = words(raw).join(" ").replace(SUFFIX, "")
  const stripped = raw.trim()
  const gap = /\s{2,}/.exec(stripped)
  if (gap && !["e-Transfer", "VISA DEBIT", "INTL VISA"].some((p) => raw.startsWith(p))) {
    text = stripped.slice(0, gap.index).replace(SUFFIX, "")
  }
  text = text.toUpperCase()
  text = text.replace(/^E-TRANSFER SENT\s+(.*)\s+[A-Z0-9]{6}$/, "E-TRANSFER SENT $1")
  text = text.replace(/^(?:INTL )?VISA DEB(?:IT)? RETAIL PURCHASE\s+/, "")
  text = text.replace(/^RETAIL PURCHASE\s+\d+\s+/, "")
  text = text.replace(PREFIXES, "")
  text = text.replace(/\*\s*\S*\d\S*/g, "*")
  if (text.startsWith("PRESTO")) text = text.replace(/\/\S*$/, "")
  text = text.replace(/\b\d[\d.,]*\s+[A-Z]{3}\s+@\s+[\d.]+$/, "")
  text = text.replace(/#\s*\S*/g, " ")
  text = text.replace(/\b\S*\d\S*\b/g, " ")
  text = words(text).join(" ").replace(/[*\-/(,.\s]+$/, "")
  let changed = true
  while (changed && text) {
    changed = false
    const parts = text.split(" ")
    if (parts.length > 1 && PROVINCES.has(parts.at(-1)!)) {
      text = parts.slice(0, -1).join(" ")
      changed = true
      continue
    }
    for (const place of PLACES) {
      if (text.endsWith(" " + place) || (text.endsWith(place) && text.length > place.length + 3 && !text.startsWith(place))) {
        text = text.slice(0, -place.length).replace(/[ \-,]+$/, "")
        changed = true
        break
      }
    }
  }
  return words(text).join(" ") || raw.trim().toUpperCase()
}

/** Readable label for a merchant key: "AMZN MKTP CA*" → "Amzn Mktp Ca*". */
export function merchantLabel(key: string): string {
  return key.toLowerCase().replace(/(^|[\s\-/&*.'(])([a-z])/g, (_, sep: string, ch: string) => sep + ch.toUpperCase())
}

/** One business, whatever its branches are called on statements: by name, or by merchant key without one. */
export const businessOf = (row: { merchant: string; merchantName?: string }) => row.merchantName ?? row.merchant

/** `key` is a business as `businessOf` gives it; the transactions filter matches it the same way. */
export function merchantTransactionsHref(key: string, /** Every one its total was made from. */ currencies: readonly string[], months: readonly string[]): string {
  const query = new URLSearchParams({ merchant: key })
  for (const currency of currencies) query.append("currency", currency)
  for (const month of months) query.append("month", month)
  return `/transactions?${query}`
}
