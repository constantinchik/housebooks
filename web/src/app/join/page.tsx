import type { Metadata } from "next"
import Link from "next/link"
import { notFound } from "next/navigation"
import { AcceptForm } from "@/components/finance/sign-in/forms"
import { SignInPage } from "@/components/finance/sign-in/sign-in-page"
import { Field } from "@/components/finance/settings/form-bits"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { signInApi } from "@/lib/finance/finance-api"
import { install } from "@/lib/finance/install"
import { passwordSignIn } from "@/lib/finance/session"
import { anyoneCanSignIn } from "@/lib/finance/sessions"

export const metadata: Metadata = { title: "Join · Housebooks", referrer: "no-referrer" }
export const dynamic = "force-dynamic"

/** Behind every one-time code: the first setup, an invite, a forgotten password. Opening it doesn't use the code up. */
export default async function Join({ searchParams }: { searchParams: Promise<{ code?: string | string[] }> }) {
  if (!passwordSignIn()) notFound()
  const given = (await searchParams).code
  const code = typeof given === "string" ? given.trim() : ""
  const found = code ? await signInApi<{ name: string; username: string | null; first: boolean }>("/login/look-up", { code }) : null
  if (found?.ok) {
    const { name, username, first } = found.data
    return first
      ? <SignInPage title="Welcome to Housebooks" text="You’re the first one here, so you’ll be the admin: you invite others and turn features on."><AcceptForm code={code} name="" username={null} /></SignInPage>
      : username
        ? <SignInPage title={`Hi ${name}, choose a new password`} text={<>You&rsquo;ll sign in as <b className="font-semibold text-foreground">{username}</b>, as before. Your other devices are signed out.</>}><AcceptForm code={code} name={name} username={username} /></SignInPage>
        : <SignInPage title={`Welcome, ${name}`} text="You get your own private space. Nobody else sees your accounts unless you share them."><AcceptForm code={code} name={name} username={null} /></SignInPage>
  }
  const started = await anyoneCanSignIn()
  return (
    <SignInPage title={started ? "Enter your code" : "Set up Housebooks"}
      text={started ? "From the link your household’s admin sent you." : "Enter the setup code that finance-api printed when it started. This shows it again:"}>
      {started ? null : <code className="block rounded-md border bg-muted px-3 py-2.5 text-xs leading-5 wrap-anywhere">{install.logs}</code>}
      <form action="/join" className="grid gap-4">
        <Field id="code" label={started ? "Code" : "Setup code"}><Input id="code" name="code" required maxLength={100} defaultValue={code} placeholder="XXXXX-XXXXX-XXXXX-XXXXX" autoComplete="one-time-code" autoCapitalize="characters" spellCheck={false} className="font-mono" /></Field>
        {found ? <p className="text-sm text-destructive" role="alert">{found.error}</p> : null}
        <Button type="submit">Continue</Button>
      </form>
      {started ? <Link href="/sign-in" className="justify-self-start text-sm text-link underline underline-offset-4">Back to sign-in</Link> : null}
    </SignInPage>
  )
}
