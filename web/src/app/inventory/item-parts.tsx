import Image from "next/image"
import { ItemMark } from "@/components/finance/marks"
import { otherCode } from "@/lib/finance/home"
import { formatCents } from "@/lib/finance/money"
import type { InventoryItem, ItemArchive } from "@/lib/finance/purchases"
import { dayLabel } from "@/lib/finance/view"
import { cn } from "@/lib/utils"

/** What the inventory table and an item's own page both show. */

/** "Mar 4, 2030" */
export const fullDate = (date: string) => `${dayLabel(date)}, ${date.slice(0, 4)}`

export function money(cents: number, currency: string | null) {
  return currency ? `${formatCents(cents, currency)}${otherCode(currency)}` : (cents / 100).toFixed(2)
}

/** "Sold for $250.00 on Mar 4, 2030" */
export function archiveText({ reason, sold, currency, endedOn }: ItemArchive) {
  return `${reason === "sold" ? `Sold for ${money(sold, currency)}` : "Broken"} on ${fullDate(endedOn)}`
}

/** The price, with what is unsure about it on a line below. */
export function Price({ item }: { item: Pick<InventoryItem, "amount" | "currency" | "orderTotal"> }) {
  const cents = item.amount && /^-?\d+\.\d{2}$/.test(item.amount) ? Number(item.amount.replace(".", "")) : null
  const note = "block font-sans text-xs font-normal text-muted-foreground"
  if (cents !== null) return <>{money(cents, item.currency)}{item.currency ? null : <span className={note}>currency unconfirmed</span>}</>
  if (item.orderTotal !== null && item.currency) return <>{money(item.orderTotal, item.currency)}<span className={note}>order total</span></>
  return <span className={note}>No price</span>
}

export function ItemPhoto({ item, sizes = "96px", className }: { item: Pick<InventoryItem, "id" | "category" | "hasPhoto">; sizes?: string; className?: string }) {
  return (
    <div className={cn("relative grid shrink-0 place-items-center overflow-hidden bg-muted", className)}>
      {item.hasPhoto
        ? <Image unoptimized fill sizes={sizes} src={`/api/inventory-photo/${item.id}`} alt="" className="object-contain p-[6%]" />
        : <ItemMark category={item.category} className="size-1/4 max-h-16 min-h-5 max-w-16 min-w-5 text-muted-foreground/50" />}
    </div>
  )
}
