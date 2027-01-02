import Link from "next/link"
import { cn } from "@/lib/utils"
import { HintRows, LineMark, Swatch } from "@/components/finance/hint-rows"
import { notFound } from "next/navigation"
import { ChevronRight, CalendarDays, Hourglass, MousePointerClick, Undo2 } from "lucide-react"
import { Card, CardContent } from "@/components/ui/card"
import { CardHeading } from "@/components/finance/card-heading"
import { OtherCurrency } from "@/components/finance/other-currency"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Crumbs, accountColor, accountLabel } from "@/components/finance/entity"
import { ColumnChart } from "@/components/finance/column-chart"
import { CategoryTile } from "@/components/finance/marks"
import { DonutChart } from "@/components/finance/donut-chart"
import { DeltaBars } from "@/components/finance/delta-bars"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PaceChart } from "@/components/finance/pace-chart"
import { MonthPager, PageHeading } from "@/components/finance/page-heading"
import { RankedBars } from "@/components/finance/ranked-bars"
import { KpiRow, StatTile, spendDelta } from "@/components/finance/stat-tile"
import type { GroupOption } from "@/components/finance/transactions/group-chip"
import { TransactionList } from "@/components/finance/transactions/transaction-list"
import { TransactionsCard } from "@/components/finance/transactions/transactions-card"
import { loadAccountConfig, type AccountPresentation } from "@/lib/finance/account-config"
import { NOT_SPENDING_LABELS, UNCATEGORIZED, isSpendingKind } from "@/lib/finance/categories"
import { loadCategories } from "@/lib/finance/category-list"
import { queryTransactions, type EntityTransaction } from "@/lib/finance/entities"
import { groupOptions } from "@/lib/finance/groups"
import {
  baseline,
  baselineLabel,
  byAccount,
  byDay,
  byMerchant,
  byWeekday,
  categoryDeltas,
  fullMonths,
  groupByMonth,
  monthQuality,
  paceSeries,
  type Baseline,
} from "@/lib/finance/insights"
import { LedgerError, inView, allSpendingTransactions, ledgerCoverage, monthlySummaries, withLedger, type LedgerTransaction } from "@/lib/finance/ledger"
import { formatCents } from "@/lib/finance/money"
import { isMonth, primaryCurrency, type MonthSummary } from "@/lib/finance/summary"
import { colorOf, dayLabel, monthLabel, neighbours, seriesFor, type Series, spendingHref } from "@/lib/finance/view"

export const dynamic = "force-dynamic"

export default async function MonthPage({ params }: { params: Promise<{ month: string }> }) {
  const { month } = await params
  if (!isMonth(month)) notFound()
  let data: { summaries: MonthSummary[]; spending: LedgerTransaction[]; month: EntityTransaction[]; groups: GroupOption[]; coverage: Awaited<ReturnType<typeof ledgerCoverage>> }
  try {
    data = (await withLedger(async (db) => ({
      summaries: (await monthlySummaries(db)),
      spending: (await allSpendingTransactions(db)),
      month: (await queryTransactions(db, { months: [month] }, { pageSize: 10000 })).rows.map(await inView(db)),
      groups: (await groupOptions(db)),
      coverage: (await ledgerCoverage(db)),
    })))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  const { summaries, coverage } = data
  const presentation = await loadAccountConfig()
  const current = summaries.filter((s) => s.month === month)
  if (!current.length) notFound()
  const primary = primaryCurrency(summaries)!
  const { older, newer } = neighbours(summaries, month, primary)
  const monthRows = data.spending.filter((r) => r.date.startsWith(month))

  return (
    <div data-wide-page>
      <PageHeading
        eyebrow={<Crumbs items={[{ label: "Spending", href: "/" }]} />}
        title={monthLabel(month)}
        total={<QualityNote month={month} coverage={coverage} />}
      >
        <MonthPager older={older} newer={newer} href={(m) => spendingHref(m)} olderLabel={older ? monthLabel(older, "short") : undefined} newerLabel={newer ? monthLabel(newer, "short") : undefined} />
      </PageHeading>

      {[...current].sort((a, b) => Number(b.currency === primary) - Number(a.currency === primary)).map((summary, i) => {
        const rows = monthRows.filter((r) => r.currency === summary.currency)
        const view = (
          <CurrencyMonth
            key={summary.currency}
            summary={summary}
            summaries={summaries}
            coverage={coverage}
            rows={rows}
            list={data.month.filter((r) => isSpendingKind(r.kind) && r.currency === summary.currency)}
            groups={data.groups}
            all={data.spending.filter((r) => r.currency === summary.currency)}
            showCurrency={i > 0}
            presentation={presentation}
          />
        )
        return i === 0 ? view : <OtherCurrency key={summary.currency} currency={summary.currency} cents={summary.total} count={rows.length}>{view}</OtherCurrency>
      })}

      <NotSpending rows={data.month.filter((r) => !isSpendingKind(r.kind))} presentation={presentation} groups={data.groups} />
    </div>
  )
}

/** The typical tile's own value is the reference, so say whose change it is. */
function spentAgainst(spent: number, typical: number) {
  const delta = spendDelta(spent, typical, "this")
  return delta ? { ...delta, text: `Spent ${delta.text}` } : undefined
}

function QualityNote({ month, coverage }: { month: string; coverage: Awaited<ReturnType<typeof ledgerCoverage>> }) {
  const quality = monthQuality(month, coverage)
  if (quality === "partial") {
    const inside = coverage.latest?.startsWith(month)
    return <>Partial month · statements {inside ? `to ${dayLabel(coverage.latest!)}` : `from ${dayLabel(coverage.earliest!)}`}</>
  }
  if (quality === "limited") return <>Only {coverage.accounts[month] ?? 0} accounts imported for this month, so totals are incomplete</>
  return <>{coverage.accounts[month] ?? 0} accounts</>
}

async function CurrencyMonth({ summary, summaries, coverage, rows, list, groups, all, showCurrency, presentation }: {
  summary: MonthSummary; summaries: MonthSummary[]; coverage: Awaited<ReturnType<typeof ledgerCoverage>>
  rows: LedgerTransaction[]; list: EntityTransaction[]; groups: GroupOption[]; all: LedgerTransaction[]; showCurrency: boolean
  presentation: Record<string, AccountPresentation>
}) {
  const { currency, month } = summary
  const { older } = neighbours(summaries, month, currency)
  const previous = summaries.find((s) => s.month === older && s.currency === currency)
  const typicalMonths = fullMonths(summaries, currency, coverage, month)
  const typical = baseline(summaries, typicalMonths, currency)
  const window = baselineLabel(typicalMonths)
  const inProgress = coverage.latest?.startsWith(month) && monthQuality(month, coverage) === "partial"
  const lastDay = inProgress ? Number(coverage.latest!.slice(8, 10)) : undefined
  const pace = paceSeries(month, groupByMonth(all), previous?.month, typicalMonths, lastDay)
  const typicalByNow = lastDay ? pace[lastDay - 1]?.typical : typical?.total
  const series = seriesFor(Object.keys(summary.buckets).filter((bucket) => summary.buckets[bucket] !== 0), await loadCategories())
  const days = byDay(rows, month)
  const busiest = [...days].sort((a, b) => b.total - a.total)[0]
  const spendRows = rows.filter((r) => r.amount > 0)
  const institutions = new Map(rows.map((r) => [r.accountId, r.institution]))
  const accounts = byAccount(rows).map((account) => {
    const look = presentation[account.key]
    return {
      ...account,
      label: accountLabel(account.label, look),
      color: accountColor(institutions.get(account.key) ?? account.label, look),
      href: `/accounts/${encodeURIComponent(account.key)}`,
    }
  })
  const suffix = showCurrency ? ` · ${currency}` : ""

  return (
    // Wide: transactions stand beside everything else, level with the tiles.
    <div className="grid grid-cols-[minmax(0,1fr)] items-start wide:grid-cols-[5fr_3fr] wide:gap-x-6">
      <div className="min-w-0">
      <KpiRow>
        <StatTile
          label={inProgress ? "Spent so far" : "Spent"}
          value={formatCents(summary.total, currency)}
          delta={previous && !inProgress ? spendDelta(summary.total, previous.total, monthLabel(previous.month, "short")) : undefined}
          detail={previous ? `${monthLabel(previous.month, "short")}: ${formatCents(previous.total, currency)}` : undefined}
        />
        <StatTile
          label={inProgress ? `Typical by ${dayLabel(coverage.latest!)}` : "Typical month"}
          value={typicalByNow !== undefined ? formatCents(typicalByNow, currency) : "–"}
          delta={typicalByNow !== undefined ? spentAgainst(summary.total, typicalByNow) : undefined}
          detail={window ? `average of ${window}` : "no earlier full months"}
        />
        <StatTile
          label="Transactions"
          value={String(rows.length)}
          detail={spendRows.length ? `average ${formatCents(Math.round(spendRows.reduce((s, r) => s + r.amount, 0) / spendRows.length), currency)} per purchase` : undefined}
        />
        <StatTile
          label="Busiest day"
          value={busiest && busiest.total > 0 ? formatCents(busiest.total, currency) : "–"}
          detail={busiest && busiest.total > 0 ? `${dayLabel(`${month}-${busiest.key.padStart(2, "0")}`)} · ${busiest.count} ${busiest.count === 1 ? "transaction" : "transactions"}` : undefined}
        />
      </KpiRow>

      <div className="mb-6 grid gap-6 lg:grid-cols-2 [&>*]:min-w-0">
      <Card className={cn(typical && "lg:col-span-2")}>
        <CardHeading title={`Spending pace${suffix}`} info={<HintRows rows={[
          { mark: <LineMark color="var(--series-single)" />, term: "This month:", text: "the running total, day by day" },
          { mark: <LineMark />, term: "Grey:", text: "last month" },
          { mark: <LineMark dashed />, term: "Dashed:", text: "a typical month" },
        ]} />} />
        <CardContent>
          <PaceChart
            points={pace}
            currency={currency}
            labels={{ current: monthLabel(month, "short"), previous: previous ? monthLabel(previous.month, "short") : undefined, typical: typical ? `Typical (${window})` : undefined }}
          />
        </CardContent>
      </Card>

        <CategoryTable summary={summary} rows={rows} series={series} showCurrency={showCurrency} />
        {typical ? <VersusTypical summary={summary} typical={typical} window={window} partial={Boolean(inProgress)} /> : null}
        <Card>
          <CardHeading title={`When${suffix}`} />
          <CardContent>
            <Tabs defaultValue="day">
              <TabsList>
                <TabsTrigger value="day">By day</TabsTrigger>
                <TabsTrigger value="weekday">By weekday</TabsTrigger>
              </TabsList>
              <TabsContent value="day">
                <ColumnChart columns={days} currency={currency} tickInterval="preserveStartEnd" className="h-52 lg:h-80" />
              </TabsContent>
              <TabsContent value="weekday">
                <ColumnChart columns={byWeekday(rows)} currency={currency} className="h-52 lg:h-80" />
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
        <Card>
          <CardHeading title={`Where${suffix}`} />
          <CardContent>
            <Tabs defaultValue="merchants">
              <TabsList>
                <TabsTrigger value="merchants">Merchants</TabsTrigger>
                <TabsTrigger value="accounts">Accounts</TabsTrigger>
              </TabsList>
              <TabsContent value="merchants">
                <RankedBars currency={currency} shops rows={byMerchant(rows).slice(0, 8)} />
              </TabsContent>
              <TabsContent value="accounts" className="grid gap-4">
                <DonutChart
                  className="mx-auto size-40"
                  currency={currency}
                  centerLabel={`${accounts.length} ${accounts.length === 1 ? "account" : "accounts"}`}
                  slices={accounts.map((a) => ({ key: a.key, label: a.label, value: a.total, color: a.color }))}
                />
                <RankedBars currency={currency} rows={accounts} />
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
      </div>

      </div>
      <TransactionsCard title={`Transactions${suffix}`} rows={list} currency={currency} presentation={presentation} groups={groups} empty={`Nothing in ${monthLabel(month)}.`} />
    </div>
  )
}

async function VersusTypical({ summary, typical, window, partial }: { summary: MonthSummary; typical: Baseline; window: string; partial: boolean }) {
  const categories = await loadCategories()
  const deltas = categoryDeltas(summary, typical).filter((d) => d.delta !== 0)
  return (
    <Card>
      <CardHeading title="Compared with typical" info={<HintRows
        rows={[
          { mark: <Swatch colors={["var(--diverge-over)"]} />, term: "Red:", text: "more than typical" },
          { mark: <Swatch colors={["var(--diverge-under)"]} />, term: "Blue:", text: "less than typical" },
          { mark: <CalendarDays />, term: "Typical:", text: `the average month (${window})` },
          partial && { mark: <Hourglass />, term: "Still in progress,", text: "so most bars lean below" },
        ]}
      />} />
      <CardContent>
        <DeltaBars
          currency={summary.currency}
          rows={deltas.map((d) => ({ key: d.bucket, label: categories.name(d.bucket), delta: d.delta, amount: d.amount, typical: d.typical, href: spendingHref(summary.month, categories.slug(d.bucket)) }))}
        />
      </CardContent>
    </Card>
  )
}

async function CategoryTable({ summary, rows, series, showCurrency }: { summary: MonthSummary; rows: LedgerTransaction[]; series: Series[]; showCurrency: boolean }) {
  const counts = new Map<string, number>()
  for (const row of rows) counts.set(row.bucket, (counts.get(row.bucket) ?? 0) + 1)
  const categories = await loadCategories()
  const buckets = categories.buckets.filter((b) => summary.buckets[b] !== 0 || (b !== UNCATEGORIZED && counts.get(b))).sort((a, b) => summary.buckets[b] - summary.buckets[a])
  const max = Math.max(1, ...buckets.map((b) => Math.abs(summary.buckets[b])))
  return (
    <Card>
      <CardHeading title={`By category${showCurrency ? ` · ${summary.currency}` : ""}`} info={<HintRows rows={[
        { mark: <Undo2 />, term: "Refunds", text: "come off their own category" },
        { mark: <MousePointerClick />, term: "Select", text: "a category to see its transactions" },
      ]} />} />
      <CardContent className="px-2 sm:px-6">
        <DonutChart
          className="mx-auto mb-2 size-44"
          currency={summary.currency}
          centerValue={summary.total}
          centerLabel="spent"
          slices={series.map((s) => ({ key: s.key, label: s.label, value: s.buckets.reduce((sum, b) => sum + Math.max(0, summary.buckets[b]), 0), color: s.color }))}
        />
        <Table className="table-fixed">
          <colgroup>
            <col />
            <col className="w-24" />
            <col className="hidden w-16 sm:table-column" />
            <col className="w-6" />
          </colgroup>
          <TableHeader>
            <TableRow>
              <TableHead>Category</TableHead>
              <TableHead className="text-right">Amount</TableHead>
              <TableHead className="hidden text-right sm:table-cell">Share</TableHead>
              <TableHead className="w-6" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {buckets.map((bucket) => {
              const amount = summary.buckets[bucket]
              const share = summary.total > 0 ? Math.round((amount / summary.total) * 1000) / 10 : null
              return (
                <TableRow key={bucket} className="group relative">
                  <TableCell className="py-2">
                    {/* Whole row is the link target; the anchor stretches over it. */}
                    <Link href={spendingHref(summary.month, categories.slug(bucket))} className="flex min-w-0 items-center gap-2 text-sm font-medium after:absolute after:inset-0">
                      <CategoryTile bucket={bucket} />
                      <span className="min-w-0 whitespace-normal wrap-anywhere">{categories.name(bucket)}</span>
                      <span className="shrink-0 font-mono text-[11px] font-normal text-muted-foreground">{counts.get(bucket) ?? 0}</span>
                    </Link>
                    <div className="mt-1.5 h-1.5 w-full rounded-full bg-muted" aria-hidden>
                      {amount > 0 ? <div className="h-1.5 rounded-full" style={{ width: `${(amount / max) * 100}%`, background: colorOf(bucket) }} /> : null}
                    </div>
                  </TableCell>
                  <TableCell className="py-2 text-right align-top font-mono tabular-nums">{formatCents(amount, summary.currency)}</TableCell>
                  <TableCell className="hidden py-2 text-right align-top font-mono text-muted-foreground tabular-nums sm:table-cell">{share === null ? "–" : `${share}%`}</TableCell>
                  <TableCell className="px-1 py-2 align-top"><ChevronRight className="size-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" aria-hidden /></TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  )
}

function NotSpending({ rows, presentation, groups: options }: { rows: EntityTransaction[]; presentation: Record<string, AccountPresentation>; groups: GroupOption[] }) {
  if (!rows.length) return null
  const groups = new Map<string, EntityTransaction[]>()
  for (const row of rows) groups.set(`${row.kind}|${row.currency}`, [...(groups.get(`${row.kind}|${row.currency}`) ?? []), row])
  return (
    <details className="group rounded-xl border border-border bg-card">
      <summary className="flex cursor-pointer list-none items-center gap-2 px-6 py-4 font-mono text-sm text-muted-foreground">
        <ChevronRight className="size-4 transition-transform group-open:rotate-90" aria-hidden />
        Not spending · {rows.length} movements (card payments, transfers, income, crypto)
      </summary>
      <div className="grid gap-6 px-2 pb-4 sm:px-6">
        {[...groups.entries()].map(([key, items]) => {
          const [kind, currency] = key.split("|")
          const total = items.reduce((sum, r) => sum + r.amount, 0)
          return (
            <div key={key}>
              <div className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 rounded-t-md border-b-2 border-input bg-muted px-2 py-2">
                <h3 className="text-sm font-semibold wrap-anywhere">{NOT_SPENDING_LABELS[kind] ?? kind}</h3>
                <p className="text-right">
                  <span className="block text-[11px] text-muted-foreground">Net total · {currency}</span>
                  <span className="block font-mono text-sm font-semibold tabular-nums">{formatCents(total, currency)}</span>
                </p>
              </div>
              <TransactionList rows={items} presentation={presentation} groups={options} year={false} />
            </div>
          )
        })}
      </div>
    </details>
  )
}

