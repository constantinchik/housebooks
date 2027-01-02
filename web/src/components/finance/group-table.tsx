"use client"

import { startTransition, useActionState, useOptimistic, useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { Archive, Folders, GitMerge } from "lucide-react"
import { editSelectedGroups } from "@/app/groups/actions"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { DEFAULT_GROUP_SORT, dateRange, dayCount, groupDates } from "@/lib/finance/group-table"
import type { GroupSummary } from "@/lib/finance/groups"
import { homeCurrency } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import { cn } from "@/lib/utils"
import { selectField } from "./action-dialogs"
import { GroupPhoto } from "./entity"
import { SortHeading } from "./sort-heading"
import { SortToggle, type SortChoice } from "./transactions/sort-toggle"

/** The phone's sort control; wider tables sort by their column headings. */
const SORTS: readonly SortChoice[] = [
  { field: "date", desc: "Newest", asc: "Oldest" },
  { field: "amount", desc: "Largest", asc: "Smallest" },
  { field: "count", desc: "Most", asc: "Fewest" },
]

/** Photo, name and dates, then the figures. A phone stacks the dates under the name and the count under the total. */
const columns = "grid grid-cols-[4rem_minmax(0,1fr)_auto] gap-x-3 px-3 @min-[44rem]:grid-cols-[5.5rem_minmax(0,1fr)_13rem_7.5rem_9rem] @min-[44rem]:gap-x-4 @min-[44rem]:px-4"

function GroupRow({ group, selected, onSelect }: { group: GroupSummary; selected?: boolean; onSelect?: (checked: boolean) => void }) {
  const { start, end } = groupDates(group)
  const days = start && end && (group.startDate || group.endDate) ? dayCount(start, end) : 0
  // One currency leads: the household’s main one where there is any.
  const sums = Object.entries(group.spending).sort(([a], [b]) => Number(b === homeCurrency()) - Number(a === homeCurrency()))
  return (
    <div role="row" aria-selected={onSelect ? selected : undefined} data-group-id={group.id}
      className={cn(columns, "relative items-center py-2.5 hover:bg-muted/40", selected && "bg-primary-soft hover:bg-primary-soft")}>
      <div role="cell" className="relative row-span-2 self-start @min-[44rem]:row-span-1 @min-[44rem]:self-center">
        <GroupPhoto group={group} className="h-12 w-16 rounded-lg @min-[44rem]:h-15 @min-[44rem]:w-22" />
        {onSelect ? (
          <input type="checkbox" aria-label={`Select ${group.name} (${group.id})`} checked={selected} onChange={(event) => onSelect(event.target.checked)}
            className="absolute top-1 left-1 size-5 cursor-pointer accent-primary" />
        ) : null}
      </div>
      <div role="cell" className="min-w-0 self-end @min-[44rem]:self-center">
        {/* The whole row opens the group, or ticks it while editing. */}
        {onSelect
          ? <span className="block text-sm leading-5 font-medium wrap-anywhere after:absolute after:inset-0 after:cursor-pointer" onClick={() => onSelect(!selected)}>{group.name}</span>
          : <Link href={`/groups/${group.id}`} className="block text-sm leading-5 font-medium wrap-anywhere after:absolute after:inset-0 hover:underline focus-visible:outline-none focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring">{group.name}</Link>}
      </div>
      <div role="cell" className="col-start-2 row-start-2 min-w-0 self-start text-xs text-muted-foreground @min-[44rem]:col-start-3 @min-[44rem]:row-start-1 @min-[44rem]:self-center @min-[44rem]:text-sm @min-[44rem]:text-foreground">
        {start && end ? dateRange(start, end) : "No dates"}
        {days > 1 ? <span className="hidden text-xs text-muted-foreground @min-[44rem]:block">{days} days</span> : null}
      </div>
      <div role="cell" className="col-start-3 row-start-2 self-start text-right text-xs text-muted-foreground tabular-nums @min-[44rem]:col-start-4 @min-[44rem]:row-start-1 @min-[44rem]:self-center @min-[44rem]:font-mono @min-[44rem]:text-sm">
        {group.count}<span className="@min-[44rem]:sr-only"> transaction{group.count === 1 ? "" : "s"}</span>
      </div>
      <div role="cell" className="col-start-3 row-start-1 self-end text-right font-mono text-sm font-semibold whitespace-nowrap tabular-nums @min-[44rem]:col-start-5 @min-[44rem]:self-center @min-[44rem]:text-base">
        {sums.length ? sums.map(([currency, cents], i) => (
          <span key={currency} className={cn("block", i > 0 && "text-xs font-normal text-muted-foreground")}>
            {formatCents(cents, currency)}{currency === homeCurrency() ? null : <span className="text-xs font-normal text-muted-foreground"> {currency}</span>}
          </span>
        )) : <span className="font-normal text-muted-foreground"><span aria-hidden>—</span><span className="sr-only">No spending yet</span></span>}
      </div>
    </div>
  )
}

/** The rows alone; with `onSort`, under headings that sort them. */
export function GroupRows({ groups, sort, onSort, selected, onSelect }: {
  groups: GroupSummary[]
  sort?: string
  onSort?: (sort: string) => void
  selected?: string[]
  onSelect?: (id: string, checked: boolean) => void
}) {
  return (
    <div className="@container">
      <div role="table" aria-label="Groups">
        {sort && onSort ? (
          <div role="rowgroup" className="hidden border-b bg-muted/50 @min-[44rem]:block">
            <div role="row" className={columns}>
              <SortHeading field="name" first="asc" label="Group" sort={sort} onSort={onSort} className="col-span-2" />
              <SortHeading field="date" label="Dates" sort={sort} onSort={onSort} />
              <SortHeading field="count" label="Transactions" sort={sort} onSort={onSort} className="justify-end" />
              <SortHeading field="amount" label="Total" sort={sort} onSort={onSort} className="justify-end" />
            </div>
          </div>
        ) : null}
        <div role="rowgroup" className="divide-y">
          {groups.map((group) => <GroupRow key={group.id} group={group} selected={selected?.includes(group.id)} onSelect={onSelect ? (checked) => onSelect(group.id, checked) : undefined} />)}
        </div>
      </div>
    </div>
  )
}

export function GroupTable({ groups, sort, editing = false }: { groups: GroupSummary[]; sort: string; editing?: boolean }) {
  const router = useRouter()
  const [shown, show] = useOptimistic(sort)
  const onSort = (next: string) => startTransition(() => {
    show(next)
    const params = new URLSearchParams({ ...(next === DEFAULT_GROUP_SORT ? {} : { sort: next }), ...(editing ? { edit: "1" } : {}) })
    router.push(params.size ? `/groups?${params}` : "/groups", { scroll: false })
  })
  const [selected, setSelected] = useState<string[]>([])
  const [operation, setOperation] = useState<"merge" | "archive">()
  const [state, action, pending] = useActionState(async (previous: Awaited<ReturnType<typeof editSelectedGroups>>, form: FormData) => {
    const result = await editSelectedGroups(previous, form)
    if (result.ok) {
      setSelected([])
      setOperation(undefined)
    }
    return result
  }, {})
  const selection = groups.filter(({ id, archived }) => !archived && selected.includes(id))
  return (
    <div className="space-y-3">
      {editing && groups.some(({ archived }) => !archived) && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="mr-1 text-sm text-muted-foreground" aria-live="polite">{selection.length} selected</span>
          {(["merge", "archive"] as const).map((intent) => (
            <Dialog key={intent} open={operation === intent} onOpenChange={(open) => setOperation(open ? intent : undefined)}>
              <DialogTrigger asChild>
                <Button type="button" variant={intent === "merge" ? "default" : "destructive"} disabled={selection.length < (intent === "merge" ? 2 : 1)}>
                  {intent === "merge" ? <><GitMerge aria-hidden />Merge groups</> : <><Archive aria-hidden />Archive groups</>}
                </Button>
              </DialogTrigger>
              <DialogContent>
                <DialogHeader>
                  <DialogTitle>{intent === "merge" ? "Merge groups" : "Archive groups"}</DialogTitle>
                  <DialogDescription>{intent === "merge"
                    ? "The group you keep gets the combined dates, transactions, and booking emails. The other groups are archived."
                    : "Selected groups will move to the archive. Their transactions remain in the ledger."}</DialogDescription>
                </DialogHeader>
                <form action={action} className="space-y-4">
                  <input type="hidden" name="operation" value={intent} />
                  {selection.map(({ id }) => <input key={id} type="hidden" name="group_ids" value={id} />)}
                  {intent === "merge" ? (
                    <>
                      <label className="grid gap-1 text-sm">Group to keep
                        <select className={selectField} name="keep" required defaultValue={selection[0]?.id}>
                          {selection.map(({ id, name }) => <option key={id} value={id}>{name} · {id}</option>)}
                        </select>
                      </label>
                      <label className="grid gap-1 text-sm">New group name (optional)
                        <Input name="name" maxLength={80} />
                      </label>
                    </>
                  ) : <ul className="list-disc space-y-1 pl-5 text-sm">{selection.map(({ id, name }) => <li key={id}>{name} · {id}</li>)}</ul>}
                  {state.error && <p role="alert" className="text-sm text-destructive">{state.error}</p>}
                  <DialogFooter>
                    <Button type="submit" variant={intent === "archive" ? "destructive" : "default"} disabled={pending}>
                      {pending ? "Saving…" : intent === "merge" ? "Merge groups" : "Archive groups"}
                    </Button>
                  </DialogFooter>
                </form>
              </DialogContent>
            </Dialog>
          ))}
        </div>
      )}
      {editing && state.ok && <p role="status" className="text-sm">{state.message}{state.id && <> <Link href={`/groups/${state.id}`} className="text-link hover:underline">View group</Link></>}</p>}
      {groups.length ? (
        <>
          <div className="flex min-h-9 items-center justify-between gap-3">
            <span className="text-sm text-muted-foreground">{groups.length} group{groups.length === 1 ? "" : "s"}</span>
            {groups.length > 1 ? <span className="@min-[44.25rem]/page:hidden"><SortToggle value={shown} onChange={onSort} sorts={SORTS} /></span> : null}
          </div>
          <div className="overflow-hidden rounded-xl border bg-card">
            <GroupRows groups={groups} sort={shown} onSort={onSort} selected={selected}
              onSelect={editing ? (id, checked) => setSelected((previous) => checked ? [...previous, id] : previous.filter((other) => other !== id)) : undefined} />
          </div>
        </>
      ) : (
        <Card>
          <CardContent className="flex flex-col items-center gap-3 py-10 text-center">
            <Folders className="size-8 text-muted-foreground" aria-hidden />
            <p className="text-sm text-muted-foreground">No groups yet.</p>
          </CardContent>
        </Card>
      )}
    </div>
  )
}
