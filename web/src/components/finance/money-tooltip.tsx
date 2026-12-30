"use client"

import { TipCard } from "@/components/finance/tip-card"
import { tooltipSurface } from "@/components/ui/tooltip"
import { formatCents } from "@/lib/finance/money"

type Entry = { dataKey?: unknown; name?: unknown; value?: unknown; color?: string }

/** Exact-money tooltip in series order: values are integer cents. Text uses text tokens; colour only marks identity. */
export function MoneyTooltip({ active, payload, title, currency }: {
  active?: boolean
  payload?: readonly Entry[]
  title?: string
  currency: string
}) {
  if (!active || !payload?.length) return null
  const rows = payload.filter((p) => typeof p.value === "number" && p.value !== 0)
  return (
    <div className={`${tooltipSurface} w-max max-w-[min(18rem,calc(100vw-2rem))] p-3 wrap-anywhere`}>
      <TipCard title={title} rows={rows.map((p) => ({ key: String(p.dataKey), label: String(p.name), value: formatCents(p.value as number, currency), color: p.color }))} />
    </div>
  )
}
