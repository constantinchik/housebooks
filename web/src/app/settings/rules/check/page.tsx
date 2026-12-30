import { LedgerProblem } from "@/components/finance/ledger-problem"
import { CheckProgress, CheckReview, CheckStart, type Check } from "@/components/finance/settings/category-check"
import { SectionTitle } from "../../section"
import { loadCategories } from "@/lib/finance/category-list"
import { financeApi } from "@/lib/finance/finance-api"
import { withLedger } from "@/lib/finance/ledger"
import { displayName, merchantNames, transactionNames } from "@/lib/finance/names"
import { currentViewer } from "@/lib/finance/session"

export const dynamic = "force-dynamic"

export default async function CategoryCheckPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const { category } = await searchParams
  const found = await financeApi<{ check: Check | null }>("/category-check/read", {})
  if (!found.ok) return <LedgerProblem message={found.error} />
  const categories = await loadCategories()
  const wanted = typeof category === "string" && categories.list.some((c) => c.id === category) ? category : undefined
  const check = found.data.check
  // A link for another category starts afresh; the one still open is only replaced when that starts.
  if (check && (!wanted || wanted === check.category)) {
    // One's own names, whoever's pages are open.
    const [names, own] = await withLedger(async (db) => [await merchantNames(db), await transactionNames(db)] as const, undefined, { ...(await currentViewer()), view: "" })
    const items = check.items.map((item) => ({ ...item, name: displayName(item.rows[0].description, null, names).name, rows: item.rows.map((r) => ({ ...r, description: displayName(r.description, own.get(r.id), names).name })) }))
    return (
      <>
        <SectionTitle title={`Check for ${categories.name(check.category)}`} />
        {check.state === "ready" ? <CheckReview key={check.id} check={{ ...check, items }} /> : <CheckProgress check={check} />}
      </>
    )
  }
  const options = await financeApi<{ counts: Record<string, { merchants: number; transactions: number }>; ai: boolean }>("/category-check/options", {})
  if (!options.ok) return <LedgerProblem message={options.error} />
  return (
    <>
      <SectionTitle title="Check past transactions" />
      <CheckStart key={wanted ?? ""} category={wanted} counts={options.data.counts} ai={options.data.ai} />
    </>
  )
}
