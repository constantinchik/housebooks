import Link from "next/link"
import { ArrowUpRight, ListOrdered, PencilLine } from "lucide-react"
import { CardHeading } from "@/components/finance/card-heading"
import { HintRows } from "@/components/finance/hint-rows"
import { TypeLabel, TypeMark } from "@/components/finance/marks"
import { Card, CardContent } from "@/components/ui/card"
import { containedText } from "@/lib/finance/rule-text"
import type { Rule } from "@/lib/finance/rules"
import { ruleHref, type MatchingRules } from "@/lib/finance/transaction-review"
import { cn } from "@/lib/utils"

function when(rule: Rule): React.ReactNode {
  if (rule.merchant) return rule.merchant
  const text = containedText(rule.pattern ?? "")
  return text !== undefined ? <>contains &ldquo;{text}&rdquo;</> : <code className="text-xs">{rule.pattern}</code>
}

/** The rules that match this transaction, in the order they are tried. `linked`: they are the viewer's own, so each opens in Settings. */
export function MatchingRulesCard({ rules, by_hand: byHand, linked }: MatchingRules & { linked: boolean }) {
  return (
    <Card>
      <CardHeading title="Rules that match" info={<HintRows rows={[{ mark: <ListOrdered />, term: "First match", text: "decides" }, { mark: <PencilLine />, term: "Your own choice", text: "beats every rule" }]} />} />
      <CardContent className="text-sm">
        {rules.length ? (
          <ol className="divide-y">
            {rules.map(({ index, rule }, i) => {
              const type = { kind: rule.kind ?? "spending", category: rule.category ?? null }
              const decides = i === 0 && !byHand
              const body = (
                <>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-x-2 gap-y-0.5"><span className="font-medium wrap-anywhere">{when(rule)}</span><span className="inline-flex items-center gap-1.5"><TypeMark {...type} /><TypeLabel {...type} /></span></span>
                    <span className="block text-xs text-muted-foreground wrap-anywhere">{decides ? "Decides" : i === 0 ? "Not used: you chose the category" : byHand ? "Not used" : "Not used: an earlier rule matches"} · {rule.reason}</span>
                  </span>
                  {linked ? <ArrowUpRight className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden /> : null}
                </>
              )
              const look = cn("flex items-start gap-3 py-2.5", i === 0 && "pt-0", i === rules.length - 1 && "pb-0")
              return <li key={index}>{linked ? <Link href={ruleHref(index)} className={cn(look, "hover:underline")}>{body}</Link> : <div className={look}>{body}</div>}</li>
            })}
          </ol>
        ) : <p className="text-muted-foreground">No rule matches this transaction.</p>}
      </CardContent>
    </Card>
  )
}
