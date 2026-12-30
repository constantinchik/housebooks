"use client"

import { useCanEdit } from "@/components/finance/can-edit"
import { createContext, useContext, useEffect, useMemo, useRef, useState } from "react"
import { Ellipsis, FolderPlus, PencilLine, Trash2, X } from "lucide-react"
import { DropdownMenu } from "radix-ui"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { AddToGroupDialog, BulkOverrideDialog, RemoveFromGroupDialog } from "./action-dialogs"

type Selection = { selected: Set<string>; toggle: (id: string, on: boolean, extend?: boolean) => void; setAll: (on: boolean) => void; all: string[] }
const SelectionContext = createContext<Selection | null>(null)

function useSelection(): Selection {
  const value = useContext(SelectionContext)
  if (!value) throw new Error("Selection components need a SelectionProvider")
  return value
}

export function SelectionProvider({ ids, children }: { ids: string[]; children: React.ReactNode }) {
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const root = useRef<HTMLDivElement>(null)
  const anchor = useRef<string>(null)
  const value = useMemo<Selection>(() => ({
    selected: new Set(ids.filter((id) => selected.has(id))),
    all: ids,
    toggle(id, on, extend = false) {
      const start = extend && anchor.current ? ids.indexOf(anchor.current) : -1
      const end = ids.indexOf(id)
      if (!extend || start < 0) anchor.current = id
      const range = start < 0 ? [id] : ids.slice(Math.min(start, end), Math.max(start, end) + 1)
      setSelected((previous) => {
        const next = new Set(previous)
        for (const member of range) {
          if (on) next.add(member)
          else next.delete(member)
        }
        return next
      })
    },
    setAll(on) {
      anchor.current = null
      setSelected(on ? new Set(ids) : new Set())
    },
  }), [ids, selected])

  useEffect(() => {
    const container = root.current
    const scrollport = container?.closest<HTMLElement>("[data-page-scrollport]")
    if (!container || !scrollport) return

    const rowAt = (target: EventTarget | null) => {
      const row = target instanceof Element ? target.closest<HTMLElement>("[data-selectable-transaction]") : null
      return row && container.contains(row) ? row.dataset.selectableTransaction : undefined
    }

    let gesture: { id: number; x: number; y: number; active: boolean; last: number } | undefined
    let timer = 0
    let frame = 0
    let suppressUntil = 0

    function stop() {
      if (gesture?.active) suppressUntil = Date.now() + 450
      gesture = undefined
      window.clearTimeout(timer)
      window.cancelAnimationFrame(frame)
    }

    function selectThrough(index: number) {
      if (!gesture || index < 0 || index === gesture.last) return
      const start = Math.min(index, gesture.last)
      const end = Math.max(index, gesture.last)
      gesture.last = index
      setSelected((previous) => new Set([...previous, ...ids.slice(start, end + 1)]))
    }

    function update() {
      if (!gesture?.active || !scrollport || !container) return
      const bounds = scrollport.getBoundingClientRect()
      const toolbarBottom = container.querySelector("[data-selection-toolbar]")?.getBoundingClientRect().bottom ?? bounds.top
      const top = Math.max(bounds.top + 60, Math.min(toolbarBottom, bounds.top + 112))
      const bottom = bounds.bottom
      const edge = 48
      const { x, y } = gesture
      const speed = y < top + edge ? -Math.min(edge, top + edge - y) : Math.max(0, Math.min(edge, y - bottom + edge))
      if (speed) scrollport.scrollTop += speed / 3
      const row = rowAt(document.elementFromPoint(x, Math.min(bottom - 2, Math.max(top + 2, y))))
      if (row) selectThrough(ids.indexOf(row))
      frame = window.requestAnimationFrame(update)
    }

    function start(event: TouchEvent) {
      stop()
      suppressUntil = 0
      if (event.touches.length !== 1 || (event.target instanceof Element && event.target.closest("[data-row-actions]"))) return
      const row = rowAt(event.target)
      if (!row) return
      const index = ids.indexOf(row)
      if (index < 0) return
      const touch = event.touches[0]
      gesture = { id: touch.identifier, x: touch.clientX, y: touch.clientY, active: false, last: index }
      timer = window.setTimeout(() => {
        if (!gesture) return
        gesture.active = true
        anchor.current = row
        setSelected((previous) => new Set([...previous, row]))
        frame = window.requestAnimationFrame(update)
      }, 375)
    }

    function move(event: TouchEvent) {
      if (!gesture) return
      const touch = event.touches[0]
      if (event.touches.length !== 1 || touch.identifier !== gesture.id) return stop()
      if (!gesture.active) {
        if (Math.hypot(touch.clientX - gesture.x, touch.clientY - gesture.y) > 8) stop()
        return
      }
      if (event.cancelable) event.preventDefault()
      gesture.x = touch.clientX
      gesture.y = touch.clientY
    }

    function preventAfterHold(event: MouseEvent) {
      if (rowAt(event.target) && (gesture?.active || Date.now() < suppressUntil)) {
        event.preventDefault()
        event.stopPropagation()
      }
    }

    function preventCallout(event: MouseEvent) {
      if (gesture && rowAt(event.target)) event.preventDefault()
    }

    container.addEventListener("touchstart", start, { passive: true })
    container.addEventListener("touchmove", move, { passive: false })
    window.addEventListener("touchend", stop)
    window.addEventListener("touchcancel", stop)
    container.addEventListener("click", preventAfterHold, true)
    container.addEventListener("contextmenu", preventCallout)
    return () => {
      stop()
      container.removeEventListener("touchstart", start)
      container.removeEventListener("touchmove", move)
      window.removeEventListener("touchend", stop)
      window.removeEventListener("touchcancel", stop)
      container.removeEventListener("click", preventAfterHold, true)
      container.removeEventListener("contextmenu", preventCallout)
    }
  }, [ids])

  return <SelectionContext.Provider value={value}><div ref={root} className="min-w-0">{children}</div></SelectionContext.Provider>
}

export function SelectableTransactionRow({ id, children }: { id: string; children: React.ReactNode }) {
  const { selected } = useSelection()
  return <li data-selectable-transaction={id} data-state={selected.has(id) ? "selected" : undefined} className="select-none [-webkit-touch-callout:none] data-[state=selected]:bg-primary-soft">{children}</li>
}

export function RowCheckbox({ id, label }: { id: string; label: string }) {
  const { selected, toggle } = useSelection()
  if (!useCanEdit()) return null
  return (
    <Checkbox
      className="size-5"
      checked={selected.has(id)}
      onCheckedChange={(on) => toggle(id, on === true)}
      onClickCapture={(event) => {
        if (!event.shiftKey) return
        event.preventDefault()
        event.stopPropagation()
        toggle(id, !selected.has(id), true)
      }}
      aria-label={`Select ${label}`}
    />
  )
}

function SelectAllCheckbox() {
  const { selected, all, setAll } = useSelection()
  const state = selected.size === 0 ? false : selected.size === all.length ? true : "indeterminate"
  return <Checkbox className="size-5" checked={state} onCheckedChange={(on) => setAll(on === true)} aria-label="Select all on this page" />
}

type ActionOptions = {
  groups: { id: string; name: string; emoji: string | null }[]
  defaultGroup?: string
  currentGroup?: { id: string; name: string }
}

function TransactionActions({ ids, groups, defaultGroup, currentGroup, onDone }: ActionOptions & {
  ids: string[]
  onDone?: () => void
}) {
  const [intent, setIntent] = useState<"change" | "add" | "remove">()
  const trigger = useRef<HTMLButtonElement>(null)
  const launch = { close: () => setIntent(undefined), restoreFocus: () => trigger.current?.focus() }
  const item = "flex min-h-10 cursor-pointer items-center gap-2 rounded-sm px-2.5 text-sm outline-none focus:bg-accent focus:text-accent-foreground [&_svg]:size-4"
  return (
    <div data-row-actions>
      <DropdownMenu.Root modal={false}>
        <DropdownMenu.Trigger asChild>
          <Button ref={trigger} size="sm">Actions <Ellipsis aria-hidden /></Button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content align="end" sideOffset={6} collisionPadding={12} className="z-50 min-w-48 rounded-lg border bg-popover p-1 text-popover-foreground shadow-lg"
            onCloseAutoFocus={(event) => { if (intent) event.preventDefault() }}>
            <DropdownMenu.Item className={item} onSelect={() => setIntent("change")}><PencilLine aria-hidden />Change category or type</DropdownMenu.Item>
            <DropdownMenu.Item className={item} onSelect={() => setIntent("add")}><FolderPlus aria-hidden />Add to group</DropdownMenu.Item>
            {currentGroup ? <DropdownMenu.Item className={item} onSelect={() => setIntent("remove")}><Trash2 aria-hidden />Remove from group</DropdownMenu.Item> : null}
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>
      {intent === "change" && <BulkOverrideDialog ids={ids} onDone={onDone} launch={launch} />}
      {intent === "add" && <AddToGroupDialog ids={ids} groups={groups} defaultGroup={defaultGroup} onDone={onDone} launch={launch} />}
      {intent === "remove" && currentGroup && <RemoveFromGroupDialog group={currentGroup.id} groupName={currentGroup.name} ids={ids} onDone={onDone} launch={launch} />}
    </div>
  )
}

function BulkBarInner(options: ActionOptions) {
  const { selected, all, setAll } = useSelection()
  if (!all.length) return null
  const ids = [...selected]
  const clear = () => setAll(false)
  return (
    <div data-selection-toolbar className={`sticky top-[60px] z-10 mb-2 flex min-h-12 items-center gap-2 rounded-lg border bg-card px-2.5 py-1 ${ids.length ? "border-primary/50 shadow-sm" : "border-border"}`}>
      <SelectAllCheckbox />
      <p aria-live="polite" className="min-w-0 flex-1 text-xs text-muted-foreground">
        {ids.length ? <strong className="font-mono text-foreground">{ids.length} selected</strong> : <>Select rows <span className="pointer-coarse:inline hidden">or hold and drag</span><span className="pointer-fine:inline hidden">or Shift-click a range</span></>}
      </p>
      {ids.length ? (
        <>
          <TransactionActions ids={ids} {...options} onDone={clear} />
          <Button size="icon" variant="ghost" onClick={clear} aria-label="Clear selection"><X aria-hidden /></Button>
        </>
      ) : null}
    </div>
  )
}

/** Hidden while viewing someone who shared view-only access. */
export function BulkBar(props: Parameters<typeof BulkBarInner>[0]) {
  return useCanEdit() ? <BulkBarInner {...props} /> : null
}
