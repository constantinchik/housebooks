import { ChevronDown, ChevronRight, CircleAlert, CircleCheck, Mail } from "lucide-react"
import Link from "next/link"
import { BrandMark } from "@/components/finance/brand-mark"
import { AccountMark } from "@/components/finance/entity"
import { CHARGE_STATUS } from "@/components/finance/marks"
import { ShowMore } from "@/components/finance/show-more"
import { Tip } from "@/components/finance/tip"
import { SHOPPING, TRAVEL, spendingOn } from "@/lib/finance/categories"
import type { groupOptions } from "@/lib/finance/groups"
import { homeCurrency, otherCode } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import { linePrice, type Match, type purchaseReview } from "@/lib/finance/purchases"
import { dayLabel } from "@/lib/finance/view"
import { cn } from "@/lib/utils"
import { FindCharge } from "./find-charge"
import { MatchButtons, TripForm } from "./review-form"

export type ReviewRecord = Awaited<ReturnType<typeof purchaseReview>>[number]
type Groups = Awaited<ReturnType<typeof groupOptions>>

const fullDate = (date: string) => `${dayLabel(date)}, ${date.slice(0, 4)}`
const money = (cents: number, currency: string | null) => currency ? `${formatCents(cents, currency)}${otherCode(currency)}` : (cents / 100).toFixed(2)
const nameOf = (record: ReviewRecord) => record.merchant ?? record.subject ?? "Email receipt"

/** The shop's name after its logo. */
function Shop({ record: { merchant, travel }, className, children }: { record: ReviewRecord; className?: string; children: React.ReactNode }) {
  return <span className={cn("flex min-w-0 items-start gap-2", className)}><BrandMark name={merchant} type={spendingOn(travel ? TRAVEL : SHOPPING)} className="size-5" /><span className="min-w-0 wrap-anywhere">{children}</span></span>
}

function EmailLink({ record }: { record: ReviewRecord }) {
  return record.email ? (
    <Tip label="Open email"><a href={record.email} target="_blank" rel="noreferrer" aria-label={`Open email from ${nameOf(record)}`} className="inline-flex size-8 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"><Mail className="size-4" aria-hidden /></a></Tip>
  ) : null
}

/** What was bought, each price right after its name so the two read together. */
function Lines({ record, className }: { record: ReviewRecord; className?: string }) {
  if (!record.lines.length) return null
  return (
    <ul className={cn("space-y-1 text-sm", className)}>
      {record.lines.map((line, index) => {
        const price = linePrice(line.line_amount, record.currency)?.replace(new RegExp(` ${homeCurrency()}$`), "")
        return (
          <li key={index} className="wrap-anywhere">
            {line.quantity > 1 ? `${line.quantity} × ` : ""}{line.description}
            {price ? <span className="ml-2 font-mono text-xs whitespace-nowrap text-muted-foreground tabular-nums">{price}</span> : null}
          </li>
        )
      })}
    </ul>
  )
}

function find(record: ReviewRecord, quiet = false) {
  const receipt = [nameOf(record), record.amount !== null && money(record.amount, record.currency), record.date].filter(Boolean).join(" · ")
  return <FindCharge recordId={record.id} receipt={receipt} quiet={quiet} />
}

type Verdict = { same: boolean; text: string }

/** What agrees and what doesn't, worded for the owner. Nothing where the receipt doesn't say. */
function verdicts(record: ReviewRecord, match: Match): { merchant?: Verdict; amount?: Verdict; date?: Verdict } {
  const delta = match.sameCurrency && record.amount !== null ? match.amount - record.amount : null
  const days = record.date ? Math.round((Date.parse(match.date) - Date.parse(record.date)) / 86_400_000) : null
  return {
    merchant: match.exactReference ? { same: true, text: "Same reference" } : match.sameMerchant ? { same: true, text: "Same merchant" } : { same: false, text: "Different name" },
    amount: delta === null ? (record.amount !== null ? { same: false, text: "Different currency" } : undefined)
      : delta === 0 ? { same: true, text: "Same amount" } : { same: false, text: `${formatCents(Math.abs(delta), match.currency)} ${delta > 0 ? "more" : "less"}` },
    date: days === null ? undefined : { same: Math.abs(days) <= 3, text: days === 0 ? "Same day" : `${Math.abs(days)} ${Math.abs(days) === 1 ? "day" : "days"} ${days > 0 ? "later" : "earlier"}` },
  }
}

function VerdictMark({ verdict }: { verdict?: Verdict }) {
  if (!verdict) return null
  const Icon = verdict.same ? CircleCheck : CircleAlert
  return <span className={cn("inline-flex items-center gap-1 text-xs", verdict.same ? "text-success" : "text-warning")}><Icon className="size-3.5 shrink-0" aria-hidden />{verdict.text}</span>
}

/** Receipt and charge side by side, a labelled row per fact; what agrees or differs stands right by the charge's value. */
function Comparison({ record, match }: { record: ReviewRecord; match: Match }) {
  const { merchant, amount, date } = verdicts(record, match)
  const row = (label: string, receipt: React.ReactNode, charge: React.ReactNode, verdict?: Verdict) => (
    <div className="col-span-full grid grid-cols-subgrid items-baseline border-t border-border px-3 py-2.5 sm:px-4">
      <dt className="text-muted-foreground max-sm:sr-only">{label}</dt>
      <dd className="min-w-0">{receipt}</dd>
      <dd className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1">{charge}<VerdictMark verdict={verdict} /></dd>
    </div>
  )
  return (
    <dl className="grid grid-cols-2 content-start gap-x-4 text-sm sm:grid-cols-[4.5rem_minmax(0,2fr)_minmax(0,3fr)]">
      <div className="col-span-full grid grid-cols-subgrid px-3 py-2 text-xs font-medium text-muted-foreground sm:px-4" aria-hidden><span className="sm:col-start-2">Receipt</span><span>Charge</span></div>
      {row("Shop", <Shop record={record} className="font-medium">{nameOf(record)}</Shop>,
        <Link href={`/transactions/${match.transactionId}`} className="min-w-0 font-medium text-link wrap-anywhere hover:underline">{match.description || match.transactionId}</Link>, merchant)}
      {row("Total", <span className="font-mono tabular-nums">{record.amount === null ? <span className="font-sans text-muted-foreground">No total</span> : money(record.amount, record.currency)}</span>,
        <span className="font-mono tabular-nums">{money(match.amount, match.currency)}</span>, amount)}
      {row("Date", <>{record.date ? fullDate(record.date) : <span className="text-muted-foreground">No date</span>}{record.date && record.dateIsApproximate ? <span className="text-xs text-muted-foreground"> email</span> : null}</>,
        <span>{fullDate(match.date)}</span>, date)}
      {row("Account", null, <span className="flex min-w-0 items-center gap-2"><AccountMark id={match.accountId} institution={match.institution} presentation={match.presentation} /><span className="min-w-0 wrap-anywhere">{match.account}</span></span>)}
    </dl>
  )
}

/**
 * Every row of money on this page: the value in its own full-height column, what it is in the middle, what can be done at the right.
 * A phone takes two lines, as transactions do: what it is and, at the right edge, the value; under it the details and the actions.
 */
function ValueRow({ value, title, children, actions, wideActions = false }: {
  value: string | null; title: React.ReactNode; children: React.ReactNode; actions?: React.ReactNode
  /** Buttons with words, which take a line of their own on phones. */
  wideActions?: boolean
}) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-3 py-2.5 hover:bg-muted/40 sm:grid-cols-[8rem_minmax(0,1fr)_auto] sm:grid-rows-[auto_1fr] sm:gap-x-0 sm:p-0">
      <div className="col-start-2 row-start-1 max-w-32 text-right font-mono text-sm leading-5 font-semibold tabular-nums sm:col-start-1 sm:row-span-2 sm:flex sm:max-w-none sm:items-center sm:justify-end sm:border-r sm:border-border sm:bg-muted/50 sm:px-4 sm:py-2.5 sm:text-base">
        {value ?? <span className="font-sans text-xs font-normal text-muted-foreground">No total</span>}
      </div>
      <div className="col-start-1 row-start-1 min-w-0 sm:col-start-2 sm:px-4 sm:pt-2.5">{title}</div>
      <div className={cn("row-start-2 min-w-0 pt-1 sm:col-span-1 sm:col-start-2 sm:px-4 sm:pt-0 sm:pb-2.5", (!actions || wideActions) && "col-span-2")}>{children}</div>
      {actions ? <div className={cn("flex items-center sm:col-span-1 sm:col-start-3 sm:row-span-2 sm:row-start-1 sm:m-0 sm:gap-1 sm:self-center sm:py-2 sm:pr-3", wideActions ? "col-span-2 row-start-3 pt-2" : "-mr-2 self-start justify-self-end")}>{actions}</div> : null}
    </div>
  )
}

const fold = "flex cursor-pointer list-none items-center gap-2 [&::-webkit-details-marker]:hidden focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"

function ReviewCard({ record, groups, focused }: { record: ReviewRecord; groups: Groups; focused: boolean }) {
  const [first, ...others] = record.matches
  const buttons = (match: Match, quiet = false) => <MatchButtons id={match.id} receipt={nameOf(record)} charge={match.description || match.transactionId} undoable={!record.travel} quiet={quiet} />
  return (
    <article id={`receipt-${record.id}`} className={cn("scroll-mt-24 overflow-hidden rounded-xl border border-border bg-card", focused && "ring-2 ring-ring")}>
      {record.reviewTrip && (
        <header className="flex flex-wrap items-center justify-between gap-3 px-3 py-3 sm:px-4">
          <div className="min-w-0">
            <h3 className="font-semibold wrap-anywhere">{record.destination}</h3>
            <p className="text-sm text-muted-foreground">{[record.start, record.end].flatMap((day) => day ? [fullDate(day)] : []).join(" → ")}</p>
          </div>
          <TripForm id={record.id} groups={groups} />
        </header>
      )}
      {first ? (
        <div className={cn("grid grid-cols-[minmax(0,1fr)]", record.lines.length > 0 && "@4xl/page:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]")}>
          <Comparison record={record} match={first} />
          {record.lines.length > 0 && (
            <div className="border-t border-border px-3 py-2 pb-3 sm:px-4 @4xl/page:border-t-0 @4xl/page:border-l">
              <h4 className="mb-2 font-sans text-xs font-medium text-muted-foreground">On the receipt</h4>
              <Lines record={record} />
            </div>
          )}
        </div>
      ) : (
        <div className="border-t border-border">
          <ValueRow value={record.amount === null ? null : money(record.amount, record.currency)} actions={<EmailLink record={record} />}
            title={<Shop record={record} className="text-sm font-medium">{nameOf(record)}</Shop>}>
            {record.date ? <p className="text-xs text-muted-foreground">{fullDate(record.date)}</p> : null}
            <Lines record={record} className="mt-1.5" />
          </ValueRow>
        </div>
      )}
      {record.issue ? <p className="border-t border-border px-3 py-2 text-sm text-muted-foreground sm:px-4">{record.issue}</p> : null}
      {first && (
        <footer className="flex flex-wrap items-center gap-1.5 sm:gap-2 border-t border-border px-3 py-2.5 sm:px-4">
          {buttons(first)}
          <span className="ml-auto flex items-center sm:gap-1"><EmailLink record={record} />{find(record)}</span>
        </footer>
      )}
      {others.length > 0 && (
        <details open className="group border-t border-border">
          <summary className={cn(fold, "min-h-10 px-3 text-sm text-muted-foreground hover:text-foreground sm:px-4")}>
            <ChevronRight aria-hidden className="size-4 shrink-0 group-open:rotate-90" />{others.length} other possible {others.length === 1 ? "charge" : "charges"}
          </summary>
          <ul className="divide-y divide-border border-t border-border">
            {others.map((match) => (
              <li key={match.id}>
                <ValueRow value={money(match.amount, match.currency)} wideActions actions={buttons(match, true)}
                  title={<Link href={`/transactions/${match.transactionId}`} className="block text-sm leading-5 font-medium text-link wrap-anywhere hover:underline">{match.description || match.transactionId}</Link>}>
                  <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
                    <AccountMark id={match.accountId} institution={match.institution} presentation={match.presentation} />{fullDate(match.date)}
                    <VerdictMark verdict={verdicts(record, match).amount} />
                  </p>
                </ValueRow>
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  )
}

/** A receipt that has no charge. */
function OpenReceipt({ record, focused }: { record: ReviewRecord; focused: boolean }) {
  const count = record.lines.length
  return (
    <li id={`receipt-${record.id}`} className={cn("scroll-mt-24", focused && "bg-primary-soft")}>
      <ValueRow value={record.amount === null ? null : money(record.amount, record.currency)} actions={<><EmailLink record={record} />{find(record, true)}</>}
        title={<Shop record={record} className="text-sm font-medium">{nameOf(record)}</Shop>}>
        <p className="text-xs text-muted-foreground">{[record.date ? fullDate(record.date) : "No date", count > 0 && `${count} ${count === 1 ? "item" : "items"}`].filter(Boolean).join(" · ")}</p>
        {record.issue ? <p className="text-xs text-muted-foreground">{record.issue}</p> : null}
        <Lines record={record} className="mt-1.5" />
      </ValueRow>
    </li>
  )
}

function OpenReceipts({ status, records, why, focus }: { status: "waiting" | "unmatched"; records: ReviewRecord[]; why: string; focus?: string }) {
  if (!records.length) return null
  const { Icon, tone, label } = CHARGE_STATUS[status]
  const days = records.flatMap((record) => record.date ? [record.date] : []).sort()
  return (
    <details open className="group/fold overflow-hidden rounded-xl border border-border bg-card">
      <summary className={cn(fold, "min-h-12 px-3 text-sm sm:px-4")}>
        <Icon aria-hidden className={cn("size-4 shrink-0", tone)} />
        <span className="font-medium whitespace-nowrap">{label}</span>
        <span className="font-mono text-muted-foreground tabular-nums">{records.length}</span>
        {days.length ? <span className="ml-auto text-right text-xs text-muted-foreground">{days[0] === days.at(-1) ? fullDate(days[0]) : `${days[0].slice(0, 4) === days.at(-1)!.slice(0, 4) ? dayLabel(days[0]) : fullDate(days[0])} – ${fullDate(days.at(-1)!)}`}</span> : null}
        <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-muted-foreground group-open/fold:rotate-180", !days.length && "ml-auto")} />
      </summary>
      <p className="border-t border-border bg-muted/50 px-3 py-2 text-xs text-muted-foreground sm:px-4">{why}</p>
      <ul className="divide-y divide-border border-t border-border">{records.map((record) => <OpenReceipt key={record.id} record={record} focused={record.id === focus} />)}</ul>
    </details>
  )
}

/** Decisions first, as cards, then receipts that only lack a charge. Everything is open; a list can be folded away. */
export function PurchaseReview({ records, groups, focus, query }: { records: ReviewRecord[]; groups: Groups; focus?: string; query: string }) {
  const of = (queue: ReviewRecord["queue"]) => records.filter((record) => record.queue === queue)
  const [matches, trips, waiting, unmatched] = [of("matches"), of("trips"), of("waiting"), of("unmatched")]
  const cards = (title: string, list: ReviewRecord[]) => list.length ? (
    <section>
      <h2 className="mb-2 text-base font-semibold">{title} <span className="font-mono text-sm font-normal text-muted-foreground">{list.length}</span></h2>
      <ShowMore visible={8} pinned={list.flatMap((record, i) => record.id === focus ? [i] : [])} noun="more" className="grid grid-cols-[minmax(0,1fr)] gap-3">
        {list.map((record) => <ReviewCard key={record.id} record={record} groups={groups} focused={record.id === focus} />)}
      </ShowMore>
    </section>
  ) : null
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-6">
      {!records.length && query ? <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">No receipts match “{query}”.</p>
        : !matches.length && !trips.length && !query ? <p className="flex items-center gap-2 rounded-xl border border-border bg-card px-3 py-3 text-sm sm:px-4"><CircleCheck className="size-4 shrink-0 text-success" aria-hidden />Nothing to decide</p> : null}
      {cards("Is this the charge?", matches)}
      {cards("Which trip is this?", trips)}
      {waiting.length || unmatched.length ? (
        <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
          <OpenReceipts status="waiting" records={waiting} focus={focus} why="Recent purchases. They link by themselves once the statement is in." />
          <OpenReceipts status="unmatched" records={unmatched} focus={focus} why="Not on your statements. It may have been cancelled, or paid by someone else or from an account not added here." />
        </div>
      ) : null}
    </div>
  )
}
