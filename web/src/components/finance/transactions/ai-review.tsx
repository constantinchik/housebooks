"use client"

import { useEffect, useTransition } from "react"
import { useRouter } from "next/navigation"
import { CircleAlert, LoaderCircle, Sparkles } from "lucide-react"
import { askAi, createRule, renameMerchant, retypeTransaction } from "@/app/transactions/[id]/actions"
import { IfCanEdit } from "@/components/finance/can-edit"
import { CardHeading } from "@/components/finance/card-heading"
import { TypeLabel, TypeMark } from "@/components/finance/marks"
import { iconOnPhones } from "@/components/finance/page-heading"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { useCategories } from "@/components/finance/category-marks"
import { UNCATEGORIZED, bucketOf, isSpendingKind, sameType, type TypeChoice } from "@/lib/finance/categories"
import type { HeldBy, Review, RulePlan } from "@/lib/finance/transaction-review"
import { useTransactionEdits } from "./transaction-edits"

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`

/** Asks the AI for a name and a category. What it may change shows as a skeleton until the answer is there. */
export function AskAiButton({ id, review }: { id: string; review?: Review }) {
  const { notify } = useTransactionEdits()
  const [starting, start] = useTransition()
  const busy = starting || review?.state === "queued"
  return (
    <IfCanEdit>
      <Button size="sm" variant="outline" className={iconOnPhones} disabled={busy} onClick={() => start(async () => { const { error } = await askAi(id); if (error) notify({ text: error, error: true }) })}>
        {busy ? <LoaderCircle className="animate-spin motion-reduce:animate-none" aria-hidden /> : <Sparkles aria-hidden />}
        <span className="max-sm:sr-only">{busy ? "Asking…" : "Ask AI"}</span>
      </Button>
    </IfCanEdit>
  )
}

/** Keeps the page current while an answer is on its way. */
export function LiveReview() {
  const router = useRouter()
  useEffect(() => {
    const timer = setInterval(() => { if (document.visibilityState === "visible") router.refresh() }, 1500)
    return () => clearInterval(timer)
  }, [router])
  return null
}

function TypeName({ type }: { type: TypeChoice }) {
  return <span className="inline-flex items-center gap-1.5 align-bottom font-medium"><TypeMark {...type} />{type.kind === "spending" && !type.category ? "Needs review" : <TypeLabel {...type} />}</span>
}

const NAME_HELD: Partial<Record<NonNullable<HeldBy>, string>> = { you: "You named it yourself, so nothing changed.", checked: "Its name was corrected by hand, so nothing changed." }
const TYPE_HELD: Partial<Record<NonNullable<HeldBy>, string>> = { you: "You chose the category yourself, so nothing changed.", rule: "One of your rules decides this, so nothing changed.", import: "The import recognized what this is, so nothing changed." }

/** One answer: the value, what became of it, and why. */
function Answer({ label, value, note, why, use }: { label: string; value: React.ReactNode; note?: React.ReactNode; why: string; use?: { label: string; run: () => Promise<{ error?: string }> } }) {
  const { notify } = useTransactionEdits()
  const [saving, save] = useTransition()
  return (
    <div className="grid gap-x-4 gap-y-1 sm:grid-cols-[8rem_minmax(0,1fr)]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="grid min-w-0 justify-items-start gap-1">
        <span className="flex flex-wrap items-baseline gap-x-2 wrap-anywhere"><span className="font-medium">{value}</span>{note ? <span className="text-xs text-muted-foreground">{note}</span> : null}</span>
        {why ? <span className="wrap-anywhere text-muted-foreground">{why}</span> : null}
        {use ? (
          <IfCanEdit>
            <Button size="sm" variant="outline" className="mt-1" disabled={saving} onClick={() => save(async () => { const { error } = await use.run(); if (error) notify({ text: error, error: true }) })}>{saving ? "Saving…" : use.label}</Button>
          </IfCanEdit>
        ) : null}
      </dd>
    </div>
  )
}

function Waiting() {
  return (
    <div role="status" className="grid gap-4">
      <span className="sr-only">The AI is looking at this transaction</span>
      {["Name", "Category"].map((label) => (
        <div key={label} className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-[8rem_minmax(0,1fr)]">
          <span className="text-muted-foreground">{label}</span>
          <span className="grid gap-2"><Skeleton className="h-5 w-40 max-w-full" /><Skeleton className="h-4 w-full max-w-sm" /></span>
        </div>
      ))}
    </div>
  )
}

/** Why the AI chose this name and category, and one click to make it a rule. */
export function ReviewCard({ id, review, when, row, rule }: {
  id: string
  review: Review
  /** When it answered, in the person's words. */
  when: string
  row: TypeChoice & { name: string; ownName: boolean }
  /** The rule on offer: the type the transaction has now, or the AI's guess while it has none. */
  rule?: { type: TypeChoice; plan: RulePlan }
}) {
  const result = review.result
  const { typeLabel, past } = useCategories()
  return (
    <Card>
      <CardHeading title="Why this name and category" action={review.state === "queued" ? null : <span className="inline-block text-xs text-muted-foreground first-letter:uppercase">{when}</span>} />
      <CardContent className="grid gap-4 text-sm">
        {review.state === "queued" ? <Waiting /> : null}
        {review.state === "failed" ? <p role="alert" className="flex items-start gap-2"><CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />{review.error ?? "The AI had a problem. Try again"}</p> : null}
        {result ? (
          <dl className="grid gap-4">
            <Answer
              label="Name" why={result.name.why} value={result.name.value ?? "No clear name"}
              note={result.name.outcome === "changed" ? `was ${result.name.before ? `“${result.name.before}”` : "the statement text"}` : result.name.outcome === "same" ? "as before"
                : result.name.outcome === "suggested" && result.name.value !== row.name ? NAME_HELD[result.name.held ?? "you"] : undefined}
              use={result.name.outcome === "suggested" && result.name.value && result.name.value !== row.name ? { label: "Use this name", run: () => renameMerchant(id, result.name.value!, row.ownName) } : undefined}
            />
            <Answer
              label="Category" why={result.type.why} value={<TypeName type={result.type} />}
              note={result.type.outcome === "changed" ? <>was {isSpendingKind(result.type.before.kind) && bucketOf(result.type.before.category) === UNCATEGORIZED ? "not sorted" : typeLabel(result.type.before)}</> : result.type.outcome === "same" ? "as before"
                : sameType(result.type, row) ? undefined : result.type.held ? TYPE_HELD[result.type.held] : "A guess, so nothing changed."}
              use={result.type.outcome === "suggested" && !sameType(result.type, row) && (!result.type.category || past(result.type.category)) ? { label: `Use ${typeLabel(result.type)}`, run: () => retypeTransaction(id, { kind: result.type.kind, category: result.type.category }) } : undefined}
            />
          </dl>
        ) : null}
        {result && rule ? <RuleOffer id={id} name={row.name} why={sameType(result.type, rule.type) ? result.type.why : ""} {...rule} /> : null}
      </CardContent>
    </Card>
  )
}

function RuleOffer({ id, name, why, type, plan }: { id: string; name: string; why: string; type: TypeChoice; plan: RulePlan }) {
  const { typeLabel } = useCategories()
  const { notify } = useTransactionEdits()
  const [saving, save] = useTransition()
  if (plan.mode === "exists") return null // the Rules card shows it
  const current = plan.current ? typeLabel({ kind: plan.current.kind ?? "spending", category: plan.current.category ?? null }) : ""
  const effect = [
    plan.mode === "replace" ? `Replaces your rule that says ${current}.` : plan.mode === "first" ? `Goes before your broader rule that says ${current}.` : "",
    plan.changes ? `Also changes ${plural(plan.changes, "other transaction")}, but none you sorted by hand.` : "",
    "Future imports follow it.",
  ].filter(Boolean).join(" ")
  const create = () => save(async () => {
    const done = await createRule(id, type, why, plan.sha256)
    notify(done.error ? { text: done.error, error: true } : { text: `Rule saved: ${name} is ${typeLabel(type)}${done.changed ? `. ${plural(done.changed, "transaction")} changed` : ""}` })
  })
  return (
    <IfCanEdit>
      <section aria-label="Make it a rule" className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
        <div className="min-w-0 flex-1 basis-56">
          <p className="wrap-anywhere">Always sort {name} as <TypeName type={type} />?</p>
          <p className="mt-0.5 text-xs text-muted-foreground">{effect}</p>
        </div>
        <Button size="sm" disabled={saving} onClick={create}>{saving ? "Saving…" : plan.mode === "replace" ? "Replace rule" : "Create rule"}</Button>
      </section>
    </IfCanEdit>
  )
}
