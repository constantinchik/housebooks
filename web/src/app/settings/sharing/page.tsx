import { SharingList } from "@/components/finance/settings/sharing-list"
import { ArrowRight, Eye, UserCheck } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { readSharing } from "@/lib/finance/household"
import { withLedger } from "@/lib/finance/ledger"
import { currentViewer } from "@/lib/finance/session"
import { SectionTitle } from "../section"

export const dynamic = "force-dynamic"

export default async function SharingSettingsPage() {
  const sharing = await withLedger(readSharing, undefined, await currentViewer())
  return (
    <>
      <SectionTitle title="Sharing"><HintRows rows={[
        { mark: <Eye />, term: "Who can see", text: "your finances" },
        { mark: <UserCheck />, term: "Only you", text: "decide, not the admin, and you can stop any time" },
        { mark: <ArrowRight />, term: "One way:", text: "sharing yours doesn’t show you theirs" },
      ]} /></SectionTitle>
      <SharingList sharing={sharing} />
    </>
  )
}
