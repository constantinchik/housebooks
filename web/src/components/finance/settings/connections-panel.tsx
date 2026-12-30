"use client"

import { useEffect } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { RefreshCw } from "lucide-react"
import { connectGoogle, disconnectGoogle, readMailNow } from "@/app/settings/household-actions"
import { GmailLogo } from "@/components/finance/service-logos"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import type { Connection } from "@/lib/finance/household"
import { MAIL_RUN_HOUR, mailSchedule } from "@/lib/finance/mail-schedule"
import { DisconnectButton } from "./disconnect-button"
import { Status, useSaved } from "./form-bits"

const OUTCOMES: Record<string, { text: string; bad?: boolean }> = {
  connected: { text: "Gmail is connected. The first read covers the last 30 days and can take a few minutes." },
  declined: { text: "Nothing was connected, because access wasn’t allowed on Google’s page.", bad: true },
  scope: { text: "Tick the Gmail box on Google’s page so purchases can be read, then connect again.", bad: true },
  api: { text: "The Gmail API is still off in the household’s Google project. Your admin can switch it on in Google Cloud (Admin → Connections, step 2); then connect again.", bad: true },
  failed: { text: "Google couldn’t be connected. Try again.", bad: true },
}

function summary(result: Connection["result"]): string {
  if (!result) return ""
  const n = (key: string) => Number(result[key] ?? 0)
  const found = [n("items") && `${n("items")} item${n("items") === 1 ? "" : "s"} added`, n("trips") && `${n("trips")} trip${n("trips") === 1 ? "" : "s"}`, n("review") && `${n("review")} to review`].filter(Boolean).join(", ")
  return `${n("checked")} email${n("checked") === 1 ? "" : "s"} checked, ${n("read")} opened${found ? ` · ${found}` : ""}`
}

export function ConnectionsPanel({ connection, allowed, ready, admin, outcome }: { connection: Connection | null; allowed: boolean; ready: boolean; admin: boolean; outcome?: string }) {
  const router = useRouter()
  const [connect, connectAction, connecting] = useSaved(connectGoogle)
  const [run, runAction, running] = useSaved(readMailNow)
  const busy = Boolean(connection?.running && allowed && ready && connection.status === "connected")
  useEffect(() => {
    if (!busy) return
    const timer = setInterval(() => router.refresh(), 10_000)
    return () => clearInterval(timer)
  }, [busy, router])
  const note = outcome ? OUTCOMES[outcome] : undefined
  const error = connection?.result?.error
  const schedule = connection ? mailSchedule(connection.lastRunAt, connection.running, connection.timeZone) : null
  return (
    <div className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-4">
      {note && !(outcome === "connected" && !connection) ? <p role="status" className={`rounded-lg border px-3 py-2 text-sm ${note.bad ? "border-destructive/50" : "border-success/50"}`}>{note.text}</p> : null}
      <section className="rounded-lg border p-4">
        <div className="flex items-start gap-2">
        <div className="flex min-w-0 flex-1 flex-wrap items-start justify-between gap-3">
          <div className="flex min-w-0 items-start gap-3">
            <span className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted"><GmailLogo className="size-5" /></span>
            <div className="min-w-0"><h3 className="flex flex-wrap items-center gap-2 font-semibold">Gmail
              {connection ? <Badge variant={connection.status === "connected" && allowed && ready ? "success" : "warning"}>{!allowed ? "Off" : !ready ? "Paused" : connection.status === "connected" ? "Connected" : "Reconnect needed"}</Badge> : null}</h3>
              <p className="wrap-anywhere text-sm text-muted-foreground">{connection ? connection.email : "Adds purchases and trips from your email."}</p></div>
          </div>
          <div className="flex flex-wrap gap-2">
            {allowed && ready && (!connection || connection.status === "expired") ? <form action={connectAction}><Button type="submit" disabled={connecting}>{connecting ? "Opening Google…" : connection ? "Reconnect" : "Connect Google"}</Button></form> : null}
            {allowed && ready && connection?.status === "connected" ? <form action={runAction}><Button type="submit" variant="outline" disabled={running || busy}><RefreshCw className={busy ? "animate-spin" : ""} aria-hidden />{busy ? "Reading…" : "Read now"}</Button></form> : null}
          </div>
        </div>
        {connection ? <DisconnectButton service="Gmail" className="-mr-1.5" action={disconnectGoogle}>The app forgets its access and Google is told to end it. Purchases and trips already added stay.</DisconnectButton> : null}
        </div>
        <Status state={connect} /><Status state={run} saved="" />
        {!allowed ? <p className="mt-3 text-sm text-muted-foreground">Your admin has turned Gmail import off for you, so nothing is read.</p> : null}
        {allowed && ready && !connection ? <p className="mt-3 text-sm text-muted-foreground">Google will say it hasn&rsquo;t verified this app: it is your household&rsquo;s own. Choose <b>Advanced</b>, then <b>Go to</b> the app, and tick the Gmail box.</p> : null}
        {allowed && !ready ? <p className="mt-3 text-sm text-muted-foreground">{connection ? "Nothing is read until Google and Jev are both set up for the household." : "Google and Jev aren’t both set up for the household yet."} {admin ? <Link href="/admin/connections" className="text-link hover:underline">Set up in Admin</Link> : "Ask your admin."}</p> : null}
        {connection && allowed ? (
          <div className="mt-4 border-t pt-3 text-sm">
            {error ? <p className="text-warning">{String(error)}</p> : null}
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1">
              <dt className="text-muted-foreground">How often</dt><dd>Every day at {MAIL_RUN_HOUR}:00 a.m.</dd>
              <dt className="text-muted-foreground">Last read</dt><dd>{schedule?.last ? <span className="inline-block first-letter:uppercase">{schedule.last}</span> : "Not yet"}{schedule?.last && !(error && !connection.result?.checked) ? <span className="block text-muted-foreground">{summary(connection.result)}</span> : null}</dd>
              {ready && connection.status === "connected" ? <><dt className="text-muted-foreground">Next read</dt><dd className="first-letter:uppercase">{schedule?.next}</dd></> : null}
            </dl>
          </div>
        ) : null}
      </section>
      <section className="text-sm text-muted-foreground"><h3 className="font-medium text-foreground">What gets read</h3>
        <ul className="mt-1 list-disc space-y-1 pl-5">
          <li>The sender and subject of new emails are checked by an outside service (TypeSafe) to find purchases and trips.</li>
          <li>Only those emails are opened, on this server. The app can&rsquo;t send, change or delete email.</li>
          <li>What it finds goes to your own Inventory, Groups and transactions.</li>
        </ul></section>
    </div>
  )
}
