"use client"

import { startTransition, useActionState, useState } from "react"
import { Archive, ArchiveRestore } from "lucide-react"
import { useCanEdit } from "@/components/finance/can-edit"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { iconOnPhones } from "@/components/finance/page-heading"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { archiveItem, restoreItem } from "./actions"

const REASONS = [{ value: "sold", label: "Sold" }, { value: "broken", label: "Broken" }] as const

/** Puts away something no longer owned: sold, for how much, or broken. Hidden with view-only access. */
export function ArchiveItem({ id, name, bought, today, currency }: { id: string; name: string; bought?: string; today: string; currency: string }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState<string>("sold")
  const [state, action, pending] = useActionState<{ ok?: boolean; error?: string }, FormData>(async (previous, form) => {
    const result = await archiveItem(previous, form)
    if (result.ok) setOpen(false)
    return result
  }, {})
  if (!useCanEdit()) return null
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" className={iconOnPhones}><Archive aria-hidden /><span className="max-sm:sr-only">Archive</span></Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle className="wrap-anywhere">Archive “{name}”</DialogTitle>
          <DialogDescription>It moves to Archived at the end of the inventory, and its cost per day stops on this date.</DialogDescription>
        </DialogHeader>
        {/* onSubmit rather than action: React would clear the typed values when the server refuses them. */}
        <form className="grid gap-4" onSubmit={(event) => {
          event.preventDefault()
          const form = new FormData(event.currentTarget)
          startTransition(() => action(form))
        }}>
          <input type="hidden" name="id" value={id} />
          <fieldset className="grid grid-cols-2 gap-2">
            <legend className="sr-only">What happened to it</legend>
            {REASONS.map((option) => (
              <label key={option.value} className="flex min-h-10 cursor-pointer items-center gap-2.5 rounded-md border px-3 text-sm has-checked:border-primary has-checked:bg-primary-soft">
                <input type="radio" name="reason" value={option.value} checked={reason === option.value} onChange={() => setReason(option.value)} className="accent-primary" />
                {option.label}
              </label>
            ))}
          </fieldset>
          <div className="grid grid-cols-2 gap-3">
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label htmlFor="archive-date">{reason === "sold" ? "Date sold" : "Date it broke"}</Label>
              <Input id="archive-date" name="ended_on" type="date" required min={bought} max={today} defaultValue={today} className="max-w-full px-2" />
            </div>
            {reason === "sold" ? (
              <div className="flex min-w-0 flex-col gap-1.5">
                <Label htmlFor="archive-amount">Sold for ({currency})</Label>
                <Input id="archive-amount" name="amount" inputMode="decimal" required placeholder="0.00" autoComplete="off" />
              </div>
            ) : null}
          </div>
          {state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Archive"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Hidden with view-only access. */
export function RestoreItem({ id, name, trigger }: { id: string; name: string; trigger?: React.ReactNode }) {
  if (!useCanEdit()) return null
  return (
    <ConfirmAction action={restoreItem} fields={{ id }} title={`Unarchive “${name}”?`} confirm="Unarchive"
      trigger={trigger ?? <Button variant="outline" className={iconOnPhones}><ArchiveRestore aria-hidden /><span className="max-sm:sr-only">Unarchive</span></Button>}>
      It goes back to the inventory list and its cost per day counts up to today again. What it was archived as is removed.
    </ConfirmAction>
  )
}
