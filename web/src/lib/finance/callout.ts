export type CalloutSegment = { key: string; label: string; color: string; value: number }

export const CALLOUT = { width: 272, maxWidth: 340, gap: 12 } as const

/** A stacked bar's segments as they are drawn, top to bottom: values stack up from zero in the given order, credits down. */
export function drawnOrder<T extends { value: number }>(segments: readonly T[]): T[] {
  return [...segments.filter((s) => s.value > 0).reverse(), ...segments.filter((s) => s.value < 0)]
}

/**
 * Where the tooltip goes: beside the bar, or, when neither side has room (phones), clear of the
 * whole chart ("apart"), so every month stays visible and reachable.
 */
export function placeCallout(bar: { left: number; right: number }, chartWidth: number): { apart: boolean; left: number; width: number } {
  const { width, maxWidth, gap } = CALLOUT
  if (chartWidth - bar.right - gap >= width) return { apart: false, left: bar.right + gap, width }
  if (bar.left - gap >= width) return { apart: false, left: bar.left - gap - width, width }
  const apart = Math.min(chartWidth, maxWidth)
  return { apart: true, left: (chartWidth - apart) / 2, width: apart }
}
