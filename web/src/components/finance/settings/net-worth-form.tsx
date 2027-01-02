"use client"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { saveNetWorthConfig } from "@/app/settings/actions"
import { homeCurrency } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import { dollars, Field, Status, useSaved } from "./form-bits"

export function NetWorthForm({ personId, today, emergencyTargetMinor, emergencyTargetCurrency, equityTargetBp }: {
  personId: string; today: string; emergencyTargetMinor: number | null; emergencyTargetCurrency: string; equityTargetBp: number
}) {
  const [state, action, pending] = useSaved(saveNetWorthConfig)
  // Entered before the main currency changed: kept and converted until a new one is saved.
  const earlier = emergencyTargetMinor !== null && emergencyTargetCurrency !== homeCurrency()
  return (
    <form action={action} className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
      <input type="hidden" name="person_id" value={personId} />
      <input type="hidden" name="as_of" value={today} />
      <Field id="nw-target" label={`Emergency cash target (${homeCurrency()})`} hint={earlier ? `Now ${formatCents(emergencyTargetMinor, emergencyTargetCurrency)} ${emergencyTargetCurrency}, converted. Enter one to replace it.` : "Net Worth shows whether your cash after debt covers it."}>
        <Input id="nw-target" name="emergency_target" inputMode="decimal" defaultValue={earlier ? "" : dollars(emergencyTargetMinor)} placeholder="10000.00" />
      </Field>
      <Field id="nw-share" label="Private holdings target (% of net worth)" hint="Flags concentration above this share.">
        <Input id="nw-share" name="equity_target" inputMode="decimal" defaultValue={String(equityTargetBp / 100)} />
      </Field>
      <div className="flex flex-wrap items-center gap-3 sm:col-span-2">
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
        <Status state={state} />
      </div>
    </form>
  )
}
