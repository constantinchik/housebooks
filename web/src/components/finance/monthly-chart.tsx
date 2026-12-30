"use client"
import { useState } from "react"
import { useRouter } from "next/navigation"
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts"
import { ChartContainer, type ChartConfig } from "@/components/ui/chart"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { formatCents, formatCompact } from "@/lib/finance/money"
import { spendingHref, rankedChartRows, type ChartRow, type Series } from "@/lib/finance/view"
import { CategoryGlyph, CategoryKeyTile } from "./marks"
import { REFERENCE_GUTTER, ReferenceLabel } from "./reference-label"
import { StackCallout } from "./stack-callout"
import { useChartTaps } from "./use-chart-taps"

const MAX_BAR = 44
const MARGIN = { top: 16, right: 4, bottom: 0, left: 4 }
const AXIS_WIDTH = 47

/**
 * Stacked spending per month (oldest → newest), as amounts or as each category's share of the
 * month. Click a month to open its breakdown; on a touch screen the first tap shows its tooltip and
 * the second (or a tap on the tooltip) opens it. Faded columns are partial or limited-coverage months.
 */
export function MonthlyChart({ rows, series, currency, average, legend = true }: { rows: ChartRow[]; series: Series[]; currency: string; average?: { value: number; label: string }; /** Off when a list on the page already names every category. */ legend?: boolean }) {
  const router = useRouter()
  // Each chart's tooltip layer, laid exactly over it.
  const [amountLayer, setAmountLayer] = useState<HTMLDivElement | null>(null)
  const [shareLayer, setShareLayer] = useState<HTMLDivElement | null>(null)
  const config = Object.fromEntries(series.map((s) => [s.key, { label: s.label, color: s.color }])) satisfies ChartConfig
  const openMonth = (month: string) => router.push(spendingHref(month))
  const { area, dismissed, onShow, opens } = useChartTaps()
  const right = average ? REFERENCE_GUTTER : MARGIN.right
  const open = (gutter: number) => (_: unknown, event: React.SyntheticEvent) => {
    // From the pointer, not the chart's state: on touch that still holds the previous month here.
    const { left, width } = event.currentTarget.getBoundingClientRect()
    const x = (event as React.MouseEvent).clientX - left - MARGIN.left - AXIS_WIDTH
    const row = rows[Math.floor((x / (width - MARGIN.left - AXIS_WIDTH - gutter)) * rows.length)]
    if (!row) return
    // A tap that only just brought up this month's tooltip doesn't open it yet.
    if (opens(row.month)) openMonth(row.month)
  }
  const amounts = rankedChartRows(rows, series)
  const shares = rankedChartRows(rows, series, true)

  // Each Bar represents a rank, so categories can change position between months.
  const bars = (data: typeof amounts, faded: boolean) =>
    series.map((_, index) => (
      <Bar key={index} dataKey={`segments.${index}.value`} stackId="spend" stroke="var(--card)" strokeWidth={2} maxBarSize={MAX_BAR} isAnimationActive={false}
        label={({ x, y, width, height, index: month }) => {
          // Only where the segment holds the icon with room around it; phones' narrow bars have none.
          const [w, h] = [Number(width), Math.abs(Number(height))]
          const segment = month === undefined ? undefined : data[month]?.segments[index]
          if (!segment || w < 26 || h < 24) return null
          return <CategoryGlyph id={segment.key} x={Number(x) + w / 2} y={Number(y) + Number(height) / 2} size={16} />
        }}>
        {data.map((row) => (
          <Cell key={row.month} fill={row.segments[index].color} fillOpacity={faded && row.quality !== "full" ? 0.45 : 1} />
        ))}
      </Bar>
    ))

  return (
    <Tabs defaultValue="amount">
      <TabsList className="self-start sm:self-end">
        <TabsTrigger value="amount">Amount</TabsTrigger>
        <TabsTrigger value="share">Share</TabsTrigger>
      </TabsList>
      <div ref={area}>
      <TabsContent value="amount" className="relative">
        <ChartContainer config={config} className="aspect-auto h-56 w-full min-w-0 touch-pan-y sm:h-72">
          <BarChart data={amounts} stackOffset="sign" margin={{ ...MARGIN, right }} onClick={open(right)} className="cursor-pointer">
            <CartesianGrid vertical={false} />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} interval="preserveStartEnd" minTickGap={15} tickFormatter={(label: string) => label.replace(/ (\d{2})(\d{2})$/, " ’$2")} />
            <YAxis tickLine={false} axisLine={false} width={AXIS_WIDTH} tickFormatter={(v: number) => formatCompact(v, currency)} />
            <Tooltip cursor={{ fillOpacity: 0.4, stroke: "none" }} content={() => null} />
            {bars(amounts, true)}
            {average ? (
              <ReferenceLine y={average.value} stroke="var(--foreground)" strokeOpacity={0.6} strokeDasharray="4 4" label={<ReferenceLabel name={average.label} value={average.value} currency={currency} />} />
            ) : null}
            <StackCallout hidden={dismissed} onShow={onShow} onOpen={openMonth} layer={amountLayer} maxBarSize={MAX_BAR} format={(cents) => formatCents(cents, currency)} rows={amounts.map((row) => ({ ...row, footer: { label: "Total", value: formatCents(row.total, currency) } }))} />
          </BarChart>
        </ChartContainer>
        <div ref={setAmountLayer} className="pointer-events-none absolute inset-0 z-10" />
      </TabsContent>
      <TabsContent value="share" className="relative">
        <ChartContainer config={config} className="aspect-auto h-56 w-full min-w-0 touch-pan-y sm:h-72">
          <BarChart data={shares} margin={MARGIN} onClick={open(MARGIN.right)} className="cursor-pointer">
            <CartesianGrid vertical={false} />
            <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} interval="preserveStartEnd" minTickGap={15} tickFormatter={(label: string) => label.replace(/ (\d{2})(\d{2})$/, " ’$2")} />
            <YAxis tickLine={false} axisLine={false} width={AXIS_WIDTH} domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickFormatter={(v: number) => `${v}%`} />
            <Tooltip cursor={{ fillOpacity: 0.4, stroke: "none" }} content={() => null} />
            {bars(shares, false)}
            <StackCallout hidden={dismissed} onShow={onShow} onOpen={openMonth} layer={shareLayer} maxBarSize={MAX_BAR} format={(share) => `${share.toFixed(1)}%`} rows={shares} />
          </BarChart>
        </ChartContainer>
        <div ref={setShareLayer} className="pointer-events-none absolute inset-0 z-10" />
      </TabsContent>
      </div>
      {legend ? <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-muted-foreground" aria-label="Legend">
        {series.map((s) => (
          <li key={s.key} className="flex items-center gap-1.5">
            <CategoryKeyTile id={s.key} className="size-5" />
            {s.label}
          </li>
        ))}
      </ul> : null}
    </Tabs>
  )
}
