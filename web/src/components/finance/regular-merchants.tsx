import Link from "next/link"
import { BrandMark } from "@/components/finance/brand-mark"
import { CategoryName } from "@/components/finance/marks"
import { Tip } from "@/components/finance/tip"
import { ChevronRight } from "lucide-react"
import type { Regular } from "@/lib/finance/insights"
import { merchantTransactionsHref } from "@/lib/finance/merchants"
import { ShowMore } from "@/components/finance/show-more"
import { spendingOn } from "@/lib/finance/categories"
import { formatCents } from "@/lib/finance/money"
import { colorOf, monthLabel } from "@/lib/finance/view"

export function RegularMerchants({ rows: all, months, currency, currencies, visible = 8 }: { rows: Regular[]; months: string[]; currency: string; /** What the amounts were in before they were converted. */ currencies: string[]; visible?: number }) {
  if (!all.length) return <p className="py-6 text-center text-sm text-muted-foreground">No merchant repeats across those months.</p>
  return (
    <>
      <ShowMore visible={visible} noun="more" className="divide-y divide-border" as="ul">
        {all.map((row) => (
          <li key={row.key}>
            <Link href={merchantTransactionsHref(row.key, currencies, months)} className="grid grid-cols-[auto_minmax(0,1fr)_auto_auto] items-center gap-3 rounded-md px-2 py-2.5 hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-ring">
              <BrandMark name={row.label} type={spendingOn(row.bucket)} className="size-8" />
              <div className="min-w-0">
                <div className="wrap-anywhere text-sm font-medium">{row.label}</div>
                <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <span className="size-2 shrink-0 rounded-full" style={{ background: colorOf(row.bucket) }} aria-hidden />
                  <CategoryName bucket={row.bucket} />
                </div>
                <div className="mt-1.5 flex flex-wrap gap-1" role="img" aria-label={`Charged in ${row.seen.filter(Boolean).length} of ${months.length} months`}>
                  {months.map((month, i) => ({ month, seen: row.seen[i] })).reverse().map(({ month, seen }) => (
                    <Tip key={month} label={`${monthLabel(month, "short")}: ${seen ? "charged" : "none"}`}><span className={`size-2 rounded-xs border ${seen ? "border-transparent bg-primary" : "border-muted-foreground/40"}`} /></Tip>
                  ))}
                </div>
              </div>
              <span className="whitespace-nowrap text-right font-mono text-sm tabular-nums">{formatCents(row.typical, currency)}<span className="block text-xs text-muted-foreground">per month</span></span>
              <ChevronRight className="size-4 text-muted-foreground" aria-hidden />
            </Link>
          </li>
        ))}
      </ShowMore>
      <div className="flex flex-wrap justify-between gap-2 border-t border-border px-2 pt-3 text-xs text-muted-foreground">
        <span>All {all.length} together</span>
        <span className="font-mono font-medium text-foreground">{formatCents(all.reduce((sum, row) => sum + row.typical, 0), currency)}/mo</span>
      </div>
    </>
  )
}
