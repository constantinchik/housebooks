"use client"

import { useActionState, type ReactNode } from "react"
import { Label } from "@/components/ui/label"
import { selectField } from "@/components/finance/action-dialogs"

export type ActionResult = { ok?: boolean; error?: string }
type ServerAction = (previous: ActionResult, form: FormData) => Promise<ActionResult>

/** A server-action form state that runs `onSaved` after a successful save. */
export function useSaved(action: ServerAction, onSaved?: () => void) {
  return useActionState<ActionResult, FormData>(async (previous, form) => {
    const result = await action(previous, form)
    if (result.ok) onSaved?.()
    return result
  }, {})
}

export function Status({ state, saved = "Saved." }: { state: ActionResult; saved?: string }) {
  if (state.error) return <p className="text-sm text-destructive" role="alert">{state.error}</p>
  return state.ok ? <p className="text-sm text-muted-foreground" role="status">{saved}</p> : null
}

export function Field({ id, label, hint, children, wide = false }: { id: string; label: string; hint?: string; children: ReactNode; wide?: boolean }) {
  return (
    <div className={wide ? "flex min-w-0 flex-col gap-1.5 sm:col-span-2" : "flex min-w-0 flex-col gap-1.5"}>
      <Label htmlFor={id}>{label}</Label>
      {children}
      {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  )
}

export function Select({ id, name, options, value }: { id: string; name: string; options: readonly (readonly [string, string])[]; value?: string }) {
  return <select id={id} name={name} defaultValue={value ?? ""} className={selectField}>{options.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
}

export const dollars = (minor: number | null | undefined) => (minor === null || minor === undefined ? "" : (minor / 100).toFixed(2))
