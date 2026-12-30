import { notFound } from "next/navigation"
import { HintRows } from "@/components/finance/hint-rows"
import { Image as ImageIcon, Palette, Users } from "lucide-react"
import { BrandDialog, BrandsList } from "@/components/finance/settings/brands-list"
import { readBrandUse } from "@/lib/finance/brand-settings"
import { readMe } from "@/lib/finance/household"
import { withLedger } from "@/lib/finance/ledger"
import { HOUSEHOLD } from "@/lib/finance/person-view"
import { currentViewer } from "@/lib/finance/session"
import { SectionTitle } from "@/app/settings/section"

export const dynamic = "force-dynamic"

export default async function BrandsAdminPage() {
  if (!(await readMe()).admin) notFound()
  // Everything the admin may see, whoever's pages they last had open.
  const use = await withLedger(readBrandUse, undefined, { ...(await currentViewer()), view: HOUSEHOLD })
  return (
    <>
      <SectionTitle title="Brands" action={<span className="ml-auto"><BrandDialog /></span>}><HintRows rows={[
        { mark: <ImageIcon />, term: "Logos", text: "stand beside a shop’s name wherever it is listed" },
        { mark: <Palette />, term: "Colours", text: "are used for its bar in spending by shop" },
        { mark: <Users />, term: "For everyone", text: "in the household" },
      ]} /></SectionTitle>
      <BrandsList {...use} />
    </>
  )
}
