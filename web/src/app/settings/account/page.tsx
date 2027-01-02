import { ProfileForm } from "@/components/finance/settings/profile-form"
import { Eraser, UserRound } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { SignInCard } from "@/components/finance/settings/sign-in-card"
import { SOURCE_URL, version } from "@/lib/finance/install"
import { withLedger } from "@/lib/finance/ledger"
import { readHouseholdValues } from "@/lib/finance/setup"
import { currentViewer, passwordSignIn } from "@/lib/finance/session"
import { loadSection, SectionTitle } from "../section"

export const dynamic = "force-dynamic"

export default async function AccountSettingsPage() {
  const loaded = await loadSection()
  if ("problem" in loaded) return loaded.problem
  const { person, settings } = loaded.data
  const zones = [...new Set(["UTC", ...Intl.supportedValuesOf("timeZone"), ...(settings.timezone ? [settings.timezone] : [])])].sort()
  return (
    <>
      <SectionTitle title="Your account"><HintRows rows={[
        { mark: <UserRound />, term: "Your name,", text: "currency, time zone and labels" },
        { mark: <Eraser />, term: "Empty field:", text: "the default is used" },
      ]} /></SectionTitle>
      <ProfileForm personId={person.id} name={person.name} settings={settings} zones={zones} mainCurrency={(await withLedger(readHouseholdValues)).currency} />
      {passwordSignIn() ? <SignInCard username={(await currentViewer()).name} /> : null}
      {version ? <p className="mt-6 text-xs text-muted-foreground">{`Housebooks ${version} · `}<a href={SOURCE_URL} className="text-link underline underline-offset-4" target="_blank" rel="noreferrer">Source code</a></p> : null}
    </>
  )
}
