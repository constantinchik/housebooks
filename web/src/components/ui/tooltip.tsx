"use client"

import * as React from "react"
import { cn } from "@/lib/utils"
import { Tooltip as TooltipPrimitive } from "radix-ui"

function TooltipProvider({
  delayDuration = 0,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Provider>) {
  return (
    <TooltipPrimitive.Provider
      data-slot="tooltip-provider"
      delayDuration={delayDuration}
      {...props}
    />
  )
}

/**
 * Radix tooltips close on pointer-down and click, so on a touch screen a tap only blinks them.
 * Here a touch tap on a passive trigger toggles the tooltip instead; tapping elsewhere closes it.
 * Links, buttons, mouse and keyboard behave as before.
 */
/** The one look every tooltip, hint and chart readout shares. */
export const tooltipSurface = "rounded-xl border border-border bg-popover text-left text-xs leading-relaxed text-popover-foreground shadow-xl"

const TapContext = React.createContext<{ open: boolean; set: (open: boolean) => void } | null>(null)

function Tooltip({
  open: controlled,
  defaultOpen,
  onOpenChange,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Root>) {
  const [inner, setInner] = React.useState(defaultOpen ?? false)
  const open = controlled ?? inner
  const set = React.useCallback((value: boolean) => {
    setInner(value)
    onOpenChange?.(value)
  }, [onOpenChange])
  const tap = React.useMemo(() => ({ open, set }), [open, set])
  return (
    <TapContext.Provider value={tap}>
      <TooltipPrimitive.Root data-slot="tooltip" open={open} onOpenChange={set} {...props} />
    </TapContext.Provider>
  )
}

function TooltipTrigger({
  onPointerDown,
  onClick,
  tapToggle = false,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Trigger> & {
  /** For a button whose only job is its tooltip: a tap toggles it. */
  tapToggle?: boolean
}) {
  const tap = React.useContext(TapContext)
  const touch = React.useRef(false)
  const openAtPress = React.useRef(false)
  return (
    <TooltipPrimitive.Trigger
      data-slot="tooltip-trigger"
      onPointerDown={(event) => {
        onPointerDown?.(event)
        // Links and buttons keep their own tap action (navigation, opening a dialog); only passive
        // triggers such as chart bars toggle their tooltip on tap.
        const interactive = !tapToggle && Boolean((event.currentTarget as Element).closest("a,button,input,select,textarea,summary,[role=button],[role=link],[role=menuitem]"))
        touch.current = event.pointerType !== "mouse" && !interactive
        openAtPress.current = tap?.open ?? false
        // A button that only explains: a click must not dismiss what hovering opened.
        if (touch.current || tapToggle) event.preventDefault()
      }}
      onClick={(event) => {
        onClick?.(event)
        if (touch.current && tap) {
          event.preventDefault()
          tap.set(!openAtPress.current)
        } else if (tapToggle && tap) {
          event.preventDefault()
          tap.set(true)
        }
      }}
      {...props}
    />
  )
}

function TooltipContent({
  className,
  sideOffset = 6,
  children,
  ...props
}: React.ComponentProps<typeof TooltipPrimitive.Content>) {
  return (
    <TooltipPrimitive.Portal>
      <TooltipPrimitive.Content
        data-slot="tooltip-content"
        sideOffset={sideOffset}
        collisionPadding={12}
        className={cn(
          tooltipSurface,
          "z-50 w-fit max-w-[calc(100vw-24px)] origin-(--radix-tooltip-content-transform-origin) animate-in px-3 py-2 wrap-anywhere fade-in-0",
          className
        )}
        {...props}
      >
        {children}
      </TooltipPrimitive.Content>
    </TooltipPrimitive.Portal>
  )
}

export { Tooltip, TooltipTrigger, TooltipContent, TooltipProvider }
