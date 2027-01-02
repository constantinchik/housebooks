"use client"

import { useState, useTransition } from "react"
import { Trash2 } from "lucide-react"
import { previewRemoval, removeCategory, type Removal } from "@/app/admin/categories/actions"
import { selectField } from "@/components/finance/action-dialogs"
import { Tip } from "@/components/finance/tip"
import { AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import type { Category } from "@/lib/finance/categories"
import { otherCode } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import { containedText } from "@/lib/finance/rule-text"

const many = (n: number, word: string) => `${n.toLocaleString("en-CA")} ${word}${n === 1 ? "" : "s"}`

/** Says everything a removal touches before it happens. */
export function RemoveCategory({ category, others, className }: { category: Category; others: Category[]; className?: string }) {
  const [open, setOpen] = useState(false)
  const [removal, setRemoval] = useState<Removal>()
  const [moving, setMoving] = useState(false)
  const [target, setTarget] = useState("")
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  const show = (next: boolean) => {
    setOpen(next)
    if (!next) return
    setRemoval(undefined); setMoving(false); setTarget(""); setError(undefined)
    start(async () => {
      const found = await previewRemoval(category.id)
      setRemoval(found.removal); setError(found.error)
    })
  }
  const remove = () => start(async () => {
    const result = await removeCategory(category.id, removal!.seen, moving ? target : null)
    if (result.ok) setOpen(false)
    else setError(result.error)
  })
  const to = moving ? others.find((c) => c.id === target)?.name ?? "the other category" : undefined
  const line = "py-2 first:pt-0 last:pb-0"
  return (
    <AlertDialog open={open} onOpenChange={show}>
      <Tip label="Remove"><AlertDialogTrigger asChild><Button variant="ghost" size="icon" className={className} disabled={!others.length} aria-label={`Remove ${category.name}`}><Trash2 aria-hidden /></Button></AlertDialogTrigger></Tip>
      <AlertDialogContent className="max-h-[92dvh] overflow-y-auto">
        <AlertDialogHeader>
          <AlertDialogTitle className="wrap-anywhere">Remove {category.name}?</AlertDialogTitle>
          <AlertDialogDescription>No transaction is deleted, and totals stay the same. You can restore the category later.</AlertDialogDescription>
        </AlertDialogHeader>
        <fieldset className="grid gap-2.5 text-sm">
          <legend className="sr-only">What happens to its transactions</legend>
          <label className="flex cursor-pointer items-center gap-2"><input type="radio" name="what" checked={!moving} onChange={() => setMoving(false)} className="accent-primary" />Leave its transactions unsorted</label>
          <div className="flex flex-wrap items-center gap-2">
            <label className="flex cursor-pointer items-center gap-2"><input type="radio" name="what" checked={moving} onChange={() => setMoving(true)} className="accent-primary" />Move everything to</label>
            <select aria-label="Move to" value={target} onChange={(event) => { setTarget(event.target.value); setMoving(true) }} className={`${selectField} h-8 w-auto max-w-52`}>
              <option value="">Choose…</option>{others.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          </div>
        </fieldset>
        {removal ? (
          <ul className="divide-y rounded-lg border px-3 py-2.5 text-sm" aria-label="What changes">
            <li className={line}>
              <b className="font-medium">{many(removal.transactions, "transaction")}</b>{removal.transactions ? ` (${Object.entries(removal.totals).map(([currency, minor]) => `${formatCents(minor, currency)}${otherCode(currency)}`).join(", ")})` : ""} {to ? `${removal.transactions === 1 ? "moves" : "move"} to ${to}` : `${removal.transactions === 1 ? "loses its" : "lose their"} category`}
              {removal.by_hand ? <span className="block text-xs text-muted-foreground">{removal.by_hand === removal.transactions ? "All" : removal.by_hand.toLocaleString("en-CA")} sorted by hand</span> : null}
            </li>
            <li className={line}>
              {removal.rules.length ? (
                <details><summary className="cursor-pointer"><b className="font-medium">{many(removal.rules.length, "rule")}</b> {to ? `${removal.rules.length === 1 ? "sorts" : "sort"} into ${to} instead` : `${removal.rules.length === 1 ? "is" : "are"} deleted`}</summary>
                  <ul className="mt-1.5 max-h-40 overflow-y-auto text-xs text-muted-foreground">{removal.rules.map((rule, i) => <li key={i} className="py-0.5 wrap-anywhere">{rule.merchant ?? (containedText(rule.pattern ?? "") !== undefined ? `contains “${containedText(rule.pattern ?? "")}”` : rule.pattern)}</li>)}</ul>
                </details>
              ) : "No rules use it"}
            </li>
            {removal.waiting ? <li className={line}><b className="font-medium">{many(removal.waiting, "open question")}</b> or suggestions {to ? `offer ${to} instead` : "no longer offer it"}</li> : null}
            {removal.others.transactions || removal.others.rules ? <li className={line}>Others in the household: <b className="font-medium">{many(removal.others.transactions, "transaction")}, {many(removal.others.rules, "rule")}</b></li> : null}
            {!to && removal.transactions ? <li className={line}>Past months show this spending as Uncategorized</li> : null}
          </ul>
        ) : error ? null : <p className="text-sm text-muted-foreground" role="status">Counting what uses it…</p>}
        {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
        <AlertDialogFooter>
          <AlertDialogCancel type="button">Cancel</AlertDialogCancel>
          <Button variant="destructive" disabled={pending || !removal || (moving && !target)} onClick={remove}>{pending && removal ? "Removing…" : to && target ? "Move and remove" : "Remove category"}</Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
