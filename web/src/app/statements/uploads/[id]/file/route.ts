import path from "node:path"
import { readUploadFile } from "@/lib/finance/household"
import { withLedger } from "@/lib/finance/ledger"
import { PrivateFileError, fileResponse, privateRoot, readVerified, resolveInside } from "@/lib/finance/private-files"

export const dynamic = "force-dynamic"

/** An uploaded file as it was sent, for whoever may see the upload; checked against its recorded SHA-256. */
export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^\d{1,9}$/.test(id)) return new Response("Not found", { status: 404 })
  try {
    const upload = await withLedger((db) => readUploadFile(db, Number(id)))
    if (!upload) return new Response("Not found", { status: 404 })
    const bytes = readVerified(resolveInside(privateRoot(), upload.path), upload.sha256, 9 * 1024 * 1024)
    if (path.extname(upload.path).toLowerCase() === ".pdf") return fileResponse(bytes, upload.filename)
    return new Response(new Uint8Array(bytes), { headers: {
      "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'; frame-ancestors 'self'",
    } })
  } catch (error) {
    if (error instanceof PrivateFileError) return new Response(error.message, { status: error.status, headers: { "Cache-Control": "private, no-store" } })
    throw error
  }
}
