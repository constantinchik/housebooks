import Link from "next/link"
import { STATEMENT_STATUS, StatementMark } from "@/components/finance/marks"
import { HintRows } from "@/components/finance/hint-rows"
import { CalendarClock, ChevronDown, ChevronRight, TriangleAlert, CalendarDays, MessageSquare } from "lucide-react"
import { AccountMark, accountLabel, periodLabel } from "@/components/finance/entity"
import { Hint } from "@/components/finance/hint"
import { Tip } from "@/components/finance/tip"
import { ShowMore } from "@/components/finance/show-more"
import { StatementMonths } from "@/components/finance/statement-months"
import { OverdueActions, UnsettleMonthButton, UnsnoozeMonthButton } from "@/components/finance/settle-month-dialog"
import type { AccountPresentation } from "@/lib/finance/account-config"
import { WAIVER_LABELS, type ChecklistItem, type ChecklistMonth, type NextStatement, type SettledStatement, type StatementCheck, type StatementRow } from "@/lib/finance/entities"
import { shortDate } from "@/lib/finance/days"
import { formatCents } from "@/lib/finance/money"

const EXPORTS = "exports"

function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000)
}

const entries = (n: number) => `${n} ${n === 1 ? "entry" : "entries"}`

export function StatementList({ statements, presentation, showAccount = true }: { statements: StatementRow[]; presentation: Record<string, AccountPresentation>; showAccount?: boolean }) {
  // Exports span their account's whole history, so they get their own group instead of the month they were imported.
  const months = Map.groupBy(statements, (statement) => (statement.kind === "Exports" ? EXPORTS : statement.period))
  return (
    <div className="grid min-w-0 grid-cols-1 gap-5">
      {[...months].sort(([a], [b]) => Number(a === EXPORTS) - Number(b === EXPORTS)).map(([period, rows]) => (
        <section id={`statements-${period}`} key={period} className="scroll-mt-20">
          <h2 className="mb-2 text-sm font-medium text-muted-foreground">{period === EXPORTS ? "Full-history exports · rows no statement covers" : periodLabel(period)}</h2>
          <ul className="divide-y divide-border overflow-hidden rounded-xl border bg-card">
            {rows.map((row) => {
              const look = presentation[row.accountId]
              const name = accountLabel(row.accountName, look)
              return (
                <li key={row.id}>
                  <Link href={`/statements/${row.id}`} className="grid grid-cols-[auto_minmax(0,1fr)_auto_auto] items-center gap-2 px-3 py-3 hover:bg-muted/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:gap-4 sm:px-4">
                    <AccountMark id={row.accountId} institution={row.institution} presentation={look} size="lg" />
                    <div className="min-w-0">
                      <p className="wrap-anywhere text-sm font-medium">{showAccount ? name : row.kind === "Exports" ? "Full-history export" : periodLabel(row.period)}</p>
                      <p className="text-xs text-muted-foreground">
                        {showAccount && !name.toLowerCase().includes(row.institution.toLowerCase()) ? `${row.institution} · ` : ""}
                        {entries(row.transactions + row.assetRows)}
                        {row.kind === "Exports" ? <span className="text-warning"> · export (no statement)</span> : row.format ? <span className="uppercase"> · {row.format}</span> : null}
                      </p>
                      {row.periodStart && row.periodEnd ? <p className="hidden text-xs text-muted-foreground md:block">{row.periodStart} – {row.periodEnd}</p> : null}
                    </div>
                    <div className="text-right text-xs tabular-nums">
                      {Object.entries(row.totals).map(([currency, totals]) => (
                        <div key={currency}>
                          <p className="font-mono font-medium">{formatCents(totals.out, currency)}</p>
                          <p className="text-muted-foreground">{currency} out</p>
                        </div>
                      ))}
                    </div>
                    <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
                  </Link>
                </li>
              )
            })}
          </ul>
        </section>
      ))}
    </div>
  )
}

type Named = { id: string; name: string; institution: string }

function monthSummary(month: ChecklistMonth, checks: Map<number, StatementCheck>): { text: string; tone: string } {
  const total = month.items.length
  const off = month.items.flatMap((i) => i.statements).filter((s) => checks.get(s.id)?.state === "off").length
  if (off) return { text: `${off} ${off === 1 ? "doesn't" : "don't"} add up${month.missing ? ` · ${month.missing} missing` : ""}`, tone: "bg-warning-soft text-warning" }
  if (month.missing) return { text: `${month.missing} missing · ${month.added} of ${total}`, tone: "bg-warning-soft text-warning" }
  if (month.upcoming) return { text: `${month.added} of ${total} · ${month.upcoming} not due yet`, tone: "bg-muted text-muted-foreground" }
  return { text: month.settled ? `All ${total} done · ${month.settled} without a statement` : `All ${total} added`, tone: "bg-success-soft text-success" }
}

function ChecklistRow({ item, account, period, checks, presentation, next, today, title }: { item: ChecklistItem; account: Named; period: string; today: string; checks: Map<number, StatementCheck>; presentation: Record<string, AccountPresentation>; next?: NextStatement; /** Shown instead of the account, on the account's own page. */ title?: string }) {
  const look = presentation[account.id]
  const name = accountLabel(account.name, look)
  const mark = title ? null : <AccountMark id={account.id} institution={account.institution} presentation={look} />
  const row = `grid min-h-11 ${title ? "grid-cols-[auto_minmax(0,1fr)_auto]" : "grid-cols-[auto_auto_minmax(0,1fr)_auto]"} items-center gap-2.5 px-3 py-2 sm:px-4`
  if (item.status !== "added") {
    const missing = item.status === "missing"
    const settled = item.status === "settled"
    const when = periodLabel(period)
    return (
      <li className={row}>
        <StatementMark status={missing ? "attention" : settled ? "done" : "notDue"} className="size-4" />
        {mark}
        <span className="min-w-0">
          {title ? <span className="block text-sm">{title}</span> : <Link href={`/accounts/${encodeURIComponent(account.id)}`} className="block wrap-anywhere text-sm hover:underline">{name}</Link>}
          <span className={missing ? "block text-xs font-medium text-warning" : "block text-xs text-muted-foreground"}>
            {missing
              ? next?.period === period && next.closes ? `Missing · closed ${shortDate(next.closes)}` : "Missing"
              : settled && item.waiver ? (item.waiver.note ? `${WAIVER_LABELS[item.waiver.reason]} · ${item.waiver.note}` : WAIVER_LABELS[item.waiver.reason])
              : item.snoozedUntil ? `Snoozed until ${shortDate(item.snoozedUntil)}`
              : next?.period === period && next.closes ? `${next.ready ? "Closed" : "Closes"} ${shortDate(next.closes)}${next.ready ? " · should be online" : ""}` : "Not due yet"}
            <span className="sr-only">: {when}</span>
          </span>
        </span>
        {missing ? <OverdueActions accountId={account.id} accountName={name} period={period} periodLabel={when} today={today} />
          : item.snoozedUntil ? <UnsnoozeMonthButton accountId={account.id} accountName={name} period={period} periodLabel={when} />
          : settled ? <UnsettleMonthButton accountId={account.id} accountName={name} period={period} periodLabel={when} /> : <span />}
      </li>
    )
  }
  return (
    <>
      {item.statements.map((statement) => {
        const check = checks.get(statement.id) ?? { state: "none", note: "No printed totals to check" }
        const closing = statement.balance?.closing
        return (
          <li key={statement.id}>
            <Link href={`/statements/${statement.id}`} className={`${row} hover:bg-muted/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring`}>
              <StatementMark
                status={check.state === "off" ? "attention" : check.state === "ok" ? "addsUp" : "done"}
                label={check.state === "off" ? "Added, does not add up" : check.state === "ok" ? "Added, adds up" : "Added"}
                className="size-4"
              />
              {mark}
              <span className="min-w-0">
                <span className="block wrap-anywhere text-sm">{title ?? name}</span>
                <span className="block text-xs text-muted-foreground">
                  {entries(statement.transactions + statement.assetRows)}
                  {" · "}
                  <span className={check.state === "off" ? "text-warning" : check.state === "ok" ? "text-success" : undefined}>{check.note}</span>
                </span>
              </span>
              <span className="flex items-center gap-1 text-right font-mono text-xs tabular-nums">
                {closing !== undefined && statement.balance ? (
                  <span>
                    <span className="block">{formatCents(closing, statement.balance.symbol)}</span>
                    <span className="block text-muted-foreground">closing</span>
                  </span>
                ) : null}
                <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
              </span>
            </Link>
          </li>
        )
      })}
    </>
  )
}

/** What each status mark in a statement month means, in the list's own marks. */
export function StatementKey() {
  return (
    <HintRows rows={(["addsUp", "attention", "notDue", "done"] as const).map((status) => (
      { mark: <StatementMark status={status} />, term: STATEMENT_STATUS[status].term, text: STATEMENT_STATUS[status].means }
    ))} />
  )
}

/** Statement months, newest first, each a checklist of the accounts expected to have a statement for it. */
export function StatementChecklist({ months, accounts, currentMonth, today, checks, presentation, next = [], ...slots }: {
  months: ChecklistMonth[]
  /** Predicted next statements, to date the rows still to come. */
  next?: NextStatement[]
  checks: Map<number, StatementCheck>
  accounts: Named[]
  currentMonth: string
  today: string
  presentation: Record<string, AccountPresentation>
} & Pick<React.ComponentProps<typeof StatementMonths>, "heading" | "actions" | "applied">) {
  const byId = new Map(accounts.map((account) => [account.id, account]))
  const nextBy = new Map(next.map((n) => [n.accountId, n]))
  return (
    <StatementMonths
      {...slots}
      visible={3}
      months={months.map((month) => {
        const summary = monthSummary(month, checks)
        return {
          period: month.period,
          label: periodLabel(month.period),
          summary,
          needsWork: month.missing > 0 || month.period >= currentMonth || summary.tone.includes("warning"),
          rows: month.items.map((item) => {
            const account = byId.get(item.accountId)
            return account ? <ChecklistRow key={item.accountId} item={item} account={account} period={month.period} checks={checks} presentation={presentation} next={nextBy.get(item.accountId)} today={today} /> : null
          }),
        }
      })}
    />
  )
}

/** One account's months, newest first, a row each; older ones fold unless they need something. */
export function AccountStatements({ months, account, checks, presentation, next, today }: { today: string; months: ChecklistMonth[]; account: Named; checks: Map<number, StatementCheck>; presentation: Record<string, AccountPresentation>; next?: NextStatement }) {
  const pinned = months.flatMap((month, i) => (month.missing || monthSummary(month, checks).tone.includes("warning") ? [i] : []))
  return (
    <ShowMore as="ul" visible={6} pinned={pinned} noun="older months" className="divide-y divide-border">
      {months.map((month) => <ChecklistRow key={month.period} item={month.items[0]} account={account} period={month.period} checks={checks} presentation={presentation} next={next} today={today} title={periodLabel(month.period)} />)}
    </ShowMore>
  )
}

type NextGroup = { label: string; overdue: boolean; items: NextStatement[] }

/** Overdue statements first, then the upcoming ones by the day they close ("Tomorrow", "Dec 31"). */
export function groupNextStatements(next: readonly NextStatement[], today: string): NextGroup[] {
  const groups = Map.groupBy(next, (n) => {
    if (isOverdue(n, today)) return "Overdue"
    if (!n.closes) return periodLabel(n.period)
    const days = daysBetween(today, n.closes)
    return days === 0 ? "Today" : days === 1 ? "Tomorrow" : shortDate(n.closes)
  })
  return [...groups]
    .map(([label, items]) => ({ label, items, overdue: isOverdue(items[0], today) }))
    .sort((a, b) => Number(b.overdue) - Number(a.overdue))
}

const isOverdue = (n: NextStatement, today: string) => !n.snoozedUntil && (n.ready || n.period < today.slice(0, 7))

/**
 * One row with the next few closing days and the cards that close on each, overdue ones first. It
 * opens to every account's next statement (predicted from its recent closing days), soonest first.
 */
export function NextStatements({ next, accounts, today, presentation }: { next: NextStatement[]; accounts: Named[]; today: string; presentation: Record<string, AccountPresentation> }) {
  const byId = new Map(accounts.map((a) => [a.id, a]))
  const rows = next.filter((n) => byId.has(n.accountId))
  if (!rows.length) return null
  const groups = groupNextStatements(rows, today)
  const title = "shrink-0 text-sm font-semibold sm:text-base"
  return (
    <section aria-label="Next statements" className={`relative mb-5 rounded-lg border bg-card shadow-sm ${groups[0].overdue ? "border-warning/50" : ""}`}>
      <details className="group">
        <summary className="flex min-h-14 cursor-pointer list-none items-center gap-2.5 rounded-lg px-4 py-2 hover:bg-muted/40 focus-visible:outline-2 focus-visible:outline-ring sm:gap-3 sm:px-6 [&::-webkit-details-marker]:hidden">
          <CalendarClock className="size-5 shrink-0 text-link max-sm:hidden" aria-hidden />
          <span className={title}>Next statements</span>
          {/* Days that don't fit wrap onto a second line, which is cut off; the first always shows. */}
          <span className="flex h-7 min-w-0 flex-1 flex-wrap content-start justify-end gap-x-4 overflow-hidden text-xs group-open:invisible">
            {groups.slice(0, 5).map((group) => (
              <span key={group.label} className={`flex h-7 items-center gap-1.5 ${group.overdue ? "rounded-full bg-warning-soft px-2 font-medium text-warning" : "text-muted-foreground"}`}>
                {group.overdue ? <TriangleAlert className="size-3.5 shrink-0" aria-hidden /> : null}
                <span className={`whitespace-nowrap ${group.overdue ? "max-sm:sr-only" : ""}`}>{group.label}:</span>
                {group.items.map((n, i) => {
                  const account = byId.get(n.accountId)!
                  const name = accountLabel(account.name, presentation[n.accountId])
                  return (
                    <Tip key={n.accountId} label={name}>
                      <span className={i >= 4 ? "sr-only" : i >= 2 ? "max-sm:sr-only" : undefined}>
                        <AccountMark id={n.accountId} institution={account.institution} presentation={presentation[n.accountId]} />
                        <span className="sr-only">{name}</span>
                      </span>
                    </Tip>
                  )
                })}
                {group.items.length > 2 ? <span className="sm:hidden" aria-hidden>+{group.items.length - 2}</span> : null}
                {group.items.length > 4 ? <span className="max-sm:hidden" aria-hidden>+{group.items.length - 4}</span> : null}
              </span>
            ))}
          </span>
          <ChevronDown className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-180" aria-hidden />
        </summary>
        <ul className="divide-y divide-border overflow-hidden rounded-b-lg border-t">
          {rows.map((n) => {
            const account = byId.get(n.accountId)!
            const look = presentation[n.accountId]
            const name = accountLabel(account.name, look)
            const needsAction = isOverdue(n, today)
            const hasButtons = needsAction || Boolean(n.snoozedUntil)
            const days = n.closes ? daysBetween(today, n.closes) : undefined
            const when = n.snoozedUntil ? `Snoozed until ${shortDate(n.snoozedUntil)}` : n.closes
              ? n.ready ? `Closed ${shortDate(n.closes)}` : days === 0 ? "Closes today" : days === 1 ? "Closes tomorrow" : `Closes ${shortDate(n.closes)} · in ${days} days`
              : `First statement for ${periodLabel(n.period)}`
            return (
              <li key={n.accountId} className={`flex items-center justify-end gap-x-2 pr-3 sm:pr-4 ${needsAction ? "bg-warning-soft" : ""} ${hasButtons ? "max-sm:flex-wrap max-sm:pb-2" : ""}`}>
                <Link href={`/accounts/${encodeURIComponent(n.accountId)}`} className={`grid min-h-11 min-w-0 flex-1 grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-2.5 px-3 py-2 ${hasButtons ? "max-sm:-mr-3 max-sm:basis-full" : ""} hover:bg-muted/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring sm:px-4`}>
                  <AccountMark id={n.accountId} institution={account.institution} presentation={look} />
                  <span className="min-w-0">
                    <span className="block wrap-anywhere text-sm">{name}</span>
                    <span className="block text-xs text-muted-foreground">{periodLabel(n.period)} statement</span>
                  </span>
                  <span className="text-right text-xs">
                    {needsAction ? <span className="mb-0.5 block font-medium text-warning">Action needed</span> : null}
                    <span className="block text-muted-foreground">{when}</span>
                  </span>
                </Link>
                {needsAction ? <OverdueActions accountId={n.accountId} accountName={name} period={n.period} periodLabel={periodLabel(n.period)} today={today} />
                  : n.snoozedUntil ? <UnsnoozeMonthButton accountId={n.accountId} accountName={name} period={n.period} periodLabel={periodLabel(n.period)} /> : null}
              </li>
            )
          })}
          <li className="px-3 py-2 text-xs text-muted-foreground sm:px-4">Dates are predicted from recent statements, which are usually online a day or two after they close.</li>
        </ul>
      </details>
    </section>
  )
}

/** Months settled without a statement, folded; each says why in the hint on its month and can be unsettled. */
export function SettledStatements({ settled, accounts, presentation }: { settled: SettledStatement[]; accounts: Named[]; presentation: Record<string, AccountPresentation> }) {
  if (!settled.length) return null
  const byId = new Map(accounts.map((a) => [a.id, a]))
  return (
    <details className="group mb-6 rounded-xl border bg-card">
      <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-xl px-3 focus-visible:outline-2 focus-visible:outline-ring sm:px-4 [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />
        <h2 className="text-sm font-medium">Settled</h2>
        <span className="ml-auto rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">{settled.length}<span className="sr-only"> months without a statement</span></span>
      </summary>
      <ul className="divide-y divide-border border-t">
        {settled.map(({ accountId, period, waiver }) => {
          const account = byId.get(accountId)!
          const name = accountLabel(account.name, presentation[accountId])
          const when = periodLabel(period)
          return (
            <li key={`${accountId} ${period}`} className="flex min-h-12 items-center gap-2.5 px-3 py-2 sm:px-4">
              <AccountMark id={accountId} institution={account.institution} presentation={presentation[accountId]} />
              <span className="min-w-0">
                <Link href={`/accounts/${encodeURIComponent(accountId)}`} className="block wrap-anywhere text-sm hover:underline">{name}</Link>
                <span className="block text-xs text-muted-foreground">
                  <Hint small text={`${when} statement`}>
                <HintRows rows={[
                  { mark: <StatementMark status="done" />, term: "No statement:", text: WAIVER_LABELS[waiver.reason] },
                  !!waiver.note && { mark: <MessageSquare />, term: "Note:", text: waiver.note },
                  !!waiver.settledAt && { mark: <CalendarDays />, term: "Settled", text: `${shortDate(waiver.settledAt)}, ${waiver.settledAt.slice(0, 4)}` },
                ]} />
                  </Hint>
                </span>
              </span>
              <span className="ml-auto shrink-0"><UnsettleMonthButton accountId={accountId} accountName={name} period={period} periodLabel={when} /></span>
            </li>
          )
        })}
      </ul>
    </details>
  )
}
