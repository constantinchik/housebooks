"use server"

import { refresh } from "next/cache"
import { financeApi } from "@/lib/finance/finance-api"
import type { Rule } from "@/lib/finance/rules"
import { currentUser } from "@/lib/finance/session"

/** The household's categories. finance-api checks on every call that an admin asks. */

export type ActionResult = { ok?: boolean; error?: string; /** The category just added. */ added?: string }

export async function saveCategory(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const text = (name: string) => String(form.get(name) ?? "").trim()
  const result = await financeApi<{ id: string }>("/categories/save", {
    ...(text("id") ? { id: text("id") } : {}), name: text("name"), meaning: text("meaning"), icon: text("icon"), color: Number(text("color")), actor: user.name,
  })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, added: text("id") ? undefined : result.data.id }
}

export async function moveCategory(id: string, to: number): Promise<ActionResult> {
  const user = await currentUser()
  const result = await financeApi("/categories/move", { id, to, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

export type Removal = {
  transactions: number; by_hand: number; totals: Record<string, number>; rules: Rule[]
  /** Questions and suggestions still open. */
  waiting: number
  others: { transactions: number; rules: number }
  /** Sent back on confirming, so nothing happens that wasn't shown. */
  seen: string
}

export async function previewRemoval(id: string): Promise<{ removal?: Removal; error?: string }> {
  const result = await financeApi<Removal>("/categories/removal", { id })
  return result.ok ? { removal: result.data } : { error: result.error }
}

export async function removeCategory(id: string, seen: string, moveTo: string | null): Promise<ActionResult> {
  const user = await currentUser()
  const result = await financeApi("/categories/remove", { id, seen, move_to: moveTo, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

export async function restoreCategory(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const result = await financeApi("/categories/restore", { id: String(form.get("id") ?? ""), actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}
