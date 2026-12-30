import { accountImagePath } from "@/lib/finance/account-config"
import { withLedger } from "@/lib/finance/ledger"
import { PrivateFileError, fileResponse, readVerified } from "@/lib/finance/private-files"

export const dynamic = "force-dynamic"

/** Account logo or card art from the private config folder. SVGs are served sandboxed. */
export async function GET(_request: Request, { params }: { params: Promise<{ id: string; kind: string }> }) {
  const { id, kind } = await params
  if (kind !== "logo" && kind !== "logo-dark" && kind !== "card") return new Response("Not found", { status: 404 })
  // Only accounts the viewer may see (the database decides).
  const visible = await withLedger(async (db) => Boolean(await db.prepare("SELECT 1 FROM accounts WHERE id = ?").get(decodeURIComponent(id)))).catch(() => false)
  if (!visible) return new Response("Not found", { status: 404, headers: { "Cache-Control": "private, no-store" } })
  try {
    const file = await accountImagePath(decodeURIComponent(id), kind)
    return fileResponse(readVerified(file, undefined, 5 * 1024 * 1024), file.split("/").pop() ?? "image", { sandbox: true })
  } catch (error) {
    if (error instanceof PrivateFileError) return new Response(error.message, { status: error.status, headers: { "Cache-Control": "private, no-store" } })
    throw error
  }
}
