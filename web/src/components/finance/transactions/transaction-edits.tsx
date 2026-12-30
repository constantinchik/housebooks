"use client"

import { createContext, useCallback, useContext, useMemo, useRef, useState, useTransition } from "react"
import { createPortal } from "react-dom"
import { usePathname } from "next/navigation"
import { CircleAlert, CircleCheck, X } from "lucide-react"
import { clearOverride, retypeTransaction } from "@/app/transactions/[id]/actions"
import { OverrideDialog } from "@/components/finance/action-dialogs"
import { Button } from "@/components/ui/button"
import type { EntityTransaction } from "@/lib/finance/entities"
import { useCategories } from "@/components/finance/category-marks"
import type { TypeChoice } from "@/lib/finance/categories"

export type EditableTransaction = Pick<EntityTransaction, "id" | "description" | "statementText" | "kind" | "category" | "overridden" | "automatic" | "groups">

type Outcome = { error?: string }
type Notice = {
  text: string
  error?: boolean
  undo?: () => Promise<Outcome>
  /** Offer the same change for the rest of the merchant. */
  merchant?: { row: EditableTransaction; choice: TypeChoice; key: string; count: number }
}

type Edits = {
  /** Save one row's category or type, then offer undo and the merchant's other rows. */
  retype: (row: EditableTransaction, choice: TypeChoice) => Promise<void>
  /** Back to what the rules decided. */
  restore: (row: EditableTransaction) => Promise<void>
  notify: (notice: Notice) => void
}

const EditsContext = createContext<Edits | null>(null)

export function useTransactionEdits(): Edits {
  const value = useContext(EditsContext)
  if (!value) throw new Error("Transaction chips need TransactionEdits around them")
  return value
}

async function clear(id: string): Promise<Outcome> {
  const form = new FormData()
  form.set("id", id)
  return clearOverride({}, form)
}

/**
 * Saves changes made on a transaction's chips and reports them in one bar at the bottom of the screen.
 * It lives above the pages because the changed row often leaves the list it was changed in.
 */
export function TransactionEdits({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const { typeLabel } = useCategories()
  const [shown, show] = useState<Notice & { path: string }>()
  const [applying, setApplying] = useState<Notice["merchant"]>()
  const [undoing, startUndo] = useTransition()
  const applyButton = useRef<HTMLButtonElement>(null)
  const notify = useCallback((notice: Notice) => show({ ...notice, path: pathname }), [pathname])
  const edits = useMemo<Edits>(() => ({
    notify,
    async retype(row, choice) {
      const result = await retypeTransaction(row.id, choice)
      if (result.error) return notify({ text: result.error, error: true })
      const changedBefore = row.overridden.category || row.overridden.kind
      notify({
        text: `${row.description || row.id}: ${typeLabel(choice)}`,
        undo: () => changedBefore ? retypeTransaction(row.id, { kind: row.kind, category: row.category }) : clear(row.id),
        merchant: result.merchant && { row, choice, ...result.merchant },
      })
    },
    async restore(row) {
      const result = await clear(row.id)
      notify(result.error ? { text: result.error, error: true } : { text: `${row.description || row.id}: back to automatic`, undo: () => retypeTransaction(row.id, { kind: row.kind, category: row.category }) })
    },
  }), [notify, typeLabel])
  const notice = shown?.path === pathname ? shown : undefined
  const undo = () => startUndo(async () => {
    const result = await notice!.undo!()
    show(result.error ? { text: result.error, error: true, path: pathname } : undefined)
  })

  return (
    <EditsContext.Provider value={edits}>
      {children}
      {notice ? createPortal(
        <div role={notice.error ? "alert" : "status"} className="fixed inset-x-3 bottom-[max(0.75rem,env(safe-area-inset-bottom))] z-40 mx-auto flex w-fit max-w-[calc(100vw-1.5rem)] flex-wrap items-center gap-x-3 gap-y-1 rounded-xl border bg-popover py-1.5 pr-1.5 pl-3.5 text-sm text-popover-foreground shadow-lg sm:max-w-2xl">
          <span className="flex min-w-0 flex-1 basis-48 items-center gap-2">
            {notice.error ? <CircleAlert className="size-4 shrink-0 text-destructive" aria-hidden /> : <CircleCheck className="size-4 shrink-0 text-success" aria-hidden />}
            <span className="min-w-0 wrap-anywhere">{notice.text}</span>
          </span>
          <span className="ml-auto flex items-center gap-1">
            {notice.merchant ? (
              <Button ref={applyButton} size="sm" variant="outline" onClick={() => setApplying(notice.merchant)}>
                {notice.merchant.count > 1 ? `Apply to all ${notice.merchant.count}…` : "Always do this…"}
              </Button>
            ) : null}
            {notice.undo ? <Button size="sm" variant="ghost" disabled={undoing} onClick={undo}>{undoing ? "Undoing…" : "Undo"}</Button> : null}
            <Button size="icon" variant="ghost" className="size-8" aria-label="Dismiss" onClick={() => show(undefined)}><X aria-hidden /></Button>
          </span>
        </div>,
        document.body,
      ) : null}
      {applying ? (
        <OverrideDialog
          id={applying.row.id} kind={applying.choice.kind} category={applying.choice.category} name={applying.row.description} statementText={applying.row.statementText}
          merchant={{ key: applying.key, count: applying.count }} scope="merchant_rule" onSaved={() => show(undefined)}
          launch={{ close: () => setApplying(undefined), restoreFocus: () => applyButton.current?.focus() }}
        />
      ) : null}
    </EditsContext.Provider>
  )
}
