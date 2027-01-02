import { headers } from "next/headers"
import Link from "next/link"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PageHeading } from "@/components/finance/page-heading"
import { ChatgptCard, type AiStatus } from "@/components/finance/settings/chatgpt-card"
import { PeopleList } from "@/components/finance/settings/people-list"
import { PricesCard } from "@/components/finance/settings/services-form"
import { SharingList } from "@/components/finance/settings/sharing-list"
import { GuideHousehold, GuideMoney, GuideNext, GuideSteps, SkipGuide, type GuideStep } from "@/components/finance/setup-guide"
import { originOf } from "@/lib/finance/connection"
import { financeApi } from "@/lib/finance/finance-api"
import { readAdminPeople, readInvites, readJoinRequests, readMe, readSharing } from "@/lib/finance/household"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { viewerPerson } from "@/lib/finance/scope"
import { currentViewer, passwordSignIn } from "@/lib/finance/session"
import { readHouseholdValues, suggestedCurrency, timeZones } from "@/lib/finance/setup"

export const dynamic = "force-dynamic"

const INTRO: Record<GuideStep, string> = {
  household: "Which money you count in, and where you live.",
  connections: "Both are optional and can be changed under Admin → Connections, where Gmail is set up too.",
  people: "Everyone signs in on their own and sees only their own finances, until someone shares theirs. You can add people later under Admin → People.",
  sharing: "Only you see your finances. Let someone see or edit them if you like; you can stop any time under Settings → Sharing.",
  money: "Everything starts from your bank’s statements, or a balance you enter.",
}

/** The first steps: the household for its admin, sharing for everyone else, then everyone's own money. Every part is also a page of its own. */
export default async function SetupPage({ searchParams }: { searchParams: Promise<Record<string, string | string[] | undefined>> }) {
  let me, viewer, data
  try {
    me = await readMe()
    viewer = await currentViewer()
    data = await withLedger(async (db) => {
      const values = await readHouseholdValues(db)
      return { self: await viewerPerson(db, viewer!), sharing: await readSharing(db), values: values.chosen ? values : { ...values, currency: (await suggestedCurrency(db, values.zone)) ?? values.currency } }
    }, undefined, viewer)
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  const steps: GuideStep[] = [...(me.admin ? (["household", "connections", "people"] as const) : data.sharing.others.length ? (["sharing"] as const) : []), "money"]
  const asked = (await searchParams).step
  const step = steps.find((s) => s === asked) ?? steps[0]
  const next = steps[steps.indexOf(step) + 1]
  return (
    <>
      <PageHeading title={data.self ? `Welcome, ${data.self.name}` : "Welcome"}><SkipGuide /></PageHeading>
      <GuideSteps steps={steps} current={step} />
      <p className="mb-5 max-w-2xl text-sm text-muted-foreground">{INTRO[step]}</p>
      {step === "household" ? <GuideHousehold values={data.values} zones={timeZones(data.values.zone)} to={next} />
        : step === "connections" ? <Connections />
        : step === "people" ? <People selfId={data.self?.id ?? ""} />
        : step === "sharing" ? <SharingList sharing={data.sharing} />
        : <GuideMoney />}
      {next && step !== "household" ? <GuideNext to={next} /> : null}
    </>
  )
}

async function Connections() {
  const status = await financeApi<{ ai: AiStatus; prices: boolean; settings: { ai_model: string | null; ai_small_model: string | null } }>("/services/status", {})
  if (!status.ok) return <p className="max-w-2xl text-sm text-muted-foreground">{status.error} You can come back to this under <Link href="/admin/connections" className="text-link hover:underline">Connections</Link>.</p>
  const people = (await withLedger(readAdminPeople, undefined, await currentViewer())).filter((p) => p.active && p.aiParsing).map((p) => p.name)
  return (
    <div className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-3">
      <ChatgptCard ai={status.data.ai} models={{ large: status.data.settings.ai_model, small: status.data.settings.ai_small_model }} people={people} />
      <PricesCard on={status.data.prices} />
    </div>
  )
}

async function People({ selfId }: { selfId: string }) {
  const data = await withLedger(async (db) => ({
    people: await readAdminPeople(db), invites: await readInvites(db), waiting: await readJoinRequests(db, "waiting"), dismissed: await readJoinRequests(db, "dismissed"),
  }), undefined, await currentViewer())
  return <PeopleList {...data} selfId={selfId} password={passwordSignIn()} inviteUrl={originOf(await headers())} />
}
