"use client"

import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"

/**
 * A short label for the element it wraps, instead of the browser's `title`. A link or button keeps
 * its own tap; anything else toggles on tap. Extra props pass through, so it can sit inside another trigger.
 */
export function Tip({ label, side = "top", children, onFocus, ...props }: Omit<React.ComponentProps<typeof TooltipTrigger>, "asChild"> & {
  /** Nothing to say: the child renders alone. */
  label: React.ReactNode
  side?: React.ComponentProps<typeof TooltipContent>["side"]
}) {
  return (
    <TooltipProvider delayDuration={200}>
      <Tooltip>
        <TooltipTrigger
          asChild
          // A dialog handing focus back must not leave its button's label floating.
          onFocus={(event) => { onFocus?.(event); if (!event.target.matches(":focus-visible")) event.preventDefault() }}
          {...props}
        >
          {children}
        </TooltipTrigger>
        {label ? <TooltipContent side={side} className="max-w-72">{label}</TooltipContent> : null}
      </Tooltip>
    </TooltipProvider>
  )
}
