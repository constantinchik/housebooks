import "server-only"
import { findBrand, brandIndex, type Brand, type BrandSetting } from "./brands"
import { isSpendingKind, spendingOn, bucketOf, type Bucket, type TypeChoice } from "./categories"
import type { Db } from "./ledger"
import { displayName, merchantNames } from "./names"

/** What the admin changed or added; the rest are the app's defaults. */
export async function readBrandSettings(db: Db): Promise<BrandSetting[]> {
  return (await db.prepare("SELECT id, name, match_json, color, logo, hidden FROM brand_settings ORDER BY id").all()).map((r) => ({
    id: String(r.id), name: r.name as string | null, match: r.match_json ? JSON.parse(String(r.match_json)) as string[] : null,
    color: r.color as string | null, logo: r.logo as string | null, hidden: r.hidden === 1,
  }))
}

export type BrandUse = { brand: Brand; count: number; /** The names it was found under, most used first. */ names: string[]; type?: TypeChoice }
export type Unbranded = { name: string; count: number; type: TypeChoice }

type Tally = Map<Bucket, number>
/** The category most of a shop's transactions are in. */
const usual = (sorted: Tally) => { const [most] = [...sorted].sort((a, b) => b[1] - a[1]); return most && spendingOn(most[0]) }

/** People, not shops: e-transfers, handles and email addresses. */
const PERSONAL = /^(?:(?:interac\s+)?e-?transfer\b|@\S+$|\S+@\S+$)/i

/** Brands that occur in the viewer's transactions and receipts (and every changed one), and the shops without one. */
export async function readBrandUse(db: Db): Promise<{ used: BrandUse[]; without: Unbranded[]; unused: number }> {
  const index = brandIndex(await readBrandSettings(db))
  const merchants = await merchantNames(db)
  const rows = (await db.prepare(
    `SELECT t.description, n.name AS own_name, t.kind, t.accepted_category, COUNT(*) AS n FROM transactions t
       LEFT JOIN transaction_names n ON n.transaction_id = t.id GROUP BY t.description, n.name, t.kind, t.accepted_category`,
  ).all()) as { description: string; own_name: string | null; kind: string; accepted_category: string | null; n: number }[]
  const receipts = (await db.prepare("SELECT merchant, COUNT(*) AS n FROM records WHERE merchant IS NOT NULL GROUP BY merchant").all()) as { merchant: string; n: number }[]
  const found = new Map<string, { brand: Brand; count: number; names: Map<string, number>; sorted: Tally }>(index.brands.filter((b) => b.edited).map((brand) => [brand.id, { brand, count: 0, names: new Map(), sorted: new Map() }]))
  const without = new Map<string, { count: number; sorted: Tally }>()
  const add = (brand: Brand, name: string, seen: number, count: number) => {
    const entry = found.get(brand.id) ?? { brand, count: 0, names: new Map<string, number>(), sorted: new Map() as Tally }
    entry.count += count
    entry.names.set(name, (entry.names.get(name) ?? 0) + seen)
    found.set(brand.id, entry)
    return entry.sorted
  }
  for (const row of rows) {
    const { name } = displayName(row.description, row.own_name, merchants)
    const brand = findBrand(index, name, row.description)
    const spending = isSpendingKind(row.kind)
    let sorted: Tally | undefined
    if (brand) sorted = add(brand, name, row.n, row.n)
    else if (spending && !PERSONAL.test(row.description)) {
      const entry = without.get(name) ?? { count: 0, sorted: new Map() as Tally }
      entry.count += row.n
      without.set(name, entry)
      sorted = entry.sorted
    }
    const bucket = bucketOf(row.accepted_category)
    if (spending) sorted?.set(bucket, (sorted.get(bucket) ?? 0) + row.n)
  }
  // A shop known only from its email has a logo on Inventory, so it is listed too.
  for (const row of receipts) {
    const brand = findBrand(index, row.merchant)
    if (brand) add(brand, row.merchant, row.n, 0)
  }
  const used = [...found.values()].map(({ brand, count, names, sorted }) => ({ brand, count, type: usual(sorted), names: [...names].sort((a, b) => b[1] - a[1]).map(([name]) => name) }))
    .sort((a, b) => b.count - a.count || a.brand.name.localeCompare(b.brand.name))
  return {
    used, unused: index.brands.length - used.length,
    without: [...without].map(([name, { count, sorted }]) => ({ name, count, type: usual(sorted)! })).sort((a, b) => b.count - a.count || a.name.localeCompare(b.name)),
  }
}
