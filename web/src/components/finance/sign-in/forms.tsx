"use client"

import { useActionState, useState, useSyncExternalStore } from "react"
import { Eye, EyeOff } from "lucide-react"
import { acceptCode, signIn, type ActionResult } from "@/app/sign-in/actions"
import { Field, Status } from "@/components/finance/settings/form-bits"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

export const MIN_PASSWORD = 10
const never = () => () => {}

/** Opens the page in full: everything on screen so far was for someone who isn't signed in. */
function useSignIn(action: (previous: ActionResult, form: FormData) => Promise<ActionResult>, to: string) {
  return useActionState<ActionResult, FormData>(async (previous, form) => {
    const result = await action(previous, form)
    if (result.ok) window.location.replace(to)
    return result
  }, {})
}

export function PasswordInput({ id, name, isNew = false }: { id: string; name: string; isNew?: boolean }) {
  const [shown, setShown] = useState(false)
  return (
    <div className="relative">
      <Input id={id} name={name} type={shown ? "text" : "password"} required minLength={isNew ? MIN_PASSWORD : undefined} maxLength={200}
        autoComplete={isNew ? "new-password" : "current-password"} autoCapitalize="none" spellCheck={false} className="pr-11" />
      <button type="button" onClick={() => setShown(!shown)} aria-label={shown ? "Hide password" : "Show password"}
        className="absolute inset-y-0 right-0 flex w-10 cursor-pointer items-center justify-center rounded-md text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring">
        {shown ? <EyeOff className="size-4" aria-hidden /> : <Eye className="size-4" aria-hidden />}
      </button>
    </div>
  )
}

export function SignInForm({ next }: { next: string }) {
  const [state, action, pending] = useSignIn(signIn, next)
  const [username, setUsername] = useState("")
  const busy = pending || state.ok
  return (
    <form action={action} className="grid gap-4">
      <Field id="username" label="Sign-in name"><Input id="username" name="username" value={username} onChange={(e) => setUsername(e.target.value)} required maxLength={60} autoComplete="username" autoCapitalize="none" spellCheck={false} /></Field>
      <Field id="password" label="Password"><PasswordInput id="password" name="password" /></Field>
      <Status state={state.error ? state : {}} />
      <Button type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</Button>
    </form>
  )
}

/** Choosing a password with a one-time code; someone new also chooses the name they sign in with. */
export function AcceptForm({ code, name, username }: { code: string; name: string; username: string | null }) {
  const [state, action, pending] = useSignIn(acceptCode, "/")
  const [shownName, setShownName] = useState(name)
  const [login, setLogin] = useState(username ?? "")
  const busy = pending || state.ok
  return (
    <form action={action} className="grid gap-4">
      <input type="hidden" name="code" value={code} />
      <input type="hidden" name="timezone" value={useSyncExternalStore(never, () => Intl.DateTimeFormat().resolvedOptions().timeZone, () => "")} />
      {username ? <input type="text" name="username" value={username} autoComplete="username" readOnly hidden /> : <>
        <Field id="name" label="Your name" hint="Shown in the app."><Input id="name" name="name" value={shownName} onChange={(e) => setShownName(e.target.value)} required maxLength={60} autoComplete="name" /></Field>
        <Field id="username" label="Sign-in name" hint="Without spaces. An email address works too."><Input id="username" name="username" value={login} onChange={(e) => setLogin(e.target.value)} required minLength={2} maxLength={60} autoComplete="username" autoCapitalize="none" spellCheck={false} /></Field>
      </>}
      <Field id="password" label={username ? "New password" : "Password"} hint={`At least ${MIN_PASSWORD} characters. A few unrelated words are easy to remember and hard to guess.`}><PasswordInput id="password" name="password" isNew /></Field>
      <Status state={state.error ? state : {}} />
      <Button type="submit" disabled={busy}>{busy ? "One moment…" : username ? "Save and sign in" : "Create and sign in"}</Button>
    </form>
  )
}
