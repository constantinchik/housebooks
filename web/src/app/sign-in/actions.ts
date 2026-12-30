"use server"

import { refresh } from "next/cache"
import { cookies, headers } from "next/headers"
import { sessionCookie, sessionToken } from "@/lib/finance/auth"
import { isHttps, originOf } from "@/lib/finance/connection"
import { financeApi, signInApi, type ApiResult } from "@/lib/finance/finance-api"
import { currentViewer } from "@/lib/finance/session"

/** Password sign-in. finance-api checks passwords and codes, and counts wrong tries (finance/household/logins.py). */

export type ActionResult = { ok?: boolean; error?: string }
export type CodeResult = ActionResult & { link?: string; days?: number }

type Session = { token: string; max_age: number }

/** Exactly as typed: a password may start or end with a space. */
function raw(form: FormData, name: string): string {
  const value = form.get(name)
  return typeof value === "string" ? value : ""
}

async function keep(result: ApiResult<Session>): Promise<ActionResult> {
  if (!result.ok) return { error: result.error }
  const secure = isHttps(await headers())
  ;(await cookies()).set(sessionCookie(secure), result.data.token, { httpOnly: true, sameSite: "lax", secure, path: "/", maxAge: result.data.max_age })
  return { ok: true }
}

export async function signIn(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  return keep(await signInApi<Session>("/login/sign-in", { username: raw(form, "username"), password: raw(form, "password") }))
}

export async function acceptCode(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  return keep(await signInApi<Session>("/login/accept", {
    code: raw(form, "code"), name: raw(form, "name") || undefined, username: raw(form, "username") || undefined, password: raw(form, "password"),
    timezone: raw(form, "timezone") || undefined, // the first person's becomes the household's
  }))
}

async function mine(route: string, body: Record<string, unknown>): Promise<ActionResult> {
  await currentViewer()
  const result = await financeApi(route, { ...body, token: sessionToken(await headers()) })
  return result.ok ? { ok: true } : { error: result.error }
}

export async function changePassword(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  return mine("/login/password", { current: raw(form, "current"), new: raw(form, "new") })
}

export async function signOutOthers(): Promise<ActionResult> {
  return mine("/login/sign-out-others", {})
}

// --- the admin's part: finance-api checks that it is the admin ---

async function code(route: string, body: Record<string, unknown>): Promise<CodeResult> {
  await currentViewer()
  const result = await financeApi<{ code: string; days: number }>(route, body)
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true, link: `${originOf(await headers())}/join?code=${result.data.code}`, days: result.data.days }
}

export async function invitePerson(_previous: CodeResult, form: FormData): Promise<CodeResult> {
  return code("/login/invite", { name: raw(form, "name") })
}

export async function newPasswordLink(_previous: CodeResult, form: FormData): Promise<CodeResult> {
  return code("/login/code", { person_id: raw(form, "person_id") })
}

export async function cancelInvite(_previous: ActionResult, form: FormData): Promise<ActionResult> {
  await currentViewer()
  const result = await financeApi("/login/cancel", { link: raw(form, "link") })
  if (!result.ok) return { error: result.error }
  refresh()
  return { ok: true }
}
