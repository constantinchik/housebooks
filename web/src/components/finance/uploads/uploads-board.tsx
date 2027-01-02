"use client"

import { Tip } from "@/components/finance/tip"
import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { ChevronRight, CircleAlert, FileUp, LoaderCircle, X } from "lucide-react"
import { dismissUpload, importUploads, uploadStatement } from "@/app/statements/upload-actions"
import { useCanEdit } from "@/components/finance/can-edit"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { AccountMark } from "@/components/finance/entity"
import { ShowMore } from "@/components/finance/show-more"
import { Button } from "@/components/ui/button"
import type { Upload, UploadQuestion } from "@/lib/finance/household"
import { byStage, byUpload, periodText, stageSummary, uploadStage } from "@/lib/finance/upload-state"
import { shortDate } from "@/lib/finance/days"
import { cn } from "@/lib/utils"
import type { UploadAccount } from "./account-choice"
import { CorrectButton, Correction } from "./correction"
import { StatementLinks, UploadCard } from "./upload-card"
import { LiveUploads } from "./upload-steps"

const MAX = 8 * 1024 * 1024
type Sending = { key: number; name: string; state: "waiting" | "sending" | "sent" | "failed"; error?: string; id?: number }

/** Drop files at the top; every file is a card below until it is imported, then a line with its statement. */
export function UploadsBoard({ uploads, questions, accounts, admin, account }: { uploads: Upload[]; questions: UploadQuestion[]; accounts: UploadAccount[]; admin: boolean; account?: UploadAccount }) {
  const canEdit = useCanEdit()
  const items = uploads.map((upload) => {
    const mine = questions.filter((q) => q.uploadId === upload.id)
    return { id: upload.id, upload, questions: mine, stage: uploadStage(upload, mine.length) }
  }).sort(byStage)
  const open = items.filter((i) => i.stage !== "done" && i.stage !== "dismissed")
  const done = items.filter((i) => i.stage === "done").sort((a, b) => byUpload(a.upload, b.upload))
  const dismissed = items.filter((i) => i.stage === "dismissed")
  const importable = open.filter((i) => i.upload.status === "ready" && !i.upload.job).map((i) => i.upload)
  const byAi = importable.filter((u) => u.ai).length
  const name = (u: Upload) => accounts.find((a) => a.id === u.accountId)?.name ?? (u.accountId ? "Archived account" : "No account")
  return (
    <>
      <LiveUploads uploads={uploads} />
      {canEdit ? <DropArea account={account} shown={uploads} /> : <p className="rounded-lg border px-3 py-6 text-center text-sm text-muted-foreground">You can look at these finances, but not add statements to them.</p>}

      {open.length ? (
        <section aria-labelledby="open-uploads" className="mt-6">
          <div className="mb-2 flex min-h-8 flex-wrap items-center justify-between gap-2">
            <h2 id="open-uploads" className="text-base font-semibold">To finish <span className="text-sm font-normal text-muted-foreground" aria-live="polite">{stageSummary(open.map((i) => i.stage))}</span></h2>
            {importable.length > 1 ? (
              <ConfirmAction action={importUploads} fields={{ ids: importable.toSorted((a, b) => (a.start ?? "").localeCompare(b.start ?? "")).map((u) => u.id).join(",") }} title={`Import ${importable.length} statements?`} confirm="Import all" trigger={<Button type="button" size="sm" variant="outline">Import all {importable.length}</Button>}>
                {importable.reduce((sum, u) => sum + (u.new ?? 0), 0)} new transactions are added.{byAi ? ` ${byAi === importable.length ? "They were" : `${byAi} ${byAi === 1 ? "was" : "were"}`} read by AI, so compare a few transactions with the files first.` : ""} Questions can be answered after.
              </ConfirmAction>
            ) : null}
          </div>
          <ul className="grid gap-3">{open.map((i) => <UploadCard key={i.id} upload={i.upload} stage={i.stage} questions={i.questions} accounts={accounts} admin={admin} />)}</ul>
        </section>
      ) : null}

      {done.length ? (
        <section aria-labelledby="done-uploads" className="mt-6">
          <h2 id="done-uploads" className="mb-2 text-base font-semibold">Recent uploads</h2>
          <ShowMore as="ul" visible={8} noun="more" className="divide-y rounded-lg border">
            {done.map(({ upload: u }) => {
              const a = accounts.find((x) => x.id === u.accountId)
              return (
                <li key={u.id} className="grid gap-2 px-3 py-2.5 text-sm">
                  <div className="flex items-center gap-3">
                  <span className="flex w-8 shrink-0 justify-center">{a ? <AccountMark id={a.id} institution={a.institution} presentation={a.look} /> : null}</span>
                  <div className="min-w-0 flex-1"><div className="wrap-anywhere font-medium">{name(u)} <span className="font-normal text-muted-foreground">{[periodText(u.start, u.end)].filter(Boolean).map((p) => `· ${p}`)}</span></div>
                    <div className="wrap-anywhere text-xs text-muted-foreground">{[`Uploaded ${shortDate(u.uploadedOn)}`, `${u.added ?? 0} added`, u.filename].join(" · ")}</div></div>
                  <span className="flex shrink-0 items-center gap-x-3 gap-y-1.5 max-sm:max-w-28 max-sm:flex-col max-sm:items-end"><StatementLinks upload={u} /><CorrectButton upload={u} title={name(u)} /></span>
                  </div>
                  <Correction upload={u} />
                </li>
              )
            })}
          </ShowMore>
        </section>
      ) : null}

      {dismissed.length ? (
        <details className="group mt-6 rounded-lg border">
          <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-3 text-sm font-medium [&::-webkit-details-marker]:hidden"><ChevronRight className="size-4 text-muted-foreground transition-transform group-open:rotate-90" aria-hidden />Dismissed<span className="ml-auto text-xs text-muted-foreground">{dismissed.length}</span></summary>
          <ul className="divide-y border-t">{dismissed.map(({ upload: u }) => (
            <li key={u.id} className="flex items-center justify-between gap-3 px-3 py-2 text-sm"><span className="min-w-0 wrap-anywhere">{u.filename}<span className="text-muted-foreground"> · {name(u)}</span></span>
              <ConfirmAction action={dismissUpload} fields={{ id: String(u.id), restore: "1" }} title={`Restore ${u.filename}?`} confirm="Restore" trigger={<Button variant="outline" size="sm">Restore</Button>}>It goes back to the uploads to finish and is read again.</ConfirmAction></li>
          ))}</ul>
        </details>
      ) : null}
    </>
  )
}

/** Files start uploading as soon as they are dropped anywhere on the page, one after another; each shows at once. */
function DropArea({ account, shown }: { account?: UploadAccount; shown: Upload[] }) {
  const picker = useRef<HTMLInputElement>(null)
  const next = useRef(0)
  const queue = useRef<Promise<void>>(Promise.resolve())
  const [over, setOver] = useState(false)
  const [files, setSending] = useState<Sending[]>([])
  // A sent file keeps its line until its card is on the page, so it is never nowhere.
  const sending = files.filter((s) => s.id === undefined || !shown.some((u) => u.id === s.id))
  const busy = files.some((s) => s.state === "waiting" || s.state === "sending")
  const large = !shown.length
  const update = (key: number, change: Partial<Sending> | null) => setSending((list) => list.flatMap((s) => (s.key !== key ? [s] : change ? [{ ...s, ...change }] : [])))

  function add(files: File[]) {
    const fresh = files.map((file) => ({ file, key: ++next.current, error: !/\.(pdf|csv|txt)$/i.test(file.name) ? "Only PDF and CSV files can be read." : file.size > MAX ? "Files are up to 8 MB." : undefined }))
    setSending((list) => [...list, ...fresh.map(({ file, key, error }): Sending => ({ key, name: file.name, state: error ? "failed" : "waiting", error }))])
    for (const { file, key, error } of fresh) {
      if (error) continue
      queue.current = queue.current.then(async () => {
        update(key, { state: "sending" })
        const form = new FormData()
        form.set("file", file)
        if (account) form.set("account_id", account.id)
        const result: { error?: string; id?: number } = await uploadStatement(form).catch(() => ({ error: "The upload was interrupted; try again." }))
        update(key, result.error ? { state: "failed", error: result.error } : { state: "sent", id: result.id })
      })
    }
  }

  const drop = useRef(add)
  useEffect(() => { drop.current = add })
  useEffect(() => {
    // The whole page takes files: a near miss would otherwise make the browser open the PDF instead.
    const files = (e: DragEvent) => Boolean(e.dataTransfer?.types.includes("Files"))
    const move = (e: DragEvent) => { if (files(e)) { e.preventDefault(); setOver(true) } }
    const leave = (e: DragEvent) => { if (!e.relatedTarget) setOver(false) }
    const end = (e: DragEvent) => { if (files(e)) { e.preventDefault(); setOver(false); drop.current([...(e.dataTransfer?.files ?? [])]) } }
    window.addEventListener("dragover", move); window.addEventListener("dragleave", leave); window.addEventListener("drop", end)
    return () => { window.removeEventListener("dragover", move); window.removeEventListener("dragleave", leave); window.removeEventListener("drop", end) }
  }, [])
  useEffect(() => {
    if (!busy) return
    const warn = (e: BeforeUnloadEvent) => e.preventDefault()
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [busy])

  return (
    <section aria-label="Upload">
      <button type="button" onClick={() => picker.current?.click()}
        className={cn("flex w-full cursor-pointer flex-col items-center justify-center gap-1.5 rounded-lg border-2 border-dashed p-4 text-center text-sm transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring", large ? "min-h-52" : "min-h-28", over && "border-primary bg-muted")}>
        <FileUp className="size-6 text-muted-foreground" aria-hidden />
        <span className="font-medium">{over ? "Drop to upload" : <><span className="max-sm:hidden">Drop statements here, or choose files</span><span className="sm:hidden">Choose statements</span></>}</span>
        <span className="text-xs text-muted-foreground">{account ? <>They go to <b className="font-medium text-foreground">{account.name}</b></> : "Any bank, any month, all at once"} · PDF or CSV, up to 8 MB each</span>
      </button>
      {account ? <p className="mt-1.5 text-center text-xs"><Link href="/statements/uploads" replace className="text-link hover:underline">Find the account from each file instead</Link></p> : null}
      <input ref={picker} type="file" multiple accept=".pdf,.csv,.txt,application/pdf,text/csv" className="sr-only" tabIndex={-1} aria-label="Statement files" onChange={(e) => { add([...(e.target.files ?? [])]); e.target.value = "" }} />
      {sending.length ? (
        <ul className="mt-3 divide-y rounded-lg border" aria-live="polite">
          {sending.map((s) => (
            <li key={s.key} className="flex min-h-11 items-center gap-3 px-3 py-2 text-sm">
              {s.state === "failed" ? <CircleAlert className="size-4 shrink-0 text-warning" aria-hidden /> : <LoaderCircle className={cn("size-4 shrink-0", s.state !== "waiting" ? "animate-spin text-link motion-reduce:animate-none" : "text-muted-foreground/50")} aria-hidden />}
              <span className="min-w-0 flex-1 wrap-anywhere">{s.name} <span className={s.error ? "text-warning" : "text-muted-foreground"}>· {s.error ?? (s.state === "waiting" ? "Next" : "Reading…")}</span></span>
              {s.state === "failed" ? <Tip label="Clear"><Button type="button" size="icon-sm" variant="ghost" onClick={() => update(s.key, null)}><X aria-hidden /><span className="sr-only">Clear {s.name}</span></Button></Tip> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}
