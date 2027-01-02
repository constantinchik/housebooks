import "server-only"
import type { Db } from "./ledger"

type SQLInputValue = string | number | null | string[]
import { EXCLUDED_KINDS, SETTLEMENT_KIND, UNCATEGORIZED, bucketOf, categoryIndex, isSpendingKind, type Bucket, type Categories } from "./categories"
import { readCategories } from "./category-list"
import { isCoin } from "./currencies"
import { businessOf, merchantKey } from "./merchants"
import { formatCents } from "./money"
import { displayName, merchantNames, type MerchantName, type Renamed } from "./names"
import { householdZone } from "./zone"

/**
 * Read-only queries for the entity pages (statements, accounts, transactions).
 * Everything runs inside the caller's `withLedger` snapshot.
 */

/** Statement ↔ transaction membership: native parser rows plus attached CSV rows. */
const STATEMENT_TXN = `statement_txn AS (
  SELECT source_id, transaction_id FROM statement_rows WHERE transaction_id IS NOT NULL
  UNION SELECT source_id, transaction_id FROM transaction_sources)`

/** Fields a person can override from the UI (and finance ledger correct). */
const OVERRIDABLE = "('accepted_category','kind')"

export type Balance = { symbol: string; opening?: number; closing?: number; debit?: number; credit?: number }

export type StatementRow = {
  id: number
  accountId: string
  accountName: string
  institution: string
  period: string
  filename: string
  sha256: string
  /** "Statements", or "Exports" for a full-history export (rows no statement covers yet). */
  kind: string
  format?: string
  periodStart?: string
  periodEnd?: string
  parserVersion?: string
  registeredAt?: string
  transactions: number
  assetRows: number
  /** Sum of positive (money out / charges) and negative (money in / credits) linked amounts, by currency. */
  totals: Record<string, { out: number; in: number }>
  balance?: Balance
}

export type StatementFilter = { accounts?: string[]; institution?: string; format?: string; year?: string }

type RawStatement = {
  id: number; account_id: string; name: string; institution: string; period: string; filename: string; sha256: string
  kind: string; metadata_json: string; format: string | null; period_start: string | null; period_end: string | null
  controls_json: string | null; parser_version: string | null; n: number; assets: number
}

function parseJson<T>(text: string | null | undefined): T | undefined {
  if (!text) return undefined
  try {
    return JSON.parse(text) as T
  } catch {
    return undefined
  }
}

function integer(value: unknown): number | undefined {
  return typeof value === "number" && Number.isSafeInteger(value) ? value : undefined
}

/** Statement-level balances from the parser's controls (integer minor units per symbol). */
export function balancesOf(controlsJson: string | null | undefined): Balance[] {
  const controls = parseJson<{ balances?: unknown }>(controlsJson)
  if (!controls || !Array.isArray(controls.balances)) return []
  return controls.balances.flatMap((entry) => {
    if (!entry || typeof entry !== "object") return []
    const e = entry as Record<string, unknown>
    const symbol = typeof e.symbol === "string" ? e.symbol : undefined
    if (!symbol) return []
    return [{ symbol, opening: integer(e.opening), closing: integer(e.closing), debit: integer(e.debit), credit: integer(e.credit) }]
  })
}

async function statementTotals(db: Db, ids: number[]): Promise<Map<number, Record<string, { out: number; in: number }>>> {
  const result = new Map<number, Record<string, { out: number; in: number }>>()
  if (!ids.length) return result
  const rows = (await db
    .prepare(
      `WITH ${STATEMENT_TXN}
       SELECT st.source_id, t.currency,
              SUM(CASE WHEN t.amount_minor > 0 AND t.kind <> 'not_real' THEN t.amount_minor ELSE 0 END) AS out_minor,
              SUM(CASE WHEN t.amount_minor < 0 AND t.kind <> 'not_real' THEN -t.amount_minor ELSE 0 END) AS in_minor
       FROM statement_txn st JOIN transactions t ON t.id = st.transaction_id
       WHERE st.source_id IN (${ids.map(() => "?").join(",")})
       GROUP BY st.source_id, t.currency`,
    )
    .all(...ids)) as { source_id: number; currency: string; out_minor: number; in_minor: number }[]
  for (const row of rows) {
    const totals = result.get(row.source_id) ?? {}
    totals[row.currency] = { out: row.out_minor, in: row.in_minor }
    result.set(row.source_id, totals)
  }
  return result
}

function primaryBalance(balances: Balance[], currencies: string[]): Balance | undefined {
  return balances.find((b) => currencies.includes(b.symbol)) ?? balances.find((b) => !isCoin(b.symbol)) ?? balances[0]
}

export async function listStatements(db: Db, filter: StatementFilter = {}): Promise<StatementRow[]> {
  const where = ["s.kind IN ('Statements', 'Exports')", "p.plan IS DISTINCT FROM 'CASH_ON_HAND'"]
  const args: SQLInputValue[] = []
  if (filter.accounts?.length) {
    where.push(`s.account_id IN (${filter.accounts.map(() => "?").join(",")})`)
    args.push(...filter.accounts)
  }
  if (filter.institution) {
    where.push("a.institution = ?")
    args.push(filter.institution)
  }
  if (filter.format) {
    where.push("d.format = ?")
    args.push(filter.format)
  }
  if (filter.year) {
    where.push("substr(s.period, 1, 4) = ?")
    args.push(filter.year)
  }
  const rows = (await db
    .prepare(
      `WITH ${STATEMENT_TXN}
       SELECT s.id, s.account_id, a.name, a.institution, s.period, s.filename, s.sha256, s.kind, s.metadata_json,
              d.format, d.period_start, d.period_end, d.controls_json, d.parser_version,
              (SELECT COUNT(DISTINCT transaction_id) FROM statement_txn st WHERE st.source_id = s.id) AS n,
              (SELECT COUNT(*) FROM statement_rows r WHERE r.source_id = s.id AND r.asset_event_id IS NOT NULL) AS assets
       FROM sources s JOIN accounts a ON a.id = s.account_id
       LEFT JOIN account_plans p ON p.account_id = a.id
       LEFT JOIN statement_documents d ON d.source_id = s.id
       WHERE ${where.join(" AND ")}
       ORDER BY s.period DESC, a.institution, a.name, s.id DESC`,
    )
    .all(...args)) as RawStatement[]
  const totals = (await statementTotals(db, rows.map((r) => r.id)))
  return rows.map((row) => toStatement(row, totals.get(row.id) ?? {}))
}

function toStatement(row: RawStatement, totals: Record<string, { out: number; in: number }>): StatementRow {
  const meta = parseJson<{ registered_at?: string }>(row.metadata_json)
  return {
    id: row.id,
    accountId: row.account_id,
    accountName: row.name,
    institution: row.institution,
    period: row.period,
    filename: row.filename,
    sha256: row.sha256,
    kind: row.kind,
    format: row.format ?? undefined,
    periodStart: row.period_start ?? undefined,
    periodEnd: row.period_end ?? undefined,
    parserVersion: row.parser_version ?? undefined,
    registeredAt: meta?.registered_at,
    transactions: row.n,
    assetRows: row.assets,
    totals,
    balance: primaryBalance(balancesOf(row.controls_json), Object.keys(totals)),
  }
}

export type StatementFacets = { accounts: { id: string; name: string; institution: string }[]; institutions: string[]; formats: string[]; years: string[] }

export async function statementFacets(db: Db): Promise<StatementFacets> {
  const accounts = (await db.prepare(`SELECT a.id, a.name, a.institution FROM accounts a
    LEFT JOIN account_plans p ON p.account_id = a.id WHERE p.plan IS DISTINCT FROM 'CASH_ON_HAND'
    ORDER BY a.institution, a.name`).all()) as StatementFacets["accounts"]
  const formats = ((await db.prepare("SELECT DISTINCT format FROM statement_documents ORDER BY format").all()) as { format: string }[]).map((r) => r.format)
  const years = ((await db.prepare("SELECT DISTINCT substr(period, 1, 4) AS y FROM sources WHERE kind = 'Statements' ORDER BY y DESC").all()) as { y: string }[]).map((r) => r.y)
  return { accounts, institutions: [...new Set(accounts.map((a) => a.institution))], formats, years }
}

/** Months between consecutive statement periods of one account that have no statement. */
export function missingPeriods(periods: readonly string[]): string[] {
  const sorted = [...new Set(periods)].sort()
  if (sorted.length < 2) return []
  const have = new Set(sorted)
  const missing: string[] = []
  let [year, month] = sorted[0].split("-").map(Number)
  const last = sorted[sorted.length - 1]
  for (;;) {
    month += 1
    if (month > 12) {
      month = 1
      year += 1
    }
    const key = `${year}-${String(month).padStart(2, "0")}`
    if (key >= last) break
    if (!have.has(key)) missing.push(key)
  }
  return missing
}

function nextPeriod(period: string): string {
  const [year, month] = period.split("-").map(Number)
  return month === 12 ? `${year + 1}-01` : `${year}-${String(month + 1).padStart(2, "0")}`
}

export type ChecklistStatus = "added" | "missing" | "upcoming" | "settled"
export type ChecklistItem = { accountId: string; status: ChecklistStatus; statements: StatementRow[]; waiver?: StatementWaiver; /** Not overdue before this day ("YYYY-MM-DD"). */ snoozedUntil?: string }
export type ChecklistMonth = { period: string; items: ChecklistItem[]; added: number; missing: number; upcoming: number; settled: number }

export type WaiverReason = "no_activity" | "unavailable" | "other"
export type StatementWaiver = { reason: WaiverReason; note?: string; /** "YYYY-MM-DD". */ settledAt?: string }
export const WAIVER_LABELS: Record<WaiverReason, string> = {
  no_activity: "No activity, so no statement",
  unavailable: "Statement can't be obtained",
  other: "No statement",
}

/** The owner's calendar day of a stored UTC timestamp. */
function ownerDay(timestamp: string): string | undefined {
  const at = new Date(timestamp)
  return Number.isNaN(at.getTime()) ? undefined : new Intl.DateTimeFormat("en-CA", { timeZone: householdZone() }).format(at)
}

/** Months settled without a statement, keyed "account period". */
export async function statementWaivers(db: Db): Promise<Map<string, StatementWaiver>> {
  const rows = (await db.prepare("SELECT account_id, period, reason, note, created_at FROM statement_waivers").all()) as { account_id: string; period: string; reason: WaiverReason; note: string | null; created_at: string }[]
  return new Map(rows.map((r) => [`${r.account_id} ${r.period}`, { reason: r.reason, note: r.note ?? undefined, settledAt: ownerDay(r.created_at) }]))
}

/** Months whose statement isn't out yet, keyed "account period", with the day ("YYYY-MM-DD") they count as overdue again. */
export async function statementSnoozes(db: Db): Promise<Map<string, string>> {
  const rows = (await db.prepare("SELECT account_id, period, until FROM statement_snoozes").all()) as { account_id: string; period: string; until: string }[]
  return new Map(rows.map((r) => [`${r.account_id} ${r.period}`, r.until]))
}

export type SettledStatement = { accountId: string; period: string; waiver: StatementWaiver }

/** Months settled without a statement, newest first. One whose statement was added later isn't settled any more. */
export function settledStatements(accounts: readonly { id: string }[], statements: readonly StatementRow[], waivers: ReadonlyMap<string, StatementWaiver>): SettledStatement[] {
  const added = new Set(statements.filter((s) => s.kind === "Statements").map((s) => `${s.accountId} ${s.period}`))
  const known = new Set(accounts.map((a) => a.id))
  return [...waivers]
    .map(([key, waiver]) => ({ key, waiver, accountId: key.slice(0, key.lastIndexOf(" ")), period: key.slice(key.lastIndexOf(" ") + 1) }))
    .filter((s) => known.has(s.accountId) && !added.has(s.key))
    .sort((a, b) => b.period.localeCompare(a.period) || a.accountId.localeCompare(b.accountId))
    .map(({ accountId, period, waiver }) => ({ accountId, period, waiver }))
}

/** Today ("YYYY-MM-DD") in the owner's time zone. */
export function today(timeZone = householdZone()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: timeZone || undefined }).format(new Date())
}

/** The current month ("YYYY-MM") in the owner's time zone: a statement is only missing once their month is over. */
/** Today ("YYYY-MM-DD") in the owner's time zone. */
export function currentDay(timeZone = householdZone()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: timeZone || undefined, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date())
}

export function currentMonth(timeZone = householdZone()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: timeZone || undefined, year: "numeric", month: "2-digit" }).format(new Date())
}

function monthIndex(period: string): number {
  const [year, month] = period.split("-").map(Number)
  return year * 12 + month - 1
}

export type ChecklistAccount = { id: string; firstPeriod?: string; statementsFrom?: string; statementEvery?: number }

/**
 * One row per statement month (newest first), listing every account that issues statements: each is
 * expected from its first statement (or its configured start, if earlier or none is in yet), every
 * `statementEvery` months. A month without its statement is missing once the month is over, and
 * upcoming until its predicted closing date has passed (or month-end without history). A snoozed
 * month is upcoming until its snooze ends.
 */
export function statementChecklist(
  accounts: readonly ChecklistAccount[],
  statements: readonly StatementRow[],
  currentMonth: string,
  waivers: ReadonlyMap<string, StatementWaiver> = new Map(),
  day = `${currentMonth}-01`,
  snoozes: ReadonlyMap<string, string> = new Map(),
): ChecklistMonth[] {
  const tracked = accounts.flatMap((a) => {
    const start = [a.firstPeriod, a.statementsFrom].filter((p): p is string => Boolean(p)).sort()[0]
    return start ? [{ id: a.id, start, every: a.statementEvery ?? 1 }] : []
  })
  if (!tracked.length) return []
  const real = statements.filter((s) => s.kind === "Statements")
  const endsByAccount = Map.groupBy(real.filter((s) => s.periodEnd), (s) => s.accountId)
  const byKey = Map.groupBy(real, (s) => `${s.accountId} ${s.period}`)
  const first = tracked.map((a) => a.start).sort()[0]
  const last = [currentMonth, ...real.map((s) => s.period)].sort().at(-1)!
  const months: ChecklistMonth[] = []
  for (let period = first; period <= last; period = nextPeriod(period)) {
    const items = tracked
      .flatMap((a): ChecklistItem[] => {
        const found = byKey.get(`${a.id} ${period}`) ?? []
        const due = period >= a.start && (monthIndex(period) - monthIndex(a.start)) % a.every === 0
        if (!found.length && !due) return []
        const waiver = found.length ? undefined : waivers.get(`${a.id} ${period}`)
        const closes = predictedClose(period, (endsByAccount.get(a.id) ?? []).map((s) => s.periodEnd!).sort())
        const overdue = period < currentMonth || (closes !== undefined && closes < day)
        const until = found.length || waiver ? undefined : snoozes.get(`${a.id} ${period}`)
        const snoozedUntil = until && until > day ? until : undefined
        const status = found.length ? "added" : waiver ? "settled" : overdue && !snoozedUntil ? "missing" : "upcoming"
        return [{ accountId: a.id, statements: found, status, waiver, snoozedUntil }]
      })
    const count = (status: ChecklistStatus) => items.filter((i) => i.status === status).length
    if (items.length) months.push({ period, items, added: count("added"), missing: count("missing"), upcoming: count("upcoming"), settled: count("settled") })
  }
  return months.reverse()
}

export type NextStatement = {
  accountId: string
  /** The checklist month the statement belongs to. */
  period: string
  /** Predicted closing date ("YYYY-MM-DD"), from the account's recent closing days; absent without history. */
  closes?: string
  /** Closed already (by the prediction): it should be online to download. */
  ready: boolean
  /** Snoozed: not overdue before this day, which then stands in `closes` too. */
  snoozedUntil?: string
}

function lastDay(period: string): number {
  const [year, month] = period.split("-").map(Number)
  return new Date(Date.UTC(year, month, 0)).getUTCDate()
}

/** The day of the month an account's statements close: month-end if they always do, else the median day. */
export function closingDay(periodEnds: readonly string[]): number | "end" | undefined {
  const recent = periodEnds.slice(-6)
  if (!recent.length) return undefined
  if (recent.every((end) => Number(end.slice(8, 10)) === lastDay(end.slice(0, 7)))) return "end"
  const days = recent.map((end) => Number(end.slice(8, 10))).sort((a, b) => a - b)
  return days[Math.floor(days.length / 2)]
}

function predictedClose(period: string, periodEnds: readonly string[]): string | undefined {
  const day = closingDay(periodEnds)
  return day === undefined ? undefined : `${period}-${String(day === "end" ? lastDay(period) : Math.min(day, lastDay(period))).padStart(2, "0")}`
}

/**
 * Each account's next statement: the first expected month (from its first statement or configured
 * start, every `statementEvery` months) with neither a statement nor a settled gap, and when it
 * should close, from the days its recent statements closed. Sorted soonest first.
 */
export function nextStatements(
  accounts: readonly ChecklistAccount[],
  statements: readonly StatementRow[],
  waivers: ReadonlyMap<string, StatementWaiver>,
  today: string,
  snoozes: ReadonlyMap<string, string> = new Map(),
): NextStatement[] {
  const result: NextStatement[] = []
  for (const account of accounts) {
    const start = [account.firstPeriod, account.statementsFrom].filter((p): p is string => Boolean(p)).sort()[0]
    if (!start) continue
    const every = account.statementEvery ?? 1
    const own = statements.filter((s) => s.accountId === account.id && s.kind === "Statements")
    const have = new Set(own.map((s) => s.period))
    let period = start
    while (have.has(period) || waivers.has(`${account.id} ${period}`)) {
      for (let i = 0; i < every; i++) period = nextPeriod(period)
    }
    const ends = own.flatMap((s) => (s.periodEnd ? [s.periodEnd] : [])).sort()
    const until = snoozes.get(`${account.id} ${period}`)
    if (until && until > today) {
      result.push({ accountId: account.id, period, closes: until, ready: false, snoozedUntil: until })
      continue
    }
    const closes = predictedClose(period, ends)
    result.push({ accountId: account.id, period, closes, ready: closes !== undefined && closes < today })
  }
  return result.sort((a, b) => (a.closes ?? `${a.period}-99`).localeCompare(b.closes ?? `${b.period}-99`))
}

export type StatementCheck = { state: "ok" | "off" | "none"; note: string }

/**
 * Whether each statement still adds up in the ledger: its rows match the printed money in and out,
 * and its opening balance is the previous statement's closing balance. Statements that print no
 * balances are checked against their own control total where they have one.
 */
export async function statementChecks(db: Db): Promise<Map<number, StatementCheck>> {
  const rows = (await db
    .prepare(
      `SELECT s.id, s.account_id, a.currency, d.controls_json FROM sources s JOIN accounts a ON a.id = s.account_id LEFT JOIN statement_documents d ON d.source_id = s.id
       LEFT JOIN account_plans p ON p.account_id = s.account_id
       WHERE s.kind = 'Statements' AND p.plan IS DISTINCT FROM 'CASH_ON_HAND' ORDER BY s.account_id, s.period, s.id`,
    )
    .all()) as { id: number; account_id: string; currency: string; controls_json: string | null }[]
  const totals = (await statementTotals(db, rows.map((r) => r.id)))
  const previous = new Map<string, number | undefined>()
  const result = new Map<number, StatementCheck>()
  for (const row of rows) {
    const balances = balancesOf(row.controls_json)
    const moved = totals.get(row.id) ?? {}
    const problems: string[] = []
    for (const b of balances) {
      // Coin balances move through asset rows, not money rows; only money currencies are compared here.
      if (!isCoin(b.symbol)) {
        const text = (cents: number) => formatCents(cents, b.symbol)
        const { out = 0, in: back = 0 } = moved[b.symbol] ?? {}
        if (b.debit !== undefined && out !== b.debit) problems.push(`${b.symbol} money out in the ledger is ${text(out)}, the statement says ${text(b.debit)}`)
        if (b.credit !== undefined && back !== b.credit) problems.push(`${b.symbol} money in in the ledger is ${text(back)}, the statement says ${text(b.credit)}`)
      }
      const key = `${row.account_id} ${b.symbol}`
      const before = previous.get(key)
      if (before !== undefined && b.opening !== undefined && before !== b.opening && !isCoin(b.symbol)) {
        problems.push(`opens at ${formatCents(b.opening, b.symbol)} but the previous statement closed at ${formatCents(before, b.symbol)}`)
      }
      previous.set(key, b.closing)
    }
    if (problems.length) {
      result.set(row.id, { state: "off", note: problems.join("; ") })
      continue
    }
    if (balances.length) {
      result.set(row.id, { state: "ok", note: "Adds up" })
      continue
    }
    const controls = parseJson<{ signed_cents?: unknown; required_control?: unknown }>(row.controls_json)
    const signed = integer(controls?.signed_cents)
    if (signed !== undefined) {
      const net = Object.values(moved).reduce((sum, t) => sum + t.out - t.in, 0)
      result.set(row.id, net === signed ? { state: "ok", note: "Matches the file total" } : { state: "off", note: `Ledger rows total ${formatCents(net, row.currency)}, the file says ${formatCents(signed, row.currency)}` })
    } else if (controls?.required_control === "paired_wallet_funding") {
      result.set(row.id, { state: "ok", note: "Matches the wallet's card funding" })
    } else {
      result.set(row.id, { state: "none", note: "No printed totals to check" })
    }
  }
  return result
}

export type CreditLimit = { effectiveFrom: string; limit: number }

/** Every card's dated credit limits, oldest first. */
export async function creditLimits(db: Db): Promise<Map<string, CreditLimit[]>> {
  const rows = (await db.prepare("SELECT account_id, effective_from, limit_minor FROM credit_limits ORDER BY account_id, effective_from").all()) as
    { account_id: string; effective_from: string; limit_minor: number }[]
  const result = new Map<string, CreditLimit[]>()
  for (const r of rows) result.set(r.account_id, [...(result.get(r.account_id) ?? []), { effectiveFrom: r.effective_from, limit: r.limit_minor }])
  return result
}

/** The limit in force on a day: the latest one set on or before it, else the earliest known (for statements older than any limit). */
export function limitAt(history: readonly CreditLimit[], day: string): number | undefined {
  return (history.filter((h) => h.effectiveFrom <= day).at(-1) ?? history[0])?.limit
}

export type CardBalance = { statementId: number; accountId: string; period: string; periodEnd?: string; closing: number; derived: boolean }

/**
 * Each card statement's closing balance (amount owed). Statements that print one use it. A card whose
 * statements print none (CSV downloads) gets a running total of its rows up to the statement's end,
 * but only while the statements cover its whole history: from its first row, with no month missing.
 */
export async function cardBalances(db: Db, accountIds: readonly string[]): Promise<CardBalance[]> {
  if (!accountIds.length) return []
  const rows = (await db
    .prepare(
      `SELECT s.id, s.account_id, s.period, d.period_start, d.period_end, d.controls_json FROM sources s
       LEFT JOIN statement_documents d ON d.source_id = s.id
       WHERE s.kind = 'Statements' AND s.account_id IN (${accountIds.map(() => "?").join(",")})
       ORDER BY s.account_id, s.period, s.id`,
    )
    .all(...accountIds)) as { id: number; account_id: string; period: string; period_start: string | null; period_end: string | null; controls_json: string | null }[]
  const firstRow = db.prepare("SELECT MIN(date) AS d FROM transactions WHERE account_id = ?")
  const owedBy = db.prepare("SELECT COALESCE(SUM(amount_minor), 0) AS owed FROM transactions WHERE account_id = ? AND date <= ? AND kind <> 'not_real'")
  const result: CardBalance[] = []
  for (const [accountId, statements] of Map.groupBy(rows, (r) => r.account_id)) {
    const first = ((await firstRow.get(accountId)) as { d: string | null }).d
    const dated = statements.filter((s) => s.period_end)
    const coversStart = Boolean(first && dated[0]?.period_start && dated[0].period_start <= first)
    let expected = dated[0]?.period
    let contiguous = true
    for (const s of statements) {
      const printed = primaryBalance(balancesOf(s.controls_json), [])?.closing
      if (s.period_end && expected) {
        if (s.period > expected) contiguous = false
        if (s.period >= expected) expected = nextPeriod(s.period)
      }
      if (printed !== undefined) {
        result.push({ statementId: s.id, accountId, period: s.period, periodEnd: s.period_end ?? undefined, closing: printed, derived: false })
      } else if (s.period_end && coversStart && contiguous) {
        const owed = ((await owedBy.get(accountId, s.period_end)) as { owed: number }).owed
        result.push({ statementId: s.id, accountId, period: s.period, periodEnd: s.period_end, closing: owed, derived: true })
      }
    }
  }
  return result
}

export type UtilizationCard = {
  id: string
  balance: number
  limit: number
  /** The statement the balance comes from; absent before the card's first statement (counted as $0 owed). */
  statementId?: number
  period?: string
  derived: boolean
}
export type UtilizationMonth = { period: string; cards: UtilizationCard[]; balance: number; limit: number; rate: number }

/**
 * Statement-balance utilization by month (oldest first): each card's closing balance against the limit
 * in force at the statement's end, and all cards together. A card counts from its first limit's date
 * (or its first statement, if earlier); a month without its statement uses the latest earlier one, and
 * before its first statement it owes nothing. Cards without a limit are left out. The months end with
 * the last statement, or later when a card's limit started since then (up to the month `through`), so
 * a new card counts before its first statement.
 */
export function creditUtilization(limits: ReadonlyMap<string, readonly CreditLimit[]>, balances: readonly CardBalance[], through = "", count = 12): UtilizationMonth[] {
  const cards = [...limits].filter(([, history]) => history.length).map(([id, history]) => {
    const own = balances.filter((b) => b.accountId === id).sort((a, b) => a.period.localeCompare(b.period))
    const start = [history[0].effectiveFrom.slice(0, 7), own[0]?.period].filter((p): p is string => Boolean(p)).sort()[0]
    return { id, history, own, start }
  })
  const ends = [
    ...balances.filter((b) => limits.get(b.accountId)?.length).map((b) => b.period),
    ...cards.map((c) => c.start).filter((start) => start <= through),
  ].sort()
  if (!cards.length || !ends.length) return []
  const last = ends.at(-1)!
  const months: UtilizationMonth[] = []
  for (let period = cards.map((c) => c.start).sort()[0]; period <= last; period = nextPeriod(period)) {
    const rows = cards.filter((card) => card.start <= period).map((card): UtilizationCard => {
      const latest = card.own.filter((b) => b.period <= period).at(-1)
      if (!latest) return { id: card.id, balance: 0, limit: limitAt(card.history, `${period}-28`)!, derived: false }
      const limit = limitAt(card.history, latest.periodEnd ?? `${latest.period}-28`)!
      return { id: card.id, limit, balance: Math.max(0, latest.closing), statementId: latest.statementId, period: latest.period, derived: latest.derived }
    })
    const balance = rows.reduce((sum, c) => sum + c.balance, 0)
    const limit = rows.reduce((sum, c) => sum + c.limit, 0)
    months.push({ period, cards: rows, balance, limit, rate: limit ? balance / limit : 0 })
  }
  return months.slice(-count)
}

export type StatementDetail = StatementRow & {
  archivePath: string
  archiveRoot?: string
  balances: Balance[]
  pairedWith?: { id: number; role: "card" | "wallet" }
  rows: EntityTransaction[]
}

export async function getStatement(db: Db, id: number): Promise<StatementDetail | undefined> {
  const row = (await db
    .prepare(
      `WITH ${STATEMENT_TXN}
       SELECT s.id, s.account_id, a.name, a.institution, s.period, s.filename, s.sha256, s.kind, s.metadata_json, s.archive_path,
              d.format, d.period_start, d.period_end, d.controls_json, d.parser_version,
              (SELECT COUNT(DISTINCT transaction_id) FROM statement_txn st WHERE st.source_id = s.id) AS n,
              (SELECT COUNT(*) FROM statement_rows r WHERE r.source_id = s.id AND r.asset_event_id IS NOT NULL) AS assets
       FROM sources s JOIN accounts a ON a.id = s.account_id
       LEFT JOIN statement_documents d ON d.source_id = s.id
       WHERE s.id = ? AND s.kind IN ('Statements', 'Exports')`,
    )
    .get(id)) as (RawStatement & { archive_path: string }) | undefined
  if (!row) return undefined
  const base = toStatement(row, (await statementTotals(db, [id])).get(id) ?? {})
  const pair = (await db
    .prepare("SELECT card_source_id, wallet_source_id FROM statement_pairs WHERE card_source_id = ? OR wallet_source_id = ?")
    .get(id, id)) as { card_source_id: number; wallet_source_id: number } | undefined
  const meta = parseJson<{ archive_root?: string }>(row.metadata_json)
  return {
    ...base,
    archivePath: row.archive_path,
    archiveRoot: meta?.archive_root,
    balances: balancesOf(row.controls_json),
    pairedWith: pair ? (pair.card_source_id === id ? { id: pair.wallet_source_id, role: "wallet" } : { id: pair.card_source_id, role: "card" }) : undefined,
    rows: (await queryTransactions(db, { statement: id }, { order: "asc" })).rows,
  }
}

// ---------------------------------------------------------------------------
// Accounts

export type AccountSummary = {
  id: string
  institution: string
  name: string
  currency: string
  plan?: string
  transactions: number
  statements: number
  firstPeriod?: string
  lastPeriod?: string
  missing: string[]
  latestTransaction?: string
  latestBalance?: { cents: number; symbol: string; period: string; statementId: number }
  /** Dated credit limits, oldest first (cards only). */
  creditLimits: CreditLimit[]
  /** Last four digits of its account or card numbers, as printed on statements, the newest first. */
  endings: AccountEnding[]
  /** Who owns it, for edits. */
  ownerId?: string
}

export type AccountEnding = { ending: string; /** Month of the newest statement showing it. */ seen: string | null }

/** `month` is the current month ("YYYY-MM"); months before it without a statement are missing. */
export async function listAccounts(db: Db, month = currentMonth(), day = currentDay()): Promise<AccountSummary[]> {
  const accounts = (await db
    .prepare(
      `SELECT a.id, a.institution, a.name, a.currency, p.plan,
              (SELECT statement_every FROM account_settings e WHERE e.account_id = a.id) AS every,
              (SELECT COUNT(*) FROM transactions t WHERE t.account_id = a.id) AS n,
              (SELECT MAX(date) FROM transactions t WHERE t.account_id = a.id) AS latest
       FROM accounts a LEFT JOIN account_plans p ON p.account_id = a.id ORDER BY a.institution, a.name`,
    )
    .all()) as { id: string; institution: string; name: string; plan: string | null; every: number | null; n: number; latest: string | null; currency: string }[]
  const statements = (await db
    .prepare(
      `SELECT s.id, s.account_id, s.period, d.controls_json FROM sources s
       LEFT JOIN statement_documents d ON d.source_id = s.id
       WHERE s.kind = 'Statements' ORDER BY s.period, s.id`,
    )
    .all()) as { id: number; account_id: string; period: string; controls_json: string | null }[]
  const limits = (await creditLimits(db))
  const numbers = (await db.prepare("SELECT account_id, ending, seen FROM account_numbers WHERE ending <> '' ORDER BY account_id, seen DESC NULLS LAST, ending").all()) as { account_id: string; ending: string; seen: string | null }[]
  const waivers = (await statementWaivers(db))
  const snoozes = await statementSnoozes(db)
  const owners = new Map(((await db.prepare("SELECT account_id, person_id FROM account_owners ORDER BY share_bp DESC, person_id DESC").all()) as { account_id: string; person_id: string }[]).map((r) => [r.account_id, r.person_id]))
  return accounts.map((account) => {
    const own = account.plan === "CASH_ON_HAND" ? [] : statements.filter((s) => s.account_id === account.id)
    const periods = own.map((s) => s.period)
    const { currency } = account
    let latestBalance: AccountSummary["latestBalance"]
    for (const statement of [...own].reverse()) {
      const balance = primaryBalance(balancesOf(statement.controls_json), [currency])
      if (balance?.closing !== undefined) {
        latestBalance = { cents: balance.closing, symbol: balance.symbol, period: statement.period, statementId: statement.id }
        break
      }
    }
    return {
      id: account.id,
      institution: account.institution,
      name: account.name,
      currency,
      plan: account.plan ?? undefined,
      transactions: account.n,
      statements: own.length,
      firstPeriod: periods[0],
      lastPeriod: periods[periods.length - 1],
      // Same rule as the statement checklist: every expected month from the first statement to the last finished one.
      missing: periods.length
        ? statementChecklist([{ id: account.id, firstPeriod: periods[0], statementEvery: account.every ?? undefined }], own.map((s) => ({ accountId: account.id, period: s.period, kind: "Statements" }) as StatementRow), month, waivers, day, snoozes)
            .flatMap((m) => (m.missing ? [m.period] : []))
            .reverse()
        : [],
      latestTransaction: account.latest ?? undefined,
      latestBalance,
      creditLimits: limits.get(account.id) ?? [],
      endings: numbers.filter((n) => n.account_id === account.id).map(({ ending, seen }) => ({ ending, seen })),
      ownerId: owners.get(account.id),
    }
  })
}

export async function getAccount(db: Db, id: string): Promise<AccountSummary | undefined> {
  return (await listAccounts(db)).find((account) => account.id === id)
}

// ---------------------------------------------------------------------------
// Transactions

export type EntityTransaction = {
  id: string
  date: string
  /** What to show: the name a person gave, else the automatic one, else the statement text. */
  description: string
  /** The description as imported from the statement. */
  statementText: string
  /** Where the name comes from; unset when the statement text shows. */
  renamed?: Renamed
  amount: number
  currency: string
  /** On the Spending pages: the amount in its own currency, when `amount` was converted. */
  original?: { amount: number; currency: string }
  kind: string
  category: string | null
  bucket: Bucket
  status: string | null
  accountId: string
  accountName: string
  institution: string
  /** The statement the row came from (a real statement before an export), if any. */
  statementId?: number
  /** True when only a full-history export backs this row: no statement covers it yet. */
  exportOnly: boolean
  statementPeriod?: string
  statementCount: number
  /** Latest human override of category/kind (not cleared). */
  overridden: { category: boolean; kind: boolean }
  /** Values before the first human override, i.e. what the parser/rules decided. */
  automatic: { category?: string | null; kind?: string }
  groups: GroupChip[]
}

export type GroupChip = { id: string; name: string; color: string | null; emoji: string | null }

export const PAGE_SIZE = 100

/** One value or several (any of them matches). */
type Many = string | readonly string[]
const list = (value: Many | undefined): string[] => [value ?? []].flat()

export type TransactionFilter = {
  account?: Many
  statement?: number
  from?: string
  to?: string
  /** A bucket slug, or "needs-review" for spending rows without a category. */
  category?: Many
  kind?: Many
  /** Leave out what isn't spending: card payments, income, own transfers, crypto. */
  spendingOnly?: boolean
  q?: string
  merchant?: string
  months?: string[]
  currency?: Many
  overridden?: boolean
  /** Group id (G0001): only its members. */
  group?: Many
}

type RawTransaction = {
  id: string; date: string; description: string; amount_minor: number; currency: string; kind: string
  accepted_category: string | null; status: string | null; account_id: string; name: string; institution: string
  statement_id: number | null; statement_period: string | null; statement_count: number; source_kind: string | null
  cat_origin: string | null; kind_origin: string | null; cat_auto: string | null; kind_auto: string | null
  groups_json: string | null
  own_name: string | null
}

/** One transaction's sources (statement rows and export rows), looked up through indexes. */
const ROW_SOURCES = `(SELECT source_id FROM statement_rows WHERE transaction_id = t.id UNION SELECT source_id FROM transaction_sources WHERE transaction_id = t.id)`

const TRANSACTION_SELECT = `
  WITH overrides AS (
    SELECT public_id, field, origin, old_json, id FROM corrections
    WHERE field IN ${OVERRIDABLE} AND origin IN ('human', 'human_clear', 'category_removed')
  )
  SELECT t.id, t.date, t.description, t.amount_minor, t.currency, t.kind, t.accepted_category, t.status,
         a.id AS account_id, a.name, a.institution,
         (SELECT st.source_id FROM ${ROW_SOURCES} st JOIN sources s ON s.id = st.source_id ORDER BY s.kind = 'Exports', st.source_id LIMIT 1) AS statement_id,
         (SELECT s.period FROM ${ROW_SOURCES} st JOIN sources s ON s.id = st.source_id ORDER BY s.kind = 'Exports', st.source_id LIMIT 1) AS statement_period,
         (SELECT s.kind FROM ${ROW_SOURCES} st JOIN sources s ON s.id = st.source_id ORDER BY s.kind = 'Exports', st.source_id LIMIT 1) AS source_kind,
         (SELECT COUNT(*) FROM ${ROW_SOURCES}) AS statement_count,
         (SELECT origin FROM overrides o WHERE o.public_id = t.id AND o.field = 'accepted_category' ORDER BY o.id DESC LIMIT 1) AS cat_origin,
         (SELECT origin FROM overrides o WHERE o.public_id = t.id AND o.field = 'kind' ORDER BY o.id DESC LIMIT 1) AS kind_origin,
         (SELECT old_json FROM overrides o WHERE o.public_id = t.id AND o.field = 'accepted_category' AND o.origin = 'human'
            AND o.id > COALESCE((SELECT MAX(x.id) FROM overrides x WHERE x.public_id = t.id AND x.field = o.field AND x.origin <> 'human'), 0) ORDER BY o.id LIMIT 1) AS cat_auto,
         (SELECT old_json FROM overrides o WHERE o.public_id = t.id AND o.field = 'kind' AND o.origin = 'human'
            AND o.id > COALESCE((SELECT MAX(x.id) FROM overrides x WHERE x.public_id = t.id AND x.field = o.field AND x.origin <> 'human'), 0) ORDER BY o.id LIMIT 1) AS kind_auto,
         (SELECT COALESCE(json_agg(json_build_object('id', g.id, 'name', g.name, 'color', g.color, 'emoji', g.emoji) ORDER BY g.id)::text, '[]')
            FROM group_transactions gt JOIN groups g ON g.id = gt.group_id WHERE gt.transaction_id = t.id) AS groups_json,
         (SELECT name FROM transaction_names WHERE transaction_id = t.id) AS own_name
  FROM transactions t JOIN accounts a ON a.id = t.account_id`

function toTransaction(row: RawTransaction, merchants: ReadonlyMap<string, MerchantName>, categories: Categories): EntityTransaction {
  const before = row.cat_auto === null ? undefined : parseJson<string | null>(row.cat_auto)
  const catAuto = before ? categories.past(before) : before
  const kindAuto = row.kind_auto === null ? undefined : parseJson<string>(row.kind_auto)
  return {
    id: row.id,
    date: row.date,
    ...(() => {
      const statementText = row.description.replace(/\s+/g, " ").trim()
      const { name, renamed } = displayName(row.description, row.own_name, merchants)
      return { description: name, statementText, renamed }
    })(),
    amount: row.amount_minor,
    currency: row.currency,
    kind: row.kind,
    category: row.accepted_category,
    bucket: bucketOf(row.accepted_category),
    status: row.status,
    accountId: row.account_id,
    accountName: row.name,
    institution: row.institution,
    statementId: row.statement_id ?? undefined,
    statementPeriod: row.statement_period ?? undefined,
    statementCount: row.statement_count,
    exportOnly: row.source_kind === "Exports",
    overridden: { category: row.cat_origin === "human", kind: row.kind_origin === "human" },
    automatic: { category: catAuto, kind: kindAuto },
    groups: (parseJson<GroupChip[]>(row.groups_json) ?? []).sort((a, b) => a.name.localeCompare(b.name)),
  }
}

/** What the SQL can't work out: ids of transactions whose business or merchant key (computed in JS, mirroring Python) matches, and categories by slug. */
async function lookups(db: Db, filter: TransactionFilter): Promise<Lookups> {
  const categories = list(filter.category).length ? categoryIndex(await readCategories(db)) : undefined
  if (!filter.merchant && !filter.q) return { categories }
  const rows = (await db.prepare("SELECT id, description, kind FROM transactions").all()) as { id: string; description: string; kind: string }[]
  const result: Lookups = { categories }
  if (filter.merchant) {
    const names = await merchantNames(db)
    result.merchant = rows.filter((r) => {
      if (!isSpendingKind(r.kind)) return false
      const merchant = merchantKey(r.description)
      return businessOf({ merchant, merchantName: names.get(merchant)?.name }) === filter.merchant
    }).map((r) => r.id)
  }
  if (filter.q) {
    const like = `%${filter.q.replace(/[\\%_]/g, (c) => `\\${c}`)}%`
    const keys = new Set(((await db.prepare("SELECT merchant_key FROM merchant_names WHERE name ILIKE ? ESCAPE '\\' UNION SELECT merchant_key FROM merchant_auto_names WHERE name ILIKE ? ESCAPE '\\'").all(like, like)) as { merchant_key: string }[]).map((r) => r.merchant_key))
    result.named = keys.size ? rows.filter((r) => keys.has(merchantKey(r.description))).map((r) => r.id) : []
  }
  return result
}

type Lookups = { merchant?: string[]; named?: string[]; categories?: Categories }

function filterSql(filter: TransactionFilter, matches: Lookups = {}): { where: string; args: SQLInputValue[] } {
  const where: string[] = []
  const args: SQLInputValue[] = []
  /** One of several values; an empty list means any. */
  const within = (column: string, values: Many | undefined) => {
    if (!list(values).length) return
    where.push(`${column} = ANY(?::text[])`)
    args.push(list(values))
  }
  within("t.account_id", filter.account)
  if (filter.statement !== undefined) {
    where.push("t.id IN (SELECT transaction_id FROM statement_txn WHERE source_id = ?)")
    args.push(filter.statement)
  }
  if (filter.from) {
    where.push("t.date >= ?")
    args.push(filter.from)
  }
  if (filter.to) {
    where.push("t.date <= ?")
    args.push(filter.to)
  }
  within("t.kind", filter.kind)
  if (filter.spendingOnly) {
    where.push("NOT (t.kind = ANY(?::text[]))")
    args.push([SETTLEMENT_KIND, ...EXCLUDED_KINDS])
  }
  const categories = list(filter.category)
  if (categories.length) {
    const any = categories.map((slug) => {
      if (slug === "needs-review") return "(t.kind = 'spending' AND t.accepted_category IS NULL)"
      const bucket = matches.categories?.fromSlug(slug)
      if (bucket === UNCATEGORIZED) return "t.accepted_category IS NULL"
      if (!bucket) return "FALSE"
      args.push(bucket)
      return "t.accepted_category = ?"
    })
    where.push(`(${any.join(" OR ")})`)
  }
  if (filter.q) {
    // The statement text, or a name a person gave the row or its merchant.
    const like = `%${filter.q.replace(/[\\%_]/g, (c) => `\\${c}`)}%`
    where.push(`(t.description ILIKE ? ESCAPE '\\'
      OR t.id IN (SELECT transaction_id FROM transaction_names WHERE name ILIKE ? ESCAPE '\\')
      OR t.id = ANY(?::text[]))`)
    args.push(like, like, matches.named ?? [])
  }
  if (filter.merchant) {
    where.push("t.id = ANY(?::text[])")
    args.push(matches.merchant ?? [])
  }
  if (filter.months?.length) {
    where.push(`substr(t.date, 1, 7) IN (${filter.months.map(() => "?").join(",")})`)
    args.push(...filter.months)
  }
  within("t.currency", filter.currency)
  if (list(filter.group).length) {
    where.push("t.id IN (SELECT transaction_id FROM group_transactions WHERE group_id = ANY(?::text[]))")
    args.push(list(filter.group))
  }
  if (filter.overridden) {
    where.push(`t.id IN (
      SELECT public_id FROM corrections c WHERE c.field IN ${OVERRIDABLE} AND c.origin IN ('human','human_clear','category_removed')
        AND c.id = (SELECT MAX(c2.id) FROM corrections c2 WHERE c2.public_id = c.public_id AND c2.field = c.field AND c2.origin IN ('human','human_clear','category_removed'))
        AND c.origin = 'human')`)
  }
  return { where: where.length ? `WHERE ${where.join(" AND ")}` : "", args }
}

export type TransactionPage = { rows: EntityTransaction[]; total: number; sums: Record<string, number>; page: number; pages: number }

const TRANSACTION_SORT_SQL = {
  date: "t.date",
  description: "lower(t.description)",
  account: "lower(a.name)",
  category: "lower(COALESCE((SELECT c.name FROM categories c WHERE c.id = t.accepted_category), t.kind))",
  amount: "t.amount_minor",
} as const

export type TransactionSort = keyof typeof TRANSACTION_SORT_SQL

export async function countTransactions(db: Db, filter: TransactionFilter): Promise<number> {
  const { where, args } = filterSql(filter, await lookups(db, filter))
  return ((await db.prepare(`WITH ${STATEMENT_TXN} SELECT COUNT(*) AS n FROM transactions t ${where}`).all(...args)) as { n: number }[])[0].n
}

export async function queryTransactions(db: Db, filter: TransactionFilter, options: { page?: number; pageSize?: number; order?: "asc" | "desc"; sort?: TransactionSort } = {}): Promise<TransactionPage> {
  const { where, args } = filterSql(filter, await lookups(db, filter))
  const order = options.order === "asc" ? "ASC" : "DESC"
  const pageSize = options.pageSize ?? (filter.statement !== undefined ? 10000 : PAGE_SIZE)
  const sums = (await db
    .prepare(`WITH ${STATEMENT_TXN} SELECT t.currency, COUNT(*) AS n, SUM(t.amount_minor) AS total FROM transactions t ${where} GROUP BY t.currency`)
    .all(...args)) as { currency: string; n: number; total: number }[]
  const total = sums.reduce((n, s) => n + s.n, 0)
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const page = Math.min(Math.max(1, Math.trunc(options.page ?? 1)), pages)
  const sort = options.sort ?? "date"
  const column = TRANSACTION_SORT_SQL[sort]
  const primary = sort === "date" ? "" : `${sort === "amount" ? "t.currency ASC, " : ""}${column} ${order}, `
  const orderBy = `ORDER BY ${primary}t.date ${order}, t.position ${order}, t.id ${order}`
  // Pick the page first, then compute the per-row lookups for just those rows: the database would
  // otherwise evaluate them for every matching transaction before sorting and cutting the page.
  const ids = ((await db
    .prepare(`WITH ${STATEMENT_TXN} SELECT t.id FROM transactions t JOIN accounts a ON a.id = t.account_id ${where} ${orderBy} LIMIT ? OFFSET ?`)
    .all(...args, pageSize, (page - 1) * pageSize)) as { id: string }[]).map((r) => r.id)
  const merchants = (await merchantNames(db)), categories = categoryIndex(await readCategories(db))
  const rows = (await db
    .prepare(`${TRANSACTION_SELECT} WHERE t.id = ANY(?::text[]) ${orderBy}`)
    .all(ids)) as RawTransaction[]
  return { rows: rows.map((row) => toTransaction(row, merchants, categories)), total, sums: Object.fromEntries(sums.map((s) => [s.currency, s.total])), page, pages }
}

export type CorrectionEntry = { id: number; field: string; from: unknown; to: unknown; reason: string; origin: string; at: string }

export type TransactionDetail = EntityTransaction & {
  processedDate?: string
  statements: { id: number; period: string; filename: string }[]
  raw?: Record<string, unknown>
  history: CorrectionEntry[]
  links: { id: string; recordId: string; status: string | null; merchant: string | null; amount: number | null; currency: string | null; date: string | null }[]
}

export async function getTransaction(db: Db, id: string): Promise<TransactionDetail | undefined> {
  const row = (await db.prepare(`${TRANSACTION_SELECT} WHERE t.id = ?`).get(id)) as RawTransaction | undefined
  if (!row) return undefined
  const extra = (await db.prepare("SELECT processed_date, raw_json FROM transactions WHERE id = ?").get(id)) as { processed_date: string | null; raw_json: string }
  const statements = (await db
    .prepare(
      `WITH ${STATEMENT_TXN}
       SELECT DISTINCT s.id, s.period, s.filename FROM statement_txn st JOIN sources s ON s.id = st.source_id
       WHERE st.transaction_id = ? ORDER BY s.id`,
    )
    .all(id)) as { id: number; period: string; filename: string }[]
  const statementRaw = (await db.prepare("SELECT raw_json FROM statement_rows WHERE transaction_id = ? ORDER BY source_id LIMIT 1").get(id)) as { raw_json: string } | undefined
  const history = (
    (await db.prepare("SELECT id, field, old_json, value_json, reason, origin, created_at FROM corrections WHERE public_id = ? ORDER BY id").all(id)) as {
      id: number; field: string; old_json: string; value_json: string; reason: string; origin: string; created_at: string
    }[]
  ).map((c) => ({ id: c.id, field: c.field, from: parseJson(c.old_json), to: parseJson(c.value_json), reason: c.reason, origin: c.origin, at: c.created_at }))
  const links = (
    (await db
      .prepare(
        `SELECT l.id, l.record_id, l.status, r.merchant, r.amount_minor, r.currency, r.date
         FROM links l JOIN records r ON r.id = l.record_id WHERE l.transaction_id = ? ORDER BY l.id`,
      )
      .all(id)) as { id: string; record_id: string; status: string | null; merchant: string | null; amount_minor: number | null; currency: string | null; date: string | null }[]
  ).map((l) => ({ id: l.id, recordId: l.record_id, status: l.status, merchant: l.merchant, amount: l.amount_minor, currency: l.currency, date: l.date }))
  return {
    ...toTransaction(row, (await merchantNames(db)), categoryIndex(await readCategories(db))),
    processedDate: extra.processed_date ?? undefined,
    statements,
    raw: parseJson<Record<string, unknown>>(statementRaw?.raw_json ?? extra.raw_json),
    history,
    links,
  }
}

export async function transactionCurrencies(db: Db): Promise<string[]> {
  return ((await db.prepare("SELECT DISTINCT currency FROM transactions ORDER BY currency").all()) as { currency: string }[])
    .map((row) => row.currency)
}

export async function transactionKinds(db: Db): Promise<string[]> {
  return ((await db.prepare("SELECT DISTINCT kind FROM transactions ORDER BY kind").all()) as { kind: string }[]).map((r) => r.kind)
}

/** Transactions sharing this row's merchant key (any account), as finance-api's merchant scope. */
export async function merchantSiblings(db: Db, id: string): Promise< { key: string; count: number } | undefined> {
  const row = (await db.prepare("SELECT description FROM transactions WHERE id = ?").get(id)) as { description: string } | undefined
  if (!row) return undefined
  const key = merchantKey(row.description)
  const all = (await db.prepare("SELECT description FROM transactions").all()) as { description: string }[]
  return { key, count: all.filter((r) => merchantKey(r.description) === key).length }
}

/** Accounts that have transactions, most used in the last year of data first. */
export async function accountsInUse(db: Db): Promise<string[]> {
  return ((await db.prepare(`SELECT account_id FROM transactions GROUP BY account_id
    ORDER BY COUNT(*) FILTER (WHERE date >= (SELECT ((MAX(date)::date - INTERVAL '1 year')::date)::text FROM transactions)) DESC, COUNT(*) DESC, account_id`).all()) as { account_id: string }[]).map((r) => r.account_id)
}

/** How many transactions of each account match the other filters (its own choice of accounts left out). */
export async function accountCounts(db: Db, filter: TransactionFilter): Promise<Record<string, number>> {
  const others = { ...filter, account: undefined }
  const { where, args } = filterSql(others, await lookups(db, others))
  const rows = (await db.prepare(`WITH ${STATEMENT_TXN} SELECT t.account_id, COUNT(*) AS n FROM transactions t ${where} GROUP BY t.account_id`).all(...args)) as { account_id: string; n: number }[]
  return Object.fromEntries(rows.map((r) => [r.account_id, r.n]))
}
