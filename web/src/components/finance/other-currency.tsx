import { ChevronRight } from "lucide-react"
import { formatCents } from "@/lib/finance/money"

/** Spending in a second currency: one row with its total, opening to the full view. */
export function OtherCurrency({ currency, cents, count, children }: { currency: string; cents: number; count: number; children: React.ReactNode }) {
  return (
    <details className="group mb-6 rounded-xl border border-border bg-card open:bg-transparent">
      <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-xl px-4 text-sm focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
        <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />
        <span className="font-medium">Also in {currency}</span>
        <span className="text-xs text-muted-foreground">{count} {count === 1 ? "transaction" : "transactions"}</span>
        <span className="ml-auto font-mono font-semibold tabular-nums">{formatCents(cents, currency)}</span>
      </summary>
      <div className="px-3 pt-2 sm:px-4">{children}</div>
    </details>
  )
}
