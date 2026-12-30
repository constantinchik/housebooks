import "server-only"
import { cache } from "react"
import { categoryIndex, type Categories, type Category } from "./categories"
import { withLedger, type Db } from "./ledger"

export async function readCategories(db: Db): Promise<Category[]> {
  return (await db.prepare("SELECT id, name, meaning, icon, color, removed_at, moved_to, original_name FROM categories ORDER BY position, id").all()).map((r) => ({
    id: String(r.id), name: String(r.name), meaning: String(r.meaning), icon: String(r.icon), color: Number(r.color), removed: r.removed_at !== null, movedTo: r.moved_to as string | null, originalName: r.original_name as string | null,
  }))
}

/** How many transactions each category has, among those the viewer may see. */
export async function categoryCounts(db: Db): Promise<Record<string, number>> {
  const rows = await db.prepare("SELECT accepted_category AS id, COUNT(*) AS n FROM transactions WHERE kind = 'spending' AND accepted_category IS NOT NULL GROUP BY accepted_category").all()
  return Object.fromEntries(rows.map((r) => [String(r.id), Number(r.n)]))
}

/** Transactions a removed category left unsorted, which the AI leaves alone until asked, on the viewer's own accounts. */
export async function leftUnsorted(db: Db): Promise<{ mine: number; ai: boolean }> {
  const row = await db.prepare(`SELECT COUNT(DISTINCT t.id) AS n, COALESCE((SELECT ai_parsing FROM people WHERE id = finance_viewer()), 0) AS ai
    FROM category_removal_rows h JOIN transactions t ON t.id = h.transaction_id WHERE h.released = 0 AND t.kind = 'spending' AND t.accepted_category IS NULL
      AND finance_viewer() = (SELECT person_id FROM account_owners o WHERE o.account_id = t.account_id ORDER BY share_bp DESC, person_id LIMIT 1)`).get()
  return { mine: Number(row?.n ?? 0), ai: Number(row?.ai) === 1 }
}

/** The categories for a page, read once per request. */
export const loadCategories = cache(async (): Promise<Categories> => categoryIndex(await withLedger(readCategories)))
