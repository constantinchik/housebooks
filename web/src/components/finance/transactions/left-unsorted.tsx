"use client"

import { useTransition } from "react"
import { Sparkles } from "lucide-react"
import { sortLeftovers } from "@/app/settings/rules/check/actions"
import { Button } from "@/components/ui/button"
import { useTransactionEdits } from "./transaction-edits"

/** Transactions a removed category left without one. The AI touches them only when asked. */
export function LeftUnsorted({ count, ai }: { count: number; ai: boolean }) {
  const { notify } = useTransactionEdits()
  const [pending, start] = useTransition()
  return (
    <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-primary/30 bg-primary-soft px-3 py-2 text-sm">
      <p className="min-w-0 flex-1 basis-64">{count.toLocaleString("en-CA")} {count === 1 ? "transaction" : "transactions"} lost {count === 1 ? "its" : "their"} category when it was removed.</p>
      {ai ? <Button size="sm" disabled={pending} onClick={() => start(async () => {
        const result = await sortLeftovers()
        notify(result.error ? { text: result.error, error: true } : { text: "The AI is sorting them. What it isn’t sure of stays here with a suggestion" })
      })}><Sparkles aria-hidden />{pending ? "Starting…" : "Sort these with AI"}</Button> : null}
    </div>
  )
}
