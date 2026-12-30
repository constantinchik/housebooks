import { CircleAlert, CircleCheck, CircleDashed, House, MonitorSmartphone, Package, Shirt, TrendingDown, TrendingUp, TrendingUpDown } from "lucide-react"
import { Swatch } from "@/components/finance/hint-rows"
import { KIND_ICONS } from "@/components/finance/kind-icons"
import { UNCATEGORIZED, bucketOf, isSpendingKind, type TypeChoice } from "@/lib/finance/categories"
import { colorOf } from "@/lib/finance/view"
import { cn } from "@/lib/utils"

/**
 * What each mark in the app means. The page and the popup that explains it both draw from here,
 * so they can't drift apart. Look here before picking an icon or colour; add a concept here
 * as soon as a second place needs it.
 */

// ---- A change against another period: the line goes the way the money did. ----

export type Direction = "up" | "down" | "flat"

/** For spending, up is the cautionary direction. */
export const changeTone: Record<Direction, string> = { up: "text-warning", down: "text-success", flat: "text-muted-foreground" }

const CHANGE_ICONS = { up: TrendingUp, down: TrendingDown, flat: TrendingUpDown }

export function ChangeMark({ direction, className, label }: { direction: Direction; className?: string; label?: string }) {
  const Icon = CHANGE_ICONS[direction]
  return <Icon className={cn("shrink-0", changeTone[direction], className)} aria-label={label} aria-hidden={label ? undefined : true} />
}

// ---- A statement month. ----

export const STATEMENT_STATUS = {
  addsUp: { Icon: CircleCheck, tone: "text-success", term: "Adds up:", means: "matches its totals and the previous closing balance" },
  attention: { Icon: CircleAlert, tone: "text-warning", term: "Needs attention:", means: "missing, or doesn’t add up" },
  notDue: { Icon: CircleDashed, tone: "text-muted-foreground", term: "Not due yet", means: undefined },
  done: { Icon: CircleCheck, tone: "text-muted-foreground", term: "Settled", means: "without a statement, or added with no totals to check" },
}

export function StatementMark({ status, className, label }: { status: keyof typeof STATEMENT_STATUS; className?: string; label?: string }) {
  const { Icon, tone } = STATEMENT_STATUS[status]
  return <Icon className={cn(tone, className)} aria-label={label} aria-hidden={label ? undefined : true} />
}

// ---- A next action's dot on the timeline. ----

export const ACTION_STATUS = {
  done: { dot: "border-success bg-success", term: "Green:", means: "done" },
  next: { dot: "border-primary bg-primary", term: "Blue:", means: "next up" },
  overdue: { dot: "border-warning", term: "Amber:", means: "past its date and still open" },
}

export function ActionDot({ status, className }: { status?: keyof typeof ACTION_STATUS; className?: string }) {
  return <span className={cn("size-2.5 rounded-full border-2 bg-card", status && ACTION_STATUS[status].dot, className)} aria-hidden />
}

// ---- A live price. ----

export function PriceDot({ stale, className, label }: { stale?: boolean; className?: string; label?: string }) {
  return <span className={cn("inline-block size-1.5 rounded-full", stale ? "bg-warning" : "bg-success", className)} aria-label={label} aria-hidden={label ? undefined : true} />
}

// ---- Money buckets. ----

/** Colours validated for colour-blind separation on the dark card surface (spec: UI decisions). */
export const BUCKET_COLORS = { cash: "#0aac23", registered: "#e24d8b", equity: "#635bff", crypto: "#d28e05" }
export const OWED_COLOR = "#e5484d"

/** Private shares: solid once vested, faded until then. */
export function VestingMark({ unvested }: { unvested?: boolean }) {
  return <Swatch colors={[BUCKET_COLORS.equity]} faded={unvested} />
}

// ---- A month with only part of its data: hollow. ----

export function PartialMark() {
  return <Swatch className="border-2 border-muted-foreground" />
}

// ---- What an inventory item is; also stands in for a missing photo. ----

const ITEM_ICONS: Record<string, typeof Package> = { Clothing: Shirt, Technology: MonitorSmartphone, Home: House }

export function ItemMark({ category, className }: { category: string | null; className?: string }) {
  const Icon = ITEM_ICONS[category ?? ""] ?? Package
  return <Icon className={cn("size-4 shrink-0", className)} aria-hidden />
}

// ---- Whether a purchase has its charge. With one there is nothing to say. ----

export const CHARGE_STATUS = {
  review: { Icon: CircleAlert, tone: "text-warning", label: "Match to review" },
  waiting: { Icon: CircleDashed, tone: "text-muted-foreground", label: "Awaiting statement" },
  unmatched: { Icon: CircleDashed, tone: "text-muted-foreground", label: "No charge found" },
}

export function ChargeStatus({ status, className }: { status: keyof typeof CHARGE_STATUS; className?: string }) {
  const { Icon, tone, label } = CHARGE_STATUS[status]
  return <span className={cn("inline-flex items-center gap-1.5 text-xs", tone, className)}><Icon className="size-3.5 shrink-0" aria-hidden />{label}</span>
}

// ---- What a transaction is: a category's coloured dot, or an icon when it isn't spending. ----

export function TypeMark({ kind, category }: TypeChoice) {
  if (!isSpendingKind(kind)) {
    const Icon = KIND_ICONS[kind] ?? CircleDashed
    return <Icon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
  }
  const bucket = bucketOf(category)
  if (bucket === UNCATEGORIZED) return <CircleAlert className="size-3.5 shrink-0 text-warning" aria-hidden />
  return <span className="mx-0.5 size-2.5 shrink-0 rounded-full" style={{ background: colorOf(bucket) }} aria-hidden />
}

// A category's icon and tile need the category list, which only components in the browser have.
export { CategoryGlyph, CategoryKeyTile, CategoryName, CategoryTile, TypeLabel, TypeTile } from "@/components/finance/category-marks"
