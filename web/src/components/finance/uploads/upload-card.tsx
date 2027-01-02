"use client"

import { Tip } from "@/components/finance/tip"
import { useEffect, useState, useTransition } from "react"
import Link from "next/link"
import { ChevronRight, CircleAlert, CircleCheck, FileText, LoaderCircle, X } from "lucide-react"
import { dismissUpload, importUpload, readUploadAgain, skipAi, tellUpload, uploadRows } from "@/app/statements/upload-actions"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { AccountMark, periodLabel } from "@/components/finance/entity"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { useCategories } from "@/components/finance/category-marks"
import { NOT_SPENDING_LABELS } from "@/lib/finance/categories"
import type { Upload, UploadPreviewRow, UploadQuestion } from "@/lib/finance/household"
import { formatCents } from "@/lib/finance/money"
import { foundLabel, periodText, type UploadStage } from "@/lib/finance/upload-state"
import { AccountChoice, ChangeAccount, type UploadAccount } from "./account-choice"
import { ColumnsDialog } from "./columns-dialog"
import { QuestionList } from "./questions"
import { TellForm } from "./tell-form"
import { CorrectButton, Correction } from "./correction"
import { currentStep, UploadSteps } from "./upload-steps"

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`
const BY = { rule: "your rule", seen: "same as before", jev: "Jev", ai: "AI", you: "you" } as const

/** Links to what an upload became; a CSV with several months lists the newest few. */
export function StatementLinks({ upload }: { upload: Upload }) {
  const shown = upload.statements.slice(0, 3), more = upload.statements.length - shown.length
  return (
    <span className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm">
      {shown.map((s) => <Link key={s.id} href={`/statements/${s.id}`} className="text-link hover:underline">{upload.statements.length === 1 ? "View statement" : periodLabel(s.period)}</Link>)}
      {more && upload.accountId ? <Link href={`/accounts/${encodeURIComponent(upload.accountId)}`} className="text-link hover:underline">and {more} more</Link> : null}
    </span>
  )
}

/** Everything about one file in one place: where it stands, what it asks, and what to do next. */
export function UploadCard({ upload, stage, questions, accounts, admin }: { upload: Upload; stage: UploadStage; questions: UploadQuestion[]; accounts: UploadAccount[]; admin: boolean }) {
  const [error, setError] = useState<string>()
  const [skip, setSkip] = useState(true)
  const [pending, start] = useTransition()
  const run = (action: () => Promise<{ error?: string }>) => start(async () => setError((await action()).error))
  const account = accounts.find((a) => a.id === upload.accountId)
  const imported = upload.status === "imported"
  const step = currentStep(upload)
  const spinning = stage === "working" && step?.state !== "waiting"
  const period = periodText(upload.start, upload.end)
  const title = account?.name ?? (upload.accountId ? "Archived account" : foundLabel(upload.found) ?? upload.filename)
  const adding = (upload.new ?? 0) + (skip ? 0 : upload.lookalikes ?? 0)
  const here = (upload.existing ?? 0) - (skip ? 0 : upload.lookalikes ?? 0)
  const failed = !upload.job && (upload.status === "unreadable" || upload.status === "problem")
  const retry = failed && (upload.status === "problem" || Boolean(upload.ai_can)) // a damaged or locked file stays that way
  const status = imported ? `${plural(upload.added ?? 0, "transaction")} added`
    : upload.job ? step?.detail || "Working on it"
    : upload.status === "ready" ? [plural(adding, "new transaction"), here ? `${here} already here` : null, upload.coins ? plural(upload.coins, "coin movement") : null, upload.closing_minor != null ? `adds up to ${formatCents(upload.closing_minor, upload.currency)}` : null].filter(Boolean).join(" · ")
    : null
  const importButton = (className: string) => upload.status === "ready" && !upload.job
    ? <Button size="sm" className={className} disabled={pending} onClick={() => run(() => importUpload(upload.id, skip))}>{pending ? "Importing…" : adding ? `Import ${adding}` : "Import"}</Button> : null

  return (
    <li id={`upload-${upload.id}`} className="grid gap-3 rounded-lg border p-3 sm:p-4">
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-6 w-8 shrink-0 items-center justify-center">
          {spinning ? <LoaderCircle className="size-5 animate-spin text-link motion-reduce:animate-none" aria-label="In progress" /> : account ? <AccountMark id={account.id} institution={account.institution} presentation={account.look} /> : <FileText className="size-5 text-muted-foreground" aria-hidden />}
        </span>
        <div className="min-w-0 flex-1">
          <h3 className="wrap-anywhere text-sm font-semibold">{title}{period ? <span className="font-normal text-muted-foreground"> · {period}</span> : null}</h3>
          <p className="wrap-anywhere text-xs text-muted-foreground"><a href={`/statements/uploads/${upload.id}/file`} target="_blank" rel="noopener noreferrer" className="hover:text-foreground hover:underline">{title === upload.filename ? "Open file" : upload.filename}</a>{upload.accountId && upload.matched && !imported ? ` · ${upload.matched}` : ""}</p>
          {status && stage !== "working" ? <p className="mt-1 flex items-center gap-1.5 wrap-anywhere text-sm">{imported ? <CircleCheck className="size-4 shrink-0 text-success" aria-hidden /> : null}{status}</p> : null}
        </div>
        {importButton("shrink-0 max-sm:hidden")}
        {imported ? <span className="flex shrink-0 flex-wrap items-center justify-end gap-x-3 gap-y-1"><StatementLinks upload={upload} /><CorrectButton upload={upload} title={title} /></span> : (
          <ConfirmAction action={dismissUpload} fields={{ id: String(upload.id) }} title={`Dismiss ${upload.filename}?`} confirm="Dismiss" trigger={<Tip label="Dismiss"><Button type="button" size="icon-sm" variant="ghost" className="shrink-0 text-muted-foreground"><X aria-hidden /><span className="sr-only">Dismiss {upload.filename}</span></Button></Tip>}>Nothing is added to your finances. You can bring it back under Dismissed.</ConfirmAction>
        )}
      </div>

      {importButton("w-full sm:hidden")}
      {stage === "working" ? <UploadSteps upload={upload} /> : null}
      {admin && upload.job && step?.state === "waiting" && /connect ChatGPT/.test(step.detail) ? <Link href="/admin/services" className="text-sm text-link hover:underline">Connect ChatGPT in Admin</Link> : null}

      {upload.status === "needs_account" ? (
        <div className="grid gap-2">
          <p className="flex items-start gap-2 text-sm font-medium"><CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />{upload.suggested && !upload.likely?.length ? "This account isn’t here yet. Add it?" : "Which account is it for?"}</p>
          <AccountChoice upload={upload} accounts={accounts} />
        </div>
      ) : null}

      {upload.status === "needs_columns" ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="flex items-start gap-2 text-sm font-medium"><CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />Say once which column is which.</p>
          <ColumnsDialog upload={upload} account={title} trigger={<Button size="sm">Match columns</Button>} />
        </div>
      ) : null}

      {failed ? (
        <div className="grid gap-2">
          <p className="flex items-start gap-2 text-sm"><CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden /><span className="min-w-0 wrap-anywhere"><span className="font-medium">{upload.reason ?? "It can’t be read"}.</span>{" "}
            <span className="text-muted-foreground">{upload.status === "unreadable" && upload.media === "pdf" && upload.ai_can && !upload.aiOn ? (admin ? "Turn on AI statement parsing under Admin → People, or use your bank’s CSV download." : "Ask the admin to turn on AI statement parsing for you, or use your bank’s CSV download.") : /damaged/.test(upload.reason ?? "") ? "Download it again from your bank and upload that copy." : null}</span></span></p>
          {upload.ask && upload.aiOn ? <TellForm key={upload.ask.question} id={upload.id} ask={upload.ask} action={tellUpload} /> : null}
          {!upload.accountId && /Choose the account/.test(upload.reason ?? "") ? <AccountChoice upload={upload} accounts={accounts} /> : null}
        </div>
      ) : null}

      {upload.status === "ready" && !upload.job ? <>
        {upload.ai ? <p className={`text-xs ${upload.closing_minor == null ? "text-warning" : "text-muted-foreground"}`}>{upload.closing_minor == null ? "Read by AI, and the file prints no balance to check it against: compare the transactions with the file first." : "Read by AI. Every row adds up to the balances in the file."}</p> : null}
        {upload.with_upload ? <p className="text-xs text-muted-foreground">Imports together with the matching Shakepay statement.</p> : null}
        {upload.lookalikes ? <label className="flex items-start gap-2 text-sm"><Checkbox className="mt-0.5" checked={skip} onCheckedChange={(v) => setSkip(v === true)} /><span>Skip {plural(upload.lookalikes, "row")} with the same date and amount as a transaction you already have</span></label> : null}
      </> : null}

      {imported ? <Correction upload={upload} /> : null}

      {questions.length ? <section aria-label="Questions"><p className="mb-2 text-sm font-medium">{plural(questions.length, "question")} for you{imported ? "" : <span className="font-normal text-muted-foreground"> · now or after importing</span>}</p><QuestionList questions={questions} /></section> : null}

      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}

      {imported || !(upload.job || upload.accountId || retry) ? null : (
        <div className="flex flex-wrap items-start gap-1 border-t pt-2">
          {upload.status === "ready" && !upload.job ? <Details upload={upload} /> : null}
          <span className="ml-auto flex flex-wrap justify-end gap-1">
            {upload.job ? <Button size="sm" variant="ghost" disabled={pending} onClick={() => run(() => skipAi(upload.id))}>{upload.status === "ready" ? "Go on without AI" : "Stop"}</Button> : null}
            {retry ? <Button size="sm" variant="outline" disabled={pending} onClick={() => run(() => readUploadAgain(upload.id))}>{pending ? "Reading…" : "Try again"}</Button> : null}
            {upload.status === "ready" && upload.sample && !upload.job ? <ColumnsDialog upload={upload} account={title} trigger={<Button type="button" size="sm" variant="ghost">Wrong amounts?</Button>} /> : null}
            {upload.accountId ? <ChangeAccount upload={upload} accounts={accounts} name={title} /> : null}
          </span>
        </div>
      )}
    </li>
  )
}

/** What was done to the file, and every transaction in it with who decided its category. Loaded when opened. */
function Details({ upload }: { upload: Upload }) {
  const categories = useCategories()
  const [open, setOpen] = useState(false)
  const [data, setData] = useState<{ rows: UploadPreviewRow[]; more: number }>()
  useEffect(() => {
    if (!open) return
    let current = true
    void uploadRows(upload.id).then((d) => { if (current) setData(d) }).catch(() => {})
    return () => { current = false }
  }, [open, upload.id, upload.updatedAt])
  const total = (upload.new ?? 0) + (upload.existing ?? 0)
  return (
    <>
      <Button type="button" size="sm" variant="ghost" className="-ml-2" aria-expanded={open} onClick={() => setOpen(!open)}><ChevronRight className={open ? "rotate-90" : ""} aria-hidden />{plural(total, "transaction")}</Button>
      {open ? (
        <div className="order-last grid w-full gap-3 pt-2">
          <UploadSteps upload={{ ...upload, steps: upload.steps.filter((s) => s.key !== "questions") }} />
          {data ? (
            <ul className="max-h-[60dvh] divide-y overflow-y-auto rounded-lg border">
              {data.rows.map((r, i) => (
                <li key={i} className={`grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-3 py-2 text-sm ${r.new ? "" : "opacity-50"}`}>
                  <Tip label={r.name !== r.description ? `Statement: ${r.description}` : null}><span className="justify-self-start wrap-anywhere">{r.name}</span></Tip><span className="text-right font-mono tabular-nums">{r.amount_minor < 0 ? "+" : ""}{formatCents(Math.abs(r.amount_minor), upload.currency)}</span>
                  <span className="text-xs text-muted-foreground">{r.date} · {r.kind === "spending" ? r.category ? categories.name(r.category) : "No category yet" : NOT_SPENDING_LABELS[r.kind] ?? r.kind}{r.by ? ` (${BY[r.by]})` : ""}</span>{r.new ? <span /> : <Badge variant="outline" className="justify-self-end">Already here</Badge>}
                </li>
              ))}
              {data.more ? <li className="px-3 py-2 text-center text-xs text-muted-foreground">and {data.more} more</li> : null}
            </ul>
          ) : <p className="flex items-center gap-2 text-sm text-muted-foreground"><LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" aria-hidden />Loading…</p>}
        </div>
      ) : null}
    </>
  )
}
