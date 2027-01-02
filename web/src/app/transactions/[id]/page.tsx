import Link from "next/link"
import { HintRows } from "@/components/finance/hint-rows"
import { notFound } from "next/navigation"
import { Card, CardContent } from "@/components/ui/card"
import { BrandMark } from "@/components/finance/brand-mark"
import { CardHeading } from "@/components/finance/card-heading"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { GroupMark, AccountMark, Crumbs, accountLabel, periodLabel } from "@/components/finance/entity"
import { GroupChip } from "@/components/finance/transactions/group-chip"
import { CopyId } from "@/components/finance/copy-box"
import { cn } from "@/lib/utils"
import { TypeChip } from "@/components/finance/transactions/type-chip"
import { AskAiButton, LiveReview, ReviewCard } from "@/components/finance/transactions/ai-review"
import { Skeleton } from "@/components/ui/skeleton"
import { financeApi } from "@/lib/finance/finance-api"
import { dayAndTime } from "@/lib/finance/mail-schedule"
import { MatchingRulesCard } from "@/components/finance/transactions/matching-rules"
import { readNameFacts, ruleHref, type MatchingRules, type NameFacts, type RulePlan } from "@/lib/finance/transaction-review"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PageHeading } from "@/components/finance/page-heading"
import { loadAccountConfig } from "@/lib/finance/account-config"
import { UNCATEGORIZED, type Categories, type TypeChoice } from "@/lib/finance/categories"
import { loadCategories } from "@/lib/finance/category-list"
import type { Rule } from "@/lib/finance/rules"
import { getTransaction, merchantSiblings, type TransactionDetail } from "@/lib/finance/entities"
import { OverrideDialog } from "@/components/finance/action-dialogs"
import { groupOptions } from "@/lib/finance/groups"
import { History, Lock } from "lucide-react"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { linePrice, purchaseReceipts } from "@/lib/finance/purchases"
import { homeCurrency } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import { spendingHref } from "@/lib/finance/view"

export const dynamic = "force-dynamic"

const ORIGINS: Record<string, string> = {
  human: "You",
  human_clear: "You (override cleared)",
  category_removed: "Category removed",
  category_moved: "Category moved",
  category_restored: "Category restored",
  rule: "Known rule",
  merchant_key: "Same merchant",
  refund_match: "Refund of a purchase",
  jev: "Jev",
  ai: "AI",
  migration: "Reviewed ledger",
  parser_repair: "Parser repair",
  runtime_rule: "Import policy",
}

const FIELDS: Record<string, string> = { category_decision: "Category", accepted_category: "Category", kind: "Type", rule: "New rule", description: "Statement text", statement_policy: "Import", legacy_review: "Review", status: "Status" }

function show(value: unknown, categories: Categories): string {
  const { typeLabel } = categories
  // An id, or the name as history from before schema 30 has it.
  const named = (text: string) => categories.get(text)?.name ?? text
  if (value === null || value === undefined) return "—"
  if (typeof value === "string") return named(value)
  if (typeof value === "object" && value && ("merchant" in value || "pattern" in value)) {
    const rule = value as Rule
    return `Always ${typeLabel({ kind: rule.kind ?? "spending", category: rule.category ?? null })}`
  }
  if (typeof value === "object" && value && "category" in value && (value as { category: unknown }).category === null && "kind" in value) return typeLabel(value as TypeChoice)
  if (typeof value === "object" && value && "category" in value) return named(String((value as { category: unknown }).category ?? "—"))
  return JSON.stringify(value)
}

/** "Mon, Jan 7, 2030": a calendar date, so no time zone. */
function dateLabel(date: string, weekday = false): string {
  const at = new Date(`${date}T00:00:00Z`)
  return Number.isNaN(at.getTime()) ? date : new Intl.DateTimeFormat("en-CA", { timeZone: "UTC", weekday: weekday ? "short" : undefined, month: "short", day: "numeric", year: weekday ? "numeric" : undefined }).format(at)
}

function Fact({ label, note, children }: { label: string; note?: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-4 py-2.5 last:pb-0 sm:grid-cols-[8rem_minmax(0,1fr)]">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 wrap-anywhere">{children}{note ? <span className="block text-xs text-muted-foreground">{note}</span> : null}</dd>
    </div>
  )
}

export default async function TransactionPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^T\d{4,}$/.test(id)) notFound()
  const presentation = await loadAccountConfig()
  let row: TransactionDetail | undefined
  let merchant: { key: string; count: number } | undefined
  let options: Awaited<ReturnType<typeof groupOptions>> = []
  let receipts: Awaited<ReturnType<typeof purchaseReceipts>> = []
  let facts: NameFacts
  try {
    ;[row, merchant, options, receipts, facts] = (await withLedger(async (db) => [(await getTransaction(db, id)), (await merchantSiblings(db, id)), (await groupOptions(db)), (await purchaseReceipts(db, id)), (await readNameFacts(db, id))] as const))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  if (!row) notFound()
  const month = row.date.slice(0, 7), categories = await loadCategories()
  const { auto, review } = facts
  const at = (iso: string) => dayAndTime(iso, facts.timeZone)
  const waiting = review?.state === "queued"
  // Only what the AI may replace turns into a skeleton.
  const naming = waiting && !review.held.name, sorting = waiting && !review.held.type
  const named = row.renamed === "transaction" ? "Given by you, for this one" : row.renamed === "merchant" ? "Given by you, for the merchant" : undefined
  const autoNote = auto ? `${auto.source === "checked" ? "Corrected by hand" : "Named automatically"} ${at(auto.at)}` : undefined
  // What the AI chose may have been removed since.
  const guess = review?.result?.type.category ? categories.past(review.result.type.category) : null
  const gone = review?.result?.type.kind === "spending" && !guess
  const choice = review?.result && !(gone && row.kind === "spending" && !row.category) ? (row.kind !== "spending" || row.category ? { kind: row.kind, category: row.category } : { kind: review.result.type.kind, category: guess }) : undefined
  const plan = choice ? await financeApi<RulePlan>("/transactions/rule-plan", { id, ...choice }) : undefined
  const matching = await financeApi<MatchingRules>("/transactions/rules", { id })
  const rules = matching.ok ? matching.data : undefined
  // A decision in the history leads to the rule behind it, while that rule still exists.
  const ruleBehind = (c: TransactionDetail["history"][number]) => {
    if (!facts.mine || !(c.field === "rule" || c.origin === "rule" || c.origin === "runtime_rule")) return undefined
    const found = rules?.rules.find(({ rule }) => c.reason === rule.reason) ?? (c.origin === "runtime_rule" ? undefined : rules?.rules[0])
    return found && ruleHref(found.index)
  }
  const history = row.history.map((c) => {
    const rule = ruleBehind(c), origin = ORIGINS[c.origin] ?? c.origin, linked = "text-link hover:underline"
    return {
      id: c.id, reason: c.reason, when: c.at.slice(0, 16).replace("T", " "),
      by: rule && c.field !== "rule" ? <Link href={rule} className={linked}>{origin}</Link> : origin,
      what: rule && c.field === "rule" ? <Link href={rule} className={linked}>New rule</Link> : FIELDS[c.field] ?? c.field.replace(/_/g, " "),
      change: <><s className="text-muted-foreground">{show(c.from, categories)}</s> → {show(c.to, categories)}</>,
    }
  })
  const accountHref = `/accounts/${encodeURIComponent(row.accountId)}`
  const rawEntries = Object.entries(row.raw ?? {}).filter(([, v]) => v !== null && v !== "" && typeof v !== "object")

  return (
    <>
      <PageHeading
        eyebrow={<Crumbs items={[{ label: "Transactions", href: "/transactions" }]} />} icon={naming ? null : <BrandMark name={row.description} text={row.statementText} type={row} className="size-8" />} title={row.description || row.id} pending={naming} beside={<CopyId value={row.id} label="transaction ID" />}>
        <OverrideDialog id={row.id} kind={row.kind} category={row.category} name={row.description} statementText={row.statementText} merchant={merchant} />
      </PageHeading>

      <div className="grid gap-6 lg:grid-cols-2 lg:items-start [&>*]:min-w-0">
        <div className="flex flex-col gap-6 [&>*]:min-w-0">
        <Card>
          <CardContent>
            <div className="flex items-start gap-4">
              <Link href={accountHref} tabIndex={-1} aria-hidden className="flex w-12 shrink-0 justify-center pt-1"><AccountMark size="lg" id={row.accountId} institution={row.institution} presentation={presentation[row.accountId]} /></Link>
              <div className="min-w-0 flex-1">
                <p className={cn("font-mono text-2xl leading-8 font-semibold tabular-nums", row.amount < 0 && "text-success")}>{formatCents(row.amount, row.currency)}{row.currency !== homeCurrency() ? <span className="ml-2 text-xs font-normal text-muted-foreground">{row.currency}</span> : null}</p>
                <Link href={accountHref} className="mt-0.5 block w-fit text-sm wrap-anywhere hover:underline">{accountLabel(row.accountName, presentation[row.accountId])}</Link>
                <p className="text-sm text-muted-foreground">{dateLabel(row.date, true)}{row.processedDate && row.processedDate !== row.date ? `, posted ${dateLabel(row.processedDate)}` : null}</p>
              </div>
              {facts.canAsk ? <AskAiButton id={row.id} review={review} /> : null}
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-2">
              {sorting ? <Skeleton className="h-7 w-32 rounded-2xl" /> : <TypeChip row={row} />}
              <GroupChip row={row} groups={options} />
            </div>
            <dl className="mt-5 divide-y border-t text-sm">
              {row.renamed || naming ? <Fact label="Name" note={naming ? undefined : named ?? autoNote}>{naming ? <Skeleton className="my-0.5 h-4 w-40 max-w-full" /> : row.description}</Fact> : null}
              {named && auto && auto.name !== row.description ? <Fact label="Automatic name" note={autoNote}>{auto.name}</Fact> : null}
              <Fact label="Statement text"><span className="font-mono text-xs leading-5">{row.statementText || "—"}</span></Fact>
              {row.statements.length ? (
                <Fact label={`Statement${row.statements.length > 1 ? "s" : ""}`}>
                  {row.statements.map((s) => (
                    <Link key={s.id} href={`/statements/${s.id}`} className="group/file block"><span className="text-link group-hover/file:underline">{periodLabel(s.period)}</span><span className="block font-mono text-xs leading-5 text-muted-foreground">{s.filename}</span></Link>
                  ))}
                </Fact>
              ) : null}
              {row.kind === "spending" ? (
                <Fact label="Spending">{sorting ? <Skeleton className="my-0.5 h-4 w-44 max-w-full" /> : <Link href={spendingHref(month, categories.slug(row.category && row.bucket !== UNCATEGORIZED ? row.bucket : UNCATEGORIZED))} className="text-link hover:underline">{categories.name(row.bucket)} in {periodLabel(month)}</Link>}</Fact>
              ) : null}
            </dl>
          </CardContent>
        </Card>
        {review ? (
          <ReviewCard
            id={row.id} review={review} when={at(review.at)} row={{ kind: row.kind, category: row.category, name: row.description, ownName: row.renamed === "transaction" }}
            rule={choice && plan?.ok ? { type: choice, plan: plan.data } : undefined}
          />
        ) : null}
        {waiting ? <LiveReview /> : null}
        </div>

        <div className="flex flex-col gap-6 [&>*]:min-w-0">
        <Card>
          <CardHeading title="As parsed from the statement" info={<HintRows rows={[{ mark: <Lock />, term: "The original row,", text: "which never changes" }]} />} />
          <CardContent>
            {rawEntries.length ? (
              <dl className="grid grid-cols-[minmax(0,2fr)_minmax(0,3fr)] gap-x-4 sm:grid-cols-[8rem_minmax(0,1fr)] gap-y-1.5 text-sm">
                {rawEntries.map(([key, value]) => (
                  <div key={key} className="contents">
                    <dt className="font-mono text-xs wrap-anywhere text-muted-foreground">{key}</dt>
                    <dd className="font-mono text-xs wrap-anywhere">{String(value)}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className="text-sm text-muted-foreground">No raw row recorded.</p>
            )}
          </CardContent>
        </Card>
        {rules ? <MatchingRulesCard {...rules} linked={facts.mine} /> : null}
        </div>
      </div>

      {receipts.length > 0 && (
        <Card className="mt-6">
          <CardHeading title="Receipt items" />
          <CardContent className="space-y-5">
            {receipts.map((receipt) => (
              <section key={receipt.id} className="space-y-2">
                <div className="flex flex-wrap justify-between gap-2 text-sm">
                  <div className="flex flex-wrap gap-x-2">
                    <span className="flex items-center gap-2 font-medium"><BrandMark name={receipt.merchant} type={row} />{receipt.merchant ?? "Purchase receipt"}</span>
                    {!["confirmed", "matched_reference"].includes(receipt.status) && <Link className="text-link hover:underline" href="/inventory?view=review">Match to review</Link>}
                  </div>
                  {receipt.email && <a className="text-link hover:underline" href={receipt.email} target="_blank" rel="noreferrer">Original email</a>}
                </div>
                <ul className="divide-y divide-border border-y border-border text-sm">
                  {receipt.lines.map((line, index) => (
                    <li key={index} className="flex items-baseline justify-between gap-3 py-2">
                      <span><span className="mr-2 font-mono text-xs text-muted-foreground">{line.quantity} ×</span>{line.description}{(line.color || line.size) && <span className="ml-2 text-xs text-muted-foreground">{[line.color, line.size].filter(Boolean).join(" · ")}</span>}</span>
                      <span className="shrink-0 font-mono text-xs">{linePrice(line.line_amount, receipt.currency) ?? "—"}</span>
                    </li>
                  ))}
                </ul>
                {receipt.taxes.map((tax) => <p key={tax.label} className="flex justify-between text-sm text-muted-foreground"><span>{tax.label}</span><span>{linePrice(tax.amount, receipt.currency)}</span></p>)}
                {receipt.amount !== null && receipt.currency && <p className="flex justify-between gap-3 border-t-2 border-input pt-2 text-sm font-semibold"><span>Receipt total</span><span className="text-right font-mono tabular-nums">{formatCents(receipt.amount, receipt.currency)}</span></p>}
              </section>
            ))}
          </CardContent>
        </Card>
      )}

      {history.length ? (
      <Card className="mt-6">
        <CardHeading title="History" info={<HintRows rows={[{ mark: <History />, term: "Every decision", text: "and correction, oldest first" }]} />} />
        <CardContent>
            {/* Phones: what changed first, then who and when; the table would hide the change behind sideways scrolling. */}
            <ol className="divide-y text-sm md:hidden">
              {history.map((c) => (
                <li key={c.id} className="grid gap-0.5 py-2.5 first:pt-0 last:pb-0">
                  <span className="flex items-baseline justify-between gap-3"><span className="min-w-0 font-medium wrap-anywhere">{c.what}</span><span className="shrink-0 font-mono text-xs text-muted-foreground">{c.when}</span></span>
                  <span className="wrap-anywhere">{c.change}</span>
                  <span className="text-xs wrap-anywhere text-muted-foreground">{c.by}{c.reason ? <> · {c.reason}</> : null}</span>
                </li>
              ))}
            </ol>
            <div className="hidden md:block">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>When</TableHead>
                  <TableHead>By</TableHead>
                  <TableHead>Field</TableHead>
                  <TableHead>Change</TableHead>
                  <TableHead>Reason</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {history.map((c) => (
                  <TableRow key={c.id}>
                    <TableCell className="py-2 font-mono text-xs text-muted-foreground">{c.when}</TableCell>
                    <TableCell className="py-2 text-sm">{c.by}</TableCell>
                    <TableCell className="py-2 text-sm">{c.what}</TableCell>
                    <TableCell className="py-2 text-sm">{c.change}</TableCell>
                    <TableCell className="py-2 text-xs whitespace-normal wrap-anywhere text-muted-foreground">{c.reason}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            </div>
        </CardContent>
      </Card>
      ) : null}

      {row.links.length ? (
        <Card className="mt-6">
          <CardHeading title="Linked receipts" />
          <CardContent>
            <ul className="space-y-1 text-sm">
              {row.links.map((l) => (
                <li key={l.id} className="flex flex-wrap items-center gap-x-3">
                  <span className="font-mono text-xs">{l.recordId}</span>
                  <span className="flex items-center gap-1.5"><BrandMark name={l.merchant} type={row} className="size-5" />{l.merchant ?? "—"}</span>
                  {l.amount !== null && l.currency ? <span className="font-mono">{formatCents(l.amount, l.currency)}</span> : null}
                  <span className="text-muted-foreground">{l.status ?? "proposed"}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </>
  )
}
