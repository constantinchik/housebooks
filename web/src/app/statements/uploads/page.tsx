import { Crumbs, accountLabel } from "@/components/finance/entity"
import { CircleHelp, ListChecks, ScanSearch } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { LedgerProblem } from "@/components/finance/ledger-problem"
import { PageHeading } from "@/components/finance/page-heading"
import { UploadsBoard } from "@/components/finance/uploads/uploads-board"
import { loadAccountConfig } from "@/lib/finance/account-config"
import { listAccounts } from "@/lib/finance/entities"
import { editableAccountIds, readMe, readQuestions, readUploads } from "@/lib/finance/household"
import { LedgerError, withLedger } from "@/lib/finance/ledger"

export const dynamic = "force-dynamic"

export default async function UploadsPage({ searchParams }: { searchParams: Promise<{ account?: string | string[] }> }) {
  const { account } = await searchParams
  const [presentation, me] = await Promise.all([loadAccountConfig(), readMe()])
  let data
  try {
    data = await withLedger(async (db) => ({ all: await listAccounts(db), uploads: await readUploads(db), questions: await readQuestions(db), editable: await editableAccountIds(db) }))
  } catch (error) {
    if (error instanceof LedgerError) return <LedgerProblem message={error.message} />
    throw error
  }
  const accounts = data.all.filter((a) => a.plan !== "CASH_ON_HAND" && data.editable.has(a.id) && !presentation[a.id]?.archived)
    .map((a) => ({ id: a.id, name: accountLabel(a.name, presentation[a.id]), institution: a.institution, look: presentation[a.id] }))
  return (
    <>
      <PageHeading title="Uploads" eyebrow={<Crumbs items={[{ label: "Statements", href: "/statements" }]} />} info={<HintRows
        rows={[
          { mark: <ScanSearch />, term: "Read", text: "and matched to its account by bank, number and balances" },
          { mark: <ListChecks />, term: "Checked", text: "against its own totals, then sorted" },
          { mark: <CircleHelp />, term: "You answer", text: "only what’s unclear" },
        ]}
        note="Nothing is added to your finances until you import it."
      />} />
      <UploadsBoard uploads={data.uploads} questions={data.questions} accounts={accounts} admin={me.admin} account={accounts.find((a) => a.id === account)} />
    </>
  )
}
