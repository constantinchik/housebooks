import Link from "next/link"
import { Search as SearchIcon } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { AccountMark, GroupMark, Pager, accountLabel, kindLabel, periodLabel, withParams } from "@/components/finance/entity"
import { AppliedFilters, FilterButton, FilterScope, FilterSort, FilterStrip, SpendingToggle, type FilterSection } from "@/components/finance/filter-button"
import { PageDescription } from "@/components/layout/page/page-heading"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PageHeading } from "@/components/finance/page-heading"
import { loadAccountConfig } from "@/lib/finance/account-config"
import { categoryIndex } from "@/lib/finance/categories"
import { leftUnsorted, readCategories } from "@/lib/finance/category-list"
import { LeftUnsorted } from "@/components/finance/transactions/left-unsorted"
import { PAGE_SIZE, accountCounts, accountsInUse, countTransactions, queryTransactions, statementFacets, transactionCurrencies, transactionKinds } from "@/lib/finance/entities"
import { parseSelection, type FilterSelection } from "@/lib/finance/filter-selection"
import { hidesNonSpending, parseTransactionFilter, parseTransactionSort, type Search } from "@/lib/finance/filters"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { groupOptions, listGroups } from "@/lib/finance/groups"
import { merchantLabel } from "@/lib/finance/merchants"
import { merchantNames } from "@/lib/finance/names"
import { colorOf } from "@/lib/finance/view"
import { BulkBar, SelectionProvider } from "@/components/finance/selection"
import { TransactionList } from "@/components/finance/transactions/transaction-list"

export const dynamic = "force-dynamic"

export default async function TransactionsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const search = await searchParams
  const { page, ...wanted } = parseTransactionFilter(search)
  const { sort, order } = parseTransactionSort(search.sort)
  const presentation = await loadAccountConfig()
  let data
  try {
    data = (await withLedger(async (db) => {
      const facets = (await statementFacets(db)), kinds = (await transactionKinds(db)), currencies = (await transactionCurrencies(db))
      const options = (await groupOptions(db)), allGroups = (await listGroups(db, { archived: true }))
      const categories = categoryIndex(await readCategories(db))
      const chosen = parseSelection(search, {
        account: facets.accounts.map((a) => a.id), category: ["needs-review", ...categories.buckets.map(categories.slug)], group: allGroups.map((g) => g.id),
        kind: kinds, currency: currencies, overridden: ["1"], nonspending: ["show", "hide"],
      })
      const spendingOnly = hidesNonSpending({ view: chosen.nonspending[0], kinds: chosen.kind, statement: wanted.statement })
      const filter = { ...wanted, ...chosen, overridden: wanted.overridden, spendingOnly }
      const result = (await queryTransactions(db, filter, { page, sort, order, pageSize: PAGE_SIZE }))
      const hidden = spendingOnly ? (await countTransactions(db, { ...filter, spendingOnly: false })) - result.total : 0
      // A name is shown as written; only a merchant key from a statement needs making readable.
      const named = filter.merchant !== undefined && [...(await merchantNames(db)).values()].some((m) => m.name === filter.merchant)
      const left = chosen.category.some((c) => c === "needs-review" || c === "uncategorized") ? await leftUnsorted(db) : undefined
      return { left, categories, hidden, named, counts: (await accountCounts(db, filter)), used: (await accountsInUse(db)), facets, kinds, currencies, options, allGroups, chosen, filter, result }
    }))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  const { left, categories, result, hidden, named, counts, used, facets, kinds, currencies, options, allGroups, chosen, filter } = data
  const addTo = typeof search.addTo === "string" ? options.find((g) => g.id === search.addTo) : undefined
  // Removing from "this group" only makes sense while exactly one is shown.
  const currentGroup = chosen.group.length === 1 ? allGroups.find((g) => g.id === chosen.group[0]) : undefined
  const editing = search.edit === "1" || Boolean(addTo)
  const selection: FilterSelection = { ...chosen, from: filter.from ? [filter.from] : [], to: filter.to ? [filter.to] : [] }
  const keep: Search = { sort: sort === "date" && order === "desc" ? undefined : `${sort}-${order}`, addTo: addTo?.id, edit: editing ? "1" : undefined }
  // Set by links from other pages, not in the filter dialog.
  const linked: Search = { statement: filter.statement?.toString(), merchant: filter.merchant, month: filter.months }
  const rest: Search = { ...keep, ...linked, q: filter.q }
  const current: Search = { ...rest, ...selection }
  const without = (changes: Search) => withParams("/transactions", current, changes)
  const extra = [
    ...(filter.q ? [{ label: `“${filter.q}”`, href: without({ q: undefined }) }] : []),
    ...(filter.statement !== undefined ? [{ label: `Statement #${filter.statement}`, href: without({ statement: undefined }) }] : []),
    ...(filter.merchant ? [{ label: named ? filter.merchant : merchantLabel(filter.merchant), href: without({ merchant: undefined }) }] : []),
    ...(filter.months?.length ? [{ label: filter.months.length === 1 ? periodLabel(filter.months[0]) : `${filter.months.length} months`, href: without({ month: undefined }) }] : []),
  ]
  // Only accounts that can match, busiest first; one chosen by a link shows even without transactions.
  const accounts = [...used, ...chosen.account.filter((id) => !used.includes(id))].flatMap((id) => facets.accounts.find((a) => a.id === id) ?? [])
  const sections: FilterSection[] = [
    { key: "dates", label: "Dates", style: "dates" },
    { key: "kind", label: "Type", style: "pills", options: kinds.map((k) => ({ value: k, label: kindLabel(k) })) },
    { key: "currency", label: "Currency", style: "pills", options: currencies.length > 1 ? currencies.map((c) => ({ value: c, label: c })) : [] },
    { key: "overridden", label: "Corrections", style: "pills", options: [{ value: "1", label: "Changed by you" }] },
    { key: "account", label: "Accounts", style: "strip", options: accounts.map((a) => ({ value: a.id, count: counts[a.id] ?? 0, label: accountLabel(a.name, presentation[a.id]), mark: <AccountMark id={a.id} institution={a.institution} presentation={presentation[a.id]} /> })) },
    { key: "category", label: "Categories", style: "rows", options: [{ value: "needs-review", label: "Needs review" }, ...categories.buckets.map((b) => ({ value: categories.slug(b), label: categories.name(b), mark: <span className="size-2.5 shrink-0 rounded-full" style={{ background: colorOf(b) }} aria-hidden /> }))] },
    { key: "group", label: "Groups", style: "rows", options: allGroups.map((g) => ({ value: g.id, label: `${g.name}${g.archived ? " (archived)" : ""}`, mark: <GroupMark group={g} /> })) },
  ]
  const filters = { base: "/transactions", selection, sections, rest, keep }
  const filtered = extra.length > 0 || Object.entries(selection).some(([key, values]) => key !== "nonspending" && values.length)
  const matching = `${result.total.toLocaleString("en-CA")} transaction${result.total === 1 ? "" : "s"}`
  const summary = `${matching}${filtered ? " match" : ""}${hidden ? ` · ${hidden.toLocaleString("en-CA")} non-spending hidden` : ""}`
  const actions = { groups: options, defaultGroup: addTo?.id, currentGroup: currentGroup ? { id: currentGroup.id, name: currentGroup.name } : undefined }


  return (
    <>
      <PageHeading title="Transactions">
        <Button variant="outline" asChild>
          <Link href={withParams("/transactions", current, { edit: editing ? undefined : "1", addTo: editing ? undefined : addTo?.id, page: result.page > 1 ? String(result.page) : undefined })}>
            {editing ? "Done" : "Select"}
          </Link>
        </Button>
      </PageHeading>
      <FilterScope selection={selection}>
      <div className="mb-3 flex items-center gap-2">
        <form key={filter.q ?? ""} method="get" action="/transactions" role="search" className="relative min-w-0 flex-1 sm:max-w-md">
          <SearchIcon className="pointer-events-none absolute top-2.5 left-3 size-4 text-muted-foreground" aria-hidden />
          <Input type="search" name="q" defaultValue={filter.q} placeholder="Search" className="h-9 pl-9" aria-label="Search descriptions" maxLength={100} />
          {Object.entries({ ...keep, ...linked, ...selection }).flatMap(([name, value]) => [value ?? []].flat().map((v) => <input key={`${name}-${v}`} type="hidden" name={name} value={v} />))}
          <button type="submit" className="sr-only">Search</button>
        </form>
        <div className="ml-auto">
          <FilterSort base="/transactions" selection={selection} rest={rest} value={`${sort}-${order}`} />
        </div>
      </div>
      <div className="mb-3"><FilterStrip {...filters} /></div>
      {/* What narrows the list and what is narrowing it now, together. */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <FilterButton {...filters} done={`Show ${matching}`} />
        <SpendingToggle base="/transactions" selection={selection} rest={rest} on={Boolean(filter.spendingOnly)} statement={filter.statement} />
        <AppliedFilters {...filters} extra={extra} className="contents" />
      </div>
      </FilterScope>
      {left?.mine ? <LeftUnsorted count={left.mine} ai={left.ai} /> : null}
      <PageDescription className="mb-2">{summary}</PageDescription>
      {addTo ? (
        <p className="mb-3 rounded-md border border-primary/30 bg-primary-soft px-3 py-2 text-sm">
          Select transactions and choose Add to group to add them to <Link href={`/groups/${addTo.id}`} className="font-medium text-link hover:underline">{addTo.name}</Link>.
        </p>
      ) : null}
      <SelectionProvider key={withParams("/transactions", current, { page: String(result.page) })} ids={result.rows.map((row) => row.id)}>
        {editing && <BulkBar {...actions} />}
        <Card className="gap-0 overflow-hidden py-0 sm:py-0">
          {result.rows.length ? (
            <TransactionList selectable={editing} days={sort === "date"} rows={result.rows} presentation={presentation} groups={options} totals={{ label: "Net total", detail: "All matches", sums: result.sums }} />
          ) : <p className="px-3 py-8 text-center text-sm text-muted-foreground">
            No transactions match.
            {hidden ? <> <Link href={without({ nonspending: "show" })} className="text-link hover:underline">Show {hidden.toLocaleString("en-CA")} non-spending</Link></> : null}
          </p>}
        </Card>
        <Pager page={result.page} pages={result.pages} href={(p) => withParams("/transactions", current, { page: p > 1 ? String(p) : undefined })} />
      </SelectionProvider>
    </>
  )
}
