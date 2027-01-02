import "server-only"
import { readAccountConfig, type AccountPresentation } from "./account-config"
import { withLedger, type Db } from "./ledger"
import { readPrivateHoldings, readSettings, type PersonSettings, type PrivateHolding } from "./networth"
import { readRules, type RuleSet } from "./rules"
import { scopeFor, type Person } from "./scope"
import { currentViewer } from "./session"
import { householdZone } from "./zone"

/** Everything the Settings pages show for the signed-in person (their own data only). */

export type SettingsAccount = {
  id: string; name: string; institution: string; plan: string | null; holdingName: string | null
  statements: number; currency: string; /** Whether an amount is in it, which fixes its currency. */ used: boolean; look?: AccountPresentation
}

export type SettingsData = {
  person: Person
  settings: PersonSettings
  accounts: SettingsAccount[]
  holdings: PrivateHolding[]
  archivedHoldings: PrivateHolding[]
  rules: RuleSet | null
  emergencyTargetMinor: number | null
  /** The currency it was entered in. */
  emergencyTargetCurrency: string
  /** Today in the person's time zone (their setting, else the household's). */
  today: string
}

export function dayIn(timeZone: string | null): string {
  const zone = timeZone || householdZone()
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date())
  } catch {
    return new Date().toISOString().slice(0, 10)
  }
}

async function readAccounts(db: Db, personId: string): Promise<SettingsAccount[]> {
  const looks = await readAccountConfig(db)
  const rows = await db
    .prepare(
      `SELECT a.id, a.name, a.institution, a.currency, p.plan, p.holding_name,
              EXISTS (SELECT 1 FROM transactions WHERE account_id = a.id) OR EXISTS (SELECT 1 FROM statement_documents WHERE account_id = a.id) OR EXISTS (SELECT 1 FROM account_balances WHERE account_id = a.id)
                OR EXISTS (SELECT 1 FROM value_snapshots WHERE account_id = a.id) OR EXISTS (SELECT 1 FROM credit_limits WHERE account_id = a.id) OR EXISTS (SELECT 1 FROM account_flows WHERE account_id = a.id) AS used,
              (SELECT COUNT(*) FROM statement_documents d WHERE d.account_id = a.id) AS statements
       FROM accounts a JOIN account_owners o ON o.account_id = a.id AND o.person_id = ?
       LEFT JOIN account_plans p ON p.account_id = a.id ORDER BY a.institution, a.name`,
    )
    .all(personId)
  return rows.map((r) => ({
    id: String(r.id), name: String(r.name), institution: String(r.institution), plan: r.plan ? String(r.plan) : null,
    holdingName: r.holding_name ? String(r.holding_name) : null, statements: Number(r.statements), currency: String(r.currency), used: Boolean(r.used), look: looks[String(r.id)],
  }))
}

/** Null when the sign-in isn't linked to a person yet. */
export async function readSettingsData(): Promise<SettingsData | null> {
  const viewer = await currentViewer()
  // Always your own settings, whoever's data the other pages show.
  return withLedger(async (db) => {
    const scope = await scopeFor(db, viewer, "me")
    const person = scope.viewer
    if (!person) return null
    const accounts = await readAccounts(db, person.id)
    const target = await db.prepare("SELECT value_json FROM manual_values WHERE person_id = ? AND key = 'emergency_target'").get(person.id)
    const settings = await readSettings(db, scope)
    return {
      person,
      today: dayIn(settings.timezone),
      settings,
      accounts,
      holdings: await readPrivateHoldings(db, scope),
      archivedHoldings: await readPrivateHoldings(db, scope, true),
      rules: await readRules(db),
      emergencyTargetMinor: target ? Number(JSON.parse(String(target.value_json)).amount_minor) : null,
      emergencyTargetCurrency: String((target ? JSON.parse(String(target.value_json)).currency : null) ?? "CAD"),
    }
  }, undefined, viewer)
}
