import "server-only"
import type { Db } from "./ledger"
import { bucketOf, isSpendingKind, type Bucket } from "./categories"

/** Read-only group queries. Groups are labels: they never change monthly totals. */

export type GroupSummary = {
  id: string
  name: string
  description: string | null
  color: string | null
  emoji: string | null
  /** File name of its picture, served by /api/group-photo. */
  photo: string | null
  startDate: string | null
  endDate: string | null
  archived: boolean
  createdAt: string
  count: number
  firstDate?: string
  lastDate?: string
  /** Net spending (refunds included) per currency. */
  spending: Record<string, number>
}

type RawGroup = {
  id: string; name: string; description: string | null; color: string | null; emoji: string | null; photo: string | null; start_date: string | null; end_date: string | null
  archived: number; created_at: string; n: number; first: string | null; last: string | null
}

async function summaries(db: Db, where: string, args: string[]): Promise<GroupSummary[]> {
  const rows = (await db
    .prepare(
      `SELECT g.id, g.name, g.description, g.color, g.emoji, g.photo, g.start_date, g.end_date, g.archived, g.created_at,
              COUNT(t.id) AS n, MIN(t.date) AS first, MAX(t.date) AS last
       FROM groups g LEFT JOIN group_transactions gt ON gt.group_id = g.id LEFT JOIN transactions t ON t.id = gt.transaction_id
       ${where} GROUP BY g.id ORDER BY g.archived, COALESCE(g.start_date, MIN(t.date), g.created_at) DESC, g.name`,
    )
    .all(...args)) as RawGroup[]
  const totals = (await db
    .prepare(
      `SELECT gt.group_id, t.currency, t.kind, SUM(t.amount_minor) AS total FROM group_transactions gt
       JOIN transactions t ON t.id = gt.transaction_id GROUP BY gt.group_id, t.currency, t.kind`,
    )
    .all()) as { group_id: string; currency: string; kind: string; total: number }[]
  return rows.map((g) => {
    const spending: Record<string, number> = {}
    for (const t of totals) if (t.group_id === g.id && isSpendingKind(t.kind)) spending[t.currency] = (spending[t.currency] ?? 0) + t.total
    return {
      id: g.id, name: g.name, description: g.description, color: g.color, emoji: g.emoji, photo: g.photo, startDate: g.start_date, endDate: g.end_date,
      archived: g.archived === 1, createdAt: g.created_at, count: g.n, firstDate: g.first ?? undefined, lastDate: g.last ?? undefined, spending,
    }
  })
}

export async function listGroups(db: Db, { archived = false }: { archived?: boolean } = {}): Promise<GroupSummary[]> {
  return (await summaries(db, archived ? "" : "WHERE g.archived = 0", []))
}

export async function getGroup(db: Db, id: string): Promise<GroupSummary | undefined> {
  return (await summaries(db, "WHERE g.id = ?", [id]))[0]
}

/** Spending per category (net, per currency) and the non-spending rows' count, for one group. */
export async function groupBreakdown(db: Db, id: string): Promise<{ buckets: { bucket: Bucket; currency: string; total: number; count: number }[]; notSpending: number }> {
  const rows = (await db
    .prepare(
      `SELECT t.kind, t.accepted_category, t.currency, SUM(t.amount_minor) AS total, COUNT(*) AS n FROM group_transactions gt
       JOIN transactions t ON t.id = gt.transaction_id WHERE gt.group_id = ? GROUP BY t.kind, t.accepted_category, t.currency`,
    )
    .all(id)) as { kind: string; accepted_category: string | null; currency: string; total: number; n: number }[]
  const map = new Map<string, { bucket: Bucket; currency: string; total: number; count: number }>()
  let notSpending = 0
  for (const r of rows) {
    if (!isSpendingKind(r.kind)) {
      notSpending += r.n
      continue
    }
    const bucket = bucketOf(r.accepted_category)
    const key = `${bucket}|${r.currency}`
    const entry = map.get(key) ?? { bucket, currency: r.currency, total: 0, count: 0 }
    entry.total += r.total
    entry.count += r.n
    map.set(key, entry)
  }
  return { buckets: [...map.values()].sort((a, b) => b.total - a.total), notSpending }
}

/** Open groups for "add to group" pickers. */
export async function groupOptions(db: Db): Promise< { id: string; name: string; emoji: string | null }[]> {
  // Plain objects only: Client Components reject anything else.
  const rows = (await db.prepare("SELECT id, name, emoji FROM groups WHERE archived = 0 ORDER BY name").all()) as { id: string; name: string; emoji: string | null }[]
  return rows.map((r) => ({ id: r.id, name: r.name, emoji: r.emoji }))
}
