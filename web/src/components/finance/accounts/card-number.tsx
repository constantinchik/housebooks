"use client"

import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { TipCard } from "@/components/finance/tip-card"
import { periodLabel } from "@/components/finance/entity"
import type { AccountEnding } from "@/lib/finance/entities"
import { cn } from "@/lib/utils"

/** The newest number of a card or account; the ones it replaced show on hover, focus or tap. */
export function CardNumber({ endings, className }: { endings: AccountEnding[]; className?: string }) {
  const [current, ...earlier] = endings
  if (!current) return null
  if (!earlier.length) return <span className={cn("pointer-events-none", className)}>•••• {current.ending}</span>
  return (
    <TooltipProvider>
      <Tooltip>
        <TooltipTrigger asChild tapToggle>
          <button type="button" className={cn("z-10 cursor-default focus-visible:outline-2 focus-visible:outline-ring", className)}>
            •••• {current.ending}<span className="sr-only">, earlier numbers</span>
          </button>
        </TooltipTrigger>
        <TooltipContent side="top" sideOffset={4} className="p-3">
          <TipCard title="Earlier numbers" rows={earlier.map(({ ending, seen }) => ({ key: ending, label: seen ? `until ${periodLabel(seen)}` : "before", value: `•••• ${ending}` }))} />
        </TooltipContent>
      </Tooltip>
    </TooltipProvider>
  )
}
