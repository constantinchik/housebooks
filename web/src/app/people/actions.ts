"use server"

import { cookies, headers } from "next/headers"
import { redirect } from "next/navigation"
import { isHttps } from "@/lib/finance/connection"
import { cleanView, PERSON_VIEW_COOKIE } from "@/lib/finance/person-view"
import { currentViewer } from "@/lib/finance/session"

/** Switch whose data every page shows. Only a choice: the database checks the grant on each read. */
export async function switchPerson(form: FormData): Promise<void> {
  await currentViewer()
  const view = cleanView(String(form.get("view") ?? ""))
  const jar = await cookies()
  if (view) jar.set(PERSON_VIEW_COOKIE, view, { httpOnly: true, sameSite: "lax", secure: isHttps(await headers()), path: "/", maxAge: 60 * 60 * 24 * 30 })
  else jar.delete(PERSON_VIEW_COOKIE)
  // The open transaction or account may not be theirs, so land on the section's list.
  const section = String(form.get("from") ?? "").split("/")[1] ?? ""
  redirect(["net-worth", "statements", "accounts", "transactions", "inventory", "groups"].includes(section) ? `/${section}` : "/")
}
