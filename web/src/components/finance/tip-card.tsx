import { cn } from "@/lib/utils"

export type TipRow = { label: React.ReactNode; value?: React.ReactNode; color?: string; key?: string }

/** The inside of a tooltip: a title over the brand line, aligned label and amount rows, then a total and a note. */
export function TipCard({ title, rows, total, note, children, className }: {
  title?: React.ReactNode
  rows?: readonly TipRow[]
  total?: { label: React.ReactNode; value: React.ReactNode }
  note?: React.ReactNode
  children?: React.ReactNode
  className?: string
}) {
  return (
    <div className={cn("flex min-w-44 flex-col gap-1", className)}>
      {title ? <div className="relative mb-1.5 pb-1.5 font-mono text-[13px] font-semibold after:absolute after:bottom-0 after:left-0 after:h-0.5 after:w-4 after:rounded-full after:bg-primary">{title}</div> : null}
      {rows?.map((row, i) => (
        <div key={row.key ?? i} className="flex items-baseline justify-between gap-4">
          <span className="flex min-w-0 items-center gap-1.5 text-muted-foreground">
            {row.color ? <span className="size-2 shrink-0 rounded-[3px]" style={{ background: row.color }} aria-hidden /> : null}
            {row.label}
          </span>
          {row.value !== undefined ? <span className="shrink-0 text-right font-mono font-medium tabular-nums">{row.value}</span> : null}
        </div>
      ))}
      {children}
      {total ? (
        <div className="mt-1 flex items-baseline justify-between gap-4 border-t border-input pt-1.5 font-semibold">
          <span>{total.label}</span>
          <span className="shrink-0 font-mono tabular-nums">{total.value}</span>
        </div>
      ) : null}
      {note ? <div className="mt-1 max-w-72 text-muted-foreground">{note}</div> : null}
    </div>
  )
}
