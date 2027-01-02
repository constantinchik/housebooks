"use client"

import { Tip } from "@/components/finance/tip"
import { useCanEdit } from "@/components/finance/can-edit"
import { useActionState, useState } from "react"
import { Plus, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { saveCreditLimit, type ActionResult } from "@/app/accounts/actions"
import type { CreditLimit } from "@/lib/finance/entities"
import { formatCents } from "@/lib/finance/money"

function useSave(close: () => void) {
  return useActionState<ActionResult, FormData>(async (previous, form) => {
    const result = await saveCreditLimit(previous, form)
    if (result.ok && form.get("remove") !== "1") close()
    return result
  }, {})
}

/** Add a card's credit limit, or remove an earlier one. Each limit applies from its date on, so earlier statements keep the limit they had. */
function CreditLimitDialogInner({ accountId, currency, name, history, today, className }: { accountId: string; currency: string; name: string; history: CreditLimit[]; today: string; className?: string }) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useSave(() => setOpen(false))
  const current = history.at(-1)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Tip label={`Add ${name} credit limit`}><Button variant="ghost" size="icon-sm" className={className}>
          <Plus aria-hidden />
          <span className="sr-only">Add credit limit for {name}</span>
        </Button></Tip>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{name} credit limit</DialogTitle>
          <DialogDescription>
            A limit applies from its date on, so a raise or cut doesn&apos;t change earlier months. The card counts toward your credit line from its first limit&apos;s date, so set that to when you got the card.
          </DialogDescription>
        </DialogHeader>
        <form action={action} className="grid grid-cols-2 gap-3">
          <input type="hidden" name="account_id" value={accountId} />
          <div className="col-span-2 flex flex-col gap-1.5 sm:col-span-1">
            <Label htmlFor="cl-limit">Limit ({currency})</Label>
            <Input id="cl-limit" name="limit" inputMode="decimal" defaultValue={current ? String(current.limit / 100) : ""} required />
          </div>
          <div className="col-span-2 flex flex-col gap-1.5 sm:col-span-1">
            <Label htmlFor="cl-from">Since</Label>
            <Input id="cl-from" name="effective_from" type="date" defaultValue={today} required />
          </div>
          <div className="col-span-2">{state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}</div>
          <DialogFooter className="col-span-2">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
          </DialogFooter>
        </form>
        {history.length ? (
          <div className="border-t pt-3">
            <p className="mb-2 text-xs font-medium text-muted-foreground">History</p>
            <ul className="space-y-1">
              {[...history].reverse().map((entry) => (
                <li key={entry.effectiveFrom} className="flex items-center justify-between gap-3 text-sm">
                  <span className="font-mono tabular-nums">{formatCents(entry.limit, currency)}</span>
                  <span className="text-xs text-muted-foreground">since {entry.effectiveFrom}</span>
                  <form action={action} className="ml-auto">
                    <input type="hidden" name="account_id" value={accountId} />
                    <input type="hidden" name="effective_from" value={entry.effectiveFrom} />
                    <input type="hidden" name="remove" value="1" />
                    <Tip label={`Remove the limit set ${entry.effectiveFrom}`}><Button type="submit" variant="ghost" size="sm" className="h-8 px-2" disabled={pending}>
                      <Trash2 aria-hidden />
                      <span className="sr-only">Remove the limit set {entry.effectiveFrom}</span>
                    </Button></Tip>
                  </form>
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  )
}

/** Hidden while viewing someone who shared view-only access. */
export function CreditLimitDialog(props: Parameters<typeof CreditLimitDialogInner>[0]) {
  return useCanEdit() ? <CreditLimitDialogInner {...props} /> : null
}
