"use client"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { saveProfile } from "@/app/settings/actions"
import { currencyName, MONEY } from "@/lib/finance/currencies"
import type { PersonSettings } from "@/lib/finance/networth"
import { Field, Select, Status, useSaved } from "./form-bits"

export function ProfileForm({ personId, name, settings, zones, mainCurrency }: { personId: string; name: string; settings: PersonSettings; zones: string[]; /** The household's. */ mainCurrency: string }) {
  const [state, action, pending] = useSaved(saveProfile)
  const options: [string, string][] = [["", "Use default"], ...zones.map((zone): [string, string] => [zone, zone])]
  const currencies: [string, string][] = [["", `The household’s (${mainCurrency})`], ...MONEY.map((c): [string, string] => [c, currencyName(c)])]
  return (
    <form action={action} className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
      <input type="hidden" name="person_id" value={personId} />
      <Field id="pf-name" label="Name" wide><Input id="pf-name" name="display_name" maxLength={60} required defaultValue={name} /></Field>
      <Field id="pf-currency" label="Currency you see totals in" hint="Spending and Net Worth are converted to it, for you only. Accounts and transactions keep their own." wide>
        <Select id="pf-currency" name="currency" options={currencies} value={settings.currency ?? undefined} />
      </Field>
      <Field id="pf-tz" label="Time zone" hint="Decides “today” for deadlines and countdowns." wide>
        <Select id="pf-tz" name="timezone" options={options} value={settings.timezone ?? undefined} />
      </Field>
      <Field id="pf-employer" label="Employer" hint="Labels the group RRSP match."><Input id="pf-employer" name="employer_name" maxLength={60} defaultValue={settings.employerName ?? ""} placeholder="Employer" /></Field>
      <Field id="pf-plan" label="Equity plan"><Input id="pf-plan" name="equity_plan_name" maxLength={60} defaultValue={settings.equityPlanName ?? ""} placeholder="Equity plan" /></Field>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
        <Status state={state} />
      </div>
    </form>
  )
}
