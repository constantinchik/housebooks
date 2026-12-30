"use client"

import Link from "next/link"
import { useRef, useState, useTransition } from "react"
import { ChartLine, FileJson } from "lucide-react"
import { disconnectGoogleClient, disconnectJev, saveHousehold, saveServices } from "@/app/settings/household-actions"
import { CopyBox } from "@/components/finance/copy-box"
import { GmailLogo, GoogleLogo, JevLogo } from "@/components/finance/service-logos"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { readClientFile } from "@/lib/finance/google-client-file"
import { ChatgptCard, type AiStatus, type Models } from "./chatgpt-card"
import { DisconnectButton } from "./disconnect-button"
import { Field, Status, useSaved } from "./form-bits"
import { CheckButton, OnFor, Out, ServiceCard, Steps } from "./service-parts"

const CONSOLE = "https://console.cloud.google.com"

function GoogleSetup({ returnAddress }: { returnAddress: string }) {
  const [state, save, pending] = useSaved(saveServices)
  const [id, setId] = useState("")
  const [secret, setSecret] = useState("")
  const [file, setFile] = useState<{ text: string; bad: boolean }>()
  const picker = useRef<HTMLInputElement>(null)
  return (
    <>
      <Steps>
        <li><Out href={`${CONSOLE}/projectcreate`}>Create a project</Out> in Google Cloud, with any name. In the next steps, check that it is the one chosen at the top of the page.</li>
        <li><Out href={`${CONSOLE}/apis/library/gmail.googleapis.com`}>Open the Gmail API</Out> and choose <b>Enable</b>.</li>
        <li><Out href={`${CONSOLE}/auth/overview`}>Open Google Auth Platform</Out> and choose <b>Get started</b>. Give any app name and your email, and choose <b>External</b> as the audience.</li>
        <li><Out href={`${CONSOLE}/auth/audience`}>Open Audience</Out> and choose <b>Publish app</b>. While it says &ldquo;Testing&rdquo;, Google ends every connection after 7 days. You don&rsquo;t need Google&rsquo;s verification for your own household.</li>
        <li><Out href={`${CONSOLE}/auth/clients/create`}>Create a client</Out> of the type <b>Web application</b>, and add this under <b>Authorized redirect URIs</b>:<div className="mt-1.5"><CopyBox value={returnAddress} label="authorized redirect URI" /></div></li>
        <li>Choose <b>Download JSON</b> and open that file here, or paste the two values.</li>
      </Steps>
      <form action={save} className="mt-4 grid gap-4">
        <div>
          <input ref={picker} type="file" accept=".json,application/json" className="sr-only" tabIndex={-1} aria-label="Google client JSON file" onChange={async (event) => {
            const chosen = event.target.files?.[0]
            event.target.value = "" // so the same file can be chosen again after a correction
            if (!chosen) return
            const read = readClientFile(chosen.size < 20_000 ? await chosen.text() : "", returnAddress)
            if (read.id) setId(read.id)
            if (read.secret) setSecret(read.secret)
            setFile(read.problem ? { text: read.problem, bad: true } : { text: "Filled in from the file.", bad: false })
          }} />
          <Button type="button" variant="outline" onClick={() => picker.current?.click()}><FileJson aria-hidden />Open the JSON file</Button>
          {file ? <p className={file.bad ? "mt-2 text-sm text-warning" : "mt-2 text-sm text-muted-foreground"} role="status">{file.text}</p> : null}
        </div>
        <Field id="sv-id" label="Client ID"><Input id="sv-id" name="google_client_id" value={id} onChange={(e) => setId(e.target.value)} placeholder="….apps.googleusercontent.com" required autoComplete="off" /></Field>
        <Field id="sv-secret" label="Client secret"><Input id="sv-secret" name="google_client_secret" type="password" value={secret} onChange={(e) => setSecret(e.target.value)} required autoComplete="new-password" /></Field>
        <div className="flex flex-wrap items-center gap-3"><Button type="submit" disabled={pending}>{pending ? "Asking Google…" : "Check and save"}</Button><Status state={state} /></div>
      </form>
    </>
  )
}

/** Once set up, only what may be needed in Google Cloud again; the setup comes back after disconnecting. */
function GoogleCard({ clientId, returnAddress, problem }: { clientId: string | null; returnAddress: string; problem: string | null }) {
  return (
    <ServiceCard logo={<GoogleLogo className="size-5 shrink-0" />} name="Google" state={clientId ? "Set up" : "Not set up"} tone={clientId ? "success" : "outline"}
      what="Your own free key to Google&rsquo;s sign-in, so nobody else stands between your household and its Gmail. You make it once for everyone."
      action={clientId ? <DisconnectButton service="Google" action={disconnectGoogleClient} className="-my-1.5 -mr-1.5">The app forgets the client ID and secret, and nobody&rsquo;s Gmail is read until you set Google up again. You&rsquo;ll need the client secret for that. Everything already imported stays.</DisconnectButton> : null}
      setup={clientId ? null : problem ? <p className="text-sm">{problem} <Link href="/connection" className="whitespace-nowrap text-link hover:underline">Ways to connect</Link></p> : <GoogleSetup returnAddress={returnAddress} />}>
      {clientId ? (
        <dl className="mt-4 grid grid-cols-[minmax(0,1fr)] gap-4 text-sm">
          <div><dt className="font-medium">Client ID</dt><dd className="mt-1.5"><CopyBox key={clientId} value={clientId} label="client ID" concealed /></dd></div>
          <div><dt className="font-medium">Authorized redirect URI</dt><dd className="mt-1.5"><CopyBox value={returnAddress} label="authorized redirect URI" /></dd></div>
          <div><dt className="sr-only">Check</dt><dd><CheckButton service="google" /></dd></div>
        </dl>
      ) : null}
    </ServiceCard>
  )
}

function JevSetup() {
  const [state, save, pending] = useSaved(saveServices)
  return (
    <>
      <Steps>
        <li><Out href="https://console.typesafe.ai">Open TypeSafe&rsquo;s console</Out> and sign in.</li>
        <li>Create a key under <b>API Keys</b> and paste it here.</li>
      </Steps>
      <form action={save} className="mt-4 grid gap-4">
        <Field id="sv-key" label="TypeSafe API key"><Input id="sv-key" name="screening_key" type="password" required autoComplete="new-password" /></Field>
        <div className="flex flex-wrap items-center gap-3"><Button type="submit" disabled={pending}>{pending ? "Asking TypeSafe…" : "Check and save"}</Button><Status state={state} /></div>
      </form>
    </>
  )
}

function JevCard({ connected }: { connected: boolean }) {
  return (
    <ServiceCard logo={<JevLogo className="size-5 shrink-0" />} name="Jev" state={connected ? "Set up" : "Not set up"} tone={connected ? "success" : "outline"}
      what="A small, fast AI from TypeSafe. It looks at each new email&rsquo;s sender and subject; only purchases and trips are opened, and their contents stay on your server. It also sorts shops before ChatGPT is asked."
      action={connected ? <DisconnectButton service="Jev" action={disconnectJev} className="-my-1.5 -mr-1.5">The app forgets the TypeSafe API key. Nobody&rsquo;s Gmail is read until you add one again, and ChatGPT sorts merchants without Jev. Everything already imported stays.</DisconnectButton> : null}
      setup={connected ? null : <JevSetup />}>
      {connected ? <div className="mt-4"><CheckButton service="jev" /></div> : null}
    </ServiceCard>
  )
}

/** The last step is each person's own, so this only shows the way there. */
function GmailCard({ ready, own, people }: { ready: boolean; own: "connected" | "expired" | null; people: string[] }) {
  return (
    <ServiceCard logo={<GmailLogo className="size-5 shrink-0" />} name="Each person’s Gmail" state={!ready ? "Needs Jev and Google" : own === "connected" ? "Yours is connected" : own === "expired" ? "Reconnect yours" : "Ready to connect"}
      tone={!ready ? "outline" : own === "connected" ? "success" : "warning"}
      what="Everyone connects their own mailbox in their Settings. The app can only read, and nobody sees another person&rsquo;s email."
      action={ready && own !== "connected" ? <Button asChild size="sm"><Link href="/settings/connections">{own ? "Reconnect yours" : "Connect yours"}</Link></Button> : null}>
      <p className="mt-3 text-sm text-muted-foreground"><OnFor people={people} /></p>
    </ServiceCard>
  )
}

function PricesCard({ on }: { on: boolean }) {
  const [shown, setShown] = useState(on)
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  return (
    <section className="rounded-lg border p-4">
      <div className="flex items-center justify-between gap-3">
        <h4 className="flex items-center gap-2 font-semibold"><ChartLine className="size-5 shrink-0 text-link" aria-hidden /><label htmlFor="live-prices">Live prices</label></h4>
        <Switch id="live-prices" checked={shown} disabled={pending} onCheckedChange={(next) => {
          setShown(next)
          setError(undefined)
          start(async () => {
            const result = await saveHousehold({ prices: next })
            if (result.error) { setShown(!next); setError(result.error) }
          })
        }} />
      </div>
      <p className="mt-1 text-sm text-muted-foreground">XEQT, Bitcoin, Ether and the US dollar, from Yahoo Finance, Kraken and the Bank of Canada. They are asked for these four prices only and learn nothing about you. Off: the last prices stay.</p>
      {error ? <p className="mt-2 text-sm text-destructive" role="alert">{error}</p> : null}
    </section>
  )
}

function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="grid grid-cols-[minmax(0,1fr)] gap-3"><h3 className="text-sm font-semibold">{title}</h3>{children}</section>
}

export function ServicesForm({ ai, models, clientId, screeningKey, prices, returnAddress, problem, ownGmail, aiPeople, gmailPeople }: {
  ai: AiStatus; models: Models; clientId: string | null; screeningKey: boolean; prices: boolean; returnAddress: string
  /** Why Google can't be set up at the address the app is opened by. */
  problem: string | null
  ownGmail: "connected" | "expired" | null; aiPeople: string[]; gmailPeople: string[]
}) {
  return (
    <div className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-8">
      <Group title="Any statement, and every shop sorted"><ChatgptCard ai={ai} models={models} people={aiPeople} /></Group>
      <Group title="Purchases and trips from Gmail: these three, in order">
        <JevCard connected={screeningKey} />
        <GoogleCard clientId={clientId} returnAddress={returnAddress} problem={problem} />
        <GmailCard ready={screeningKey && Boolean(clientId)} own={ownGmail} people={gmailPeople} />
      </Group>
      <Group title="Net worth up to date"><PricesCard on={prices} /></Group>
    </div>
  )
}
