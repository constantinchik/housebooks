"use client"

import { useRouter } from "next/navigation"
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts"
import { ChartContainer } from "@/components/ui/chart"
import { ShownLabel, TapHint, useChartTaps } from "@/components/finance/use-chart-taps"
import { REFERENCE_GUTTER, ReferenceLabel } from "@/components/finance/reference-label"
import { TipCard } from "@/components/finance/tip-card"
import { tooltipSurface } from "@/components/ui/tooltip"
import { formatCents, formatCompact } from "@/lib/finance/money"

export type Column = { key: string; label: string; total: number; count?: number; emphasis?: boolean; faded?: boolean; href?: string; note?: string }

/**
 * One-series columns (days, weekdays, months of a category). With `emphasis`, the marked
 * column keeps the accent and the rest recede to gray; `reference` draws a labelled average.
 */
export function ColumnChart({
  columns,
  currency,
  reference,
  className = "h-48",
  tickInterval = 0,
  color = "var(--series-single)",
}: {
  columns: Column[]
  currency: string
  reference?: { value: number; label: string }
  className?: string
  tickInterval?: number | "preserveStartEnd"
  color?: string
}) {
  const router = useRouter()
  const { area, dismissed, onShow, opens } = useChartTaps()
  const emphasized = columns.some((c) => c.emphasis)
  return (
    <div ref={area}>
    <ChartContainer config={{ total: { label: "Total", color } }} className={`aspect-auto w-full ${className}`}>
      <BarChart data={columns} margin={{ top: 16, right: reference ? REFERENCE_GUTTER : 4, bottom: 0, left: 4 }} barCategoryGap="18%">
        <CartesianGrid vertical={false} />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} interval={tickInterval} tick={{ fontSize: 11 }} />
        <YAxis tickLine={false} axisLine={false} width={56} tickFormatter={(v: number) => formatCompact(v, currency)} />
        <Tooltip
          cursor={{ fill: "var(--muted)", fillOpacity: 0.45, stroke: "none" }}
          content={({ active, payload }) => {
            const col = payload?.[0]?.payload as Column | undefined
            if (!active || !col || dismissed) return null
            return (
              <div className={`${tooltipSurface} p-3`}>
                <TipCard
                  title={col.label}
                  rows={[{ label: col.count !== undefined ? `${col.count} ${col.count === 1 ? "transaction" : "transactions"}` : "Total", value: formatCents(col.total, currency) }]}
                  note={col.note}
                >
                  {col.href ? <TapHint /> : null}
                </TipCard>
              </div>
            )
          }}
        />
        <ShownLabel hidden={dismissed} onShow={onShow} />
        {reference ? (
          <ReferenceLine
            y={reference.value}
            stroke="var(--muted-foreground)"
            strokeDasharray="4 4"
            label={<ReferenceLabel name={reference.label} value={reference.value} currency={currency} />}
          />
        ) : null}
        <Bar
          dataKey="total"
          radius={[4, 4, 0, 0]}
          maxBarSize={40}
          isAnimationActive={false}
          className={columns.some((c) => c.href) ? "cursor-pointer" : undefined}
          onClick={(entry) => {
            const column = (entry as { payload?: Column }).payload
            if (column?.href && opens(column.label)) router.push(column.href)
          }}
        >
          {columns.map((c) => (
            <Cell key={c.key} fill={!emphasized || c.emphasis ? color : "var(--series-muted)"} fillOpacity={c.faded ? 0.45 : 1} />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
    </div>
  )
}
