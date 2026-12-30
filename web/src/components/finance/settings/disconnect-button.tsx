"use client"

import type { ReactNode } from "react"
import { Unplug } from "lucide-react"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { Tip } from "@/components/finance/tip"
import { Button } from "@/components/ui/button"
import type { ActionResult } from "./form-bits"

/** A connected service's corner action: an icon that asks first. */
export function DisconnectButton({ service, action, className, children }: {
  service: string
  action: (previous: ActionResult, form: FormData) => Promise<ActionResult>
  className?: string
  /** What will happen. */
  children: ReactNode
}) {
  return (
    <ConfirmAction action={action} fields={{}} title={`Disconnect ${service}?`} confirm="Disconnect" danger
      trigger={<Tip label="Disconnect"><Button variant="danger" size="icon" className={className} aria-label={`Disconnect ${service}`}><Unplug aria-hidden /></Button></Tip>}>
      {children}
    </ConfirmAction>
  )
}
