"use client"

import { useState, useTransition } from "react"
import { Plus } from "lucide-react"
import { setUploadAccount } from "@/app/statements/upload-actions"
import { selectField } from "@/components/finance/action-dialogs"
import { CurrencySelect } from "@/components/finance/currency-select"
import { AccountMark } from "@/components/finance/entity"
import { Button } from "@/components/ui/button"
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import type { AccountPresentation } from "@/lib/finance/account-config"
import type { NewAccount, Upload } from "@/lib/finance/household"
import { planChoices } from "@/lib/finance/home"
import { foundLabel } from "@/lib/finance/upload-state"

export type UploadAccount = { id: string; name: string; institution: string; look?: AccountPresentation }

const KINDS = [["CASH:chequing", "Chequing account"], ["CASH:savings", "Savings account"], ["CARD", "Credit card"], ["PREPAID_CARD", "Prepaid card"], ["LOAN", "Loan, mortgage or line of credit"],
  ["CRYPTO", "Crypto wallet"], ["TFSA", "TFSA"], ["FHSA", "FHSA"], ["RRSP", "RRSP"], ["NONREG", "Non-registered investments"]] as const

/** Which account a statement is for: the likely ones and a new one as buttons, the rest in a list. */
export function AccountChoice({ upload, accounts, onDone }: { upload: Upload; accounts: UploadAccount[]; onDone?: () => void }) {
  const [error, setError] = useState<string>()
  const [chosen, setChosen] = useState<string>()
  const [pending, start] = useTransition()
  const others = accounts.filter((a) => a.id !== upload.accountId)
  const likely = others.filter((a) => upload.likely?.includes(a.id)).slice(0, 4)
  const rest = others.filter((a) => !likely.includes(a))
  const send = (id: string) => start(async () => {
    setChosen(id)
    const result = await setUploadAccount(upload.id, id)
    setError(result.error)
    if (!result.error) onDone?.()
  })
  const id = `up-account-${upload.id}`
  const offer = upload.suggested && !upload.accountId ? upload.suggested : null
  return (
    <div className="grid gap-2">
      <div className="flex flex-wrap items-center gap-2">
        {likely.map((a) => (
          <Button key={a.id} type="button" size="sm" variant="outline" className="h-auto min-h-8 max-w-full whitespace-normal py-1 text-left" disabled={pending} onClick={() => send(a.id)}>
            <AccountMark id={a.id} institution={a.institution} presentation={a.look} /><span className="min-w-0 wrap-anywhere">{pending && chosen === a.id ? "Saving…" : a.name}</span>
          </Button>
        ))}
        <NewAccountDialog upload={upload} onDone={onDone} trigger={
          <Button type="button" size="sm" variant={offer && !likely.length ? "default" : "outline"} className="h-auto min-h-8 max-w-full whitespace-normal py-1 text-left" disabled={pending}><Plus aria-hidden /><span className="min-w-0 wrap-anywhere">{offer ? `Add ${offer.name}` : "New account"}</span></Button>} />
        {rest.length ? <>
          <label htmlFor={id} className="sr-only">Choose an account</label>
          <select id={id} className={`${selectField} h-8 w-auto max-w-full sm:max-w-64`} value="" disabled={pending} onChange={(e) => { if (e.target.value) send(e.target.value) }}>
            <option value="">{pending && rest.some((a) => a.id === chosen) ? "Saving…" : likely.length || offer ? "Another account…" : "Choose an account…"}</option>
            {rest.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
          </select>
        </> : null}
      </div>
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
    </div>
  )
}

/** Adds the statement's account with what the statement says already filled in, then goes on with the statement. */
function NewAccountDialog({ upload, trigger, onDone }: { upload: Upload; trigger: React.ReactNode; onDone?: () => void }) {
  const [open, setOpen] = useState(false)
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  const offer = upload.suggested
  const kind = offer?.plan === "CASH" ? `CASH:${offer.type === "savings" ? "savings" : "chequing"}` : offer?.plan
  const label = foundLabel(upload.found)
  const id = `new-${upload.id}`
  return (
    <Dialog open={open} onOpenChange={(value) => { if (!pending) { setOpen(value); setError(undefined) } }}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      <DialogContent>
        <DialogHeader><DialogTitle>Add account</DialogTitle><DialogDescription className="wrap-anywhere">{label ? `From the statement: ${label}.` : `For ${upload.filename}.`} The next statements like it go there by themselves.</DialogDescription></DialogHeader>
        <form className="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2" onSubmit={(e) => {
          e.preventDefault()
          const form = new FormData(e.currentTarget), [plan, type] = String(form.get("kind")).split(":")
          const account: NewAccount = { name: String(form.get("name")).trim(), institution: String(form.get("institution")).trim(), plan, type: type ?? null, currency: String(form.get("currency")) }
          start(async () => {
            const result = await setUploadAccount(upload.id, account)
            setError(result.error)
            if (!result.error) { setOpen(false); onDone?.() }
          })
        }}>
          <div className="flex flex-col gap-1.5 sm:col-span-2"><Label htmlFor={`${id}-name`}>Name</Label><Input id={`${id}-name`} name="name" maxLength={80} required defaultValue={offer?.name ?? ""} placeholder="e.g. Everyday account" /></div>
          <div className="flex flex-col gap-1.5"><Label htmlFor={`${id}-bank`}>Bank or provider</Label><Input id={`${id}-bank`} name="institution" maxLength={60} required defaultValue={offer?.institution ?? upload.found?.bank ?? ""} /></div>
          <div className="flex flex-col gap-1.5"><Label htmlFor={`${id}-kind`}>Kind</Label><select id={`${id}-kind`} name="kind" className={selectField} defaultValue={kind ?? ""} required><option value="">Choose…</option>{planChoices(KINDS, kind).map(([value, text]) => <option key={value} value={value}>{text}</option>)}</select></div>
          <div className="flex flex-col gap-1.5 sm:col-span-2"><Label htmlFor={`${id}-currency`}>Currency</Label><CurrencySelect id={`${id}-currency`} value={offer?.currency ?? upload.found?.currency} /></div>
          {error ? <p className="text-sm text-destructive sm:col-span-2" role="alert">{error}</p> : null}
          <DialogFooter className="sm:col-span-2 sm:flex-row sm:justify-end"><DialogClose asChild><Button type="button" variant="outline" disabled={pending}>Cancel</Button></DialogClose><Button type="submit" disabled={pending}>{pending ? "Adding…" : "Add and continue"}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** For a file that already has an account: move it to another one before it is imported. */
export function ChangeAccount({ upload, accounts, name }: { upload: Upload; accounts: UploadAccount[]; name: string }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button type="button" size="sm" variant="ghost">Change account</Button></DialogTrigger>
      <DialogContent className="sm:max-w-md md:max-w-md">
        <DialogHeader><DialogTitle>Change account</DialogTitle><DialogDescription className="wrap-anywhere">{upload.filename} is set to go to {name}{upload.matched ? ` (${upload.matched})` : ""}. Where should it go instead?</DialogDescription></DialogHeader>
        <AccountChoice upload={upload} accounts={accounts} onDone={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}
