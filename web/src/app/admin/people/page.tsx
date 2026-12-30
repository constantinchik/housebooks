import { headers } from "next/headers"
import { EyeOff, Mail, Sparkles, Users } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { notFound } from "next/navigation"
import { PeopleList } from "@/components/finance/settings/people-list"
import { readAdminPeople, readInvites, readJoinRequests, readMe } from "@/lib/finance/household"
import { originOf } from "@/lib/finance/connection"
import { withLedger } from "@/lib/finance/ledger"
import { viewerPerson } from "@/lib/finance/scope"
import { currentViewer, passwordSignIn } from "@/lib/finance/session"
import { SectionTitle } from "@/app/settings/section"

export const dynamic = "force-dynamic"

export default async function PeopleAdminPage() {
  if (!(await readMe()).admin) notFound()
  const viewer = await currentViewer()
  const data = await withLedger(async (db) => ({
    people: await readAdminPeople(db), invites: await readInvites(db), waiting: await readJoinRequests(db, "waiting"), dismissed: await readJoinRequests(db, "dismissed"), self: await viewerPerson(db, viewer),
  }), undefined, viewer)
  return (
    <>
      <SectionTitle title="People">
<HintRows rows={[
        { mark: <Users />, term: "Who can use the app", text: "and what it does for them" },
        { mark: <Sparkles />, term: "AI statement parsing", text: "reads uploads the app can’t and sorts unknown merchants. Statement text goes to OpenAI on your ChatGPT plan with account numbers hidden; merchant names also go to TypeSafe" },
        { mark: <Mail />, term: "Gmail import", text: "lets them connect Google and have purchases read daily" },
        { mark: <EyeOff />, term: "You never see", text: "anyone’s finances here; people share those themselves" },
      ]} note={<>Both switches start off for everyone new.</>} /></SectionTitle>
      <PeopleList people={data.people} waiting={data.waiting} dismissed={data.dismissed} selfId={data.self?.id ?? ""} invites={data.invites} password={passwordSignIn()} inviteUrl={originOf(await headers())} />
    </>
  )
}
