import { notFound } from "next/navigation"
import { CalendarClock, Eraser, HardDrive, Lock } from "lucide-react"
import { HintRows } from "@/components/finance/hint-rows"
import { BackupCard } from "@/components/finance/settings/backup-card"
import { readBackupStatus } from "@/lib/finance/backups"
import { readMe } from "@/lib/finance/household"
import { SectionTitle } from "@/app/settings/section"
import { householdZone } from "@/lib/finance/zone"

export const dynamic = "force-dynamic"

export default async function BackupsAdminPage() {
  if (!(await readMe()).admin) notFound()
  return (
    <>
      <SectionTitle title="Backups"><HintRows rows={[
        { mark: <CalendarClock />, term: "Every week", text: "the whole ledger is copied and the copy is checked" },
        { mark: <Eraser />, term: "After a month", text: "only one per month is kept" },
        { mark: <HardDrive />, term: "On the server only", text: "so a lost disk would take the backups with it" },
        { mark: <Lock />, term: "Not included", text: "statement files, pictures and the key that unlocks saved services" },
      ]} /></SectionTitle>
      <BackupCard status={await readBackupStatus()} timeZone={householdZone()} />
    </>
  )
}
