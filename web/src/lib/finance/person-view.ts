import "server-only"
import { cookies } from "next/headers"

/** Whose data the pages show: "" (you), a person id, or "household". Remembered per browser; the database
 *  ignores a person who hasn't granted access (finance_people() in finance/ledger/schema.py). */
export const PERSON_VIEW_COOKIE = "finance_view"
export const HOUSEHOLD = "household"

export function cleanView(value: string | undefined): string {
  return value && (value === HOUSEHOLD || /^P\d{4,}$/.test(value)) ? value : ""
}

export async function currentView(): Promise<string> {
  return cleanView((await cookies()).get(PERSON_VIEW_COOKIE)?.value)
}
