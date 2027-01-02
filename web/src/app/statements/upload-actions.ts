"use server"

import { refresh } from "next/cache"
import { financeApi } from "@/lib/finance/finance-api"
import { currentViewer } from "@/lib/finance/session"
import { withLedger } from "@/lib/finance/ledger"
import { currentView, HOUSEHOLD } from "@/lib/finance/person-view"
import { readUploadRows, type CsvColumns, type NewAccount, type UploadPreviewRow } from "@/lib/finance/household"

export type UploadResult = { ok?: boolean; error?: string; id?: number }

async function call(route: string, body: Record<string, unknown>): Promise<UploadResult> {
  const viewer = await currentViewer()
  const result = await financeApi<{ id: number }>(route, { ...body, actor: viewer.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, id: result.data.id }
}

/** One statement file. Its account is found from the file unless one is named; nothing is imported until the person confirms. */
export async function uploadStatement(form: FormData): Promise<UploadResult> {
  await currentViewer()
  const file = form.get("file"), account = form.get("account_id")
  if (!(file instanceof File) || !file.size) return { error: "Choose a file." }
  if (file.size > 8 * 1024 * 1024) return { error: "Files are up to 8 MB." }
  const view = await currentView()
  return call("/uploads/add", { ...(typeof account === "string" && account ? { account_id: account } : view && view !== HOUSEHOLD ? { person_id: view } : {}), filename: file.name, data_base64: Buffer.from(await file.arrayBuffer()).toString("base64") })
}

/** Whose statement it is: an account that is here, or a new one added now. */
export async function setUploadAccount(id: number, account: string | NewAccount): Promise<UploadResult> {
  return call("/uploads/account", typeof account === "string" ? { id, account_id: account } : { id, new: account })
}

/** The rows read from an upload, asked for when someone opens them. */
export async function uploadRows(id: number): Promise<{ rows: UploadPreviewRow[]; more: number }> {
  return withLedger((db) => readUploadRows(db, id))
}

/** Imports several checked statements, oldest first; one that can't be imported doesn't stop the others. */
export async function importUploads(_previous: UploadResult, form: FormData): Promise<UploadResult> {
  const viewer = await currentViewer()
  const failed: string[] = []
  for (const id of String(form.get("ids")).split(",").map(Number)) {
    const result = await financeApi("/uploads/import", { id, skip_lookalikes: true, actor: viewer.name })
    if (!result.ok) failed.push(result.error)
  }
  refresh()
  return failed.length ? { error: `${failed.length} could not be imported: ${[...new Set(failed)].join("; ")}` } : { ok: true }
}

export async function setUploadColumns(id: number, columns: CsvColumns): Promise<UploadResult> {
  return call("/uploads/columns", { id, columns })
}

export async function importUpload(id: number, skipLookalikes: boolean): Promise<UploadResult> {
  return call("/uploads/import", { id, skip_lookalikes: skipLookalikes })
}

export async function readUploadAgain(id: number): Promise<UploadResult> {
  return call("/uploads/read", { id })
}

/** Answers what the AI asked about a statement it got stuck on; it is read again with the answer. */
export async function tellUpload(id: number, text: string): Promise<UploadResult> {
  return call("/uploads/tell", { id, text })
}

/** Says what is wrong with an imported statement, or answers the question about it; the AI corrects it in the background. */
export async function correctUpload(id: number, text: string): Promise<UploadResult> {
  return call("/uploads/correct", { id, text })
}

/** Applies or discards the rows a correction wants to add and remove. */
export async function decideCorrection(id: number, apply: boolean): Promise<UploadResult> {
  return call("/uploads/correct-rows", { id, apply })
}

export async function undoCorrection(_previous: UploadResult, form: FormData): Promise<UploadResult> {
  return call("/uploads/correct-undo", { id: Number(form.get("id")) })
}

/** What a merchant was (a category or a type), or null to skip it. Remembering makes it a rule. */
export async function answerQuestion(id: number, value: string | null, remember: boolean): Promise<UploadResult> {
  return call("/uploads/answer", value === null ? { id, skip: true } : { id, value, remember })
}

/** Stop waiting for the AI and go on with what is known. */
export async function skipAi(id: number): Promise<UploadResult> {
  return call("/uploads/skip-ai", { id })
}

/** Removes an upload from the list, or (restore=1) brings it back. */
export async function dismissUpload(_previous: UploadResult, form: FormData): Promise<UploadResult> {
  return call("/uploads/dismiss", { id: Number(form.get("id")), restore: form.get("restore") === "1" })
}
