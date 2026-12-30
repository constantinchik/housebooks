import Link from "next/link"
import { BrandBar, BrandMark } from "@/components/finance/brand-mark"
import { spendingOn, type Bucket } from "@/lib/finance/categories"
import { CategoryTile } from "@/components/finance/marks"
import { formatCents } from "@/lib/finance/money"
import { colorOf } from "@/lib/finance/view"

export type RankedRow = { key: string; label: string; total: number; count: number; detail?: string; href?: string; color?: string; /** The category it is, or a shop's: its tile and bar without a brand. */ bucket?: Bucket }

/** `shops`: the rows are shops, so each shows its logo, and its bar the brand's colour. */
export function RankedBars({ rows, currency, color = "var(--series-single)", shops = false }: { rows: RankedRow[]; currency: string; color?: string; shops?: boolean }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-muted-foreground">Nothing to rank.</p>
  const max = Math.max(1, ...rows.map((row) => row.total))
  return (
      <ol className="grid gap-1">
        {rows.map((row) => {
          const rowColor = row.color ?? (shops && row.bucket ? colorOf(row.bucket) : color)
          const width = `${Math.max(0, row.total) / max * 100}%`
          const count = `${row.count} transaction${row.count === 1 ? "" : "s"}`
          const content = (
            <div className={shops || row.bucket ? "grid grid-cols-[auto_minmax(0,1fr)] items-center gap-3" : undefined}>
              {shops ? <BrandMark name={row.label} type={row.bucket ? spendingOn(row.bucket) : undefined} className="size-8" /> : row.bucket ? <CategoryTile bucket={row.bucket} className="size-8" /> : null}
              <div className="min-w-0">
              <div className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 wrap-anywhere font-medium">{row.label}</span>
                <span className="shrink-0 font-mono tabular-nums">{formatCents(row.total, currency)}</span>
              </div>
              <div className="flex flex-wrap justify-between gap-x-3 text-xs text-muted-foreground">
                <span>{count}</span>
                {row.detail ? <span className="font-mono">{row.detail}</span> : null}
              </div>
              <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-muted" aria-hidden>
                {shops ? <BrandBar name={row.label} color={rowColor} width={width} /> : <div className="h-full rounded-full" style={{ width, background: rowColor }} />}
              </div>
              </div>
            </div>
          )
          const className = "block rounded-md px-2 py-1.5 text-sm focus-visible:outline-2 focus-visible:outline-ring"
          return (
            <li key={row.key} className="min-w-0">
              {row.href ? <Link href={row.href} className={`${className} hover:bg-muted/60`}>{content}</Link> : <div className={className}>{content}</div>}
            </li>
          )
        })}
      </ol>
  )
}
