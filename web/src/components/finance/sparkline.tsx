"use client"

import { Bar, BarChart, Cell, Tooltip } from "recharts"
import { ChartContainer } from "@/components/ui/chart"
import { tooltipSurface } from "@/components/ui/tooltip"
import { formatCents } from "@/lib/finance/money"

export type SparkPoint = { label: string; amount: number; emphasis?: boolean; faded?: boolean }

/** 12-point column sparkline: context in the de-emphasis gray, the point that matters in `color`. */
export function Sparkline({ points, currency, color = "var(--series-single)", className = "h-10" }: { points: SparkPoint[]; currency: string; color?: string; className?: string }) {
  return (
    <ChartContainer config={{ amount: { label: "Amount", color } }} className={`aspect-auto w-full ${className}`}>
      <BarChart data={points} margin={{ top: 2, right: 0, bottom: 0, left: 0 }} barCategoryGap={2}>
        <Tooltip
          cursor={false}
          content={({ active, payload }) => {
            const point = payload?.[0]?.payload as SparkPoint | undefined
            if (!active || !point) return null
            return (
              <div className={`${tooltipSurface} flex items-baseline gap-3 rounded-lg px-2.5 py-1`}>
                <span className="text-muted-foreground">{point.label}</span>
                <span className="font-mono font-medium tabular-nums">{formatCents(point.amount, currency)}</span>
              </div>
            )
          }}
        />
        <Bar dataKey="amount" radius={[2, 2, 0, 0]} isAnimationActive={false}>
          {points.map((p, i) => (
            <Cell key={i} fill={p.emphasis ? color : "var(--series-muted)"} fillOpacity={p.faded ? 0.5 : 1} />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  )
}
