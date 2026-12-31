"use client"

import { useState, useTransition } from "react"
import type { LucideIcon } from "lucide-react"
import { Switch } from "@/components/ui/switch"
import type { ActionResult } from "./form-bits"

/** A household setting that is on or off, saved at once. */
export function SwitchCard({ id, icon: Icon, title, on, save, children }: {
  id: string; icon: LucideIcon; title: string; on: boolean; save: (next: boolean) => Promise<ActionResult>
  /** What it does, and what off means. */
  children: React.ReactNode
}) {
  const [shown, setShown] = useState(on)
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  return (
    <section className="rounded-lg border p-4">
      <div className="flex items-center justify-between gap-3">
        <h4 className="flex items-center gap-2 font-semibold"><Icon className="size-5 shrink-0 text-link" aria-hidden /><label htmlFor={id}>{title}</label></h4>
        <Switch id={id} checked={shown} disabled={pending} onCheckedChange={(next) => {
          setShown(next)
          setError(undefined)
          start(async () => {
            const result = await save(next)
            if (result.error) { setShown(!next); setError(result.error) }
          })
        }} />
      </div>
      <p className="mt-1 text-sm text-muted-foreground">{children}</p>
      {error ? <p className="mt-2 text-sm text-destructive" role="alert">{error}</p> : null}
    </section>
  )
}
