"use client"

import { useRef, useSyncExternalStore } from "react"
import { usePathname } from "next/navigation"
import { Users } from "lucide-react"
import { switchPerson } from "@/app/people/actions"
import { Button } from "@/components/ui/button"

export type PersonOption = { id: string; name: string }

/** Whose data the app shows; in the sidebar, only when someone shared theirs with you. */
export function PersonSwitcher({ options, view }: { options: PersonOption[]; view: string }) {
  const form = useRef<HTMLFormElement>(null)
  const from = usePathname() ?? "/"
  // A choice made before the page is interactive would be lost while the menu still showed it.
  const ready = useSyncExternalStore(() => () => {}, () => true, () => false)
  return (
    <form ref={form} action={switchPerson} className="sidebar-footer-control text-muted-foreground">
      <input type="hidden" name="from" value={from} />
      <Users aria-hidden="true" className="size-5 shrink-0" />
      <select key={view} name="view" disabled={!ready} aria-label="Whose data to show" defaultValue={view} onChange={() => form.current?.requestSubmit()} data-sidebar-label
        className="h-9 min-w-0 flex-1 rounded-md border border-input bg-background px-2 text-sm text-foreground">
        {options.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
      </select>
    </form>
  )
}

/** Above every page while it shows someone else's data. */
export function ViewingBanner({ label, readOnly }: { label: string; readOnly: boolean }) {
  const from = usePathname() ?? "/"
  if (/^\/(settings|admin)(\/|$)/.test(from)) return null // Settings are always your own; Admin shows no one's finances
  return (
    <form action={switchPerson} className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted md:mb-6 px-3 py-2 text-sm">
      <input type="hidden" name="from" value={from} />
      <input type="hidden" name="view" value="" />
      <span className="min-w-0 wrap-anywhere">Viewing <b>{label}</b>{readOnly ? " · view only" : ""}</span>
      <Button type="submit" variant="outline" size="sm">Back to mine</Button>
    </form>
  )
}
