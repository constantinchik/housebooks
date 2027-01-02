"use client"

import { ACTION_STATUS, ActionDot, BUCKET_COLORS, OWED_COLOR, PartialMark, PriceDot, VestingMark } from "@/components/finance/marks"
import { HintRows, Swatch } from "@/components/finance/hint-rows"
import Link from "next/link"
import { Fragment, useEffect, useMemo, useRef, useState } from "react"
import { SlidersHorizontal, TriangleAlert, ArrowUpFromLine, Equal, FileText, ListOrdered, MousePointerClick, Radio, Target, ChevronRight } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { Hint } from "@/components/finance/hint"
import { Tip as Label } from "@/components/finance/tip"
import { TipCard } from "@/components/finance/tip-card"
import { iconOnPhones, PageHeading } from "@/components/finance/page-heading"
import { cn } from "@/lib/utils"
import type { Action, Holding, NetWorthModel, Quote } from "@/lib/finance/networth"
import { compactMoney, daysUntil, holdingValue, isStale, money, pct, units as unitText, type Bucket } from "@/lib/finance/networth-values"
import { isCoin } from "@/lib/finance/currencies"
import { home } from "@/lib/finance/home"
import { ActionsDialog, ActionStateDialog, RoomBaselineDialog, ContributionDialog } from "./networth-dialogs"

const ACCOUNT_COLORS = { GROUP_RRSP: "#338ced", default: "#e24d8b" }
const accountColor = (plan?: string) => (plan === "GROUP_RRSP" ? ACCOUNT_COLORS.GROUP_RRSP : ACCOUNT_COLORS.default)
const bucketsFor = (invested: string): { key: Bucket; label: string }[] => [
  { key: "cash", label: "Cash" },
  { key: "registered", label: invested },
  { key: "equity", label: "Private holdings" },
  { key: "crypto", label: "Crypto" },
]

type Step = { label: string; amount_minor: number }
type PlanSummary = {
  plan: string
  year?: number
  missing_baseline?: boolean
  room_minor?: number
  used_minor?: number
  remaining_minor?: number
  deadline?: string | null
  steps?: Step[]
  warnings?: string[]
  note?: string
  next?: { date: string; room_minor?: number; up_to_minor?: number } | null
  lifetime?: { used_minor: number; limit_minor: number; participation_ends: string | null }
  by_account?: { account_id: string; account_name: string; plan: string; amount_minor: number; pending_minor: number }[]
}
type Match = { account_id: string; employer: string | null; account_name: string; received_minor: number; cap_minor: number; reached: string | null; year: number }
export type RoomResult = { personId: string; name: string; summary?: { plans: Record<string, PlanSummary>; matches: Match[] }; error?: string }

function useLiveQuotes(initial: Record<string, Quote>) {
  const [quotes, setQuotes] = useState(initial)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    let alive = true
    const tick = async () => {
      if (document.visibilityState !== "visible") return
      try {
        const response = await fetch("/api/quotes", { cache: "no-store" })
        if (response.ok && alive) setQuotes((await response.json()).quotes)
      } catch {
        /* keep the last quotes; staleness labels say so */
      }
      if (alive) setNow(Date.now())
    }
    const timer = setInterval(tick, 60_000)
    return () => {
      alive = false
      clearInterval(timer)
    }
  }, [])
  return { quotes, now }
}

/** The element's rendered width, so a chart can draw at 1:1 instead of scaling its text down. */
function useWidth<T extends HTMLElement>(fallback: number) {
  const ref = useRef<T>(null)
  const [width, setWidth] = useState(fallback)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    observer.observe(el)
    return () => observer.disconnect()
  }, [])
  return [ref, width] as const
}

/** A card's title that is its own hint. */
function Heading({ title, above, children }: { title: string; above?: boolean; children: React.ReactNode }) {
  return <div className="flex min-h-8 items-center"><h3 className="font-semibold"><Hint text={title} above={above}>{children}</Hint></h3></div>
}

function Tip({ children, content, className, style }: { children: React.ReactNode; content: React.ReactNode; className?: string; style?: React.CSSProperties }) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <div tabIndex={0} style={style} className={cn("outline-none focus-visible:ring-2 focus-visible:ring-ring", className)}>{children}</div>
      </TooltipTrigger>
      <TooltipContent className="max-w-80 p-3">{content}</TooltipContent>
    </Tooltip>
  )
}

function Rows({ title, rows, total, note }: { title: string; rows: [string, string, string?][]; total?: string; note?: string }) {
  return <TipCard title={title} rows={rows.map(([label, value, color]) => ({ key: label, label, value, color }))} total={total ? { label: "Total", value: total } : undefined} note={note || undefined} />
}

/** A horizontal bar of hoverable segments; the remainder (if any) is the dark "left" part. */
function SegmentBar({ parts, total, height = 14, rest }: { parts: { label: string; minor: number; color: string; style?: React.CSSProperties; tip: React.ReactNode }[]; total: number; height?: number; rest?: { tip: React.ReactNode } }) {
  const shown = parts.filter((p) => p.minor > 0)
  const used = shown.reduce((s, p) => s + p.minor, 0)
  const hover = "h-full transition-opacity group-hover/bar:opacity-45 hover:!opacity-100 focus-visible:!opacity-100"
  return (
    <div className="group/bar flex w-full gap-0.5 overflow-hidden rounded-[5px]" style={{ height }}>
      {shown.map((p) => (
        <Tip key={p.label} content={p.tip} className={hover} style={{ width: `${(p.minor / Math.max(total, used, 1)) * 100}%`, background: p.color, ...p.style }}>
          <span className="sr-only">{`${p.label}: ${money(p.minor)}`}</span>
        </Tip>
      ))}
      {rest && total > used ? <Tip content={rest.tip} className={cn(hover, "flex-1 bg-border")}><span className="sr-only">Room left</span></Tip> : null}
    </div>
  )
}

function Chip({ color, className }: { color: string; className?: string }) {
  return <span className={cn("inline-block size-2 shrink-0 rounded-[2px]", className)} style={{ background: color }} aria-hidden />
}

type Summary = { color: string; label: string; tag?: React.ReactNode; value: React.ReactNode; details?: React.ReactNode; info?: React.ReactNode }

function Tile({ color, label, tag, value, details, info }: Summary) {
  return (
    <Card className="gap-1 px-3 py-3 wrap-anywhere sm:gap-1 sm:px-4 sm:py-4">
      <div className="flex min-h-6 flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><Chip color={color} />{info ? <Hint small text={label}>{info}</Hint> : label}</span>
        {tag ? <span className="ml-auto">{tag}</span> : null}
      </div>
      <div className="font-mono text-xl font-semibold tabular-nums sm:text-2xl">{value}</div>
      {details}
    </Card>
  )
}

function SummaryRow({ color, label, tag, value, details, info }: Summary) {
  return (
    <div className="space-y-1 wrap-anywhere">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 text-sm">
        <span className="inline-flex items-center gap-2"><Chip color={color} />{info ? <Hint small text={label}>{info}</Hint> : label}{tag}</span>
        <span className="ml-auto font-mono font-semibold tabular-nums">{value}</span>
      </div>
      {details}
    </div>
  )
}

function Spark({ data }: { data: number[] }) {
  const w = 64, h = 22
  if (data.length < 2) {
    return <svg width={w} height={h} aria-label="No price history yet"><line x1="2" x2={w - 2} y1={h / 2} y2={h / 2} stroke="var(--border)" strokeDasharray="3 3" /></svg>
  }
  const min = Math.min(...data), max = Math.max(...data)
  const x = (i: number) => 2 + (i * (w - 4)) / (data.length - 1)
  const y = (v: number) => h - 3 - ((v - min) / Math.max(max - min, 1)) * (h - 6)
  const up = data[data.length - 1] >= data[0]
  const color = up ? "var(--success)" : "var(--destructive)"
  const d = data.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("")
  return (
    <svg width={w} height={h} aria-label={`30-day trend ${up ? "up" : "down"}`}>
      <path d={d} fill="none" stroke={color} strokeWidth={1.5} />
      <circle cx={x(data.length - 1)} cy={y(data[data.length - 1])} r={2.5} fill={color} />
    </svg>
  )
}

/** Plain text: price with its change since the last daily close, coloured by direction. */
function DayChange({ label, price, previous, digits }: { label: string; price: number; previous?: number; digits: number }) {
  const change = previous ? (price - previous) / previous : null
  return (
    <Label label={previous ? `Since the last close (${(previous / 1e6).toFixed(digits)})` : null}><span className="font-mono tabular-nums">
      {label} {(price / 1e6).toFixed(digits)}
      {change !== null ? <span className={cn("ml-1", change > 0 ? "text-success" : change < 0 ? "text-destructive" : "")}>{change > 0 ? "▲" : change < 0 ? "▼" : "•"} {Math.abs(change * 100).toFixed(2)}%</span> : null}
    </span></Label>
  )
}

/** One line that fades out; with `title`, the whole name is a tap or hover away. */
function Fade({ children, title, className }: { children: React.ReactNode; title?: string; className?: string }) {
  const line = <span className={cn("block overflow-hidden whitespace-nowrap [mask-image:linear-gradient(90deg,#000_85%,transparent)]", className)}>{children}</span>
  return title ? <Label label={title}>{line}</Label> : line
}

function Sub({ children }: { children?: React.ReactNode }) {
  return <span className="mt-0.5 block min-h-4 text-[11px] leading-4 text-muted-foreground">{children}</span>
}

function StatusBadge({ kind, children }: { kind: "live" | "pending" | "manual"; children: React.ReactNode }) {
  return <Badge variant={kind === "live" ? "success" : kind === "pending" ? "warning" : "outline"} className="normal-case tracking-normal">{children}</Badge>
}

function formatDay(date: string): string {
  return new Date(`${date}T12:00:00`).toLocaleDateString("en-CA", { month: "short", day: "numeric" })
}

// ------------------------------------------------------------------------------------------

export function NetWorthView({ model, rooms, today, title, personId, canEdit, admin }: {
  model: NetWorthModel; rooms: RoomResult[]; today: string
  title: string; personId: string | null; canEdit: boolean; admin: boolean
}) {
  const { quotes, now } = useLiveQuotes(model.quotes)
  const employer = model.employer ?? "Employer"
  const target = model.settings.equityTargetBp / 10000
  const values = useMemo(() => new Map(model.holdings.map((h) => [h.key, holdingValue(h, quotes)])), [model.holdings, quotes])
  const v = (h: Holding) => values.get(h.key)!.minor

  const bankCash = model.cash.reduce((s, c) => s + c.closingMinor - c.pendingOutMinor, 0)
  const cashHoldings = model.holdings.filter((h) => h.bucket === "cash")
  const totals: Record<Bucket, number> = { cash: bankCash, registered: 0, equity: 0, crypto: 0 }
  for (const h of model.holdings) totals[h.bucket] += v(h)
  const total = Object.values(totals).reduce((a, b) => a + b, 0)
  const owed = model.owed.reduce((s, l) => s + l.owedMinor, 0)
  const plansById = new Map(model.accounts.map((a) => [a.id, a.plan]))
  const plans = new Set(plansById.values())
  // Only what this person has: an empty bucket would just be noise. Adding such an account brings it back.
  const has = {
    registered: ["TFSA", "FHSA", "RRSP", "GROUP_RRSP", "NONREG"].some((p) => plans.has(p)),
    room: ["TFSA", "FHSA", "RRSP", "GROUP_RRSP"].some((p) => plans.has(p)) || home().canadian && rooms.some((r) => Object.values(r.summary?.plans ?? {}).some((p) => !p.missing_baseline)),
    equity: model.privateHoldings.length > 0 || rooms.some((r) => r.summary?.matches?.length),
    crypto: plans.has("CRYPTO") || totals.crypto > 0,
  }
  const investedLabel = plans.has("NONREG") || !home().canadian ? "Investments" : "Registered"
  const cashAfterDebt = totals.cash - owed
  const cashShortfall = model.emergencyTargetMinor ? Math.max(0, model.emergencyTargetMinor - cashAfterDebt) : 0
  const BUCKETS = bucketsFor(investedLabel).filter((b) => b.key === "cash" || has[b.key])
  const crypto = model.holdings.filter((h) => h.bucket === "crypto")
  const cryptoCost = crypto.reduce((s, h) => s + (h.costMinor ?? 0), 0)
  const cryptoGain = totals.crypto - cryptoCost
  const used = [...new Set(model.holdings.flatMap((h) => (h.symbol ? [h.symbol] : [])))]
  const rates = used.filter((symbol) => quotes[symbol] && !isCoin(symbol.split("-")[0]))
  const staleSymbols = used.filter((s) => isStale(s, quotes[s], now))
  const lastQuote = Object.values(quotes).map((q) => q.fetchedAt).sort().at(-1)
  const cashAccounts = [
    ...model.cash.map((c) => {
      const minor = c.closingMinor - c.pendingOutMinor
      return { key: c.accountId, name: c.name, minor, balance: compactMoney(minor), missingBalance: false }
    }),
    ...cashHoldings.map((h) => {
      const minor = v(h)
      const name = plansById.get(h.accountId) === "CASH_ON_HAND" ? "Cash on hand" : h.name
      const balance = !h.symbol ? compactMoney(minor) : `${h.unitLabel} ${compactMoney(h.units ?? 0, h.unitLabel)} (${quotes[h.symbol] || minor ? compactMoney(minor) : "no rate yet"})`
      return { key: h.key, name, minor, balance, missingBalance: false }
    }),
  ]
  const cashBreakdown = [
    { label: "Cash", color: BUCKET_COLORS.cash, amount: totals.cash, accounts: cashAccounts.sort((a, b) => b.minor - a.minor) },
    { label: "Owed", color: OWED_COLOR, amount: owed, accounts: [...model.owed].sort((a, b) => b.owedMinor - a.owedMinor).map((line) => ({
      key: line.accountId, name: line.name, balance: !line.asOf ? "No balance yet" : !line.foreign ? compactMoney(line.owedMinor) : `${line.foreign.currency} ${compactMoney(line.foreign.minor, line.foreign.currency)} (${line.foreign.rated ? compactMoney(line.owedMinor) : "no rate yet"})`, missingBalance: !line.asOf,
    })) },
  ]
  const summaries: Summary[] = [
    {
      color: BUCKET_COLORS.cash, label: "Cash after debt",
      value: cashShortfall ? <span className="inline-flex items-center gap-1.5 text-warning">
        <TriangleAlert className="size-4 shrink-0" aria-hidden />
        <span className="sr-only">Below emergency cash target</span>
        <span>{money(cashAfterDebt)}</span>
      </span> : money(cashAfterDebt),
      details: <div className="text-xs text-muted-foreground">
        {cashBreakdown.map(({ label, color, amount, accounts }) => <div key={label}>
          <span className="whitespace-nowrap"><span className="font-mono tabular-nums" style={{ color }}>{money(amount)}</span> {label.toLowerCase()}</span>
          {accounts[0] ? <> · {accounts[0].name}{accounts[0].missingBalance ? " (no balance yet)" : ""}
            {accounts.length > 1 ? <> <span aria-hidden="true">+{accounts.length - 1}</span><span className="sr-only"> and {accounts.length - 1} more</span></> : null}
          </> : null}
        </div>)}
      </div>,
      info: model.emergencyTargetMinor || model.cash.length || cashHoldings.length || model.owed.length ? <HintRows rows={[
        !!model.emergencyTargetMinor && {
          mark: <Target />,
          term: `Target ${money(model.emergencyTargetMinor)}:`,
          text: cashShortfall ? <span className="text-warning">{money(cashShortfall)} to go</span> : <span className="text-success">on target</span>,
        },
        !!model.emergencyTargetMinor && "divider",
        ...cashBreakdown.map(({ label, color, amount, accounts }) => ({
          mark: <Swatch colors={[color]} />,
          text: <span className="block min-w-52">
            <span className="flex justify-between gap-4 font-semibold"><span>{label}</span><span className="font-mono tabular-nums">{money(amount)}</span></span>
            {accounts.map(({ key, name, balance }) => <span key={key} className="flex justify-between gap-4 text-muted-foreground">
              <span>{name}</span><span className="shrink-0 text-right tabular-nums">{balance}</span>
            </span>)}
          </span>,
        })),
      ]} /> : null,
    },
  ]
  if (has.registered) summaries.push({
    color: BUCKET_COLORS.registered, label: investedLabel, value: money(totals.registered),
    details: <div className="text-xs text-muted-foreground">
      {model.holdings.filter((h) => h.bucket === "registered").map((h, i) => <Fragment key={h.key}>
        {i ? " · " : null}{h.account.replace("Wealthsimple ", "")}{" "}
        <span className="font-mono whitespace-nowrap tabular-nums" style={{ color: accountColor(plansById.get(h.accountId)) }}>{compactMoney(v(h))}</span>
      </Fragment>)}
    </div>,
  })
  const overTarget = total > 0 && totals.equity / total > target
  if (has.equity) summaries.push({
    color: BUCKET_COLORS.equity, label: "Private holdings", value: money(totals.equity),
    details: <div className="text-xs text-muted-foreground">
      <div><span className={cn("font-mono tabular-nums", overTarget ? "text-warning" : "text-success")}>{overTarget ? "⚠ " : ""}{pct(totals.equity, total)}</span> of net worth · target ≤ {pct(target, 1)}</div>
      <div>{model.employerEquity?.liquid ? "" : "Not liquid · "}{model.employerEquity ? `hand-entered ${formatDay(model.employerEquity.asOf)}` : "not entered yet"}</div>
    </div>,
  })
  if (has.crypto) summaries.push({
    color: BUCKET_COLORS.crypto, label: "Crypto", value: money(totals.crypto),
    tag: cryptoCost ? <Badge variant={cryptoGain < 0 ? "destructive" : "success"} className="normal-case tracking-normal">{cryptoGain < 0 ? "▼" : "▲"} {pct(cryptoGain, cryptoCost, 1)}</Badge> : null,
    details: <>
      {cryptoCost ? <div className="text-xs text-muted-foreground"><span className="font-mono tabular-nums">{money(cryptoCost)}</span> cost (<span className={cn("font-mono tabular-nums", cryptoGain < 0 ? "text-destructive" : "text-success")}>{money(cryptoGain, { sign: true })}</span> vs cost)</div> : null}
      <div className="text-xs text-muted-foreground">{crypto.filter((h) => h.units).map((h) => `${unitText(h.units!, 4)} ${h.unitLabel}`).join(" · ")}</div>
    </>,
  })
  const unpaired = summaries.length % 2 ? summaries.pop() : undefined

  return (
    <TooltipProvider delayDuration={80}>
      <PageHeading title="Net worth" total={title === "Household" ? title : undefined}>
        {canEdit && personId ? <Button variant="outline" size="sm" asChild className={iconOnPhones}>
          <Link href="/settings/net-worth"><SlidersHorizontal aria-hidden /><span className="max-sm:sr-only">Configure</span></Link>
        </Button> : null}
      </PageHeading>

      {model.unrated.length ? (
        <p className="mb-4 flex items-start gap-3 rounded-lg border border-warning/60 px-3 py-2 text-sm" role="status">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
          <span><b className="font-medium">Amounts in {model.unrated.join(", ")} aren&rsquo;t counted yet:</b> there is no exchange rate to {home().currency}.{" "}
            {admin ? <>Rates come with live prices, under <Link href="/admin/connections" className="text-link hover:underline">Connections</Link>.</> : "An admin can switch on live prices, which bring the rates."}</span>
        </p>
      ) : null}
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="font-mono text-4xl font-bold tracking-tight tabular-nums">{money(total - owed)}</div>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {used.length ? <Label label={staleSymbols.length ? `No fresh price for ${staleSymbols.join(", ")}` : "Prices refresh every 5 minutes"}><span className="inline-flex items-center gap-1.5">
              <PriceDot stale={staleSymbols.length > 0} />
              {staleSymbols.length ? "Prices stale" : "Live"}
              {lastQuote ? ` · ${new Date(lastQuote).toLocaleTimeString("en-CA", { hour: "2-digit", minute: "2-digit" })}` : ""}
            </span></Label> : null}
            {rates.map((symbol) => <DayChange key={symbol} label={symbol.replace("-", "/")} price={quotes[symbol].priceMicros} previous={model.previousClose[symbol]} digits={4} />)}
            {model.confirmedThrough ? <span>Holdings confirmed to {formatDay(model.confirmedThrough)}</span> : null}
          </div>
        </div>
      </div>

      {summaries.length ? <div className={cn("mt-5 grid grid-cols-2 gap-3", summaries.length === 4 && "xl:grid-cols-4")}>
        {summaries.map((summary) => <Tile key={summary.label} {...summary} />)}
      </div> : null}
      {unpaired ? <div className="mt-3 rounded-md border px-3 py-2"><SummaryRow {...unpaired} /></div> : null}

        {/* ---- allocation: a card on mobile, just the bar under the tiles on desktop ---- */}
        <Card className="mt-3 gap-3 px-3 sm:gap-3 sm:px-5 lg:gap-0 lg:border-0 lg:bg-transparent lg:px-0 lg:py-0 lg:shadow-none">
          <div className="lg:hidden"><Heading title="Allocation">
            <HintRows
              rows={[
                { mark: <Swatch colors={BUCKETS.map((b) => BUCKET_COLORS[b.key])} />, term: "Share", text: "of what you have, before what you owe" },
                has.equity && { mark: <span className="h-4 w-0.5 bg-foreground" />, term: "White line:", text: "where private holdings would end at your target share" },
              ]}
            />
          </Heading></div>
          <div className="relative" aria-label="What net worth is made of">
            <SegmentBar total={total} height={22} parts={BUCKETS.map((b) => ({ label: b.label, minor: totals[b.key], color: BUCKET_COLORS[b.key], tip: <Rows title={b.label} rows={[["Value", money(totals[b.key])], ["Share", pct(totals[b.key], total, 1)], ["Of total", money(total)]]} /> }))} />
            {total > 0 && has.equity ? <div className="pointer-events-none absolute -inset-y-1 w-0.5 bg-foreground" style={{ left: `${((totals.cash + totals.registered) / total + target) * 100}%` }} aria-hidden /> : null}
          </div>
          <Tip className="lg:hidden" content={<Rows title={`Before what you owe ${money(total)}`} rows={BUCKETS.map((b) => [b.label, `${money(totals[b.key])} · ${pct(totals[b.key], total)}`])} />}>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
              {BUCKETS.map((b) => <span key={b.key} className="inline-flex items-center gap-1.5"><Chip color={BUCKET_COLORS[b.key]} />{b.label} <b className="font-semibold text-foreground">{pct(totals[b.key], total)}</b></span>)}
            </div>
          </Tip>
        </Card>

      <div className="mt-3 grid gap-3 lg:grid-cols-[1fr_1.35fr]">
        <ActionsTimeline actions={model.actions} today={today} personId={personId} canEdit={canEdit} />
        <HistoryChart model={model} investedLabel={investedLabel} has={has} live={{ cash: totals.cash, registered: totals.registered, crypto: totals.crypto, owed }} />
      </div>

      {has.room || has.equity ? <div className={cn("mt-3 grid gap-3", has.room && has.equity && "lg:grid-cols-[1.35fr_1fr]")}>
        {has.room ? <RoomCard rooms={rooms} today={today} personId={personId} canEdit={canEdit} accounts={model.accounts} /> : null}
        {has.equity ? <EmployerEquityCard model={model} employer={model.privateHoldings.length === 1 ? model.privateHoldings[0].name : "Private holdings"} matches={rooms.flatMap((r) => r.summary?.matches ?? [])} /> : null}
      </div> : null}

      {model.holdings.length ? <HoldingsTable holdings={model.holdings} quotes={quotes} values={values} sparklines={model.sparklines} now={now} /> : null}
    </TooltipProvider>
  )
}

// ------------------------------------------------------------------------------------------

function ActionsTimeline({ actions, today, personId, canEdit }: { actions: Action[]; today: string; personId: string | null; canEdit: boolean }) {
  const [showAll, setShowAll] = useState(false)
  const [focus, setFocus] = useState<Action | null>(null)
  const done = actions.filter((a) => a.state === "done")
  const hiddenDone = showAll ? [] : done.slice(0, Math.max(done.length - 2, 0)).map((a) => a.id)
  const shown = actions.filter((a) => !hiddenDone.includes(a.id))
  const nowIndex = shown.findIndex((a) => a.state === "open" && (!a.dueDate || a.dueDate >= today))
  return (
    <Card className="gap-2 px-3 sm:gap-2 sm:px-5">
      <div className="flex items-start justify-between gap-2">
        <Heading title="Next actions">
          <HintRows
            rows={[
              { mark: <ActionDot status="done" />, term: ACTION_STATUS.done.term, text: ACTION_STATUS.done.means },
              { mark: <ActionDot status="next" />, term: ACTION_STATUS.next.term, text: ACTION_STATUS.next.means },
              { mark: <ActionDot status="overdue" />, term: ACTION_STATUS.overdue.term, text: ACTION_STATUS.overdue.means },
              canEdit && { mark: <MousePointerClick />, term: "Click", text: "an item to change it" },
            ]}
          />
        </Heading>
        {canEdit && personId ? <ActionsDialog personId={personId} actions={actions} /> : null}
      </div>
      {done.length > 2 ? <button type="button" aria-expanded={showAll} onClick={() => setShowAll(!showAll)} className="ml-[94px] w-fit text-xs text-link hover:underline">{showAll ? "Hide earlier" : `Show ${hiddenDone.length} earlier`}</button> : null}
      <ol className="relative before:absolute before:inset-y-1.5 before:left-[79px] before:w-0.5 before:bg-border">
        {shown.map((a, i) => {
          const overdue = a.state === "open" && a.dueDate !== null && a.dueDate < today
          const isNow = i === nowIndex
          return (
            <li key={a.id}>
              <button type="button" disabled={!canEdit} onClick={() => setFocus(a)} className="grid w-full grid-cols-[64px_30px_1fr] items-start rounded-md py-1.5 text-left hover:bg-accent/40 disabled:cursor-default">
                <span className={cn("whitespace-nowrap pt-px text-right font-mono text-xs tabular-nums text-muted-foreground", isNow && "font-semibold text-primary")}>{isNow && (!a.dueDate || a.dueDate <= today) ? "Today" : a.dueLabel || (a.dueDate ? formatDay(a.dueDate) : "—")}</span>
                <ActionDot status={a.state === "done" ? "done" : overdue ? "overdue" : isNow ? "next" : undefined} className="relative z-10 mt-1 justify-self-center" />
                <span className={cn("min-w-0 text-sm wrap-anywhere", a.state === "done" && "text-muted-foreground", i === nowIndex && "font-semibold")}>
                  {a.title}
                  {overdue ? <Badge variant="warning" className="ml-2 normal-case">overdue</Badge> : null}
                  {isNow && !overdue ? <Badge className="ml-2 normal-case">next</Badge> : null}
                </span>
              </button>
            </li>
          )
        })}
        {!shown.length ? <li className="py-2 text-sm text-muted-foreground">No actions yet{canEdit ? " — add one with Edit." : "."}</li> : null}
      </ol>
      {focus && personId ? <ActionStateDialog personId={personId} action={focus} onClose={() => setFocus(null)} /> : null}
    </Card>
  )
}

/** Contribution room is always in Canadian dollars, whatever the household counts in. */
const cad: typeof money = (minor, opts) => money(minor, { ...opts, currency: "CAD" })

function RoomCard({ rooms, today, personId, canEdit, accounts }: { rooms: RoomResult[]; today: string; personId: string | null; canEdit: boolean; accounts: NetWorthModel["accounts"] }) {
  return (
    <Card className="gap-3 px-3 sm:gap-3 sm:px-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <Heading title="Contribution room" above>
          <HintRows
            rows={[
              { mark: <Swatch colors={[ACCOUNT_COLORS.default, ACCOUNT_COLORS.GROUP_RRSP]} />, term: "Coloured:", text: "what you’ve contributed" },
              { mark: <Swatch className="bg-border" />, term: "Dark:", text: "room still open" },
              { mark: <ListOrdered />, term: "One bar", text: "per account type, in funding order" },
              { mark: <MousePointerClick />, term: "Hover or tap", text: "a part for its amount, or a plan’s name for the calculation" },
            ]}
          />
        </Heading>
        {canEdit && personId ? <div className="flex gap-2"><ContributionDialog personId={personId} accounts={accounts} today={today} /><RoomBaselineDialog personId={personId} today={today} /></div> : null}
      </div>
      {rooms.map((r) => (
        <div key={r.personId} className="flex flex-col gap-4">
          {rooms.length > 1 ? <div className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{r.name}</div> : null}
          {r.error ? <p className="text-sm text-destructive">Room unavailable: {r.error}</p> : null}
          {(["FHSA", "RRSP", "TFSA"] as const).map((plan) => {
            const s = r.summary?.plans[plan]
            if (!s) return null
            if (s.missing_baseline) return <div key={plan} className="text-sm"><b>{plan}</b> <span className="text-muted-foreground">· enter the CRA room to see this bar</span></div>
            const room = s.room_minor ?? 0, used = s.used_minor ?? 0, left = s.remaining_minor ?? 0
            const calc = <Rows title={`${plan} ${s.year}: how room is calculated`} rows={(s.steps ?? []).map((st) => [st.label, cad(st.amount_minor)])} note={[s.note, ...(s.warnings ?? [])].filter(Boolean).join(" ")} />
            const deadline = s.deadline ? `${formatDay(s.deadline)}${s.deadline.slice(0, 4) !== today.slice(0, 4) ? `, ${s.deadline.slice(0, 4)}` : ""} · ${left <= 0 ? "✓ done" : `${daysUntil(s.deadline, today)} days`}` : "No deadline"
            const next = s.next ? (plan === "TFSA" ? ` · ${cad(s.next.room_minor ?? 0)} on Jan 1` : plan === "RRSP" ? ` · next year up to ${cad(s.next.up_to_minor ?? 0)}` : ` · ${cad(s.next.room_minor ?? 0)} in ${s.next.date.slice(0, 4)}`) : ""
            return (
              <div key={plan}>
                <div className="mb-1.5 flex items-baseline justify-between gap-2">
                  <Hint small text={`${plan} ${s.year}`} className="font-semibold">{calc}</Hint>
                  <span className="font-mono text-xs tabular-nums text-muted-foreground">{cad(used)} of {cad(room)} · <b className={cn(left < 0 ? "text-destructive" : "text-foreground")}>{cad(left)} left</b></span>
                </div>
                <SegmentBar total={Math.max(room, used)} parts={(s.by_account ?? []).map((a) => ({
                  label: a.account_name, minor: a.amount_minor, color: accountColor(a.plan),
                  style: a.pending_minor ? { backgroundImage: "repeating-linear-gradient(135deg, transparent 0 5px, rgba(0,0,0,.25) 5px 8px)" } : undefined,
                  tip: <Rows title={`${plan} · ${a.account_name}`} rows={[["Contributed", cad(a.amount_minor)], ["Share of room", pct(a.amount_minor, room, 1)], ...(a.pending_minor ? [["Pending statement", cad(a.pending_minor)] as [string, string]] : [])]} />,
                }))} rest={{ tip: <Rows title={`${plan} · room left`} rows={[["Available", cad(left)], ["Deadline", s.deadline ? formatDay(s.deadline) : "none"]]} /> }} />
                <div className="mt-1 flex justify-between gap-2 font-mono text-xs tabular-nums text-muted-foreground"><span>{deadline}{next}</span>{s.lifetime ? <span>lifetime {cad(s.lifetime.used_minor)} / {cad(s.lifetime.limit_minor)}</span> : null}</div>
              </div>
            )
          })}
        </div>
      ))}
      {rooms.some((r) => Object.values(r.summary?.plans ?? {}).some((plan) => !plan.missing_baseline)) ? <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5"><Chip color={ACCOUNT_COLORS.GROUP_RRSP} />Employer plan (you + employer)</span>
        <span className="inline-flex items-center gap-1.5"><Chip color={ACCOUNT_COLORS.default} />Self-directed</span>
        <span className="inline-flex items-center gap-1.5"><Chip color="var(--border)" />Room left</span>
        <span className="inline-flex items-center gap-1.5"><Chip color={ACCOUNT_COLORS.default} className="[background-image:repeating-linear-gradient(135deg,transparent_0_2px,rgba(0,0,0,.4)_2px_4px)]" />Pending statement</span>
      </div> : null}
    </Card>
  )
}

function EmployerEquityCard({ model, employer, matches }: { model: NetWorthModel; employer: string; matches: Match[] }) {
  const s = model.employerEquity
  const unvestedNet = s ? Math.round(s.unvestedGrossMinor * (1 - s.taxRateBp / 10000)) : 0
  const unvestedTax = s ? s.unvestedGrossMinor - unvestedNet : 0
  const all = s ? s.vestedMinor + s.unvestedGrossMinor : 0
  return (
    <Card className="gap-3 px-3 sm:gap-3 sm:px-5">
      <div className="flex items-start justify-between gap-3">
        <Heading title={employer} above>
          <HintRows
            rows={[
              { mark: <VestingMark />, term: "Vested:", text: "counts in your net worth" },
              { mark: <VestingMark unvested />, term: "Unvested:", text: "doesn’t count until it vests" },
              { mark: <Swatch className="border border-border [background-image:repeating-linear-gradient(135deg,var(--muted-foreground)_0_2px,transparent_2px_4px)]" />, term: "Tax at vest:", text: "an estimate, taken off the unvested part" },
            ]}
          />
        </Heading>
      </div>
      {s ? (
        <>
          <SegmentBar total={all} height={18} parts={[
            { label: "Vested", minor: s.vestedMinor, color: BUCKET_COLORS.equity, tip: <Rows title="Vested (after tax, in net worth)" rows={[["Value", money(s.vestedMinor)], ["Share of all grants", pct(s.vestedMinor, all)]]} /> },
            { label: "Unvested after tax", minor: unvestedNet, color: `${BUCKET_COLORS.equity}80`, tip: <Rows title="Unvested · yours after tax (estimate)" rows={[["Value", money(unvestedNet)], ["Assumed tax at vest", `${s.taxRateBp / 100}%`]]} /> },
            { label: "Tax at vest", minor: unvestedTax, color: "var(--muted)", style: { backgroundImage: "repeating-linear-gradient(135deg, var(--border) 0 4px, transparent 4px 8px)" }, tip: <Rows title="Unvested · tax at vest (estimate)" rows={[["Tax", money(unvestedTax)], ["Unvested before tax", money(s.unvestedGrossMinor)]]} /> },
          ]} />
          <Tip content={<Rows title={`${employer} · all grants`} rows={[["Vested", money(s.vestedMinor)], ["Unvested (before tax)", money(s.unvestedGrossMinor)], ["…yours after tax", money(unvestedNet)]]} note={`Hand-entered ${s.asOf}${s.nextTender ? ` · next tender ${s.nextTender}` : ""}.`} />}>
            <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5"><Chip color={BUCKET_COLORS.equity} />Vested <b className="text-foreground">{money(s.vestedMinor)}</b></span>
              <span className="inline-flex items-center gap-1.5"><Chip color={BUCKET_COLORS.equity} className="opacity-50" />Unvested after tax <b className="text-foreground">≈{money(unvestedNet)}</b></span>
              <span className="inline-flex items-center gap-1.5"><Chip color="var(--border)" />Tax at vest <b className="text-foreground">≈{money(unvestedTax)}</b></span>
            </div>
          </Tip>
        </>
      ) : <p className="text-sm text-muted-foreground">Nothing entered yet. Add one in <Link href="/settings/holdings" className="text-link hover:underline">Settings</Link>.</p>}
      {matches.map((m) => (
        <div key={m.account_id} className="mt-1">
          <h4 className="text-sm font-semibold">{m.employer ?? "Employer"} match {m.year}</h4>
          <p className="mb-1.5 text-xs text-muted-foreground">Matches your RRSP contribution up to {cad(m.cap_minor)} a year</p>
          <SegmentBar total={m.cap_minor} parts={[{ label: "Match", minor: m.received_minor, color: ACCOUNT_COLORS.GROUP_RRSP, tip: <Rows title="Employer match received" rows={[["Received", cad(m.received_minor, { cents: true })], ["Yearly cap", cad(m.cap_minor)], ["Reached", m.reached ? formatDay(m.reached) : "not yet"]]} /> }]} rest={{ tip: <Rows title="Match still available" rows={[["Left", cad(Math.max(m.cap_minor - m.received_minor, 0), { cents: true })]]} /> }} />
          <div className="mt-1 flex justify-between font-mono text-xs tabular-nums text-muted-foreground">
            <span>{cad(m.received_minor)} of {cad(m.cap_minor)}{m.reached ? ` · reached ${formatDay(m.reached)}` : ""}</span>
            {m.reached ? <StatusBadge kind="live">✓ full match</StatusBadge> : null}
          </div>
        </div>
      ))}
    </Card>
  )
}

function HoldingsTable({ holdings, quotes, values, sparklines, now }: { holdings: Holding[]; quotes: Record<string, Quote>; values: Map<string, { minor: number; live: boolean }>; sparklines: Record<string, number[]>; now: number }) {
  const rows = [...holdings].sort((a, b) => values.get(b.key)!.minor - values.get(a.key)!.minor)
  return (
    <Card className="mt-3 gap-3 px-3 sm:gap-3 sm:px-5">
      <Heading title="Holdings">
        <HintRows
          rows={[
            { mark: <FileText />, term: "Quantity:", text: "from your statements" },
            { mark: <PriceDot className="size-2.5" />, term: "Price:", text: "live; amber when it’s stale" },
            { mark: <Equal />, term: "Value:", text: "quantity × price" },
          ]}
        />
      </Heading>
      <ul className="divide-y sm:hidden">
        {rows.map((h) => {
          const value = values.get(h.key)!
          const quote = h.symbol ? quotes[h.symbol] : undefined
          const stale = h.symbol ? isStale(h.symbol, quote, now) : false
          const spark = h.symbol ? sparklines[h.symbol] ?? [] : []
          const gain = h.costMinor !== null && h.status !== "pending" ? value.minor - h.costMinor : null
          const held = h.kind === "cash" ? `${(h.units! / 100).toLocaleString("en-CA")} ${h.unitLabel}` : h.units !== undefined ? `${unitText(h.units)} ${h.unitLabel}` : null
          const price = quote && h.symbol ? (h.kind === "cash" ? (quote.priceMicros / 1e6).toFixed(4) : money(Math.round(quote.priceMicros / 1e4), { cents: true })) : h.staticPrice?.text
          return (
            <li key={h.key}>
              <details className="group">
                <summary className="flex min-h-11 cursor-pointer list-none items-start gap-2 py-2.5 text-sm focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
                  <ChevronRight className="mt-0.5 size-4 shrink-0 text-muted-foreground group-open:rotate-90" aria-hidden />
                  <span className="min-w-0 flex-1 wrap-anywhere">
                    <span className="block">{h.name}</span>
                    <span className="block text-xs text-muted-foreground">{h.account}</span>
                    {h.status === "pending" ? <span className="block text-xs text-warning">{h.statusLabel}</span> : null}
                  </span>
                  <span className="shrink-0 text-right font-mono tabular-nums">
                    <span className="block">{money(value.minor)}</span>
                    {gain !== null ? <span className={cn("block text-xs", gain < 0 ? "text-destructive" : "text-success")}>{money(gain, { sign: true })} · {pct(gain, h.costMinor!, 1)}</span> : null}
                  </span>
                </summary>
                <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 pb-3 pl-6 text-xs [&>dd]:text-right [&>dd]:font-mono [&>dd]:tabular-nums [&>dt]:text-muted-foreground">
                  {held ? <><dt>Quantity</dt><dd className="wrap-anywhere">{held}</dd></> : null}
                  {price ? <><dt>Price</dt><dd>
                    {quote && h.symbol ? <PriceDot stale={stale} className="mr-1.5 align-middle" label={stale ? "stale" : "live"} /> : null}
                    {price}{stale ? " (stale)" : ""}
                  </dd></> : null}
                  {spark.length > 1 ? <><dt>30 days</dt><dd className="flex items-center justify-end gap-2"><Spark data={spark} /><span className={spark.at(-1)! >= spark[0] ? "text-success" : "text-destructive"}>{pct(spark.at(-1)! - spark[0], spark[0], 1)}</span></dd></> : null}
                  <dt>Cost</dt><dd>{h.costMinor !== null ? money(h.costMinor) : "—"}</dd>
                  {h.statusLabel ? <><dt>Source</dt><dd className="wrap-anywhere">{h.statusLabel}</dd></> : null}
                  {h.staticPrice?.label ? <><dt>Price from</dt><dd>{h.staticPrice.label}</dd></> : null}
                </dl>
              </details>
            </li>
          )
        })}
      </ul>
      <div className="overflow-x-auto max-sm:hidden">
        <table className="w-full min-w-[720px] border-collapse font-mono text-sm tabular-nums">
          <thead>
            <tr className="border-b text-xs text-muted-foreground [&>th]:px-2 [&>th]:py-1.5 [&>th]:font-sans [&>th]:font-medium [&>th]:whitespace-nowrap">
              <th className="text-left">Holding</th><th className="w-px text-right">Quantity</th><th className="w-px text-right">Price</th><th className="w-px text-right">30 days</th><th className="w-px text-right">Value</th><th className="w-px text-right">Cost</th><th className="w-px text-right">Gain / loss</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((h) => {
              const value = values.get(h.key)!
              const quote = h.symbol ? quotes[h.symbol] : undefined
              const stale = h.symbol ? isStale(h.symbol, quote, now) : false
              const spark = h.symbol ? sparklines[h.symbol] ?? [] : []
              const gain = h.costMinor !== null && h.status !== "pending" ? value.minor - h.costMinor : null
              return (
                <tr key={h.key} className="border-b border-border/50 align-top [&>td]:px-2 [&>td]:py-2 [&>td]:whitespace-nowrap">
                  <td className="w-full min-w-36 max-w-0 font-sans"><Fade title={`${h.name} · ${h.account}`}>{h.name}</Fade><Sub><Fade>{h.account}</Fade></Sub></td>
                  <td className="text-right">
                    {h.status === "pending" ? <StatusBadge kind="pending">{h.statusLabel}</StatusBadge>
                      : h.kind === "fund" ? <StatusBadge kind="pending">{h.statusLabel}</StatusBadge>
                      : h.kind === "share" ? <StatusBadge kind="manual">{h.statusLabel}</StatusBadge>
                      : h.kind === "cash" ? <>{(h.units! / 100).toLocaleString("en-CA")} {h.unitLabel}<Sub><StatusBadge kind="manual">{h.statusLabel}</StatusBadge></Sub></>
                      : h.units !== undefined ? <>{unitText(h.units)} {h.unitLabel}<span className="max-sm:hidden"><Sub>{h.statusLabel}</Sub></span></> : "—"}
                  </td>
                  <td className="text-right">
                    {quote && h.symbol ? <><Label label={stale ? "Price is stale" : `Live · ${new Date(quote.fetchedAt).toLocaleTimeString("en-CA", { hour: "2-digit", minute: "2-digit" })}`}><span className="inline-flex items-center gap-1.5"><PriceDot stale={stale} label={stale ? "stale" : "live"} />{h.kind === "cash" ? (quote.priceMicros / 1e6).toFixed(4) : money(Math.round(quote.priceMicros / 1e4), { cents: true })}</span></Label><Sub>{stale ? "stale" : ""}</Sub></>
                      : h.staticPrice ? <>{h.staticPrice.text}<Sub><StatusBadge kind="manual">{h.staticPrice.label}</StatusBadge></Sub></>
                      : h.kind === "share" ? <StatusBadge kind="manual">tender price</StatusBadge> : <><Sub /></>}
                  </td>
                  <td className="text-right"><Label label={spark.length < 2 ? "Price history starts when the quote feed runs" : null}><span className="inline-block"><Spark data={spark} /></span></Label>{spark.length > 1 ? <Sub><span className={spark.at(-1)! >= spark[0] ? "text-success" : "text-destructive"}>{pct(spark.at(-1)! - spark[0], spark[0], 1)}</span></Sub> : <Sub />}</td>
                  <td className="text-right">{money(value.minor)}<Sub /></td>
                  <td className="text-right">{h.costMinor !== null ? money(h.costMinor) : "—"}<Sub /></td>
                  <td className="text-right">
                    {h.status === "pending" ? <StatusBadge kind="pending">pending</StatusBadge>
                      : gain !== null ? <><span className={gain < 0 ? "text-destructive" : "text-success"}>{money(gain, { sign: true })}</span><Sub>{pct(gain, h.costMinor!, 1)}</Sub></>
                      : <>—<Sub>{h.kind === "share" ? "per vest, later" : ""}</Sub></>}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </Card>
  )
}

function HistoryChart({ model, live, investedLabel, has }: { model: NetWorthModel; live: { cash: number; registered: number; crypto: number; owed: number }; investedLabel: string; has: { registered: boolean; crypto: boolean } }) {
  const points = [...model.history.map((p) => ({ label: p.month, cash: p.cashMinor, registered: p.registeredMinor, crypto: p.cryptoMinor, owed: p.owedMinor, carried: p.carried, live: false })),
    { label: "Now", cash: live.cash, registered: live.registered, crypto: live.crypto, owed: live.owed, carried: [] as string[], live: true }]
  const max = Math.max(...points.map((p) => p.cash + p.registered + p.crypto), 1)
  const step = Math.pow(10, Math.floor(Math.log10(max / 4)))
  const tick = Math.ceil(max / 4 / step) * step
  const top = tick * 4
  const [box, width] = useWidth<HTMLDivElement>(760)
  const W = Math.max(width, 240), H = W < 520 ? 220 : 260, pl = W < 520 ? 48 : 56, pr = 4, pt = 16, pb = 22, ih = H - pt - pb, iw = W - pl - pr
  const y = (vv: number) => pt + ih - (vv / top) * ih
  const band = iw / points.length, bw = Math.min(38, band * (band < 40 ? 0.7 : 0.5))
  // Narrow screens: totals over every bar would collide, so only the live bar keeps its label (tap a bar for the rest).
  const labelAll = band >= 44
  const all: { key: "cash" | "registered" | "crypto"; label: string; color: string }[] = [
    { key: "cash", label: "Cash", color: BUCKET_COLORS.cash }, { key: "registered", label: investedLabel, color: BUCKET_COLORS.registered }, { key: "crypto", label: "Crypto", color: BUCKET_COLORS.crypto }]
  const series = all.filter((s) => s.key === "cash" || has[s.key])
  const debts = points.some((p) => p.owed)
  const month = (label: string) => (label === "Now" ? "Now" : new Date(`${label}-15T12:00:00`).toLocaleDateString("en-CA", { month: "short" }))
  return (
    <Card className="gap-3 px-3 sm:gap-3 sm:px-5">
      <Heading title="Net worth by month">
        <HintRows
          rows={[
            { mark: <Swatch colors={series.map((s) => s.color)} />, term: "Month end:", text: "statement values, with crypto at that month’s price" },
            { mark: <PartialMark />, term: "Faded:", text: "carried over from an earlier month" },
            { mark: <Radio />, term: "Now:", text: "uses live prices" },
            debts && { mark: <ArrowUpFromLine />, term: "Number above:", text: "what you had, minus what you owed" },
          ]}
          note="Private holdings aren’t included yet."
        />
      </Heading>
      <div ref={box} className="w-full">
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} className="block" role="img" aria-label="Net worth by month, stacked by bucket">
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}><line x1={pl} x2={W - pr} y1={y(tick * i)} y2={y(tick * i)} stroke="var(--border)" strokeOpacity={0.5} /><text x={pl - 8} y={y(tick * i) + 4} textAnchor="end" className="fill-muted-foreground text-[11px]">{i ? compactMoney(tick * i).replace(".0k", "k") : compactMoney(0)}</text></g>
        ))}
        {points.map((p, i) => {
          const x = pl + band * i + (band - bw) / 2
          let base = 0
          const sum = p.cash + p.registered + p.crypto
          return (
            <g key={p.label}>
              {series.map((s, k) => {
                const vv = Math.max(p[s.key], 0)
                const y1 = y(base + vv), y0 = y(base)
                base += vv
                const faded = s.key === "registered" && p.carried.some((c) => !c.endsWith("price"))
                const isTop = k === series.length - 1
                return isTop
                  ? <path key={s.key} d={`M${x},${y0 - 2} L${x},${y1 + 4} Q${x},${y1} ${x + 4},${y1} L${x + bw - 4},${y1} Q${x + bw},${y1} ${x + bw},${y1 + 4} L${x + bw},${y0 - 2} Z`} fill={s.color} opacity={faded ? 0.45 : 1} />
                  : <rect key={s.key} x={x} y={y1} width={bw} height={Math.max(y0 - y1 - 2, 0)} fill={s.color} opacity={faded ? 0.45 : 1} />
              })}
              {labelAll || p.live ? <text x={x + bw / 2} y={y(sum) - 6} textAnchor={labelAll ? "middle" : "end"} dx={labelAll ? 0 : bw / 2} className="fill-foreground text-[11px]">{compactMoney(sum - p.owed)}</text> : null}
              <text x={x + bw / 2} y={H - 8} textAnchor="middle" className="fill-muted-foreground text-[11px]">{month(p.label)}</text>
              {/* On top, so the whole column answers wherever it is touched. */}
              <Tooltip><TooltipTrigger asChild><rect x={pl + band * i} y={pt} width={band} height={ih} fill="transparent" /></TooltipTrigger>
                <TooltipContent><Rows title={`${month(p.label)} ${p.label === "Now" ? "· live prices" : p.label.slice(0, 4)}`} rows={[...series].reverse().filter((s) => p[s.key]).map((s): [string, string, string?] => [s.label, money(p[s.key]), s.color]).concat(p.owed ? [["Owed", money(-p.owed), OWED_COLOR]] : [])} total={money(sum - p.owed)} note={p.carried.length ? `Carried: ${p.carried.join(", ")}` : undefined} /></TooltipContent></Tooltip>
            </g>
          )
        })}
      </svg>
      </div>
      <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {series.map((s) => <span key={s.key} className="inline-flex items-center gap-1.5"><Chip color={s.color} />{s.label}</span>)}
      </div>
    </Card>
  )
}
