"use client"

import { Clock, UserPlus } from "lucide-react"
import { askToJoin } from "@/app/settings/household-actions"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import type { SignInState } from "@/lib/finance/household"
import { Field, Status, useSaved } from "./settings/form-bits"

/** What someone sees who can sign in but isn't in the household yet. Nothing of anyone's finances is loaded. */
export function JoinScreen({ state, suggestedName }: { state: Exclude<SignInState, "member">; suggestedName: string }) {
  const [result, action, pending] = useSaved(askToJoin)
  const asked = state !== "new" || result.ok
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center p-4">
      <Card>
        <CardContent className="grid gap-4">
          <span className="flex size-11 items-center justify-center rounded-xl bg-muted text-link">{asked ? <Clock className="size-5" aria-hidden /> : <UserPlus className="size-5" aria-hidden />}</span>
          {state === "paused" ? (
            <div><h1 className="text-xl font-semibold">Your access is paused</h1><p className="mt-1 text-sm text-muted-foreground">Your data is kept. Ask your household&rsquo;s admin to turn your access back on.</p></div>
          ) : asked ? (
            <div><h1 className="text-xl font-semibold">Waiting for approval</h1><p className="mt-1 text-sm text-muted-foreground">Your household&rsquo;s admin can approve you under Admin → People. Reload this page once they have.</p></div>
          ) : (
            <>
              <div><h1 className="text-xl font-semibold">Welcome to Housebooks</h1><p className="mt-1 text-sm text-muted-foreground">You&rsquo;ll get your own private space. Nobody else sees your accounts unless you share them.</p></div>
              <form action={action} className="grid gap-4">
                <Field id="join-name" label="Your name"><Input id="join-name" name="name" maxLength={60} required defaultValue={suggestedName} autoComplete="name" /></Field>
                <Status state={result} />
                <Button type="submit" disabled={pending}>{pending ? "Asking…" : "Ask to join"}</Button>
              </form>
            </>
          )}
        </CardContent>
      </Card>
    </main>
  )
}
