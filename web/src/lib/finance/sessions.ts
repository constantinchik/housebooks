import type { SessionLookup } from "./auth"
import { databaseUrl, LedgerError, pool } from "./pool"

/** Password sign-ins, as far as the read-only web role may ask about them (schema 33). */

async function ask<T extends object>(sql: string, params: unknown[] = []): Promise<T[]> {
  try {
    return (await pool(databaseUrl()).query(sql, params)).rows as T[]
  } catch (error) {
    if (error instanceof LedgerError) throw error
    console.error("[finance-web] can't check the sign-in:", error instanceof Error ? error.message : error)
    throw new LedgerError("The ledger database is unreachable. Check finance-db.")
  }
}

export const sessionOwner: SessionLookup = async (tokenHash) =>
  (await ask<{ subject: string; username: string }>("SELECT subject, username FROM finance_session($1)", [tokenHash]))[0] ?? null

/** False on a new install, where the setup code comes first. */
export async function anyoneCanSignIn(): Promise<boolean> {
  return (await ask<{ yes: boolean }>("SELECT finance_has_login() AS yes"))[0].yes
}
