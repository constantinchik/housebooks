"use client"

import { Children, useState } from "react"
import { cn } from "@/lib/utils"

/**
 * Shows the first `visible` children (plus any listed in `pinned`) and a button that reveals the rest.
 * `variant="chip"` puts the button inline among filter chips; `"block"` puts it under a list.
 */
export function ShowMore({ children, visible, pinned = [], noun = "more", variant = "block", expanded: controlled, onExpandedChange, className, as: Element = "div", ...rest }: {
  children: React.ReactNode
  visible: number
  pinned?: number[]
  noun?: string
  variant?: "chip" | "block"
  /** Pass both to control it from outside. */
  expanded?: boolean
  onExpandedChange?: (expanded: boolean) => void
  className?: string
  /** Use "ul" when the children are list items. */
  as?: "div" | "ul"
} & Omit<React.HTMLAttributes<HTMLElement>, "children">) {
  const [inner, setInner] = useState(false)
  const expanded = controlled ?? inner
  const items = Children.toArray(children)
  const keep = new Set(pinned)
  const shown = expanded ? items : items.filter((_, i) => i < visible || keep.has(i))
  const hidden = items.length - shown.length
  const toggle = items.length > visible + pinned.filter((i) => i >= visible).length ? (
    <button
      type="button"
      aria-expanded={expanded}
      onClick={() => {
        setInner(!expanded)
        onExpandedChange?.(!expanded)
      }}
      className={cn(
        "focus-visible:outline-2 focus-visible:outline-ring",
        variant === "chip"
          ? "inline-flex min-h-9 items-center rounded-full border border-dashed border-border px-3 text-xs text-link hover:bg-muted"
          : "min-h-11 w-full rounded-xl border border-dashed border-border text-sm text-link hover:bg-muted/60",
      )}
    >
      {expanded ? "Show less" : `Show ${hidden} ${noun}`}
    </button>
  ) : null
  return (
    <Element className={className} {...rest}>
      {shown}
      {Element === "ul" && toggle ? <li>{toggle}</li> : toggle}
    </Element>
  )
}
