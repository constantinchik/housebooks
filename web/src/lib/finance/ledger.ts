import "server-only"
import type { PoolClient } from "pg"
import { UNCATEGORIZED, bucketOf, isSpendingKind, type Bucket } from "./categories"
import { displayName, merchantNames } from "./names"
import { merchantKey } from "./merchants"
import { currentView } from "./person-view"
import { closeLedgerPools, databaseUrl, LedgerError, pool } from "./pool"
import { currentViewer } from "./session"
import { homeFrom, setHome } from "./home"
import { setHouseholdZone } from "./zone"
import { summarize, type GroupRow, type MonthSummary } from "./summary"

export const SCHEMA_VERSION = 37

export { LedgerError, closeLedgerPools, databaseUrl }

/** One row as returned by the ledger (column → value). */
export type Row = Record<string, unknown>

/** The read API pages use: `(await db.prepare(sql).get(...))` / `.all(...)`, with `?` placeholders. */
export type Db = {
  prepare(sql: string): { get(...params: unknown[]): Promise<Row | undefined>; all(...params: unknown[]): Promise<Row[]> }
}

/** `?` placeholders → `$1…`, skipping quoted text. */
export function translate(sql: string): string {
  let out = ""
  let quote: string | null = null
  let n = 0
  for (const ch of sql) {
    if (quote) {
      out += ch
      if (ch === quote) quote = null
    } else if (ch === "'" || ch === '"') {
      quote = ch
      out += ch
    } else if (ch === "?") {
      out += `$${++n}`
    } else {
      out += ch
    }
  }
  return out
}

export function clientDb(client: Pick<PoolClient, "query">): Db {
  return {
    prepare(sql: string) {
      const text = translate(sql)
      return {
        async get(...params: unknown[]) {
          return (await client.query(text, params)).rows[0] as Row | undefined
        },
        async all(...params: unknown[]) {
          return (await client.query(text, params)).rows as Row[]
        },
      }
    },
  }
}

/** Who the database should show rows for (row-level security, schema 14). */
export type LedgerViewer = {
  subject?: string; authOff?: boolean
  /** Whose rows: "" the viewer's own, a person id, or "household" for everyone they may see (schema 20). */
  view?: string
}

/**
 * One consistent, read-only snapshot for every query of a page, limited by the database to
 * the signed-in viewer's rows (and what others granted them). finance-api remains the only
 * writer; any write here fails. Without an explicit `url` (production) the viewer always comes
 * from the request; tests pass a `url` and, when they test isolation, a `viewer`.
 */
export async function withLedger<T>(read: (db: Db) => Promise<T>, url?: string, viewer?: LedgerViewer): Promise<T> {
  const who: LedgerViewer | undefined = viewer ?? (url === undefined ? { ...(await currentViewer()), view: await currentView() } : undefined)
  let client: PoolClient
  try {
    client = await pool(url ?? databaseUrl()).connect()
  } catch (error) {
    if (error instanceof LedgerError) throw error
    console.error("[finance-web] ledger connection failed:", error instanceof Error ? `${error.name}: ${error.message}` : error)
    throw new LedgerError("The ledger database is unreachable. Check finance-db.")
  }
  try {
    await client.query("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    try {
      if (who) {
        await client.query("SELECT set_config('finance.subject', $1, true), set_config('finance.person', $2, true), set_config('finance.view', $3, true)", [who.subject ?? "", who.authOff ? "first" : "", who.view ?? ""])
      }
      const db = clientDb(client)
      const has = async (name: string) => Boolean((await db.prepare("SELECT to_regclass(?) IS NOT NULL AS ok").get(name))?.ok)
      const version = (await has("schema_migrations")) ? Number((await db.prepare("SELECT MAX(version) AS v FROM schema_migrations").get())?.v) : null
      if (version !== SCHEMA_VERSION) {
        throw new LedgerError(`Unsupported ledger schema ${version}; this app reads schema ${SCHEMA_VERSION}.`)
      }
      if (!(await has("monthly_transactions"))) throw new LedgerError("Ledger is missing the monthly_transactions view.")
      if (who) {
        const chosen = new Map((await db.prepare("SELECT key, value FROM household_settings").all()).map((r) => [String(r.key), String(r.value)]))
        setHouseholdZone(chosen.get("timezone"))
        setHome(homeFrom(chosen))
      }
      return await read(db)
    } finally {
      await client.query("ROLLBACK")
    }
  } finally {
    client.release()
  }
}

export async function monthlySummaries(db: Db): Promise<MonthSummary[]> {
  const rows = (await db
    .prepare(
      `SELECT month, currency, kind, accepted_category, COUNT(*) AS n, SUM(amount_minor) AS total
       FROM monthly_transactions GROUP BY month, currency, kind, accepted_category`,
    )
    .all()) as GroupRow[]
  const buckets = (await db.prepare("SELECT id FROM categories WHERE removed_at IS NULL ORDER BY position, id").all()).map((r) => String(r.id))
  return summarize(rows, [...buckets, UNCATEGORIZED])
}

export type LedgerTransaction = {
  id: string
  date: string
  description: string
  amount: number
  currency: string
  kind: string
  bucket: Bucket
  account: string
  accountId: string
  institution: string
  /** finance/sorting/merchants.py merchant_key of the description (groups one merchant's rows). */
  merchant: string
  /** The merchant's name, if it has one: the same business under several statement texts shares it. */
  merchantName?: string
}

async function monthRows(db: Db, month?: string): Promise<LedgerTransaction[]> {
  const rows = (await db
    .prepare(
      `SELECT t.id, t.date, t.description, t.amount_minor, t.currency, t.kind, t.accepted_category,
              a.id AS account_id, a.institution, a.name, n.name AS own_name
       FROM transactions t JOIN accounts a ON a.id = t.account_id
       LEFT JOIN transaction_names n ON n.transaction_id = t.id
       WHERE ?::text IS NULL OR substr(t.date, 1, 7) = ?
       ORDER BY t.date, t.position, t.id`,
    )
    .all(month ?? null, month ?? null)) as {
    id: string
    date: string
    description: string
    amount_minor: number
    currency: string
    kind: string
    accepted_category: string | null
    account_id: string
    institution: string
    name: string
    own_name: string | null
  }[]
  const merchants = (await merchantNames(db))
  return rows.map((row) => ({
    merchantName: merchants.get(merchantKey(row.description))?.name,
    id: row.id,
    date: row.date,
    description: displayName(row.description, row.own_name, merchants).name,
    amount: row.amount_minor,
    currency: row.currency,
    kind: row.kind,
    bucket: bucketOf(row.accepted_category),
    account: row.name && row.name !== row.account_id ? row.name : row.institution,
    accountId: row.account_id,
    institution: row.institution,
    merchant: merchantKey(row.description),
  }))
}

/** All spending rows of one month (every bucket). */
export async function spendingTransactions(db: Db, month: string): Promise<LedgerTransaction[]> {
  return (await monthRows(db, month)).filter((row) => isSpendingKind(row.kind))
}

/** Spending rows of one month in one bucket (the rows behind a category total). */
export async function bucketTransactions(db: Db, month: string, bucket: Bucket): Promise<LedgerTransaction[]> {
  return (await monthRows(db, month)).filter((row) => isSpendingKind(row.kind) && row.bucket === bucket)
}

/** Every spending row in the ledger, oldest first (insights across months). */
export async function allSpendingTransactions(db: Db): Promise<LedgerTransaction[]> {
  return (await monthRows(db)).filter((row) => isSpendingKind(row.kind))
}

export type Coverage = {
  earliest?: string
  latest?: string
  /** Distinct accounts with any transaction, per month. */
  accounts: Record<string, number>
}

/** How much of the ledger each month covers: the edges and the number of accounts seen. */
export async function ledgerCoverage(db: Db): Promise<Coverage> {
  const edges = (await db.prepare("SELECT MIN(date) AS earliest, MAX(date) AS latest FROM transactions").get()) as { earliest: string | null; latest: string | null }
  const rows = (await db
    .prepare("SELECT substr(date, 1, 7) AS month, COUNT(DISTINCT account_id) AS n FROM transactions GROUP BY month")
    .all()) as { month: string; n: number }[]
  return { earliest: edges.earliest ?? undefined, latest: edges.latest ?? undefined, accounts: Object.fromEntries(rows.map((r) => [r.month, r.n])) }
}

/** Card payments, transfers, income and crypto movements of one month. */
export async function notSpendingTransactions(db: Db, month: string): Promise<LedgerTransaction[]> {
  return (await monthRows(db, month)).filter((row) => !isSpendingKind(row.kind))
}

/** Latest transaction date in the ledger (YYYY-MM-DD), or undefined when empty. */
export async function latestTransactionDate(db: Db): Promise<string | undefined> {
  const row = (await db.prepare("SELECT MAX(date) AS latest FROM transactions").get()) as { latest: string | null }
  return row.latest ?? undefined
}

/** When the ledger last changed: the newest audited write or statement decision. */
export async function ledgerUpdatedAt(db: Db): Promise<Date | null> {
  const row = await db
    .prepare(
      `SELECT MAX(at) AS at FROM (SELECT MAX(created_at) AS at FROM corrections UNION ALL SELECT MAX(created_at) FROM wealth_events
       UNION ALL SELECT MAX(created_at) FROM group_events UNION ALL SELECT MAX(created_at) FROM name_events UNION ALL SELECT MAX(updated_at) FROM merchant_auto_names
       UNION ALL SELECT MAX(created_at) FROM statement_dispositions) t`,
    )
    .get()
  return row?.at ? new Date(String(row.at)) : null
}
