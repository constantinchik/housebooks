import { AccountMark, accountLabel } from "@/components/finance/entity"
import { NextStatements, SettledStatements, StatementChecklist, StatementList, StatementKey } from "@/components/finance/statement-list"
import { AppliedFilters, FilterButton, type FilterSection } from "@/components/finance/filter-button"
import { CreditUtilization } from "@/components/finance/credit-utilization"
import { Hint } from "@/components/finance/hint"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PageHeading } from "@/components/finance/page-heading"
import { accountType, loadAccountConfig } from "@/lib/finance/account-config"
import { cardBalances, creditLimits, creditUtilization, listAccounts, listStatements, statementChecklist, nextStatements, settledStatements, statementChecks, statementFacets, statementSnoozes, statementWaivers, today as ownerToday } from "@/lib/finance/entities"
import { homeCurrency } from "@/lib/finance/home"
import { IfCanEdit } from "@/components/finance/can-edit"
import { UploadButton } from "@/components/finance/uploads/upload-button"
import { LiveUploads } from "@/components/finance/uploads/upload-steps"
import { readQuestions, readUploads } from "@/lib/finance/household"
import { stageSummary, uploadStage } from "@/lib/finance/upload-state"
import { ChevronRight, Upload as UploadIcon } from "lucide-react"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import Link from "next/link"
import { parseSelection } from "@/lib/finance/filter-selection"

export const dynamic = "force-dynamic"

type Search = Record<string, string | string[] | undefined>

export default async function StatementsPage({ searchParams }: { searchParams: Promise<Search> }) {
  const search = await searchParams
  const presentation = await loadAccountConfig()
  let data
  try {
    data = (await withLedger(async (db) => {
      // Cash on hand never has statements.
      const accounts = (await listAccounts(db)).filter((a) => a.plan !== "CASH_ON_HAND")
      const cardIds = accounts.filter((a) => (a.statements || !presentation[a.id]?.archived) && accountType(a.plan, presentation[a.id]?.type, a.name) === "credit_card").map((a) => a.id)
      return { all: (await listStatements(db)), checks: (await statementChecks(db)), facets: (await statementFacets(db)), accounts, cardIds, limits: (await creditLimits(db)), balances: (await cardBalances(db, cardIds)), waivers: (await statementWaivers(db)), snoozes: await statementSnoozes(db), uploads: (await readUploads(db, 0)), questions: (await readQuestions(db)) }
    }))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  const { all, checks, facets, accounts, cardIds, limits, balances, waivers, snoozes, uploads, questions } = data
  const stages = uploads.map((u) => uploadStage(u, questions.filter((q) => q.uploadId === u.id).length)).filter((s) => s !== "done" && s !== "dismissed")
  const day = ownerToday()
  const currentMonth = day.slice(0, 7)
  const scheduled = accounts.map((a) => ({ ...a, statementsFrom: presentation[a.id]?.statementsFrom, statementEvery: presentation[a.id]?.statementEvery }))
  const active = scheduled.filter((a) => !presentation[a.id]?.archived)

  // The heading, utilization and next statements always cover every account; filters only narrow the months.
  const allMonths = statementChecklist(active, all, currentMonth, waivers, day, snoozes)
  const missing = allMonths.reduce((sum, m) => sum + m.missing, 0)
  const imported = all.filter((s) => s.kind !== "Exports").length
  const off = [...checks.values()].filter((c) => c.state === "off").length
  const next = nextStatements(active, all, waivers, day, snoozes)
  // Limits in different currencies can't be added up, so each currency stands alone, the main one first.
  const currencyOf = new Map(accounts.map((a) => [a.id, a.currency]))
  const utilization = [...new Set([...limits].filter(([, history]) => history.length).map(([id]) => currencyOf.get(id) ?? homeCurrency()))]
    .sort((a, b) => Number(b === homeCurrency()) - Number(a === homeCurrency()) || a.localeCompare(b))
    .map((currency) => ({ currency, months: creditUtilization(new Map([...limits].filter(([id]) => (currencyOf.get(id) ?? homeCurrency()) === currency)), balances, currentMonth) }))
  const unlimited = accounts.filter((a) => cardIds.includes(a.id) && !limits.get(a.id)?.length)

  const withStatements = new Set(all.map((s) => s.accountId))
  const filterable = scheduled.filter((a) => a.statementsFrom || withStatements.has(a.id))
  const selection = parseSelection(search, { account: filterable.map((a) => a.id), year: facets.years })
  const inYears = (period: string) => !selection.year.length || selection.year.some((year) => period.startsWith(year))
  const selected = selection.account.length ? scheduled.filter((a) => selection.account.includes(a.id)) : active
  const waitingForFirst = selection.year.length ? [] : selected.filter((a) => !a.firstPeriod && !a.statementsFrom && !withStatements.has(a.id))
  const months = statementChecklist(selected, all, currentMonth, waivers, day, snoozes).filter((m) => inYears(m.period))
  const exports = all.filter((s) => s.kind === "Exports" && (!selection.account.length || selection.account.includes(s.accountId)) && inYears(s.period))
  const sections: FilterSection[] = [
    { key: "year", label: "Year", style: "pills", options: facets.years.map((y) => ({ value: y, label: y })) },
    { key: "account", label: "Accounts", style: "rows", options: filterable.map((a) => ({
      value: a.id, label: accountLabel(a.name, presentation[a.id]),
      mark: <AccountMark id={a.id} institution={a.institution} presentation={presentation[a.id]} />,
    })) },
  ]
  const filters = { base: "/statements", selection, sections }

  return (
    <>
      <PageHeading title="Statements" total={`${imported} statement${imported === 1 ? "" : "s"} imported${missing ? ` · ${missing} missing` : ""}${off ? ` · ${off} don't add up` : ""}`}><IfCanEdit><UploadButton /></IfCanEdit></PageHeading>

      {stages.length ? (
        <Link href="/statements/uploads" className="mb-6 flex min-h-11 items-center gap-3 rounded-lg border border-primary/60 px-3 py-2 text-sm hover:bg-muted/60">
          <LiveUploads uploads={uploads} />
          <UploadIcon className="size-4 shrink-0 text-link" aria-hidden />
          <span className="min-w-0 flex-1"><b className="font-medium">{stages.length} upload{stages.length === 1 ? "" : "s"} to finish</b> <span className="text-muted-foreground">· {stageSummary(stages)}</span></span>
          <ChevronRight className="size-4 shrink-0 text-muted-foreground" aria-hidden />
        </Link>
      ) : null}

      <NextStatements next={next} accounts={accounts} today={day} presentation={presentation} />

      {utilization.map(({ currency, months }, i) => (
        <CreditUtilization key={currency} currency={currency} named={utilization.length > 1} months={months} accounts={accounts} unlimited={i ? [] : unlimited} presentation={presentation} />
      ))}

      <section aria-labelledby="checklist-heading" className="mb-6">
        <StatementChecklist
          months={months} accounts={accounts} currentMonth={currentMonth} today={day} checks={checks} presentation={presentation}
          next={selection.account.length ? nextStatements(selected, all, waivers, day, snoozes) : next}
          heading={
            <h2 id="checklist-heading" className="text-base font-semibold">
              <Hint text="Statements by month">
                <StatementKey />
              </Hint>
            </h2>
          }
          actions={<FilterButton {...filters} />}
          applied={<AppliedFilters {...filters} />}
        />
        {waitingForFirst.length ? (
          <ul className="mt-3 divide-y rounded-lg border">
            {waitingForFirst.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-3 py-2 text-sm">
                <Link href={`/accounts/${encodeURIComponent(a.id)}`} className="min-w-0 wrap-anywhere hover:underline">{accountLabel(a.name, presentation[a.id])}</Link>
                <span className="text-muted-foreground">No statement yet</span>
              </li>
            ))}
          </ul>
        ) : null}
        {exports.length ? <div className="mt-5"><StatementList statements={exports} presentation={presentation} /></div> : null}
      </section>

      <SettledStatements settled={settledStatements(accounts, all, waivers)} accounts={accounts} presentation={presentation} />
    </>
  )
}
