"use client"

import { useCanEdit } from "@/components/finance/can-edit"
import { useActionState, useState } from "react"
import { Archive, ArchiveRestore, FolderPlus, PencilLine, Trash2 } from "lucide-react"
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { addToGroup, archiveGroup, bulkOverride, createGroup, removeFromGroup, updateGroup, type ActionResult } from "@/app/groups/actions"
import type { Scope } from "@/app/transactions/[id]/actions"
import { useCategories } from "@/components/finance/category-marks"
import { NOT_SPENDING_LABELS } from "@/lib/finance/categories"
import { iconOnPhones } from "./page-heading"
import { GroupPhotoField } from "./group-photo-field"
import { EditTransactionForm } from "./override-form"

/** shadcn dialogs for every write action; each closes itself when its server action succeeds. */

export const selectField =
  "h-9 w-full min-w-0 rounded-md border border-input bg-transparent px-3 text-sm shadow-xs outline-none dark:bg-input/30 focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50"

const KINDS = ["spending", "card_settlement", "internal_transfer", "income", "asset_acquisition", "asset_disposal", "not_real"] as const
const kindLabel = (kind: string) => (kind === "spending" ? "Spending" : (NOT_SPENDING_LABELS[kind] ?? kind))

type DialogLaunch = { close: () => void; restoreFocus: () => void }

function useDialogVisibility(launch?: DialogLaunch) {
  const [shown, setShown] = useState(false)
  const setOpen = (value: boolean) => {
    if (launch && !value) launch.close()
    else setShown(value)
  }
  const onCloseAutoFocus = launch ? (event: Event) => {
    event.preventDefault()
    launch.restoreFocus()
  } : undefined
  return { open: Boolean(launch) || shown, setOpen, onCloseAutoFocus }
}

type Action = (previous: ActionResult, form: FormData) => Promise<ActionResult>

/** useActionState that closes its dialog (and calls onDone) when the action reports ok. */
function useDialogAction(action: Action, setOpen: (open: boolean) => void, onDone?: (result: ActionResult) => void) {
  return useActionState<ActionResult, FormData>(async (previous, form) => {
    const result = await action(previous, form)
    if (result.ok) {
      setOpen(false)
      onDone?.(result)
    }
    return result
  }, {})
}

function ErrorText({ state }: { state: ActionResult }) {
  return state.error ? <p className="text-sm text-destructive" role="alert">{state.error}</p> : null
}

function Ids({ ids }: { ids: string[] }) {
  return ids.map((id) => <input key={id} type="hidden" name="ids" value={id} />)
}

// ---------------------------------------------------------------- transaction overrides

function OverrideDialogInner({ id, kind, category, name, statementText, merchant, scope, onSaved, launch }: {
  id: string; kind: string; category: string | null; name: string; statementText: string; merchant?: { key: string; count: number }; scope?: Scope; onSaved?: () => void; launch?: DialogLaunch
}) {
  const { open, setOpen, onCloseAutoFocus } = useDialogVisibility(launch)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {!launch ? <DialogTrigger asChild>
        <Button className={iconOnPhones}><PencilLine aria-hidden /><span className="max-sm:sr-only">Edit</span></Button>
      </DialogTrigger> : null}
      <DialogContent onCloseAutoFocus={onCloseAutoFocus} className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Edit transaction</DialogTitle>
          <DialogDescription>Recategorize or rename it. Changes are kept in the history with your reason; automatic categorizing leaves them alone.</DialogDescription>
        </DialogHeader>
        <EditTransactionForm key={open ? "open" : "closed"} id={id} kind={kind} category={category} name={name} statementText={statementText} merchant={merchant} scope={scope} onDone={() => { onSaved?.(); setOpen(false) }} />
      </DialogContent>
    </Dialog>
  )
}

function BulkOverrideDialogInner({ ids, onDone, launch }: { ids: string[]; onDone?: () => void; launch?: DialogLaunch }) {
  const { open, setOpen, onCloseAutoFocus } = useDialogVisibility(launch)
  const [kind, setKind] = useState("")
  const categories = useCategories()
  const [state, action, pending] = useDialogAction(bulkOverride, setOpen, onDone)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {!launch ? <DialogTrigger asChild>
        <Button size="sm"><PencilLine aria-hidden />Change category or type</Button>
      </DialogTrigger> : null}
      <DialogContent onCloseAutoFocus={onCloseAutoFocus} className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Change {ids.length} transaction{ids.length === 1 ? "" : "s"}</DialogTitle>
          <DialogDescription>Each becomes an override with your reason. A category alone only applies to spending rows. To teach future imports, change one transaction and save a merchant rule.</DialogDescription>
        </DialogHeader>
        <form action={action} className="flex flex-col gap-4">
          <Ids ids={ids} />
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bulk-kind">Type</Label>
              <select id="bulk-kind" name="kind" value={kind} onChange={(e) => setKind(e.target.value)} className={selectField}>
                <option value="">Keep each row&apos;s type</option>
                {KINDS.map((k) => <option key={k} value={k}>{kindLabel(k)}</option>)}
              </select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="bulk-category">Category</Label>
              <select id="bulk-category" name="category" defaultValue="" disabled={Boolean(kind) && kind !== "spending"} className={selectField}>
                <option value="">{kind ? "Needs review (none)" : "Choose a category"}</option>
                {categories.list.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="bulk-reason">Reason (kept in the history)</Label>
            <Input id="bulk-reason" name="reason" placeholder="Bulk override" maxLength={300} />
          </div>
          <ErrorText state={state} />
          <DialogFooter>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : `Change ${ids.length}`}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

// ---------------------------------------------------------------- groups

const GROUP_EMOJI = [
  ["📁", "Folder"], ["✈️", "Travel"], ["🏕️", "Camping"], ["🏠", "Home"],
  ["🍽️", "Dining"], ["🎉", "Celebration"], ["🎁", "Gift"], ["🛍️", "Shopping"],
  ["🚗", "Car"], ["💼", "Work"], ["🎓", "Education"], ["🐾", "Pets"],
  ["💻", "Technology"], ["🎬", "Entertainment"], ["💪", "Fitness"], ["🧾", "Receipts"],
]

function GroupEmojiField({ initial, id }: { initial?: string | null; id: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={id}>Emoji</Label>
      <select id={id} name="emoji" defaultValue={initial ?? ""} className={`${selectField} h-11 text-base sm:text-sm`}>
        <option value="">Default icon</option>
        {initial && !GROUP_EMOJI.some(([emoji]) => emoji === initial) ? <option value={initial}>{initial}</option> : null}
        {GROUP_EMOJI.map(([emoji, name]) => <option key={emoji} value={emoji}>{emoji} {name}</option>)}
      </select>
    </div>
  )
}

export type GroupValues = { id?: string; name?: string; description?: string | null; emoji?: string | null; photo?: string | null; startDate?: string | null; endDate?: string | null }

function GroupFormDialogInner({ group, trigger, ids, onDone }: { group?: GroupValues; trigger?: React.ReactNode; ids?: string[]; onDone?: (id?: string) => void }) {
  const [open, setOpen] = useState(false)
  const editing = Boolean(group?.id)
  const [state, action, pending] = useDialogAction(editing ? updateGroup : createGroup, setOpen, (r) => onDone?.(r.id))
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {trigger ?? <Button><FolderPlus aria-hidden />New group</Button>}
      </DialogTrigger>
      <DialogContent
        className="max-sm:top-auto max-sm:bottom-0 max-sm:max-h-[calc(100dvh-env(safe-area-inset-top)-12px)] max-sm:max-w-none max-sm:translate-y-0 max-sm:rounded-b-none max-sm:p-4 max-sm:pb-[max(1rem,env(safe-area-inset-bottom))] sm:max-w-md"
      >
        <DialogHeader>
          <DialogTitle>{editing ? "Edit group" : "New group"}</DialogTitle>
          <DialogDescription>Group transactions for a trip, project, or occasion.</DialogDescription>
        </DialogHeader>
        <form action={action} className="flex flex-col gap-4" key={open ? "open" : "closed"}>
          {group?.id ? <input type="hidden" name="id" value={group.id} /> : null}
          {ids ? <Ids ids={ids} /> : null}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="group-name">Name</Label>
            <Input id="group-name" name="name" required maxLength={80} defaultValue={group?.name ?? ""} placeholder="Trip to Alberta" />
          </div>
          <GroupPhotoField group={group} />
          <GroupEmojiField initial={group?.emoji} id="group-emoji" />
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="group-description">Description <span className="text-muted-foreground">(optional)</span></Label>
            <Textarea id="group-description" name="description" maxLength={500} defaultValue={group?.description ?? ""} rows={2} className="min-h-16" />
          </div>
          <div className="grid grid-cols-[repeat(2,minmax(0,1fr))] gap-3">
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label htmlFor="group-start">Starts</Label>
              <Input id="group-start" type="date" name="start_date" defaultValue={group?.startDate ?? ""} className="h-11 max-w-full px-2" />
            </div>
            <div className="flex min-w-0 flex-col gap-1.5">
              <Label htmlFor="group-end">Ends</Label>
              <Input id="group-end" type="date" name="end_date" defaultValue={group?.endDate ?? ""} className="h-11 max-w-full px-2" />
            </div>
          </div>
          <p className="text-xs text-muted-foreground">Optional dates pre-filter the group’s transaction picker.</p>
          <ErrorText state={state} />
          <DialogFooter>
            <Button type="submit" disabled={pending}>{pending ? "Saving…" : editing ? "Save" : ids?.length ? `Create with ${ids.length}` : "Create group"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function ArchiveGroupDialogInner({ id, name, archived }: { id: string; name: string; archived: boolean }) {
  const [open, setOpen] = useState(false)
  const [state, action, pending] = useDialogAction(archiveGroup, setOpen)
  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger asChild>
        <Button variant="outline" className={iconOnPhones}>{archived ? <ArchiveRestore aria-hidden /> : <Archive aria-hidden />}<span className="max-sm:sr-only">{archived ? "Unarchive" : "Archive"}</span></Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{archived ? `Unarchive “${name}”?` : `Archive “${name}”?`}</AlertDialogTitle>
          <AlertDialogDescription>
            {archived ? "It shows in the groups list again and can take new transactions." : "It's hidden from the groups list and pickers, and takes no new transactions. Its members and history stay."}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <ErrorText state={state} />
        <form action={action}>
          <input type="hidden" name="id" value={id} />
          <input type="hidden" name="archived" value={archived ? "0" : "1"} />
          <AlertDialogFooter>
            <AlertDialogCancel type="button">Cancel</AlertDialogCancel>
            <Button type="submit" disabled={pending}>{archived ? "Unarchive" : "Archive"}</Button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function AddToGroupDialogInner({
  ids,
  groups,
  defaultGroup,
  trigger,
  onDone,
  launch,
}: {
  ids: string[]
  groups: { id: string; name: string; emoji: string | null }[]
  defaultGroup?: string
  trigger?: React.ReactNode
  onDone?: () => void
  launch?: DialogLaunch
}) {
  const { open, setOpen, onCloseAutoFocus } = useDialogVisibility(launch)
  const [choice, setChoice] = useState(defaultGroup ?? groups[0]?.id ?? "new")
  const [state, action, pending] = useDialogAction(addToGroup, setOpen, onDone)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {!launch ? <DialogTrigger asChild>
        {trigger ?? <Button size="sm" variant="outline"><FolderPlus aria-hidden />Add to group</Button>}
      </DialogTrigger> : null}
      <DialogContent onCloseAutoFocus={onCloseAutoFocus} className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Add {ids.length} transaction{ids.length === 1 ? "" : "s"} to a group</DialogTitle>
          <DialogDescription>A transaction can be in several groups.</DialogDescription>
        </DialogHeader>
        <form action={action} className="flex flex-col gap-4">
          <Ids ids={ids} />
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="add-group">Group</Label>
            <select id="add-group" name="group" value={choice} onChange={(e) => setChoice(e.target.value)} className={selectField}>
              {groups.map((g) => <option key={g.id} value={g.id}>{g.emoji ? `${g.emoji} ` : ""}{g.name}</option>)}
              <option value="new">New group…</option>
            </select>
          </div>
          {choice === "new" ? (
            <>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="add-group-name">New group name</Label>
                <Input id="add-group-name" name="name" required maxLength={80} placeholder="Trip to Alberta" />
              </div>
              <GroupEmojiField id="add-group-emoji" />
            </>
          ) : null}
          <ErrorText state={state} />
          <DialogFooter>
            <Button type="submit" disabled={pending}>{pending ? "Adding…" : "Add"}</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function RemoveFromGroupDialogInner({ group, groupName, ids, trigger, onDone, launch }: { group: string; groupName: string; ids: string[]; trigger?: React.ReactNode; onDone?: () => void; launch?: DialogLaunch }) {
  const { open, setOpen, onCloseAutoFocus } = useDialogVisibility(launch)
  const [state, action, pending] = useDialogAction(removeFromGroup, setOpen, onDone)
  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      {!launch ? <AlertDialogTrigger asChild>
        {trigger ?? <Button size="sm" variant="outline"><Trash2 aria-hidden />Remove from group</Button>}
      </AlertDialogTrigger> : null}
      <AlertDialogContent onCloseAutoFocus={onCloseAutoFocus}>
        <AlertDialogHeader>
          <AlertDialogTitle>Remove {ids.length} transaction{ids.length === 1 ? "" : "s"} from “{groupName}”?</AlertDialogTitle>
          <AlertDialogDescription>Only the group membership changes; the transactions stay in the ledger.</AlertDialogDescription>
        </AlertDialogHeader>
        <ErrorText state={state} />
        <form action={action}>
          <input type="hidden" name="group" value={group} />
          <Ids ids={ids} />
          <AlertDialogFooter>
            <AlertDialogCancel type="button">Cancel</AlertDialogCancel>
            <Button type="submit" variant="destructive" disabled={pending}>{pending ? "Removing…" : "Remove"}</Button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** Hidden while viewing someone who shared view-only access. */
export function OverrideDialog(props: Parameters<typeof OverrideDialogInner>[0]) {
  return useCanEdit() ? <OverrideDialogInner {...props} /> : null
}

/** Hidden while viewing someone who shared view-only access. */
export function BulkOverrideDialog(props: Parameters<typeof BulkOverrideDialogInner>[0]) {
  return useCanEdit() ? <BulkOverrideDialogInner {...props} /> : null
}

/** Hidden while viewing someone who shared view-only access. */
export function GroupFormDialog(props: Parameters<typeof GroupFormDialogInner>[0]) {
  return useCanEdit() ? <GroupFormDialogInner {...props} /> : null
}

/** Hidden while viewing someone who shared view-only access. */
export function ArchiveGroupDialog(props: Parameters<typeof ArchiveGroupDialogInner>[0]) {
  return useCanEdit() ? <ArchiveGroupDialogInner {...props} /> : null
}

/** Hidden while viewing someone who shared view-only access. */
export function AddToGroupDialog(props: Parameters<typeof AddToGroupDialogInner>[0]) {
  return useCanEdit() ? <AddToGroupDialogInner {...props} /> : null
}

/** Hidden while viewing someone who shared view-only access. */
export function RemoveFromGroupDialog(props: Parameters<typeof RemoveFromGroupDialogInner>[0]) {
  return useCanEdit() ? <RemoveFromGroupDialogInner {...props} /> : null
}
