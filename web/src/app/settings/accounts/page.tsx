import { AccountsList, AddAccountDialog } from "@/components/finance/settings/accounts-list"
import { Archive, Palette } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { loadSection, SectionTitle } from "../section"

export const dynamic = "force-dynamic"

export default async function AccountsSettingsPage() {
  const loaded = await loadSection()
  if ("problem" in loaded) return loaded.problem
  return (
    <>
      <SectionTitle title="Accounts" action={<AddAccountDialog />}><HintRows rows={[
        { mark: <Palette />, term: "Look", text: "and statement due dates of each account" },
        { mark: <Archive />, term: "Archived:", text: "kept in history, off the Accounts page and the statement checklist" },
      ]} /></SectionTitle>
      <AccountsList accounts={loaded.data.accounts} />
    </>
  )
}
