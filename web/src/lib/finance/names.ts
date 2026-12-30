import type { Db } from "./ledger"
import { merchantKey } from "./merchants"

/**
 * Names for transactions. The statement text stays as imported. A transaction's own name wins over its
 * merchant's (both given by people, finance/sorting/names.py), then the name made automatically
 * (finance/sorting/autoname.py); with none of them the statement text shows.
 */
export type Renamed = "transaction" | "merchant" | "auto"
export type MerchantName = { name: string; auto: boolean }

/** Merchant names by merchant key (small: one row per named merchant). */
export async function merchantNames(db: Db): Promise<Map<string, MerchantName>> {
  // Later rows win: names people gave over automatic ones, then the viewer's own over those of people who share with them.
  const rows = (await db.prepare(
    `SELECT merchant_key, name, auto FROM (SELECT person_id, merchant_key, name, 0 AS auto FROM merchant_names
       UNION ALL SELECT person_id, merchant_key, name, 1 FROM merchant_auto_names WHERE name IS NOT NULL) n
     ORDER BY auto DESC, person_id = finance_viewer() NULLS FIRST`,
  ).all()) as { merchant_key: string; name: string; auto: number }[]
  return new Map(rows.map((r) => [r.merchant_key, { name: r.name, auto: Number(r.auto) === 1 }]))
}

/** Every transaction's own name, by id. */
export async function transactionNames(db: Db): Promise<Map<string, string>> {
  const rows = (await db.prepare("SELECT transaction_id, name FROM transaction_names").all()) as { transaction_id: string; name: string }[]
  return new Map(rows.map((r) => [r.transaction_id, r.name]))
}

/** `description` as the ledger has it: its merchant key depends on the padding some banks print between columns. */
export function displayName(description: string, own: string | null | undefined, merchants: ReadonlyMap<string, MerchantName>): { name: string; renamed?: Renamed } {
  const statementText = description.replace(/\s+/g, " ").trim()
  if (own) return { name: own, renamed: "transaction" }
  const merchant = merchants.size ? merchants.get(merchantKey(description)) : undefined
  return merchant ? { name: merchant.name, renamed: merchant.auto ? "auto" : "merchant" } : { name: statementText }
}
