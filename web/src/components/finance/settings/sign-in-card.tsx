"use client"

import { useState } from "react"
import { LogOut } from "lucide-react"
import { changePassword, signOutOthers } from "@/app/sign-in/actions"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { MIN_PASSWORD, PasswordInput } from "@/components/finance/sign-in/forms"
import { SignOutDialog } from "@/components/finance/sign-in/sign-out"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Field, Status, useSaved } from "./form-bits"

function ChangePassword({ username, onDone }: { username: string; onDone: (text: string) => void }) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useSaved(changePassword, () => { setOpen(false); onDone("Password changed. Your other devices are signed out.") })
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline" size="sm">Change password</Button></DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader><DialogTitle>Change password</DialogTitle><DialogDescription>Your other devices are signed out.</DialogDescription></DialogHeader>
        <form action={action} className="grid gap-4">
          <input type="text" name="username" value={username} autoComplete="username" readOnly hidden />
          <Field id="pw-current" label="Current password"><PasswordInput id="pw-current" name="current" /></Field>
          <Field id="pw-new" label="New password" hint={`At least ${MIN_PASSWORD} characters.`}><PasswordInput id="pw-new" name="new" isNew /></Field>
          <Status state={state.error ? state : {}} />
          <DialogFooter className="sm:flex-row sm:justify-end">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Only with password sign-in: with Authentik all of this is done there. */
export function SignInCard({ username }: { username: string }) {
  const [done, setDone] = useState<string>()
  return (
    <section className="mt-6 max-w-2xl rounded-lg border p-4">
      <h3 className="font-semibold">Signing in</h3>
      <p className="mt-1 text-sm wrap-anywhere text-muted-foreground">You sign in as <b className="font-semibold text-foreground">{username}</b>.</p>
      <div className="mt-4 flex flex-wrap gap-2">
        <ChangePassword username={username} onDone={setDone} />
        <ConfirmAction action={async () => { const result = await signOutOthers(); if (result.ok) setDone("Your other devices are signed out."); return result }} fields={{}}
          title="Sign out your other devices?" confirm="Sign out" trigger={<Button variant="outline" size="sm">Sign out other devices</Button>}>
          Everywhere except here, you&rsquo;ll need your password again.
        </ConfirmAction>
        <SignOutDialog password trigger={<Button variant="outline" size="sm"><LogOut aria-hidden />Sign out</Button>} />
      </div>
      {done ? <p className="mt-3 text-sm text-muted-foreground" role="status">{done}</p> : null}
    </section>
  )
}
