import Link from "next/link"
import { redirect } from "next/navigation"
import { CircleAlert, Search } from "lucide-react"
import { Input } from "@/components/ui/input"
import { Pager, withParams } from "@/components/finance/entity"
import { AppliedFilters, FilterScope, FilterStrip, type FilterSection } from "@/components/finance/filter-button"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { MailStatus } from "@/components/finance/mail-status"
import { ItemMark } from "@/components/finance/marks"
import { PageHeading } from "@/components/finance/page-heading"
import { parseSelection, selectionHref } from "@/lib/finance/filter-selection"
import { groupOptions } from "@/lib/finance/groups"
import { readConnection, readMe } from "@/lib/finance/household"
import { currentViewer } from "@/lib/finance/session"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { chargeNames, listInventory, parseInventorySort, purchaseReview, reviewPriority, sortInventory, type InventoryItem } from "@/lib/finance/purchases"
import { cn } from "@/lib/utils"
import { ArchivedItems, ItemTable } from "./item-table"
import { PurchaseReview, type ReviewRecord } from "./purchase-review"

export const dynamic = "force-dynamic"

const PAGE_SIZE = 50
/** Items the receipt didn't sort into a category; without it they'd vanish from every chip. */
const NO_CATEGORY = "none"

const categoryOf = (item: InventoryItem) => item.category || NO_CATEGORY

function SearchField({ query, label, keep }: { query: string; label: string; keep: Record<string, string | string[] | undefined> }) {
  return (
    <form key={query} method="get" action="/inventory" role="search" className="relative min-w-0 flex-1 sm:max-w-md">
      <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" aria-hidden />
      <Input type="search" name="q" defaultValue={query} placeholder={label} aria-label={label} className="h-9 pl-9" maxLength={120} />
      {Object.entries(keep).flatMap(([name, value]) => [value ?? []].flat().map((v) => <input key={`${name}-${v}`} type="hidden" name={name} value={v} />))}
      <button type="submit" className="sr-only">Search</button>
    </form>
  )
}

/** The page's two halves; the second says how much waits for a decision. */
function Views({ review, decisions }: { review: boolean; decisions: number }) {
  const tab = (on: boolean) => cn("inline-flex min-h-9 items-center gap-1.5 rounded-md px-3 font-mono text-sm font-medium focus-visible:outline-2 focus-visible:outline-ring", on ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")
  return (
    <nav aria-label="Inventory views" className="mb-4 inline-flex gap-0.5 rounded-lg bg-muted p-0.5">
      <Link href="/inventory" aria-current={review ? undefined : "page"} className={tab(!review)}>Items</Link>
      <Link href="/inventory?view=review" aria-current={review ? "page" : undefined} className={tab(review)}>
        Receipts
        {decisions ? <span className="inline-flex items-center gap-1 rounded-full bg-warning-soft px-1.5 text-xs leading-5 text-warning"><CircleAlert className="size-3" aria-hidden />{decisions}<span className="sr-only"> to decide</span></span> : null}
      </Link>
    </nav>
  )
}

export default async function InventoryPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const params = await searchParams
  // Items used to open in a dialog on this page; those links lead to the item's own page.
  if (typeof params.item === "string" && /^I\d{4,}$/.test(params.item)) redirect(`/inventory/${params.item}`)
  const reviewView = params.view === "review"
  const query = typeof params.q === "string" ? params.q.trim().slice(0, 120) : ""
  const focus = typeof params.focus === "string" && /^R\d{4,}$/.test(params.focus) ? params.focus : undefined
  let inventory: InventoryItem[]
  let review: ReviewRecord[]
  let groups: Awaited<ReturnType<typeof groupOptions>>
  let mail: Awaited<ReturnType<typeof readConnection>>
  try {
    mail = (await readMe()).gmailImport ? await withLedger(readConnection, undefined, await currentViewer()) : null
    ;[inventory, review, groups] = await withLedger(async (db) => {
      const named = await chargeNames(db)
      return [
        (await listInventory(db)).map((item) => item.match ? { ...item, match: named(item.match) } : item),
        (await purchaseReview(db)).map((record) => ({ ...record, matches: record.matches.map(named) })),
        reviewView ? await groupOptions(db) : [],
      ]
    })
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  const has = (...texts: (string | null | undefined)[]) => !query || texts.join(" ").toLocaleLowerCase().includes(query.toLocaleLowerCase())
  const decisions = review.filter((record) => record.queue === "matches" || record.queue === "trips").length
  const heading = (
    <>
      <PageHeading title="Inventory" />
      {mail ? <div className="-mt-3 mb-4"><MailStatus connection={mail} /></div> : null}
      <Views review={reviewView} decisions={decisions} />
    </>
  )

  if (reviewView) {
    const records = review.filter((record) => has(record.id, record.merchant, record.subject, record.destination, ...record.lines.map((line) => line.description)))
      .sort((a, b) => reviewPriority(b.matches[0]) - reviewPriority(a.matches[0]))
    return (
      <>
        {heading}
        {review.length ? <div className="mb-4 flex"><SearchField query={query} label="Search receipts" keep={{ view: "review" }} /></div> : null}
        <PurchaseReview key={query} records={records} groups={groups} focus={focus} query={query} />
      </>
    )
  }

  const sort = parseInventorySort(params.sort)
  const owned = inventory.filter((item) => !item.archive)
  const counts = [...Map.groupBy(inventory, categoryOf)].map(([value, items]) => ({ value, count: items.filter((item) => !item.archive).length }))
    .sort((a, b) => Number(a.value === NO_CATEGORY) - Number(b.value === NO_CATEGORY) || b.count - a.count)
  const selection = parseSelection(params, { category: counts.map(({ value }) => value) })
  const sections: FilterSection[] = [{
    key: "category", label: "Categories", style: "strip", named: true, noun: ["item", "items"],
    options: counts.map(({ value, count }) => ({ value, count, label: value === NO_CATEGORY ? "No category" : value, mark: <ItemMark category={value} /> })),
  }]
  const rest = { q: query || undefined, sort: sort === "date-desc" ? undefined : sort }
  const filters = { base: "/inventory", selection, sections, rest, keep: { sort: rest.sort } }
  const matching = sortInventory(inventory.filter((item) => (!selection.category.length || selection.category.includes(categoryOf(item)))
    && has(item.name, item.merchant, ...item.variant)), sort)
  const filtered = matching.filter((item) => !item.archive)
  const archived = matching.filter((item) => item.archive)
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const page = Math.min(pages, Math.max(1, typeof params.page === "string" && /^\d{1,6}$/.test(params.page) ? Number(params.page) : 1))
  return (
    <>
      {heading}
      {inventory.length ? (
        <FilterScope selection={selection}>
          <div className="mb-3 flex"><SearchField query={query} label="Search items" keep={{ ...selection, sort: rest.sort }} /></div>
          <div className="mb-4"><FilterStrip {...filters} /></div>
          <AppliedFilters {...filters} extra={query ? [{ label: `“${query}”`, href: selectionHref("/inventory", selection, { sort: rest.sort }) }] : []} />
          {filtered.length ? <ItemTable items={filtered.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE)} total={filtered.length} base="/inventory" selection={selection} rest={rest} value={sort} /> : null}
        </FilterScope>
      ) : null}
      {filtered.length ? null : (
        <p className="rounded-xl border border-dashed p-6 text-center text-sm text-muted-foreground">{owned.length ? "No items match." : inventory.length ? "Everything here is archived." : "Nothing here yet. Items come from the order emails Gmail finds."}</p>
      )}
      {archived.length ? <ArchivedItems key={query} items={archived} open={Boolean(query)} /> : null}
      <Pager page={page} pages={pages} href={(p) => withParams("/inventory", { ...rest, ...selection }, { page: p > 1 ? String(p) : undefined })} />
    </>
  )
}
