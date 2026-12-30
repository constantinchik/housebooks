"use client"

import { useEffect, useState, useTransition } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Check as CheckIcon, ChevronRight, LoaderCircle, Sparkles, X } from "lucide-react"
import { acceptCheck, closeCheck, continueCheck, keepCheck, startCheck } from "@/app/settings/rules/check/actions"
import { selectField } from "@/components/finance/action-dialogs"
import { BrandMark } from "@/components/finance/brand-mark"
import { CategoryName, CategoryTile, useCategories } from "@/components/finance/category-marks"
import { ShowMore } from "@/components/finance/show-more"
import { Tip } from "@/components/finance/tip"
import { useTransactionEdits } from "@/components/finance/transactions/transaction-edits"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { UNCATEGORIZED, spendingOn } from "@/lib/finance/categories"
import { formatCents } from "@/lib/finance/money"
import { dayHeading } from "@/lib/finance/view"
import { Field } from "./form-bits"

export type CheckRow = { id: string; date: string; description: string; amount_minor: number; currency: string; category: string | null; by_hand: boolean }
export type CheckItem = { key: string; /** The AI says it belongs, it stays, or it wasn't asked. */ state: "move" | "stay" | "unasked"; sure: boolean; why: string | null; rows: CheckRow[]; name?: string }
export type Check = { id: number; category: string; from: string[]; state: "queued" | "ready" | "failed"; error: string | null; merchants: number; waiting: number; moved: number; items: CheckItem[] }

export const checkHref = (category: string) => `/settings/rules/check?category=${category}`

const many = (n: number, word: string) => `${n.toLocaleString("en-CA")} ${word}${n === 1 ? "" : "s"}`

export function CheckStart({ category: initial, counts, ai }: { category?: string; counts: Record<string, { merchants: number; transactions: number }>; ai: boolean }) {
  const { buckets, list, name } = useCategories()
  const [category, setCategory] = useState(initial ?? "")
  const [from, setFrom] = useState<string[]>([])
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  const sources = buckets.filter((b) => b !== category && counts[b]?.transactions)
  const chosen = from.filter((b) => sources.includes(b))
  const transactions = chosen.reduce((sum, b) => sum + counts[b].transactions, 0)
  return (
    <form className="grid max-w-2xl gap-5" onSubmit={(event) => { event.preventDefault(); start(async () => setError((await startCheck(category, chosen)).error)) }}>
      <Field id="check-category" label="Which category could they belong in?">
        <select id="check-category" className={selectField} value={category} required onChange={(event) => setCategory(event.target.value)}><option value="">Choose…</option>{list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
      </Field>
      <fieldset>
        <legend className="mb-2 text-sm font-medium">Where to look</legend>
        <ul className="divide-y rounded-lg border">
          {sources.map((b) => (
            <li key={b}><label className="flex min-h-11 cursor-pointer items-center gap-3 px-3 py-2 hover:bg-muted">
              <Checkbox checked={from.includes(b)} onCheckedChange={(on) => setFrom(on === true ? [...from, b] : from.filter((x) => x !== b))} />
              <CategoryTile bucket={b} />
              <span className="min-w-0 flex-1 text-sm wrap-anywhere">{name(b)}</span>
              <span className="shrink-0 text-right text-xs text-muted-foreground tabular-nums">{many(counts[b].transactions, "transaction")}</span>
            </label></li>
          ))}
        </ul>
      </fieldset>
      <p className="text-sm text-muted-foreground">{ai ? "The AI looks at each merchant once and only says whether it belongs here. Nothing moves until you accept it." : "AI is off for you, so you get the merchants as a list to pick from."}</p>
      {error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null}
      <div><Button type="submit" disabled={pending || !category || !chosen.length}>{ai ? <Sparkles aria-hidden /> : null}{pending ? "Starting…" : transactions ? `Check ${many(transactions, "transaction")}` : "Check"}</Button></div>
    </form>
  )
}

/** Waiting for the AI, or what stopped it. The answers so far are kept. */
export function CheckProgress({ check }: { check: Check }) {
  const router = useRouter()
  const [pending, start] = useTransition()
  const [error, setError] = useState<string>()
  const running = check.state === "queued"
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => { if (document.visibilityState === "visible") router.refresh() }, 2000)
    return () => clearInterval(timer)
  }, [router, running])
  const done = check.merchants - check.waiting
  return (
    <div className="grid max-w-2xl gap-4 rounded-lg border p-4 text-sm">
      <p role="status" className="flex items-center gap-2 font-medium">{running ? <LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" aria-hidden /> : null}{running ? "The AI is looking through them" : `${check.error ?? "The AI had a problem"}.`}</p>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-label="Merchants checked" aria-valuemin={0} aria-valuemax={check.merchants} aria-valuenow={done}><div className="h-full rounded-full bg-primary" style={{ width: `${(done / Math.max(1, check.merchants)) * 100}%` }} /></div>
      <p className="text-muted-foreground">{done} of {many(check.merchants, "merchant")}.{running ? " You can leave this page; it goes on by itself." : ""}</p>
      {error ? <p role="alert" className="text-destructive">{error}</p> : null}
      <div className="flex gap-2">
        {running ? null : <Button size="sm" disabled={pending} onClick={() => start(async () => setError((await continueCheck()).error))}>Go on</Button>}
        <Button size="sm" variant="outline" disabled={pending} onClick={() => start(async () => { await closeCheck(); router.push("/settings/rules") })}>Stop</Button>
      </div>
    </div>
  )
}

function Merchant({ item, target }: { item: CheckItem; target: string }) {
  const { name } = useCategories()
  const { notify } = useTransactionEdits()
  const [open, setOpen] = useState(false)
  const [picked, setPicked] = useState<string[]>([])
  const [pending, start] = useTransition()
  const label = item.name ?? item.key
  const automatic = item.rows.filter((r) => !r.by_hand), byHand = item.rows.filter((r) => r.by_hand)
  const from = [...new Set(item.rows.map((r) => r.category ?? UNCATEGORIZED))].map(name).join(", ")
  const run = (work: () => Promise<{ error?: string; count?: number }>, done?: (count: number) => string) => start(async () => {
    const result = await work()
    if (result.error) notify({ text: result.error, error: true })
    else if (done) notify({ text: done(result.count ?? 0) })
  })
  // Everything by hand: the rule stays as it is, and just these move.
  const move = () => automatic.length
    ? run(() => acceptCheck([item.key]), (n) => `${label} is ${name(target)} from now on. ${many(n, "transaction")} moved`)
    : run(() => acceptCheck([item.key], byHand.map((r) => r.id)), (n) => `${many(n, "transaction")} moved to ${name(target)}`)
  const rows = (list: CheckRow[]) => list.map((r) => (
    <li key={r.id}><label className="flex min-h-9 cursor-pointer items-center gap-3 py-1 text-sm">
      <Checkbox checked={picked.includes(r.id)} onCheckedChange={(on) => setPicked(on === true ? [...picked, r.id] : picked.filter((x) => x !== r.id))} aria-label={`${dayHeading(r.date)}, ${formatCents(r.amount_minor, r.currency)}`} />
      <span className="w-24 shrink-0 text-right font-mono tabular-nums">{formatCents(r.amount_minor, r.currency)}</span>
      <span className="min-w-0 text-muted-foreground wrap-anywhere">{dayHeading(r.date)} · <CategoryName bucket={r.category ?? UNCATEGORIZED} /></span>
    </label></li>
  ))
  return (
    <li className="px-3 py-3" aria-busy={pending}>
      <div className="flex items-start gap-3">
        <BrandMark name={label} text={item.rows[0].description} type={spendingOn(item.rows[0].category ?? UNCATEGORIZED)} className="size-9" />
        <div className="min-w-0 flex-1">
          <div className="text-sm font-medium wrap-anywhere">{label}</div>
          <div className="text-xs text-muted-foreground wrap-anywhere">in {from}{item.why ? ` · ${item.why}` : ""}{item.state === "move" && !item.sure ? " Not sure." : ""}</div>
          <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="mt-1 inline-flex min-h-7 items-center gap-1 text-xs text-link hover:underline"><ChevronRight className={`size-3.5 ${open ? "rotate-90" : ""}`} aria-hidden />{many(item.rows.length, "transaction")}{byHand.length && automatic.length ? `, ${byHand.length} sorted by hand` : ""}</button>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <Tip label={automatic.length ? `All from this merchant, now and later${byHand.length ? "; what you sorted by hand stays" : ""}` : "Only these; no rule changes"}><Button size="sm" variant={item.state === "move" ? "default" : "outline"} disabled={pending} onClick={move} aria-label={`Move ${label} to ${name(target)}`}><CheckIcon aria-hidden />{pending ? "Moving…" : "Move"}</Button></Tip>
          {item.state === "move" ? <Tip label="Leave it where it is"><Button size="icon" variant="ghost" className="size-9 text-muted-foreground" disabled={pending} onClick={() => run(() => keepCheck([item.key]))} aria-label={`Leave ${label} where it is`}><X aria-hidden /></Button></Tip> : null}
        </div>
      </div>
      {open ? (
        <div className="mt-2 sm:pl-12">
          <ul>{rows(automatic)}</ul>
          {byHand.length ? <><p className="mt-2 text-xs font-medium text-muted-foreground">Sorted by hand</p><ul>{rows(byHand)}</ul></> : null}
          <Button size="sm" variant="outline" className="mt-2" disabled={pending || !picked.length} onClick={() => run(() => acceptCheck([item.key], picked), (n) => `${many(n, "transaction")} moved to ${name(target)}`)}>Move only {picked.length ? many(picked.length, "selected transaction") : "selected"}</Button>
        </div>
      ) : null}
    </li>
  )
}

export function CheckReview({ check }: { check: Check }) {
  const router = useRouter()
  const { name, slug } = useCategories()
  const { notify } = useTransactionEdits()
  const [pending, start] = useTransition()
  const allByHand = (i: CheckItem) => i.rows.every((r) => r.by_hand)
  const suggested = check.items.filter((i) => i.state === "move" && !allByHand(i))
  const hand = check.items.filter((i) => i.state === "move" && allByHand(i))
  const stay = check.items.filter((i) => i.state === "stay"), unasked = check.items.filter((i) => i.state === "unasked")
  const list = "divide-y rounded-lg border"
  const rows = (items: CheckItem[]) => items.map((i) => <Merchant key={i.key} item={i} target={check.category} />)
  const folded = (title: string, items: CheckItem[], open = false) => items.length ? (
    <details open={open}><summary className="cursor-pointer text-sm font-semibold">{title} <span className="font-mono font-normal text-muted-foreground">{items.length}</span></summary><ShowMore as="ul" visible={20} className={`${list} mt-2`}>{rows(items)}</ShowMore></details>
  ) : null
  const all = () => start(async () => {
    const result = await acceptCheck(suggested.map((i) => i.key))
    notify(result.error ? { text: result.error, error: true } : { text: `${many(result.count ?? 0, "transaction")} moved to ${name(check.category)}` })
  })
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      <section>
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <h3 className="text-sm font-semibold">Belong in {name(check.category)} <span className="font-mono font-normal text-muted-foreground">{suggested.length}</span></h3>
          {suggested.length > 1 ? <Button size="sm" variant="outline" className="ml-auto" disabled={pending} onClick={all}>{pending ? "Moving…" : `Move all ${suggested.length}`}</Button> : null}
        </div>
        {suggested.length ? <ul className={list}>{rows(suggested)}</ul>
          : <p className="rounded-lg border border-dashed px-3 py-6 text-center text-sm text-muted-foreground">{check.moved ? "All done here." : unasked.length && !stay.length ? "Pick from the list below." : "Nothing the AI would move by itself."}</p>}
        {suggested.length ? <p className="mt-2 text-xs text-muted-foreground">Moving a merchant takes all its transactions along, except those sorted by hand, and updates its rule. Open its transactions to move only some.</p> : null}
      </section>
      {folded("Would fit, but you sorted them by hand", hand, true)}
      {folded("Not sent to the AI", unasked, !suggested.length && !stay.length)}
      {folded("Stay where they are", stay)}
      <div className="flex gap-2">
        <Button variant="outline" disabled={pending} onClick={() => start(async () => { await closeCheck(); router.push("/settings/rules") })}>Finish</Button>
        <Button variant="ghost" asChild><Link href={`/transactions?category=${slug(check.category)}`}>See {name(check.category)}</Link></Button>
      </div>
    </div>
  )
}
