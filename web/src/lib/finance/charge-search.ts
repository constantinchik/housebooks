/** Fuzzy search over charges for a receipt: every word typed must fit something on the row. */

export type Searchable = { id: string; date: string; amount: number; name: string; description: string; account: string }
export type Wanted = { amount: number | null; date: string | null }

const MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]

function plain(text: string): string {
  return text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase()
}

function words(text: string): string[] {
  return plain(text).match(/[\p{L}\p{N}]+/gu) ?? []
}

/** Typing mistakes between two words (a swapped pair counts once); gives up past `limit`. */
function mistakes(a: string, b: string, limit: number): number {
  if (Math.abs(a.length - b.length) > limit) return limit + 1
  let before: number[] = []
  let last = Array.from({ length: b.length + 1 }, (_, i) => i)
  for (let i = 1; i <= a.length; i++) {
    const row = [i]
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(last[j] + 1, row[j - 1] + 1, last[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1))
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) row[j] = Math.min(row[j], before[j - 2] + 1)
    }
    before = last
    last = row
  }
  return last[b.length]
}

function fitWord(term: string, rowWords: string[], compact: string): number {
  let best = 0
  for (const word of rowWords) {
    if (word === term) return 10
    if (word.startsWith(term)) best = Math.max(best, 8)
  }
  if (best) return best
  if (term.length >= 3 && compact.includes(term)) return 6
  // Short words must be spelled right, or everything would match.
  const limit = term.length >= 8 ? 2 : term.length >= 4 && /\p{L}/u.test(term) && !/\d/.test(term) ? 1 : 0
  if (!limit) return 0
  for (const word of rowWords) {
    const near = Math.min(mistakes(term, word, limit), mistakes(term, word.slice(0, term.length), limit))
    if (near <= limit) best = Math.max(best, 5 - near)
  }
  return best
}

function fit(term: string, row: Searchable, rowWords: string[], compact: string): number {
  const id = row.id.toLowerCase()
  if (term === id) return 100
  if (/^t\d+$/.test(term) && id.startsWith(term)) return 20
  const figure = term.replace(/^-?\$/, "").replace(/,(?=\d{3}(\D|$))/g, "").replace(/^-/, "")
  if (/^\d+(\.\d{0,2})?$/.test(figure)) {
    const amount = (Math.abs(row.amount) / 100).toFixed(2)
    if (amount === figure || amount === `${figure}.00`) return 12
    if (amount.startsWith(figure)) return 7
    if (id === `t${figure.padStart(4, "0")}`) return 9
    if (figure.includes(".")) return 0
  }
  if (/^\d{4}-\d{0,2}(-\d{0,2})?$/.test(term)) return row.date.startsWith(term) ? 10 : 0
  // "e-transfer" and "a&w" are several words on the row, or one run together.
  const parts = words(term)
  if (!parts.length) return 1
  const scores = parts.map((part) => fitWord(part, rowWords, compact))
  return scores.every(Boolean) ? Math.max(...scores) : fitWord(parts.join(""), rowWords, compact)
}

/** Smaller is closer to the receipt: 1 is about three days, or 5% of the amount. */
function distance(row: Searchable, wanted: Wanted): number {
  const days = wanted.date ? Math.abs(Date.parse(row.date) - Date.parse(wanted.date)) / 86_400_000 : 0
  const off = wanted.amount ? Math.abs(row.amount - wanted.amount) / Math.abs(wanted.amount) : 0
  return days / 3 + off * 20
}

/** Best rows first. Without a query: the charges closest to the receipt's amount and date. */
export function searchCharges<T extends Searchable>(rows: readonly T[], query: string, wanted: Wanted, limit = 25): T[] {
  const terms = plain(query).split(/\s+/).filter(Boolean).slice(0, 8)
  const scored: { row: T; score: number; far: number }[] = []
  for (const row of rows) {
    let score = 0
    if (terms.length) {
      const month = MONTHS[Number(row.date.slice(5, 7)) - 1] ?? ""
      const text = `${row.name} ${row.description} ${row.account}`
      const rowWords = [...words(text), month, String(Number(row.date.slice(8, 10))), row.date.slice(0, 4)]
      const compact = words(text).join("")
      const scores = terms.map((term) => fit(term, row, rowWords, compact))
      if (scores.some((s) => s === 0)) continue
      score = scores.reduce((sum, s) => sum + s, 0)
    } else if (row.amount <= 0) continue
    scored.push({ row, score, far: distance(row, wanted) })
  }
  return scored.sort((a, b) => b.score - a.score || a.far - b.far || a.row.id.localeCompare(b.row.id)).slice(0, limit).map((s) => s.row)
}
