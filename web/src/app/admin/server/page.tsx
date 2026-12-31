import { headers } from "next/headers"
import Link from "next/link"
import { notFound } from "next/navigation"
import { AuthentikForm } from "@/components/finance/settings/authentik-form"
import { ServerRows, type ServerRow } from "@/components/finance/settings/server-rows"
import { ZoneForm } from "@/components/finance/settings/zone-form"
import { SectionTitle } from "@/app/settings/section"
import { connectionOf, originOf, type Connection } from "@/lib/finance/connection"
import { readAuthentikSignOut, readMe } from "@/lib/finance/household"
import { install, setting, SOURCE_URL, version } from "@/lib/finance/install"
import { withLedger } from "@/lib/finance/ledger"
import { signInMode } from "@/lib/finance/session"
import { householdZone } from "@/lib/finance/zone"

export const dynamic = "force-dynamic"

const GUIDE = `${SOURCE_URL}/blob/main/docs/deployment.md#use-authentik`

const Code = ({ children }: { children: React.ReactNode }) => <code className="rounded bg-muted px-1 py-0.5 text-xs">{children}</code>

const CONNECTION: Record<Connection, string> = {
  https: "Encrypted (HTTPS)", computer: "On this computer only", vpn: "Encrypted by Tailscale", open: "Not encrypted: others on the network could read along",
}

/** Writing one line in the settings file, then applying it. */
const write = (line: string, text = "Write this line, in place of the old one if there is one, in"): NonNullable<ServerRow["steps"]> => [
  { text: <>{text} <Code>{install.settings}</Code> {install.where}:</>, line, label: "the line" },
  { text: "Run this there. The app restarts:", line: install.apply },
]

/** Settings of the household, and how this install runs. What a container is started with can't be changed from inside it, so those rows say what each value is for and how to change it on the server. */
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
  const opening: ServerRow[] = [
    { name: "Your address", value: originOf(from), about: <><span className={connection === "open" ? "text-warning" : undefined}>{CONNECTION[connection]}.</span> <Link href="/connection" className="whitespace-nowrap text-link hover:underline">Ways to connect</Link></> },
    { name: "Who can reach it", value: own ? "This computer only" : address === "0.0.0.0" ? "Every device on your network" : `Whoever reaches ${address}`,
      about: own ? "Tailscale or a reverse proxy on this computer can pass others on to it." : "Directly, without encryption of its own.",
      steps: write(setting("address", own ? "0.0.0.0" : "127.0.0.1"), own ? "To let your whole network in, without encryption, write this line in" : "To answer this computer only, write this line in") },
    { name: "Port", value: port, about: "The number after the colon when the app is opened directly. Change it if another program uses it.", steps: write(setting("port", port), "Write this line, with the new number, in") },
    { name: "Allowed names", value: hosts.length ? hosts.join(", ") : "Any", about: hosts.length ? "The app opens under these addresses only and refuses every other." : "The app opens under any address that leads to it.",
      steps: write(setting("hosts", hosts.length ? hosts.join(",") : "books.example.com"), "Write this line, with your names separated by commas, in") },
  ]
  const issuer = process.env.AUTHENTIK_ISSUER?.trim() ?? ""
  const audience = process.env.AUTHENTIK_AUDIENCE?.trim() ?? ""
  const signingIn: ServerRow[] = password ? [
    { name: "Way to sign in", value: "A password, here in the app", about: "The other way is Authentik, one sign-in for many apps.", steps: [
      { text: <>Set up Authentik and its values with <a href={GUIDE} className="text-link hover:underline" target="_blank" rel="noreferrer">the guide</a>. Until all of them are there, the app won&rsquo;t open for anyone.</> },
      ...write(setting("auth", "authentik")),
    ] },
  ] : mode === "authentik" ? [
    { name: "Way to sign in", value: "Authentik", about: "It checks who someone is before the app opens. The other way is a password here in the app.", steps: [
      { text: "Make a sign-in code for yourself, or you can’t get back in. Run on the server:", line: install.signInLink },
      ...write(setting("auth", "password")),
      { text: <>Open <Code>/join</Code> in the app, enter the code and choose a password.</> },
    ] },
    { name: "Authentik address", value: issuer, about: "Where your Authentik is, and which of its applications this is. Authentik calls it the issuer.", steps: write(`AUTHENTIK_ISSUER=${issuer}`, "Write this line, with the new address, in") },
    { name: "Client ID", value: audience, about: "Shows that a sign-in was meant for this app. It is on the provider’s page in Authentik.", steps: write(`AUTHENTIK_AUDIENCE=${audience}`, "Write this line, with the new ID, in") },
    { name: "Client secret", value: "Set, never shown", about: "Proves that a sign-in really comes from your Authentik. It is on the provider’s page too.", steps: [
      { text: <>Put the new secret in {install.authentikSecret}.</> },
      { text: "Run this on the server:", line: install.restartWeb },
    ] },
  ] : []
  const updates: ServerRow[] = [
    { name: "Version", value: version ?? "Built from the repository", about: "An update backs up the ledger first.", steps: [{ text: "Run on the server:", line: install.update }], verb: "Update" },
  ]
  return (
    <>
      <SectionTitle title="Server" />
      <div className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-8">
        <ZoneForm zone={zone} zones={[...new Set(["UTC", ...Intl.supportedValuesOf("timeZone"), zone])].sort()} />
        {mode === "authentik" ? <AuthentikForm signOut={signOut} /> : null}
        <section aria-labelledby="runs" className="grid grid-cols-[minmax(0,1fr)] gap-5">
          <div>
            <h3 id="runs" className="text-sm font-semibold">How it runs</h3>
            <p className="mt-1 text-sm text-muted-foreground">These are read when the app starts, from a file on the server. They can&rsquo;t be changed here, because a wrong one could lock everyone out, with no page left to fix it on.</p>
          </div>
          <ServerRows title="Opening the app" rows={opening} />
          {signingIn.length ? <ServerRows title="Signing in" rows={signingIn} /> : null}
          <ServerRows title="Updates" rows={updates} />
        </section>
      </div>
    </>
  )
}
