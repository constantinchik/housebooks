import { ConnectionsPanel } from "@/components/finance/settings/connections-panel"
import { RefreshCw } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { googleReady, readConnection, readMe } from "@/lib/finance/household"
import { withLedger } from "@/lib/finance/ledger"
import { currentViewer } from "@/lib/finance/session"
import { loadSection, SectionTitle } from "../section"

export const dynamic = "force-dynamic"

export default async function ConnectionsSettingsPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  const loaded = await loadSection()
  if ("problem" in loaded) return loaded.problem
  const outcome = (await searchParams).google
  const me = await readMe()
  const { connection, ready } = await withLedger(async (db) => ({ connection: await readConnection(db), ready: await googleReady(db) }), undefined, await currentViewer())
  return (
    <>
      <SectionTitle title="Connections"><HintRows rows={[
        { mark: <RefreshCw />, term: "Accounts", text: "the app reads for you every morning" },
      ]} /></SectionTitle>
      <ConnectionsPanel connection={connection} allowed={me.gmailImport} ready={ready} admin={me.admin} outcome={typeof outcome === "string" ? outcome : undefined} />
    </>
  )
}
