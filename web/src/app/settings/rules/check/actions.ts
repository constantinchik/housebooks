"use server"

import { refresh } from "next/cache"
import { financeApi } from "@/lib/finance/finance-api"
import { currentUser } from "@/lib/finance/session"

/** Looking through one's own past transactions for a category (finance/sorting/category_check.py). */

type Result = { ok?: boolean; error?: string; count?: number }

async function call(step: string, body: Record<string, unknown> = {}): Promise<Result> {
  const user = await currentUser()
  const result = await financeApi<{ changed?: number; count?: number }>(step, { ...body, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, count: result.data.changed ?? result.data.count }
}

export const startCheck = async (category: string, from: string[]) => call("/category-check/start", { category, from })
/** The whole merchant and its rule, or only `ids`. */
export const acceptCheck = async (keys: string[], ids?: string[]) => call("/category-check/accept", { keys, ...(ids ? { ids } : {}) })
export const keepCheck = async (keys: string[]) => call("/category-check/keep", { keys })
export const continueCheck = async () => call("/category-check/again")
export const closeCheck = async () => call("/category-check/close")
/** Transactions a removed category left unsorted: now the AI may sort them. */
export const sortLeftovers = async () => call("/categories/sort")
