import Link from "next/link"
import { ChevronRight, TriangleAlert } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { AccountLogo, AccountMark, accountColor, accountLabel, periodLabel } from "@/components/finance/entity"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { iconOnPhones, PageHeading } from "@/components/finance/page-heading"
import { ACCOUNT_TYPE_LABELS, accountType, loadAccountConfig, type AccountPresentation, type AccountType } from "@/lib/finance/account-config"
import { cardBalances, listAccounts, type AccountSummary } from "@/lib/finance/entities"
import { spelled } from "@/lib/finance/home"
import { cashAccountCurrency, latestBalances, type EnteredBalance } from "@/lib/finance/networth"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { formatCents, formatCompact } from "@/lib/finance/money"
import { CardNumber } from "@/components/finance/accounts/card-number"
import { CreditLimitDialog } from "@/components/finance/accounts/credit-limit-dialog"
import { Settings } from "lucide-react"
import { Button } from "@/components/ui/button"
import { IfCanEdit } from "@/components/finance/can-edit"
import { EditAccountButton } from "@/components/finance/settings/accounts-list"
import { editableAccountIds } from "@/lib/finance/household"
import { householdZone } from "@/lib/finance/zone"

export const dynamic = "force-dynamic"

type AccountTile = { account: AccountSummary; look?: AccountPresentation; type: AccountType; today: string; owed?: number; editable: boolean; holdingName: string | null; /** Latest hand-entered balance, for accounts without statements. */ entered?: EnteredBalance }

export default async function AccountsPage() {
  const presentation = await loadAccountConfig()
  let accounts: AccountSummary[]
  let owedBy: Map<string, number>
  let enteredBy: Map<string, EnteredBalance>
  let editable: Set<string>
  let holdingBy: Map<string, string>
  try {
    ;[accounts, owedBy, enteredBy, editable, holdingBy] =(await withLedger(async (db) => {
      const all = (await listAccounts(db))
      const ids = all.filter((a) => accountType(a.plan, presentation[a.id]?.type, a.name) === "credit_card").map((a) => a.id)
      // Latest statement balance per card, including cards whose statements print none (running total of rows).
      const owed = new Map((await cardBalances(db, ids)).map((b) => [b.accountId, Math.max(0, b.closing)]))
      const entered = new Map<string, EnteredBalance>()
      for (const account of all.filter((a) => !a.statements)) {
        const balances = await latestBalances(db, account.id)
        const own = balances.find((b) => b.currency === cashAccountCurrency(account.id)) ?? balances[0]
        if (own) entered.set(account.id, own)
      }
      // The edit dialog saves every field it shows, so it needs the current holding name.
      const holdings = (await db.prepare("SELECT account_id, holding_name FROM account_plans WHERE holding_name IS NOT NULL").all()) as { account_id: string; holding_name: string }[]
      return [all, owed, entered, await editableAccountIds(db), new Map(holdings.map((h) => [h.account_id, h.holding_name]))] as const
    }))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }

  // The owner's day, for the default "since" date of a new credit limit.
  const today = new Intl.DateTimeFormat("en-CA", { timeZone: householdZone() }).format(new Date())
  const tiles = accounts.map((account) => {
    const look = presentation[account.id]
    return { account, look, type: accountType(account.plan, look?.type, account.name), today, owed: owedBy.get(account.id), entered: enteredBy.get(account.id), editable: editable.has(account.id), holdingName: holdingBy.get(account.id) ?? null }
  }).sort((a, b) =>
    (a.look?.order ?? Infinity) - (b.look?.order ?? Infinity) ||
    a.account.institution.localeCompare(b.account.institution) ||
    a.account.name.localeCompare(b.account.name),
  )
  const open = tiles.filter((tile) => !tile.look?.archived)
  const archived = tiles.filter((tile) => tile.look?.archived)

  return (
    <>
      <PageHeading title="Accounts" total={`${open.length} account${open.length === 1 ? "" : "s"}`}>
        <Button asChild variant="outline" size="sm" className={iconOnPhones}>
          <Link href="/settings/accounts"><Settings aria-hidden /><span className="max-sm:sr-only">Configure</span></Link>
        </Button>
      </PageHeading>
      <div className="space-y-6">
        <AccountSection title="Cards" tiles={open.filter(isCard)} />
        <AccountSection title="Bank accounts and wallets" tiles={open.filter((tile) => tile.account.plan !== "CASH_ON_HAND" && !isCard(tile) && tile.type !== "investment")} />
        <AccountSection title="Investment accounts" tiles={open.filter((tile) => tile.account.plan !== "CASH_ON_HAND" && !isCard(tile) && tile.type === "investment")} />
        <AccountSection title="Cash on hand" tiles={open.filter(({ account }) => account.plan === "CASH_ON_HAND")} />
        {archived.length ? (
          <details className="group/archived rounded-xl border">
            <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-xl px-4 text-sm font-medium focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
              <ChevronRight className="size-4 text-muted-foreground transition-transform group-open/archived:rotate-90" aria-hidden />Archived
              <span className="ml-auto rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{archived.length}</span>
            </summary>
            <div className="p-3 pt-0"><AccountSection title="Archived accounts" tiles={archived} headless /></div>
          </details>
        ) : null}
      </div>
    </>
  )
}

function isCard({ account, type, look }: Pick<AccountTile, "account" | "type" | "look">) {
  return account.plan !== "CASH_ON_HAND" && (type === "credit_card" || type === "prepaid_card" || Boolean(look?.cardArt))
}

function AccountSection({ title, tiles, headless = false }: { title: string; tiles: AccountTile[]; headless?: boolean }) {
  if (!tiles.length) return null
  return (
    <section aria-label={title}>
      {headless ? null : <h2 className="mb-3 text-base font-semibold">{title}</h2>}
      <ul className="grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-3">
        {tiles.map((tile) => <li key={tile.account.id} className="min-w-0"><AccountCard {...tile} /></li>)}
      </ul>
    </section>
  )
}

function AccountCard({ account, look, type, today, owed, entered, editable, holdingName }: AccountTile) {
  const cash = account.plan === "CASH_ON_HAND"
  const name = accountLabel(account.name, look)
  const balance = account.latestBalance
  const color = accountColor(account.institution, look)
  const href = `/accounts/${encodeURIComponent(account.id)}`
  const limit = account.creditLimits.at(-1)?.limit
  const credit = !cash && type === "credit_card"
  const card = isCard({ account, look, type })
  // A card shows its number bottom left, on a solid badge sized to cover the sample holder's name printed on card art.
  const number = card ? (
    <CardNumber endings={account.endings} className="absolute bottom-[5%] left-[5%] flex h-[13%] min-h-4.5 min-w-[33%] items-center justify-center rounded-full bg-background px-2 font-mono text-[11px] font-semibold whitespace-nowrap tabular-nums shadow-sm sm:text-xs" />
  ) : null
  // On the card picture: the limit as a chip with its add button, and the account's edit button.
  // Both buttons show on hover or keyboard focus, and always on touch screens.
  const overlay = (
    <>
      {credit ? (
        <span className="pointer-events-none absolute top-2 left-2 z-10 flex h-6 items-center rounded-full bg-background/85 px-2 text-[11px] font-medium shadow-sm backdrop-blur-sm">
          {limit ? (
            <span>
              <span className="font-mono tabular-nums">{formatCompact(limit, account.currency)}</span>
              {/* On phones the percentage needs the room, or the badge runs under the edit button. */}
              <span className={owed !== undefined ? "max-sm:sr-only" : undefined}> limit</span>
              {owed !== undefined ? <span className="text-muted-foreground"> · {Math.round((owed / limit) * 100)}%<span className="max-sm:sr-only"> used</span></span> : null}
            </span>
          ) : <span className="text-muted-foreground">No limit set</span>}
          {editable ? (
            <CreditLimitDialog
              currency={account.currency}
              accountId={account.id}
              name={name}
              history={account.creditLimits}
              today={today}
              className="pointer-events-auto relative -mr-1.5 ml-0.5 size-5 w-0 overflow-hidden rounded-full opacity-0 after:absolute after:-inset-1 group-hover:w-5 group-hover:overflow-visible group-hover:opacity-100 focus-visible:w-5 focus-visible:overflow-visible focus-visible:opacity-100 data-[state=open]:w-5 data-[state=open]:opacity-100 [@media(hover:none)]:w-5 [@media(hover:none)]:overflow-visible [@media(hover:none)]:opacity-100"
            />
          ) : null}
        </span>
      ) : null}
      {editable ? (
        <IfCanEdit>
          <EditAccountButton
            account={{ id: account.id, name: account.name, institution: account.institution, plan: account.plan ?? null, holdingName, statements: account.statements, currency: account.currency, used: Boolean(account.transactions || account.statements || entered || account.creditLimits.length), look }}
            className="absolute top-2 right-2 z-10 opacity-0 shadow-sm transition-opacity group-hover:opacity-100 focus-visible:opacity-100 data-[state=open]:opacity-100 [@media(hover:none)]:opacity-100"
          />
        </IfCanEdit>
      ) : null}
    </>
  )

  return (
    // The name is the link, stretched over the whole tile; the edit buttons sit above it.
    <article className="group relative flex h-full min-w-0 flex-col overflow-hidden rounded-xl border bg-card shadow-sm transition-colors hover:border-primary/60 has-[a:focus-visible]:outline-2 has-[a:focus-visible]:outline-offset-2 has-[a:focus-visible]:outline-ring">
      {look?.cardArt ? (
        <div className="relative aspect-[1.586] w-full shrink-0" style={{ backgroundColor: `color-mix(in srgb, ${color} 16%, var(--card))` }}>
          {/* eslint-disable-next-line @next/next/no-img-element -- private, auth-gated image route */}
          <img src={`${href}/image/card`} alt="" className="absolute inset-0 size-full object-contain" />
          {number}
          {overlay}
        </div>
      ) : (
        <div className={`relative flex min-h-18 items-center border-t-2 px-3 py-3 sm:px-4 ${card ? "aspect-[1.586] justify-center" : ""}`} style={{ borderTopColor: color, backgroundColor: `color-mix(in srgb, ${color} 10%, var(--card))` }}>
          {look?.logo ? (
            <AccountLogo id={account.id} presentation={look} className="block h-11 w-16 object-contain" />
          ) : (
            <AccountMark id={account.id} institution={account.institution} presentation={look} size="lg" />
          )}
          {number}
          {overlay}
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-2.5 px-3 py-3 sm:px-4">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h3 className="wrap-anywhere font-sans text-sm font-semibold leading-snug">
              <Link href={href} className="outline-none after:absolute after:inset-0">{name}</Link>
            </h3>
            <p className="mt-0.5 text-xs text-muted-foreground">{cash ? "Cash on hand" : spelled(ACCOUNT_TYPE_LABELS[type])} · {entered?.currency ?? cashAccountCurrency(account.id) ?? account.currency}</p>
            {!card && account.endings.length ? <p className="text-xs text-muted-foreground tabular-nums"><CardNumber endings={account.endings} className="relative" /></p> : null}
          </div>
          <ChevronRight className="size-4 shrink-0 text-muted-foreground transition-transform max-sm:hidden group-hover:translate-x-0.5" aria-hidden />
        </div>
        <div className="mt-auto flex flex-wrap items-baseline justify-between gap-x-2 gap-y-1 border-t border-border pt-2">
          <p className="text-xs text-muted-foreground">
            {balance ? `Closing · ${periodLabel(balance.period)}` : account.lastPeriod ? `Last statement · ${periodLabel(account.lastPeriod)}` : entered ? `Entered · ${entered.asOf}` : cash ? "No balance yet" : "No statements yet"}
          </p>
          {balance ? <p className="font-mono text-sm font-semibold tabular-nums">{formatCents(balance.cents, balance.symbol)}</p> : entered ? <p className="font-mono text-sm font-semibold tabular-nums">{formatCents(entered.amountMinor, entered.currency)}</p> : null}
        </div>
        {account.missing.length ? (
          <Badge variant="warning" className="whitespace-normal">
            <TriangleAlert aria-hidden />
            {account.missing.length} missing {account.missing.length === 1 ? "month" : "months"}
          </Badge>
        ) : null}
      </div>
    </article>
  )
}
