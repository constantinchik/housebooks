"use client"

import { Tip } from "@/components/finance/tip"
import { useActionState, useState } from "react"
import Link from "next/link"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { PencilLine, Plus, Trash2 } from "lucide-react"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { createAccount, saveAccountSettings, uploadAccountImage } from "@/app/accounts/actions"
import type { SettingsAccount } from "@/lib/finance/settings"
import { home, homeCurrency, planChoices, spelled } from "@/lib/finance/home"
import { CurrencySelect } from "@/components/finance/currency-select"
import { Field, Select, Status, useSaved, type ActionResult } from "./form-bits"
import { selectField } from "@/components/finance/action-dialogs"
import { iconOnPhones } from "@/components/finance/page-heading"

// Cards are shown by their kind (credit or prepaid), so these are for other accounts.
const TYPES = [["", "Guess from the name"], ["chequing", "Chequing"], ["savings", "Savings"], ["wallet", "Wallet"], ["investment", "Investment account"], ["other", "Other"]] as const
const PLANS = [["CASH", "Bank account"], ["CASH_ON_HAND", "Cash on hand"], ["CARD", "Credit card"], ["PREPAID_CARD", "Prepaid card"], ["CRYPTO", "Crypto wallet"],
  ["TFSA", "TFSA"], ["FHSA", "FHSA"], ["RRSP", "RRSP"], ["GROUP_RRSP", "Group RRSP"], ["NONREG", "Non-registered investments"], ["LOAN", "Loan, mortgage or line of credit"]] as const
const PLAN_LABELS: Record<string, string> = Object.fromEntries(PLANS)
// Suggestions for Canada; statements from the first six are read without any setup.
const BANKS = ["Amex", "CIBC", "RBC", "Shakepay", "Walmart", "Wealthsimple", "BMO", "Desjardins", "EQ Bank", "National Bank", "Questrade", "Rogers Bank", "Scotiabank", "Simplii", "Tangerine", "TD"]
const EVERY = [["", "Monthly (default)"], ["2", "Every 2 months"], ["3", "Quarterly"], ["4", "Every 4 months"], ["6", "Twice a year"], ["12", "Yearly"]] as const
const INVESTED = new Set(["TFSA", "FHSA", "RRSP", "GROUP_RRSP", "NONREG"])
const CARDS = new Set(["CARD", "PREPAID_CARD"])
const CARD_KINDS = [["CARD", "Credit card"], ["PREPAID_CARD", "Prepaid card"]] as const

/** Which account's settings are open: the page's ?edit= value, so links from other pages open it directly. */
function useEditing(): [string | null, (id: string | null) => void] {
  const router = useRouter(), pathname = usePathname(), search = useSearchParams()
  const set = (id: string | null) => {
    const next = new URLSearchParams(search.toString())
    if (id) next.set("edit", id)
    else next.delete("edit")
    const query = next.toString()
    router.replace(query ? `${pathname}?${query}` : pathname, { scroll: false })
  }
  return [search.get("edit"), set]
}

/** Sits on the Accounts heading row. A new account opens its page next, to upload a statement or enter a balance. */
export function AddAccountDialog() {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button type="button" size="sm" className={`ml-auto ${iconOnPhones}`}><Plus aria-hidden /><span className="max-sm:sr-only">Add account</span></Button></DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add account</DialogTitle>
          <DialogDescription>Choose how the account will be tracked.</DialogDescription>
        </DialogHeader>
        <AddAccountForm onCreated={() => { setOpen(false) }} />
      </DialogContent>
    </Dialog>
  )
}

function AddAccountForm({ onCreated }: { onCreated: (id: string) => void }) {
  const router = useRouter()
  const [plan, setPlan] = useState("CASH")
  const cash = plan === "CASH_ON_HAND"
  const [state, action, pending] = useActionState<ActionResult & { id?: string }, FormData>(async (previous, form) => {
    const result = await createAccount(previous, form)
    if (result.ok && result.id) {
      // What comes next is a balance or a statement, and both start on the account's page.
      if (result.id) router.push(`/accounts/${encodeURIComponent(result.id)}`)
      onCreated(result.id)
    }
    return result
  }, {})
  return (
    <form action={action} className="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
      <Field id="aa-plan" label="Kind" wide>
        <select id="aa-plan" name="plan" className={selectField} value={plan} onChange={(event) => setPlan(event.target.value)}>
          {planChoices(PLANS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </Field>
      <Field id="aa-name" label="Name" wide><Input id="aa-name" name="name" maxLength={80} required placeholder={cash ? "e.g. Travel cash" : "e.g. Everyday account"} /></Field>
      {cash ? null : <>
        <Field id="aa-inst" label="Bank or provider"><Input id="aa-inst" name="institution" maxLength={60} required list="known-banks" /><datalist id="known-banks">{(home().canadian ? BANKS : []).map((b) => <option key={b} value={b} />)}</datalist></Field>
        {CARDS.has(plan) || plan === "LOAN" ? null : <Field id="aa-type" label="Shown as"><Select id="aa-type" name="type" options={TYPES.map(([v, l]) => [v, spelled(l)] as const)} /></Field>}
      </>}
      <Field id="aa-currency" label="Currency" hint="The one its statements are in." wide><CurrencySelect id="aa-currency" /></Field>
      <Status state={state} />
      <DialogFooter className="sm:col-span-2 sm:flex-row sm:justify-end">
        <DialogClose asChild><Button type="button" variant="outline">Cancel</Button></DialogClose>
        <Button type="submit" disabled={pending}>{pending ? "Adding…" : "Add account"}</Button>
      </DialogFooter>
    </form>
  )
}

function ImageField({ accountId, kind, label, present }: { accountId: string; kind: "logo" | "logo-dark" | "card"; label: string; present: boolean }) {
  const [state, action, pending] = useActionState<ActionResult, FormData>(uploadAccountImage, {})
  const id = `img-${accountId}-${kind}`
  return (
    <div className="grid content-start gap-1">
    <form action={action} className="flex flex-col gap-1.5">
      <input type="hidden" name="account_id" value={accountId} />
      <input type="hidden" name="kind" value={kind} />
      <label htmlFor={id} className="text-sm font-medium">{label}{present ? " (set)" : ""}</label>
      <div className="flex items-center gap-2">
        <Input id={id} name="image" type="file" accept="image/png,image/jpeg,image/webp" className="min-w-0" />
        <Button type="submit" variant="outline" size="sm" disabled={pending}>{pending ? "…" : "Upload"}</Button>
      </div>
      <Status state={state} />
    </form>
    {present ? (
      <ConfirmAction
        action={uploadAccountImage}
        fields={{ account_id: accountId, kind, remove: "1" }}
        title={`Remove the ${label.toLowerCase()}?`}
        confirm="Remove"
        trigger={<Button type="button" variant="ghost" size="sm" className="h-7 justify-self-start px-1 text-xs text-muted-foreground"><Trash2 aria-hidden />Remove</Button>}
      >
        The account falls back to its other image or its initials. You&rsquo;d need the file to put it back.
      </ConfirmAction>
    ) : null}
    </div>
  )
}

function AccountForm({ account, onDone }: { account: SettingsAccount; onDone: () => void }) {
  const [state, action, pending] = useSaved(saveAccountSettings, onDone)
  const look = account.look
  const k = account.id
  const cash = account.plan === "CASH_ON_HAND"
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <form action={action} className="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
        <input type="hidden" name="account_id" value={account.id} />
        <Field id={`as-name-${k}`} label="Name" wide><Input id={`as-name-${k}`} name="display_name" maxLength={80} defaultValue={look?.displayName ?? ""} placeholder={account.name} /></Field>
        {cash ? null : account.plan && CARDS.has(account.plan)
          ? <Field id={`as-kind-${k}`} label="Kind" hint="Only credit cards have a limit and utilization."><Select id={`as-kind-${k}`} name="plan" options={CARD_KINDS} value={account.plan} /></Field>
          : <Field id={`as-type-${k}`} label="Shown as"><Select id={`as-type-${k}`} name="type" options={TYPES.map(([v, l]) => [v, spelled(l)] as const)} value={look?.type === "credit_card" || look?.type === "prepaid_card" ? undefined : look?.type} /></Field>}
        {account.used || cash ? null : <Field id={`as-currency-${k}`} label="Currency" hint="Can be changed until the account has amounts in it."><CurrencySelect id={`as-currency-${k}`} value={account.currency} /></Field>}
        <Field id={`as-color-${k}`} label="Colour"><Input id={`as-color-${k}`} name="color" defaultValue={look?.color ?? ""} placeholder="#005daa" /></Field>
        <Field id={`as-order-${k}`} label="Order"><Input id={`as-order-${k}`} name="order" inputMode="numeric" defaultValue={look?.order ?? ""} placeholder="1" /></Field>
        {cash ? null : <>
          <Field id={`as-every-${k}`} label="Statements"><Select id={`as-every-${k}`} name="statement_every" options={EVERY} value={look?.statementEvery && look.statementEvery !== 1 ? String(look.statementEvery) : ""} /></Field>
          <Field id={`as-from-${k}`} label="First statement" hint="For an account whose first statement isn't imported yet."><Input id={`as-from-${k}`} name="statements_from" type="month" defaultValue={look?.statementsFrom ?? ""} /></Field>
        </>}
        {account.plan && INVESTED.has(account.plan) ? (
          <Field id={`as-holds-${k}`} label="What it holds" hint="The fund or ETF name shown in Net Worth."><Input id={`as-holds-${k}`} name="holding_name" maxLength={60} defaultValue={account.holdingName ?? ""} placeholder={account.plan === "GROUP_RRSP" ? "Group plan fund" : "Investments"} /></Field>
        ) : null}
        {cash ? null : <Field id={`as-link-${k}`} label="Online banking sign-in" wide><Input id={`as-link-${k}`} name="online_banking" type="url" defaultValue={look?.onlineBanking ?? ""} placeholder="https://" /></Field>}
        <label className="flex items-center gap-2 text-sm sm:col-span-2"><input type="checkbox" name="archived" defaultChecked={look?.archived ?? false} />{cash ? "Archived (hidden from active Accounts)" : "Archived (hidden from Accounts and the statement checklist)"}</label>
        <Status state={state} />
        <DialogFooter className="sm:col-span-2 sm:flex-row sm:justify-end">
          <Button type="button" variant="outline" onClick={onDone}>Cancel</Button>
          <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
        </DialogFooter>
      </form>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 border-t pt-4">
        <ImageField accountId={account.id} kind="logo" label="Logo" present={Boolean(look?.logo)} />
        <ImageField accountId={account.id} kind="logo-dark" label="Logo for dark mode" present={Boolean(look?.logoDark)} />
        <ImageField accountId={account.id} kind="card" label="Card image" present={Boolean(look?.cardArt)} />
      </div>
    </div>
  )
}

function AccountDialogContent({ account, onDone }: { account: SettingsAccount; onDone: () => void }) {
  return (
    <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle className="wrap-anywhere">{account.look?.displayName ?? account.name}</DialogTitle>
        <DialogDescription>How the account looks and when its statements are due.</DialogDescription>
      </DialogHeader>
      <AccountForm key={account.id} account={account} onDone={onDone} />
    </DialogContent>
  )
}

/** A pencil that opens one account's settings where it is, without going to Settings. */
export function EditAccountButton({ account, className }: { account: SettingsAccount; className?: string }) {
  const [open, setOpen] = useState(false)
  const name = account.look?.displayName ?? account.name
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Tip label={`Edit ${name}`}><Button type="button" variant="secondary" size="icon-sm" className={className}>
          <PencilLine aria-hidden /><span className="sr-only">Edit {name}</span>
        </Button></Tip>
      </DialogTrigger>
      <AccountDialogContent account={account} onDone={() => setOpen(false)} />
    </Dialog>
  )
}

/** Your accounts; the pencil opens one's settings in a dialog. */
export function AccountsList({ accounts }: { accounts: SettingsAccount[] }) {
  const [editing, setEditing] = useEditing()
  const name = (a: SettingsAccount) => a.look?.displayName ?? a.name
  const sorted = [...accounts].sort((a, b) => Number(Boolean(a.look?.archived)) - Number(Boolean(b.look?.archived)) ||
    (a.look?.order ?? Infinity) - (b.look?.order ?? Infinity) || name(a).localeCompare(name(b)))
  const open = accounts.find((a) => a.id === editing)
  return (
    <>
      <ul className="divide-y rounded-lg border">
        {sorted.map((a) => (
          <li key={a.id} id={`account-${a.id}`} className="px-3 py-2">
            <div className="flex items-center justify-between gap-3 text-sm">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 font-medium">
                  <Link href={`/accounts/${encodeURIComponent(a.id)}`} className="wrap-anywhere hover:underline">{name(a)}</Link>
                  {a.look?.archived ? <Badge variant="secondary">Archived</Badge> : null}
                </div>
                <div className="wrap-anywhere text-xs text-muted-foreground">
                  {a.plan === "CASH_ON_HAND" ? PLAN_LABELS[a.plan] : [a.institution, a.plan ? PLAN_LABELS[a.plan] ?? a.plan : null, a.statements ? `${a.statements} statement${a.statements === 1 ? "" : "s"}` : "no statements yet", a.currency === homeCurrency() ? null : a.currency, a.holdingName].filter(Boolean).join(" · ")}
                </div>
              </div>
              <Tip label={`Edit ${name(a)}`}><Button type="button" variant="ghost" size="sm" className="h-8 px-2" onClick={() => setEditing(a.id)}>
                <PencilLine aria-hidden /><span className="sr-only">Edit {name(a)}</span>
              </Button></Tip>
            </div>
          </li>
        ))}
        {accounts.length ? null : <li className="px-3 py-6 text-center text-sm text-muted-foreground">No accounts yet.</li>}
      </ul>
      <Dialog open={Boolean(open)} onOpenChange={(value) => { if (!value) setEditing(null) }}>
        {open ? <AccountDialogContent account={open} onDone={() => setEditing(null)} /> : null}
      </Dialog>
    </>
  )
}
