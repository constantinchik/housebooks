import Link from "next/link"
import { HintRows } from "@/components/finance/hint-rows"
import { notFound } from "next/navigation"
import { CircleCheck, Download, ExternalLink, TriangleAlert, Bitcoin, FileText, History, Rows3, ShieldCheck } from "lucide-react"
import { Card, CardContent } from "@/components/ui/card"
import { CardHeading } from "@/components/finance/card-heading"
import { AccountMark, Crumbs, accountLabel, periodLabel } from "@/components/finance/entity"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PageHeading } from "@/components/finance/page-heading"
import { TextPreview } from "@/components/finance/text-preview"
import { KpiRow, StatTile } from "@/components/finance/stat-tile"
import { TransactionList } from "@/components/finance/transactions/transaction-list"
import { groupOptions } from "@/lib/finance/groups"
import { loadAccountConfig } from "@/lib/finance/account-config"
import { getStatement, type Balance, type StatementDetail } from "@/lib/finance/entities"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { formatCents } from "@/lib/finance/money"

export const dynamic = "force-dynamic"

function money(cents: number | undefined, symbol: string): string {
  if (cents === undefined) return "—"
  return /^[A-Z]{3}$/.test(symbol) ? formatCents(cents, symbol) : `${cents} ${symbol}`
}

/** Do the parsed rows add up to the statement's own debit/credit totals? */
function reconcile(statement: StatementDetail, balance: Balance | undefined): { ok: boolean; text: string } | undefined {
  if (!balance || balance.debit === undefined || balance.credit === undefined) return undefined
  const totals = statement.totals[balance.symbol]
  if (!totals) return undefined
  if (totals.out === balance.debit && totals.in === balance.credit) return { ok: true, text: "Parsed rows add up to the statement's debits and credits." }
  if (totals.out === balance.credit && totals.in === balance.debit) return { ok: true, text: "Parsed rows add up to the statement's credits and debits." }
  return {
    ok: false,
    text: `Parsed rows: ${formatCents(totals.out, balance.symbol)} out, ${formatCents(totals.in, balance.symbol)} in; statement: ${formatCents(balance.debit, balance.symbol)} debits, ${formatCents(balance.credit, balance.symbol)} credits. Some rows may be crypto events or belong to a paired statement.`,
  }
}

export default async function StatementPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^\d{1,9}$/.test(id)) notFound()
  const presentation = await loadAccountConfig()
  let statement: StatementDetail | undefined
  let groups: Awaited<ReturnType<typeof groupOptions>> = []
  try {
    ;[statement, groups] = await withLedger(async (db) => [await getStatement(db, Number(id)), await groupOptions(db)] as const)
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  if (!statement) notFound()
  const look = presentation[statement.accountId]
  const isPdf = statement.filename.toLowerCase().endsWith(".pdf")
  const fileUrl = `/statements/${statement.id}/file`
  const fiat = statement.balances.filter((b) => /^[A-Z]{3}$/.test(b.symbol) && b.symbol !== "BTC" && b.symbol !== "ETH")
  const main = fiat.find((b) => b.symbol === statement.balance?.symbol) ?? fiat[0]
  const check = reconcile(statement, main)
  const isExport = statement.kind === "Exports"
  const when = isExport ? "Full-history export" : periodLabel(statement.period)

  return (
    <>
      <PageHeading
        eyebrow={<Crumbs items={[{ label: "Statements", href: "/statements" }, { label: accountLabel(statement.accountName, look), href: `/accounts/${encodeURIComponent(statement.accountId)}` }]} />}
        title={`${accountLabel(statement.accountName, look)} · ${when}`}
        total={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <AccountMark id={statement.accountId} institution={statement.institution} presentation={look} />
            {statement.periodStart && statement.periodEnd ? <span className="font-mono text-xs">{statement.periodStart} → {statement.periodEnd}</span> : null}
          </span>
        }
      >
        <a href={fileUrl} target="_blank" rel="noopener" className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border border-border px-2.5 text-xs hover:bg-muted max-sm:w-9 max-sm:px-0">
          <ExternalLink className="size-3.5" aria-hidden /><span className="max-sm:sr-only">Open original</span>
        </a>
        <a href={`${fileUrl}?download=1`} className="inline-flex h-9 items-center justify-center gap-1.5 rounded-md border border-border px-2.5 text-xs hover:bg-muted max-sm:w-9 max-sm:px-0">
          <Download className="size-3.5" aria-hidden /><span className="max-sm:sr-only">Download</span>
        </a>
      </PageHeading>

      {main ? (
        <KpiRow>
          <StatTile label="Opening" value={money(main.opening, main.symbol)} />
          <StatTile label="Debits" value={money(main.debit, main.symbol)} />
          <StatTile label="Credits" value={money(main.credit, main.symbol)} />
          <StatTile label="Closing" value={money(main.closing, main.symbol)} />
        </KpiRow>
      ) : null}
      {check ? (
        <p className={`mb-4 flex items-start gap-2 text-sm ${check.ok ? "text-success" : "text-warning"}`}>
          {check.ok ? <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden /> : <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />}
          {check.text}
        </p>
      ) : null}
      {statement.pairedWith ? (
        <p className="mb-4 text-sm text-muted-foreground">
          Paired with its{" "}
          <Link href={`/statements/${statement.pairedWith.id}`} className="text-link hover:underline">{statement.pairedWith.role} statement</Link>.
        </p>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-2 [&>*]:min-w-0">
        <Card className="overflow-hidden">
          <CardHeading title="Original" info={<HintRows
            rows={[
              isPdf
                ? { mark: <ShieldCheck />, term: "Archived PDF,", text: "checked against its fingerprint" }
                : { mark: <FileText />, term: isExport ? "Archived export" : "Archived CSV", text: "shown as text" },
              isExport && { mark: <History />, term: "Whole history,", text: "including rows that statements also have" },
            ]}
            note={`${statement.filename} · sha256 ${statement.sha256.slice(0, 12)}…`}
          />} />
          <CardContent className="px-2 sm:px-6">
            {isPdf
              ? <iframe src={fileUrl} title={`Original ${statement.filename}`} className="h-[70vh] w-full rounded-md border border-border bg-white" />
              : <TextPreview url={`${fileUrl}?as=text`} title={`Original ${statement.filename}`} />}
          </CardContent>
        </Card>
        <Card>
          <CardHeading title="Parsed transactions" info={<HintRows
            rows={[
              { mark: <Rows3 />, term: isExport ? "Only rows no statement covers" : "Read", text: isExport ? "yet; a statement’s copy wins" : "from this statement" },
              !!statement.assetRows && { mark: <Bitcoin />, term: `${statement.assetRows} crypto row${statement.assetRows === 1 ? "" : "s"}`, text: "too" },
            ]}
            note={statement.parserVersion ? `Parser ${statement.parserVersion}` : undefined}
          />} />
          <CardContent className="px-2 sm:px-6">
            {statement.rows.length ? (
              <TransactionList days rows={statement.rows} presentation={presentation} groups={groups} showAccount={false} totals={{ label: "Parsed net total", detail: `${statement.rows.length} ${statement.rows.length === 1 ? "row" : "rows"}`, sums: sumByCurrency(statement.rows) }} />
            ) : (
              <p className="py-6 text-center text-sm text-muted-foreground">No transactions came from this statement.</p>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  )
}

function sumByCurrency(rows: { amount: number; currency: string }[]): Record<string, number> {
  const sums: Record<string, number> = {}
  for (const row of rows) sums[row.currency] = (sums[row.currency] ?? 0) + row.amount
  return sums
}
