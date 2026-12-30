import "server-only"
import { cache } from "react"

/** How the weekly ledger backup is doing, from finance-api's /health (it never waits for a running write). */
export type BackupStatus = { last_at: string | null; overdue: boolean; kept: number; error: string | null }

/** "off": no backup folder is set. null: finance-api didn't answer. */
export const readBackupStatus = cache(async (): Promise<BackupStatus | "off" | null> => {
  const base = process.env.FINANCE_API_URL?.trim()
  if (!base) return null
  try {
    const response = await fetch(new URL("/health", base), { cache: "no-store", signal: AbortSignal.timeout(2000) })
    if (!response.ok) return null
    return ((await response.json()) as { backup?: BackupStatus }).backup ?? "off"
  } catch {
    return null
  }
})

/** Only what needs the admin: one failed try is retried within the hour, so it warns once a backup is really missing. */
export function backupWarning(status: BackupStatus | "off" | null): string | null {
  if (status === null) return null
  if (status === "off") return "Backups are off"
  return status.overdue ? "Backup overdue" : null
}
