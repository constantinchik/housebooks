"use client"

import { startTransition, useOptimistic } from "react"
import { Check, ChevronDown, PencilLine, RotateCcw } from "lucide-react"
import { DropdownMenu } from "radix-ui"
import { useCanEdit } from "@/components/finance/can-edit"
import { TypeMark } from "@/components/finance/marks"
import { useCategories } from "@/components/finance/category-marks"
import { OTHER_CHOICES, automaticType, isSpendingKind, sameType, type TypeChoice } from "@/lib/finance/categories"
import { cn } from "@/lib/utils"
import { useTransactionEdits, type EditableTransaction } from "./transaction-edits"
import { chip, menuItem, menuSurface } from "./chip"

/** What a transaction is: its category, or why it isn't spending. Click to change it; it saves at once. */
export function TypeChip({ row }: { row: EditableTransaction }) {
  const { retype, restore } = useTransactionEdits()
  const canEdit = useCanEdit()
  const { choices, typeLabel } = useCategories()
  const [current, setCurrent] = useOptimistic<TypeChoice>({ kind: row.kind, category: row.category })
  const automatic = automaticType(row)
  const review = isSpendingKind(current.kind) && !current.category
  const face = (
    <>
      <TypeMark {...current} />
      <span className="min-w-0 wrap-anywhere">{review ? "Needs review" : typeLabel(current)}</span>
      {automatic ? <PencilLine className="size-3 shrink-0 text-muted-foreground" aria-label="(changed by you)" /> : null}
    </>
  )
  const look = cn(chip, review && "border-warning/50 text-warning", !isSpendingKind(current.kind) && "text-muted-foreground")
  if (!canEdit) return <span className={look}>{face}</span>

  const pick = (choice: TypeChoice) => {
    if (sameType(choice, current)) return
    startTransition(async () => {
      setCurrent(choice)
      await retype(row, choice)
    })
  }
  const option = (choice: TypeChoice) => {
    const on = sameType(choice, current)
    return (
      <DropdownMenu.Item key={choice.category ?? choice.kind} onSelect={() => pick(choice)} aria-current={on || undefined} className={cn(menuItem, on && "bg-primary-soft font-medium")}>
        <TypeMark {...choice} />
        <span className="min-w-0 flex-1">{typeLabel(choice)}</span>
        {on ? <Check className="size-3.5 shrink-0 text-link" aria-hidden /> : null}
      </DropdownMenu.Item>
    )
  }
  const heading = "col-span-2 px-2 pt-1.5 pb-0.5 text-xs font-medium text-muted-foreground"
  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger className={cn(look, "cursor-pointer hover:bg-muted data-[state=open]:bg-muted")} aria-label={`Change type of ${row.description || row.id}: ${review ? "needs review" : typeLabel(current)}`}>
        {face}<ChevronDown className="size-3 shrink-0 text-muted-foreground" aria-hidden />
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content align="start" sideOffset={4} collisionPadding={12} className={cn(menuSurface, "grid w-[23rem] grid-cols-2 gap-x-1")}>
          <DropdownMenu.Label className={heading}>Spending</DropdownMenu.Label>
          {choices.map(option)}
          <DropdownMenu.Label className={heading}>Not spending</DropdownMenu.Label>
          {OTHER_CHOICES.map(option)}
          {automatic ? (
            <>
              <DropdownMenu.Separator className="col-span-2 my-1 h-px bg-border" />
              <DropdownMenu.Item className={cn(menuItem, "col-span-2")} onSelect={() => startTransition(async () => { setCurrent(automatic); await restore(row) })}>
                <RotateCcw className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />
                <span>Back to automatic: {typeLabel(automatic)}</span>
              </DropdownMenu.Item>
            </>
          ) : null}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  )
}
