import { Badge } from "@/components/ui/badge"
import type { BackupStatus } from "@/lib/finance/backups"
import { dayAndTime } from "@/lib/finance/mail-schedule"

/** The weekly ledger backup: whether it works, and what to do when it doesn't. */
export function BackupCard({ status, timeZone, now }: { status: BackupStatus | "off" | null; timeZone?: string; now?: Date }) {
  const on = status !== null && status !== "off" ? status : null
  const [label, tone] = status === null ? ["Unknown", "outline"] as const : status === "off" ? ["Off", "warning"] as const
    : status.overdue ? ["Overdue", "warning"] as const : ["Up to date", "success"] as const
  const problem = status === null ? "The server didn’t answer, so this can’t be checked right now."
    : status === "off" ? "No backup folder is set on the server."
    : status.error ? `${status.error}. It tries again every hour.` : status.overdue ? "The weekly backup hasn’t run. It tries again every hour." : null
  return (
    <section className="max-w-2xl rounded-lg border p-4">
      <h3 className="flex flex-wrap items-center gap-2 font-semibold">Weekly backup<Badge variant={tone}>{label}</Badge></h3>
      {problem ? <p className="mt-3 text-sm text-warning">{problem}</p> : null}
      {on ? (
        <dl className="mt-3 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
          <dt className="text-muted-foreground">Last backup</dt>
          <dd><span className="inline-block first-letter:uppercase">{on.last_at ? dayAndTime(on.last_at, timeZone, now) : "None yet"}</span></dd>
          <dt className="text-muted-foreground">Kept</dt><dd>{on.kept}</dd>
        </dl>
      ) : null}
    </section>
  )
}
