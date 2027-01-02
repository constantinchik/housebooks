"use client"

import { useState } from "react"
import { Plus, X } from "lucide-react"
import { saveMoney } from "@/app/settings/household-actions"
import { selectField } from "@/components/finance/action-dialogs"
import { CurrencySelect } from "@/components/finance/currency-select"
import { Button } from "@/components/ui/button"
import { currencyName, MONEY } from "@/lib/finance/currencies"
import { Field, Status, useSaved } from "./form-bits"

export type HouseholdValues = {
  currency: string; others: string[]; zone: string
  /** Null until someone says: then it follows the main currency. */
  canadian: boolean | null
}

/** What the household counts in and where it lives. In the setup guide saving leads on to the next step. */
export function HouseholdForm({ values, zones, submit = "Save", onSaved }: { values: HouseholdValues; zones: string[]; submit?: string; onSaved?: () => void }) {
  const [state, action, pending] = useSaved(saveMoney, onSaved)
  const [currency, setCurrency] = useState(values.currency)
  const [others, setOthers] = useState(values.others)
  const [canadian, setCanadian] = useState(values.canadian)
  const shown = others.filter((c) => c !== currency)
  return (
    <form action={action} className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-5">
      <Field id="hh-currency" label="Main currency" hint="Totals are counted in it, and new accounts start with it. Accounts you already have keep their own currency and are converted. Everyone can see totals in another one: Settings → Your account.">
        <CurrencySelect id="hh-currency" grouped={false} value={currency} onChange={(e) => setCurrency(e.target.value)} />
      </Field>
      <Field id="hh-add" label="Other currencies you use" hint="Offered first when you add an account or cash. Every other one can still be chosen there.">
        <div className="flex flex-wrap items-center gap-2">
          {shown.map((c) => (
            <span key={c} className="inline-flex h-9 items-center gap-1 rounded-md border pr-1 pl-3 text-sm">
              {currencyName(c)}<input type="hidden" name="currencies" value={c} />
              <Button type="button" variant="ghost" size="icon-xs" onClick={() => setOthers(others.filter((o) => o !== c))}><X aria-hidden /><span className="sr-only">Remove {c}</span></Button>
            </span>
          ))}
          <span className="relative inline-flex items-center">
            <Plus className="pointer-events-none absolute left-2.5 size-4 text-muted-foreground" aria-hidden />
            <select id="hh-add" className={`${selectField} w-auto pl-8`} value="" onChange={(e) => { if (e.target.value) setOthers([...others, e.target.value]) }}>
              <option value="">Add</option>
              {MONEY.filter((c) => c !== currency && !others.includes(c)).map((c) => <option key={c} value={c}>{currencyName(c)}</option>)}
            </select>
          </span>
        </div>
      </Field>
      <div>
        <label className="flex items-start gap-2 text-sm font-medium">
          <input type="checkbox" name="canadian" className="mt-0.5 size-4 accent-primary" checked={canadian ?? currency === "CAD"} onChange={(e) => setCanadian(e.target.checked)} />
          Canadian registered accounts
        </label>
        <p className="mt-1 pl-6 text-xs text-muted-foreground">TFSA, FHSA and RRSP with their contribution room. Without them an investment account is just that; ones you already have stay.</p>
      </div>
      <Field id="household-zone" label="Time zone" hint="Decides what “today” is and when mail is read, for everyone who hasn’t chosen their own in Settings.">
        <select id="household-zone" name="timezone" defaultValue={values.zone} className={selectField}>{zones.map((z) => <option key={z} value={z}>{z.replaceAll("_", " ")}</option>)}</select>
      </Field>
      <div className="flex items-center gap-3"><Button type="submit" disabled={pending}>{pending ? "Saving…" : submit}</Button><Status state={state} /></div>
    </form>
  )
}
