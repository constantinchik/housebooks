"use client"

import { useActionState, useState } from "react"
import { PencilLine } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { saveBalance, type ActionResult } from "@/app/accounts/actions"
import { selectField } from "@/components/finance/action-dialogs"
import { currencyName, isCoin } from "@/lib/finance/currencies"
import { useCanEdit } from "@/components/finance/can-edit"
import type { BalanceCurrency } from "@/lib/finance/networth"

/** Enter an account's balance, value, coins or debt on a date. Each date keeps its own, so history builds up. */
export function BalanceDialog({ accountId, name, currencies, current, owed = false, today }: {
  accountId: string; name: string; currencies: BalanceCurrency[]; current: Partial<Record<BalanceCurrency, number>>; owed?: boolean; today: string
}) {
  const canEdit = useCanEdit()
  const [open, setOpen] = useState(false)
  const [selected, setSelected] = useState(currencies[0])
  const amount = current[selected]
  const coin = isCoin(selected)
  const what = owed ? "Owed" : coin ? "Coins" : "Balance"
  const [state, action, pending] = useActionState<ActionResult, FormData>(async (previous, form) => {
    const result = await saveBalance(previous, form)
    if (result.ok) setOpen(false)
    return result
  }, {})
  if (!canEdit) return null
  return (
    <Dialog open={open} onOpenChange={(value) => { if (value) setSelected(currencies[0]); setOpen(value) }}>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className="max-sm:size-9 max-sm:px-0">
          <PencilLine aria-hidden />
          <span className="max-sm:sr-only">Update balance</span>
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{name} balance</DialogTitle>
          <DialogDescription>
            {owed ? "What you owe on that date. It lowers your net worth." : "What the account holds on that date."} Net Worth uses the latest one; earlier ones stay as history.
          </DialogDescription>
        </DialogHeader>
        <form action={action} className="grid grid-cols-2 gap-3">
          <input type="hidden" name="account_id" value={accountId} />
          {currencies.length > 1 ? (
            <div className="col-span-2 flex flex-col gap-1.5">
              <Label htmlFor="bal-currency">Currency</Label>
              <select id="bal-currency" name="currency" className={selectField} value={selected} onChange={(event) => setSelected(event.target.value as BalanceCurrency)}>
                {currencies.map((c) => <option key={c} value={c}>{c === "BTC" ? "Bitcoin" : c === "ETH" ? "Ethereum" : currencyName(c)}</option>)}
              </select>
            </div>
          ) : <input type="hidden" name="currency" value={selected} />}
          <div className="col-span-2 flex flex-col gap-1.5 sm:col-span-1">
            <Label htmlFor="bal-amount">{what} ({selected})</Label>
            <Input key={selected} id="bal-amount" name="amount" inputMode="decimal" defaultValue={amount === undefined ? "" : coin ? (amount / 1e8).toString() : (amount / 100).toFixed(2)} required />
          </div>
          <div className="col-span-2 flex flex-col gap-1.5 sm:col-span-1">
            <Label htmlFor="bal-as-of">As of</Label>
            <Input id="bal-as-of" name="as_of" type="date" defaultValue={today} required />
          </div>
          <div className="col-span-2">{state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}</div>
          <DialogFooter className="col-span-2">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
