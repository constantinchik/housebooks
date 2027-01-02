import { cardBalances } from "./entities"
import type { Db } from "./ledger"
import type { Scope } from "./scope"

/**
 * Net Worth reads (spec: docs/net-worth.md). Quantities come only from
 * confirmed data (statements, reconciled snapshots, hand-entered values marked as such);
 * prices come from the quotes job. Pending flows (a deposit seen after the last statement)
 * are shown separately and never change confirmed quantities.
 *
 * All money is integer cents (CAD unless noted). Coin units are integers of 1e-8.
 */

export type Bucket = "cash" | "registered" | "equity" | "crypto"
export const BUCKET_ORDER: Bucket[] = ["cash", "registered", "equity", "crypto"]

export type Quote = { symbol: string; priceMicros: number; currency: string; fetchedAt: string; source: string }

export type Holding = {
  key: string
  name: string
  account: string
  accountId: string
  bucket: Bucket
  kind: "etf" | "fund" | "coin" | "share" | "cash"
  /** Quote symbol that prices this holding live (BTC-CAD, XEQT.TO, USD-CAD). */
  symbol?: string
  /** Confirmed quantity: coins in 1e-8 units, USD cash in cents. */
  units?: number
  unitLabel?: string
  /** Value when there is no live price for a confirmed quantity (cents). */
  valueMinor: number
  costMinor: number | null
  status: "confirmed" | "pending" | "manual"
  statusLabel: string
  /** Unit price shown when not live (cents per unit, display only). */
  staticPrice?: { text: string; label: string }
  share: number
}

export type CashLine = { accountId: string; name: string; closingMinor: number; asOf: string; pendingOutMinor: number }
export type ManualValue = { key: string; value: Record<string, number | string>; asOf: string; personId: string }
/** What is owed on a card or loan: its latest statement, or a newer hand-entered balance. Negative when overpaid. */
export type OwedLine = { accountId: string; name: string; plan: string; owedMinor: number; asOf: string | null }
export type HistoryPoint = { month: string; cashMinor: number; registeredMinor: number; cryptoMinor: number; owedMinor: number; carried: string[] }
export type Action = { id: string; personId: string; dueDate: string | null; dueLabel: string | null; title: string; state: "open" | "done"; doneAt: string | null }
export type AccountOption = { id: string; name: string; plan: string; holdingName: string | null }

/** Per-person labels and preferences (schema 7); nothing personal is hard-coded. */
export type PersonSettings = { timezone: string | null; employerName: string | null; equityPlanName: string | null; equityTargetBp: number }
export const DEFAULT_EQUITY_TARGET_BP = 2500

export type NetWorthModel = {
  holdings: Holding[]
  cash: CashLine[]
  /** Cards and loans, subtracted from net worth. */
  owed: OwedLine[]
  cashOnHand: { currency: "USD" | "CAD"; amountMinor: number; asOf: string }[]
  emergencyTargetMinor: number | null
  /** All manually entered holdings together (the Private holdings bucket), or null when there are none. */
  employerEquity: { vestedMinor: number; unvestedGrossMinor: number; taxRateBp: number; asOf: string; nextTender?: string; liquid: boolean } | null
  /** Each manually entered holding, in its own currency (for editing). */
  privateHoldings: PrivateHolding[]
  quotes: Record<string, Quote>
  sparklines: Record<string, number[]>
  /** Last daily close before today, per quote symbol (for up/down since yesterday). */
  previousClose: Record<string, number>
  history: HistoryPoint[]
  actions: Action[]
  accounts: AccountOption[]
  confirmedThrough: string | null
  /** Employer name from the group plan (labels the equity bucket), or null. */
  employer: string | null
  settings: PersonSettings
}

type Row = Record<string, unknown>
const n = (value: unknown) => Number(value ?? 0)

function shareOf(scope: Scope, accountId: string): number {
  return (scope.shares.get(accountId) ?? 0) / 10000
}

function scoped(scope: Scope): { ids: string[]; marks: string } {
  const ids = [...scope.shares.keys()]
  return { ids, marks: ids.map(() => "?").join(",") || "NULL" }
}

async function plans(db: Db, scope: Scope): Promise<Map<string, { plan: string; name: string; institution: string; holdingName: string | null }>> {
  const { ids, marks } = scoped(scope)
  const rows = (await db
    .prepare(`SELECT p.account_id, p.plan, p.holding_name, a.name, a.institution FROM account_plans p JOIN accounts a ON a.id = p.account_id WHERE p.account_id IN (${marks}) ORDER BY p.account_id`)
    .all(...ids)) as Row[]
  return new Map(rows.map((r) => [String(r.account_id), { plan: String(r.plan), name: String(r.name), institution: String(r.institution), holdingName: r.holding_name ? String(r.holding_name) : null }]))
}

type StatementBalance = { periodEnd: string; balances: { currency?: string; symbol?: string; closing: number }[] }

async function latestStatement(db: Db, accountId: string, onOrBefore?: string): Promise<StatementBalance | null> {
  const row = (onOrBefore
    ? (await db.prepare("SELECT period_end, controls_json FROM statement_documents WHERE account_id = ? AND period_end <= ? ORDER BY period_end DESC LIMIT 1").get(accountId, onOrBefore))
    : (await db.prepare("SELECT period_end, controls_json FROM statement_documents WHERE account_id = ? ORDER BY period_end DESC LIMIT 1").get(accountId))) as Row | undefined
  if (!row) return null
  const controls = JSON.parse(String(row.controls_json)) as { balances?: { currency?: string; symbol?: string; closing: number }[] }
  return { periodEnd: String(row.period_end), balances: controls.balances ?? [] }
}

function cadClosing(statement: StatementBalance | null): number | null {
  const cad = statement?.balances.find((b) => (b.symbol ?? b.currency) === "CAD")
  return cad ? n(cad.closing) : null
}

function unitClosing(statement: StatementBalance | null, symbol: string): number | null {
  const entry = statement?.balances.find((b) => (b.symbol ?? b.currency) === symbol)
  return entry ? n(entry.closing) : null
}

const EXPORT_ONLY = `EXISTS (SELECT 1 FROM transaction_sources ts JOIN sources s ON s.id = ts.source_id WHERE ts.transaction_id = t.id AND s.kind = 'Exports')
  AND NOT EXISTS (SELECT 1 FROM statement_rows r WHERE r.transaction_id = t.id)`

/** Net CAD change from export-only rows after a statement (ledger sign: positive = money out). */
async function exportCashAfter(db: Db, accountId: string, after: string): Promise<{ minor: number; last: string | null }> {
  const row = (await db.prepare(`SELECT -COALESCE(SUM(t.amount_minor), 0) AS v, MAX(t.date) AS last FROM transactions t WHERE t.account_id = ? AND t.date > ? AND t.kind <> 'not_real' AND ${EXPORT_ONLY}`).get(accountId, after)) as Row
  return { minor: n(row.v), last: row.last ? String(row.last) : null }
}

async function exportUnitsAfter(db: Db, accountId: string, symbol: string, after: string): Promise<{ units: number; last: string | null }> {
  const row = (await db.prepare(
    `SELECT COALESCE(SUM(e.quantity_units), 0) AS u, MAX(e.date) AS last FROM asset_events e WHERE e.account_id = ? AND e.symbol = ? AND e.date > ?
     AND e.origin LIKE 'shakepay-export:%' AND NOT EXISTS (SELECT 1 FROM statement_rows r WHERE r.asset_event_id = e.id)`,
  ).get(accountId, symbol, after)) as Row
  return { units: n(row.u), last: row.last ? String(row.last) : null }
}

export type PrivateHolding = {
  id: string; personId: string; name: string; issuer: string | null; heldAt: string | null; currency: "CAD" | "USD"; liquid: boolean
  vestedMinor: number; unvestedGrossMinor: number; taxRateBp: number; asOf: string; nextEvent: string | null
}

/** Manually entered holdings of the people shown (not archived), oldest first. */
export async function readPrivateHoldings(db: Db, scope: Scope, archived = false): Promise<PrivateHolding[]> {
  const people = scope.people.map((p) => p.id)
  if (!people.length) return []
  const rows = await db
    .prepare(`SELECT * FROM holdings WHERE archived = ${archived ? 1 : 0} AND person_id IN (${people.map(() => "?").join(",")}) ORDER BY id`)
    .all(...people)
  return rows.map((r) => ({
    id: String(r.id), personId: String(r.person_id), name: String(r.name), issuer: r.issuer ? String(r.issuer) : null, heldAt: r.held_at ? String(r.held_at) : null,
    currency: r.currency === "USD" ? "USD" : "CAD", liquid: n(r.liquid) === 1, vestedMinor: n(r.vested_minor), unvestedGrossMinor: n(r.unvested_gross_minor),
    taxRateBp: n(r.tax_rate_bp), asOf: String(r.as_of), nextEvent: r.next_event ? String(r.next_event) : null,
  }))
}

/** BTC and ETH amounts are coins in units of 1e-8; money is cents. */
export type BalanceCurrency = "CAD" | "USD" | "BTC" | "ETH"
export type EnteredBalance = { asOf: string; currency: BalanceCurrency; amountMinor: number }

/** Latest hand-entered balance per currency (schema 13), optionally on or before a day. */
export async function latestBalances(db: Db, accountId: string, onOrBefore?: string): Promise<EnteredBalance[]> {
  const rows = (await db
    .prepare(
      `SELECT b.as_of, b.currency, b.amount_minor FROM account_balances b WHERE b.account_id = ? AND b.as_of <= ?
       AND b.as_of = (SELECT MAX(x.as_of) FROM account_balances x WHERE x.account_id = b.account_id AND x.currency = b.currency AND x.as_of <= ?)
       ORDER BY b.currency`,
    )
    .all(accountId, onOrBefore ?? "9999-12-31", onOrBefore ?? "9999-12-31")) as Row[]
  return rows.map((r) => ({ asOf: String(r.as_of), currency: r.currency as BalanceCurrency, amountMinor: n(r.amount_minor) }))
}

/** Every dated balance of an account (hand-entered, or an investment account's values), newest first. */
export async function balanceHistory(db: Db, accountId: string): Promise<(EnteredBalance & { note: string | null })[]> {
  const rows = (await db.prepare(
    `SELECT as_of, currency, amount_minor, note FROM account_balances WHERE account_id = ?
     UNION ALL SELECT as_of, 'CAD', value_minor, NULL FROM value_snapshots WHERE account_id = ? AND symbol = '' ORDER BY 1 DESC, 2`,
  ).all(accountId, accountId)) as Row[]
  return rows.map((r) => ({ asOf: String(r.as_of), currency: r.currency as BalanceCurrency, amountMinor: n(r.amount_minor), note: r.note ? String(r.note) : null }))
}

/** The currency of a person's cash-on-hand account (ids from schema 13), or null for other accounts. */
export function cashAccountCurrency(accountId: string): "CAD" | "USD" | null {
  const match = /^cash-on-hand-(cad|usd)-p\d{4,}$/.exec(accountId)
  return match ? (match[1].toUpperCase() as "CAD" | "USD") : null
}

async function flows(db: Db, where: string, ...params: (string | number)[]): Promise<Row[]> {
  return (await db.prepare(`SELECT * FROM account_flows WHERE removed = 0 AND ${where} ORDER BY date, id`).all(...params)) as Row[]
}

async function manual(db: Db, scope: Scope): Promise<ManualValue[]> {
  const people = scope.people.map((p) => p.id)
  if (!people.length) return []
  const rows = (await db
    .prepare(`SELECT person_id, key, value_json, as_of FROM manual_values WHERE person_id IN (${people.map(() => "?").join(",")})`)
    .all(...people)) as Row[]
  return rows.map((r) => ({ personId: String(r.person_id), key: String(r.key), value: JSON.parse(String(r.value_json)), asOf: String(r.as_of) }))
}

export async function readQuotes(db: Db): Promise<Record<string, Quote>> {
  const rows = (await db.prepare("SELECT symbol, price_micros, currency, fetched_at, source FROM quotes").all()) as Row[]
  return Object.fromEntries(rows.map((r) => [String(r.symbol), { symbol: String(r.symbol), priceMicros: n(r.price_micros), currency: String(r.currency), fetchedAt: String(r.fetched_at), source: String(r.source) }]))
}

async function closesSince(db: Db, symbol: string, since: string): Promise<number[]> {
  return ((await db.prepare("SELECT close_micros FROM prices WHERE symbol = ? AND date >= ? ORDER BY date").all(symbol, since)) as Row[]).map((r) => n(r.close_micros))
}

async function closeOn(db: Db, symbol: string, day: string): Promise<number | null> {
  const row = (await db.prepare("SELECT close_micros FROM prices WHERE symbol = ? AND date <= ? ORDER BY date DESC LIMIT 1").get(symbol, day)) as Row | undefined
  return row ? n(row.close_micros) : null
}

const COIN_QUOTE: Record<string, string> = { BTC: "BTC-CAD", ETH: "ETH-CAD" }

/** Cents of `units` (1e-8) at `priceMicros` (1e-6 CAD per coin). */
export function coinValueMinor(units: number, priceMicros: number): number {
  return Math.round((units / 1e8) * (priceMicros / 1e6) * 100)
}

export async function readNetWorth(db: Db, scope: Scope, today: string): Promise<NetWorthModel> {
  const settings = (await readSettings(db, scope))
  const planMap = (await plans(db, scope))
  const holdings: Holding[] = []
  const cash: CashLine[] = []
  const cashOnHand: NetWorthModel["cashOnHand"] = []
  const owed = await readOwed(db, scope, planMap)
  let confirmedThrough: string | null = null
  const seen = (date: string) => {
    if (!confirmedThrough || date > confirmedThrough) confirmedThrough = date
  }

  for (const [accountId, info] of planMap) {
    const share = shareOf(scope, accountId)
    if (info.plan === "CASH" || info.plan === "CASH_ON_HAND" || info.plan === "PREPAID_CARD") {
      // A CSV download may have no balance at all; then only a hand-entered one says what the account holds.
      const latest = info.plan !== "CASH_ON_HAND" ? await latestStatement(db, accountId) : null
      const statement = cadClosing(latest) === null ? null : latest
      const entered = (await latestBalances(db, accountId)).filter((b) => !statement || b.asOf >= statement.periodEnd)
      if (entered.length) {
        // Hand-entered balances newer than any statement (cash on hand, a bank never imported).
        for (const b of entered) {
          const units = Math.round(b.amountMinor * share)
          const usdClose = b.currency === "USD" ? (await closeOn(db, "USD-CAD", today)) : null
          holdings.push({
            key: `balance:${accountId}:${b.currency}`, name: info.name, account: `Hand-entered · ${b.asOf}`, accountId, bucket: "cash", kind: "cash",
            symbol: b.currency === "USD" ? "USD-CAD" : undefined, units, unitLabel: b.currency,
            valueMinor: b.currency === "CAD" ? units : usdClose ? Math.round(units * (usdClose / 1e6)) : 0,
            costMinor: null, status: "manual", statusLabel: `confirmed ${b.asOf}`, share,
          })
          if (info.plan === "CASH_ON_HAND" && (b.currency === "CAD" || b.currency === "USD")) cashOnHand.push({ currency: b.currency, amountMinor: units, asOf: b.asOf })
        }
        continue
      }
      if (!statement) continue
      seen(statement.periodEnd)
      const pendingOut = (await flows(db, "from_account_id = ? AND date > ?", accountId, statement.periodEnd)).reduce((s, f) => s + n(f.amount_minor), 0)
      cash.push({ accountId, name: info.name, closingMinor: Math.round((cadClosing(statement) ?? 0) * share), asOf: statement.periodEnd, pendingOutMinor: Math.round(pendingOut * share) })
    } else if (info.plan === "CRYPTO") {
      const statement = (await latestStatement(db, accountId))
      if (!statement) {
        // A wallet without statements: the coins and money entered by hand, at live prices.
        for (const b of await latestBalances(db, accountId)) {
          const units = Math.round(b.amountMinor * share)
          const coin = b.currency === "BTC" || b.currency === "ETH"
          const symbol = coin ? COIN_QUOTE[b.currency] : b.currency === "USD" ? "USD-CAD" : undefined
          const close = symbol ? (await closeOn(db, symbol, today)) : null
          holdings.push({
            key: `balance:${accountId}:${b.currency}`, name: b.currency === "BTC" ? "Bitcoin" : b.currency === "ETH" ? "Ethereum" : info.name, account: coin ? info.name : `Hand-entered · ${b.asOf}`,
            accountId, bucket: coin ? "crypto" : "cash", kind: coin ? "coin" : "cash", symbol, units, unitLabel: b.currency,
            valueMinor: coin ? (close ? coinValueMinor(units, close) : 0) : b.currency === "CAD" ? units : close ? Math.round(units * (close / 1e6)) : 0,
            costMinor: null, status: "manual", statusLabel: `confirmed ${b.asOf}`, share,
          })
        }
        continue
      }
      seen(statement.periodEnd)
      const exportCash = (await exportCashAfter(db, accountId, statement.periodEnd))
      const walletCad = (cadClosing(statement) ?? 0) + exportCash.minor
      const pendingOut = (await flows(db, "from_account_id = ? AND date > ?", accountId, statement.periodEnd)).reduce((s, f) => s + n(f.amount_minor), 0)
      if (walletCad) cash.push({ accountId, name: `${info.name} (CAD balance)`, closingMinor: Math.round(walletCad * share), asOf: exportCash.last ?? statement.periodEnd, pendingOutMinor: Math.round(pendingOut * share) })
      for (const symbol of ["BTC", "ETH"]) {
        const closing = unitClosing(statement, symbol)
        if (closing === null) continue
        const exported = (await exportUnitsAfter(db, accountId, symbol, statement.periodEnd))
        const units = closing + exported.units
        const opening = (await db.prepare("SELECT as_of, units, cost_minor FROM asset_openings WHERE account_id = ? AND symbol = ?").get(accountId, symbol)) as Row | undefined
        const bought = opening
          ? n(((await db.prepare(
              `SELECT SUM(amount_minor) AS cost FROM transactions WHERE account_id = ? AND kind = 'asset_acquisition'
               AND date >= ? AND description LIKE ?`,
            ).get(accountId, String(opening.as_of), `Bought % ${symbol} @%`)) as Row).cost)
          : 0
        const close = (await closeOn(db, COIN_QUOTE[symbol], statement.periodEnd))
        holdings.push({
          key: `${accountId}:${symbol}`, name: symbol === "BTC" ? "Bitcoin" : "Ethereum", account: info.institution, accountId,
          bucket: "crypto", kind: "coin", symbol: COIN_QUOTE[symbol], units: Math.round(units * share), unitLabel: symbol,
          valueMinor: close ? coinValueMinor(Math.round(units * share), close) : 0,
          costMinor: opening ? Math.round((n(opening.cost_minor) + bought) * share) : null,
          status: "confirmed", share,
          statusLabel: exported.units ? `statement · ${statement.periodEnd} + export · ${exported.last}` : `statement · ${statement.periodEnd}`,
        })
      }
      for (const f of (await flows(db, "account_id = ? AND kind = 'purchase' AND date > ?", accountId, statement.periodEnd))) {
        holdings.push({
          key: `pending:${f.id}`, name: "Bitcoin purchase", account: info.institution, accountId, bucket: "crypto", kind: "coin",
          valueMinor: Math.round(n(f.amount_minor) * share), costMinor: Math.round(n(f.amount_minor) * share),
          status: "pending", statusLabel: "pending statement", share,
        })
      }
    } else if (["TFSA", "FHSA", "RRSP", "GROUP_RRSP", "NONREG"].includes(info.plan)) {
      const snapshot = (await db.prepare("SELECT as_of, value_minor, units_text, unit_price_text, origin FROM value_snapshots WHERE account_id = ? ORDER BY as_of DESC LIMIT 1").get(accountId)) as Row | undefined
      const after = snapshot ? String(snapshot.as_of) : "0000-00-00"
      const added = (await flows(db, "account_id = ? AND date > ? AND kind IN ('contribution','transfer_in')", accountId, after))
      const removed = (await flows(db, "account_id = ? AND date > ? AND kind IN ('withdrawal','transfer_out')", accountId, after))
      const contributed = added.reduce((s, f) => s + n(f.amount_minor), 0) - removed.reduce((s, f) => s + n(f.amount_minor), 0)
      const allIn = (await flows(db, "account_id = ? AND kind IN ('contribution','transfer_in')", accountId)).reduce((s, f) => s + n(f.amount_minor), 0)
      if (!snapshot && allIn === 0) continue // an empty account has nothing to show yet
      if (snapshot) seen(String(snapshot.as_of))
      const isFund = info.plan === "GROUP_RRSP"
      holdings.push({
        key: accountId, name: info.holdingName ?? (isFund ? "Group plan fund" : "Investments"), account: info.name, accountId, bucket: "registered",
        kind: isFund ? "fund" : "etf",
        valueMinor: Math.round(((snapshot ? n(snapshot.value_minor) : 0) + contributed) * share),
        costMinor: Math.round(allIn * share),
        status: snapshot ? "confirmed" : "pending",
        statusLabel: snapshot ? (snapshot.origin === "manual" && !snapshot.unit_price_text ? `hand-entered · ${snapshot.as_of}` : isFund ? "next statement" : `statement · ${snapshot.as_of}`) : "pending statement",
        staticPrice: isFund && snapshot?.unit_price_text ? { text: `$${Number(snapshot.unit_price_text).toFixed(2)}`, label: "statement" } : undefined,
        share,
      })
    }
  }

  const values = (await manual(db, scope))
  // Manually entered holdings (schema 15): vested value counts in net worth; USD converts at the latest rate.
  const privateHoldings = await readPrivateHoldings(db, scope)
  const usdMicros = (await readQuotes(db))["USD-CAD"]?.priceMicros ?? (await closeOn(db, "USD-CAD", today))
  const cad = (minor: number, currency: string) => (currency === "USD" ? (usdMicros ? Math.round(minor * (usdMicros / 1e6)) : 0) : minor)
  for (const h of privateHoldings) {
    holdings.push({ key: `holding:${h.id}`, name: h.name, account: h.heldAt ?? h.issuer ?? "Hand-entered", accountId: "", bucket: "equity", kind: "share",
      valueMinor: cad(h.vestedMinor, h.currency), costMinor: null, status: "manual", statusLabel: `hand-entered · ${h.asOf}`, share: 1 })
  }
  const unvested = privateHoldings.reduce((s, h) => s + cad(h.unvestedGrossMinor, h.currency), 0)
  const employerEquity = privateHoldings.length
    ? {
        vestedMinor: privateHoldings.reduce((s, h) => s + cad(h.vestedMinor, h.currency), 0),
        unvestedGrossMinor: unvested,
        // One blended rate across holdings, weighted by what is still unvested.
        taxRateBp: unvested ? Math.round(privateHoldings.reduce((s, h) => s + cad(h.unvestedGrossMinor, h.currency) * h.taxRateBp, 0) / unvested) : 0,
        asOf: privateHoldings.map((h) => h.asOf).sort().at(-1)!,
        nextTender: privateHoldings.find((h) => h.nextEvent)?.nextEvent ?? undefined,
        liquid: privateHoldings.every((h) => h.liquid),
      }
    : null
  const target = values.find((v) => v.key === "emergency_target")

  const since = new Date(Date.parse(today) - 30 * 86400000).toISOString().slice(0, 10)
  const sparklines: Record<string, number[]> = {}
  const previousClose: Record<string, number> = {}
  for (const symbol of ["BTC-CAD", "ETH-CAD", "XEQT.TO", "USD-CAD"]) {
    sparklines[symbol] = (await closesSince(db, symbol, since))
    const prior = (await db.prepare("SELECT close_micros FROM prices WHERE symbol = ? AND date < ? ORDER BY date DESC LIMIT 1").get(symbol, today)) as Row | undefined
    if (prior) previousClose[symbol] = n(prior.close_micros)
  }

  return {
    holdings, cash, owed, cashOnHand, emergencyTargetMinor: target ? n(target.value.amount_minor) : null, employerEquity, privateHoldings,
    quotes: (await readQuotes(db)), sparklines, previousClose, history: (await readHistory(db, scope, planMap, today)),
    actions: (await readActions(db, scope)), accounts: [...planMap].map(([id, p]) => ({ id, name: p.name, plan: p.plan, holdingName: p.holdingName })),
    confirmedThrough, employer: settings.employerName ?? (await employerName(db, scope)), settings,
  }
}

/** Cards and loans in view, with their share for joint ones. A card without any balance yet still shows, as unknown. */
export async function readOwed(db: Db, scope: Scope, planMap: Map<string, { plan: string; name: string }>, onOrBefore?: string): Promise<OwedLine[]> {
  const accounts = [...planMap].filter(([, p]) => p.plan === "CARD" || p.plan === "LOAN")
  if (!accounts.length) return []
  const statements = await cardBalances(db, accounts.map(([id]) => id))
  const lines: OwedLine[] = []
  for (const [accountId, info] of accounts) {
    const statement = statements.filter((s) => s.accountId === accountId && s.periodEnd && (!onOrBefore || s.periodEnd <= onOrBefore)).sort((a, b) => a.periodEnd!.localeCompare(b.periodEnd!)).at(-1)
    const entered = (await latestBalances(db, accountId, onOrBefore))[0]
    const latest = entered && (!statement || entered.asOf >= statement.periodEnd!) ? { owed: entered.amountMinor, asOf: entered.asOf } : statement ? { owed: statement.closing, asOf: statement.periodEnd! } : null
    lines.push({ accountId, name: info.name, plan: info.plan, owedMinor: Math.round((latest?.owed ?? 0) * shareOf(scope, accountId)), asOf: latest?.asOf ?? null })
  }
  return lines
}

/** Settings of the person shown (the first one in a household view). */
export async function readSettings(db: Db, scope: Scope): Promise<PersonSettings> {
  const person = scope.people[0]?.id
  const rows = person ? ((await db.prepare("SELECT key, value FROM person_settings WHERE person_id = ?").all(person)) as Row[]) : []
  const map = new Map(rows.map((r) => [String(r.key), String(r.value)]))
  const target = Number(map.get("equity_target_bp"))
  return {
    timezone: map.get("timezone") ?? null,
    employerName: map.get("employer_name") ?? null,
    equityPlanName: map.get("equity_plan_name") ?? null,
    equityTargetBp: Number.isInteger(target) && target >= 0 && target <= 10000 ? target : DEFAULT_EQUITY_TARGET_BP,
  }
}

async function employerName(db: Db, scope: Scope): Promise<string | null> {
  const { ids, marks } = scoped(scope)
  const row = (await db.prepare(`SELECT employer FROM account_plans WHERE employer IS NOT NULL AND account_id IN (${marks}) ORDER BY account_id LIMIT 1`).get(...ids)) as Row | undefined
  return row ? String(row.employer) : null
}

function monthEnds(from: string, to: string): string[] {
  const out: string[] = []
  let [year, month] = from.slice(0, 7).split("-").map(Number)
  while (true) {
    const end = new Date(Date.UTC(year, month, 0)).toISOString().slice(0, 10)
    if (end >= to) break
    out.push(end)
    month += 1
    if (month > 12) { month = 1; year += 1 }
  }
  return out
}

/** Month-end values from statements, snapshots and dated hand-entered balances; employer equity has no history. */
export async function readHistory(db: Db, scope: Scope, planMap: Map<string, { plan: string; name: string }>, today: string): Promise<HistoryPoint[]> {
  const bankIds = [...planMap].filter(([, p]) => p.plan === "CASH").map(([id]) => id)
  const cashIds = [...bankIds, ...[...planMap].filter(([, p]) => p.plan === "CASH_ON_HAND").map(([id]) => id)]
  const cryptoIds = [...planMap].filter(([, p]) => p.plan === "CRYPTO").map(([id]) => id)
  const regIds = [...planMap].filter(([, p]) => ["TFSA", "FHSA", "RRSP", "GROUP_RRSP", "NONREG"].includes(p.plan)).map(([id]) => id)
  const marks = cashIds.map(() => "?").join(",") || "NULL"
  // Someone without bank statements still gets a history from the values they entered.
  const otherIds = bankIds.length || cashIds.length ? [] : [...cryptoIds, ...regIds]
  const otherMarks = otherIds.map(() => "?").join(",") || "NULL"
  const bankMarks = bankIds.map(() => "?").join(",") || "NULL"
  const first = (await db.prepare(
    `SELECT MIN(d) AS d FROM (SELECT MIN(period_end) AS d FROM statement_documents WHERE account_id IN (${bankMarks})
     UNION ALL SELECT MIN(as_of) FROM account_balances WHERE account_id IN (${marks})
     UNION ALL SELECT MIN(as_of) FROM account_balances WHERE account_id IN (${otherMarks})
     UNION ALL SELECT MIN(as_of) FROM value_snapshots WHERE account_id IN (${otherMarks}))`,
  ).get(...bankIds, ...cashIds, ...otherIds, ...otherIds)) as Row
  if (!first?.d) return []
  const points: HistoryPoint[] = []
  for (const end of monthEnds(String(first.d), today).slice(-12)) {
    const carried: string[] = []
    let cashMinor = 0
    for (const id of cashIds) {
      const bank = planMap.get(id)?.plan === "CASH"
      // A statement ending within a week after month-end is the best month-end balance (opening of the next period).
      const next = bank ? (await db.prepare("SELECT period_start, controls_json FROM statement_documents WHERE account_id = ? AND period_start > ? AND period_start <= to_char(?::date + 7, 'YYYY-MM-DD') ORDER BY period_start LIMIT 1").get(id, end, end)) as Row | undefined : undefined
      if (next) {
        const balances = (JSON.parse(String(next.controls_json)).balances ?? []) as { currency?: string; symbol?: string; opening: number }[]
        cashMinor += Math.round(n(balances.find((b) => (b.symbol ?? b.currency) === "CAD")?.opening) * shareOf(scope, id))
        continue
      }
      const previous = bank ? await latestStatement(db, id, end) : null
      const before = cadClosing(previous) === null ? null : previous
      const entered = (await latestBalances(db, id, end)).filter((b) => !before || b.asOf >= before.periodEnd)
      if (entered.length) {
        for (const b of entered) {
          const usd = b.currency === "USD" ? (await closeOn(db, "USD-CAD", end)) : null
          if (b.currency === "USD" && !usd) carried.push("USD price")
          const cad = b.currency === "CAD" ? b.amountMinor : usd ? Math.round(b.amountMinor * (usd / 1e6)) : 0
          cashMinor += Math.round(cad * shareOf(scope, id))
          if (b.asOf.slice(0, 7) !== end.slice(0, 7)) carried.push(planMap.get(id)!.name)
        }
        continue
      }
      if (before) cashMinor += Math.round((cadClosing(before) ?? 0) * shareOf(scope, id))
    }
    let cryptoMinor = 0
    for (const id of cryptoIds) {
      const statement = (await latestStatement(db, id, end))
      if (!statement) {
        for (const b of await latestBalances(db, id, end)) {
          const symbol = b.currency === "USD" ? "USD-CAD" : COIN_QUOTE[b.currency]
          const close = symbol ? (await closeOn(db, symbol, end)) : null
          const units = Math.round(b.amountMinor * shareOf(scope, id))
          if (b.currency === "CAD") cashMinor += units
          else if (!close) carried.push(`${b.currency} price`)
          else if (b.currency === "USD") cashMinor += Math.round(units * (close / 1e6))
          else cryptoMinor += coinValueMinor(units, close)
        }
        continue
      }
      cashMinor += Math.round((cadClosing(statement) ?? 0) * shareOf(scope, id))
      for (const symbol of ["BTC", "ETH"]) {
        const units = unitClosing(statement, symbol)
        const close = (await closeOn(db, COIN_QUOTE[symbol], end))
        if (units && close) cryptoMinor += coinValueMinor(Math.round(units * shareOf(scope, id)), close)
        else if (units) carried.push(`${symbol} price`)
      }
    }
    let registeredMinor = 0
    for (const id of regIds) {
      const snap = (await db.prepare("SELECT as_of, value_minor FROM value_snapshots WHERE account_id = ? AND as_of <= ? ORDER BY as_of DESC LIMIT 1").get(id, end)) as Row | undefined
      const after = snap ? String(snap.as_of) : "0000-00-00"
      const added = n(((await db.prepare("SELECT SUM(CASE WHEN kind IN ('contribution','transfer_in') THEN amount_minor ELSE -amount_minor END) AS v FROM account_flows WHERE removed = 0 AND account_id = ? AND date > ? AND date <= ?").get(id, after, end)) as Row).v)
      if (snap && String(snap.as_of).slice(0, 7) !== end.slice(0, 7)) carried.push(planMap.get(id)!.name)
      registeredMinor += Math.round(((snap ? n(snap.value_minor) : 0) + added) * shareOf(scope, id))
    }
    const owedMinor = (await readOwed(db, scope, planMap, end)).reduce((s, l) => s + l.owedMinor, 0)
    points.push({ month: end.slice(0, 7), cashMinor, registeredMinor, cryptoMinor, owedMinor, carried })
  }
  return points
}

export async function readActions(db: Db, scope: Scope): Promise<Action[]> {
  const people = scope.people.map((p) => p.id)
  if (!people.length) return []
  const rows = (await db
    .prepare(`SELECT id, person_id, due_date, due_label, title, state, done_at FROM actions WHERE state <> 'removed' AND person_id IN (${people.map(() => "?").join(",")}) ORDER BY COALESCE(due_date, '9999'), id`)
    .all(...people)) as Row[]
  return rows.map((r) => ({ id: String(r.id), personId: String(r.person_id), dueDate: r.due_date ? String(r.due_date) : null, dueLabel: r.due_label ? String(r.due_label) : null, title: String(r.title), state: r.state === "done" ? "done" : "open", doneAt: r.done_at ? String(r.done_at) : null }))
}
