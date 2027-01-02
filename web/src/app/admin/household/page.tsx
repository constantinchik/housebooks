import Link from "next/link"
import { notFound } from "next/navigation"
import { ArrowRightLeft, ListChecks, RotateCcw } from "lucide-react"
import { showGuideAgain } from "@/app/setup/actions"
import { SectionTitle } from "@/app/settings/section"
import { ConfirmAction } from "@/components/finance/confirm-action"
import { HintRows } from "@/components/finance/hint-rows"
import { HouseholdForm } from "@/components/finance/settings/household-form"
import { Button } from "@/components/ui/button"
import { readMe } from "@/lib/finance/household"
import { readHouseholdValues, timeZones } from "@/lib/finance/setup"
import { withLedger } from "@/lib/finance/ledger"

export const dynamic = "force-dynamic"

export default async function HouseholdAdminPage() {
  if (!(await readMe()).admin) notFound()
  const values = await withLedger(readHouseholdValues)
  return (
    <>
      <SectionTitle title="Household"><HintRows rows={[
        { mark: <ArrowRightLeft />, term: "Rates", text: "come with live prices, which you switch on under Connections" },
      ]} /></SectionTitle>
      <div className="grid max-w-2xl grid-cols-[minmax(0,1fr)] gap-8">
        <HouseholdForm key={JSON.stringify(values)} values={values} zones={timeZones(values.zone)} />
        <section aria-labelledby="guide" className="rounded-lg border p-4">
          <h3 id="guide" className="flex items-center gap-2 font-semibold"><ListChecks className="size-5 shrink-0 text-link" aria-hidden />Setup guide</h3>
          <p className="mt-1 text-sm text-muted-foreground">The first steps everyone gets when they open the app for the first time. Going through it again changes only what you change in it.</p>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button asChild size="sm"><Link href="/setup">Open the guide</Link></Button>
            <ConfirmAction action={showGuideAgain} fields={{}} title="Show the guide to everyone again?" confirm="Show it again"
              trigger={<Button type="button" size="sm" variant="outline"><RotateCcw aria-hidden />Show to everyone again</Button>}>
              Each person, you included, gets it once more when they open the Spending page. They can skip it, and nothing they have set up is lost.
            </ConfirmAction>
          </div>
        </section>
      </div>
    </>
  )
}
