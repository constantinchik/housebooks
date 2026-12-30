import path from "node:path"
import { getStatement } from "@/lib/finance/entities"
import { withLedger } from "@/lib/finance/ledger"
import { PrivateFileError, fileResponse, privateRoot, readVerified, resolveInside } from "@/lib/finance/private-files"

export const dynamic = "force-dynamic"

const MAX_BYTES = 50 * 1024 * 1024

/**
 * The archived original of one statement, verified against its recorded SHA-256.
 * `?download=1` saves it; `?as=text` shows a CSV as plain text (sandboxed) for the preview.
 */
export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^\d{1,9}$/.test(id)) return new Response("Not found", { status: 404 })
  try {
    const statement = (await withLedger(async (db) => (await getStatement(db, Number(id)))))
    if (!statement) return new Response("Not found", { status: 404 })
    const root = privateRoot()
    const file = resolveInside(root, statement.archivePath)
    const bytes = readVerified(file, statement.sha256, MAX_BYTES)
    const url = new URL(request.url)
    const download = url.searchParams.get("download") === "1"
    const isPdf = path.extname(file).toLowerCase() === ".pdf"
    if (!download && !isPdf && url.searchParams.get("as") === "text") {
      return new Response(new Uint8Array(bytes), {
        headers: {
          "Content-Type": "text/plain; charset=utf-8",
          "Cache-Control": "private, no-store",
          "X-Content-Type-Options": "nosniff",
          "Content-Security-Policy": "sandbox; default-src 'none'; frame-ancestors 'self'",
        },
      })
    }
    // PDFs are not sandboxed: browsers refuse to render a sandboxed PDF in the viewer.
    return fileResponse(bytes, statement.filename, { download, sandbox: !isPdf })
  } catch (error) {
    if (error instanceof PrivateFileError) return new Response(error.message, { status: error.status, headers: { "Cache-Control": "private, no-store" } })
    throw error
  }
}
