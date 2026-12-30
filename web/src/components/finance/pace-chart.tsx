"use client"

import { CartesianGrid, Line, LineChart, Tooltip, XAxis, YAxis } from "recharts"
import { ChartContainer, type ChartConfig } from "@/components/ui/chart"
import type { PacePoint } from "@/lib/finance/insights"
import { formatCompact } from "@/lib/finance/money"
import { MoneyTooltip } from "./money-tooltip"

/**
 * Running total through the month (Copilot-style pace, without budgets): the month in view is
 * the accent line; last month and the typical month are gray context, typical dashed as a benchmark.
 */
export function PaceChart({ points, currency, labels }: { points: PacePoint[]; currency: string; labels: { current: string; previous?: string; typical?: string } }) {
  const config = {
    current: { label: labels.current, color: "var(--series-single)" },
    previous: { label: labels.previous ?? "Previous month", color: "var(--muted-foreground)" },
    typical: { label: labels.typical ?? "Typical month", color: "var(--muted-foreground)" },
  } satisfies ChartConfig
  const legend = [
    { key: "current", label: config.current.label, style: { background: "var(--series-single)" } },
    labels.previous ? { key: "previous", label: config.previous.label, style: { background: "var(--muted-foreground)", opacity: 0.55 } } : null,
    labels.typical ? { key: "typical", label: config.typical.label, style: { backgroundImage: "linear-gradient(90deg, var(--muted-foreground) 60%, transparent 0)", backgroundSize: "6px 2px" } } : null,
  ].filter(Boolean) as { key: string; label: string; style: React.CSSProperties }[]
  return (
    <div>
      <ChartContainer config={config} className="aspect-auto h-60 w-full wide:h-[30rem]">
        <LineChart data={points} margin={{ top: 8, right: 8, bottom: 0, left: 4 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="day" tickLine={false} axisLine={false} tickMargin={8} ticks={[1, 8, 15, 22, points.length]} />
          <YAxis tickLine={false} axisLine={false} width={56} tickFormatter={(v: number) => formatCompact(v, currency)} />
          <Tooltip
            content={({ active, payload, label }) => (
              <MoneyTooltip active={active} payload={payload as never} title={`Day ${label}`} currency={currency} />
            )}
          />
          {labels.typical ? <Line dataKey="typical" name={config.typical.label} stroke="var(--color-typical)" strokeWidth={1.5} strokeDasharray="4 4" dot={false} isAnimationActive={false} /> : null}
          {labels.previous ? <Line dataKey="previous" name={config.previous.label} stroke="var(--color-previous)" strokeOpacity={0.55} strokeWidth={1.5} dot={false} isAnimationActive={false} /> : null}
          <Line dataKey="current" name={config.current.label} stroke="var(--color-current)" strokeWidth={2.5} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: "var(--card)" }} connectNulls={false} isAnimationActive={false} />
        </LineChart>
      </ChartContainer>
      <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-muted-foreground" aria-label="Legend">
        {legend.map((item) => (
          <li key={item.key} className="flex items-center gap-1.5">
            <span className="h-0.5 w-4 rounded-full" style={item.style} aria-hidden />
            {item.label}
          </li>
        ))}
      </ul>
    </div>
  )
}
