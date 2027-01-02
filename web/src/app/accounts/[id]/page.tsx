import Link from "next/link"
import { cn } from "@/lib/utils"
import { HintRows } from "@/components/finance/hint-rows"
import { Tip } from "@/components/finance/tip"
import { ExternalLink, Settings, ArrowDownWideNarrow, CalendarDays, Wallet } from "lucide-react"
import { Button } from "@/components/ui/button"
import { notFound } from "next/navigation"
import { Card, CardContent } from "@/components/ui/card"
import { CardHeading } from "@/components/finance/card-heading"
import { AccountMark, accountLabel, periodLabel } from "@/components/finance/entity"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { iconOnPhones, PageHeading } from "@/components/finance/page-heading"
import { AccountStatements, StatementList, StatementKey } from "@/components/finance/statement-list"
import { TransactionList } from "@/components/finance/transactions/transaction-list"
import { groupOptions } from "@/lib/finance/groups"
import { KpiRow, StatTile } from "@/components/finance/stat-tile"
import { ACCOUNT_TYPE_LABELS, inferAccountType, loadAccountConfig } from "@/lib/finance/account-config"
import { BalanceDialog } from "@/components/finance/accounts/balance-dialog"
import { isCoin } from "@/lib/finance/currencies"
import { home, homeCurrency } from "@/lib/finance/home"
import { balanceHistory, cashAccountCurrency, type BalanceCurrency, type EnteredBalance } from "@/lib/finance/networth"
import { currentDay, getAccount, listStatements, nextStatements, queryTransactions, statementChecklist, statementChecks, statementSnoozes, statementWaivers } from "@/lib/finance/entities"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { formatCents } from "@/lib/finance/money"
import { IfCanEdit } from "@/components/finance/can-edit"
import { UploadButton } from "@/components/finance/uploads/upload-button"
import { editableAccountIds } from "@/lib/finance/household"

export const dynamic = "force-dynamic"

const INVESTED = new Set(["TFSA", "FHSA", "RRSP", "GROUP_RRSP", "NONREG"])

function formatBalance(b: EnteredBalance): string {
  return isCoin(b.currency) ? `${(b.amountMinor / 1e8).toString()} ${b.currency}` : formatCents(b.amountMinor, b.currency)
}

export default async function AccountPage({ params }: { params: Promise<{ id: string }> }) {
  const id = decodeURIComponent((await params).id)
  const presentation = await loadAccountConfig()
  let data
  try {
    data = (await withLedger(async (db) => {
      const account = (await getAccount(db, id))
      if (!account) return undefined
      return {
        account, editable: (await editableAccountIds(db)).has(id), balances: (await balanceHistory(db, id)),
        statements: (await listStatements(db, { accounts: [id] })), checks: (await statementChecks(db)), waivers: (await statementWaivers(db)), snoozes: await statementSnoozes(db), recent: (await queryTransactions(db, { account: id }, { pageSize: 15 })), groups: (await groupOptions(db)),
      }
    }))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  if (!data) notFound()
  const { account, balances, statements, checks, waivers, snoozes, recent, groups } = data
  const cash = account.plan === "CASH_ON_HAND"
  const invested = INVESTED.has(account.plan ?? ""), owed = account.plan === "CARD" || account.plan === "LOAN"
  // Statements are the better source once one prints a balance; an investment's value is always entered.
  const canEnterBalance = cash || invested || (account.plan !== null && !account.latestBalance)
  const fixedCurrency = cashAccountCurrency(account.id)
  const entered = balances.map((b) => b.currency)
  const own = [account.currency, ...home().others, homeCurrency()]
  const offered: BalanceCurrency[] = fixedCurrency ? [fixedCurrency] : invested || owed ? [account.currency]
    : [...new Set([...(account.plan === "CRYPTO" ? ["BTC", "ETH"] : []), ...(cash ? own : [account.currency]), ...entered])]
  const latest = [...new Map([...balances].reverse().map((b) => [b.currency, b])).values()]
  const currencies = [...offered].sort((a, b) => Number(latest.some((l) => l.currency === b)) - Number(latest.some((l) => l.currency === a)))
  const canUpload = !cash && data.editable
  const look = presentation[account.id]
  const name = accountLabel(account.name, look)
  const day = currentDay()
  const month = day.slice(0, 7)
  const tracked = cash ? [] : [{ id: account.id, firstPeriod: account.firstPeriod, statementsFrom: look?.statementsFrom, statementEvery: look?.statementEvery }]
  const checklist = statementChecklist(
    tracked, statements, month, waivers, day, snoozes,
  )
  const next = nextStatements(tracked, statements, waivers, day, snoozes)
  const missing = checklist.filter((m) => m.missing).map((m) => m.period)
  const exports = statements.filter((s) => s.kind === "Exports")
  // Wide screens put recent transactions beside the rest; without them the page stays narrow.
  const beside = !(canEnterBalance && !account.transactions)

  return (
    <>
      <PageHeading title={name} icon={<AccountMark id={account.id} institution={account.institution} presentation={look} size="lg" />}>
        <IfCanEdit><Button asChild variant="outline" size="sm" className={iconOnPhones}>
          <Link href={`/settings/accounts?edit=${encodeURIComponent(account.id)}`}><Settings aria-hidden /><span className="max-sm:sr-only">Settings</span></Link>
        </Button></IfCanEdit>
        {canEnterBalance ? <BalanceDialog accountId={account.id} name={name} currencies={currencies} current={Object.fromEntries(latest.map((b) => [b.currency, b.amountMinor]))} owed={owed} today={day} /> : null}
        {!cash && look?.onlineBanking ? (
          <Button asChild variant="outline" size="sm" className={iconOnPhones}>
            <Tip label={`Sign in to ${account.institution} (opens a new tab)`}><a href={look.onlineBanking} target="_blank" rel="noopener noreferrer">
              <ExternalLink aria-hidden />
              <span className="max-sm:sr-only">Online banking</span>
            </a></Tip>
          </Button>
        ) : null}
        {canUpload ? <UploadButton account={account.id} /> : null}
      </PageHeading>

      <div data-wide-page={beside || undefined} className={cn("grid grid-cols-[minmax(0,1fr)] items-start gap-6", beside && "wide:grid-cols-2")}>
      <div className="min-w-0">
      {canEnterBalance || balances.length ? (
        <>
          <KpiRow>
            {latest.length ? latest.map((b) => <StatTile key={b.currency} label={owed ? "Owed" : invested ? "Value" : `${b.currency} balance`} value={formatBalance(b)} detail={`as of ${b.asOf}`} />)
              : <StatTile label={owed ? "Owed" : invested ? "Value" : "Balance"} value="—" detail="not entered yet" />}
          </KpiRow>
          <Card className="mb-6">
            <CardHeading title="Balance history" info={<HintRows rows={[
              { mark: <ArrowDownWideNarrow />, term: "Newest", text: "first" },
              { mark: <Wallet />, term: "Net Worth", text: "uses the latest balance" },
              { mark: <CalendarDays />, term: "Its history", text: "uses each month’s last entry" },
            ]} />} />
            <CardContent className="px-2 sm:px-6">
              {balances.length ? (
                <ul className="divide-y">
                  {balances.map((b) => (
                    <li key={`${b.asOf}:${b.currency}`} className="flex items-center justify-between gap-3 py-2 text-sm">
                      <span className="text-muted-foreground">{b.asOf}</span>
                      <span className="font-mono tabular-nums">{formatBalance(b)}</span>
                    </li>
                  ))}
                </ul>
              ) : <p className="py-6 text-center text-sm text-muted-foreground">No balance yet. Use Update balance to add one.</p>}
            </CardContent>
          </Card>
        </>
      ) : null}

      {cash || (canEnterBalance && !account.statements && !account.transactions) ? null : (
      <>
      <KpiRow>
        <StatTile label="Last closing balance" value={account.latestBalance ? formatCents(account.latestBalance.cents, account.latestBalance.symbol) : "—"} detail={account.latestBalance ? `statement ${periodLabel(account.latestBalance.period)}` : undefined} />
        <StatTile label="Statements" value={String(account.statements)} detail={account.firstPeriod ? `${periodLabel(account.firstPeriod)} – ${periodLabel(account.lastPeriod!)}` : undefined} />
        <StatTile label="Transactions" value={String(account.transactions)} detail={account.latestTransaction ? `latest ${account.latestTransaction}` : undefined} />
        <StatTile label="Missing months" value={String(missing.length)} detail={missing.length ? missing.map(periodLabel).join(", ") : "no gaps"} />
      </KpiRow>

      <Card>
        <CardHeading title="Statements by month" info={<StatementKey />} />
        <CardContent className="grid gap-4 px-2 sm:px-6">
          {checklist.length
            ? <AccountStatements months={checklist} account={account} checks={checks} presentation={presentation} next={next[0]} today={day} />
            : <p className="py-6 text-center text-sm text-muted-foreground">No statements yet.</p>}
          {exports.length ? <StatementList statements={exports} presentation={presentation} showAccount={false} /> : null}
        </CardContent>
      </Card>
      </>
      )}
      </div>

      {!beside ? null : (
      <Card>
        <CardHeading title="Recent transactions" action={<Link href={`/transactions?account=${encodeURIComponent(account.id)}&nonspending=show`} className="text-link hover:underline">All {account.transactions} →</Link>} />
        <CardContent className="px-2 sm:px-6">
          {recent.rows.length ? <TransactionList days rows={recent.rows} presentation={presentation} groups={groups} showAccount={false} /> : <p className="py-6 text-center text-sm text-muted-foreground">No transactions yet.</p>}
        </CardContent>
      </Card>
      )}
      </div>
    </>
  )
}
