import { Hint } from "@/components/finance/hint"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { LedgerError } from "@/lib/finance/ledger"
import { readSettingsData, type SettingsData } from "@/lib/finance/settings"

/** Load the signed-in person's settings, or the page to show instead (ledger problem, not linked). */
export async function loadSection(): Promise<{ data: SettingsData } | { problem: React.ReactNode }> {
  try {
    const data = await readSettingsData()
    if (!data) return { problem: <LedgerProblem message="Your sign-in isn't linked to a person in the ledger yet. Ask the owner to add you." /> }
    return { data }
  } catch (error) {
    if (error instanceof LedgerError) return { problem: <LedgerProblem message={error.message} /> }
    throw error
  }
}

export function SectionTitle({ title, children, action }: { title: string; children?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-4 flex min-h-8 items-center gap-2">
      <h2 className="text-lg font-semibold">{children ? <Hint text={title}>{children}</Hint> : title}</h2>
      {action}
    </div>
  )
}
