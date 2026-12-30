"use client"

import { Tip } from "@/components/finance/tip"
import { cn } from "@/lib/utils"

export type AccountOption = { value: string; label: string; mark?: React.ReactNode; count?: number }

/** One chip per account: its card or logo and how many transactions it has, with the name on hover. Any number can be on. Always one row; it scrolls sideways if it must. */
export function AccountChips({ options, selected, onChange, label: group = "Accounts", noun = ["transaction", "transactions"], named = false }: {
  options: AccountOption[]; selected: readonly string[]; onChange: (selected: string[]) => void
  label?: string
  /** What the counts count: one, many. */
  noun?: readonly [string, string]
  /** Write the name on the chip, for a few short names whose marks don't speak for themselves. */
  named?: boolean
}) {
  if (options.length < 2 && !selected.length) return null
  const chip = (on: boolean) => cn(
    "inline-flex min-h-9 shrink-0 items-center gap-1 rounded-full border px-2 text-left text-xs focus-visible:outline-2 focus-visible:outline-ring focus-visible:-outline-offset-2",
    on ? "border-primary bg-primary-soft font-medium text-link" : "border-border hover:bg-muted",
  )
  return (
    <div role="group" aria-label={group} className="flex gap-1 overflow-x-auto pointer-coarse:[scrollbar-width:none] pointer-fine:[scrollbar-width:thin] max-sm:-mx-3 max-sm:px-3">
      <button type="button" aria-pressed={!selected.length} onClick={() => onChange([])} className={chip(!selected.length)}>All</button>
      {options.map(({ value, label, mark, count }) => {
        const on = selected.includes(value)
        return (
          <Tip key={value} label={named ? null : label}><button type="button" aria-label={count === undefined ? label : `${label}, ${count} ${count === 1 ? noun[0] : noun[1]}`} aria-pressed={on} onClick={() => onChange(on ? selected.filter((v) => v !== value) : [...selected, value])} className={chip(on)}>
            {mark}
            {named ? <span className="px-0.5">{label}</span> : null}
            {count === undefined ? null : <span className={cn("font-mono tabular-nums", !on && "text-muted-foreground")}>{count}</span>}
          </button></Tip>
        )
      })}
    </div>
  )
}
