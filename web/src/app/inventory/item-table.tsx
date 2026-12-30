"use client"

import Link from "next/link"
import { ArchiveRestore, ChevronRight, Mail, ReceiptText } from "lucide-react"
import { BrandMark } from "@/components/finance/brand-mark"
import { useFilterSort } from "@/components/finance/filter-button"
import { ChargeStatus } from "@/components/finance/marks"
import { SortHeading } from "@/components/finance/sort-heading"
import { Tip } from "@/components/finance/tip"
import { SortToggle } from "@/components/finance/transactions/sort-toggle"
import { SHOPPING, spendingOn } from "@/lib/finance/categories"
import type { InventoryItem } from "@/lib/finance/purchases"
import { cn } from "@/lib/utils"
import { RestoreItem } from "./archive-item"
import { ItemPhoto, Price, archiveText, fullDate } from "./item-parts"

/**
 * Price in its own full-height column as in lists of transactions, photo, name, shop, date, then the links.
 * A phone takes two lines, as transactions do: photo, name and, at the right edge, the price on one centre
 * line; under it the shop and date at the left edge and the links at the right edge.
 */
const columns = "grid grid-cols-[3rem_minmax(0,1fr)_auto] gap-x-2.5 gap-y-1 px-3 py-2.5 @min-[48rem]:grid-cols-[8rem_4rem_minmax(0,2fr)_minmax(0,1fr)_7rem_4.5rem] @min-[48rem]:gap-x-4 @min-[48rem]:gap-y-0 @min-[48rem]:py-0 @min-[48rem]:pr-4 @min-[48rem]:pl-0"
const action = "relative z-10 inline-flex size-9 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring"

function ItemRow({ item }: { item: InventoryItem }) {
  const reviewing = item.charge === "review" && item.reviewable
  return (
    <div role="row" className={cn(columns, item.archive && "@min-[48rem]:grid-cols-[8rem_4rem_minmax(0,2fr)_minmax(0,1fr)_7rem_6.75rem]", "relative items-center hover:bg-muted/40")}>
      <div role="cell" className="col-start-3 row-start-1 max-w-28 text-right font-mono text-sm font-semibold tabular-nums @min-[48rem]:col-start-1 @min-[48rem]:flex @min-[48rem]:max-w-none @min-[48rem]:flex-col @min-[48rem]:justify-center @min-[48rem]:self-stretch @min-[48rem]:border-r @min-[48rem]:border-border @min-[48rem]:bg-muted/50 @min-[48rem]:px-4 @min-[48rem]:py-2.5 @min-[48rem]:text-base">
        <div>
          <Price item={item} />
          {item.quantity > 1 ? <span className="block text-xs font-normal text-muted-foreground">× {item.quantity}</span> : null}
        </div>
      </div>
      <div role="cell" className="col-start-1 row-start-1 @min-[48rem]:col-start-2 @min-[48rem]:py-2.5"><ItemPhoto item={item} className="size-12 rounded-lg @min-[48rem]:size-16" /></div>
      <div role="cell" className="col-start-2 row-start-1 min-w-0 @min-[48rem]:col-start-3 @min-[48rem]:py-2.5">
        {/* The whole row opens the item; the links at its end stand above that. */}
        <Link href={`/inventory/${item.id}`} className="block text-sm leading-5 font-medium wrap-anywhere after:absolute after:inset-0 hover:underline focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring">{item.name}</Link>
        {item.variant.length ? <p className="text-xs text-muted-foreground wrap-anywhere">{item.variant.join(" · ")}</p> : null}
        {item.archive ? <p className="text-xs text-muted-foreground">{archiveText(item.archive)}</p> : reviewing
          ? <Link href={`/inventory?view=review&focus=${item.recordId}#receipt-${item.recordId}`} className="relative z-10 mt-1 inline-flex hover:underline focus-visible:outline-2 focus-visible:outline-ring"><ChargeStatus status="review" /></Link>
          : item.charge === "review" || item.charge === "waiting" ? <ChargeStatus status={item.charge} className="mt-1" /> : null}
      </div>
      <div role="cell" className={cn("col-span-3 col-start-1 row-start-2 mr-18 flex min-w-0 flex-wrap items-center gap-x-2 text-xs text-muted-foreground @min-[48rem]:col-span-1 @min-[48rem]:col-start-4 @min-[48rem]:row-start-1 @min-[48rem]:mr-0 @min-[48rem]:block @min-[48rem]:py-2.5 @min-[48rem]:text-sm @min-[48rem]:text-foreground", item.archive && "mr-27")}>
        {item.merchant ? <span className="flex min-w-0 items-center gap-1.5 @min-[48rem]:gap-2"><BrandMark name={item.merchant} type={item.match ?? spendingOn(SHOPPING)} className="size-4 @min-[48rem]:size-6" /><span className="min-w-0 wrap-anywhere">{item.merchant}</span></span> : <span className="hidden text-muted-foreground @min-[48rem]:inline">—</span>}
        {/* The phone's date; wider tables have a column for it. */}
        {item.date ? <span className="whitespace-nowrap @min-[48rem]:hidden">{fullDate(item.date)}</span> : null}
      </div>
      <div role="cell" className="hidden text-sm @min-[48rem]:col-start-5 @min-[48rem]:row-start-1 @min-[48rem]:block">
        {item.date ? fullDate(item.date) : <span className="text-muted-foreground">No date</span>}
      </div>
      {/* Each link keeps its own place, so a missing one leaves a gap instead of moving the other. */}
      <div role="cell" className={cn("col-span-3 col-start-1 row-start-2 -mr-2.5 grid h-9 w-18 grid-cols-2 justify-self-end @min-[48rem]:col-span-1 @min-[48rem]:col-start-6 @min-[48rem]:row-start-1 @min-[48rem]:mr-0", item.archive && "w-27 grid-cols-3")}>
        {item.email ? <Tip label="Open email"><a href={item.email} target="_blank" rel="noreferrer" aria-label={`Open email for ${item.name}`} className={action}><Mail className="size-4" aria-hidden /></a></Tip> : null}
        {item.match ? <Tip label="Open transaction"><Link href={`/transactions/${item.match.transactionId}`} aria-label={`Open transaction for ${item.name}`} className={cn(action, "col-start-2 row-start-1")}><ReceiptText className="size-4" aria-hidden /></Link></Tip> : null}
        {item.archive ? <span className="col-start-3 row-start-1"><RestoreItem id={item.id} name={item.name} trigger={<Tip label="Unarchive"><button type="button" aria-label={`Unarchive ${item.name}`} className={cn(action, "cursor-pointer")}><ArchiveRestore className="size-4" aria-hidden /></button></Tip>} /></span> : null}
      </div>
    </div>
  )
}

export function ItemTable({ items, total, ...sorting }: { items: InventoryItem[]; /** On every page of the list. */ total: number } & Parameters<typeof useFilterSort>[0]) {
  const [sort, onSort] = useFilterSort(sorting)
  return (
    <>
      <div className="mb-3 flex min-h-9 items-center justify-between gap-3">
        <span className="text-sm text-muted-foreground">{total} item{total === 1 ? "" : "s"}</span>
        {total > 1 ? <span className="@min-[48.25rem]/page:hidden"><SortToggle value={sort} onChange={onSort} /></span> : null}
      </div>
      <div className="overflow-hidden rounded-xl border bg-card">
        <div className="@container">
          <div role="table" aria-label="Items">
            <div role="rowgroup" className="hidden border-b bg-muted/50 @min-[48rem]:block">
              <div role="row" className={columns}>
                <SortHeading field="amount" label="Price" sort={sort} onSort={onSort} className="justify-end px-4" />
                <SortHeading field="name" first="asc" label="Item" sort={sort} onSort={onSort} className="col-span-2" />
                <SortHeading field="merchant" first="asc" label="Shop" sort={sort} onSort={onSort} />
                <SortHeading field="date" label="Date" sort={sort} onSort={onSort} />
                <div role="columnheader"><span className="sr-only">Links</span></div>
              </div>
            </div>
            <div role="rowgroup" className="divide-y">{items.map((item) => <ItemRow key={item.id} item={item} />)}</div>
          </div>
        </div>
      </div>
    </>
  )
}

/** Things sold or broken: a closed section at the end of the list, each row with the reason and the way back. */
export function ArchivedItems({ items, open }: { items: InventoryItem[]; /** A search found something in here. */ open: boolean }) {
  return (
    <details open={open} className="group/archived mt-6 overflow-hidden rounded-xl border bg-card">
      <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-xl px-4 text-sm font-medium focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 text-muted-foreground transition-transform group-open/archived:rotate-90" aria-hidden />Archived
        <span className="ml-auto rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{items.length}</span>
      </summary>
      <div className="@container border-t"><div role="table" aria-label="Archived items" className="divide-y">{items.map((item) => <ItemRow key={item.id} item={item} />)}</div></div>
    </details>
  )
}
