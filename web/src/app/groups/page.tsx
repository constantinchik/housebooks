import Link from "next/link"
import { HintRows } from "@/components/finance/hint-rows"
import { ChevronRight, Sigma, Tag, Lock } from "lucide-react"
import { GroupFormDialog } from "@/components/finance/action-dialogs"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PageHeading } from "@/components/finance/page-heading"
import { listGroups, type GroupSummary } from "@/lib/finance/groups"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { Button } from "@/components/ui/button"
import { GroupRows, GroupTable } from "@/components/finance/group-table"
import { DEFAULT_GROUP_SORT, parseGroupSort, sortGroups } from "@/lib/finance/group-table"
import { readQuotes } from "@/lib/finance/networth"

export const dynamic = "force-dynamic"

export default async function GroupsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const search = await searchParams
  const editing = search.edit === "1"
  const sort = parseGroupSort(search.sort)
  const editHref = `/groups?${new URLSearchParams({ ...(sort === DEFAULT_GROUP_SORT ? {} : { sort }), ...(editing ? {} : { edit: "1" }) })}`.replace(/\?$/, "")
  let groups: GroupSummary[]
  try {
    groups = await withLedger(async (db) => {
      const rate = (await readQuotes(db))["USD-CAD"]?.priceMicros
      return sortGroups(await listGroups(db, { archived: true }), sort, rate ? rate / 1e6 : 1)
    })
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }

  const archived = groups.filter((g) => g.archived)

  return (
    <>
      <PageHeading title="Groups" info={<HintRows rows={[
        { mark: <Tag />, term: "Label", text: "transactions, such as a trip or a project" },
        { mark: <Sigma />, term: "See", text: "each group’s total" },
        { mark: <Lock />, term: "Monthly totals", text: "never change" },
      ]} />}>
        <Button variant="outline" asChild>
          <Link href={editHref}>{editing ? "Done" : "Edit"}</Link>
        </Button>
        <GroupFormDialog />
      </PageHeading>
      <GroupTable key={editing ? "edit" : "view"} groups={groups.filter((g) => !g.archived)} sort={sort} editing={editing} />
      {archived.length ? (
        <details className="group/archived mt-6 overflow-hidden rounded-xl border">
          <summary className="flex min-h-12 cursor-pointer list-none items-center gap-3 rounded-xl px-4 text-sm font-medium focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
            <ChevronRight className="size-4 text-muted-foreground transition-transform group-open/archived:rotate-90" aria-hidden />Archived
            <span className="ml-auto rounded-full bg-muted px-2 py-0.5 text-xs text-muted-foreground">{archived.length}</span>
          </summary>
          <div className="border-t"><GroupRows groups={archived} /></div>
        </details>
      ) : null}
    </>
  )
}
