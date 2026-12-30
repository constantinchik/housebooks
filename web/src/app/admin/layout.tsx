import { notFound } from "next/navigation"
import { AdminNav } from "@/components/finance/admin-nav"
import { PageHeading } from "@/components/finance/page-heading"
import { ConnectionNotice } from "@/components/finance/sign-in/connection-notice"
import { SectionLayout } from "@/components/finance/section-nav"
import { readMe } from "@/lib/finance/household"

/** Admin: what the household's admin runs for everyone, apart from their own Settings. */
export default async function AdminLayout({ children }: { children: React.ReactNode }) {
  const me = await readMe().catch(() => null)
  if (!me?.admin) notFound()
  return (
    <>
      <PageHeading title="Admin" />
      <ConnectionNotice className="mb-4" />
      <SectionLayout nav={<AdminNav waiting={me.waiting} backupWarning={me.backupWarning} />}>{children}</SectionLayout>
    </>
  )
}
