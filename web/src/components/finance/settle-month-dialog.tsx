"use client"

import { useCanEdit } from "@/components/finance/can-edit"
import { useActionState, useState } from "react"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { addDays, shortDate } from "@/lib/finance/days"
import { settleStatementMonth, snoozeStatementMonth, type ActionResult } from "@/app/accounts/actions"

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

const SNOOZES = [{ days: 1, label: "1 day" }, { days: 3, label: "3 days" }, { days: 7, label: "1 week" }, { days: 14, label: "2 weeks" }] as const

type Month = { accountId: string; accountName: string; period: string; periodLabel: string }

/** Put off a statement that isn't out on its predicted day: its month is not overdue until the chosen one. */
function SnoozeMonthDialogInner({ accountId, accountName, period, periodLabel, today }: Month & { today: string }) {
  const [open, setOpen] = useState(false)
  const [choice, setChoice] = useState("7")
  const [state, action, pending] = useActionState<ActionResult, FormData>(async (previous, form) => {
    const result = await snoozeStatementMonth(previous, form)
    if (result.ok) setOpen(false)
    return result
  }, {})
  const option = "flex min-h-10 cursor-pointer items-center gap-2.5 rounded-md border px-3 text-sm has-checked:border-primary has-checked:bg-primary-soft"
  const radio = (value: string) => <input type="radio" name="choice" value={value} checked={choice === value} onChange={() => setChoice(value)} className="accent-primary" />
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="h-8 px-2.5 text-xs">
          Snooze<span className="sr-only"> {accountName} {periodLabel}</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Snooze {periodLabel}</DialogTitle>
          <DialogDescription>
            For when the {accountName} statement isn’t out yet. It won’t show as overdue until the day you pick.
          </DialogDescription>
        </DialogHeader>
        <form action={action} className="grid gap-3">
          <input type="hidden" name="account_id" value={accountId} />
          <input type="hidden" name="period" value={period} />
          {choice === "date" ? null : <input type="hidden" name="until" value={addDays(today, Number(choice))} />}
          <fieldset className="grid gap-2">
            <legend className="sr-only">How long to snooze</legend>
            {SNOOZES.map(({ days, label }) => (
              <label key={days} className={option}>
                {radio(String(days))}
                {label}
                <span className="ml-auto text-muted-foreground">{shortDate(addDays(today, days))}</span>
              </label>
            ))}
            <label className={option}>{radio("date")}Another day</label>
          </fieldset>
          {choice === "date" ? (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor={`snooze-until-${accountId}-${period}`}>Until</Label>
              <Input id={`snooze-until-${accountId}-${period}`} name="until" type="date" required min={addDays(today, 1)} max={addDays(today, 365)} className="max-w-full px-2" />
            </div>
          ) : null}
          {state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Snooze"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** End a snooze after a confirmation. Hidden while viewing someone who shared view-only access. */
export function UnsnoozeMonthButton({ accountId, accountName, period, periodLabel }: Month) {
  if (!useCanEdit()) return null
  return (
    <ConfirmAction
      action={snoozeStatementMonth}
      fields={{ account_id: accountId, period, remove: "1" }}
      title={`Unsnooze ${periodLabel}?`}
      confirm="Unsnooze"
      cancel="Keep it snoozed"
      trigger={<Button variant="outline" size="sm" className="h-8 px-2.5 text-xs">Unsnooze<span className="sr-only"> {accountName} {periodLabel}</span></Button>}
    >
      {accountName} for {periodLabel} goes back to its predicted day, and shows as overdue if that has passed.
    </ConfirmAction>
  )
}

/** What to do about an overdue month: wait for it, or settle it without a statement. */
export function OverdueActions({ today, ...month }: Month & { today: string }) {
  if (!useCanEdit()) return null
  return (
    <span className="flex shrink-0 gap-1.5">
      <SnoozeMonthDialogInner {...month} today={today} />
      <SettleMonthDialogInner {...month} />
    </span>
  )
}

/** Hidden while viewing someone who shared view-only access. */
export function UnsettleMonthButton(props: Parameters<typeof UnsettleMonthButtonInner>[0]) {
  return useCanEdit() ? <UnsettleMonthButtonInner {...props} /> : null
}
