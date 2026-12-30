import "server-only"
import { readAccountConfig, type AccountPresentation } from "./account-config"
import { searchCharges } from "./charge-search"
import type { Db } from "./ledger"
import { formatCents } from "./money"
import { displayName, merchantNames, transactionNames } from "./names"
import { daysUntil } from "./networth-values"

export type ReceiptLine = { description: string; quantity: number; line_amount?: string; color?: string; size?: string }
type Facts = { line_items?: ReceiptLine[]; approximate_date?: string; travel?: { review?: string; destination?: string }; taxes?: { label: string; amount: string }[]; order_url?: unknown }
export type Match = {
  id: string; transactionId: string; status: string; date: string; amount: number; currency: string
  kind: string; category: string | null; description: string; account: string; accountId: string; institution: string; presentation?: AccountPresentation; exactReference: boolean; sameAmount: boolean; sameCurrency: boolean; sameMerchant: boolean
}
/** No longer owned: sold for `sold` cents, or broken (0). */
export type ItemArchive = { reason: "sold" | "broken"; endedOn: string; sold: number; currency: string }
export type InventoryItem = {
  id: string; name: string; category: string | null; merchant: string | null; quantity: number
  date: string | null; dateIsApproximate: boolean; amount: string | null; currency: string | null
  variant: string[]; hasPhoto: boolean; email: string | null; orderUrl: string | null; match?: Match; hasCandidate: boolean
  orderTotal: number | null; recordId: string; reviewable: boolean
  /** Whether its charge is known; "review" when one is suggested. */
  charge: "linked" | "review" | "waiting" | "unmatched"
  /** Other items from the same order. */
  sameOrder: { id: string; name: string; category: string | null; hasPhoto: boolean }[]
  archive: ItemArchive | null
}
type InventoryRow = {
  id: string; name: string; category: string | null; merchant: string | null; quantity: number
  record_id: string; date: string | null; currency: string | null; extra_json: string; record_extra: string
  amount_minor: number | null; kind: string; item_count: number
  source_json: string | null; has_photo: number
  archive_reason: ItemArchive["reason"] | null; ended_on: string; sold_minor: number; archive_currency: string
}
type LinkRow = {
  id: string; record_id: string; transaction_id: string; status: string
  date: string; amount_minor: number; currency: string
  kind: string; accepted_category: string | null; description: string; account: string; account_id: string; institution: string; exact_reference: number | null
  same_amount: number | null; same_currency: number | null; merchant: number | null
}

export function emailHref(source: string | null): string | null {
  if (!source) return null
  const id: unknown = JSON.parse(source).message_id
  return typeof id === "string" && /^[a-f0-9]{12,32}$/i.test(id) ? `https://mail.google.com/mail/u/0/#all/${id}` : null
}

function orderHref(value: unknown): string | null {
  if (typeof value !== "string") return null
  const amazon = /^https:\/\/www\.amazon\.ca\/your-orders\/order-details\?orderID=\d{3}-\d{7}-\d{7}$/
  const newegg = /^https:\/\/www\.newegg\.com\/mr\/[A-Za-z0-9_-]{16}\/[A-Za-z0-9_.~-]{100,600}$/
  return value === value.trim() && (amazon.test(value) || newegg.test(value)) ? value : null
}

export function linePrice(amount: string | null | undefined, currency: string | null) {
  if (!amount || !/^-?\d+\.\d{2}$/.test(amount)) return null
  const cents = Number(amount.replace(".", ""))
  return currency && /^[A-Z]{3}$/.test(currency) && Number.isSafeInteger(cents)
    ? `${formatCents(cents, currency)} ${currency}` : `${amount} · currency unconfirmed`
}

async function linksByRecord(db: Db): Promise<Map<string, Match[]>> {
  const rows = (await db.prepare(
    `SELECT l.id, l.record_id, l.transaction_id, l.status, t.date, t.amount_minor, t.currency, t.kind, t.accepted_category, t.description,
        a.name AS account, a.id AS account_id, a.institution, COALESCE((l.evidence_json::jsonb->>'exact_reference') NOT IN ('false','0',''), false) AS exact_reference,
        COALESCE((l.evidence_json::jsonb->>'same_amount') NOT IN ('false','0',''), false) AS same_amount,
        COALESCE((l.evidence_json::jsonb->>'same_currency') NOT IN ('false','0',''), false) AS same_currency,
        COALESCE((l.evidence_json::jsonb->>'merchant') NOT IN ('false','0',''), false) AS merchant
       FROM links l JOIN transactions t ON t.id=l.transaction_id
       JOIN accounts a ON a.id=t.account_id
       WHERE l.status IN ('confirmed','matched_reference','proposed','review','review_ambiguous')
       ORDER BY CASE l.status WHEN 'confirmed' THEN 0 WHEN 'matched_reference' THEN 1 ELSE 2 END,
         exact_reference DESC,
         (COALESCE((l.evidence_json::jsonb->>'same_amount') NOT IN ('false','0',''), false)
          AND COALESCE((l.evidence_json::jsonb->>'same_currency') NOT IN ('false','0',''), false)) DESC, merchant DESC,
         COALESCE((l.evidence_json::jsonb->>'days')::numeric,999) ASC, l.id`,
  ).all()) as LinkRow[]
  const groups = new Map<string, Match[]>()
  for (const row of rows) {
    const group = groups.get(row.record_id) ?? []
    group.push({ id: row.id, transactionId: row.transaction_id, status: row.status, date: row.date, amount: row.amount_minor,
      currency: row.currency, kind: row.kind, category: row.accepted_category, description: row.description, account: row.account, accountId: row.account_id, institution: row.institution, exactReference: Boolean(row.exact_reference),
      sameAmount: Boolean(row.same_amount), sameCurrency: Boolean(row.same_currency), sameMerchant: Boolean(row.merchant) })
    groups.set(row.record_id, group)
  }
  return groups
}

function confirmed(match: Match): boolean {
  return match.status === "confirmed" || match.status === "matched_reference"
}

/** Charges as the rest of the app shows them: the merchant's and the account's own names. */
export async function chargeNames(db: Db): Promise<(match: Match) => Match> {
  const [names, merchants, config] = [await transactionNames(db), await merchantNames(db), await readAccountConfig(db)]
  return (match) => ({
    ...match, description: displayName(match.description, names.get(match.transactionId), merchants).name,
    account: config[match.accountId]?.displayName ?? match.account, presentation: config[match.accountId],
  })
}

export type InventorySort = `${"date" | "amount" | "name" | "merchant"}-${"asc" | "desc"}`

export function parseInventorySort(value: unknown): InventorySort {
  return typeof value === "string" && /^(date|amount|name|merchant)-(asc|desc)$/.test(value) ? value as InventorySort : "date-desc"
}

/** What an item cost in cents, as far as its receipt says. */
export function itemCents(item: Pick<InventoryItem, "amount" | "orderTotal">): number | null {
  return item.amount && /^-?\d+\.\d{2}$/.test(item.amount) ? Number(item.amount.replace(".", "")) : item.orderTotal
}

/**
 * What having the item has cost per day: its price, less what it was sold for, over the days since it was bought
 * (until it was archived). Null without a price or a date. Negative when it sold for more than it cost.
 */
export function costPerDay(item: Pick<InventoryItem, "amount" | "orderTotal" | "currency" | "date" | "archive">, today: string): { cents: number; days: number } | null {
  const price = itemCents(item)
  const { archive, date } = item
  if (price === null || !date || (archive?.sold && archive.currency !== item.currency)) return null
  const days = Math.max(1, daysUntil(archive?.endedOn ?? today, date))
  return { cents: Math.round((price - (archive?.sold ?? 0)) / days), days }
}

/** Items without the value sorted by go last either way; ties are newest first. */
export function sortInventory(items: readonly InventoryItem[], sort: InventorySort): InventoryItem[] {
  const [field, order] = sort.split("-")
  const direction = order === "asc" ? 1 : -1
  const valueOf = (item: InventoryItem) => field === "amount" ? itemCents(item) : field === "name" ? item.name : field === "merchant" ? item.merchant : item.date
  return [...items].sort((a, b) => {
    const x = valueOf(a), y = valueOf(b)
    const byValue = x === null || y === null ? Number(x === null) - Number(y === null)
      : direction * (typeof x === "string" && typeof y === "string" ? x.localeCompare(y, "en", { numeric: true }) : Number(x) - Number(y))
    return byValue || (b.date ?? "").localeCompare(a.date ?? "")
  })
}

function overdueBefore(now: Date): string {
  return new Date(now.getTime() - STATEMENT_DAYS * 86_400_000).toISOString().slice(0, 10)
}

export async function listInventory(db: Db, now = new Date()): Promise<InventoryItem[]> {
  const rows = (await db.prepare(
    `SELECT i.id,i.name,i.category,i.quantity,i.record_id,i.extra_json,r.date,r.merchant,r.currency,r.amount_minor,r.kind,
            r.extra_json AS record_extra,r.source_json,p.item_id IS NOT NULL AS has_photo,
            x.reason AS archive_reason,x.ended_on,x.sold_minor,x.currency AS archive_currency,
            COUNT(*) OVER (PARTITION BY i.record_id) AS item_count
       FROM items i JOIN records r ON r.id=i.record_id LEFT JOIN inventory_photos p ON p.item_id=i.id LEFT JOIN item_archives x ON x.item_id=i.id
       ORDER BY COALESCE(r.date,r.extra_json::jsonb->>'approximate_date',substr(r.source_json::jsonb->>'received_at',1,10)) DESC, i.position DESC`,
  ).all()) as InventoryRow[]
  const links = (await linksByRecord(db))
  const orders = Map.groupBy(rows, (row) => row.record_id)
  const overdue = overdueBefore(now)
  return rows.map((row) => {
    const extra = JSON.parse(row.extra_json) as { line_amount?: string; color?: string; size?: string; currency?: string }
    const record = JSON.parse(row.record_extra) as Facts & { mail_purchase?: boolean }
    const matches = links.get(row.record_id) ?? []
    const match = matches.find(confirmed)
    const onlyLine = record.line_items?.length === 1 ? record.line_items[0] : undefined
    const orderTotal = !extra.line_amount && row.kind === "order_confirmation" && row.quantity === 1 && row.item_count === 1
      && onlyLine?.quantity === 1 && row.amount_minor !== null && row.amount_minor >= 0 && row.currency
      ? row.amount_minor : null
    const date = row.date ?? match?.date ?? record.approximate_date ?? null
    const hasCandidate = matches.some((m) => !confirmed(m))
    return {
      id: row.id, name: row.name, category: row.category, merchant: row.merchant, quantity: row.quantity,
      date,
      dateIsApproximate: !row.date && !match,
      amount: extra.line_amount ?? null, currency: extra.currency ?? row.currency,
      variant: [extra.color, extra.size].filter((value): value is string => Boolean(value)),
      hasPhoto: Boolean(row.has_photo), email: emailHref(row.source_json), match, hasCandidate,
      charge: match ? "linked" : hasCandidate ? "review" : date !== null && date < overdue ? "unmatched" : "waiting",
      sameOrder: orders.get(row.record_id)!.filter((other) => other.id !== row.id).map((other) => ({ id: other.id, name: other.name, category: other.category, hasPhoto: Boolean(other.has_photo) })),
      orderTotal, orderUrl: orderHref(record.order_url), recordId: row.record_id, reviewable: record.mail_purchase === true,
      archive: row.archive_reason ? { reason: row.archive_reason, endedOn: row.ended_on, sold: Number(row.sold_minor), currency: row.archive_currency } : null,
    }
  })
}

type RecordRow = {
  id: string; kind: string; status: string | null; merchant: string | null; date: string | null
  amount_minor: number | null; currency: string | null; extra_json: string; source_json: string | null
}

export async function purchaseReceipts(db: Db, transactionId: string) {
  const rows = (await db.prepare(
    `SELECT * FROM (SELECT DISTINCT r.*, l.status AS link_status FROM links l JOIN records r ON r.id=l.record_id
       WHERE l.transaction_id=? AND r.superseded_by IS NULL
         AND l.status IN ('confirmed','matched_reference','proposed','review','review_ambiguous')) receipts
       ORDER BY CASE link_status WHEN 'confirmed' THEN 0 WHEN 'matched_reference' THEN 1 ELSE 2 END, id`,
  ).all(transactionId)) as (RecordRow & { link_status: string })[]
  const fallback = new Map<string, { payload_json: string }[]>()
  for (const r of (await db.prepare("SELECT record_id, payload_json FROM record_inventory WHERE record_id = ANY(?::text[]) ORDER BY record_id, ordinal").all(rows.map((row) => row.id))) as { record_id: string; payload_json: string }[]) {
    fallback.set(r.record_id, [...(fallback.get(r.record_id) ?? []), r])
  }
  return rows.flatMap((row) => {
    const facts = JSON.parse(row.extra_json) as Facts
    const lines: ReceiptLine[] = facts.line_items?.length ? facts.line_items : (fallback.get(row.id) ?? []).map(({ payload_json }) => {
      const line = JSON.parse(payload_json) as { name: string; description?: string; quantity: number; line_amount?: string }
      return { ...line, description: line.description || line.name }
    })
    if (!lines.length) return []
    return [{
      id: row.id, status: row.link_status, merchant: row.merchant, lines, amount: row.amount_minor,
      currency: row.currency, email: emailHref(row.source_json), taxes: facts.taxes ?? [],
    }]
  })
}

export async function tripEvidence(db: Db, groupId: string) {
  const rows = (await db.prepare(
    `SELECT r.id,r.merchant,r.source_json,b.destination,b.start_date,b.end_date
       FROM travel_bookings b JOIN records r ON r.id=b.record_id
       WHERE b.group_id=? ORDER BY b.start_date,r.id`,
  ).all(groupId)) as {
    id: string; merchant: string | null; source_json: string | null
    destination: string; start_date: string; end_date: string | null
  }[]
  return rows.map((row) => ({ ...row, email: emailHref(row.source_json) }))
}

export type PurchaseQueue = "matches" | "trips" | "waiting" | "unmatched"

/** Statements arrive monthly, so a charge missing after this long is not just late. */
const STATEMENT_DAYS = 45

export function reviewPriority(match?: Match): number {
  if (!match) return 0
  if (match.exactReference && match.sameCurrency && match.sameAmount) return 3
  if (match.sameMerchant && match.sameCurrency && match.sameAmount) return 2
  return 1
}

export async function purchaseReview(db: Db, now = new Date()) {
  const overdue = overdueBefore(now)
  const rows = (await db.prepare(
    `SELECT r.*, b.destination, b.start_date, b.end_date, b.group_id FROM records r
       LEFT JOIN travel_bookings b ON b.record_id=r.id
       WHERE (r.extra_json::jsonb->>'mail_purchase') IN ('true','1') AND r.superseded_by IS NULL
       ORDER BY COALESCE(r.date,r.extra_json::jsonb->>'approximate_date',substr(r.source_json::jsonb->>'received_at',1,10)) DESC,r.id DESC`,
  ).all()) as (RecordRow & { destination: string | null; start_date: string | null; end_date: string | null; group_id: string | null })[]
  const links = (await linksByRecord(db))
  return rows.flatMap((row) => {
    const facts = JSON.parse(row.extra_json) as Facts
    const matches = links.get(row.id) ?? []
    const subject = row.source_json ? (JSON.parse(row.source_json).subject as string | undefined) : undefined
    const travel = row.kind === "travel_booking"
    const reviewTrip = travel && Boolean(row.destination && !row.group_id)
    if (row.kind === "order_update" || (travel && row.group_id && !matches.length)) return []
    if (matches.some(confirmed) && !reviewTrip) return []
    const candidates = matches.filter((m) => !confirmed(m))
    const purchase = row.kind === "order_confirmation" || row.kind === "paid_receipt" || row.kind === "receipt_revision"
    // Appointments, delivery notices and other emails that charged nothing leave nothing to decide.
    if (!reviewTrip && !candidates.length && !(purchase && (row.amount_minor !== null || facts.line_items?.length))) return []
    const received = row.source_json ? (JSON.parse(row.source_json).received_at as string | undefined)?.slice(0, 10) : undefined
    const date = row.date ?? facts.approximate_date ?? received ?? null
    const queue: PurchaseQueue = reviewTrip ? "trips" : candidates.length ? "matches" : date !== null && date < overdue ? "unmatched" : "waiting"
    return [{
      id: row.id, merchant: row.merchant, subject, date,
      dateIsApproximate: !row.date, queue,
      lines: facts.line_items ?? [], amount: row.amount_minor, currency: row.currency,
      email: emailHref(row.source_json), matches: reviewTrip && matches.some(confirmed) ? [] : candidates,
      travel, destination: row.destination, start: row.start_date, end: row.end_date, reviewTrip,
      issue: travel ? facts.travel?.review : undefined,
    }]
  })
}

export type ChargeOption = {
  id: string; date: string; amount: number; currency: string; kind: string; category: string | null; name: string; description: string
  accountId: string; account: string; institution: string; presentation?: AccountPresentation; hasReceipt: boolean
}

export async function chargeOptions(db: Db, recordId: string, query: string): Promise<ChargeOption[]> {
  const record = (await db.prepare("SELECT date, amount_minor, extra_json, source_json FROM records WHERE id=?").get(recordId)) as
    Pick<RecordRow, "date" | "amount_minor" | "extra_json" | "source_json"> | undefined
  if (!record) return []
  const facts = JSON.parse(record.extra_json) as Facts
  const received = record.source_json ? (JSON.parse(record.source_json).received_at as string | undefined)?.slice(0, 10) : undefined
  const rows = (await db.prepare(
    `SELECT t.id, t.date, t.amount_minor AS amount, t.currency, t.kind, t.accepted_category AS category, t.description, a.id AS "accountId", a.name AS account, a.institution,
            EXISTS (SELECT 1 FROM links l WHERE l.transaction_id=t.id AND l.status IN ('confirmed','matched_reference')) AS "hasReceipt"
       FROM transactions t JOIN accounts a ON a.id=t.account_id
       WHERE NOT EXISTS (SELECT 1 FROM links l WHERE l.transaction_id=t.id AND l.record_id=? AND l.status IN ('confirmed','matched_reference'))`,
  ).all(recordId)) as Omit<ChargeOption, "name" | "presentation">[]
  const [names, merchants, config] = [await transactionNames(db), await merchantNames(db), await readAccountConfig(db)]
  const charges = rows.map((row) => {
    const presentation = config[row.accountId]
    return { ...row, amount: Number(row.amount), name: displayName(row.description, names.get(row.id), merchants).name, presentation }
  })
  return searchCharges(charges.map((c) => ({ ...c, account: c.presentation?.displayName ?? c.account })), query,
    { amount: record.amount_minor === null ? null : Number(record.amount_minor), date: record.date ?? facts.approximate_date ?? received ?? null })
}
