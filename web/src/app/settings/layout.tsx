import { PageHeading } from "@/components/finance/page-heading"
import { SectionLayout } from "@/components/finance/section-nav"
import { SettingsNav } from "@/components/finance/settings/settings-nav"
import { readMe } from "@/lib/finance/household"

/** Settings: the signed-in person's own. */
export default async function SettingsLayout({ children }: { children: React.ReactNode }) {
  const me = await readMe().catch(() => null)
  return (
    <>
      <PageHeading title="Settings" />
      <SectionLayout nav={<SettingsNav connections={Boolean(me?.gmailImport || me?.gmailStatus)} gmailWarning={me?.gmailWarning ?? null} />}>{children}</SectionLayout>
    </>
  )
}
