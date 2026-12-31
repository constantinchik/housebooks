"use client"

import { LogOut } from "lucide-react"
import { saveHousehold } from "@/app/settings/household-actions"
import { SwitchCard } from "./switch-card"

/** What the app decides about Authentik; the rest is set where the app starts, and in Authentik. */
export function AuthentikForm({ signOut }: { signOut: boolean }) {
  return (
    <section aria-labelledby="authentik" className="grid gap-3">
      <h3 id="authentik" className="text-sm font-semibold">Authentik</h3>
      <SwitchCard id="authentik-sign-out" icon={LogOut} title="Sign out of Authentik too" on={signOut} save={(next) => saveHousehold({ authentik_sign_out: next })}>
        Sign out ends the person&rsquo;s Authentik session on that device as well, so other apps may ask them to sign in again. Off: only Housebooks is left, and it can open again without asking.
      </SwitchCard>
    </section>
  )
}
