import { notFound } from "next/navigation"
import { Sparkles, Users } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { CategoriesList, CategoryDialog } from "@/components/finance/settings/categories-list"
import { SectionTitle } from "@/app/settings/section"
import { categoryCounts, readCategories } from "@/lib/finance/category-list"
import { readMe } from "@/lib/finance/household"
import { withLedger } from "@/lib/finance/ledger"
import { HOUSEHOLD } from "@/lib/finance/person-view"
import { currentViewer } from "@/lib/finance/session"

export const dynamic = "force-dynamic"

export default async function CategoriesAdminPage() {
  if (!(await readMe()).admin) notFound()
  // Counts of everything the admin may see, whoever's pages they last had open.
  const { categories, counts } = await withLedger(async (db) => ({ categories: await readCategories(db), counts: await categoryCounts(db) }), undefined, { ...(await currentViewer()), view: HOUSEHOLD })
  return (
    <>
      <SectionTitle title="Categories" action={<span className="ml-auto"><CategoryDialog /></span>}><HintRows rows={[
        { mark: <Sparkles />, term: "Descriptions", text: "tell the AI what belongs where" },
        { mark: <Users />, term: "For everyone", text: "in the household; rules stay personal" },
      ]} /></SectionTitle>
      <CategoriesList categories={categories} counts={counts} />
    </>
  )
}
