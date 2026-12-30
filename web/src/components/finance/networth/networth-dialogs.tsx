"use client"

import { useActionState, useState } from "react"
import { ExternalLink, Landmark, PencilLine, Plus, Trash2, Undo2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { selectField } from "@/components/finance/action-dialogs"
import { addContribution, addRoomBaseline, saveActions, setActionState, type ActionResult } from "@/app/net-worth/actions"
import type { Action, NetWorthModel } from "@/lib/finance/networth"

/** Every Net Worth write happens in a dialog: nothing on the page itself edits data. */

type ServerAction = (previous: ActionResult, form: FormData) => Promise<ActionResult>

function useSave(action: ServerAction, close: () => void) {
  return useActionState<ActionResult, FormData>(async (previous, form) => {
    const result = await action(previous, form)
    if (result.ok) close()
    return result
  }, {})
}

function ErrorText({ state }: { state: ActionResult }) {
  return state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null
}

/** On phones the trigger shows only its icon; the label stays for screen readers and as a tooltip. */
const iconOnPhones = "max-sm:size-9 max-sm:px-0"


// ---------------------------------------------------------------- next actions

type Row = { id: string; title: string; due_date: string; due_label: string; state: "open" | "done" | "removed" }

export function ActionsDialog({ personId, actions }: { personId: string; actions: Action[] }) {
  const [open, setOpen] = useState(false)
  const initial = (): Row[] => actions.map((a) => ({ id: a.id, title: a.title, due_date: a.dueDate ?? "", due_label: a.dueLabel ?? "", state: a.state }))
  const [rows, setRows] = useState<Row[]>(initial)
  const [state, action, pending] = useSave(saveActions, () => setOpen(false))
  const update = (i: number, patch: Partial<Row>) => setRows((r) => r.map((row, j) => (j === i ? { ...row, ...patch } : row)))
  return (
    <Dialog open={open} onOpenChange={(value) => { setOpen(value); if (value) setRows(initial()) }}>
      <DialogTrigger asChild><Button variant="outline" size="sm" className={iconOnPhones}><PencilLine aria-hidden /><span className="max-sm:sr-only">Edit…</span></Button></DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Edit next actions</DialogTitle>
          <DialogDescription>Changes are saved only when you press Save. An item stays open after its date until you mark it done.</DialogDescription>
        </DialogHeader>
        <form action={action} className="flex flex-col gap-3">
          <input type="hidden" name="person_id" value={personId} />
          <div className="flex max-h-[50vh] flex-col gap-2 overflow-y-auto pr-1">
            {rows.map((row, i) => (
              <div key={`${row.id}-${i}`} className={`grid grid-cols-[120px_80px_1fr_auto_auto] items-center gap-2 ${row.state === "removed" ? "opacity-40" : ""}`}>
                <input type="hidden" name="id" value={row.id} />
                <input type="hidden" name="state" value={row.state} />
                <Input name="due_date" type="date" value={row.due_date} onChange={(e) => update(i, { due_date: e.target.value })} aria-label="Date" />
                <Input name="due_label" value={row.due_label} placeholder="label" maxLength={20} onChange={(e) => update(i, { due_label: e.target.value })} aria-label="Date label, e.g. ~Feb–Mar" />
                <Input name="title" value={row.title} maxLength={160} onChange={(e) => update(i, { title: e.target.value })} aria-label="Action" />
                <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <input type="checkbox" checked={row.state === "done"} disabled={row.state === "removed"} onChange={(e) => update(i, { state: e.target.checked ? "done" : "open" })} />done
                </label>
                <Button type="button" variant="ghost" size="icon" aria-label={row.state === "removed" ? "Keep" : "Remove"} onClick={() => update(i, { state: row.state === "removed" ? "open" : "removed" })}>
                  {row.state === "removed" ? <Undo2 aria-hidden /> : <Trash2 aria-hidden />}
                </Button>
              </div>
            ))}
          </div>
          <Button type="button" variant="outline" size="sm" className="w-fit" onClick={() => setRows((r) => [...r, { id: "new", title: "", due_date: "", due_label: "", state: "open" }])}><Plus aria-hidden />Add action</Button>
          <ErrorText state={state} />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

/** Opened by clicking a timeline item: mark it done or reopen it. */
export function ActionStateDialog({ personId, action, onClose }: { personId: string; action: Action; onClose: () => void }) {
  const [state, submit, pending] = useSave(setActionState, onClose)
  const next = action.state === "done" ? "open" : "done"
  return (
    <Dialog open onOpenChange={(value) => { if (!value) onClose() }}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{action.title}</DialogTitle>
          <DialogDescription>{action.dueDate ? `Planned for ${action.dueDate}. ` : ""}Currently {action.state === "done" ? "done" : "open"}.</DialogDescription>
        </DialogHeader>
        <form action={submit} className="flex flex-col gap-3">
          <input type="hidden" name="person_id" value={personId} />
          <input type="hidden" name="id" value={action.id} />
          <input type="hidden" name="state" value={next} />
          <ErrorText state={state} />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={pending}>{next === "done" ? "Mark done" : "Reopen"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function RoomBaselineDialog({ personId, today }: { personId: string; today: string }) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useSave(addRoomBaseline, () => setOpen(false))
  const shown = new Date(`${today}T12:00:00`).toLocaleDateString("en-CA", { year: "numeric", month: "long", day: "numeric" })
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button variant="outline" size="sm" className={iconOnPhones}><Landmark aria-hidden /><span className="max-sm:sr-only">Update from CRA</span></Button></DialogTrigger>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>Room from CRA</DialogTitle>
          <DialogDescription>As of {shown}. Copy the three numbers from “Savings and pension plans”; leave one empty to keep it.</DialogDescription>
        </DialogHeader>
        <Button asChild variant="outline" className="w-full">
          <a href="https://www.canada.ca/en/revenue-agency.html" target="_blank" rel="noopener noreferrer"><ExternalLink aria-hidden />Open CRA My Account</a>
        </Button>
        <form action={action} className="flex flex-col gap-3">
          <input type="hidden" name="person_id" value={personId} />
          <input type="hidden" name="today" value={today} />
          {(["FHSA", "RRSP", "TFSA"] as const).map((plan) => (
            <div key={plan} className="grid grid-cols-[64px_1fr] items-center gap-3">
              <Label htmlFor={`rb-${plan}`}>{plan}</Label>
              <Input id={`rb-${plan}`} name={plan.toLowerCase()} inputMode="decimal" placeholder="0.00" />
            </div>
          ))}
          <ErrorText state={state} />
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function ContributionDialog({ personId, accounts, today }: { personId: string; accounts: NetWorthModel["accounts"]; today: string }) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useSave(addContribution, () => setOpen(false))
  const registered = accounts.filter((a) => ["TFSA", "FHSA", "RRSP", "NONREG"].includes(a.plan))
  const sources = accounts.filter((a) => a.plan === "CASH")
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild><Button size="sm" className={iconOnPhones}><Plus aria-hidden /><span className="max-sm:sr-only">Add contribution</span></Button></DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Add a contribution</DialogTitle>
          <DialogDescription>Shown as pending until a statement confirms it. Choose where the money came from so that account&apos;s cash goes down too.</DialogDescription>
        </DialogHeader>
        <form action={action} className="grid grid-cols-2 gap-3">
          <input type="hidden" name="person_id" value={personId} />
          <div className="col-span-2 flex flex-col gap-1.5"><Label htmlFor="cd-account">Into</Label>
            <select id="cd-account" name="account_id" className={selectField} required>{registered.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></div>
          <div className="col-span-2 flex flex-col gap-1.5"><Label htmlFor="cd-from">From</Label>
            <select id="cd-from" name="from_account_id" className={selectField}><option value="">Not tracked</option>{sources.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}</select></div>
          <div className="col-span-2 flex flex-col gap-1.5 sm:col-span-1"><Label htmlFor="cd-date">Date</Label><Input id="cd-date" name="date" type="date" defaultValue={today} required /></div>
          <div className="col-span-2 flex flex-col gap-1.5 sm:col-span-1"><Label htmlFor="cd-amount">Amount (CAD)</Label><Input id="cd-amount" name="amount" inputMode="decimal" required /></div>
          <div className="col-span-2"><ErrorText state={state} /></div>
          <DialogFooter className="col-span-2">
            <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
            <Button type="submit" disabled={pending}>Save</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

// ---------------------------------------------------------------- per-person settings
