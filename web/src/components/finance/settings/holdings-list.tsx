"use client"

import { Tip } from "@/components/finance/tip"
import { useState } from "react"
import { Archive, ChevronRight, PencilLine, Plus } from "lucide-react"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { archiveHolding, saveHolding } from "@/app/net-worth/actions"
import type { PrivateHolding } from "@/lib/finance/networth"
import { formatCents } from "@/lib/finance/money"
import { dollars, Field, Select, Status, useSaved } from "./form-bits"

const CURRENCIES = [["CAD", "CAD"], ["USD", "USD (converted at the live rate)"]] as const

function HoldingForm({ personId, holding, today, onDone }: { personId: string; holding?: PrivateHolding; today: string; onDone: () => void }) {
  const [state, action, pending] = useSaved(saveHolding, onDone)
  const key = holding?.id ?? "new"
  return (
    <form action={action} className="grid grid-cols-[minmax(0,1fr)] gap-4 rounded-lg border bg-muted/30 p-4 sm:grid-cols-2">
      <input type="hidden" name="person_id" value={personId} />
      {holding ? <input type="hidden" name="id" value={holding.id} /> : null}
      <Field id={`h-name-${key}`} label="Name" wide><Input id={`h-name-${key}`} name="name" maxLength={80} required defaultValue={holding?.name ?? ""} placeholder="e.g. Employer RSUs" /></Field>
      <Field id={`h-issuer-${key}`} label="Company"><Input id={`h-issuer-${key}`} name="issuer" maxLength={80} defaultValue={holding?.issuer ?? ""} placeholder="Optional" /></Field>
      <Field id={`h-held-${key}`} label="Held at"><Input id={`h-held-${key}`} name="held_at" maxLength={80} defaultValue={holding?.heldAt ?? ""} placeholder="e.g. equity plan" /></Field>
      <Field id={`h-currency-${key}`} label="Currency"><Select id={`h-currency-${key}`} name="currency" options={CURRENCIES} value={holding?.currency ?? "CAD"} /></Field>
      <Field id={`h-as-of-${key}`} label="As of"><Input id={`h-as-of-${key}`} name="as_of" type="date" required defaultValue={today} /></Field>
      <Field id={`h-vested-${key}`} label="Vested, after tax"><Input id={`h-vested-${key}`} name="vested" inputMode="decimal" defaultValue={dollars(holding?.vestedMinor)} /></Field>
      <Field id={`h-unvested-${key}`} label="Unvested, before tax"><Input id={`h-unvested-${key}`} name="unvested" inputMode="decimal" defaultValue={dollars(holding?.unvestedGrossMinor)} /></Field>
      <Field id={`h-rate-${key}`} label="Tax at vest (%)"><Input id={`h-rate-${key}`} name="tax_rate" inputMode="decimal" defaultValue={holding ? String(holding.taxRateBp / 100) : ""} placeholder="e.g. 50" /></Field>
      <Field id={`h-next-${key}`} label="Next chance to sell"><Input id={`h-next-${key}`} name="next_event" maxLength={40} defaultValue={holding?.nextEvent ?? ""} placeholder="e.g. tender ~Mar" /></Field>
      <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" name="liquid" defaultChecked={holding?.liquid ?? false} />Can be sold any time (not just at tenders)</label>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : holding ? "Save" : "Add holding"}</Button>
        <Button type="button" variant="outline" onClick={onDone}>Cancel</Button>
        <Status state={state} />
      </div>
    </form>
  )
}

function ArchiveHolding({ personId, holding }: { personId: string; holding: PrivateHolding }) {
  return (
    <ConfirmAction
      action={archiveHolding}
      fields={{ person_id: personId, id: holding.id }}
      title={`Archive ${holding.name}?`}
      confirm="Archive"
      trigger={<Tip label={`Archive ${holding.name}`}><Button variant="ghost" size="sm" className="h-8 px-2"><Archive aria-hidden /><span className="sr-only">Archive {holding.name}</span></Button></Tip>}
    >
      It stops counting in net worth. It moves to Archived below, where you can restore it.
    </ConfirmAction>
  )
}

const summary = (h: PrivateHolding) => [h.issuer, h.heldAt, `${formatCents(h.vestedMinor, h.currency)} ${h.currency} vested`, `as of ${h.asOf}`].filter(Boolean).join(" · ")

export function HoldingsList({ personId, holdings, archived, today }: { personId: string; holdings: PrivateHolding[]; archived: PrivateHolding[]; today: string }) {
  const [editing, setEditing] = useState<string | null>(null)
  const done = () => setEditing(null)
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
      <ul className="divide-y rounded-lg border">
        {holdings.map((h) => (
          <li key={h.id} className="px-3 py-2">
            <div className="flex items-center justify-between gap-3 text-sm">
              <div className="min-w-0">
                <div className="wrap-anywhere font-medium">{h.name}</div>
                <div className="wrap-anywhere text-xs text-muted-foreground">{summary(h)}</div>
              </div>
              <div className="flex shrink-0 items-center">
                <Tip label={`Edit ${h.name}`}><Button type="button" variant="ghost" size="sm" className="h-8 px-2" onClick={() => setEditing(editing === h.id ? null : h.id)} aria-expanded={editing === h.id}>
                  <PencilLine aria-hidden /><span className="sr-only">Edit {h.name}</span>
                </Button></Tip>
                <ArchiveHolding personId={personId} holding={h} />
              </div>
            </div>
            {editing === h.id ? <div className="mt-3"><HoldingForm personId={personId} holding={h} today={today} onDone={done} /></div> : null}
          </li>
        ))}
        {holdings.length ? null : <li className="px-3 py-6 text-center text-sm text-muted-foreground">No holdings yet.</li>}
      </ul>
      {editing === "new" ? <HoldingForm personId={personId} today={today} onDone={done} /> : (
        <div><Button type="button" onClick={() => setEditing("new")}><Plus aria-hidden />Add holding</Button></div>
      )}
      {archived.length ? (
        <details className="group rounded-lg border">
          <summary className="flex min-h-11 cursor-pointer list-none items-center gap-3 px-3 text-sm font-medium focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
            <ChevronRight className="size-4 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />Archived
            <span className="ml-auto rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{archived.length}</span>
          </summary>
          <ul className="divide-y border-t">
            {archived.map((h) => (
              <li key={h.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm">
                <div className="min-w-0 wrap-anywhere">
                  <div className="font-medium">{h.name}</div>
                  <div className="text-xs text-muted-foreground">{summary(h)}</div>
                </div>
                <ConfirmAction
                  action={archiveHolding}
                  fields={{ person_id: personId, id: h.id, restore: "1" }}
                  title={`Restore ${h.name}?`}
                  confirm="Restore"
                  trigger={<Button variant="outline" size="sm" className="h-8 px-2.5 text-xs">Restore<span className="sr-only"> {h.name}</span></Button>}
                >
                  Its vested value counts in net worth again, as entered on {h.asOf}.
                </ConfirmAction>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  )
}
