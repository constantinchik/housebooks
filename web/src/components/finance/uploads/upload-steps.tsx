"use client"

import { useEffect } from "react"
import { useRouter } from "next/navigation"
import { Check, CircleDashed, Clock, LoaderCircle, Minus, X } from "lucide-react"
import type { Upload, UploadStep } from "@/lib/finance/household"
import { cn } from "@/lib/utils"

const TITLES: Record<UploadStep["key"], string> = { read: "Read the statement", account: "Find the account", check: "Check it adds up", categorize: "Sort the transactions", questions: "Your answers" }
const ORDER: UploadStep["key"][] = ["read", "account", "check", "categorize", "questions"]
const LOOK = {
  done: { icon: Check, className: "bg-success/15 text-success", label: "Done" }, running: { icon: LoaderCircle, className: "bg-primary/15 text-link", label: "In progress" },
  waiting: { icon: Clock, className: "bg-warning/15 text-warning", label: "Waiting" }, failed: { icon: X, className: "bg-destructive/15 text-destructive", label: "Failed" },
  skipped: { icon: Minus, className: "bg-muted text-muted-foreground", label: "Skipped" }, next: { icon: CircleDashed, className: "bg-muted text-muted-foreground", label: "Not started" },
} as const

/** Every step of one statement, with what happened in it. Steps that haven't started show only while something is running. */
export function UploadSteps({ upload }: { upload: Upload }) {
  const known = new Map(upload.steps.map((s) => [s.key, s]))
  if (upload.accountId && !known.has("account") && upload.matched) known.set("account", { key: "account", state: "done", detail: upload.matched, at: "" })
  const shown = ORDER.filter((key) => known.has(key) || (upload.job && key !== "questions" && key !== "account"))
  return (
    <ol className="grid gap-2" aria-live="polite">
      {shown.map((key) => {
        const step = known.get(key), look = LOOK[step?.state ?? "next"], Icon = look.icon
        return (
          <li key={key} className="flex items-start gap-2.5 text-sm">
            <span className={cn("mt-px flex size-5 shrink-0 items-center justify-center rounded-full", look.className)}><Icon className={cn("size-3.5", step?.state === "running" && "animate-spin motion-reduce:animate-none")} aria-label={look.label} /></span>
            <span className={cn("min-w-0 wrap-anywhere", !step && "text-muted-foreground")}>{TITLES[key]}{step?.detail ? <span className="text-muted-foreground"> · {step.detail}</span> : null}</span>
          </li>
        )
      })}
    </ol>
  )
}

/** The step an upload is at, for one line in a list. */
export function currentStep(upload: Upload): UploadStep | undefined {
  return upload.steps.at(-1)
}

/** Keeps the page current while statements are being worked on, and stops when nothing is. */
export function LiveUploads({ uploads }: { uploads: Upload[] }) {
  const router = useRouter()
  const working = uploads.filter((u) => u.job)
  const every = !working.length ? 0 : working.some((u) => currentStep(u)?.state !== "waiting") ? 2500 : 15_000
  useEffect(() => {
    if (!every) return
    const timer = setInterval(() => { if (document.visibilityState === "visible") router.refresh() }, every)
    return () => clearInterval(timer)
  }, [every, router])
  return null
}
