"use client"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { saveNetWorthConfig } from "@/app/settings/actions"
import { dollars, Field, Status, useSaved } from "./form-bits"

export function NetWorthForm({ personId, today, emergencyTargetMinor, equityTargetBp }: {
  personId: string; today: string; emergencyTargetMinor: number | null; equityTargetBp: number
}) {
  const [state, action, pending] = useSaved(saveNetWorthConfig)
  return (
    <form action={action} className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2">
      <input type="hidden" name="person_id" value={personId} />
      <input type="hidden" name="as_of" value={today} />
      <Field id="nw-target" label="Emergency cash target" hint="The Emergency cash tile shows whether your cash covers it.">
        <Input id="nw-target" name="emergency_target" inputMode="decimal" defaultValue={dollars(emergencyTargetMinor)} placeholder="10000.00" />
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
