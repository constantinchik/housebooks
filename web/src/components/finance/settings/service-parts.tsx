"use client"

import Link from "next/link"
import { useState, useTransition } from "react"
import { CircleCheck, ExternalLink } from "lucide-react"
import { testService } from "@/app/settings/household-actions"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"

export function Out({ href, children }: { href: string; children: React.ReactNode }) {
  return <a className="inline-flex items-center gap-1 text-link hover:underline" href={href} target="_blank" rel="noopener noreferrer">{children}<ExternalLink className="size-3 shrink-0" aria-hidden /></a>
}

/** One service: what it brings, its state, and its setup, which opens in place because the steps lead to other tabs. */
export function ServiceCard({ logo, name, state, tone = "outline", what, action, setup, children }: {
  logo: React.ReactNode; name: string; state: string; tone?: "success" | "warning" | "outline"; what: React.ReactNode
  /** In the corner: disconnect, or a button of its own instead of Set up. */
  action?: React.ReactNode
  /** The steps, while it isn't set up. */
  setup?: React.ReactNode
  children?: React.ReactNode
}) {
  const [open, setOpen] = useState(false)
  return (
    <section className="rounded-lg border p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <h4 className="flex min-w-0 flex-wrap items-center gap-2 font-semibold">{logo}{name}<Badge variant={tone}>{state}</Badge></h4>
        {action}
        {setup ? <Button type="button" size="sm" variant={open ? "outline" : "default"} aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Close" : "Set up"}</Button> : null}
      </div>
      <p className="mt-1 text-sm text-muted-foreground">{what}</p>
      {setup && open ? <div className="mt-4 border-t pt-4">{setup}</div> : null}
      {children}
    </section>
  )
}

/** Numbered steps; each starts with what to do. */
export function Steps({ children }: { children: React.ReactNode }) {
  return <ol className="list-decimal space-y-3 pl-5 text-sm marker:font-medium">{children}</ol>
}

/** Asks the service itself whether the saved connection works. */
export function CheckButton({ service, slow }: { service: "chatgpt" | "google" | "jev"; slow?: string }) {
  const [pending, start] = useTransition()
  const [result, setResult] = useState<{ ok?: boolean; error?: string }>({})
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
      <Button type="button" size="sm" variant="outline" disabled={pending} onClick={() => { setResult({}); start(async () => setResult(await testService(service))) }}>{pending ? "Checking…" : "Check it works"}</Button>
      {pending && slow ? <span className="text-sm text-muted-foreground" role="status">{slow}</span>
        : result.error ? <span className="min-w-0 text-sm text-destructive" role="alert">{result.error}</span>
        : result.ok ? <span className="inline-flex items-center gap-1.5 text-sm text-success" role="status"><CircleCheck className="size-4" aria-hidden />It works</span> : null}
    </div>
  )
}

/** For whom a service runs; the switches themselves are under People. */
export function OnFor({ people }: { people: string[] }) {
  return <span>{people.length ? <>On for <b className="font-medium text-foreground">{people.join(", ")}</b>.</> : <span className="text-warning">Switched on for nobody yet.</span>} <Link href="/admin/people" className="whitespace-nowrap text-link hover:underline">Choose people</Link></span>
}
