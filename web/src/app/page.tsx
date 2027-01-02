import Link from "next/link"
import { redirect } from "next/navigation"
import { cn } from "@/lib/utils"
import { CategoryName, CategoryTile, ChangeMark, changeTone, PartialMark } from "@/components/finance/marks"
import { HintRows, LineMark, Swatch } from "@/components/finance/hint-rows"
import { ChevronRight, Banknote, CalendarDays, MousePointerClick, Repeat, Store, ArrowDownWideNarrow, ChartColumn, CircleMinus } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Card, CardContent } from "@/components/ui/card"
import { CardHeading } from "@/components/finance/card-heading"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { MonthlyChart } from "@/components/finance/monthly-chart"
import { PageHeading } from "@/components/finance/page-heading"
import { RankedBars } from "@/components/finance/ranked-bars"
import { RegularMerchants } from "@/components/finance/regular-merchants"
import { ShowMore } from "@/components/finance/show-more"
import { Sparkline } from "@/components/finance/sparkline"
import { KpiRow, StatTile, spendDelta } from "@/components/finance/stat-tile"
import { loadCategories } from "@/lib/finance/category-list"
import {
  baseline,
  baselineLabel,
  bucketHistory,
  byMerchant,
  fullMonths,
  groupByMonth,
  monthQuality,
  paceSeries,
  regularMerchants,
  type MonthQuality,
} from "@/lib/finance/insights"
import { SetupCard } from "@/components/finance/setup-card"
import { financeApi } from "@/lib/finance/finance-api"
import { readMe, readSetup, type Setup } from "@/lib/finance/household"
import { currentView } from "@/lib/finance/person-view"
import { guidePending } from "@/lib/finance/setup"
import { LedgerError, allSpendingTransactions, latestTransactionDate, ledgerCoverage, monthlySummaries, withLedger } from "@/lib/finance/ledger"
import { merchantTransactionsHref } from "@/lib/finance/merchants"
import { formatCents, formatChange } from "@/lib/finance/money"
import { primaryCurrency, rankBuckets, type MonthSummary } from "@/lib/finance/summary"
import { chartRows, colorOf, dayLabel, monthLabel, neighbours, seriesFor, topBuckets, spendingHref } from "@/lib/finance/view"

export const dynamic = "force-dynamic"

/** For the admin's first steps: whether ChatGPT or Gmail is there; undefined for everyone else. */
async function anyConnection(): Promise<boolean | undefined> {
  if (!(await readMe()).admin) return undefined
  const status = await financeApi<{ ai: { connected: boolean }; google_client_id: string | null; screening_key: boolean }>("/services/status", {})
  return status.ok && (status.data.ai.connected || Boolean(status.data.google_client_id && status.data.screening_key))
}

export default async function OverviewPage() {
  let data: { guide: boolean; setup: Setup | null; summaries: MonthSummary[]; coverage: Awaited<ReturnType<typeof ledgerCoverage>>; spending: Awaited<ReturnType<typeof allSpendingTransactions>> }
  try {
    data = (await withLedger(async (db) => ({ guide: !(await currentView()) && (await guidePending(db)), setup: (await latestTransactionDate(db)) || (await currentView()) ? null : (await readSetup(db)), summaries: (await monthlySummaries(db)), coverage: (await ledgerCoverage(db)), spending: (await allSpendingTransactions(db)) })))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  if (data.guide) redirect("/setup") // the first time here; finishing or skipping it leads back
  const { summaries, coverage } = data
  const categories = await loadCategories()
  const currency = primaryCurrency(summaries)
  if (!currency) return data.setup ? <><PageHeading title="Welcome" /><SetupCard setup={data.setup} connections={await anyConnection()} /></> : <PageHeading title="Spending" total="No transactions yet." />

  const quality = (month: string) => monthQuality(month, coverage)
  const ranked = new Set(rankBuckets(summaries, currency))
  for (const bucket of categories.buckets) {
    if (summaries.some((summary) => summary.currency === currency && summary.buckets[bucket] !== 0)) ranked.add(bucket)
  }
  const series = seriesFor([...ranked], categories)
  const rows = chartRows(summaries, currency, series, 12, quality)
  const recent = fullMonths(summaries, currency, coverage)
  const typical = baseline(summaries, recent, currency)
  const window = baselineLabel(recent)
  const made = [...new Set([currency, ...data.spending.filter((r) => r.currency === currency).map((r) => r.original?.currency ?? currency)])]
  const byMonth = groupByMonth(data.spending.filter((r) => r.currency === currency))
  const mine = summaries.filter((s) => s.currency === currency)
  const newest = mine[0]
  const latestFull = mine.find((s) => s.month === recent[0])
  const totals = bucketHistory(summaries, "total", currency, coverage)

  // Month in progress: compare with where a typical month stands on the same day.
  const inProgress = newest && quality(newest.month) === "partial" && coverage.latest?.startsWith(newest.month) ? newest : undefined
  const lastDay = inProgress ? Number(coverage.latest!.slice(8, 10)) : undefined
  const typicalByNow = inProgress && lastDay ? paceSeries(inProgress.month, byMonth, undefined, recent, lastDay)[lastDay - 1]?.typical : undefined
  const topTypical = typical ? categories.buckets.filter((b) => typical.buckets[b] > 0).sort((a, b) => typical.buckets[b] - typical.buckets[a]).at(0) : undefined

  const merchants = byMerchant(recent.flatMap((m) => byMonth.get(m) ?? [])).slice(0, 10)
  const regulars = regularMerchants(byMonth, recent, Math.max(2, recent.length - 1))

  return (
    <div data-wide-page>
      <PageHeading title="Spending" />

      <KpiRow>
        <StatTile label="Typical month" value={typical ? formatCents(typical.total, currency) : "–"} detail={typical ? `average of ${window}` : "no full months yet"}>
          <Sparkline currency={currency} points={totals.map((p) => ({ label: p.label, amount: p.amount, emphasis: recent.includes(p.month), faded: p.quality !== "full" }))} />
        </StatTile>
        {latestFull ? (
          <Link href={spendingHref(latestFull.month)} className="contents">
            <StatTile label={monthLabel(latestFull.month)} value={formatCents(latestFull.total, currency)} delta={spendDelta(latestFull.total, typical?.total, "typical")} detail="last full month" />
          </Link>
        ) : null}
        {inProgress ? (
          <Link href={spendingHref(inProgress.month)} className="contents">
            <StatTile
              label={`${monthLabel(inProgress.month, "short")} so far`}
              value={formatCents(inProgress.total, currency)}
              delta={spendDelta(inProgress.total, typicalByNow, `typical by ${dayLabel(coverage.latest!)}`)}
              detail={typicalByNow !== undefined ? `typical by now ${formatCents(typicalByNow, currency)}` : `to ${dayLabel(coverage.latest!)}`}
            />
          </Link>
        ) : null}
        {topTypical && typical ? (
          <StatTile
            label="Biggest category"
            value={categories.name(topTypical)}
            icon={<CategoryTile bucket={topTypical} className="size-7" />}
            detail={`${formatCents(typical.buckets[topTypical], currency)} a month · ${Math.round((typical.buckets[topTypical] / typical.total) * 100)}% of typical`}
          />
        ) : null}
      </KpiRow>

      <div className="mb-6 grid gap-6 wide:grid-cols-[3fr_2fr] [&>*]:min-w-0">
      <Card>
        <CardHeading title="By category" info={<HintRows
          rows={[
            { mark: <MousePointerClick />, term: "Click", text: "a month to see its breakdown" },
            { mark: <CircleMinus />, term: "Left out:", text: "transfers and card payments" },
            rows.some((r) => r.quality !== "full") && { mark: <PartialMark />, term: "Faded:", text: "a partial month, or one without every account" },
            !!typical && { mark: <LineMark dashed />, term: "Typical:", text: "your usual month" },
          ]}
        />} />
        <CardContent>
          <MonthlyChart rows={rows} series={series} currency={currency} average={typical ? { value: typical.total, label: "Typical" } : undefined} legend={!typical} />
        </CardContent>
      </Card>

      {typical ? <CategoryTrends summaries={summaries} currency={currency} coverage={coverage} typical={typical} latestFull={recent[0]} window={window} /> : null}
      </div>

      {recent.length ? (
        <div className="mb-6 grid gap-6 lg:grid-cols-2 [&>*]:min-w-0">
          <Card>
            <CardHeading title="Top merchants" info={<HintRows rows={[
              { mark: <Store />, term: "Where", text: "the money went" },
              { mark: <ArrowDownWideNarrow />, term: "Biggest first" },
              { mark: <CalendarDays />, term: `Last ${recent.length} full months:`, text: window },
            ]} />} />
            <CardContent>
              <RankedBars shops currency={currency} rows={merchants.map((m) => ({ ...m, href: merchantTransactionsHref(m.key, made, recent), detail: `${formatCents(Math.round(m.total / recent.length), currency)}/mo` }))} />
            </CardContent>
          </Card>
          <Card>
            <CardHeading title="Regular charges" info={<HintRows rows={[
              { mark: <Banknote />, term: "Amount:", text: "the typical month" },
              { mark: <Repeat />, term: "Listed", text: `when charged in at least ${Math.max(2, recent.length - 1)} of the last ${recent.length} full months` },
              { mark: <Swatch className="size-2.5 rounded-xs bg-primary" />, term: "Filled:", text: "charged that month" },
              { mark: <Swatch className="size-2.5 rounded-xs border border-muted-foreground/40" />, term: "Empty:", text: "no charge" },
            ]} />} />
            <CardContent className="px-2 sm:px-6">
              <RegularMerchants rows={regulars} months={recent} currency={currency} currencies={made} />
            </CardContent>
          </Card>
        </div>
      ) : null}

      <h2 className="eyebrow mb-3">Months</h2>
      <ShowMore visible={4} noun="earlier months" className="grid gap-2 wide:grid-cols-2" as="ul">
        {summaries.map((summary) => (
          <MonthRow key={`${summary.month}-${summary.currency}`} summary={summary} summaries={summaries} primary={currency} quality={quality(summary.month)} latest={coverage.latest} />
        ))}
      </ShowMore>
    </div>
  )
}

/** Small multiples: one tile per category, same scale per tile, coloured as in the stacked chart. */
async function CategoryTrends({ summaries, currency, coverage, typical, latestFull, window }: {
  summaries: MonthSummary[]; currency: string; coverage: Awaited<ReturnType<typeof ledgerCoverage>>
  typical: NonNullable<ReturnType<typeof baseline>>; latestFull: string; window: string
}) {
  const latest = summaries.find((s) => s.month === latestFull && s.currency === currency)!
  const categories = await loadCategories()
  const buckets = categories.buckets.filter((b) => typical.buckets[b] !== 0 || latest.buckets[b] !== 0).sort((a, b) => typical.buckets[b] - typical.buckets[a])
  return (
    <Card>
      <CardHeading title="Category trends" info={<HintRows rows={[
        { mark: <ChartColumn />, term: "Bars:", text: "the last 12 months of each category" },
        { mark: <ChangeMark direction="up" />, term: "Up:", text: `${monthLabel(latestFull, "short")} was above its typical month` },
        { mark: <ChangeMark direction="down" />, term: "Down:", text: "it was below" },
        { mark: <CalendarDays />, term: "Typical:", text: `the average month (${window})` },
      ]} />} />
      <CardContent className="@container">
        <div className="grid grid-cols-2 gap-2 @min-[34rem]:grid-cols-3 @min-[52rem]:grid-cols-4">
          {buckets.map((bucket) => {
            const history = bucketHistory(summaries, bucket, currency, coverage)
            const change = formatChange(latest.buckets[bucket], typical.buckets[bucket] > 0 ? typical.buckets[bucket] : undefined)
            const color = colorOf(bucket)
            const direction = change?.startsWith("+") ? "up" : change?.startsWith("-") ? "down" : "flat"
            return (
              <Link key={bucket} href={spendingHref(latestFull, categories.slug(bucket))} className="rounded-lg border border-border px-3 py-2.5 transition-colors hover:bg-muted">
                <div className="flex items-center gap-1.5 text-xs">
                  <CategoryTile bucket={bucket} />
                  <span className="min-w-0 wrap-anywhere font-medium">{categories.name(bucket)}</span>
                </div>
                <div className="mt-1 font-mono text-sm font-semibold">{formatCents(typical.buckets[bucket], currency)}<span className="font-normal text-muted-foreground">/mo</span></div>
                <div className="font-mono text-[11px] text-muted-foreground">
                  {monthLabel(latestFull, "short")}: {formatCents(latest.buckets[bucket], currency)}
                  {change ? <span className={cn("ml-1.5 inline-flex items-center gap-1 whitespace-nowrap", changeTone[direction])}><ChangeMark direction={direction} className="size-3" label="Change" />{change}</span> : null}
                </div>
                <Sparkline className="mt-1.5 h-8" color={color} currency={currency} points={history.map((p) => ({ label: p.label, amount: p.amount, emphasis: true, faded: p.quality !== "full" }))} />
              </Link>
            )
          })}
        </div>
      </CardContent>
    </Card>
  )
}

const QUALITY_NOTE: Record<Exclude<MonthQuality, "full">, string> = { partial: "partial", limited: "few accounts" }

function MonthRow({ summary, summaries, primary, quality, latest }: { summary: MonthSummary; summaries: MonthSummary[]; primary: string; quality: MonthQuality; latest?: string }) {
  const { older } = neighbours(summaries, summary.month, summary.currency)
  const previous = summaries.find((s) => s.month === older && s.currency === summary.currency)
  const change = quality === "full" ? formatChange(summary.total, previous?.total) : null
  const top = topBuckets(summary)
  const inProgress = quality === "partial" && latest?.startsWith(summary.month)
  return (
    <li>
      <Link href={spendingHref(summary.month)} className="group flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-3 sm:gap-4 sm:px-4 transition-colors hover:bg-muted">
        <div className="min-w-0 sm:w-28 sm:shrink-0">
          <div className="font-mono text-sm font-medium">{monthLabel(summary.month, "short")}</div>
          {summary.currency !== primary ? <div className="font-mono text-[11px] text-muted-foreground">{summary.currency}</div> : null}
          {quality !== "full" ? <Badge variant="outline" className="mt-1">{QUALITY_NOTE[quality]}</Badge> : null}
        </div>
        <div className="hidden min-w-0 flex-1 flex-wrap gap-x-3 gap-y-1 sm:flex">
          {top.map((bucket) => (
            <span key={bucket} className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
              <CategoryTile bucket={bucket} className="size-5" />
              <CategoryName bucket={bucket} />
            </span>
          ))}
        </div>
        <div className="ml-auto text-right">
          <div className="font-mono text-sm font-semibold tabular-nums">{formatCents(summary.total, summary.currency)}</div>
          <div className="font-mono text-[11px] text-muted-foreground tabular-nums">{inProgress ? `to ${dayLabel(latest!)}` : change ? `${change} vs prev.` : " "}</div>
        </div>
        <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" aria-hidden />
      </Link>
    </li>
  )
}
