import { execFileSync } from "node:child_process"
import { randomBytes } from "node:crypto"
import path from "node:path"
import { Client } from "pg"
import { clientDb, type Db } from "@/lib/finance/ledger"

/**
 * Test ledgers live on the throwaway test Postgres (scripts/test-postgres.sh). Python fixtures
 * build them with the real LedgerDB and print the database name; scratch() gives an empty one.
 */

export const REPO = path.resolve(__dirname, "..", "..")
export const PYTHON = path.join(REPO, ".venv", "bin", "python")
const BASE = process.env.FINANCE_TEST_DATABASE_URL ?? "postgresql://test:test@127.0.0.1:55432/postgres"

export function testUrl(database: string): string {
  const url = new URL(BASE)
  url.pathname = `/${database}`
  return url.toString()
}

/** Run a fixture script that builds a ledger at `ledgerPath`; returns that ledger's database URL. */
export function fixtureLedger(script: string, ledgerPath: string): string {
  const out = execFileSync(PYTHON, [path.join(__dirname, "fixtures", script), ledgerPath], {
    cwd: REPO, encoding: "utf8", env: { ...process.env, FINANCE_TEST_DATABASE_URL: BASE },
  })
  return testUrl(out.trim().split("\n").at(-1)!)
}

export type Opened = { db: Db; client: Client; close(): Promise<void> }

/** A plain connection (no read-only transaction) for direct reads in tests. */
export async function open(url: string): Promise<Opened> {
  const client = new Client({ connectionString: url })
  await client.connect()
  return { db: clientDb(client), client, close: () => client.end() }
}

/** An empty database (no ledger schema) for tests that build their own tables; dropped on close. */
export async function scratch(): Promise<Opened & { url: string; exec(sql: string, ...params: unknown[]): Promise<void> }> {
  const name = `t_scratch_${randomBytes(6).toString("hex")}`
  const admin = new Client({ connectionString: BASE })
  await admin.connect()
  await admin.query(`CREATE DATABASE ${name} TEMPLATE template0`)
  const url = testUrl(name)
  const opened = await open(url)
  return {
    ...opened,
    url,
    async exec(sql, ...params) {
      await opened.client.query(params.length ? sql.replace(/\?/g, (() => { let n = 0; return () => `$${++n}` })()) : sql, params)
    },
    async close() {
      await opened.close()
      await admin.query(`DROP DATABASE IF EXISTS ${name} WITH (FORCE)`)
      await admin.end()
    },
  }
}
