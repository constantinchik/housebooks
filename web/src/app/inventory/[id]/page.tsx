import Link from "next/link"
import { notFound } from "next/navigation"
import { ExternalLink, Mail } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { BrandMark } from "@/components/finance/brand-mark"
import { CardHeading } from "@/components/finance/card-heading"
import { CopyId } from "@/components/finance/copy-box"
import { AccountMark, Crumbs } from "@/components/finance/entity"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { ChargeStatus, ItemMark } from "@/components/finance/marks"
import { PageHeading } from "@/components/finance/page-heading"
import { homeCurrency } from "@/lib/finance/home"
import { SHOPPING, spendingOn } from "@/lib/finance/categories"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { today } from "@/lib/finance/entities"
import { chargeNames, costPerDay, listInventory, type InventoryItem } from "@/lib/finance/purchases"
import { ArchiveItem, RestoreItem } from "../archive-item"
import { ItemPhoto, Price, archiveText, fullDate, money } from "../item-parts"

export const dynamic = "force-dynamic"

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[6.5rem_minmax(0,1fr)] gap-x-4 py-2.5 last:pb-0">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 wrap-anywhere">{children}</dd>
    </div>
  )
}

function Charge({ item }: { item: InventoryItem }) {
  const { match } = item
  if (match) {
    return (
      <Link href={`/transactions/${match.transactionId}`} className="group flex items-start gap-2">
        <AccountMark id={match.accountId} institution={match.institution} presentation={match.presentation} />
        <span className="min-w-0">
          <span className="block text-link wrap-anywhere group-hover:underline">{match.description || match.transactionId}</span>
          <span className="block text-xs text-muted-foreground">{money(match.amount, match.currency)} · {fullDate(match.date)}</span>
        </span>
      </Link>
    )
  }
  if (item.charge === "linked") return null
  const status = <ChargeStatus status={item.charge} className="text-sm" />
  return item.reviewable ? <Link href={`/inventory?view=review&focus=${item.recordId}#receipt-${item.recordId}`} className="hover:underline">{status}</Link> : status
}

export default async function ItemPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  if (!/^I\d{4,}$/.test(id)) notFound()
  let item: InventoryItem | undefined
  try {
    item = await withLedger(async (db) => {
      const found = (await listInventory(db)).find((other) => other.id === id)
      return found?.match ? { ...found, match: (await chargeNames(db))(found.match) } : found
    })
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  if (!item) notFound()
  const day = today()
  const daily = costPerDay(item, day)
  return (
    <>
      <PageHeading eyebrow={<Crumbs items={[{ label: "Inventory", href: "/inventory" }]} />} title={item.name} beside={<CopyId value={item.id} label="item ID" />}>
        {item.archive
          ? <RestoreItem id={item.id} name={item.name} />
          : <ArchiveItem id={item.id} name={item.name} bought={item.dateIsApproximate ? undefined : item.date ?? undefined} today={day} currency={item.currency ?? homeCurrency()} />}
      </PageHeading>
      <div className="grid gap-6 lg:grid-cols-2 lg:items-start [&>*]:min-w-0">
        <ItemPhoto item={item} sizes="(max-width: 1024px) 100vw, 548px" className="h-64 rounded-xl border sm:h-80 lg:h-112" />
        <div className="flex flex-col gap-6 [&>*]:min-w-0">
          <Card>
            <CardContent>
              <div className="font-mono text-2xl leading-8 font-semibold tabular-nums"><Price item={item} /></div>
              {daily ? <p className="mb-2 text-sm"><span className="font-mono font-semibold tabular-nums">{money(daily.cents, item.currency)}</span> per day <span className="text-muted-foreground">· {item.archive ? "owned for " : ""}{daily.days.toLocaleString("en-CA")} day{daily.days === 1 ? "" : "s"}{item.archive ? "" : " so far"}</span></p> : null}
              {item.merchant ? <p className="my-1 flex items-center gap-2 text-sm"><BrandMark name={item.merchant} type={item.match ?? spendingOn(SHOPPING)} /><span className="min-w-0 wrap-anywhere">{item.merchant}</span></p> : null}
              {item.date ? <p className="text-sm text-muted-foreground">{item.dateIsApproximate ? "Email from " : ""}{fullDate(item.date)}</p> : null}
              {item.orderUrl || item.email ? (
                <div className="mt-4 flex flex-wrap gap-2">
                  {item.email ? <Button variant="outline" size="sm" asChild><a href={item.email} target="_blank" rel="noreferrer"><Mail aria-hidden />Order email</a></Button> : null}
                  {item.orderUrl ? <Button variant="outline" size="sm" asChild><a href={item.orderUrl} target="_blank" rel="noreferrer"><ExternalLink aria-hidden />View order</a></Button> : null}
                </div>
              ) : null}
              <dl className="mt-5 divide-y border-t text-sm">
                {item.archive ? <Fact label="Archived">{archiveText(item.archive)}</Fact> : null}
                <Fact label="Charge"><Charge item={item} /></Fact>
                {item.quantity > 1 ? <Fact label="Quantity"><span className="font-mono">{item.quantity}</span></Fact> : null}
                {item.variant.length ? <Fact label="Variant">{item.variant.join(" · ")}</Fact> : null}
                {item.category ? <Fact label="Category"><span className="flex items-center gap-1.5"><ItemMark category={item.category} className="text-muted-foreground" />{item.category}</span></Fact> : null}
              </dl>
            </CardContent>
          </Card>
          {item.sameOrder.length ? (
            <Card>
              <CardHeading title="Same order" />
              <CardContent>
                <ul className="-mx-2">
                  {item.sameOrder.map((other) => (
                    <li key={other.id}>
                      <Link href={`/inventory/${other.id}`} className="flex items-center gap-3 rounded-md px-2 py-1.5 text-sm hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring">
                        <ItemPhoto item={other} className="size-10 rounded-md" />
                        <span className="min-w-0 wrap-anywhere">{other.name}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </CardContent>
            </Card>
          ) : null}
        </div>
      </div>
    </>
  )
}
