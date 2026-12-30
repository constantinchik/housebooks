"use client"

import { Info } from "lucide-react"
import { Tooltip as TooltipPrimitive } from "radix-ui"
import { HintRows } from "@/components/finance/hint-rows"
import { Tooltip, TooltipProvider, TooltipTrigger, tooltipSurface } from "@/components/ui/tooltip"
import { cn } from "@/lib/utils"

/**
 * Text that explains itself: a short brand line under its first letters says there is more.
 * Hover, focus or tap stretches the line under all of it and opens the explanation.
 * `small` is for labels and row text rather than headings. Lay the explanation out with `HintRows`;
 * a single plain sentence gets the info mark by itself.
 */
export function Hint({ text, children, small = false, above = false, className }: {
  text: React.ReactNode
  children: React.ReactNode
  small?: boolean
  /** On a desktop, open upward when there is room, so the card below stays readable. */
  above?: boolean
  className?: string
}) {
  return (
    <TooltipProvider delayDuration={100}>
      <Tooltip>
        <TooltipTrigger asChild tapToggle>
          <button type="button" className={cn("group/hint relative inline-block cursor-help text-left outline-none select-none [-webkit-tap-highlight-color:transparent] after:absolute after:-inset-x-1 after:-inset-y-2", className)}>
            {text}
            <span
              aria-hidden
              className={cn(
                "absolute left-0 rounded-full bg-primary transition-[width] duration-200 ease-out group-hover/hint:w-full group-focus-visible/hint:w-full group-data-[state=delayed-open]/hint:w-full group-data-[state=instant-open]/hint:w-full motion-reduce:transition-none",
                small ? "-bottom-0.5 h-0.5 w-3" : "-bottom-1.5 h-[3px] w-6",
              )}
            />
          </button>
        </TooltipTrigger>
        <TooltipPrimitive.Portal>
          <TooltipPrimitive.Content
            data-slot="hint-content"
            // Only rendered once open, so the window is there to ask.
            side={above && typeof window !== "undefined" && window.matchMedia("(min-width: 768px)").matches ? "top" : "bottom"}
            align="start"
            sideOffset={small ? 8 : 12}
            collisionPadding={{ top: 64, right: 12, bottom: 12, left: 12 }}
            className={cn(tooltipSurface, "z-50 w-max max-w-[min(21rem,calc(100vw-24px))] origin-(--radix-tooltip-content-transform-origin) animate-in space-y-2 p-4 font-sans font-normal tracking-normal normal-case fade-in-0 slide-in-from-top-1")}
          >
            {typeof children === "string" ? <HintRows rows={[{ mark: <Info />, text: children }]} /> : children}
          </TooltipPrimitive.Content>
        </TooltipPrimitive.Portal>
      </Tooltip>
    </TooltipProvider>
  )
}
