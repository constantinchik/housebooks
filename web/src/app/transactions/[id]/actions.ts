"use server"

import { refresh } from "next/cache"
import { isCategoryId } from "@/lib/finance/categories"
import { financeApi } from "@/lib/finance/finance-api"
import { currentUser } from "@/lib/finance/session"

export type Scope = "transaction" | "merchant" | "merchant_rule"
export type RuleConflict = { index: number; rule: Record<string, string>; replaceable: boolean }
export type OverrideState =
  | { step: "edit"; error?: string }
  | { step: "decide"; conflicts: RuleConflict[]; sha256: string; count: number; merchantKey: string; error?: string }
  | { step: "done"; message: string }

const KINDS = ["spending", "income", "internal_transfer", "card_settlement", "asset_acquisition", "asset_disposal", "not_real"] as const
const SCOPES: readonly Scope[] = ["transaction", "merchant", "merchant_rule"]
const RULE_MODES = ["append", "first", "replace", "skip"] as const

function text(form: FormData, name: string): string {
  const value = form.get(name)
  return typeof value === "string" ? value.trim() : ""
}

/** Override form: validates input, re-authorizes, asks about rule conflicts, then writes via finance-api. */
export async function applyOverride(_previous: OverrideState, form: FormData): Promise<OverrideState> {
  const user = await currentUser()
  const id = text(form, "id")
  const kind = text(form, "kind")
  const category = text(form, "category")
  const scope = text(form, "scope") as Scope
  const reason = text(form, "reason") || "Manual override"
  if (!/^T\d{4,}$/.test(id)) return { step: "edit", error: "Unknown transaction." }
  if (!(KINDS as readonly string[]).includes(kind)) return { step: "edit", error: "Choose a type." }
  if (!SCOPES.includes(scope)) return { step: "edit", error: "Choose what to apply it to." }
  if (kind === "spending" && category && !isCategoryId(category)) return { step: "edit", error: "Choose a category." }
  if (kind === "spending" && scope === "merchant_rule" && !category) return { step: "edit", error: "A saved rule needs a category." }
  if (reason.length > 300) return { step: "edit", error: "Keep the reason under 300 characters." }

  const body: Record<string, unknown> = {
    id, scope, kind, category: kind === "spending" ? category || null : null, reason, actor: user.name,
  }

  if (scope === "merchant_rule") {
    const mode = text(form, "ruleMode")
    const sha256 = text(form, "ruleSha")
    if (!mode) {
      // First submit: look for existing rules that already match this merchant.
      const preview = await financeApi<{ count: number; merchant_key: string; rule: { conflicts: RuleConflict[]; sha256: string } }>(
        "/transactions/preview", body)
      if (!preview.ok) return { step: "edit", error: preview.error }
      const { conflicts, sha256: sha } = preview.data.rule
      if (conflicts.length) return { step: "decide", conflicts, sha256: sha, count: preview.data.count, merchantKey: preview.data.merchant_key }
      body.rule = { mode: "append", sha256: sha }
    } else {
      if (!(RULE_MODES as readonly string[]).includes(mode) || !/^[0-9a-f]{64}$/.test(sha256)) return { step: "edit", error: "Choose what to do with the existing rule." }
      body.rule = { mode, sha256 }
    }
  }

  const result = await financeApi<{ count: number; rule?: { index: number; existing?: boolean } }>("/transactions/override", body)
  if (!result.ok) return { step: "edit", error: result.error }
  refresh()
  const rows = `${result.data.count} transaction${result.data.count === 1 ? "" : "s"}`
  if (result.data.count === 0) return { step: "done", message: "Nothing changed: the values were already set." }
  const rule = result.data.rule
  if (!rule) return { step: "done", message: `Updated ${rows}.` }
  return { step: "done", message: rule.existing ? `Updated ${rows}; rule #${rule.index + 1} already does this.` : `Updated ${rows} and saved a rule (#${rule.index + 1}).` }
}

/** Undo: restore the automatic category/type; rules may decide the row again. */
export async function clearOverride(_previous: { ok?: boolean; error?: string }, form: FormData): Promise<{ ok?: boolean; error?: string }> {
  const user = await currentUser()
  const id = text(form, "id")
  if (!/^T\d{4,}$/.test(id)) return { error: "Unknown transaction." }
  const result = await financeApi("/transactions/clear", { id, reason: "Override cleared", actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

export type RenameState = { error?: string; message?: string }

/** Rename: give this transaction, every row from its merchant, or the merchant itself (future rows too) a name. Empty restores the statement text. */
export async function renameTransaction(_previous: RenameState, form: FormData): Promise<RenameState> {
  const user = await currentUser()
  const id = text(form, "id")
  const name = text(form, "name").replace(/\s+/g, " ")
  const scope = text(form, "scope") as Scope
  const reason = text(form, "reason") || "Renamed"
  if (!/^T\d{4,}$/.test(id)) return { error: "Unknown transaction." }
  if (!SCOPES.includes(scope)) return { error: "Choose what to apply it to." }
  if (name.length > 120) return { error: "Keep the name under 120 characters." }
  if (reason.length > 300) return { error: "Keep the reason under 300 characters." }
  const result = await financeApi<{ count: number; changed?: unknown }>("/transactions/rename", { id, scope, name: name || null, reason, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  const what = name ? `“${name}”` : "the statement text"
  if (scope === "merchant_rule") return { message: `This merchant now shows as ${what}, including future imports.` }
  const n = result.data.count
  return { message: n ? `${n} transaction${n === 1 ? "" : "s"} now show${n === 1 ? "s" : ""} ${what}.` : "Nothing changed: that name was already set." }
}

export type RetypeResult = { error?: string; merchant?: { key: string; count: number } }

/** The type chip: set one transaction's category or type. Also says how many rows its merchant has, to offer them next. */
export async function retypeTransaction(id: string, choice: { kind: string; category: string | null }): Promise<RetypeResult> {
  const user = await currentUser()
  if (typeof id !== "string" || !/^T\d{4,}$/.test(id)) return { error: "Unknown transaction." }
  if (!(KINDS as readonly string[]).includes(choice?.kind)) return { error: "Choose a type." }
  const category = choice.kind === "spending" ? choice.category || null : null
  if (category && !isCategoryId(category)) return { error: "Choose a category." }
  const result = await financeApi("/transactions/override", { id, scope: "transaction", kind: choice.kind, category, reason: "Manual override", actor: user.name })
  if (!result.ok) return { error: result.error }
  const merchant = await financeApi<{ count: number; merchant_key: string }>("/transactions/preview", { id, scope: "merchant" })
  refresh()
  return merchant.ok && merchant.data.merchant_key ? { merchant: { key: merchant.data.merchant_key, count: merchant.data.count } } : {}
}

const ID = /^T\d{4,}$/

/** Ask the AI for a name, a category and its reasons. It answers in the background; the page shows when it is there. */
export async function askAi(id: string): Promise<{ error?: string }> {
  const user = await currentUser()
  if (typeof id !== "string" || !ID.test(id)) return { error: "Unknown transaction." }
  const result = await financeApi("/transactions/review", { id, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return {}
}

/** Take the AI's name over one a person gave: for the whole merchant, or only this row when only it was named. */
export async function renameMerchant(id: string, name: string, onlyThis: boolean): Promise<{ error?: string }> {
  const user = await currentUser()
  if (typeof id !== "string" || !ID.test(id) || typeof name !== "string" || !name.trim() || name.length > 120) return { error: "Unknown name." }
  const result = await financeApi("/transactions/rename", { id, scope: onlyThis ? "transaction" : "merchant_rule", name, reason: "Suggested by AI", actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return {}
}

/** One click: always sort this merchant this way. `sha256` proves the rules are still those the offer was made for. */
export async function createRule(id: string, choice: { kind: string; category: string | null }, why: string, sha256: string): Promise<{ error?: string; changed?: number }> {
  const user = await currentUser()
  if (typeof id !== "string" || !ID.test(id) || !(KINDS as readonly string[]).includes(choice?.kind)) return { error: "Unknown transaction." }
  const category = choice.kind === "spending" ? choice.category : null
  if (choice.kind === "spending" && !isCategoryId(category)) return { error: "Choose a category." }
  if (typeof sha256 !== "string" || !/^[0-9a-f]{64}$/.test(sha256)) return { error: "Reload and try again." }
  const reason = (typeof why === "string" && why.trim() ? `AI: ${why.trim()}` : "Suggested by AI").slice(0, 300)
  const result = await financeApi<{ changed: number }>("/transactions/rule", { id, scope: "transaction", kind: choice.kind, category, sha256, reason, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { changed: result.data.changed }
}
