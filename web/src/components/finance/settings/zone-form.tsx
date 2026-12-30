"use client"

import { saveZone } from "@/app/settings/household-actions"
import { selectField } from "@/components/finance/action-dialogs"
import { Button } from "@/components/ui/button"
import { Field, Status, useSaved } from "./form-bits"

export function ZoneForm({ zone, zones }: { zone: string; zones: string[] }) {
  const [state, action, pending] = useSaved(saveZone)
  return (
    <form action={action} className="grid gap-3">
      <Field id="household-zone" label="Time zone" hint="Decides what “today” is and when mail is read, for everyone who hasn’t chosen their own in Settings.">
        <select key={zone} id="household-zone" name="timezone" defaultValue={zone} className={selectField}>{zones.map((z) => <option key={z} value={z}>{z.replaceAll("_", " ")}</option>)}</select>
      </Field>
      <div className="flex items-center gap-3"><Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button><Status state={state} /></div>
    </form>
  )
}
