"use client"

import { useState, useTransition } from "react"
import { setUploadColumns } from "@/app/statements/upload-actions"
import { selectField } from "@/components/finance/action-dialogs"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import type { CsvColumns, Upload } from "@/lib/finance/household"

const FORMATS = ["YYYY-MM-DD", "MM/DD/YYYY", "DD/MM/YYYY", "YYYY/MM/DD", "YYYYMMDD", "MM-DD-YYYY", "DD-MM-YYYY", "DD.MM.YYYY", "DD.MM.YY", "MM/DD/YY", "D Mon YYYY", "Mon D, YYYY"]

/** Which CSV column is which; asked once per account and remembered. */
export function ColumnsDialog({ upload, account, trigger }: { upload: Upload; account: string; trigger: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{trigger}</DialogTrigger>
      {open ? <Columns upload={upload} account={account} close={() => setOpen(false)} /> : null}
    </Dialog>
  )
}

function Columns({ upload, account, close }: { upload: Upload; account: string; close: () => void }) {
  const guess: CsvColumns = upload.guess ?? { has_header: true, date: null, date_format: "YYYY-MM-DD", description: null, amount: null, out: null, in: null, balance: null, positive: "in" }
  const [value, setValue] = useState<CsvColumns>(guess)
  const [split, setSplit] = useState(guess.out !== null && guess.in !== null)
  const [error, setError] = useState<string>()
  const [pending, start] = useTransition()
  const sample = upload.sample ?? []
  const width = Math.max(0, ...sample.map((r) => r.length))
  const options = Array.from({ length: width }, (_, i) => {
    const title = value.has_header ? sample[0]?.[i]?.trim() : "", example = sample[value.has_header ? 1 : 0]?.[i]?.trim()
    return <option key={i} value={i}>{`${title || `Column ${i + 1}`}${example ? ` (${example.slice(0, 24)})` : ""}`}</option>
  })
  const pick = (key: "date" | "description" | "amount" | "out" | "in" | "balance", label: string, optional = false) => (
    <div className="flex min-w-0 flex-col gap-1.5"><Label htmlFor={`col-${key}`}>{label}</Label>
      <select id={`col-${key}`} className={selectField} required={!optional} value={value[key] ?? ""} onChange={(e) => setValue({ ...value, [key]: e.target.value === "" ? null : Number(e.target.value) })}><option value="">{optional ? "None" : "Choose…"}</option>{options}</select></div>
  )
  return (
    <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl md:max-w-xl">
      <DialogHeader><DialogTitle>Match the columns</DialogTitle><DialogDescription className="wrap-anywhere">{account} · {upload.filename}. You do this once; the next file like it is read right away.</DialogDescription></DialogHeader>
      {sample.length ? (
        <div className="overflow-x-auto rounded-lg border"><table className="w-full text-xs"><tbody>{sample.slice(0, 4).map((r, i) => <tr key={i} className={i === 0 && value.has_header ? "bg-muted font-medium" : "border-t"}>{Array.from({ length: width }, (_, c) => <td key={c} className="whitespace-nowrap px-2 py-1.5">{r[c]}</td>)}</tr>)}</tbody></table></div>
      ) : null}
      <form className="grid grid-cols-[minmax(0,1fr)] gap-4 sm:grid-cols-2" onSubmit={(e) => {
        e.preventDefault()
        const final = split ? { ...value, amount: null } : { ...value, out: null, in: null }
        start(async () => { const result = await setUploadColumns(upload.id, final); setError(result.error); if (!result.error) close() })
      }}>
        {pick("date", "Date")}
        <div className="flex flex-col gap-1.5"><Label htmlFor="col-format">Date looks like</Label><select id="col-format" className={selectField} value={value.date_format} onChange={(e) => setValue({ ...value, date_format: e.target.value })}>{FORMATS.map((f) => <option key={f}>{f}</option>)}</select></div>
        {pick("description", "Description")}
        <div className="flex flex-col gap-1.5"><Label htmlFor="col-split">Amounts are in</Label><select id="col-split" className={selectField} value={split ? "two" : "one"} onChange={(e) => setSplit(e.target.value === "two")}><option value="one">One column</option><option value="two">Two columns, out and in</option></select></div>
        {split ? <>{pick("out", "Money out (or charges)")}{pick("in", "Money in (or payments)")}</> : <>{pick("amount", "Amount")}
          <div className="flex flex-col gap-1.5"><Label htmlFor="col-sign">A purchase looks like</Label><select id="col-sign" className={selectField} value={value.positive} onChange={(e) => setValue({ ...value, positive: e.target.value === "out" ? "out" : "in" })}><option value="in">−25.00 (negative)</option><option value="out">25.00 (positive)</option></select></div></>}
        {pick("balance", "Running balance (optional)", true)}
        <label className="flex items-center gap-2 text-sm sm:self-end sm:pb-2"><Checkbox checked={value.has_header} onCheckedChange={(v) => setValue({ ...value, has_header: v === true })} />First row is titles</label>
        {error ? <p className="text-sm text-destructive sm:col-span-2" role="alert">{error}</p> : null}
        <DialogFooter className="sm:col-span-2 sm:flex-row sm:justify-end"><Button type="button" variant="outline" onClick={close}>Cancel</Button><Button type="submit" disabled={pending}>{pending ? "Reading…" : "Continue"}</Button></DialogFooter>
      </form>
    </DialogContent>
  )
}
