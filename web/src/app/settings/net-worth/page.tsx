import { NetWorthForm } from "@/components/finance/settings/net-worth-form"
import { Target } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { loadSection, SectionTitle } from "../section"

export const dynamic = "force-dynamic"

export default async function NetWorthSettingsPage() {
  const loaded = await loadSection()
  if ("problem" in loaded) return loaded.problem
  const { person, settings, emergencyTargetMinor, today } = loaded.data
  return (
    <>
      <SectionTitle title="Net Worth"><HintRows rows={[
        { mark: <Target />, term: "Targets", text: "the Net Worth page checks against" },
      ]} /></SectionTitle>
      <NetWorthForm personId={person.id} today={today} emergencyTargetMinor={emergencyTargetMinor} equityTargetBp={settings.equityTargetBp} />
    </>
  )
}
