import { isSpendingKind } from "./categories"
import type { TransactionFilter, TransactionSort } from "./entities"

export type Search = Record<string, string | string[] | undefined>

function one(value: string | string[] | undefined): string | undefined {
  const v = Array.isArray(value) ? value[0] : value
  return v?.trim() ? v.trim() : undefined
}

export const TRANSACTION_SORT_LABELS: Record<TransactionSort, string> = {
  date: "Date", description: "Description", account: "Account", category: "Category", amount: "Amount",
}

export function transactionOrder(sort: TransactionSort): "asc" | "desc" {
  return sort === "date" || sort === "amount" ? "desc" : "asc"
}

export function parseTransactionSort(value: Search[string]): { sort: TransactionSort; order: "asc" | "desc" } {
  const [field, direction] = one(value)?.split("-") ?? []
  if (!field || !Object.hasOwn(TRANSACTION_SORT_LABELS, field)) return { sort: "date", order: "desc" }
  const sort = field as TransactionSort
  return { sort, order: direction === "asc" || direction === "desc" ? direction : transactionOrder(sort) }
}

/** Every non-empty value of a repeated parameter. */
function many(value: Search[string]): string[] {
  return [...new Set([value ?? []].flat().map((v) => v.trim()).filter(Boolean))].slice(0, 100)
}

const DATE = /^\d{4}-\d{2}-\d{2}$/

/**
 * Whether Transactions leaves out what isn't spending. It does unless asked to show it ("show"), except
 * where that would hide what was asked for: a statement's rows (until "hide"), or a chosen type that isn't spending.
 */
export function hidesNonSpending({ view, kinds = [], statement }: { view?: string; kinds?: readonly string[]; statement?: number }): boolean {
  if (kinds.some((kind) => !isSpendingKind(kind))) return false
  return view ? view !== "show" : statement === undefined
}

/** Transactions-page filters from the URL; anything malformed is ignored. */
export function parseTransactionFilter(search: Search): TransactionFilter & { page: number } {
  const statement = one(search.statement)
  const from = one(search.from)
  const to = one(search.to)
  return {
    account: many(search.account),
    statement: statement && /^\d{1,9}$/.test(statement) ? Number(statement) : undefined,
    from: from && DATE.test(from) ? from : undefined,
    to: to && DATE.test(to) ? to : undefined,
    category: many(search.category),
    kind: many(search.kind),
    q: one(search.q)?.slice(0, 100),
    merchant: one(search.merchant)?.slice(0, 500),
    months: [...new Set((Array.isArray(search.month) ? search.month : [search.month])
      .filter((month): month is string => Boolean(month && /^\d{4}-(0[1-9]|1[0-2])$/.test(month))))].slice(0, 24),
    currency: many(search.currency).filter((c) => /^[A-Z]{3}$/.test(c)),
    overridden: one(search.overridden) === "1",
    group: many(search.group).filter((g) => /^G\d{4,}$/.test(g)),
    page: /^\d{1,9}$/.test(one(search.page) ?? "") ? Math.max(1, Number(one(search.page))) : 1,
  }
}

