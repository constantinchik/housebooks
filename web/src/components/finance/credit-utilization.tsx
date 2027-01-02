import Link from "next/link"
import { HintRows, LineMark, Swatch } from "@/components/finance/hint-rows"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { TableFooter, TableSummaryLabel } from "@/components/ui/table"
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip"
import { AccountMark, accountColor, accountLabel, periodLabel } from "@/components/finance/entity"
import { Hint } from "@/components/finance/hint"
import { Tip } from "@/components/finance/tip"
import { TipCard } from "@/components/finance/tip-card"
import type { AccountPresentation } from "@/lib/finance/account-config"
import type { UtilizationCard, UtilizationMonth } from "@/lib/finance/entities"
import { formatCents, formatCompact } from "@/lib/finance/money"

type Named = { id: string; name: string; institution: string }

const percent = (rate: number) => `${(rate * 100).toFixed(rate > 0 && rate < 0.1 ? 1 : 0)}%`
const GUIDE = 0.3

const used = (card: UtilizationCard) => (card.limit ? card.balance / card.limit : 0)
/** Most used first; ties by balance, then by limit. */
const byUse = (a: UtilizationCard, b: UtilizationCard) => used(b) - used(a) || b.balance - a.balance || b.limit - a.limit

const rateTone = (rate: number) => (rate >= GUIDE ? "text-warning" : "text-foreground")
const shortMonth = (period: string) => periodLabel(period).replace(/ (\d{2})(\d{2})$/, " ’$2")

/**
 * Each month is one bar the height of the whole credit line (all limits together); each card's
 * statement balance fills it from the bottom, so the filled share is the overall utilization.
 */
export function CreditUtilization({ months, accounts, unlimited, presentation, currency, named }: {
  months: UtilizationMonth[]
  accounts: Named[]
  /** Credit cards left out because they have no limit set. */
  unlimited: Named[]
  presentation: Record<string, AccountPresentation>
  /** Cards of different currencies never share a sum: each currency has its own card, which then says which. */
  currency: string
  named: boolean
}) {
  if (!months.length) return null
  const byId = new Map(accounts.map((a) => [a.id, a]))
  const latest = months.at(-1)!
  const tallest = Math.max(...months.map((m) => m.limit))
  const cardIds = [...new Set(months.flatMap((m) => m.cards.map((c) => c.id)))]
  const name = (id: string) => accountLabel(byId.get(id)?.name ?? id, presentation[id])
  const color = (id: string) => accountColor(byId.get(id)?.institution ?? "", presentation[id])
  const derived = cardIds.filter((id) => months.some((m) => m.cards.some((c) => c.id === id && c.derived)))

  return (
    <Card className="mb-5">
      <CardHeader>
        <CardTitle className="text-xl sm:text-2xl">
          <Hint text={`Credit utilization${named ? ` · ${currency}` : ""}`}>
            <HintRows
              rows={[
                { mark: <Swatch colors={cardIds.slice(0, 3).map(color)} />, term: "Owed", text: <>when each card&rsquo;s statement closed</> },
                { mark: <Swatch className="border border-border bg-muted" />, term: "Unused,", text: "up to all your limits together" },
                { mark: <LineMark dashed />, term: "30%:", text: "staying under helps your credit score, under 10% helps most" },
              ]}
              note={<>
                A card counts from the date its limit started, as nothing owed until its first statement.
                {derived.length ? <> * {derived.map(name).join(", ")}: no balance printed, so it&rsquo;s the running total of rows up to each statement&rsquo;s end.</> : null}
              </>}
            />
          </Hint>
        </CardTitle>
      </CardHeader>
      <CardContent className="grid min-w-0 grid-cols-1 gap-5">
        <div className="flex flex-wrap items-end gap-x-8 gap-y-3">
          <div>
            <p className={`font-mono text-3xl font-semibold tabular-nums ${rateTone(latest.rate)}`}>{percent(latest.rate)}</p>
            <p className="text-xs text-muted-foreground">used · {periodLabel(latest.period)}</p>
          </div>
          <div>
            <p className="font-mono text-xl font-semibold tabular-nums">{formatCents(latest.balance, currency)}</p>
            <p className="text-xs text-muted-foreground">of {formatCents(latest.limit, currency)} credit line</p>
          </div>
        </div>

        <TooltipProvider delayDuration={150}>
          <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-2">
            <div className="flex h-36 flex-col justify-between text-right font-mono text-[10px] text-muted-foreground sm:h-48" aria-hidden>
              <span>{formatCompact(tallest, currency)}</span>
              <span>{formatCompact(0, currency)}</span>
            </div>
            <ol className="grid gap-1 sm:gap-2" style={{ gridTemplateColumns: `repeat(${months.length}, minmax(0, 1fr))` }} aria-label="Utilization by statement month, oldest first">
              {months.map((month) => (
                <li key={month.period} className="flex min-w-0 flex-col">
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <div
                        tabIndex={0}
                        aria-label={`${periodLabel(month.period)}: ${percent(month.rate)} used, ${formatCents(month.balance, currency)} of ${formatCents(month.limit, currency)}`}
                        className="flex h-36 flex-col justify-end rounded-sm border-b border-border focus-visible:outline-2 focus-visible:outline-ring sm:h-48"
                      >
                        <div
                          className="relative flex flex-col justify-end gap-[2px] overflow-hidden rounded-t-[4px] border border-b-0 border-border bg-muted/50 hover:bg-muted"
                          style={{ height: `${(month.limit / tallest) * 100}%` }}
                        >
                          <span className="pointer-events-none absolute inset-x-0 border-t border-dashed border-muted-foreground/40" style={{ bottom: `${GUIDE * 100}%` }} aria-hidden />
                          {/* The month's utilization sits on top of its filled part. */}
                          <span className={`relative px-0.5 pb-0.5 text-center font-mono text-[10px] font-medium leading-none tabular-nums sm:text-[11px] ${rateTone(month.rate)}`} aria-hidden>
                            {percent(month.rate)}
                          </span>
                          {month.cards.filter((c) => c.balance > 0).reverse().map((card) => (
                            <span key={card.id} className="shrink-0" style={{ height: `${(card.balance / month.limit) * 100}%`, minHeight: 2, backgroundColor: color(card.id) }} />
                          ))}
                        </div>
                      </div>
                    </TooltipTrigger>
                    <TooltipContent className="p-3">
                      <TipCard
                        title={`${periodLabel(month.period)} · ${percent(month.rate)} used`}
                        rows={month.cards.toSorted(byUse).map((card) => ({
                          key: card.id,
                          color: color(card.id),
                          label: `${name(card.id)}${!card.period ? " (no statement yet)" : card.period !== month.period ? ` (${shortMonth(card.period)})` : ""}`,
                          value: `${formatCents(card.balance, currency)} / ${formatCompact(card.limit, currency)} · ${percent(used(card))}`,
                        }))}
                        total={{ label: "All cards with limits", value: `${formatCents(month.balance, currency)} / ${formatCompact(month.limit, currency)}` }}
                      />
                    </TooltipContent>
                  </Tooltip>
                  <div className="grid min-h-8 place-content-center text-center font-mono text-[10px] text-muted-foreground tabular-nums">{shortMonth(month.period)}</div>
                </li>
              ))}
            </ol>
          </div>
        </TooltipProvider>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[440px] text-sm [&_tr>*]:px-2">
            <caption className="sr-only">Latest statement balance and limit per card</caption>
            <thead>
              <tr className="border-b text-left text-xs text-muted-foreground">
                <th scope="col" className="py-2 font-normal">Card</th>
                <th scope="col" className="py-2 text-right font-normal">Statement balance</th>
                <th scope="col" className="py-2 text-right font-normal">Limit</th>
                <th scope="col" aria-sort="descending" className="py-2 text-right font-normal">Used</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {latest.cards.toSorted(byUse).map((card) => {
                const account = byId.get(card.id)
                return (
                  <tr key={card.id}>
                    <th scope="row" className="py-2 text-left font-sans font-normal">
                      <Link href={card.statementId ? `/statements/${card.statementId}` : `/accounts/${encodeURIComponent(card.id)}`} className="inline-flex items-center gap-2 hover:underline">
                        <span className="size-2.5 shrink-0 rounded-sm" style={{ backgroundColor: color(card.id) }} aria-hidden />
                        {account ? <AccountMark id={card.id} institution={account.institution} presentation={presentation[card.id]} /> : null}
                        <span className="sm:contents">
                          <span className="block">{name(card.id)}</span>
                          <span className="block text-xs text-muted-foreground">{card.period ? periodLabel(card.period) : "No statement yet"}</span>
                        </span>
                      </Link>
                    </th>
                    <td className="py-2 text-right font-mono tabular-nums">
                      {formatCents(card.balance, currency)}
                      {card.derived ? <Tip label="Calculated from the statement's rows"><span className="text-muted-foreground" tabIndex={0}>*</span></Tip> : null}
                    </td>
                    <td className="py-2 text-right font-mono tabular-nums">{formatCents(card.limit, currency)}</td>
                    <td className={`py-2 text-right font-mono tabular-nums ${rateTone(used(card))}`}>{percent(used(card))}</td>
                  </tr>
                )
              })}
            </tbody>
            <TableFooter>
              <tr>
                <TableSummaryLabel>All cards with limits</TableSummaryLabel>
                <td className="py-2 text-right font-mono tabular-nums">{formatCents(latest.balance, currency)}</td>
                <td className="py-2 text-right font-mono tabular-nums">{formatCents(latest.limit, currency)}</td>
                <td className={`py-2 text-right font-mono tabular-nums ${rateTone(latest.rate)}`}>{percent(latest.rate)}</td>
              </tr>
            </TableFooter>
          </table>
        </div>
        {unlimited.length ? (
          <p className="text-xs text-muted-foreground">
            Not counted, no credit limit set: {unlimited.map((a) => accountLabel(a.name, presentation[a.id])).join(", ")}. Set one on the{" "}
            <Link href="/accounts" className="text-link hover:underline">Accounts</Link> page.
          </p>
        ) : null}
      </CardContent>
    </Card>
  )
}
