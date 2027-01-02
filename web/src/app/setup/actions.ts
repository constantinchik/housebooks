"use server"

import { refresh } from "next/cache"
import { redirect } from "next/navigation"
import { financeApi } from "@/lib/finance/finance-api"
import { withLedger } from "@/lib/finance/ledger"
import { viewerPerson } from "@/lib/finance/scope"
import { currentViewer } from "@/lib/finance/session"

type Result = { ok?: boolean; error?: string }

const LEADS_TO = new Set(["/", "/statements/uploads", "/settings/accounts"])

/** The guide was finished or skipped, and doesn't come by itself again. Goes on to what the person chose. */
export async function finishGuide(_previous: Result, form: FormData): Promise<Result> {
  const viewer = await currentViewer()
  const self = await withLedger((db) => viewerPerson(db, viewer), undefined, viewer)
  if (!self) return { error: "Your sign-in isn't linked to a person yet." }
  const result = await financeApi("/wealth/settings", { person_id: self.id, settings: { setup_guide: "done" }, actor: viewer.name })
  if (!result.ok) return { error: result.error }
  const to = String(form.get("to") ?? "/")
  redirect(LEADS_TO.has(to) ? to : "/")
}

/** Everyone gets the guide once more; finance-api checks that an admin asks. */
export async function showGuideAgain(): Promise<Result> {
  const viewer = await currentViewer()
  const result = await financeApi("/household/guide-again", { actor: viewer.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}
