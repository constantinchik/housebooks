import { formatCents } from "@/lib/finance/money"

/** Room the chart keeps on its right for the label. */
export const REFERENCE_GUTTER = 52

type ViewBox = { x?: number; y?: number; width?: number }

/** A reference line's name and value, just past the end of the line. */
export function ReferenceLabel({ viewBox, name, value, currency }: { viewBox?: ViewBox; name: string; value: number; currency: string }) {
  const { x = 0, y = 0, width = 0 } = viewBox ?? {}
  return (
    <text x={x + width + 6} y={y} className="text-[11px]">
      <tspan x={x + width + 6} dy="-0.2em" className="fill-muted-foreground">{name}</tspan>
      <tspan x={x + width + 6} dy="1.25em" className="fill-foreground font-mono font-medium">{formatCents(Math.round(value / 100) * 100, currency).replace(/\.00$/, "")}</tspan>
    </text>
  )
}
