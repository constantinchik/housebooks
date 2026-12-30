import Link from "next/link"
import { Mail } from "lucide-react"
import type { Connection } from "@/lib/finance/household"
import { mailSchedule } from "@/lib/finance/mail-schedule"

/** One line for pages that show what Gmail found: when it was last read and when it will be again. */
export function MailStatus({ connection }: { connection: Connection }) {
  const { last, next } = mailSchedule(connection.lastRunAt, connection.running, connection.timeZone)
  const problem = connection.status === "expired" ? "reconnect needed" : connection.result?.error ? "the last read had a problem" : null
  return (
    <Link href="/settings/connections" className={`flex items-start gap-2 text-sm hover:underline ${problem ? "text-warning" : "text-muted-foreground"}`}>
      <Mail className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>{last ? `Gmail read ${last}` : "Gmail not read yet"}{problem ? ` · ${problem}` : ""}{connection.status === "connected" ? ` · next ${next}` : ""}</span>
    </Link>
  )
}
