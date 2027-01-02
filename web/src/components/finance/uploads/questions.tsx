"use client"

import { useState, useTransition } from "react"
import { answerQuestion } from "@/app/statements/upload-actions"
import { selectField } from "@/components/finance/action-dialogs"
import { ShowMore } from "@/components/finance/show-more"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { useCategories } from "@/components/finance/category-marks"
import { NOT_SPENDING_LABELS } from "@/lib/finance/categories"
import type { UploadQuestion } from "@/lib/finance/household"
import { formatCents } from "@/lib/finance/money"

const TYPES = ["internal_transfer", "income", "card_settlement"] as const
const day = (d: string) => new Date(`${d}T12:00:00`).toLocaleDateString("en-CA", { month: "short", day: "numeric" })

/** One merchant nothing could place: the likely answers as buttons, everything else in a list. */
function QuestionCard({ q }: { q: UploadQuestion }) {
  const [remember, setRemember] = useState(!q.personal)
  const categories = useCategories()
  const choiceLabel = (value: string) => NOT_SPENDING_LABELS[value] ?? categories.name(value)
  const [error, setError] = useState<string>()
  const [chosen, setChosen] = useState<string>()
  const [pending, start] = useTransition()
  const send = (value: string | null) => start(async () => {
    setChosen(value ?? "skip")
    setError((await answerQuestion(q.id, value, remember && value !== null)).error)
  })
  const id = `q-${q.id}`
  return (
    <li className="grid gap-2.5 px-3 py-3">
      <div>
        <p className="wrap-anywhere text-sm font-medium">{q.question}</p>
        <p className="wrap-anywhere text-xs text-muted-foreground">{[q.question.includes(q.description) ? null : q.description, day(q.date), `${q.count > 1 ? `${q.count} times, ` : ""}${formatCents(q.totalMinor, q.currency)}`].filter(Boolean).join(" · ")}</p>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {q.options.map((o) => <Button key={o} type="button" size="sm" variant="outline" disabled={pending} onClick={() => send(o)}>{pending && chosen === o ? "Saving…" : choiceLabel(o)}</Button>)}
        <label htmlFor={id} className="sr-only">{q.options.length ? "Something else" : "Choose what it is"}</label>
        <select id={id} className={`${selectField} h-8 w-auto max-w-52`} value="" disabled={pending} onChange={(e) => { if (e.target.value) send(e.target.value) }}>
          <option value="">{q.options.length ? "Something else…" : "Choose…"}</option>
          <optgroup label="Spending">{categories.list.filter((c) => !q.options.includes(c.id)).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</optgroup>
          <optgroup label="Not spending">{TYPES.filter((t) => !q.options.includes(t)).map((t) => <option key={t} value={t}>{choiceLabel(t)}</option>)}</optgroup>
        </select>
        <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={() => send(null)}>Skip</Button>
      </div>
      <label className="flex items-center gap-2 text-xs text-muted-foreground"><Checkbox checked={remember} onCheckedChange={(v) => setRemember(v === true)} disabled={pending} />Remember for next time</label>
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
    </li>
  )
}

/** One upload's open questions: a few at a time, so the next one moves up as each is answered. */
export function QuestionList({ questions }: { questions: UploadQuestion[] }) {
  return <ShowMore as="ul" visible={3} noun={questions.length === 4 ? "more question" : "more questions"} className="grid divide-y rounded-lg border border-primary/60">{questions.map((q) => <QuestionCard key={q.id} q={q} />)}</ShowMore>
}
