"use client"

import { useCanEdit } from "@/components/finance/can-edit"
import { useActionState, useState } from "react"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { settleStatementMonth, type ActionResult } from "@/app/accounts/actions"

const REASONS = [
  { value: "no_activity", label: "No activity that month, so no statement was issued" },
  { value: "empty_statement", label: "Empty statement, with no transactions to import" },
  { value: "unavailable", label: "There was a statement, but I can't get it" },
  { value: "other", label: "Something else" },
] as const

/** Settle a missing statement month: it stops counting as missing, with the reason kept. */
function SettleMonthDialogInner({ accountId, accountName, period, periodLabel }: { accountId: string; accountName: string; period: string; periodLabel: string }) {
  const [open, setOpen] = useState(false)
  const [reason, setReason] = useState<string>("no_activity")
  const [state, action, pending] = useActionState<ActionResult, FormData>(async (previous, form) => {
    if (form.get("reason") === "empty_statement") {
      form.set("reason", "other")
      if (!String(form.get("note") ?? "").trim()) form.set("note", "Empty statement; no transactions to import.")
    }
    const result = await settleStatementMonth(previous, form)
    if (result.ok) setOpen(false)
    return result
  }, {})
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="h-8 px-2.5 text-xs">
          Settle<span className="sr-only"> {accountName} {periodLabel}</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Settle {periodLabel}</DialogTitle>
          <DialogDescription>
            Settle {accountName} for {periodLabel} when there is no statement to add, or it has no transactions to import. You can add a statement later or unsettle the month.
          </DialogDescription>
        </DialogHeader>
        <form action={action} className="grid gap-3">
          <input type="hidden" name="account_id" value={accountId} />
          <input type="hidden" name="period" value={period} />
          <fieldset className="grid gap-2">
            <legend className="sr-only">Why this month can be settled</legend>
            {REASONS.map((option) => (
              <label key={option.value} className="flex min-h-10 cursor-pointer items-center gap-2.5 rounded-md border px-3 text-sm has-checked:border-primary has-checked:bg-primary-soft">
                <input type="radio" name="reason" value={option.value} checked={reason === option.value} onChange={() => setReason(option.value)} className="accent-primary" />
                {option.label}
              </label>
            ))}
          </fieldset>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor={`settle-note-${accountId}-${period}`}>Note{reason === "other" ? "" : " (optional)"}</Label>
            <Input id={`settle-note-${accountId}-${period}`} name="note" maxLength={200} required={reason === "other"} placeholder={reason === "other" ? "Why there's no statement" : ""} />
          </div>
          {state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Settle"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Un-settle a month after a confirmation, so it is expected (and overdue once closed) again. */
function UnsettleMonthButtonInner({ accountId, accountName, period, periodLabel }: { accountId: string; accountName: string; period: string; periodLabel: string }) {
  return (
    <ConfirmAction
      action={settleStatementMonth}
      fields={{ account_id: accountId, period, remove: "1" }}
      title={`Unsettle ${periodLabel}?`}
      confirm="Unsettle"
      cancel="Keep it settled"
      trigger={<Button variant="outline" size="sm" className="h-8 px-2.5 text-xs">Unsettle<span className="sr-only"> {accountName} {periodLabel}</span></Button>}
    >
      {accountName} will expect a statement for {periodLabel} again, and shows as overdue if it should have closed by now. The reason it was settled is removed.
    </ConfirmAction>
  )
}

/** Hidden while viewing someone who shared view-only access. */
export function SettleMonthDialog(props: Parameters<typeof SettleMonthDialogInner>[0]) {
  return useCanEdit() ? <SettleMonthDialogInner {...props} /> : null
}

/** Hidden while viewing someone who shared view-only access. */
export function UnsettleMonthButton(props: Parameters<typeof UnsettleMonthButtonInner>[0]) {
  return useCanEdit() ? <UnsettleMonthButtonInner {...props} /> : null
}
