"use client"

import { ArrowDown, ArrowUp } from "lucide-react"
import { cn } from "@/lib/utils"

export type SortChoice = { field: string; desc: string; asc: string }

const SORTS: readonly SortChoice[] = [
  { field: "date", desc: "Newest", asc: "Oldest" },
  { field: "amount", desc: "Largest", asc: "Smallest" },
]

/** Newest or largest first; pressing the one in use turns it around. `value` is "date-desc", "amount-asc"… `sorts` names other orders than date and amount. */
export function SortToggle({ value, onChange, sorts = SORTS }: { value: string; onChange: (value: string) => void; sorts?: readonly SortChoice[] }) {
  return (
    <div role="group" aria-label="Order" className="inline-flex shrink-0 gap-0.5 rounded-lg bg-muted p-0.5">
      {sorts.map(({ field, desc, asc }) => {
        const on = value.startsWith(`${field}-`)
        const up = value === `${field}-asc`
        const Icon = up ? ArrowUp : ArrowDown
        return (
          <button key={field} type="button" aria-pressed={on} onClick={() => onChange(`${field}-${on && !up ? "asc" : "desc"}`)}
            className={cn("inline-flex min-h-8 items-center gap-1 rounded-md px-2.5 text-xs font-medium focus-visible:outline-2 focus-visible:outline-ring", on ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground")}>
            {up ? asc : desc}
            {on ? <Icon className="size-3" aria-hidden /> : null}
          </button>
        )
      })}
    </div>
  )
}
