"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { useActiveTooltipLabel, useIsTooltipActive } from "recharts"

/**
 * Charts whose marks open a page. With a mouse, hover shows the tooltip and a click opens. On a
 * touch screen the first tap shows the tooltip, a second on the same mark opens, and a tap outside
 * `area` puts the tooltip away (phones send no "mouse left").
 */
export function useChartTaps() {
  const area = useRef<HTMLDivElement>(null)
  const showing = useRef<string | undefined>(undefined)
  /** The latest press, and the mark whose tooltip was up when it began. */
  const press = useRef<{ touch: boolean; showing?: string }>({ touch: false })
  const [dismissed, setDismissed] = useState(false)
  const onShow = useCallback((key: string | undefined) => { showing.current = key }, [])
  const opens = useCallback((key: string) => !press.current.touch || press.current.showing === key, [])
  useEffect(() => {
    const onPress = (event: PointerEvent) => {
      const touch = event.pointerType !== "mouse"
      press.current = { touch, showing: showing.current }
      // Touch only: a mouse press outside (a tab, say) must not keep the next hover from showing it.
      setDismissed(touch && !(event.target instanceof Node && area.current?.contains(event.target)))
    }
    document.addEventListener("pointerdown", onPress, true)
    return () => document.removeEventListener("pointerdown", onPress, true)
  }, [])
  return { area, dismissed, onShow, opens }
}

/** Inside a chart: reports the axis label its tooltip is showing. */
export function ShownLabel({ hidden, onShow }: { hidden: boolean; onShow: (label: string | undefined) => void }) {
  const active = useIsTooltipActive()
  const label = useActiveTooltipLabel()
  const shown = active && !hidden && label !== undefined ? String(label) : undefined
  useEffect(() => onShow(shown), [onShow, shown])
  return null
}

/** Shown in a tooltip on touch screens only. */
export function TapHint() {
  return <div className="mt-1 hidden text-link [@media(hover:none)]:block">Tap again to open</div>
}
