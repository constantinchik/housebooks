"use server"

import { refresh } from "next/cache"
import { financeApi } from "@/lib/finance/finance-api"
import { withLedger } from "@/lib/finance/ledger"
import { assertCanEdit } from "@/lib/finance/scope"
import { currentViewer } from "@/lib/finance/session"

/** Net Worth writes. Each re-authorizes, checks the viewer may edit that person, then calls finance-api. */

export type ActionResult = { ok?: boolean; error?: string }

const PERSON = /^P\d{4,}$/
const ACTION = /^A\d{4,}$/
const DATE = /^\d{4}-\d{2}-\d{2}$/

function text(form: FormData, name: string): string {
  const value = form.get(name)
  return typeof value === "string" ? value.trim() : ""
}

/** "1,234.56" → 123456 cents; undefined if not a plain non-negative amount. */
function cents(value: string): number | undefined {
  const clean = value.replace(/[$,\s]/g, "")
  if (!/^\d+(\.\d{1,2})?$/.test(clean)) return undefined
  const [whole, fraction = ""] = clean.split(".")
  return Number(whole) * 100 + Number(fraction.padEnd(2, "0"))
}

async function authorize(form: FormData): Promise<{ person: string; actor: string } | { error: string }> {
  const viewer = await currentViewer()
  const person = text(form, "person_id")
  if (!PERSON.test(person)) return { error: "Unknown person." }
  try {
    (await withLedger(async (db) => (await assertCanEdit(db, viewer, person))))
  } catch {
    return { error: "You can't edit this person's data." }
  }
  return { person, actor: viewer.name }
}

async function call(route: string, body: Record<string, unknown>): Promise<ActionResult> {
  const result = await financeApi(route, body)
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

/** Save every row of the Next actions dialog: edits, state changes, removals and new items. */
export async function saveActions(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await authorize(form)
  if ("error" in auth) return auth
  const ids = form.getAll("id").filter((v): v is string => typeof v === "string")
  const titles = form.getAll("title"), dates = form.getAll("due_date"), labels = form.getAll("due_label"), states = form.getAll("state")
  for (let i = 0; i < ids.length; i++) {
    const id = ids[i]
    const title = String(titles[i] ?? "").trim()
    const due_date = String(dates[i] ?? "").trim()
    const due_label = String(labels[i] ?? "").trim()
    const state = String(states[i] ?? "open")
    if (due_date && !DATE.test(due_date)) return { error: "Dates must be YYYY-MM-DD." }
    if (!["open", "done", "removed"].includes(state)) return { error: "Unknown state." }
    if (id === "new") {
      if (!title) continue
      const result = await financeApi("/wealth/action-create", { person_id: auth.person, title, due_date: due_date || null, due_label: due_label || null, state: state === "removed" ? "open" : state, actor: auth.actor })
      if (!result.ok) return { error: result.error }
    } else if (ACTION.test(id)) {
      if (!title && state !== "removed") return { error: "Every action needs a title." }
      const result = await financeApi("/wealth/action-update", { person_id: auth.person, id, ...(title ? { title } : {}), due_date, due_label, state, actor: auth.actor })
      if (!result.ok) return { error: result.error }
    }
  }
  refresh()
  return { ok: true }
}

export async function setActionState(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await authorize(form)
  if ("error" in auth) return auth
  const id = text(form, "id"), state = text(form, "state")
  if (!ACTION.test(id) || !["open", "done"].includes(state)) return { error: "Unknown action." }
  return call("/wealth/action-update", { person_id: auth.person, id, state, actor: auth.actor })
}


/**
 * The three numbers CRA My Account shows. TFSA and FHSA room are "as of January 1" of this year;
 * the RRSP figure counts only contributions reported up to the first 60 days of the year
 * (the room calculator subtracts later ones), so it is stored as of the day it was read.
 */
export async function addRoomBaseline(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await authorize(form)
  if ("error" in auth) return auth
  const today = text(form, "today")
  if (!DATE.test(today)) return { error: "Missing date." }
  const year = Number(today.slice(0, 4))
  const entries: [string, string][] = [["FHSA", "fhsa"], ["RRSP", "rrsp"], ["TFSA", "tfsa"]]
  let saved = 0
  for (const [plan, field] of entries) {
    const raw = text(form, field)
    if (!raw) continue
    const amount = cents(raw)
    if (amount === undefined) return { error: `Check the ${plan} amount.` }
    const result = await financeApi("/wealth/room-baseline", {
      person_id: auth.person, plan, tax_year: year, as_of: plan === "RRSP" ? today : `${year}-01-01`, amount_minor: amount,
      source: "cra_my_account", note: `Read from CRA My Account on ${today}`, actor: auth.actor,
    })
    if (!result.ok) return { error: result.error }
    saved += 1
  }
  if (!saved) return { error: "Enter at least one amount." }
  refresh()
  return { ok: true }
}

export async function addContribution(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await authorize(form)
  if ("error" in auth) return auth
  const account = text(form, "account_id"), date = text(form, "date"), amount = cents(text(form, "amount"))
  const kind = text(form, "kind") || "contribution"
  if (!account || !DATE.test(date) || !amount) return { error: "Choose an account, a date and an amount." }
  if (!["contribution", "withdrawal", "purchase"].includes(kind)) return { error: "Unknown type." }
  return call("/wealth/flow-add", { person_id: auth.person, account_id: account, date, amount_minor: amount, kind, payer: "self", from_account_id: text(form, "from_account_id") || null, note: text(form, "note") || null, actor: auth.actor })
}

/** Per-person settings and what each account holds. Empty fields clear a setting. */

const HOLDING = /^H\d{4,}$/

/** Create (no id) or change one manually entered holding (schema 15). */
export async function saveHolding(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await authorize(form)
  if ("error" in auth) return auth
  const id = text(form, "id")
  if (id && !HOLDING.test(id)) return { error: "Unknown holding." }
  const name = text(form, "name"), asOf = text(form, "as_of"), currency = text(form, "currency") || "CAD"
  if (!name) return { error: "Give the holding a name." }
  if (!DATE.test(asOf)) return { error: "Choose the date these values are from." }
  if (currency !== "CAD" && currency !== "USD") return { error: "Unknown currency." }
  const vested = cents(text(form, "vested") || "0"), unvested = cents(text(form, "unvested") || "0")
  const rate = Number(text(form, "tax_rate") || "0")
  if (vested === undefined || unvested === undefined) return { error: "Check the amounts (dollars, like 1200 or 1,200.50)." }
  if (!Number.isFinite(rate) || rate < 0 || rate > 100) return { error: "Tax at vest is a percentage from 0 to 100." }
  return call("/wealth/holding-set", {
    person_id: auth.person, id: id || undefined, name, issuer: text(form, "issuer") || null, held_at: text(form, "held_at") || null,
    currency, liquid: form.get("liquid") === "on", vested_minor: vested, unvested_gross_minor: unvested, tax_rate_bp: Math.round(rate * 100),
    as_of: asOf, next_event: text(form, "next_event") || null, actor: auth.actor,
  })
}

/** Archive a holding (it leaves Net Worth; its history stays). */
export async function archiveHolding(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await authorize(form)
  if ("error" in auth) return auth
  const id = text(form, "id")
  if (!HOLDING.test(id)) return { error: "Unknown holding." }
  return call("/wealth/holding-archive", { person_id: auth.person, id, actor: auth.actor, ...(text(form, "restore") === "1" ? { archived: false } : {}) })
}
