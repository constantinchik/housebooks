"use client"

import { useState } from "react"
import { setSharing } from "@/app/settings/household-actions"
import { selectField } from "@/components/finance/action-dialogs"
import { Button } from "@/components/ui/button"
import type { ShareLevel, Sharing } from "@/lib/finance/household"
import { Status, useSaved } from "./form-bits"

const WHAT: Record<string, string> = { "": "They see nothing of yours.", view: "They see your accounts, spending and net worth.", edit: "They see everything and can change it for you." }

function ShareRow({ id, name, level }: { id: string; name: string; level: ShareLevel }) {
  const [chosen, setChosen] = useState<string>(level ?? "")
  const [state, action, pending] = useSaved(setSharing)
  const changed = chosen !== (level ?? "")
  return (
    <li className="px-3 py-3">
      <form action={action} className="grid items-center gap-2 sm:grid-cols-[minmax(0,1fr)_11rem_5rem]">
        <input type="hidden" name="viewer_id" value={id} />
        <div className="min-w-0"><label htmlFor={`share-${id}`} className="wrap-anywhere text-sm font-medium">{name}</label><p className="text-xs text-muted-foreground">{WHAT[chosen]}</p></div>
        <select id={`share-${id}`} name="level" className={selectField} value={chosen} onChange={(e) => setChosen(e.target.value)}>
          <option value="">No access</option><option value="view">Can view</option><option value="edit">Can view and edit</option>
        </select>
        <Button type="submit" size="sm" disabled={!changed || pending} className={changed ? "" : "max-sm:hidden sm:invisible"}>{pending ? "Saving…" : "Save"}</Button>
      </form>
      {changed ? null : <Status state={state} />}
      {changed && state.error ? <Status state={state} /> : null}
    </li>
  )
}

export function SharingList({ sharing }: { sharing: Sharing }) {
  return (
    <div className="grid gap-6">
      {sharing.others.length ? <ul className="divide-y rounded-lg border">{sharing.others.map((p) => <ShareRow key={`${p.id}-${p.level}`} {...p} />)}</ul>
        : <p className="rounded-lg border px-3 py-6 text-center text-sm text-muted-foreground">Nobody else is in the household yet.</p>}
      {sharing.sharedWithMe.length ? (
        <section><h3 className="mb-2 text-sm font-semibold">Shared with you</h3>
          <ul className="divide-y rounded-lg border">{sharing.sharedWithMe.map((p) => <li key={p.id} className="flex justify-between gap-3 px-3 py-2 text-sm"><span className="min-w-0 wrap-anywhere">{p.name}</span><span className="shrink-0 text-muted-foreground">{p.level === "edit" ? "View and edit" : "View only"}</span></li>)}</ul>
          <p className="mt-2 text-xs text-muted-foreground">Switch to them with the menu at the bottom of the sidebar.</p></section>
      ) : null}
    </div>
  )
}
