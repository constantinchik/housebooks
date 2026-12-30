import { cn } from "@/lib/utils"

export type HintRow = {
  /** The same icon, colour and shape the page uses for this; leave out when words say it better. */
  mark?: React.ReactNode
  /** The bold first words. */
  term?: React.ReactNode
  text?: React.ReactNode
}

/** An explanation laid out as a key: one short line per idea, `"divider"` between groups, then any footnote. */
export function HintRows({ rows, note }: { rows: readonly (HintRow | "divider" | false | null | undefined)[]; note?: React.ReactNode }) {
  return (
    <div>
      <ul className="space-y-2.5">
        {rows.filter((row) => !!row).map((row, i) => row === "divider" ? <li key={i} className="border-t border-border" aria-hidden /> : (
          <li key={i} className="grid grid-cols-[1rem_minmax(0,1fr)] gap-x-3">
            {row.mark ? <span className="flex h-5 items-center justify-center text-link [&>svg]:size-4" aria-hidden>{row.mark}</span> : null}
            <span className={cn("min-w-0 wrap-anywhere", !row.mark && "col-span-2")}>{row.term ? <><b className="font-semibold">{row.term}</b> </> : null}{row.text}</span>
          </li>
        ))}
      </ul>
      {note ? <p className="mt-3 border-t border-border pt-3 text-muted-foreground">{note}</p> : null}
    </div>
  )
}

/** A filled square, split between several colours when the thing comes in several. */
export function Swatch({ colors, faded, className }: { colors?: readonly string[]; faded?: boolean; className?: string }) {
  return (
    <span className={cn("flex size-4 flex-col-reverse overflow-hidden rounded-[4px]", faded && "opacity-45", className)}>
      {colors?.map((color) => <span key={color} className="flex-1" style={{ background: color }} />)}
    </span>
  )
}

export function LineMark({ color = "var(--muted-foreground)", dashed }: { color?: string; dashed?: boolean }) {
  return <span className={cn("w-4 border-t-2", dashed && "border-dashed")} style={{ borderColor: color }} />
}
