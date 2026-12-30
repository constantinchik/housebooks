"use client"

import { useEffect } from "react"
import { createPortal } from "react-dom"
import { ChevronRight } from "lucide-react"
import { useActiveTooltipLabel, useChartWidth, useIsTooltipActive, useXAxisScale } from "recharts"
import { drawnOrder, placeCallout, type CalloutSegment } from "@/lib/finance/callout"
import { CategoryKeyTile } from "@/components/finance/marks"
import { tooltipSurface } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

type CalloutRow = { month: string; label: string; segments: readonly CalloutSegment[]; footer?: { label: string; value: string } }

const stop = (event: React.SyntheticEvent) => event.stopPropagation()

/** Over the chart only when the panel (its height estimated) would run off the screen below it and fits above. */
function fitsBetterAbove(layer: HTMLElement, rows: number): boolean {
  const { top, bottom } = layer.getBoundingClientRect()
  const height = 90 + rows * 24
  return bottom + height > window.innerHeight && top - height > 0
}

/**
 * Tooltip for a stacked bar, used inside the chart: the active bar's segments in the order they are
 * drawn, each over a line as long as its amount. It renders into `layer`, an element exactly over
 * the chart, because it may run past the chart's edge.
 */
export function StackCallout({ rows, layer, maxBarSize, format, hidden = false, onShow, onOpen }: {
  rows: readonly CalloutRow[]
  layer: HTMLElement | null
  maxBarSize: number
  format: (value: number) => string
  hidden?: boolean
  /** Told which month the tooltip shows, if any. */
  onShow: (month: string | undefined) => void
  /** Opens a month from the phone panel, which can be tapped. */
  onOpen: (month: string) => void
}) {
  const active = useIsTooltipActive()
  const label = useActiveTooltipLabel()
  const x = useXAxisScale()
  const width = useChartWidth()
  const row = active && !hidden ? rows.find((r) => r.label === label) : undefined
  const shown = row?.month
  useEffect(() => onShow(shown), [onShow, shown])
  if (!row || !layer || !x || !width) return null
  const from = x(row.label, { position: "start" })
  const to = x(row.label, { position: "end" })
  const segments = drawnOrder(row.segments)
  if (from === undefined || to === undefined || !segments.length) return null
  // Recharts leaves 10% of the band free on each side of the bar.
  const half = Math.min(maxBarSize, (to - from) * 0.8) / 2
  const { apart, ...place } = placeCallout({ left: (from + to) / 2 - half, right: (from + to) / 2 + half }, width)
  const largest = Math.max(...segments.map((s) => Math.abs(s.value)))
  // Away from the bar (phones) the panel covers other content, so it takes taps itself.
  const Panel = apart ? "button" : "div"

  return createPortal(
    <Panel
      {...(apart ? {
        type: "button" as const,
        onClick: (event: React.MouseEvent) => { stop(event); onOpen(row.month) },
        // React bubbles these to the chart, which would read them as a move to another month.
        onMouseMove: stop, onMouseEnter: stop, onTouchStart: stop, onTouchMove: stop, onTouchEnd: stop,
      } : { role: "status" })}
      data-callout={row.month}
      className={cn(
        tooltipSurface,
        "absolute block px-4 py-3",
        !apart ? "top-0" : cn("pointer-events-auto", fitsBetterAbove(layer, segments.length) ? "bottom-full mb-1" : "top-full mt-1"),
      )}
      style={place}
    >
      <span className="relative mb-2.5 flex items-center justify-between pb-1.5 font-mono text-[13px] font-semibold after:absolute after:bottom-0 after:left-0 after:h-0.5 after:w-4 after:rounded-full after:bg-primary">
        {row.label}
        {apart ? <span className="-mr-1 flex items-center gap-0.5 font-sans font-normal text-link">Open<ChevronRight className="size-3.5" aria-hidden /></span> : null}
      </span>
      {segments.map((s) => (
        <span key={s.key} className="mb-1 flex items-center gap-2">
          <CategoryKeyTile id={s.key} className="size-5" />
          <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2 leading-4">
            <span className="min-w-0 truncate text-muted-foreground">{s.label}</span>
            <span className="ml-auto shrink-0 font-mono font-medium tabular-nums">{format(s.value)}</span>
          </span>
          <span className="mt-px block h-[3px] min-w-0.5" style={{ width: `${(Math.abs(s.value) / largest) * 100}%`, background: s.color }} aria-hidden />
          </span>
        </span>
      ))}
      {row.footer ? (
        <span className="mt-2 flex items-center border-t border-input pt-1.5 font-mono font-semibold">
          <span>{row.footer.label}</span>
          <span className="ml-auto tabular-nums">{row.footer.value}</span>
        </span>
      ) : null}
    </Panel>,
    layer,
  )
}
