import { Ban, ArrowLeftRight, Bitcoin, CreditCard, HandCoins, type LucideIcon } from "lucide-react"

/** What isn't spending has an icon of its own instead of a category's colour. */
export const KIND_ICONS: Record<string, LucideIcon> = {
  card_settlement: CreditCard, internal_transfer: ArrowLeftRight, income: HandCoins, asset_acquisition: Bitcoin, asset_disposal: Bitcoin, not_real: Ban,
}
