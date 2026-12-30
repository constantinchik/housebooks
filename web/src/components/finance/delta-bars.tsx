"use client"

import { useRouter } from "next/navigation"
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, Tooltip, XAxis, YAxis } from "recharts"
import { ChartContainer } from "@/components/ui/chart"
import { ShownLabel, TapHint, useChartTaps } from "@/components/finance/use-chart-taps"
import { CategoryKeyTile } from "@/components/finance/marks"
import { TipCard } from "@/components/finance/tip-card"
import { tooltipSurface } from "@/components/ui/tooltip"
import { formatCents, formatCompact } from "@/lib/finance/money"

export type DeltaRow = { /** The category's id. */ key: string; label: string; delta: number; amount: number; typical: number; href?: string }

const AXIS = 148
const ROW = 30

/** A category's name and icon beside its bar. HTML in the drawing, so a long name wraps. */
function CategoryTick({ row, x, y }: { row?: DeltaRow; x: number; y: number }) {
  if (!row) return null
  return (
    <foreignObject x={x - AXIS + 8} y={y - ROW / 2} width={AXIS - 8} height={ROW}>
      <div className="flex h-full items-center justify-end gap-1.5 text-right text-[11px] leading-[1.15] text-muted-foreground"><span className="min-w-0">{row.label}</span><CategoryKeyTile id={row.key} className="size-5" /></div>
    </foreignObject>
  )
}

/** Diverging bars around the typical month: red = spent more than typical, blue = less. */
export function DeltaBars({ rows, currency }: { rows: DeltaRow[]; currency: string }) {
  const router = useRouter()
  const { area, dismissed, onShow, opens } = useChartTaps()
  return (
    <div ref={area}>
      <ChartContainer config={{ delta: { label: "Change vs typical" } }} className="aspect-auto w-full" style={{ height: rows.length * ROW + 28 }}>
        <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 12, bottom: 0, left: 0 }} barCategoryGap={6}>
          <CartesianGrid horizontal={false} />
          <XAxis type="number" tickLine={false} axisLine={false} tickFormatter={(v: number) => formatCompact(v, currency)} />
          <YAxis type="category" dataKey="label" tickLine={false} axisLine={false} width={AXIS} interval={0} tick={({ x, y, index }) => <CategoryTick row={rows[index]} x={Number(x)} y={Number(y)} />} />
          <ReferenceLine x={0} stroke="var(--border)" strokeWidth={1.5} />
          <Tooltip
            cursor={{ fill: "var(--muted)", fillOpacity: 0.5, stroke: "none" }}
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as DeltaRow | undefined
              if (!active || !row || dismissed) return null
              return (
                <div className={`${tooltipSurface} p-3`}>
                  <TipCard
                    title={<span className="flex items-center gap-2"><CategoryKeyTile id={row.key} className="size-5" />{row.label}</span>}
                    rows={[{ label: "This month", value: formatCents(row.amount, currency) }, { label: "Typical", value: formatCents(row.typical, currency) }]}
                    total={{ label: row.delta > 0 ? "More" : "Less", value: formatCents(Math.abs(row.delta), currency) }}
                  >
                    {row.href ? <TapHint /> : null}
                  </TipCard>
                </div>
              )
            }}
          />
          <ShownLabel hidden={dismissed} onShow={onShow} />
          <Bar
            dataKey="delta"
            radius={4}
            maxBarSize={18}
            isAnimationActive={false}
            className="cursor-pointer"
            onClick={(entry) => {
              const row = (entry as { payload?: DeltaRow }).payload
              if (row?.href && opens(row.label)) router.push(row.href)
            }}
          >
            {rows.map((row) => (
              <Cell key={row.label} fill={row.delta > 0 ? "var(--diverge-over)" : "var(--diverge-under)"} />
            ))}
          </Bar>
        </BarChart>
      </ChartContainer>
    </div>
  )
}
