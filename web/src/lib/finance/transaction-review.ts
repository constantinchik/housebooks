import type { TypeChoice } from "./categories"
import type { Db } from "./ledger"
import { merchantKey } from "./merchants"
import type { Rule } from "./rules"
import { householdZone } from "./zone"

/** Who decided a value, so the AI only suggests another. */
export type HeldBy = "you" | "rule" | "checked" | "import" | null
type Outcome = "changed" | "same" | "suggested"

/** What the AI answered about one transaction, and what became of it (finance/sorting/transaction_review.py). */
export type ReviewResult = {
  name: { value: string | null; before: string | null; outcome: Outcome | "none"; held: HeldBy; why: string }
  type: TypeChoice & { before: TypeChoice; outcome: Outcome; held: HeldBy; sure: boolean; why: string }
}
export type Review = { state: "queued" | "done" | "failed"; at: string; held: { name?: HeldBy; type?: HeldBy }; result?: ReviewResult; error?: string }

export type NameFacts = {
  /** The automatic name of the merchant, and when it was made. */
  auto?: { name: string; source: "rule" | "ai" | "checked"; at: string }
  review?: Review
  /** The AI may be asked: it is on for the account's owner, and this isn't a person's name, which never leaves the server. */
  canAsk: boolean
  /** The account is the viewer's own, so its rules are the ones in their Settings. */
  mine: boolean
  timeZone: string | null
}

export async function readNameFacts(db: Db, id: string): Promise<NameFacts> {
  const row = await db.prepare(
    `SELECT t.description, o.person_id, o.person_id = finance_viewer() AS mine, COALESCE((SELECT ai_parsing FROM people WHERE id = o.person_id), 0) AS ai_on,
       (SELECT value FROM person_settings WHERE person_id = finance_viewer() AND key = 'timezone') AS zone
     FROM transactions t LEFT JOIN LATERAL (SELECT person_id FROM account_owners WHERE account_id = t.account_id ORDER BY share_bp DESC, person_id LIMIT 1) o ON TRUE WHERE t.id = ?`,
  ).get(id)
  if (!row) return { canAsk: false, mine: false, timeZone: null }
  const auto = await db.prepare("SELECT name, source, updated_at FROM merchant_auto_names WHERE person_id = ? AND merchant_key = ? AND name IS NOT NULL").get(row.person_id as string | null, merchantKey(String(row.description)))
  const review = await db.prepare("SELECT * FROM transaction_reviews WHERE transaction_id = ?").get(id)
  return {
    auto: auto ? { name: String(auto.name), source: auto.source as "rule" | "ai" | "checked", at: String(auto.updated_at) } : undefined,
    review: review ? {
      state: review.state as Review["state"], at: String(review.finished_at ?? review.requested_at), held: JSON.parse(String(review.held_json)) as Review["held"],
      result: review.state === "done" && review.result_json ? (JSON.parse(String(review.result_json)) as ReviewResult) : undefined, error: review.error ? String(review.error) : undefined,
    } : undefined,
    canAsk: Number(row.ai_on) === 1 && auto?.source !== "rule" && String(row.description).trim() !== "",
    mine: row.mine === true,
    timeZone: row.zone ? String(row.zone) : householdZone(),
  }
}

/** What one click on "Create rule" would do. */
export type RulePlan = { mode: "append" | "replace" | "first" | "exists"; index: number | null; current: Record<string, string> | null; changes: number; count: number; sha256: string }

/** Every rule that matches a transaction, first match first (it decides, unless the person sorted the transaction). */
export type MatchingRules = { rules: { index: number; rule: Rule }[]; by_hand: boolean }

/** Opens one rule in Settings. */
export const ruleHref = (index: number) => `/settings/rules?edit=${index}`
