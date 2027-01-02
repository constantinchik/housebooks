"use client"

import { useActionState, useEffect, useRef, useState } from "react"
import { Search } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useCanEdit } from "@/components/finance/can-edit"
import { BrandMark } from "@/components/finance/brand-mark"
import { AccountMark, accountLabel } from "@/components/finance/entity"
import { iconOnPhones } from "@/components/finance/page-heading"
import { otherCode } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import type { ChargeOption } from "@/lib/finance/purchases"
import { cn } from "@/lib/utils"
import { attachReceipt, findCharges } from "./actions"

/** Pick the charge a receipt belongs to when nothing matched it. */
export function FindCharge({ recordId, receipt, quiet = false }: { recordId: string; receipt: string; /** One of many in a list: no border, so the rows lead. */ quiet?: boolean }) {
  const canEdit = useCanEdit()
  const [open, setOpen] = useState(false)
  if (!canEdit) return null
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant={quiet ? "ghost" : "outline"} size="sm" className={cn(iconOnPhones, quiet && "text-link hover:text-link")}><Search aria-hidden /><span className="max-sm:sr-only">Find charge</span></Button>
      </DialogTrigger>
      <DialogContent
        className="grid-rows-[auto_auto_minmax(0,1fr)_auto] overflow-hidden sm:max-w-xl"
        onOpenAutoFocus={(event) => {
          // Type straight away with a keyboard; on a phone the suggestions stay visible until the field is tapped.
          event.preventDefault()
          const dialog = event.currentTarget as HTMLElement
          const field = window.matchMedia("(pointer: fine)").matches ? dialog.querySelector<HTMLElement>("input[type=search]") : null
          ;(field ?? dialog).focus({ preventScroll: true })
        }}
      >
        <DialogHeader>
          <DialogTitle>Find the charge</DialogTitle>
          <DialogDescription>{receipt}</DialogDescription>
        </DialogHeader>
        <Picker recordId={recordId} close={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}

function Picker({ recordId, close }: { recordId: string; close: () => void }) {
  const [query, setQuery] = useState("")
  const [found, setFound] = useState<{ query: string; charges: ChargeOption[]; error?: string } | null>(null)
  const [chosen, setChosen] = useState<string | null>(null)
  const latest = useRef("")
  const [state, action, pending] = useActionState(attachReceipt, {})
  const searching = found?.query !== query

  useEffect(() => {
    latest.current = query
    const timer = setTimeout(async () => {
      const result = await findCharges(recordId, query).catch(() => ({ charges: [], error: "Search failed; try again." }))
      if (latest.current !== query) return // a newer search is on its way
      setFound({ query, ...result })
      setChosen((id) => result.charges.some((charge) => charge.id === id) ? id : null)
    }, query ? 200 : 0)
    return () => clearTimeout(timer)
  }, [recordId, query])

  return (
    <>
      <div className="relative">
        <Search aria-hidden className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" />
        <Input type="search" className="pl-9" aria-label="Search charges" placeholder="Name, ID, amount or date" autoComplete="off"
          maxLength={120} value={query} onChange={(event) => setQuery(event.target.value)} />
      </div>
      <form id="attach-receipt" action={action} className="-mx-2 h-[min(26rem,50dvh)] min-h-0 overflow-y-auto px-2" aria-busy={searching}>
        <input type="hidden" name="record" value={recordId} />
        {found?.error ? <p role="alert" className="py-6 text-center text-sm text-destructive">{found.error}</p>
          : !found ? <p className="py-6 text-center text-sm text-muted-foreground">Searching…</p>
          : found.charges.length === 0 ? <p className="py-6 text-center text-sm text-muted-foreground">No charges match “{found.query}”.</p>
          : (
            <fieldset>
              <legend className="pb-1 text-xs text-muted-foreground">{found.query ? "Best matches" : "Closest by amount and date"}</legend>
              <div className="divide-y divide-border">
                {found.charges.map((charge) => (
                  <label key={charge.id} className="flex cursor-pointer items-center gap-3 px-2 py-2.5 hover:bg-muted/50 has-checked:bg-accent has-focus-visible:ring-2 has-focus-visible:ring-ring has-focus-visible:ring-inset">
                    <input type="radio" name="transaction" value={charge.id} checked={chosen === charge.id} onChange={() => setChosen(charge.id)} className="size-4 shrink-0 accent-primary" />
                    <AccountMark id={charge.accountId} institution={charge.institution} presentation={charge.presentation} />
                    <span className="min-w-0 flex-1">
                      <span className="flex items-start gap-1.5 text-sm font-medium"><BrandMark name={charge.name} text={charge.description} type={charge} className="size-5" /><span className="min-w-0 wrap-anywhere">{charge.name}</span></span>
                      <span className="block text-xs text-muted-foreground wrap-anywhere">
                        {[charge.date, accountLabel(charge.account, charge.presentation), charge.id, charge.hasReceipt && "Has a receipt"].filter(Boolean).join(" · ")}
                      </span>
                    </span>
                    <span className="shrink-0 text-right font-mono text-sm tabular-nums">{formatCents(charge.amount, charge.currency)}{otherCode(charge.currency)}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          )}
      </form>
      <DialogFooter>
        {state.error && <p role="alert" className="w-full text-sm text-destructive">{state.error}</p>}
        <Button type="button" variant="outline" onClick={close}>Cancel</Button>
        <Button type="submit" form="attach-receipt" disabled={!chosen || pending}>{pending ? "Linking…" : "Link receipt"}</Button>
      </DialogFooter>
    </>
  )
}
