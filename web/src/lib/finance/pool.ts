import { readFileSync } from "node:fs"
import { Pool, types } from "pg"

/** Connections to the ledger as the read-only web role. Used by the pages (ledger.ts) and by the gate in proxy.ts. */

export class LedgerError extends Error {}

// BIGINT and whole NUMERIC (COUNT, SUM over cents) as numbers; ledger money stays far below 2^53.
types.setTypeParser(20, (value) => Number(value))
types.setTypeParser(1700, (value) => Number(value))

export function databaseUrl(): string {
  const url = process.env.FINANCE_DATABASE_URL?.trim()
  if (!url) throw new LedgerError("No ledger database configured. Set FINANCE_DATABASE_URL.")
  return url
}

function databasePassword(): string | undefined {
  const file = process.env.FINANCE_DATABASE_PASSWORD_FILE?.trim()
  return file ? readFileSync(/*turbopackIgnore: true*/ file, "utf8").trim() : undefined
}

const globalPools = globalThis as unknown as { financePools?: Map<string, Pool> }

export function pool(url: string): Pool {
  globalPools.financePools ??= new Map()
  let found = globalPools.financePools.get(url)
  if (!found) {
    // The password file goes into the URL: pg lets fields parsed from connectionString override
    // a separate `password` option, so passing both would drop it.
    const password = databasePassword()
    let connectionString = url
    if (password !== undefined) {
      const parsed = new URL(url)
      parsed.password = encodeURIComponent(password)
      connectionString = parsed.toString()
    }
    found = new Pool({ connectionString, max: 5, idleTimeoutMillis: 30_000 })
    found.on("error", () => {}) // an idle client dropped by the server; the next query reconnects
    globalPools.financePools.set(url, found)
  }
  return found
}

/** Close pooled connections (tests). */
export async function closeLedgerPools(): Promise<void> {
  const pools = [...(globalPools.financePools?.values() ?? [])]
  globalPools.financePools?.clear()
  await Promise.all(pools.map((p) => p.end()))
}
