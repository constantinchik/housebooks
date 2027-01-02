"use client"

import { useState, useTransition } from "react"
import Link from "next/link"
import { CircleAlert, LoaderCircle, MessageSquareWarning, Minus, Plus, Sparkles } from "lucide-react"
import { correctUpload, decideCorrection, skipAi, undoCorrection } from "@/app/statements/upload-actions"
import { useCanEdit } from "@/components/finance/can-edit"
import { useCategories } from "@/components/finance/category-marks"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { NOT_SPENDING_LABELS } from "@/lib/finance/categories"
import type { Upload } from "@/lib/finance/household"
import { formatCents } from "@/lib/finance/money"
import { TellForm } from "./tell-form"

const EXAMPLES = ["Something is missing", "Something is here twice", "An amount is wrong", "Sorted wrong"]

/** Opens "What's wrong?" for an imported statement. Not while a correction is running or waits for an answer. */
export function CorrectButton({ upload, title }: { upload: Upload; title: string }) {
  const canEdit = useCanEdit()
  const [open, setOpen] = useState(false)
  if (!canEdit || !upload.aiOn || upload.job || upload.fix?.state === "asks" || upload.fix?.state === "proposed") return null
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button type="button" size="sm" variant="outline"><MessageSquareWarning aria-hidden />Correct<span className="sr-only"> {title}</span></Button></DialogTrigger>
      {open ? <CorrectForm upload={upload} title={title} close={() => setOpen(false)} /> : null}
    </Dialog>
  )
}

function CorrectForm({ upload, title, close }: { upload: Upload; title: string; close: () => void }) {
  const [text, setText] = useState("")
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  const field = `up-correct-${upload.id}`
  return (
    <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
      <DialogHeader><DialogTitle>What’s wrong with this import?</DialogTitle><DialogDescription className="wrap-anywhere">{title} · {upload.filename}</DialogDescription></DialogHeader>
      <form className="grid gap-3" onSubmit={(e) => {
        e.preventDefault()
        start(async () => { const result = await correctUpload(upload.id, text); setError(result.error); if (!result.error) close() })
      }}>
        <div className="flex flex-wrap gap-2">{EXAMPLES.map((x) => <Button key={x} type="button" size="sm" variant="outline" disabled={pending} onClick={() => { setText((t) => (t.trim() ? t : `${x}: `)); document.getElementById(field)?.focus() }}>{x}</Button>)}</div>
        <div className="grid gap-1.5">
          <Label htmlFor={field}>In your own words</Label>
          <Textarea id={field} rows={4} maxLength={1000} value={text} disabled={pending} onChange={(e) => setText(e.target.value)} placeholder="The $12 coffee on Dec 3 is missing" />
        </div>
        <p className="text-xs text-muted-foreground">The AI gets this with the statement and corrects it. Categories and names change right away, and you can undo them. It asks before adding or removing transactions.</p>
        {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
        <DialogFooter className="flex-row justify-end"><Button type="button" variant="outline" onClick={close}>Cancel</Button><Button type="submit" disabled={pending || !text.trim()}>{pending ? "Sending…" : "Send"}</Button></DialogFooter>
      </form>
    </DialogContent>
  )
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`

/** What the person said about an import, and what the AI did, asks or suggests. */
export function Correction({ upload }: { upload: Upload }) {
  const fix = upload.fix
  const signed = (minor: number) => `${minor < 0 ? "+" : ""}${formatCents(Math.abs(minor), upload.currency)}`
  const canEdit = useCanEdit()
  const categories = useCategories()
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  if (!fix) return null
  const said = <p className="wrap-anywhere text-xs text-muted-foreground">You said: {fix.said[0]}</p>
  if (upload.job) return (
    <div className="grid gap-1 rounded-lg border p-3" aria-live="polite">
      <p className="flex items-center gap-2 text-sm"><LoaderCircle className="size-4 shrink-0 animate-spin text-link motion-reduce:animate-none" aria-hidden /><span className="min-w-0 flex-1">Correcting it. This can take a few minutes.</span>
        {canEdit ? <Button size="sm" variant="ghost" disabled={pending} onClick={() => start(async () => setError((await skipAi(upload.id)).error))}>Stop</Button> : null}</p>
      {said}{error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
    </div>
  )
  if (fix.state === "asks" && fix.question) return <div className="grid gap-2">{said}{canEdit ? <TellForm key={fix.question} id={upload.id} ask={{ question: fix.question, options: fix.options ?? [] }} action={correctUpload} submit="Answer" /> : <p className="text-sm">{fix.question}</p>}</div>
  const rows = [...(fix.remove ?? []).map((r) => ({ sign: "remove" as const, date: r.date, text: r.description, minor: r.amount_minor, why: r.why })),
    ...(fix.add ?? []).map((r) => ({ sign: "add" as const, date: r.date, text: r.description, minor: r.debit - r.credit, why: undefined }))].sort((a, b) => a.date.localeCompare(b.date))
  const sorted = (fix.changes ?? []).filter((c) => !c.removed && !c.added)
  const decide = (apply: boolean) => start(async () => setError((await decideCorrection(upload.id, apply)).error))
  return (
    <div className="grid gap-2 rounded-lg border p-3">
      {said}
      {fix.reply ? <p className="flex items-start gap-2 wrap-anywhere text-sm">{fix.state === "failed" ? <CircleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden /> : <Sparkles className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />}{fix.reply}</p> : null}
      {sorted.length ? <ul className="grid gap-1 text-sm">{sorted.map((c, i) => (
        <li key={i} className="wrap-anywhere"><Link href={`/transactions/${c.ids[0]}`} className="text-link hover:underline">{c.shown}</Link>{(c.count ?? 1) > 1 ? ` (${c.count} times)` : ""}<span className="text-muted-foreground"> → {[c.kind ? c.kind === "spending" ? c.category ? categories.name(c.category) : "No category" : NOT_SPENDING_LABELS[c.kind] ?? c.kind : null, c.name ? `“${c.name}”` : null, c.rule ? "from now on too" : null].filter(Boolean).join(", ")}</span></li>
      ))}</ul> : null}
      {rows.length && fix.state !== "undone" ? (
        <ul className="divide-y rounded-lg border text-sm" aria-label={fix.applied ? "Rows changed" : "Rows to change"}>{rows.map((r, i) => (
          <li key={i} className="grid grid-cols-[1rem_minmax(0,1fr)_auto] items-start gap-x-2 px-3 py-2">
            {r.sign === "add" ? <Plus className="mt-0.5 size-4 text-success" aria-label="Add" /> : <Minus className="mt-0.5 size-4 text-destructive" aria-label="Remove" />}
            <span className="min-w-0 wrap-anywhere">{r.text}<span className="block text-xs text-muted-foreground">{[r.date, r.why].filter(Boolean).join(" · ")}</span></span>
            <span className="text-right font-mono tabular-nums">{signed(r.minor)}</span>
          </li>
        ))}</ul>
      ) : null}
      {error ? <p className="text-sm text-destructive" role="alert">{error}</p> : null}
      {!canEdit ? null : fix.state === "proposed" ? (
        <div className="flex flex-wrap justify-end gap-2">
          <Button size="sm" variant="ghost" disabled={pending} onClick={() => decide(false)}>Discard</Button>
          <Button size="sm" disabled={pending} onClick={() => decide(true)}>{pending ? "Saving…" : [fix.add?.length ? `Add ${fix.add.length}` : null, fix.remove?.length ? `${fix.add?.length ? "remove" : "Remove"} ${fix.remove.length}` : null].filter(Boolean).join(", ")}</Button>
        </div>
      ) : fix.state === "done" && fix.changes?.length ? (
        <div className="flex justify-end"><ConfirmAction action={undoCorrection} fields={{ id: String(upload.id) }} title="Undo this correction?" confirm="Undo" trigger={<Button type="button" size="sm" variant="ghost">Undo</Button>}>{plural(fix.changes.reduce((n, c) => n + c.ids.length, 0), "transaction")} go back to what they were before.</ConfirmAction></div>
      ) : null}
    </div>
  )
}
