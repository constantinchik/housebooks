"use client"

import { useState } from "react"
import { ChevronRight, ChevronsDownUp, ChevronsUpDown } from "lucide-react"
import { Button } from "@/components/ui/button"
import { ShowMore } from "@/components/finance/show-more"

export type MonthSection = {
  period: string
  label: string
  summary: { text: string; tone: string }
  /** Needs attention: open and in view until the reader folds it. */
  needsWork: boolean
  rows: React.ReactNode
}

/** Foldable months with an expand/collapse-all button that also reveals the older ones. */
export function StatementMonths({ months, visible, heading, actions, applied }: {
  months: MonthSection[]
  visible: number
  heading?: React.ReactNode
  actions?: React.ReactNode
  /** Applied-filter chips, under the heading row. */
  applied?: React.ReactNode
}) {
  // Only what the reader changed; everything else follows the month's own state.
  const [toggled, setToggled] = useState<Record<string, boolean>>({})
  const [showAll, setShowAll] = useState(false)
  const isOpen = (month: MonthSection) => toggled[month.period] ?? month.needsWork
  const pinned = months.flatMap((month, i) => (month.needsWork ? [i] : []))
  const hidden = !showAll && months.some((month, i) => i >= visible && !month.needsWork)
  const allOpen = months.length > 0 && !hidden && months.every(isOpen)
  const Icon = allOpen ? ChevronsDownUp : ChevronsUpDown
  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {heading}
        <div className="ml-auto flex items-center gap-2">
          {actions}
          {months.length ? (
            <Button
              variant="outline"
              size="sm"
              onClick={() => {
                setToggled(Object.fromEntries(months.map((month) => [month.period, !allOpen])))
                setShowAll(!allOpen)
              }}
            >
              <Icon aria-hidden />{allOpen ? "Collapse all" : "Expand all"}
            </Button>
          ) : null}
        </div>
      </div>
      {applied}
      {months.length ? (
        <ShowMore visible={visible} pinned={pinned} noun="older months" expanded={showAll} onExpandedChange={setShowAll} className="grid min-w-0 grid-cols-1 gap-3">
          {months.map((month) => {
            const open = isOpen(month)
            return (
              <details
                key={month.period}
                id={`statements-${month.period}`}
                open={open}
                onToggle={(event) => {
                  const now = event.currentTarget.open
                  if (now !== open) setToggled((before) => ({ ...before, [month.period]: now }))
                }}
                className="group scroll-mt-20 overflow-hidden rounded-xl border bg-card"
              >
                <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 px-3 sm:px-4 [&::-webkit-details-marker]:hidden">
                  <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />
                  <span className="text-sm font-medium">{month.label}</span>
                  <span className={`ml-auto rounded-full px-2 py-0.5 text-xs font-medium ${month.summary.tone}`}>{month.summary.text}</span>
                </summary>
                <ul className="divide-y divide-border border-t">{month.rows}</ul>
              </details>
            )
          })}
        </ShowMore>
      ) : <p className="py-6 text-center text-sm text-muted-foreground">No statements match.</p>}
    </>
  )
}
