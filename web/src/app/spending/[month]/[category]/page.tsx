import Link from "next/link"
import { CalendarDays, MousePointerClick } from "lucide-react"
import { HintRows, Swatch } from "@/components/finance/hint-rows"
import { Tip } from "@/components/finance/tip"
import { Crumbs } from "@/components/finance/entity"
import { notFound } from "next/navigation"
import { Card, CardContent } from "@/components/ui/card"
import { CardHeading } from "@/components/finance/card-heading"
import { OtherCurrency } from "@/components/finance/other-currency"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ColumnChart } from "@/components/finance/column-chart"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { CategoryTile } from "@/components/finance/marks"
import { MonthPager, PageHeading } from "@/components/finance/page-heading"
import { RankedBars } from "@/components/finance/ranked-bars"
import { KpiRow, StatTile, spendDelta } from "@/components/finance/stat-tile"
import type { GroupOption } from "@/components/finance/transactions/group-chip"
import { TransactionsCard } from "@/components/finance/transactions/transactions-card"
import { loadAccountConfig, type AccountPresentation } from "@/lib/finance/account-config"
import { queryTransactions, type EntityTransaction } from "@/lib/finance/entities"
import { groupOptions } from "@/lib/finance/groups"
import { isSpendingKind, type Bucket, type Categories } from "@/lib/finance/categories"
import { loadCategories } from "@/lib/finance/category-list"
import { baseline, baselineLabel, bucketHistory, byMerchant, fullMonths, monthQuality } from "@/lib/finance/insights"
import { LedgerError, inView, allSpendingTransactions, ledgerCoverage, monthlySummaries, withLedger, type LedgerTransaction } from "@/lib/finance/ledger"
import { formatCents } from "@/lib/finance/money"
import { isMonth, primaryCurrency, type MonthSummary } from "@/lib/finance/summary"
import { colorOf, monthLabel, neighbours, spendingHref } from "@/lib/finance/view"

export const dynamic = "force-dynamic"

export default async function CategoryPage({ params }: { params: Promise<{ month: string; category: string }> }) {
  const { month, category } = await params
  if (!isMonth(month)) notFound()
  let categories: Categories
  let data: undefined | { summaries: MonthSummary[]; spending: LedgerTransaction[]; list: EntityTransaction[]; groups: GroupOption[]; coverage: Awaited<ReturnType<typeof ledgerCoverage>> }
  try {
    categories = await loadCategories()
    const bucket = categories.fromSlug(category)
    data = !bucket ? undefined : (await withLedger(async (db) => ({ summaries: (await monthlySummaries(db)), spending: (await allSpendingTransactions(db)).filter((r) => r.bucket === bucket), list: (await queryTransactions(db, { months: [month] }, { pageSize: 10000 })).rows.filter((r) => isSpendingKind(r.kind) && r.bucket === bucket).map(await inView(db)), groups: (await groupOptions(db)), coverage: (await ledgerCoverage(db)) })))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  const bucket = categories.fromSlug(category)
  if (!data || !bucket) notFound()
  const { summaries, coverage } = data
  const presentation = await loadAccountConfig()
  const primary = primaryCurrency(summaries)
  if (!primary || !summaries.some((s) => s.month === month)) notFound()
  const { older, newer } = neighbours(summaries, month, primary)
  const rows = data.spending.filter((r) => r.date.startsWith(month))
  const currencies = [...new Set([primary, ...rows.map((r) => r.currency).sort()])]

  return (
    <div data-wide-page>
      <PageHeading eyebrow={<Crumbs items={[{ label: "Spending", href: "/" }, { label: monthLabel(month), href: spendingHref(month) }]} />} icon={<CategoryTile bucket={bucket} className="size-8" />} title={categories.name(bucket)}>
        <MonthPager older={older} newer={newer} href={(m) => spendingHref(m, categories.slug(bucket))} olderLabel={older ? monthLabel(older, "short") : undefined} newerLabel={newer ? monthLabel(newer, "short") : undefined} />
      </PageHeading>
      {currencies.map((currency, i) => {
        const mine = rows.filter((r) => r.currency === currency)
        const view = (
          <CategoryMonth
            key={currency}
            bucket={bucket}
            month={month}
            currency={currency}
            summaries={summaries}
            coverage={coverage}
            rows={mine}
            list={data.list.filter((r) => r.currency === currency)}
            groups={data.groups}
            presentation={presentation}
            all={data.spending.filter((r) => r.currency === currency)}
            showCurrency={i > 0}
          />
        )
        return i === 0 ? view : <OtherCurrency key={currency} currency={currency} cents={mine.reduce((sum, r) => sum + r.amount, 0)} count={mine.length}>{view}</OtherCurrency>
      })}
    </div>
  )
}

async function CategoryMonth({ bucket, month, currency, summaries, coverage, rows, list, groups, presentation, all, showCurrency }: {
  bucket: Bucket; month: string; currency: string; summaries: MonthSummary[]; coverage: Awaited<ReturnType<typeof ledgerCoverage>>
  rows: LedgerTransaction[]; list: EntityTransaction[]; groups: GroupOption[]; presentation: Record<string, AccountPresentation>; all: LedgerTransaction[]; showCurrency: boolean
}) {
  const summary = summaries.find((s) => s.month === month && s.currency === currency)
  const amount = rows.reduce((s, r) => s + r.amount, 0)
  const typicalMonths = fullMonths(summaries, currency, coverage, month)
  const typical = baseline(summaries, typicalMonths, currency)
  const window = baselineLabel(typicalMonths)
  const inProgress = coverage.latest?.startsWith(month) && monthQuality(month, coverage) === "partial"
  const color = colorOf(bucket), categories = await loadCategories()
  // The 12 months ending at the month in view.
  const history = bucketHistory(summaries.filter((s) => s.month <= month), bucket, currency, coverage)
  const recentRows = all.filter((r) => typicalMonths.includes(r.date.slice(0, 7)))
  const purchases = rows.filter((r) => r.amount > 0)
  const suffix = showCurrency ? ` · ${currency}` : ""

  return (
    <>
      {/* Wide: transactions stand beside everything else, level with the tiles. */}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start wide:grid-cols-[5fr_3fr] wide:gap-x-6">
      <div className="min-w-0">
      <KpiRow>
        <StatTile label={inProgress ? "So far" : "This month"} value={formatCents(amount, currency)} delta={typical && !inProgress ? spendDelta(amount, typical.buckets[bucket], "typical") : undefined} detail={monthLabel(month)} />
        <StatTile label="Typical month" value={typical ? formatCents(typical.buckets[bucket], currency) : "–"} detail={window ? `average of ${window}` : "no earlier full months"} />
        <StatTile label="Share of month" value={summary && summary.total > 0 ? `${Math.round((amount / summary.total) * 1000) / 10}%` : "–"} detail={summary ? `of ${formatCents(summary.total, currency)}` : undefined} />
        <StatTile
          label="Transactions"
          value={String(rows.length)}
          detail={purchases.length ? `average ${formatCents(Math.round(purchases.reduce((s, r) => s + r.amount, 0) / purchases.length), currency)}` : undefined}
        />
      </KpiRow>

      <div className="mb-6 grid gap-6 lg:grid-cols-[3fr_2fr] [&>*]:min-w-0">
      <Card>
        <CardHeading title={`${categories.name(bucket)} by month${suffix}`} info={<HintRows rows={[
          { mark: <Swatch colors={[color]} />, term: monthLabel(month, "short"), text: "is highlighted" },
          { mark: <CalendarDays />, term: "12 months", text: "up to it" },
          { mark: <MousePointerClick />, term: "Click", text: "a month to open it" },
        ]} />} />
        <CardContent>
          <ColumnChart
            className="h-56"
            tickInterval="preserveStartEnd"
            color={color}
            currency={currency}
            reference={typical && typical.buckets[bucket] > 0 ? { value: typical.buckets[bucket], label: "Typical" } : undefined}
            columns={history.map((p) => ({
              key: p.month,
              label: p.label,
              total: p.amount,
              emphasis: p.month === month,
              faded: p.quality !== "full",
              href: spendingHref(p.month, categories.slug(bucket)),
              note: p.quality === "full" ? undefined : p.quality === "partial" ? "partial month" : "few accounts",
            }))}
          />
        </CardContent>
      </Card>

        <Card>
          <CardHeading title={`Merchants${suffix}`} />
          <CardContent>
            <Tabs defaultValue="month">
              <TabsList>
                <TabsTrigger value="month">{monthLabel(month, "short")}</TabsTrigger>
                {typicalMonths.length ? <TabsTrigger value="recent"><Tip label={window}><span>Last {typicalMonths.length} full months</span></Tip></TabsTrigger> : null}
              </TabsList>
              <TabsContent value="month">
                <RankedBars currency={currency} color={color} shops rows={byMerchant(rows).slice(0, 8)} />
              </TabsContent>
              {typicalMonths.length ? (
                <TabsContent value="recent">
                  <RankedBars currency={currency} color={color} shops rows={byMerchant(recentRows).slice(0, 8).map((m) => ({ ...m, detail: `${formatCents(Math.round(m.total / typicalMonths.length), currency)}/mo` }))} />
                </TabsContent>
              ) : null}
            </Tabs>
          </CardContent>
        </Card>
      </div>
      </div>

      <TransactionsCard title={`Transactions${suffix}`} rows={list} currency={currency} presentation={presentation} groups={groups} empty={`Nothing in ${monthLabel(month)}.`} />
      </div>
    </>
  )
}
