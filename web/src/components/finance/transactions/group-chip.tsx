"use client"

import Link from "next/link"
import { startTransition, useOptimistic, useRef, useState } from "react"
import { ArrowUpRight, Check, FolderPlus } from "lucide-react"
import { DropdownMenu } from "radix-ui"
import { addToGroup, removeFromGroup } from "@/app/groups/actions"
import { AddToGroupDialog } from "@/components/finance/action-dialogs"
import { useCanEdit } from "@/components/finance/can-edit"
import { GroupMark } from "@/components/finance/entity"
import type { GroupChip as Group } from "@/lib/finance/entities"
import { cn } from "@/lib/utils"
import { chip, menuItem, menuSurface } from "./chip"
import { useTransactionEdits, type EditableTransaction } from "./transaction-edits"

export type GroupOption = { id: string; name: string; emoji: string | null; color?: string | null }

function save(action: typeof addToGroup, group: string, transaction: string) {
  const form = new FormData()
  form.set("group", group)
  form.append("ids", transaction)
  return action({}, form)
}

/** The groups a transaction is in. Click to tick or untick them; each tick saves at once. `hide` is the group whose page this is. */
export function GroupChip({ row, groups, hide }: { row: EditableTransaction; groups: GroupOption[]; hide?: string }) {
  const { notify } = useTransactionEdits()
  const canEdit = useCanEdit()
  const [naming, setNaming] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)
  const [mine, change] = useOptimistic(row.groups, (current: Group[], { group, on }: { group: GroupOption; on: boolean }) =>
    on ? [...current, { color: null, ...group }] : current.filter((g) => g.id !== group.id))
  const shown = mine.filter((g) => g.id !== hide)
  const names = shown.map((g) => (
    <span key={g.id} className="inline-flex min-w-0 items-center gap-1"><GroupMark group={g} /><span className="min-w-0 wrap-anywhere">{g.name}</span></span>
  ))
  if (!canEdit) return shown.length ? <span className={cn(chip, "flex-wrap")}>{names}</span> : null

  // An archived group isn't offered any more, but the row may still be in it.
  const options = [...groups, ...row.groups.filter((g) => !groups.some((o) => o.id === g.id))]
  const toggle = (group: GroupOption, on: boolean) => startTransition(async () => {
    change({ group, on })
    const result = await save(on ? addToGroup : removeFromGroup, group.id, row.id)
    if (result.error) notify({ text: result.error, error: true })
    else if (!on) notify({ text: `Removed from ${group.name}`, undo: () => save(addToGroup, group.id, row.id) })
  })
  return (
    <>
      <DropdownMenu.Root modal={false}>
        <DropdownMenu.Trigger ref={trigger} aria-label={`Groups of ${row.description || row.id}${shown.length ? `: ${shown.map((g) => g.name).join(", ")}` : ": none"}`}
          className={cn(chip, "cursor-pointer hover:bg-muted data-[state=open]:bg-muted", shown.length ? "flex-wrap gap-y-0" : "border-dashed text-muted-foreground")}>
          {shown.length ? names : <><FolderPlus className="size-3.5 shrink-0" aria-hidden /><span className="hidden @min-[32rem]:inline">Group</span></>}
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content align="start" sideOffset={4} collisionPadding={12} className={cn(menuSurface, "w-64")} onCloseAutoFocus={(event) => { if (naming) event.preventDefault() }}>
            {options.map((group) => {
              const on = mine.some((g) => g.id === group.id)
              return (
                <DropdownMenu.CheckboxItem key={group.id} checked={on} onCheckedChange={(next) => toggle(group, next === true)} onSelect={(event) => event.preventDefault()} className={cn(menuItem, on && "font-medium")}>
                  <span className={cn("flex size-4 shrink-0 items-center justify-center rounded-[4px] border", on ? "border-primary bg-primary text-primary-foreground" : "border-input")} aria-hidden>{on ? <Check className="size-3" /> : null}</span>
                  <GroupMark group={{ color: null, ...group }} />
                  <span className="min-w-0 wrap-anywhere">{group.name}</span>
                </DropdownMenu.CheckboxItem>
              )
            })}
            {options.length ? <DropdownMenu.Separator className="my-1 h-px bg-border" /> : null}
            <DropdownMenu.Item className={menuItem} onSelect={() => setNaming(true)}><FolderPlus className="size-4 shrink-0" aria-hidden />New group…</DropdownMenu.Item>
            {shown.map((g) => (
              <DropdownMenu.Item key={g.id} asChild className={menuItem}><Link href={`/groups/${g.id}`}><ArrowUpRight className="size-4 shrink-0" aria-hidden /><span className="min-w-0 wrap-anywhere">Open {g.name}</span></Link></DropdownMenu.Item>
            ))}
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
      {naming ? <AddToGroupDialog ids={[row.id]} groups={[]} launch={{ close: () => setNaming(false), restoreFocus: () => trigger.current?.focus() }} /> : null}
    </>
  )
}
