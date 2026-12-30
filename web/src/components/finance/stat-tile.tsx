import { ChangeMark, changeTone, type Direction } from "@/components/finance/marks"
import { cn } from "@/lib/utils"

export type Delta = { text: string; direction: Direction }

/**
 * Stat tile: label, value (proportional figures), an optional signed delta vs a named period
 * and an optional trend. The mark and words carry the meaning, the colour only reinforces it.
 */
export function StatTile({ label, value, icon, detail, delta, children }: { label: string; value: React.ReactNode; /** Before the value, when it names something with an icon. */ icon?: React.ReactNode; detail?: React.ReactNode; delta?: Delta; children?: React.ReactNode }) {
  return (
    <div className="flex min-w-0 flex-col rounded-xl border border-border bg-card px-3 py-3 sm:px-4">
      <div className="eyebrow whitespace-normal">{label}</div>
      <div className={cn("mt-1 font-mono font-semibold wrap-anywhere", icon && "flex items-center gap-2", typeof value === "string" && value.length > 14 ? "text-base leading-7" : "text-lg sm:text-xl")}>{icon}{icon ? <span className="min-w-0">{value}</span> : value}</div>
      {delta ? (
        <div className={cn("mt-0.5 flex items-center gap-1 text-xs", changeTone[delta.direction])}>
          <ChangeMark direction={delta.direction} className="size-3.5" />
          <span className="min-w-0">{delta.text}</span>
        </div>
      ) : null}
      {detail ? <div className="mt-0.5 text-xs text-muted-foreground">{detail}</div> : null}
      {children ? <div className="mt-auto pt-2">{children}</div> : null}
    </div>
  )
}

/** Signed change of `current` against `reference`, worded for spending. */
export function spendDelta(current: number, reference: number | undefined, against: string): Delta | undefined {
  if (reference === undefined || reference <= 0) return undefined
  const pct = Math.round(((current - reference) / reference) * 100)
  if (pct === 0) return { text: `in line with ${against}`, direction: "flat" }
  return { text: `${Math.abs(pct)}% ${pct > 0 ? "above" : "below"} ${against}`, direction: pct > 0 ? "up" : "down" }
}

export function KpiRow({ children }: { children: React.ReactNode }) {
  return <div className="mb-6 grid grid-cols-2 gap-2 sm:gap-3 xl:grid-cols-4">{children}</div>
}
