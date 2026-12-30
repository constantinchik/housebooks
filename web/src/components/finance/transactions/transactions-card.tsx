"use client"

import { useState } from "react"
import { Card, CardContent } from "@/components/ui/card"
import { CardHeading } from "@/components/finance/card-heading"
import { AccountMark, accountLabel } from "@/components/finance/entity"
import type { AccountPresentation } from "@/lib/finance/account-config"
import type { EntityTransaction } from "@/lib/finance/entities"
import { AccountChips } from "./account-chips"
import type { GroupOption } from "./group-chip"
import { SortToggle } from "./sort-toggle"
import { TransactionList } from "./transaction-list"

/** Shown before "Show all": enough to scan without burying what follows on a phone. */
const FIRST = 30

/** All of a month's rows in one card, sorted and filtered in place. One currency. */
export function TransactionsCard({ title, rows, currency, presentation, groups, empty }: {
  title: string; rows: EntityTransaction[]; currency: string; presentation: Record<string, AccountPresentation>; groups: GroupOption[]; empty: string
}) {
  const [sort, setSort] = useState("date-desc")
  const [chosen, setChosen] = useState<string[]>([])
  const [all, setAll] = useState(false)

  const accounts = [...Map.groupBy(rows, (r) => r.accountId).values()].sort((a, b) => b.length - a.length)
  // An edit can take an account's last row out of this list; a filter nobody can see must not stay on.
  const selected = chosen.filter((id) => accounts.some((a) => a[0].accountId === id))
  const direction = sort.endsWith("-asc") ? 1 : -1
  const byDate = sort.startsWith("date")
  const matching = rows
    .filter((r) => !selected.length || selected.includes(r.accountId))
    .sort((a, b) => direction * ((byDate ? 0 : a.amount - b.amount) || a.date.localeCompare(b.date)))
  const visible = all ? matching : matching.slice(0, FIRST)
  return (
    <Card className="mb-6 min-w-0">
      <CardHeading title={title} action={rows.length > 1 ? <SortToggle value={sort} onChange={setSort} /> : undefined} />
      <CardContent className="grid gap-3 px-3 sm:px-6">
        {rows.length ? (
          <>
            <AccountChips selected={selected} onChange={setChosen} options={accounts.map((items) => ({
              value: items[0].accountId, label: accountLabel(items[0].accountName, presentation[items[0].accountId]), count: items.length,
              mark: <AccountMark id={items[0].accountId} institution={items[0].institution} presentation={presentation[items[0].accountId]} />,
            }))} />
            <div className="-mx-3">
              <TransactionList rows={visible} presentation={presentation} groups={groups} days={byDate} year={false} more={matching.length > FIRST ? (
                <button type="button" aria-expanded={all} onClick={() => setAll(!all)} className="min-h-11 w-full border-b border-border text-sm text-link hover:bg-muted/60 focus-visible:outline-2 focus-visible:outline-ring focus-visible:-outline-offset-2">
                  {all ? "Show less" : `Show all ${matching.length}`}
                </button>
              ) : null} totals={{
                label: "Total", detail: `${matching.length} ${matching.length === 1 ? "transaction" : "transactions"}`, sums: { [currency]: matching.reduce((sum, r) => sum + r.amount, 0) },
              }} />
            </div>
          </>
        ) : <p className="py-6 text-center text-sm text-muted-foreground">{empty}</p>}
      </CardContent>
    </Card>
  )
}
