import { headers } from "next/headers"
import Link from "next/link"
import { notFound } from "next/navigation"
import { FileCog, MousePointerClick } from "lucide-react"
import { CopyBox } from "@/components/finance/copy-box"
import { HintRows } from "@/components/finance/hint-rows"
import { AuthentikForm } from "@/components/finance/settings/authentik-form"
import { ZoneForm } from "@/components/finance/settings/zone-form"
import { SectionTitle } from "@/app/settings/section"
import { connectionOf, originOf, type Connection } from "@/lib/finance/connection"
import { readAuthentikSignOut, readMe } from "@/lib/finance/household"
import { install, setting, SOURCE_URL, version } from "@/lib/finance/install"
import { withLedger } from "@/lib/finance/ledger"
import { signInMode } from "@/lib/finance/session"
import { householdZone } from "@/lib/finance/zone"

export const dynamic = "force-dynamic"

const CONNECTION: Record<Connection, string> = {
  https: "Encrypted (HTTPS)", computer: "On this computer only", vpn: "Encrypted by Tailscale", open: "Not encrypted: others on the network could read along",
}

type Row = { name: string; value: React.ReactNode; warn?: boolean; how?: React.ReactNode; line?: string; verb?: string }

/** Settings of the household, and how this install runs. What a container is started with can't be changed from inside it, so those rows say which line to write. */
export default async function ServerAdminPage() {
  if (!(await readMe()).admin) notFound()
  const { zone, signOut } = await withLedger(async (db) => ({ zone: householdZone(), signOut: await readAuthentikSignOut(db) }))
  const from = await headers()
  const connection = connectionOf(from)
  const address = process.env.FINANCE_WEB_ADDRESS?.trim() || "127.0.0.1"
  const port = process.env.FINANCE_WEB_PORT?.trim() || "4311"
  const own = /^(127\.|localhost$|\[?::1)/.test(address)
  const hosts = process.env.FINANCE_ALLOWED_HOSTS?.split(",").map((h) => h.trim()).filter(Boolean) ?? []
  const mode = signInMode()
  const password = mode === "password"
  const rows: Row[] = [
    { name: "Opened at", value: <>{originOf(from)}<span className={connection === "open" ? "block text-warning" : "block text-muted-foreground"}>{CONNECTION[connection]}. <Link href="/connection" className="whitespace-nowrap text-link hover:underline">Ways to connect</Link></span></> },
    { name: "Answers", value: own ? "This computer, and what runs on it (Tailscale, a reverse proxy)" : address === "0.0.0.0" ? "Every device on your network" : `At ${address}`, how: own ? "To answer your whole network, without encryption:" : "To answer only this computer:", line: setting("address", own ? "0.0.0.0" : "127.0.0.1") },
    { name: "Port", value: port, how: "To use another one:", line: setting("port", "4312") },
    { name: "Names", value: hosts.length ? hosts.join(", ") : "Any", how: hosts.length ? "To change the names it can be opened by, comma-separated:" : "To answer only to your own name:", line: setting("hosts", hosts.length ? hosts.join(",") : "books.example.com") },
    { name: "Sign-in", value: password ? "With a password, here" : "Through Authentik", how: password
      ? <>To use Authentik instead, follow <a href={`${SOURCE_URL}/blob/main/docs/deployment.md#use-authentik`} className="text-link hover:underline" target="_blank" rel="noreferrer">the guide</a>, then:</>
      : "To use passwords instead: first make a sign-in link for yourself with “finance login code”, then:", line: setting("auth", password ? "authentik" : "password") },
    { name: "Version", value: version ?? "Built from the repository", how: "To update (the ledger is backed up first), run on the server:", line: install.update, verb: "Update" },
  ]
  return (
    <>
      <SectionTitle title="Server"><HintRows rows={[
        { mark: <MousePointerClick />, term: mode === "authentik" ? "Time zone and Authentik" : "Time zone", text: mode === "authentik" ? "change here, at once" : "changes here, at once" },
        { mark: <FileCog />, term: "The rest", text: "is set in a file on the server, because it decides how the app starts" },
      ]} /></SectionTitle>
      <div className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-8">
        <ZoneForm zone={zone} zones={[...new Set(["UTC", ...Intl.supportedValuesOf("timeZone"), zone])].sort()} />
        {mode === "authentik" ? <AuthentikForm signOut={signOut} /> : null}
        <section aria-labelledby="runs">
          <h3 id="runs" className="text-sm font-semibold">How it runs</h3>
          <p className="mt-1 text-sm text-muted-foreground">To change one, write its line in <code className="rounded bg-muted px-1 py-0.5 text-xs">{install.settings}</code> {install.where}, then run <code className="rounded bg-muted px-1 py-0.5 text-xs">{install.apply}</code> there.</p>
          <ul className="mt-3 divide-y rounded-lg border">
            {rows.map((row) => row.line ? (
              <li key={row.name}><details className="group">
                <summary className="grid cursor-pointer grid-cols-[5.5rem_minmax(0,1fr)_auto] gap-3 px-3 py-3 text-sm"><span className="text-muted-foreground">{row.name}</span><span className="wrap-anywhere">{row.value}</span><span className="text-link group-open:hidden">{row.verb ?? "Change"}</span></summary>
                <div className="px-3 pb-3 sm:pl-[7rem]"><p className="mb-1.5 text-sm text-muted-foreground">{row.how}</p><CopyBox value={row.line} label={`the line for ${row.name.toLowerCase()}`} /></div>
              </details></li>
            ) : <li key={row.name} className="grid grid-cols-[5.5rem_minmax(0,1fr)] gap-3 px-3 py-3 text-sm"><span className="text-muted-foreground">{row.name}</span><span className="wrap-anywhere">{row.value}</span></li>)}
          </ul>
        </section>
      </div>
    </>
  )
}
