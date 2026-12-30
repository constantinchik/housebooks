import Link from "next/link"
import { HintRows } from "@/components/finance/hint-rows"
import { notFound } from "next/navigation"
import { ListPlus, PencilLine, SquareCheck } from "lucide-react"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { BrandMark } from "@/components/finance/brand-mark"
import { CardHeading } from "@/components/finance/card-heading"
import { ArchiveGroupDialog, GroupFormDialog } from "@/components/finance/action-dialogs"
import { GroupMark, GroupPhoto, Crumbs } from "@/components/finance/entity"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { iconOnPhones, PageHeading } from "@/components/finance/page-heading"
import { RankedBars } from "@/components/finance/ranked-bars"
import { BulkBar, SelectionProvider } from "@/components/finance/selection"
import { TransactionList } from "@/components/finance/transactions/transaction-list"
import { KpiRow, StatTile } from "@/components/finance/stat-tile"
import { loadAccountConfig } from "@/lib/finance/account-config"
import { TRAVEL, spendingOn } from "@/lib/finance/categories"
import { loadCategories } from "@/lib/finance/category-list"
import { queryTransactions } from "@/lib/finance/entities"
import { getGroup, groupBreakdown, groupOptions } from "@/lib/finance/groups"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { formatCents } from "@/lib/finance/money"
import { tripEvidence } from "@/lib/finance/purchases"
import { colorOf, dayLabel } from "@/lib/finance/view"

export const dynamic = "force-dynamic"

export default async function GroupPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^G\d{4,}$/.test(id)) notFound()
  const presentation = await loadAccountConfig()
  let data
  try {
    data = (await withLedger(async (db) => {
      const group = (await getGroup(db, id))
      if (!group) return undefined
      const mergeEvent = (await db.prepare("SELECT payload_json::jsonb->>'group' AS target FROM group_events WHERE group_id=? AND action='merged_into'").get(id))
      const mergedInto = typeof mergeEvent?.target === "string" ? mergeEvent.target : undefined
      return { group, breakdown: (await groupBreakdown(db, id)), members: (await queryTransactions(db, { group: id }, { pageSize: 2000 })), options: (await groupOptions(db)), bookings: (await tripEvidence(db, id)), mergedInto }
    }))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  if (!data) notFound()
  const { group, breakdown, members, options, bookings, mergedInto } = data
  const categories = await loadCategories()
  const currencies = [...new Set(breakdown.buckets.map((b) => b.currency))]
  const through = group.endDate ?? (bookings.length ? group.startDate : null)
  const addParams = new URLSearchParams({ addTo: group.id, ...(group.startDate ? { from: group.startDate } : {}), ...(through ? { to: through } : {}), ...(bookings.length ? { kind: "spending" } : {}) })
  const dates = [group.startDate ?? group.firstDate, through ?? group.lastDate].filter((d): d is string => Boolean(d))

  return (
    <>
      <PageHeading
        title={group.name}
        icon={group.photo ? <GroupPhoto group={group} className="h-10 w-14 rounded-md" /> : undefined}
        eyebrow={<Crumbs items={[{ label: "Groups", href: "/groups" }]} />}
        total={
          <span className="flex flex-wrap items-center gap-2">
            {group.photo ? null : <GroupMark group={group} />}
            {group.description}
            {group.archived ? <Badge variant="outline">Archived</Badge> : null}
            {mergedInto && <Link href={`/groups/${mergedInto}`} className="text-link hover:underline">Open merged group</Link>}
          </span>
        }
      >
        <GroupFormDialog
          group={{ id: group.id, name: group.name, description: group.description, emoji: group.emoji, photo: group.photo, startDate: group.startDate, endDate: group.endDate }}
          trigger={<Button variant="outline" className={iconOnPhones}><PencilLine aria-hidden /><span className="max-sm:sr-only">Edit</span></Button>}
        />
        {!mergedInto && <ArchiveGroupDialog id={group.id} name={group.name} archived={group.archived} />}
        {!group.archived ? (
          <Button asChild className={iconOnPhones}>
            <Link href={`/transactions?${addParams}`}><ListPlus aria-hidden /><span className="max-sm:sr-only">{bookings.length ? "Review trip spending" : "Add transactions"}</span></Link>
          </Button>
        ) : null}
      </PageHeading>

      <KpiRow>
        <StatTile
          label="Spending"
          value={Object.keys(group.spending).length ? Object.entries(group.spending).map(([c, v]) => formatCents(v, c)).join(" · ") : "—"}
          detail="net of refunds"
        />
        <StatTile label="Transactions" value={String(group.count)} detail={breakdown.notSpending ? `${breakdown.notSpending} not spending` : undefined} />
        <StatTile label="Dates" value={dateSpan(dates)} detail={`${[...new Set(dates.map((d) => d.slice(0, 4)))].join("–")}${dates.length ? " · " : ""}${group.startDate || group.endDate ? "group dates" : "from its transactions"}`} />
        <StatTile label="Categories" value={String(new Set(breakdown.buckets.map((b) => b.bucket)).size)} />
      </KpiRow>

      {bookings.length > 0 && (
        <Card className="mb-6">
          <CardHeading title="Bookings" />
          <CardContent>
            <ul className="divide-y divide-border">
              {bookings.map((booking) => (
                <li key={booking.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <div className="flex min-w-0 items-center gap-3">
                    <BrandMark name={booking.merchant ?? "Travel booking"} type={spendingOn(TRAVEL)} className="size-8" />
                    <div className="min-w-0">
                    <span className="block font-medium wrap-anywhere">{booking.merchant ?? "Travel booking"}</span>
                    <span className="block text-xs text-muted-foreground">{booking.destination} · {booking.start_date}{booking.end_date && booking.end_date !== booking.start_date ? ` → ${booking.end_date}` : ""}</span>
                    </div>
                  </div>
                  {booking.email && <a className="text-link hover:underline" href={booking.email} target="_blank" rel="noreferrer">Booking email</a>}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}

      {currencies.map((currency) => (
        <Card key={currency} className="mb-6">
          <CardHeading title={`Spending by category${currencies.length > 1 ? ` · ${currency}` : ""}`} />
          <CardContent>
            <RankedBars
              currency={currency}
              rows={breakdown.buckets
                .filter((b) => b.currency === currency)
                .map((b) => ({ key: b.bucket, label: categories.name(b.bucket), bucket: b.bucket, total: b.total, count: b.count, color: colorOf(b.bucket), href: `/transactions?group=${group.id}&category=${categories.slug(b.bucket)}` }))}
            />
          </CardContent>
        </Card>
      ))}

      <SelectionProvider ids={members.rows.map((r) => r.id)}>
        <BulkBar groups={options.filter((o) => o.id !== group.id)} currentGroup={{ id: group.id, name: group.name }} />
        <Card>
          <CardHeading title="Transactions" info={<HintRows rows={[{ mark: <SquareCheck />, term: "Tick rows", text: "to remove them from the group or change their category" }]} />} />
          <CardContent className="px-2 sm:px-6">
            {members.rows.length ? (
              <TransactionList selectable days groups={options} hideGroup={group.id} rows={members.rows} presentation={presentation} totals={{ label: "Group net total", detail: `${members.total} ${members.total === 1 ? "transaction" : "transactions"}`, sums: members.sums }} />
            ) : (
              <p className="py-6 text-center text-sm text-muted-foreground">
                Empty so far. {!group.archived ? <Link href={`/transactions?${addParams}`} className="text-link hover:underline">Add transactions</Link> : null}
              </p>
            )}
          </CardContent>
        </Card>
      </SelectionProvider>
    </>
  )
}

/** "May 1 – May 12"; the years go beside it. */
function dateSpan(dates: string[]): string {
  return [...new Set(dates)].map(dayLabel).join(" – ") || "—"
}
