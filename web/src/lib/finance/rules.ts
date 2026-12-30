import "server-only"
import { createHash } from "node:crypto"
import type { Db } from "./ledger"

/** A person's categorization rules (schema 16): first match wins; written by finance-api only. */
export type Rule = { merchant?: string; pattern?: string; account?: string; kind?: string; category?: string; reason: string }
export type RuleSet = { personId: string; rules: Rule[]; sha256: string; updatedAt: string | null }

/** The viewer's own rules (the database shows only rule sets the viewer may see). */
export async function readRules(db: Db): Promise<RuleSet | null> {
  const row = await db.prepare("SELECT person_id, document_json, updated_at FROM rule_sets WHERE person_id = finance_viewer()").get()
  const viewer = (await db.prepare("SELECT finance_viewer() AS id").get())?.id
  if (!viewer) return null
  if (!row) return { personId: String(viewer), rules: [], sha256: createHash("sha256").update("").digest("hex"), updatedAt: null }
  const text = String(row.document_json)
  const document = JSON.parse(text) as { rules?: Rule[] }
  return { personId: String(row.person_id), rules: document.rules ?? [], sha256: createHash("sha256").update(text).digest("hex"), updatedAt: String(row.updated_at) }
}
