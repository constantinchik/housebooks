"use server"

import { refresh } from "next/cache"
import { BRAND_DEFAULTS } from "@/lib/finance/brand-defaults"
import { readBrandSettings } from "@/lib/finance/brand-settings"
import { brandWords, defaultMatch } from "@/lib/finance/brands"
import { financeApi } from "@/lib/finance/finance-api"
import { withLedger } from "@/lib/finance/ledger"
import { currentUser } from "@/lib/finance/session"

/** Brand logos for the household. finance-api checks on every call that an admin asks. */

export type ActionResult = { ok?: boolean; error?: string }

const text = (form: FormData, name: string) => {
  const value = form.get(name)
  return typeof value === "string" ? value.trim() : ""
}

/** An address for a new brand that no other has: saving under a taken one would change that brand. */
async function newId(name: string): Promise<string> {
  const taken = new Set([...Object.keys(BRAND_DEFAULTS), ...(await withLedger(readBrandSettings)).map((s) => s.id)])
  const base = brandWords(name).replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 50) || "brand"
  let id = base
  for (let n = 2; taken.has(id); n++) id = `${base}-${n}`
  return id
}

export async function saveBrand(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const name = text(form, "name")
  const match = [...new Set(text(form, "match").split(/[\n,]/).map((line) => line.trim()).filter(Boolean))]
  if (!name) return { error: "Name the brand." }
  if (!match.length) return { error: "Give at least one name it goes by." }
  const id = text(form, "id") || await newId(name)
  const color = text(form, "color").toLowerCase()
  // A value equal to the default isn't stored, so a better default still arrives with a release.
  const shipped = BRAND_DEFAULTS[id]
  const logo = form.get("logo")
  const result = await financeApi("/brands/save", {
    id, actor: user.name,
    name: shipped?.[0] === name ? null : name,
    match: shipped && defaultMatch(id).join("\n") === match.join("\n") ? null : match,
    color: shipped?.[1] === color ? null : color || null,
    hidden: text(form, "shown") !== "1",
    ...(logo instanceof File && logo.size ? { data_base64: Buffer.from(await logo.arrayBuffer()).toString("base64") } : text(form, "remove_logo") === "1" ? { logo: null } : {}),
  })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

export async function resetBrand(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const user = await currentUser()
  const result = await financeApi("/brands/reset", { id: text(form, "id"), actor: user.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}
