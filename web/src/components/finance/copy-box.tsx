"use client"

import { useEffect, useRef, useState } from "react"
import { Check, Copy, TriangleAlert } from "lucide-react"
import { Tip } from "@/components/finance/tip"
import { cn } from "@/lib/utils"

type CopyState = "idle" | "copied" | "failed"

/** Browsers offer the clipboard only over HTTPS or on this computer; the older way still works elsewhere. */
async function copyText(value: string) {
  if (navigator.clipboard) return navigator.clipboard.writeText(value)
  const from = document.activeElement
  const field = document.createElement("textarea")
  field.value = value
  field.style.cssText = "position:fixed;opacity:0"
  ;(from?.closest("[role=dialog]") ?? document.body).append(field) // an open dialog keeps the focus inside itself
  field.select()
  const done = document.execCommand("copy")
  field.remove()
  if (from instanceof HTMLElement) from.focus()
  if (!done) throw new Error("Couldn't copy")
}

/** Copies text, then reports how it went for 5 seconds. */
export function useCopy(value: string): [CopyState, () => Promise<void>] {
  const [state, setState] = useState<CopyState>("idle")
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  return [state, async () => {
    let result: CopyState = "copied"
    try {
      await copyText(value)
    } catch {
      result = "failed"
    }
    clearTimeout(timer.current)
    setState(result)
    timer.current = setTimeout(() => setState("idle"), 5000)
  }]
}

/** The copy icon: turns into a check, and says so, once copied. */
export function CopyIcon({ value, label, className, ref }: { value: string; /** As read after "Copy". */ label: string; className?: string; ref?: React.Ref<HTMLButtonElement> }) {
  const [state, copy] = useCopy(value)
  const message = state === "copied" ? "Copied" : state === "failed" ? "Couldn’t copy. Select the text instead." : ""
  return (
    <>
      <Tip label={message || "Copy"}>
        <button ref={ref} type="button" data-copy={state} aria-label={`Copy ${label}`} onClick={copy}
          className={cn("inline-flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring", className)}>
          {state === "copied" ? <Check className="size-4 text-success" aria-hidden /> : state === "failed" ? <TriangleAlert className="size-4 text-warning" aria-hidden /> : <Copy className="size-4" aria-hidden />}
        </button>
      </Tip>
      <span role="status" className="sr-only">{message}</span>
    </>
  )
}

/** A short id beside a title, with its copy icon always in view. */
export function CopyId({ value, label }: { value: string; label: string }) {
  return (
    <span className="inline-flex items-center rounded-md border bg-muted pl-2.5 font-mono text-xs text-foreground">
      <span className="mr-1.5 text-muted-foreground">ID</span>{value}<CopyIcon value={value} label={label} className="size-7 pointer-coarse:size-9" />
    </span>
  )
}

/**
 * A full-width box with a value to copy. The copy icon shows on hover or keyboard focus, and always on touch.
 * `concealed` hides the value until the box is clicked; the box keeps its size.
 */
export function CopyBox({ value, label, concealed = false, className }: {
  value: string
  /** What the value is, as read after "Copy": "client ID". */
  label: string
  concealed?: boolean
  className?: string
}) {
  const [shown, setShown] = useState(!concealed)
  const button = useRef<HTMLButtonElement>(null)
  const reveal = () => {
    setShown(true)
    requestAnimationFrame(() => button.current?.focus({ preventScroll: true })) // the reveal button is gone; keep the keyboard's place
  }
  return (
    <div className="group relative w-full min-w-0 rounded-md border bg-muted">
      <code className={cn("block py-2.5 pr-11 pl-3 text-xs leading-5 wrap-anywhere", className, shown ? "" : "invisible")}>{value}</code>
      {shown ? (
        <CopyIcon ref={button} value={value} label={label} className="absolute top-1 right-1 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 data-[copy=copied]:opacity-100 data-[copy=failed]:opacity-100 [@media(hover:none)]:opacity-100" />
      ) : (
        <button type="button" aria-label={`Show ${label}`} onClick={reveal}
          className="absolute inset-0 flex cursor-pointer items-center justify-between gap-3 rounded-md px-3 text-xs hover:bg-accent focus-visible:outline-2 focus-visible:outline-ring">
          <span className="tracking-widest text-muted-foreground" aria-hidden>••••••••••••••••</span><span className="text-link">Show</span>
        </button>
      )}
    </div>
  )
}
