import { withLedger } from "@/lib/finance/ledger"
import { fileResponse, privateRoot, PrivateFileError, readVerified, resolveInside } from "@/lib/finance/private-files"

export const dynamic = "force-dynamic"

/** A logo the admin uploaded (Admin → Brands); the built-in ones are plain files under /brands. */
export async function GET(_request: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^[a-z0-9][a-z0-9-]{0,59}$/.test(id)) return new Response(null, { status: 404 })
  try {
    const logo = (await withLedger((db) => db.prepare("SELECT logo FROM brand_settings WHERE id=?").get(id)))?.logo
    if (typeof logo !== "string" || !/^[0-9a-f]{64}\.(jpg|png|webp)$/.test(logo)) return new Response(null, { status: 404 })
    const file = resolveInside(privateRoot(), `Sources/BrandLogos/${logo}`)
    const response = fileResponse(readVerified(file, logo.slice(0, 64), 3_000_000), logo)
    response.headers.set("Cache-Control", "private, max-age=604800") // its address changes with the picture
    return response
  } catch (error) {
    if (error instanceof PrivateFileError) return new Response(null, { status: error.status })
    throw error
  }
}
