"use server"

import { refresh } from "next/cache"
import { headers } from "next/headers"
import { redirect } from "next/navigation"
import { originOf } from "@/lib/finance/connection"
import { financeApi } from "@/lib/finance/finance-api"
import { currentViewer } from "@/lib/finance/session"

/** People, sharing, services and Google. finance-api checks who may do what on every call. */

export type ActionResult = { ok?: boolean; error?: string }

function text(form: FormData, name: string): string {
  const value = form.get(name)
  return typeof value === "string" ? value.trim() : ""
}

async function call(route: string, body: Record<string, unknown>): Promise<ActionResult> {
  const viewer = await currentViewer()
  const result = await financeApi(route, { ...body, actor: viewer.name })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}

export async function askToJoin(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  return call("/people/join", { name: text(form, "name") })
}

export async function answerRequest(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  return call("/people/answer", { request: text(form, "request"), approve: text(form, "approve") === "1", name: text(form, "name") || undefined })
}

const SWITCHES = new Set(["ai_parsing", "gmail_import", "is_admin", "active"])

/** One switch, applied as soon as it's flipped. */
export async function setSwitch(personId: string, name: string, on: boolean): Promise<ActionResult> {
  if (!SWITCHES.has(name)) return { error: "Unknown switch." }
  return call("/people/update", { person_id: personId, fields: { [name]: on } })
}

export async function setPerson(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const fields: Record<string, unknown> = {}
  if (form.has("display_name")) fields.display_name = text(form, "display_name")
  for (const name of SWITCHES) if (form.has(name)) fields[name] = text(form, name) === "1"
  return call("/people/update", { person_id: text(form, "person_id"), fields })
}

export async function setSharing(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const level = text(form, "level")
  if (level && level !== "view" && level !== "edit") return { error: "Choose what they can do." }
  return call("/people/share", { viewer_id: text(form, "viewer_id"), level: level || null })
}

/** Asks the service whether the key works before saving it. */
export async function saveServices(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const keys = { google_client_id: text(form, "google_client_id"), google_client_secret: text(form, "google_client_secret"), screening_key: text(form, "screening_key") }
  const tried = await tryService(keys.screening_key ? "jev" : "google", keys)
  return tried.error ? tried : call("/services/save", keys)
}

type Service = "chatgpt" | "google" | "jev"

async function tryService(service: Service, keys: Record<string, string> = {}): Promise<ActionResult> {
  await currentViewer()
  const result = await financeApi("/services/test", { ...keys, service, redirect_uri: await googleReturnAddress() }, 150_000) // ChatGPT takes its time
  return result.ok ? { ok: true } : { error: result.error }
}

/** Whether a saved connection works right now. */
export async function testService(service: Service): Promise<ActionResult> {
  return tryService(service)
}

export async function saveHousehold(fields: { timezone?: string; prices?: boolean; ai_model?: string; ai_small_model?: string; authentik_sign_out?: boolean; currency?: string; currencies?: string[]; canadian_accounts?: boolean | null }): Promise<ActionResult> {
  return call("/household/settings", { fields })
}

export async function saveModels(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  return saveHousehold({ ai_model: text(form, "ai_model"), ai_small_model: text(form, "ai_small_model") })
}

/** The household's currencies, Canadian accounts and time zone. Canadian accounts follow the main currency unless someone chose otherwise. */
export async function saveMoney(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  const currency = text(form, "currency"), canadian = form.get("canadian") === "on"
  return saveHousehold({
    timezone: text(form, "timezone"), currency, currencies: form.getAll("currencies").map(String).filter((c) => c !== currency),
    canadian_accounts: canadian === (currency === "CAD") ? null : canadian,
  })
}

/** Forgets the household's Google client; people's own Gmail connections wait for it. */
export async function disconnectGoogleClient(): Promise<ActionResult> {
  return call("/services/google-disconnect", {})
}

/** Forgets Jev's key; Gmail waits for a new one. */
export async function disconnectJev(): Promise<ActionResult> {
  return call("/services/jev-disconnect", {})
}

export async function connectChatgpt(): Promise<ActionResult> {
  return call("/services/ai-connect", {})
}

export async function disconnectChatgpt(): Promise<ActionResult> {
  return call("/services/ai-disconnect", {})
}

/** The address Google sends people back to; it must match the one registered in Google Cloud. */
export async function googleReturnAddress(): Promise<string> {
  return `${originOf(await headers())}/settings/connections/google`
}

export async function connectGoogle(): Promise<ActionResult> {
  await currentViewer()
  const result = await financeApi<{ url: string }>("/google/start", { redirect_uri: await googleReturnAddress() })
  if (!result.ok) return { error: result.error }
  redirect(result.data.url)
}

export async function disconnectGoogle(): Promise<ActionResult> {
  return call("/google/disconnect", {})
}

export async function readMailNow(): Promise<ActionResult> {
  return call("/google/run", {})
}
