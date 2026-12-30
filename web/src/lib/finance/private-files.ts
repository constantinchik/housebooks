import "server-only"
import { createHash } from "node:crypto"
import { lstatSync, readFileSync, realpathSync } from "node:fs"
import path from "node:path"

/**
 * Serving files from the private finance folder (statement originals, account images).
 * Same rules as the Python archive: the path must stay inside the root, no component may
 * be a symlink, the target must be a regular file, and statements must match their SHA-256.
 */

export class PrivateFileError extends Error {
  constructor(message: string, readonly status: 404 | 409 | 413 | 503) {
    super(message)
  }
}

/** The private folder mounted read-only into the web container (FINANCE_PRIVATE_DIR). */
export function privateRoot(env: Readonly<Record<string, string | undefined>> = process.env): string {
  const root = env.FINANCE_PRIVATE_DIR?.trim()
  if (!root || !path.isAbsolute(root)) throw new PrivateFileError("FINANCE_PRIVATE_DIR is not configured", 503)
  try {
    return realpathSync(/*turbopackIgnore: true*/ root)
  } catch {
    throw new PrivateFileError("Private folder is not available", 503)
  }
}

/** Resolve `candidate` (absolute, or relative to `root`) to a regular file strictly inside `root`. */
export function resolveInside(root: string, candidate: string): string {
  const target = path.resolve(/*turbopackIgnore: true*/ root, candidate)
  const relative = path.relative(root, target)
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) throw new PrivateFileError("Outside the private folder", 404)
  let current = root
  for (const part of relative.split(path.sep)) {
    current = path.join(/*turbopackIgnore: true*/ current, part)
    let stat
    try {
      stat = lstatSync(/*turbopackIgnore: true*/ current)
    } catch {
      throw new PrivateFileError("File not found", 404)
    }
    if (stat.isSymbolicLink()) throw new PrivateFileError("Symlinks are not served", 404)
  }
  if (!lstatSync(/*turbopackIgnore: true*/ target).isFile()) throw new PrivateFileError("Not a regular file", 404)
  return target
}

export function readVerified(file: string, sha256: string | undefined, maxBytes: number): Buffer {
  const size = lstatSync(/*turbopackIgnore: true*/ file).size
  if (size > maxBytes) throw new PrivateFileError("File is too large to serve", 413)
  const bytes = readFileSync(/*turbopackIgnore: true*/ file)
  if (sha256 && createHash("sha256").update(bytes).digest("hex") !== sha256.toLowerCase()) {
    throw new PrivateFileError("File no longer matches its recorded SHA-256", 409)
  }
  return bytes
}

export const CONTENT_TYPES: Record<string, string> = {
  ".pdf": "application/pdf",
  ".csv": "text/csv; charset=utf-8",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".svg": "image/svg+xml",
}

export function fileResponse(bytes: Buffer, filename: string, options: { download?: boolean; sandbox?: boolean } = {}): Response {
  const ext = path.extname(filename).toLowerCase()
  const safeName = filename.replace(/[^\w.\- ]+/g, "_")
  const headers = new Headers({
    "Content-Type": CONTENT_TYPES[ext] ?? "application/octet-stream",
    "Content-Length": String(bytes.length),
    "Content-Disposition": `${options.download ? "attachment" : "inline"}; filename="${safeName}"`,
    "Cache-Control": "private, no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Robots-Tag": "noindex, nofollow",
    "Content-Security-Policy": options.sandbox ? "sandbox; default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'" : "frame-ancestors 'self'",
  })
  return new Response(new Uint8Array(bytes), { status: 200, headers })
}
