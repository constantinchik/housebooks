import { withLedger } from "@/lib/finance/ledger"
import { fileResponse, privateRoot, PrivateFileError, readVerified, resolveInside } from "@/lib/finance/private-files"

export const dynamic = "force-dynamic"

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^G\d{4,}$/.test(id)) return new Response(null, { status: 404 })
  try {
    // Only groups the viewer may see (the database decides).
    const photo = (await withLedger((db) => db.prepare("SELECT photo FROM groups WHERE id=?").get(id)))?.photo
    if (typeof photo !== "string" || !/^[0-9a-f]{64}\.(jpg|png|webp)$/.test(photo)) return new Response(null, { status: 404 })
    const file = resolveInside(privateRoot(), `Sources/GroupPhotos/${photo}`)
    return fileResponse(readVerified(file, photo.slice(0, 64), 3_000_000), photo)
  } catch (error) {
    if (error instanceof PrivateFileError) return new Response(null, { status: error.status })
    throw error
  }
}
