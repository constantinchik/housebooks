import { CardAction, CardHeader, CardTitle } from "@/components/ui/card"
import { Hint } from "@/components/finance/hint"

/** A card's title; if it has an explanation, the title itself is the hint. */
export function CardHeading({ title, info, action }: { title: string; info?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <CardHeader className="grid-rows-[auto] gap-0">
      <div className="flex min-h-8 items-center gap-1">
        <CardTitle className="leading-snug">{info ? <Hint text={title}>{info}</Hint> : title}</CardTitle>
      </div>
      {action ? <CardAction className="row-span-1 self-center text-sm">{action}</CardAction> : null}
    </CardHeader>
  )
}
