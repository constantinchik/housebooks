"use server"

import { refresh } from "next/cache"
import { financeApi } from "@/lib/finance/finance-api"
import { withLedger } from "@/lib/finance/ledger"
import { assertCanEdit } from "@/lib/finance/scope"
import { currentViewer } from "@/lib/finance/session"
import { currentDay } from "@/lib/finance/entities"

export type ActionResult = { ok?: boolean; error?: string }

const DATE = /^\d{4}-\d{2}-\d{2}$/

function text(form: FormData, name: string): string {
  const value = form.get(name)
  return typeof value === "string" ? value.trim() : ""
}

/** "1,234.56" → 123456 cents; undefined if not a plain positive amount. */
function cents(value: string): number | undefined {
  const clean = value.replace(/[$,\s]/g, "")
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return undefined
  const [whole, fraction = ""] = clean.split(".")
  const result = Number(whole) * 100 + Number(fraction.padEnd(2, "0"))
  return result > 0 && Number.isSafeInteger(result) ? result : undefined
}

/** The account's owner, if the viewer may edit them. */
async function owner(accountId: string, viewer: Awaited<ReturnType<typeof currentViewer>>): Promise<{ id: string } | { error: string }> {
  try {
    const id = (await withLedger(async (db) => {
      const row = (await db.prepare("SELECT person_id FROM account_owners WHERE account_id = ? ORDER BY share_bp DESC, person_id LIMIT 1").get(accountId)) as { person_id: string } | undefined
      if (row) (await assertCanEdit(db, viewer, row.person_id))
      return row?.person_id
    }, undefined, { ...viewer, view: "household" })) // your own account stays editable in Settings while you view someone else's
    return id ? { id } : { error: "Unknown account." }
  } catch {
    return { error: "You can't edit this account." }
  }
}

/** Sets (or, with remove=1, deletes) a card's credit limit from a date on. Re-authorizes against the account's owner. */
export async function saveCreditLimit(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const viewer = await currentViewer()
  const accountId = text(form, "account_id")
  const effectiveFrom = text(form, "effective_from")
  const remove = text(form, "remove") === "1"
  if (!DATE.test(effectiveFrom)) return { error: "Pick the date the limit took effect." }
  const limit = remove ? undefined : cents(text(form, "limit"))
  if (!remove && limit === undefined) return { error: "Enter the limit in dollars, like 2500 or 2,500.00." }
  const person = await owner(accountId, viewer)
  if ("error" in person) return person
  const result = await financeApi("/wealth/credit-limit", {
    person_id: person.id, account_id: accountId, effective_from: effectiveFrom, actor: viewer.name,
    ...(remove ? { remove: true } : { limit_minor: limit }),
  })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

/** "−1,234.56" → −123456 cents; zero and overdrawn balances are allowed. */
function signedCents(value: string): number | undefined {
  const clean = value.replace(/[$,\s]/g, "").replace("−", "-")
  if (!/^-?\d+(\.\d{1,2})?$/.test(clean)) return undefined
  const negative = clean.startsWith("-")
  const [whole, fraction = ""] = clean.replace("-", "").split(".")
  const result = Number(whole) * 100 + Number(fraction.padEnd(2, "0"))
  return Number.isSafeInteger(result) ? (negative ? -result : result) : undefined
}

/** "0.25" coins → units of 1e-8. */
function coinUnits(value: string): number | undefined {
  const match = /^(\d{1,8})(?:\.(\d{1,8}))?$/.exec(value.replace(/[,\s]/g, ""))
  return match ? Number(match[1]) * 1e8 + Number((match[2] ?? "").padEnd(8, "0")) : undefined
}

/** A dated, hand-entered balance for a cash account without statements, an investment's value, coins held, or what is owed. */
export async function saveBalance(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const viewer = await currentViewer()
  const accountId = text(form, "account_id")
  const asOf = text(form, "as_of")
  const currency = text(form, "currency") || "CAD"
  if (!DATE.test(asOf)) return { error: "Pick the date of this balance." }
  if (!["CAD", "USD", "BTC", "ETH"].includes(currency)) return { error: "Unknown currency." }
  const coin = currency === "BTC" || currency === "ETH"
  const amount = coin ? coinUnits(text(form, "amount")) : signedCents(text(form, "amount"))
  if (amount === undefined) return { error: coin ? "Enter the number of coins, like 0.25." : "Enter the balance in dollars, like 250 or 1,250.00." }
  const person = await owner(accountId, viewer)
  if ("error" in person) return person
  const result = await financeApi("/wealth/balance", {
    person_id: person.id, account_id: accountId, as_of: asOf, currency, amount_minor: amount, actor: viewer.name,
  })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

const REASONS = new Set(["no_activity", "unavailable", "other"])

/** Settles a month that has no statement (or, with remove=1, un-settles it). */
export async function settleStatementMonth(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const viewer = await currentViewer()
  const accountId = text(form, "account_id")
  const period = text(form, "period")
  const remove = text(form, "remove") === "1"
  const reason = text(form, "reason")
  const note = text(form, "note")
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(period)) return { error: "Unknown month." }
  if (!remove && !REASONS.has(reason)) return { error: "Pick a reason." }
  if (!remove && reason === "other" && !note) return { error: "Say why there's no statement." }
  if (note.length > 200) return { error: "Keep the note under 200 characters." }
  const person = await owner(accountId, viewer)
  if ("error" in person) return person
  const result = await financeApi("/wealth/statement-waiver", {
    person_id: person.id, account_id: accountId, period, actor: viewer.name,
    ...(remove ? { remove: true } : { reason, note: note || undefined }),
  })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

/** Puts off a month whose statement isn't out yet (or, with remove=1, ends the snooze). */
export async function snoozeStatementMonth(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const viewer = await currentViewer()
  const accountId = text(form, "account_id")
  const period = text(form, "period")
  const remove = text(form, "remove") === "1"
  const until = text(form, "until")
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(period)) return { error: "Unknown month." }
  if (!remove && !/^\d{4}-\d{2}-\d{2}$/.test(until)) return { error: "Pick a day." }
  const day = currentDay()
  if (!remove && until <= day) return { error: "Pick a day after today." }
  if (!remove && until > `${Number(day.slice(0, 4)) + 1}${day.slice(4)}`) return { error: "Pick a day within a year." }
  const person = await owner(accountId, viewer)
  if ("error" in person) return person
  const result = await financeApi("/wealth/statement-snooze", {
    person_id: person.id, account_id: accountId, period, actor: viewer.name, ...(remove ? { remove: true } : { until }),
  })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

const TYPES = new Set(["chequing", "savings", "credit_card", "prepaid_card", "wallet", "investment", "other"])
const PLANS = new Set(["CASH", "CASH_ON_HAND", "CARD", "PREPAID_CARD", "CRYPTO", "TFSA", "FHSA", "RRSP", "GROUP_RRSP", "NONREG", "LOAN"])

/** A new account owned by the signed-in person (schema 17). */
export async function createAccount(_previous: ActionResult & { id?: string }, form: FormData): Promise<ActionResult & { id?: string }> {
  const viewer = await currentViewer()
  const name = text(form, "name"), institution = text(form, "institution"), plan = text(form, "plan"), type = text(form, "type")
  if (!name || name.length > 80) return { error: "Give the account a name (up to 80 characters)." }
  if (!PLANS.has(plan)) return { error: "Choose what kind of account this is." }
  if (plan !== "CASH_ON_HAND" && (!institution || institution.length > 60)) return { error: "Name the bank or provider (up to 60 characters)." }
  if (type && !TYPES.has(type)) return { error: "Unknown account type." }
  const result = await financeApi<{ id: string }>("/accounts/create", { name, institution, plan, type: type || undefined, actor: viewer.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, id: result.data.id }
}

/** Name, type, colour, order, sign-in link, statement schedule and archive of one account. */
export async function saveAccountSettings(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const viewer = await currentViewer()
  const accountId = text(form, "account_id")
  const type = text(form, "type"), color = text(form, "color"), order = text(form, "order"), link = text(form, "online_banking")
  const from = text(form, "statements_from"), every = text(form, "statement_every")
  if (type && !TYPES.has(type)) return { error: "Unknown account type." }
  const plan = text(form, "plan")
  if (plan && plan !== "CARD" && plan !== "PREPAID_CARD") return { error: "A card is a credit card or a prepaid card." }
  if (color && !/^#[0-9a-fA-F]{3,8}$/.test(color)) return { error: "Colour is a hex value like #005daa." }
  if (order && !/^-?\d{1,4}$/.test(order)) return { error: "Order is a whole number." }
  if (link && !/^https:\/\/\S+$/.test(link)) return { error: "The sign-in link must start with https://." }
  if (from && !/^\d{4}-(0[1-9]|1[0-2])$/.test(from)) return { error: "First statement month is YYYY-MM." }
  if (every && !["1", "2", "3", "4", "6", "12"].includes(every)) return { error: "Choose how often statements come." }
  const result = await financeApi("/accounts/settings", {
    account_id: accountId, actor: viewer.name, display_name: text(form, "display_name") || null, type: type || null, color: color || null,
    sort_order: order ? Number(order) : null, online_banking: link || null, statements_from: from || null,
    statement_every: every ? Number(every) : null, archived: form.get("archived") === "on", plan: plan || undefined,
  })
  if (!result.ok) return { error: result.error }
  if (form.has("holding_name")) {
    // What an investment account holds (shown in Net Worth's Holdings); belongs to the account's owner.
    const holder = await owner(accountId, viewer)
    if ("error" in holder) return holder
    const named = await financeApi("/wealth/holding-name", { person_id: holder.id, account_id: accountId, name: text(form, "holding_name"), actor: viewer.name })
    if (!named.ok) return { error: named.error }
  }
  refresh()
  return { ok: true }
}

const IMAGE_KINDS = new Set(["logo", "logo-dark", "card"])

/** Upload a logo or card image (PNG, JPEG or WebP, up to 2 MB); finance-api stores it by content. */
export async function uploadAccountImage(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const viewer = await currentViewer()
  const accountId = text(form, "account_id"), kind = text(form, "kind")
  if (!IMAGE_KINDS.has(kind)) return { error: "Unknown image." }
  if (form.get("remove") === "1") {
    const removed = await financeApi("/accounts/image-remove", { account_id: accountId, kind, actor: viewer.name })
    if (!removed.ok) return { error: removed.error }
    refresh()
    return { ok: true }
  }
  const file = form.get("image")
  if (!(file instanceof File) || file.size === 0) return { error: "Choose an image." }
  if (file.size > 2 * 1024 * 1024) return { error: "Images are up to 2 MB." }
  const data = Buffer.from(await file.arrayBuffer()).toString("base64")
  const result = await financeApi("/accounts/image", { account_id: accountId, kind, data_base64: data, actor: viewer.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}
