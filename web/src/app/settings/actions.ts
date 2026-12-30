"use server"

import { loadCategories } from "@/lib/finance/category-list"
import { refresh } from "next/cache"
import { financeApi } from "@/lib/finance/finance-api"
import { withLedger } from "@/lib/finance/ledger"
import type { Rule } from "@/lib/finance/rules"
import { assertCanEdit } from "@/lib/finance/scope"
import { currentViewer } from "@/lib/finance/session"

/** Settings writes. Each re-authorizes the viewer for the person, then calls finance-api (which checks again). */

export type ActionResult = { ok?: boolean; error?: string }

const PERSON = /^P\d{4,}$/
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
  const result = Number(whole) * 100 + Number(fraction.padEnd(2, "0"))
  return Number.isSafeInteger(result) ? result : undefined
}

async function person(form: FormData): Promise<{ id: string; actor: string } | { error: string }> {
  const viewer = await currentViewer()
  const id = text(form, "person_id")
  if (!PERSON.test(id)) return { error: "Unknown person." }
  try {
    await withLedger((db) => assertCanEdit(db, viewer, id))
  } catch {
    return { error: "You can't change this person's settings." }
  }
  return { id, actor: viewer.name }
}

async function calls(steps: [string, Record<string, unknown>][]): Promise<ActionResult> {
  for (const [route, body] of steps) {
    const result = await financeApi(route, body)
    if (!result.ok) return { error: result.error }
  }
  refresh()
  return { ok: true }
}

/** Your account: name, time zone, employer and equity plan names (labels used on Net Worth). */
export async function saveProfile(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await person(form)
  if ("error" in auth) return auth
  const name = text(form, "display_name")
  if (!name || name.length > 60) return { error: "Your name is 1 to 60 characters." }
  return calls([
    ["/wealth/person", { person_id: auth.id, display_name: name, actor: auth.actor }],
    ["/wealth/settings", { person_id: auth.id, actor: auth.actor, settings: {
      timezone: text(form, "timezone"), employer_name: text(form, "employer_name"), equity_plan_name: text(form, "equity_plan_name"),
    } }],
  ])
}

/** Net Worth: emergency cash target and private holdings target. Cash on hand is an account (Settings → Accounts). */
export async function saveNetWorthConfig(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await person(form)
  if ("error" in auth) return auth
  const asOf = text(form, "as_of")
  if (!DATE.test(asOf)) return { error: "Choose the date these values are from." }
  const steps: [string, Record<string, unknown>][] = []
  const target = text(form, "emergency_target")
  if (target) {
    const value = cents(target)
    if (value === undefined) return { error: "Check the emergency cash target (dollars, like 10000)." }
    steps.push(["/wealth/manual", { person_id: auth.id, key: "emergency_target", value: { amount_minor: value }, as_of: asOf, actor: auth.actor }])
  }
  const share = text(form, "equity_target")
  const shareNumber = Number(share)
  if (share && (!Number.isFinite(shareNumber) || shareNumber < 0 || shareNumber > 100)) return { error: "The private holdings target is a percentage from 0 to 100." }
  steps.push(["/wealth/settings", { person_id: auth.id, actor: auth.actor, settings: { equity_target_bp: share ? Math.round(shareNumber * 100) : "" } }])
  return calls(steps)
}

/** Remove one categorization rule; refused if the rules changed since they were shown. */
export async function removeRule(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const auth = await person(form)
  if ("error" in auth) return auth
  const index = Number(form.get("index"))
  const sha256 = text(form, "sha256")
  if (!Number.isInteger(index) || index < 0 || !/^[0-9a-f]{64}$/.test(sha256)) return { error: "Unknown rule." }
  return calls([["/rules/remove", { person_id: auth.id, index, sha256, actor: auth.actor }]])
}

/** The viewer, if they may change this person's rules (finance-api checks again). */
async function ruleActor(personId: string): Promise<{ actor: string } | { error: string }> {
  const form = new FormData()
  form.set("person_id", personId)
  const auth = await person(form)
  return "error" in auth ? auth : { actor: auth.actor }
}

export async function saveRule(personId: string, index: number | null, rule: Rule, sha256: string): Promise<ActionResult> {
  const auth = await ruleActor(personId)
  return "error" in auth ? auth : calls([["/rules/save", { person_id: personId, index, rule, sha256, actor: auth.actor }]])
}

export async function moveRule(personId: string, index: number, to: number, sha256: string): Promise<ActionResult> {
  const auth = await ruleActor(personId)
  return "error" in auth ? auth : calls([["/rules/move", { person_id: personId, index, to, sha256, actor: auth.actor }]])
}

export type RuleTest = { count: number; taken: number; examples: { date: string; description: string; amount_minor: number; currency: string }[] }

export async function testRule(personId: string, rule: Rule, index: number | null): Promise<RuleTest & { error?: string }> {
  const none = { count: 0, taken: 0, examples: [] }
  const auth = await ruleActor(personId)
  if ("error" in auth) return { ...none, error: auth.error }
  // Checking what it matches doesn't need the category yet, so any one will do.
  const checked = (rule.kind ?? "spending") === "spending" ? { ...rule, category: rule.category || (await loadCategories()).list[0]?.id } : rule
  const result = await financeApi<RuleTest>("/rules/test", { person_id: personId, rule: checked, index })
  return result.ok ? result.data : { ...none, error: result.error }
}

export async function applyRules(personId: string, apply: boolean): Promise<{ changes?: number; uncategorized?: number; examples?: { description: string; to: string }[]; error?: string }> {
  const auth = await ruleActor(personId)
  if ("error" in auth) return auth
  const result = await financeApi<{ changes: number; uncategorized: number; examples: { description: string; to: string }[] }>("/rules/apply", { person_id: personId, apply, actor: auth.actor })
  if (!result.ok) return { error: result.error }
  if (apply) refresh()
  return result.data
}
