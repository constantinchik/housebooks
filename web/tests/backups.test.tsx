import { renderToStaticMarkup } from "react-dom/server"
import { describe, expect, it } from "vitest"
import { BackupCard } from "@/components/finance/settings/backup-card"
import { backupWarning, type BackupStatus } from "@/lib/finance/backups"

const good: BackupStatus = { last_at: "2030-01-15T14:05:00Z", overdue: false, kept: 12, error: null }
const show = (status: BackupStatus | "off" | null) =>
  renderToStaticMarkup(<BackupCard status={status} timeZone="America/Toronto" now={new Date("2030-01-15T20:00:00Z")} />).replace(/<[^>]+>/g, " ").replace(/\s+/g, " ")

describe("backups", () => {
  it("warns only when a backup is missing, not after one failed try or while the server is silent", () => {
    expect(backupWarning(good)).toBeNull()
    expect(backupWarning({ ...good, error: "The disk is full" })).toBeNull()
    expect(backupWarning(null)).toBeNull()
    expect(backupWarning({ ...good, overdue: true })).toBe("Backup overdue")
    expect(backupWarning("off")).toBe("Backups are off")
  })
  it("shows the last backup and why the newest try failed", () => {
    expect(show(good)).toContain("Up to date")
    expect(show(good)).toContain("today at 9:05 a.m.")
    expect(show({ ...good, overdue: true, error: "The disk is full" })).toMatch(/Overdue.*The disk is full\. It tries again every hour\./)
    expect(show({ ...good, last_at: null, kept: 0, overdue: true })).toContain("None yet")
  })
})
