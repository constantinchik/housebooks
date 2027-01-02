"use server"

import { refresh } from "next/cache"
import { parseAmount } from "@/lib/finance/amount"
import { financeApi } from "@/lib/finance/finance-api"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { chargeOptions, type ChargeOption } from "@/lib/finance/purchases"
import { currentUser } from "@/lib/finance/session"

/** Charges a receipt could belong to: the closest ones, or those that fit what was typed. */
export async function findCharges(record: string, query: string): Promise<{ charges: ChargeOption[]; error?: string }> {
  if (typeof record !== "string" || !/^R\d{4,}$/.test(record) || typeof query !== "string") return { charges: [], error: "Choose a purchase." }
  try {
    return { charges: await withLedger((db) => chargeOptions(db, record, query.slice(0, 120))) }
  } catch (error) {
    if (error instanceof LedgerError) return { charges: [], error: error.message }
    throw error
  }
}

export async function attachReceipt(_state: { error?: string }, form: FormData): Promise<{ error?: string }> {
  const user = await currentUser()
  const id = form.get("record")
  const transaction = form.get("transaction")
  if (typeof id !== "string" || !/^R\d{4,}$/.test(id) || typeof transaction !== "string" || !/^T\d{4,}$/.test(transaction)) return { error: "Choose a charge." }
  const result = await financeApi("/purchase-mail/attach", { id, transaction, actor: user.name, reason: "Charge chosen for this receipt" })
  if (!result.ok) return { error: result.error }
  refresh()
  return {}
}

/** Link a suggested charge to its receipt, say it isn't the one, or take that decision back. */
export async function decideMatch(id: string, decision: "confirmed" | "rejected" | "reopened"): Promise<{ error?: string }> {
  const user = await currentUser()
  if (typeof id !== "string" || !/^L\d{4,}$/.test(id) || !["confirmed", "rejected", "reopened"].includes(decision)) return { error: "Choose a suggested charge." }
  const result = await financeApi("/purchase-mail/link", { id, decision, actor: user.name, reason: decision === "reopened" ? "Decision undone" : "Reviewed purchase evidence" })
  if (!result.ok) return { error: result.error }
  refresh()
  return {}
}

/** An item that was sold (for how much) or broke. */
export async function archiveItem(_state: { ok?: boolean; error?: string }, form: FormData): Promise<{ ok?: boolean; error?: string }> {
  const user = await currentUser()
  const id = form.get("id"), reason = form.get("reason"), day = form.get("ended_on")
  if (typeof id !== "string" || !/^I\d{4,}$/.test(id) || (reason !== "sold" && reason !== "broken")) return { error: "Choose whether it was sold or is broken." }
  if (typeof day !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(day)) return { error: "Enter a date." }
  const amount = parseAmount(String(form.get("amount") ?? ""))
  if (reason === "sold" && (amount === undefined || amount < 0)) return { error: "Enter what it was sold for, such as 250 or 250.00." }
  const result = await financeApi("/inventory/archive", { id, reason, ended_on: day, sold_minor: reason === "sold" ? amount : 0, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

export async function restoreItem(_state: { ok?: boolean; error?: string }, form: FormData): Promise<{ ok?: boolean; error?: string }> {
  const user = await currentUser()
  const id = form.get("id")
  if (typeof id !== "string" || !/^I\d{4,}$/.test(id)) return { error: "Choose an item." }
  const result = await financeApi("/inventory/restore", { id, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

export async function assignTrip(_state: { error?: string }, form: FormData): Promise<{ error?: string }> {
  const user = await currentUser()
  const id = form.get("id")
  const group = form.get("group")
  if (typeof id !== "string" || !/^R\d{4,}$/.test(id) || typeof group !== "string" || !(group === "new" || /^G\d{4,}$/.test(group))) return { error: "Choose a trip group." }
  const result = await financeApi("/purchase-mail/trip", { id, group, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return {}
}
