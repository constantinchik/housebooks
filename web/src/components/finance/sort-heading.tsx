"use client"

import { ArrowDown, ArrowUp } from "lucide-react"
import { cn } from "@/lib/utils"

/** A table column's heading that sorts by it; pressing the one in use turns it around. `sort` is "date-desc", "name-asc"… */
export function SortHeading({ field, label, first = "desc", sort, onSort, className }: { field: string; label: string; /** Names start at A; everything else at its newest or largest. */ first?: "asc" | "desc"; sort: string; onSort: (sort: string) => void; className?: string }) {
  const on = sort.startsWith(`${field}-`)
  const up = sort.endsWith("-asc")
  const Icon = up ? ArrowUp : ArrowDown
  const next = on ? `${field}-${up ? "desc" : "asc"}` : `${field}-${first}`
  return (
    <div role="columnheader" aria-sort={on ? (up ? "ascending" : "descending") : "none"} className={cn("flex", className)}>
      <button type="button" onClick={() => onSort(next)} className={cn("inline-flex min-h-9 items-center gap-1 rounded-sm text-xs font-medium hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring", on ? "text-foreground" : "text-muted-foreground")}>
        {label}
        {on ? <Icon className="size-3" aria-hidden /> : null}
      </button>
    </div>
  )
}
