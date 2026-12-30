"use client"

import { useActionState, useTransition } from "react"
import { Button } from "@/components/ui/button"
import { useCanEdit } from "@/components/finance/can-edit"
import { useTransactionEdits } from "@/components/finance/transactions/transaction-edits"
import { assignTrip, decideMatch } from "./actions"

/** Link or turn down a suggested charge. The card leaves the list at once, so the result and its undo show in the bar below. */
export function MatchButtons({ id, receipt, charge, undoable, quiet = false }: {
  id: string; receipt: string; charge: string
  /** A linked booking also joined its trip's group, which undo would not take back. */
  undoable: boolean
  /** For the less likely charges, so one button on the card leads. */
  quiet?: boolean
}) {
  const canEdit = useCanEdit()
  const { notify } = useTransactionEdits()
  const [pending, start] = useTransition()
  if (!canEdit) return null
  const decide = (decision: "confirmed" | "rejected") => start(async () => {
    const result = await decideMatch(id, decision)
    if (result.error) return notify({ text: result.error, error: true })
    notify({
      text: decision === "confirmed" ? `${receipt}: linked to ${charge}` : `${receipt}: not ${charge}`,
      undo: decision === "rejected" || undoable ? () => decideMatch(id, "reopened") : undefined,
    })
  })
  return (
    <div className="flex flex-wrap items-center gap-1.5 sm:gap-2">
      <Button size="sm" variant={quiet ? "outline" : "default"} disabled={pending} onClick={() => decide("confirmed")}>Link receipt</Button>
      <Button size="sm" variant={quiet ? "ghost" : "outline"} disabled={pending} onClick={() => decide("rejected")}>Not this one</Button>
    </div>
  )
}

export function TripForm({ id, groups }: { id: string; groups: { id: string; name: string }[] }) {
  const canEdit = useCanEdit()
  const [state, action, pending] = useActionState(assignTrip, {})
  if (!canEdit) return null
  return (
    <form action={action} className="flex flex-wrap items-center gap-2">
      <input type="hidden" name="id" value={id} />
      <select aria-label="Trip group" name="group" className="h-8 max-w-56 rounded-md border border-input bg-background px-2 text-sm" required defaultValue="">
        <option disabled value="">Choose trip group</option>
        <option value="new">Create a new trip</option>
        {groups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
      </select>
      <Button size="sm" type="submit" disabled={pending}>Save</Button>
      {state.error && <span role="alert" className="text-xs text-destructive">{state.error}</span>}
    </form>
  )
}
