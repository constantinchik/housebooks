import { HoldingsList } from "@/components/finance/settings/holdings-list"
import { VestingMark } from "@/components/finance/marks"
import { PencilLine } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { loadSection, SectionTitle } from "../section"

export const dynamic = "force-dynamic"

export default async function HoldingsSettingsPage() {
  const loaded = await loadSection()
  if ("problem" in loaded) return loaded.problem
  const { person, holdings, archivedHoldings, today } = loaded.data
  return (
    <>
      <SectionTitle title="Private holdings"><HintRows rows={[
        { mark: <PencilLine />, term: "Entered by hand,", text: "such as employer RSUs or a private company" },
        { mark: <VestingMark />, term: "Vested", text: "value counts in net worth" },
        { mark: <VestingMark unvested />, term: "Unvested", text: "value shows separately on Net Worth" },
      ]} /></SectionTitle>
      <HoldingsList personId={person.id} holdings={holdings} archived={archivedHoldings} today={today} />
    </>
  )
}
