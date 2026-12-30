"use client"

import { useActionState, useState } from "react"
import { AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"

type Result = { ok?: boolean; error?: string }

/** A button that asks before running its server action, then closes itself. */
export function ConfirmAction({ action: run, fields, trigger, title, children, confirm, cancel = "Cancel", danger = false }: {
  action: (previous: Result, form: FormData) => Promise<Result>
  fields: Record<string, string>
  trigger: React.ReactNode
  title: string
  /** What will happen. */
  children: React.ReactNode
  confirm: string
  cancel?: string
  /** Solid red confirm button; the trigger on the page is the quieter `danger` variant. */
  danger?: boolean
}) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useActionState<Result, FormData>(async (previous, form) => {
    const result = await run(previous, form)
    if (result.ok) setOpen(false)
    return result
  }, {})
  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger asChild>{trigger}</AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{children}</AlertDialogDescription>
        </AlertDialogHeader>
        {state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null}
        <form action={action}>
          {Object.entries(fields).map(([name, value]) => <input key={name} type="hidden" name={name} value={value} />)}
          <AlertDialogFooter>
            <AlertDialogCancel type="button">{cancel}</AlertDialogCancel>
            <Button type="submit" variant={danger ? "destructive" : "default"} disabled={pending}>{pending ? "Saving…" : confirm}</Button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  )
}
