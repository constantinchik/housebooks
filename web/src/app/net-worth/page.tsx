import { NetWorthView, type RoomResult } from "@/components/finance/networth/networth-view"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { financeApi } from "@/lib/finance/finance-api"
import { readMe } from "@/lib/finance/household"
import { LedgerError, withLedger } from "@/lib/finance/ledger"
import { readNetWorth, readSettings, type NetWorthModel } from "@/lib/finance/networth"
import { currentView } from "@/lib/finance/person-view"
import { scopeFor, type Scope } from "@/lib/finance/scope"
import { currentViewer } from "@/lib/finance/session"
import { householdZone } from "@/lib/finance/zone"

export const dynamic = "force-dynamic"

/** Today in the person's time zone (their setting, else the household's). */
function dayIn(timeZone: string | null): string {
  const zone = timeZone || householdZone()
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date())
  } catch {
    return new Date().toISOString().slice(0, 10)
  }
}

export default async function NetWorthPage() {
  const who = await currentView()
  const viewer = await currentViewer()
  let scope: Scope
  let model: NetWorthModel
  let today: string
  try {
    ;({ scope, model, today } = (await withLedger(async (db) => {
      const chosen = (await scopeFor(db, viewer, who || "me"))
      const s = chosen.people.length ? chosen : (await scopeFor(db, viewer, "me")) // access was withdrawn
      const day = dayIn((await readSettings(db, s)).timezone)
      return { scope: s, model: (await readNetWorth(db, s, day)), today: day }
    })))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  if (!scope.viewer) {
    return <LedgerProblem message="Your sign-in isn't linked to a person in the ledger yet. Ask the owner to add you (finance networth person-set)." />
  }
  const rooms: RoomResult[] = await Promise.all(
    scope.people.map(async (p) => {
      const result = await financeApi<RoomResult["summary"]>("/wealth/room", { person_id: p.id, today })
      return result.ok ? { personId: p.id, name: p.name, summary: result.data } : { personId: p.id, name: p.name, error: result.error }
    }),
  )
  return (
    <NetWorthView
      model={model}
      rooms={rooms}
      today={today}
      title={scope.people.length > 1 ? "Household" : scope.people[0]?.name ?? ""}
      personId={scope.people.length === 1 ? scope.people[0].id : null}
      canEdit={scope.canEdit}
      admin={(await readMe()).admin}
    />
  )
}
