"use client"

import { Cell, Label, Pie, PieChart, Tooltip } from "recharts"
import { ChartContainer } from "@/components/ui/chart"
import { CategoryGlyph, CategoryKeyTile } from "@/components/finance/marks"
import { TipCard } from "@/components/finance/tip-card"
import { tooltipSurface } from "@/components/ui/tooltip"
import { formatCents, formatCompact } from "@/lib/finance/money"

export type Slice = { key: string; label: string; value: number; color: string }

/**
 * Donut for an at-a-glance split, always shown beside a list that carries the exact figures
 * (the list's swatches are its legend). Net credits are left out of the ring.
 */
export function DonutChart({ slices, currency, centerLabel, centerValue, className = "size-44" }: { slices: Slice[]; currency: string; centerLabel: string; centerValue?: number; className?: string }) {
  const drawn = slices.filter((s) => s.value > 0)
  const gross = drawn.reduce((sum, s) => sum + s.value, 0)
  if (!gross) return null
  return (
    <ChartContainer config={Object.fromEntries(drawn.map((s) => [s.key, { label: s.label, color: s.color }]))} className={`aspect-square ${className}`}>
      <PieChart>
        <Tooltip
          content={({ active, payload }) => {
            const slice = payload?.[0]?.payload as Slice | undefined
            if (!active || !slice) return null
            return (
              <div className={`${tooltipSurface} p-3`}>
                <TipCard title={<span className="flex items-center gap-2"><CategoryKeyTile id={slice.key} className="size-5" />{slice.label}</span>} rows={[{ label: `${Math.round((slice.value / gross) * 1000) / 10}%`, value: formatCents(slice.value, currency), color: slice.color }]} />
              </div>
            )
          }}
        />
        <Pie data={drawn} dataKey="value" nameKey="label" innerRadius="64%" outerRadius="100%" paddingAngle={0} stroke="var(--card)" strokeWidth={2} isAnimationActive={false} labelLine={false}
          label={({ cx, cy, midAngle = 0, innerRadius, outerRadius, percent = 0, payload }) => {
            // A category's icon, where its slice is wide enough to hold one.
            if (percent < 0.06) return null
            const middle = (Number(innerRadius) + Number(outerRadius)) / 2, angle = -midAngle * Math.PI / 180
            return <CategoryGlyph id={(payload as Slice).key} x={Number(cx) + middle * Math.cos(angle)} y={Number(cy) + middle * Math.sin(angle)} size={16} />
          }}>
          {drawn.map((s) => (
            <Cell key={s.key} fill={s.color} />
          ))}
          <Label
            position="center"
            content={({ viewBox }) => {
              const { cx, cy } = viewBox as { cx: number; cy: number }
              return (
                <text x={cx} y={cy} textAnchor="middle" dominantBaseline="middle">
                  <tspan x={cx} dy="-0.4em" className="fill-foreground font-mono text-base font-semibold">{(centerValue ?? gross) < 100_000 ? formatCents(centerValue ?? gross, currency) : formatCompact(centerValue ?? gross, currency)}</tspan>
                  <tspan x={cx} dy="1.5em" className="fill-muted-foreground text-[11px]">{centerLabel}</tspan>
                </text>
              )
            }}
          />
        </Pie>
      </PieChart>
    </ChartContainer>
  )
}
