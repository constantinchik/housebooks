"use client"

import { createContext, startTransition, useContext, useOptimistic, useTransition } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Check, ListFilter, ShoppingBag, X } from "lucide-react"
import { Button } from "@/components/ui/button"
import { AccountChips } from "@/components/finance/transactions/account-chips"
import { SortToggle } from "@/components/finance/transactions/sort-toggle"
import { Dialog, DialogClose, DialogContent, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { selectionHref, toggleValue, type FilterSelection } from "@/lib/finance/filter-selection"
import { hidesNonSpending, type Search } from "@/lib/finance/filters"
import { isSpendingKind } from "@/lib/finance/categories"
import { cn } from "@/lib/utils"

export type FilterSection = {
  /** URL parameter. */
  key: string
  label: string
  /** Pills for a few short values, full-width rows for names (a column of their own); dates give a from–to pair (`from`, `to`).
   *  "strip" stands on the page itself (`FilterStrip`) instead of in the dialog. */
  style: "pills" | "rows" | "dates" | "strip"
  options?: { value: string; label: string; mark?: React.ReactNode; /** Shown on a strip's chips. */ count?: number }[]
  /** A strip whose chips show their names, and what its counts count (one, many). */
  named?: boolean
  noun?: readonly [string, string]
}

type FilterProps = {
  base: string
  selection: FilterSelection
  sections: FilterSection[]
  /** Parameters to keep that aren't chosen here (search, sort). */
  rest?: Search
  /** What "Clear all" keeps; everything in `rest` by default. */
  keep?: Search
}

const focus = "focus-visible:outline-2 focus-visible:outline-ring"

/** How the list is shown rather than a filter: kept with the choices, but not counted and not cleared. */
const VIEW = "nonspending"
const viewOf = (selection: FilterSelection): FilterSelection => (selection[VIEW]?.length ? { [VIEW]: selection[VIEW] } : {})
const activeClass = "border-primary bg-primary-soft text-link hover:bg-primary-soft hover:text-link"

type Chosen = [FilterSelection, (next: FilterSelection) => void]
const SharedChoice = createContext<Chosen | null>(null)

/** Around a page with more than one filter control: they build on the same choices, so quick clicks across them add up. */
export function FilterScope({ selection, children }: { selection: FilterSelection; children: React.ReactNode }) {
  return <SharedChoice.Provider value={useOptimistic(selection)}>{children}</SharedChoice.Provider>
}

/** What is chosen, shown at once and built upon, so quick clicks add up instead of each replacing the last. */
function useChoice(selection: FilterSelection): Chosen {
  const own = useOptimistic(selection)
  return useContext(SharedChoice) ?? own
}

/** A page's main filter, always in view: one chip per account, or per category on Inventory. */
export function FilterStrip({ base, selection, sections, rest }: FilterProps) {
  const router = useRouter()
  const [chosen, choose] = useChoice(selection)
  const section = sections.find((s) => s.style === "strip")
  if (!section?.options) return null
  const apply = (values: string[]) => startTransition(() => {
    const next = { ...chosen, [section.key]: values }
    choose(next)
    router.push(selectionHref(base, next, rest), { scroll: false })
  })
  return <AccountChips label={section.label} noun={section.noun} named={section.named} options={section.options} selected={chosen[section.key] ?? []} onChange={apply} />
}

type SortProps = Pick<FilterProps, "base" | "selection" | "rest"> & { value: string }

/** The order kept in the URL beside the filters: what to show as chosen, at once, and how to change it. */
export function useFilterSort({ base, selection, rest, value }: SortProps): [string, (sort: string) => void] {
  const router = useRouter()
  const [chosen] = useChoice(selection)
  const [shown, show] = useOptimistic(value)
  return [shown, (sort) => startTransition(() => {
    show(sort)
    router.push(selectionHref(base, chosen, { ...rest, sort: sort === "date-desc" ? undefined : sort }), { scroll: false })
  })]
}

/** Newest or largest first, kept in the URL. */
export function FilterSort(props: SortProps) {
  const [shown, onSort] = useFilterSort(props)
  return <SortToggle value={shown} onChange={onSort} />
}

/** Spending only, or everything. `on` is what the page shows; a press shows the new state at once. */
export function SpendingToggle({ base, selection, rest, on, statement }: Pick<FilterProps, "base" | "selection" | "rest"> & { on: boolean; statement?: number }) {
  const router = useRouter()
  const [chosen, choose] = useChoice(selection)
  const [shown, show] = useOptimistic(on)
  const pressed = shown && hidesNonSpending({ view: chosen[VIEW]?.[0], kinds: chosen.kind, statement })
  const toggle = () => startTransition(() => {
    // Hiding drops a chosen type that isn't spending, which would otherwise keep those rows on the page.
    const next = pressed
      ? { ...chosen, [VIEW]: ["show"] }
      : { ...chosen, kind: (chosen.kind ?? []).filter(isSpendingKind), [VIEW]: statement === undefined ? [] : ["hide"] }
    show(!pressed)
    choose(next)
    router.push(selectionHref(base, next, rest), { scroll: false })
  })
  return (
    <Button type="button" variant="outline" size="sm" aria-pressed={pressed} onClick={toggle} className={cn("shrink-0", pressed && activeClass)}>
      <ShoppingBag aria-hidden />
      Spending only
    </Button>
  )
}

/** Dialog width by how many columns it has. */
const WIDTHS = ["md:max-w-md", "md:max-w-md", "md:max-w-2xl", "md:max-w-4xl"]

/**
 * One small button for every filter; highlighted, with a count, while any applies. Any number of values can be on.
 * They open in a dialog: short choices share a column, and each long list has its own.
 * `done` labels the button that closes it, such as how many rows match.
 */
export function FilterButton({ base, selection, sections, rest, keep = rest, done = "Done" }: FilterProps & { done?: string }) {
  const router = useRouter()
  const [chosen, choose] = useChoice(selection)
  const strips = new Set(sections.filter((s) => s.style === "strip").map((s) => s.key))
  const count = Object.entries(chosen).reduce((n, [key, values]) => n + (strips.has(key) || key === VIEW ? 0 : values.length), 0)
  const [pending, start] = useTransition()
  const apply = (next: FilterSelection, kept = rest) => start(() => {
    choose(next)
    router.push(selectionHref(base, next, kept), { scroll: false })
  })
  const body = (section: FilterSection) => {
    if (section.style === "dates") {
      return (
        <div className="grid grid-cols-2 gap-2 px-1">
          {(["from", "to"] as const).map((key) => (
            <label key={key} className="grid min-w-0 gap-1 text-xs text-muted-foreground">{key === "from" ? "From" : "Through"}
              <input
                key={selection[key]?.[0] ?? ""} type="date" defaultValue={chosen[key]?.[0]}
                // A year being typed passes through values like 0002; wait for a real one.
                onChange={(event) => { const value = event.target.value; if (!value || value >= "2000") apply({ ...chosen, [key]: value ? [value] : [] }) }}
                className={cn(focus, "h-9 w-full min-w-0 rounded-md border border-input bg-transparent px-2 text-sm text-foreground")}
              />
            </label>
          ))}
        </div>
      )
    }
    const pills = section.style === "pills"
    return (
      <div className={pills ? "flex flex-wrap gap-1.5" : undefined}>
        {section.options?.map(({ value, label, mark }) => {
          const on = chosen[section.key]?.includes(value) ?? false
          return (
            <button key={value} type="button" role="checkbox" aria-checked={on} onClick={() => apply(toggleValue(chosen, section.key, value))}
              className={cn(focus, pills
                ? cn("min-h-8 rounded-full border px-3 text-xs", on ? "border-transparent bg-primary-soft font-medium text-link" : "border-border hover:bg-muted")
                : cn("flex min-h-10 w-full items-center gap-2.5 rounded-md px-1 py-1.5 text-left text-sm hover:bg-muted md:min-h-8", on && "font-medium"))}>
              {pills ? null : (
                <span className={cn("flex size-4 shrink-0 items-center justify-center rounded-[4px] border", on ? "border-primary bg-primary text-primary-foreground" : "border-input")} aria-hidden>
                  {on ? <Check className="size-3" /> : null}
                </span>
              )}
              {mark}
              <span className="min-w-0 wrap-anywhere">{label}</span>
            </button>
          )
        })}
      </div>
    )
  }
  const block = (section: FilterSection) => (
    <div key={section.key} role="group" aria-label={section.label}>
      <p className="mb-1.5 px-1 text-xs font-medium text-muted-foreground">{section.label}</p>
      {body(section)}
    </div>
  )
  const shown = sections.filter((s) => s.style === "dates" || (s.style !== "strip" && s.options?.length))
  const short = shown.filter((s) => s.style !== "rows")
  const long = shown.filter((s) => s.style === "rows")
  const columns = long.length + (short.length ? 1 : 0)
  if (!columns) return null
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button variant="outline" size="sm" className={cn("shrink-0", count > 0 && activeClass)}>
          <ListFilter aria-hidden />
          Filter
          {count ? <span className="rounded-full bg-primary px-1.5 text-[11px] leading-4 text-primary-foreground">{count}<span className="sr-only"> applied</span></span> : null}
        </Button>
      </DialogTrigger>
      <DialogContent aria-describedby={undefined} className={cn("flex flex-col gap-0 overflow-hidden p-0", WIDTHS[columns])}>
        <div className="flex items-center justify-between gap-3 border-b py-3 pr-12 pl-5">
          <DialogTitle className="text-base">Filters</DialogTitle>
          <button type="button" disabled={!count} onClick={() => apply(viewOf(chosen), keep)} className={cn(focus, "rounded-sm text-sm text-link hover:underline disabled:invisible")}>Clear all</button>
        </div>
        <div className={cn("grid min-h-0 gap-5 overflow-y-auto p-4", columns === 2 && "md:grid-cols-2", columns >= 3 && "md:grid-cols-3")}>
          {short.length ? <div className="flex min-w-0 flex-col gap-5">{short.map(block)}</div> : null}
          {long.map(block)}
        </div>
        <div className="flex justify-end border-t p-3">
          <DialogClose asChild><Button size="sm" className={cn("max-md:h-10 max-md:w-full", pending && "opacity-60")}>{done}</Button></DialogClose>
        </div>
      </DialogContent>
    </Dialog>
  )
}

/** The filters in force; each chip removes its own. `extra` are ones set by a link, not in the popup. */
export function AppliedFilters({ base, selection, sections, rest, keep = rest, extra = [], className }: FilterProps & { extra?: { label: string; href: string }[]; className?: string }) {
  const chips = [
    ...sections.filter((s) => s.style !== "strip").flatMap((section) => section.style === "dates"
      ? (["from", "to"] as const).flatMap((key) => (selection[key] ?? []).map((value) => ({ key, value, label: `${key === "from" ? "From" : "Through"} ${value}`, mark: undefined })))
      : (section.options ?? []).filter((o) => selection[section.key]?.includes(o.value)).map(({ value, label, mark }) => ({ key: section.key, value, label, mark })))
      .map((chip) => ({ label: chip.label, mark: chip.mark, href: selectionHref(base, toggleValue(selection, chip.key, chip.value), rest) })),
    ...extra.map((chip) => ({ ...chip, mark: undefined })),
  ]
  if (!chips.length) return null
  return (
    <div className={cn("mb-3 flex flex-wrap items-center gap-2", className)} role="group" aria-label="Applied filters">
      {chips.map((chip) => (
        <Link key={chip.href} href={chip.href} scroll={false} aria-label={`Remove filter: ${chip.label}`} className="inline-flex min-h-8 max-w-full items-center gap-1.5 rounded-full bg-primary-soft px-2.5 text-xs font-medium text-link hover:opacity-80">
          {chip.mark}<span className="min-w-0 wrap-anywhere">{chip.label}</span><X className="size-3.5 shrink-0" aria-hidden />
        </Link>
      ))}
      <Link href={selectionHref(base, viewOf(selection), keep)} scroll={false} className="px-1 text-xs text-muted-foreground hover:text-foreground hover:underline">Clear all</Link>
    </div>
  )
}
