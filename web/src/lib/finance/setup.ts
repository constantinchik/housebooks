import "server-only"
import { currencyOfZone } from "./currencies"
import type { Db } from "./ledger"
import { householdZone } from "./zone"

/** The setup guide (/setup): what a person gets when they open the app for the first time, and what the admin sets in it. */

export const timeZones = (zone: string) => [...new Set(["UTC", ...Intl.supportedValuesOf("timeZone"), zone])].sort()

export async function readHouseholdValues(db: Db): Promise<{ currency: string; others: string[]; zone: string; canadian: boolean | null; /** Whether the currency was ever chosen. */ chosen: boolean }> {
  const rows = new Map((await db.prepare("SELECT key, value FROM household_settings").all()).map((r) => [String(r.key), String(r.value)]))
  const canadian = rows.get("canadian_accounts"), zone = householdZone()
  return {
    currency: rows.get("currency") ?? "CAD", others: (rows.get("currencies") ?? "").split(",").filter(Boolean), zone,
    canadian: canadian ? canadian === "on" : null, chosen: rows.has("currency"),
  }
}

/** For a household with nothing in it yet and no currency chosen, the one its time zone suggests. */
export async function suggestedCurrency(db: Db, zone: string): Promise<string | undefined> {
  const used = await db.prepare("SELECT EXISTS (SELECT 1 FROM accounts) AS used").get()
  return used?.used ? undefined : currencyOfZone(zone)
}

/** Whether the person signed in has still to see the guide. */
export async function guidePending(db: Db): Promise<boolean> {
  const row = await db.prepare(
    `SELECT finance_viewer() IS NOT NULL AND NOT EXISTS (SELECT 1 FROM person_settings WHERE person_id = finance_viewer() AND key = 'setup_guide') AS pending`,
  ).get()
  return Boolean(row?.pending)
}
