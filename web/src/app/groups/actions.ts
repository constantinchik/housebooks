"use server"

import { refresh } from "next/cache"
import { isCategoryId } from "@/lib/finance/categories"
import { financeApi } from "@/lib/finance/finance-api"
import { currentUser } from "@/lib/finance/session"

/** Group and bulk-transaction actions. Each re-authorizes and records the signed-in user. */

export type ActionResult = { ok?: boolean; error?: string; message?: string; id?: string }

const GROUP_ID = /^G\d{4,}$/
const TX_ID = /^T\d{4,}$/
const KINDS = ["spending", "income", "internal_transfer", "card_settlement", "asset_acquisition", "asset_disposal", "not_real"]

function text(form: FormData, name: string): string {
  const value = form.get(name)
  return typeof value === "string" ? value.trim() : ""
}

function ids(form: FormData): string[] | undefined {
  const all = form.getAll("ids").filter((v): v is string => typeof v === "string")
  const unique = [...new Set(all)]
  return unique.length && unique.length <= 2000 && unique.every((i) => TX_ID.test(i)) ? unique : undefined
}

function groupFields(form: FormData) {
  return {
    name: text(form, "name"),
    description: text(form, "description") || null,
    emoji: text(form, "emoji") || null,
    start_date: text(form, "start_date") || null,
    end_date: text(form, "end_date") || null,
  }
}

/** The form's photo change: a new picture (already cropped and shrunk by the browser), or none any more. */
async function savePhoto(form: FormData, id: string, actor: string): Promise<string | undefined> {
  const photo = form.get("photo")
  if (photo instanceof File && photo.size) {
    const data = Buffer.from(await photo.arrayBuffer()).toString("base64")
    const saved = await financeApi("/groups/photo", { id, data_base64: data, actor })
    return saved.ok ? undefined : saved.error
  }
  if (text(form, "remove_photo") !== "1") return undefined
  const removed = await financeApi("/groups/photo-remove", { id, actor })
  return removed.ok ? undefined : removed.error
}

export async function createGroup(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const members = ids(form)
  if (form.has("ids") && !members) return { error: "Select valid transactions." }
  const result = await financeApi<{ id: string }>("/groups/create", { ...groupFields(form), transactions: members, actor: user.name })
  if (!result.ok) return { error: result.error }
  // The group exists now: an error would invite a second one. A photo that failed can be added from Edit.
  await savePhoto(form, result.data.id, user.name)
  refresh()
  return { ok: true, id: result.data.id }
}

export async function updateGroup(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const id = text(form, "id")
  if (!GROUP_ID.test(id)) return { error: "Unknown group." }
  const result = await financeApi("/groups/update", { id, ...groupFields(form), actor: user.name })
  if (!result.ok) return { error: result.error }
  const photoError = await savePhoto(form, id, user.name)
  refresh()
  if (photoError) return { error: photoError }
  return { ok: true, id }
}

export async function archiveGroup(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const id = text(form, "id")
  if (!GROUP_ID.test(id)) return { error: "Unknown group." }
  const archived = text(form, "archived") !== "0"
  const result = await financeApi("/groups/archive", { id, archived, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, id }
}

export async function editSelectedGroups(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const groups = [...new Set(form.getAll("group_ids"))]
  if (!groups.length || groups.length > 100 || !groups.every((id) => typeof id === "string" && GROUP_ID.test(id))) {
    return { error: "Select up to 100 groups." }
  }
  const operation = text(form, "operation")
  const id = text(form, "keep")
  const name = text(form, "name")
  if (operation === "merge" && (groups.length < 2 || !groups.includes(id))) {
    return { error: "Choose at least two groups and which one to keep." }
  }
  if (operation !== "merge" && operation !== "archive") return { error: "Choose a group action." }
  const result = await financeApi<{ id?: string; archived: string[] }>(
    operation === "merge" ? "/groups/merge" : "/groups/archive-many",
    { id, groups, name: name || undefined, actor: user.name },
  )
  if (!result.ok) return { error: result.error }
  refresh()
  return {
    ok: true, id: result.data.id,
    message: operation === "merge" ? `Merged ${groups.length} groups.` : `Archived ${result.data.archived.length} groups.`,
  }
}

/** Add the selected transactions to an existing group, or to a new one named in the form. */
export async function addToGroup(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const members = ids(form)
  if (!members) return { error: "Select at least one transaction." }
  const id = text(form, "group")
  if (id === "new") {
    const name = text(form, "name")
    if (!name) return { error: "Name the new group." }
    const created = await financeApi<{ id: string }>("/groups/create", { ...groupFields(form), transactions: members, actor: user.name })
    if (!created.ok) return { error: created.error }
    refresh()
    return { ok: true, id: created.data.id }
  }
  if (!GROUP_ID.test(id)) return { error: "Choose a group." }
  const result = await financeApi<{ added: string[] }>("/groups/add", { id, transactions: members, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  const n = result.data.added.length
  return { ok: true, id, message: n ? `Added ${n} transaction${n === 1 ? "" : "s"}.` : "Already in that group." }
}

export async function removeFromGroup(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const id = text(form, "group")
  const members = ids(form)
  if (!GROUP_ID.test(id) || !members) return { error: "Choose a group and transactions." }
  const result = await financeApi<{ removed: string[] }>("/groups/remove", { id, transactions: members, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, id }
}

/** Set category/type on the selected transactions (no rule: rules are per merchant). */
export async function bulkOverride(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const members = ids(form)
  const kind = text(form, "kind")
  const category = text(form, "category")
  const reason = text(form, "reason") || "Bulk override"
  if (!members) return { error: "Select at least one transaction." }
  if (kind && !KINDS.includes(kind)) return { error: "Choose a type." }
  if (!kind && !category) return { error: "Choose a category or a type." }
  if (category && !isCategoryId(category)) return { error: "Choose a category." }
  if (reason.length > 300) return { error: "Keep the reason under 300 characters." }
  // No type: keep each row's type and set the category on spending rows only.
  const change = kind ? { kind, category: kind === "spending" ? category || null : null } : { category }
  const result = await financeApi<{ count: number }>("/transactions/override", { scope: "selection", ids: members, ...change, reason, actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, message: `Updated ${result.data.count} of ${members.length}.` }
}
