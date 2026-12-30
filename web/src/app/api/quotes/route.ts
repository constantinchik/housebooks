import { withLedger } from "@/lib/finance/ledger"
import { readQuotes } from "@/lib/finance/networth"

export const dynamic = "force-dynamic"

/** Latest public quotes (read-only). Behind the same Authentik gate as every page (src/proxy.ts). */
export async function GET() {
  const quotes = (await withLedger(async (db) => (await readQuotes(db))))
  return Response.json({ quotes, at: new Date().toISOString() }, { headers: { "Cache-Control": "private, no-store" } })
}
