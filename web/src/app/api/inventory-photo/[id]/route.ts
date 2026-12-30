import { withLedger } from "@/lib/finance/ledger"
import { fileResponse, privateRoot, PrivateFileError, readVerified, resolveInside } from "@/lib/finance/private-files"

export const dynamic = "force-dynamic"

export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^I\d{4,}$/.test(id)) return new Response(null, { status: 404 })
  try {
    const photo = (await withLedger(async (db) => (await db.prepare("SELECT sha256,extension FROM inventory_photos WHERE item_id=?").get(id)))) as
      { sha256: string; extension: string } | undefined
    if (!photo || !/^[a-f0-9]{64}$/.test(photo.sha256) || !/^(jpg|png|webp)$/.test(photo.extension)) {
      return new Response(null, { status: 404 })
    }
    const filename = `${photo.sha256}.${photo.extension}`
    const file = resolveInside(privateRoot(), `Sources/InventoryPhotos/${filename}`)
    return fileResponse(readVerified(file, photo.sha256, 3_000_000), filename)
  } catch (error) {
    if (error instanceof PrivateFileError) return new Response(null, { status: error.status })
    throw error
  }
}
