import type { Metadata } from "next"
import { headers } from "next/headers"
import Link from "next/link"
import { Globe, House, Laptop, Lock, LockOpen, Network, ShieldCheck, type LucideIcon } from "lucide-react"
import { PageHeading } from "@/components/finance/page-heading"
import { Badge } from "@/components/ui/badge"
import { connectionOf, type Connection } from "@/lib/finance/connection"
import { install, setting, SOURCE_URL } from "@/lib/finance/install"
import { passwordSignIn, signedOut } from "@/lib/finance/session"

export const metadata: Metadata = { title: "Ways to connect · Housebooks" }
export const dynamic = "force-dynamic"

type Setup = { key: string; icon: LucideIcon; title: string; safe: boolean; reads: string; fits: string; steps: React.ReactNode[]; now: (connection: Connection, password: boolean) => boolean }

const link = "text-link underline underline-offset-4"
const Code = ({ children }: { children: React.ReactNode }) => <code className="rounded bg-muted px-1 py-0.5 text-xs wrap-anywhere">{children}</code>
const out = (href: string, text: string) => <a href={href} className={link} target="_blank" rel="noreferrer">{text}</a>

const SETUPS: Setup[] = [
  {
    key: "computer", icon: Laptop, title: "Only this computer", safe: true, now: (c) => c === "computer",
    reads: "Nobody: nothing leaves the computer", fits: "Trying it out, or one person at one desk",
    steps: [<>This is how a new install starts. Open <Code>http://localhost:4311</Code> on the computer it runs on.</>],
  },
  {
    key: "open", icon: House, title: "Home network without HTTPS", safe: false, now: (c) => c === "open",
    reads: "Anyone on the same network, a guest or a hacked device too, can read passwords and finances", fits: "A quick start on a network where you trust every device",
    steps: [
      <>Set <Code>{setting("address", "0.0.0.0")}</Code> in <Code>{install.settings}</Code> and run <Code>{install.apply}</Code>.</>,
      <>Open <Code>http://&lt;the computer&rsquo;s address&gt;:4311</Code> on your other devices.</>,
      <>Use a password you use nowhere else, and never forward this port in your router.</>,
    ],
  },
  {
    key: "vpn", icon: Network, title: "Tailscale", safe: true, now: (c) => c === "vpn",
    reads: "Only you: the connection is encrypted between your devices", fits: "Most homes. It also works when you’re away, and needs no domain",
    steps: [
      <>Install {out("https://tailscale.com/download", "Tailscale")} on this server and on each phone and computer.</>,
      <>On the server run <Code>tailscale serve --bg 4311</Code>. It prints an <Code>https://</Code> address that only your devices can open.</>,
    ],
  },
  {
    key: "https", icon: Globe, title: "Your own domain with Caddy", safe: true, now: (c, password) => c === "https" && password,
    reads: "Only you: normal HTTPS", fits: "A home server that already runs other apps",
    steps: [
      <>Point a name you own at the server&rsquo;s home address.</>,
      <>Let {out("https://caddyserver.com/docs/automatic-https", "Caddy")} get the certificate and pass requests on with <Code>reverse_proxy 127.0.0.1:4311</Code>. At home this needs the DNS challenge, because the server can&rsquo;t be reached from the internet.</>,
      <>Keep it on your home network or VPN: don&rsquo;t open it to the internet.</>,
    ],
  },
  {
    key: "authentik", icon: ShieldCheck, title: "Authentik in front", safe: true, now: (c, password) => c === "https" && !password,
    reads: "Only you: HTTPS, and Authentik decides who gets as far as the app", fits: "One sign-in for many apps, with passkeys or two steps",
    steps: [
      <>Set up Caddy as above, with {out("https://docs.goauthentik.io/add-secure-apps/providers/proxy/forward_auth/", "Authentik forward auth")}.</>,
      <>Set <Code>{setting("auth", "authentik")}</Code> in <Code>{install.settings}</Code>. {out(`${SOURCE_URL}/blob/main/docs/deployment.md#use-authentik`, "The deployment guide")} has the details. The app&rsquo;s own passwords are then off.</>,
    ],
  },
]

/** Ways to reach the app, compared. Anyone may open it, signed in or not: the warning on the sign-in page leads here. */
export default async function ConnectionGuide() {
  const password = passwordSignIn()
  const connection = connectionOf(await headers())
  const outside = await signedOut()
  return (
    <main className={outside ? "mx-auto w-full max-w-[1120px] p-4 md:p-8" : undefined}>
      {outside ? <h1 className="text-2xl font-semibold">Ways to connect</h1> : <PageHeading title="Ways to connect" />}
      <p className="mt-1 max-w-2xl text-sm text-muted-foreground">Housebooks holds your household&rsquo;s finances, so what matters is who can read them on the way to your screen. If you&rsquo;re unsure, choose Tailscale.</p>
      <ul className="mt-6 divide-y rounded-lg border">
        {SETUPS.map(({ key, icon: Icon, title, safe, reads, fits, steps, now }) => (
          <li key={key} className="grid grid-cols-[minmax(0,1fr)] gap-x-8 gap-y-3 p-4 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
            <div className="min-w-0">
              <h2 className="flex flex-wrap items-center gap-2 text-base font-semibold"><Icon className="size-4 shrink-0 text-link" aria-hidden />{title}{now(connection, password) ? <Badge variant={safe ? "success" : "warning"}>You&rsquo;re using this</Badge> : null}</h2>
              <p className={safe ? "mt-2 flex gap-2 text-sm" : "mt-2 flex gap-2 text-sm text-warning"}>{safe ? <Lock className="mt-0.5 size-4 shrink-0 text-success" aria-label="Protected" /> : <LockOpen className="mt-0.5 size-4 shrink-0" aria-label="Not protected" />}{reads}</p>
              <p className="mt-1 pl-6 text-sm text-muted-foreground">{fits}</p>
            </div>
            <ol className="list-decimal space-y-1.5 pl-5 text-sm">{steps.map((step, i) => <li key={i} className="pl-1">{step}</li>)}</ol>
          </li>
        ))}
      </ul>
      {outside ? <Link href="/sign-in" className={`mt-6 inline-block text-sm ${link}`}>Back to sign-in</Link> : null}
    </main>
  )
}
