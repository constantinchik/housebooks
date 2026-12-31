import { headers } from "next/headers"
import { notFound } from "next/navigation"
import { House, KeyRound } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import type { AiStatus } from "@/components/finance/settings/chatgpt-card"
import { ServicesForm } from "@/components/finance/settings/services-form"
import { googleProblem } from "@/lib/finance/connection"
import { financeApi } from "@/lib/finance/finance-api"
import { readAdminPeople, readConnection, readMe } from "@/lib/finance/household"
import { withLedger } from "@/lib/finance/ledger"
import { currentViewer } from "@/lib/finance/session"
import { googleReturnAddress } from "@/app/settings/household-actions"
import { SectionTitle } from "@/app/settings/section"

export const dynamic = "force-dynamic"

export type HouseholdValues = { timezone: string; prices: "on" | "off"; ai_model: string | null; ai_small_model: string | null; authentik_sign_out: "on" | "off" }

export default async function ConnectionsAdminPage() {
  if (!(await readMe()).admin) notFound()
  const status = await financeApi<{ google_client_id: string | null; screening_key: boolean; ai: AiStatus; prices: boolean; settings: HouseholdValues }>("/services/status", {})
  if (!status.ok) return <LedgerProblem message={status.error} />
  const { people, own } = await withLedger(async (db) => ({ people: await readAdminPeople(db), own: await readConnection(db) }), undefined, await currentViewer())
  const active = people.filter((p) => p.active)
  return (
    <>
      <SectionTitle title="Connections"><HintRows rows={[
        { mark: <House />, term: "All optional:", text: "without them the app reads the built-in banks and any CSV" },
        { mark: <KeyRound />, term: "Keys", text: "are stored encrypted and never shown again" },
      ]} /></SectionTitle>
      <ServicesForm ai={status.data.ai} models={{ large: status.data.settings.ai_model, small: status.data.settings.ai_small_model }} clientId={status.data.google_client_id}
        screeningKey={status.data.screening_key} prices={status.data.prices} returnAddress={await googleReturnAddress()} problem={googleProblem(await headers())} ownGmail={own?.status ?? null}
        aiPeople={active.filter((p) => p.aiParsing).map((p) => p.name)} gmailPeople={active.filter((p) => p.gmailImport).map((p) => p.name)} />
    </>
  )
}
