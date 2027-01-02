import Link from "next/link"
import { BrandMark } from "@/components/finance/brand-mark"
import { AccountMark, accountLabel } from "@/components/finance/entity"
import { RowCheckbox, SelectableTransactionRow } from "@/components/finance/selection"
import { Tip } from "@/components/finance/tip"
import type { AccountPresentation } from "@/lib/finance/account-config"
import type { EntityTransaction } from "@/lib/finance/entities"
import { homeCurrency } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import { dayHeading } from "@/lib/finance/view"
import { cn } from "@/lib/utils"
import { GroupChip, type GroupOption } from "./group-chip"
import { TypeChip } from "./type-chip"

export type Totals = { label: string; detail?: string; sums: Record<string, number> }

/**
 * Every list of transactions in the app. A row reads from the left: how much (its own full-height
 * column), the account's card, who and when. At the right, two chips say what it is and which groups
 * it's in, and change it when clicked. A side column (32rem) keeps that order in one line with the two
 * chips under each other. Phone widths take two lines: the card, the shop's logo, its name and, at the right
 * edge, the amount on one centre line, every mark equally tall; under it the type at the left edge and the
 * groups at the right edge.
 */
export function TransactionList({ rows, presentation, groups, days = false, year = true, showAccount = true, hideGroup, selectable = false, more, totals }: {
  rows: EntityTransaction[]
  presentation: Record<string, AccountPresentation>
  /** Groups to offer; from `groupOptions`. */
  groups: GroupOption[]
  /** Under a heading per day, for lists in date order. Otherwise each row carries its date. */
  days?: boolean
  /** Dates say the year; false where the page is one month. */
  year?: boolean
  /** False where the page is one account. */
  showAccount?: boolean
  /** The group whose page this is: its name would repeat on every row. */
  hideGroup?: string
  /** Checkboxes; needs a SelectionProvider around the list. */
  selectable?: boolean
  /** Between the rows and the totals, such as "Show all". */
  more?: React.ReactNode
  totals?: Totals
}) {
  const row = (item: EntityTransaction) => {
    const content = <Row key={item.id} row={item} presentation={presentation[item.accountId]} groups={groups} date={days ? undefined : dayHeading(item.date, year)} showAccount={showAccount} hideGroup={hideGroup} selectable={selectable} />
    return selectable ? <SelectableTransactionRow key={item.id} id={item.id}>{content}</SelectableTransactionRow> : <li key={item.id}>{content}</li>
  }
  const sections: EntityTransaction[][] = []
  for (const item of rows) {
    if (days && sections.at(-1)?.[0].date !== item.date) sections.push([item])
    else if (sections.length) sections.at(-1)!.push(item)
    else sections.push([item])
  }
  const sums = Object.entries(totals?.sums ?? {})
  return (
    <div className="@container">
      {sections.map((items) => (
        <section key={items[0].id}>
          {days ? <h3 className="border-b border-border bg-muted/50 px-3 py-1.5 text-xs font-medium text-muted-foreground">{dayHeading(items[0].date, year)}</h3> : null}
          <ul className="divide-y divide-border border-b border-border">{items.map(row)}</ul>
        </section>
      ))}
      {more}
      {totals && sums.length ? (
        <dl className="border-t-2 border-input bg-muted/50">
          {sums.map(([currency, cents]) => (
            <div key={currency} className="flex items-center gap-2 px-3 py-2.5 text-sm font-semibold @min-[32rem]:items-stretch @min-[32rem]:gap-0 @min-[32rem]:p-0">
              {/* Keeps the total under the amounts when rows have checkboxes. */}
              {selectable ? <span className="order-1 hidden w-9 shrink-0 @min-[32rem]:block" aria-hidden /> : null}
              <dt className="order-1 min-w-0 flex-1 self-center @min-[32rem]:order-3 @min-[32rem]:px-3 @min-[32rem]:py-2.5">{totals.label}<span className="ml-2 text-xs font-normal text-muted-foreground">{[totals.detail, sums.length > 1 || currency !== homeCurrency() ? currency : undefined].filter(Boolean).join(" · ")}</span></dt>
              <dd className={cn(amountColumn, "order-2")}>{formatCents(cents, currency)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
    </div>
  )
}

/** The amounts' own column, rows and total alike; on phones only their right edge lines up. */
const amountColumn = "shrink-0 text-right font-mono text-sm font-semibold whitespace-nowrap tabular-nums @min-[32rem]:flex @min-[32rem]:min-w-28 @min-[32rem]:flex-col @min-[32rem]:items-end @min-[32rem]:justify-center @min-[32rem]:border-r @min-[32rem]:border-border @min-[32rem]:bg-muted/50 @min-[32rem]:px-2 @min-[32rem]:py-2.5 @min-[46rem]:min-w-32 @min-[46rem]:px-4"

function Row({ row, presentation, groups, date, showAccount, hideGroup, selectable }: {
  row: EntityTransaction; presentation?: AccountPresentation; groups: GroupOption[]; date?: string; showAccount: boolean; hideGroup?: string; selectable: boolean
}) {
  const account = showAccount ? <Link href={`/accounts/${encodeURIComponent(row.accountId)}`} className="hover:text-foreground hover:underline">{accountLabel(row.accountName, presentation)}</Link> : null
  return (
    <div className={cn(
      "grid items-center gap-x-2 gap-y-2 px-3 py-2.5 hover:bg-muted/40 @min-[32rem]:flex @min-[32rem]:items-stretch @min-[32rem]:gap-0 @min-[32rem]:p-0",
      // Checkbox and card, when there are any, then who and how much.
      selectable && showAccount ? "grid-cols-[auto_auto_minmax(0,1fr)_auto]" : selectable || showAccount ? "grid-cols-[auto_minmax(0,1fr)_auto]" : "grid-cols-[minmax(0,1fr)_auto]",
    )}>
      {selectable ? <span className="flex w-5 shrink-0 items-center justify-center @min-[32rem]:w-9"><RowCheckbox id={row.id} label={row.description || row.id} /></span> : null}
      <div className={cn(amountColumn, "order-last @min-[32rem]:order-none")}>
        <span className={cn(row.amount < 0 && "text-success")}>
          {formatCents(row.amount, row.currency)}
          {row.original ? <span className="block text-[10px] font-normal text-muted-foreground">{formatCents(row.original.amount, row.original.currency)} {row.original.currency}</span>
            : row.currency !== homeCurrency() ? <span className="block text-[10px] font-normal text-muted-foreground">{row.currency}</span> : null}
        </span>
      </div>
      {/* No box of its own on phones: its parts are cells of the row. */}
      <div className="contents @min-[32rem]:flex @min-[32rem]:min-w-0 @min-[32rem]:flex-1 @min-[32rem]:items-center @min-[32rem]:gap-3 @min-[32rem]:px-2.5 @min-[32rem]:py-2.5">
        {showAccount ? (
          <span className="flex w-11 shrink-0 justify-center @min-[32rem]:w-16">
            <AccountMark size="row" id={row.accountId} institution={row.institution} presentation={presentation} />
          </span>
        ) : null}
        <div className="flex min-w-0 items-center gap-2 @min-[32rem]:flex-1 @min-[32rem]:gap-3">
          <BrandMark name={row.description} text={row.statementText} type={row} className="size-7 @min-[32rem]:size-10" />
          <div className="min-w-0">
          <Tip label={row.renamed ? `Statement: ${row.statementText}` : null}>
            <Link href={`/transactions/${row.id}`} className="block text-sm leading-5 font-medium wrap-anywhere hover:underline">{row.description || "—"}</Link>
          </Tip>
          {date || account ? <div className="text-xs text-muted-foreground">{date}{date && account ? " · " : null}{account}</div> : null}
          </div>
        </div>
        {/* One line on phones: a long name wraps inside its chip, which is tall enough for two lines. */}
        <div className="order-last col-span-full flex min-w-0 items-center justify-between gap-2 @min-[32rem]:order-none @min-[32rem]:max-w-44 @min-[32rem]:shrink-0 @min-[32rem]:flex-col @min-[32rem]:items-end @min-[32rem]:justify-end @min-[32rem]:gap-1.5 @min-[46rem]:grid @min-[46rem]:max-w-none @min-[46rem]:grid-cols-[12rem_11rem] @min-[46rem]:items-center @min-[46rem]:justify-items-end">
          <span data-row-actions className={cn("shrink-0 @min-[32rem]:max-w-full @min-[32rem]:min-w-0 @min-[32rem]:shrink", row.groups.some((g) => g.id !== hideGroup) && "max-w-[56%]")}><TypeChip row={row} /></span>
          <span data-row-actions className="min-w-0 max-w-full"><GroupChip row={row} groups={groups} hide={hideGroup} /></span>
        </div>
      </div>
    </div>
  )
}
